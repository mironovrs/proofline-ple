"""Read bounded project evidence from task files. Keep originals separate from extracts."""
import asyncio
import csv
from dataclasses import dataclass
import io
import json
import os
from pathlib import Path,PurePosixPath
import re
import shlex
import threading
import zipfile


_PDF_LOCK=threading.Lock()


def plain(x):
    return ' '.join(str(x).replace('\xad','').replace('\x02','-').split())


def number(x):
    if isinstance(x,(float,int)):
        return float(x)
    return float(str(x).replace(',','').replace('$','').strip())


def lookup(pattern,text,group=1,flags=re.I):
    match=re.search(pattern,text,flags)
    if not match:
        raise ValueError('missing field for '+pattern[:98])
    return match[group]


def numeric(pattern,text,group=1):
    return number(lookup(pattern,plain(text),group))


def bounded_package(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if len(z.filelist)>9000 or sum(f.file_size for f in z.filelist)>240_000_000:
            raise ValueError('office package exceeds supported limits')
    return io.BytesIO(raw)


def word(raw):
    from docx import Document
    d=Document(bounded_package(raw))
    parts=[]
    for block in d.iter_inner_content():
        if hasattr(block,'rows'):
            parts.extend(' | '.join(c.text for c in r.cells) for r in block.rows)
        else:
            parts.append(block.text)
    return '\n'.join(parts)


def workbook(raw,formulas=False):
    import openpyxl
    return openpyxl.load_workbook(bounded_package(raw),read_only=True,data_only=not formulas,keep_links=False)


def sheets(raw,max_rows=20000,max_cols=180):
    w=workbook(raw)
    try:
        book={}
        for sheet in w:
            if (sheet.max_column or 0)>max_cols or (sheet.max_row or 0)>max_rows:
                raise ValueError('table exceeds supported limits')
            book[sheet.title]=[list(r) for r in sheet.iter_rows(values_only=True)
                               if any(c is not None for c in r)]
        return book
    finally:
        w.close()


def dxf(raw):
    import ezdxf
    fmt='utf-8-sig' if raw[:4]==b'\xef\xbb\xbf ' else 'utf-8'
    try:text=raw.decode(fmt)
    except UnicodeDecodeError:text=raw.decode('cp1252',errors='replace')
    return ezdxf.read(io.StringIO(text))


def drawing_text(raw):
    m=dxf(raw).modelspace()
    return [str(e.dxf.text if e.dxftype()=='TEXT' else e.plain_text())
            for e in m if e.dxftype() in ('TEXT','MTEXT')]


def scan(img,mode=6,boxes=False):
    """Tesseract runs locally, including in an offline kit container."""
    import tesserocr as tess
    path=os.environ.get('PROOF_OCR_PATH','/opt/harness/ocr')
    with tess.PyTessBaseAPI(path=path,lang='eng',psm=mode) as api:
        api.SetImage(img)
        if boxes:
            return api.GetTSVText(0),api.MeanTextConf()
        return api.GetUTF8Text(),api.MeanTextConf()


def pages(raw,limit=400,ocr=False,scale_factor=3.):
    import pypdfium2 as pdf
    # PDFium is not thread safe. Never use a document outside the lock.
    with _PDF_LOCK:
        doc=pdf.PdfDocument(raw)
        output=[]
        try:
            for i in range(min(len(doc),limit)):
                pg=doc[i]
                txt=pg.get_textpage().get_text_bounded().replace('\r','')
                if ocr and len(plain(txt))<60:
                    w,h=pg.get_size()
                    scale=min(scale_factor,4000/max(w,h))
                    bitmap=pg.render(scale=scale)
                    txt,conf=scan(bitmap.to_pil())
                    if conf<45:raise ValueError('low OCR confidence')
                output.append(txt)
                pg.close()
        finally:doc.close()
        return output


def content(path,raw,ocr=False):
    ext=PurePosixPath(path).suffix.lower()
    if ext=='.pdf':return '\n'.join(pages(raw,ocr=ocr))
    if ext=='.docx':return word(raw)
    if ext=='.dxf':return '\n'.join(drawing_text(raw))
    if ext=='.xlsx':
        return '\n'.join('### '+title+'\n'+'\n'.join(
            '|'.join('' if v is None else str(v) for v in row) for row in rows)
            for title,rows in sheets(raw).items())
    return raw.decode('utf-8-sig',errors='replace')


@dataclass(frozen=True)
class Item:
    name:str
    path:str
    size:int


def active(name):
    return not re.search('SUPERSEDED|CANCELLED|OBSOLETE|VOID|ARCHIVED|OTHER_SCOPE',name,re.I)


async def read_bounded(session,item):
    """Split large records in task-local scratch without touching the supplied file."""
    if item.size<=10_000_000:return await session.read_file(item.path)
    if item.size>80_000_000:raise ValueError('record too large')
    code=('import tempfile,json,os,sys,shutil\n'
          'root=tempfile.mkdtemp(prefix="proof-record-",dir="/tmp")\n'
          'with open(sys.argv[1],"rb") as f:\n'
          ' for i in range(10):\n'
          '  b=f.read(8000000)\n'
          '  if not b:break\n'
          '  with open(root+"/"+str(i),"xb") as s:s.write(b)\n'
          'print(root)')
    result=await session.exec('python3 -I -c '+shlex.quote(code)+' '+shlex.quote(item.path),60)
    root=result.get('output','').strip()
    if result.get('exit_code')!=0 or not re.fullmatch('/tmp/proof-record-[a-zA-Z0-9_-]+',root):
        raise ValueError('record chunking')
    buf=bytearray()
    paths=[root+'/'+str(i) for i in range((item.size+7_999_999)//8_000_000)]
    try:
        for path in paths:buf.extend(await session.read_file(path))
    finally:
        cleanup=('from pathlib import Path\nimport sys\n'
                 'for f in sys.argv[2:]:Path(f).unlink(missing_ok=True)\nPath(sys.argv[1]).rmdir()')
        await session.exec('python3 -I -c '+shlex.quote(cleanup)+' '+shlex.join([root,*paths]),15)
    if len(buf)!=item.size:raise ValueError('short read')
    return bytes(buf)


class Records:
    def __init__(self,items):
        self.items=items
        self.files={}
        self.texts={}

    @classmethod
    def from_disk(cls,root):
        items=[Item(p.name,str(p),p.stat().st_size) for p in sorted(Path(root).rglob('*'))
               if p.is_file() and not p.is_symlink() and 'output' not in p.parts]
        return cls(items)

    @classmethod
    async def inventory(cls,agent,base):
        code=('import pathlib,json,sys\np=pathlib.Path(sys.argv[1])\n'
              'print(json.dumps([(str(q.relative_to(p)),q.stat().st_size) for q in sorted(p.rglob("*")) '
              'if q.is_file() and not q.is_symlink() and "output" not in q.relative_to(p).parts '
              'and not any(x.startswith(".") for x in q.relative_to(p).parts)]))')
        out=await agent.session.exec('python3 -I -c '+shlex.quote(code)+' '+shlex.quote(base),40)
        if out.get('exit_code')!=0 or out.get('truncated'):
            raise ValueError('incomplete project inventory')
        return cls([Item(PurePosixPath(q).name,base+'/'+q,size) for q,size in json.loads(out['output'])
                    if not PurePosixPath(q).is_absolute() and '..' not in PurePosixPath(q).parts])

    def matches(self,pat):
        return [r for r in self.items if active(r.name) and re.search(pat,r.name,re.I)]

    def one(self,pat):
        candidates=self.matches(pat)
        if len(candidates)!=1:
            raise ValueError(f'expected one {pat}, found {len(candidates)}')
        return candidates[0]

    async def fetch(self,agent,patterns,max_total=90_000_000):
        chosen=[q for q in self.items if active(q.name) and
                any(re.search(pat,q.name,re.I) for pat in patterns)]
        if sum(q.size for q in chosen)>max_total or len(chosen)>250:
            raise ValueError('too much data for one project')
        for q in sorted(chosen,key=lambda r:r.name!='task.md'):
            if q.path not in self.files:
                data=await read_bounded(agent.session,q)
                if len(data)!=q.size:raise ValueError('truncated record')
                import file_versions
                self.files[q.path]=file_versions.observe(agent,q.path,data)
        return self

    def raw(self,key):
        match=self.one(key) if isinstance(key,str) else key
        if not active(match.name):
            raise ValueError('retired record')
        if match.path in self.files:
            return self.files[match.path]
        if os.name=='nt' and PurePosixPath(match.path).is_absolute():
            raise ValueError('uncached task record')
        if isinstance(self,LocalRecords):
            return Path(match.path).read_bytes()
        raise KeyError('not retrieved: '+match.name)

    def text(self,key,ocr=False):
        match=self.one(key) if isinstance(key,str) else key
        k=match.path,ocr
        if k not in self.texts:
            self.texts[k]=content(match.name,self.raw(match),ocr)
        return self.texts[k]

    def book(self,key):
        return sheets(self.raw(key))


class LocalRecords(Records):
    """For opt-in offline replay with an explicitly provided input directory."""
