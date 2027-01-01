"""Read back delivered bytes in the task container. Standard library only."""
import ast
import csv
import hashlib
import io
import json
import math
import re
from pathlib import Path
import stat
import sys
import zipfile
import xml.etree.ElementTree as ET


def finite(value):
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("nonfinite numeric value")
    if isinstance(value, dict):
        for v in value.values():
            finite(v)
    if isinstance(value, list):
        for v in value:
            finite(v)


def unambiguous(pairs):
    out={}
    for k,v in pairs:
        if k in out:raise ValueError('duplicate JSON key '+k[:90])
        out[k]=v
    return out


def directory(z,cap):
    entries=[q for q in z.infolist() if not q.is_dir()]
    if not entries or len(entries)>8192 or sum(q.file_size for q in entries)>cap:
        raise ValueError('empty or oversized container')
    names=set()
    for q in entries:
        parts=q.filename.split('/')
        if (any(x in ('','..','.') for x in parts) or '\\' in q.filename
                or ':' in parts[0] or stat.S_ISLNK(q.external_attr>>16)
                or q.filename.casefold() in names):
            raise ValueError('ambiguous path, duplicate or symlink: '+q.filename[:100])
        names.add(q.filename.casefold())
    return entries


def text_summary(ext,text,level):
    if not text.strip():raise ValueError('whitespace only')
    if ext=='.py':
        ast.parse(text)
        return 'syntax'
    if ext=='.json':
        obj=json.loads(text,object_pairs_hook=unambiguous if level>=3 else dict)
        if level>=3:finite(obj)
        return type(obj).__name__+(f'[{len(obj)}]' if isinstance(obj,(dict,list)) else '')
    if ext in ('.csv','.tsv'):
        delim=',' if ext=='.csv' else '\t'
        rows=csv.reader(io.StringIO(text,newline=''),delimiter=delim,strict=True)
        header=next(rows)
        count=0
        for row in rows:
            if not row:continue
            count+=1
            if level>=3 and len(row)!=len(header):
                raise ValueError(f'ragged row {rows.line_num}')
            if level>=3 and any(x.strip().lower() in {'nan','inf','-inf','+inf','#ref!','#div/0!','#num!'} for x in row):
                raise ValueError(f'check numeric values in row {rows.line_num}')
        return f'{count} data rows, {len(header)} columns'
    return f'{len(text)} chars'


def office_summary(z,ext,level):
    main={'.xlsx':'xl/workbook.xml','.docx':'word/document.xml','.pptx':'ppt/presentation.xml'}[ext]
    directory(z,128*1024**2)
    if z.testzip():raise ValueError('OOXML CRC mismatch')
    def tree(name):
        blob=z.read(name)
        if b'<!DOCTYPE' in blob or b'<!ENTITY' in blob:raise ValueError('unexpected XML declaration')
        return ET.fromstring(blob)
    tree('[Content_Types].xml')
    root=tree(main)
    if level>=3 and ext=='.xlsx':
        tabs=[node.get('name','') for node in root.iter() if node.tag.endswith('}sheet')]
        for name in z.namelist():
            if re.fullmatch(r'xl/worksheets/[^/]+\.xml',name):
                for cell in tree(name).iter():
                    if cell.tag.endswith('}c') and cell.get('t')=='e':
                        raise ValueError(f"{name} error cell {cell.get('r')}")
        return 'Sheets '+' / '.join(tabs)[:160]
    if ext=='.docx':
        size=sum(len(n.text or '') for n in root.iter() if n.tag.endswith('}t'))
        return f'Word body {size} chars'
    return 'OOXML container'


def check_member(name,data,level):
    ext=Path(name).suffix.lower()
    if ext in ('.json','.csv','.tsv','.md','.txt','.py'):
        return text_summary(ext,data.decode('utf-8-sig'),level)
    if ext in ('.xlsx','.pptx','.docx'):
        with zipfile.ZipFile(io.BytesIO(data)) as book:return office_summary(book,ext,level)
    if ext=='.ifc' and (b'ISO-10303-21;' not in data[:4096] or b'END-ISO-10303-21;' not in data[-4096:]):
        raise ValueError('incomplete STEP envelope')
    if ext=='.pdf' and (not data.startswith(b'%PDF-') or b'%%EOF' not in data[-2048:]):
        raise ValueError('incomplete PDF envelope')
    if ext=='.dxf' and not data.startswith(b'AutoCAD Binary DXF') and not re.search(rb'\bEOF\s*$',data[-256:]):
        raise ValueError('DXF missing EOF')
    return f'{len(data)} B'


def package(z,level):
    entries=directory(z,256*1024**2)
    notes=[]
    for q in entries:
        try:
            if q.file_size>16*1024**2 or level<3:
                # Verify CRC without allocating the whole file.
                with z.open(q) as f:
                    while f.read(1024**2):pass
                summary='CRC only'
            else:
                summary=check_member(q.filename,z.read(q),level)
            notes.append(q.filename+' '+summary)
        except Exception as exc:
            raise ValueError(q.filename[:80]+': '+str(exc)[:108]) from exc
    return f'{len(entries)} files. '+', '.join(notes)[:560]


def contents_key(path):
    """Compare small packages independent of ZIP order, timestamps and compression.

    An advisory identity test, never evidence of a correct or incorrect design.
    No OOXML relations are followed and no archive is extracted.
    """
    p=Path(path)
    if p.suffix.lower() not in {'.zip','.docx','.xlsx','.pptx'}:return ''
    try:
        with zipfile.ZipFile(p) as z:
            parts=directory(z,24*1024**2)
            if len(parts)>1600:return ''
            office=p.suffix.lower()!='.zip'
            rows=[]
            for entry in parts:
                if office and entry.filename in ('docProps/core.xml','docProps/app.xml'):continue
                h=hashlib.sha256()
                with z.open(entry) as stream:
                    while data:=stream.read(1<<16):h.update(data)
                rows.append([entry.filename,h.hexdigest()])
        if not rows:return ''
        return hashlib.sha256(json.dumps(sorted(rows)).encode()).hexdigest()
    except Exception:return ''


def opening(paths):
    """Fingerprint only existing, explicitly named project delivery paths."""
    records={}
    remaining=24*1024**2
    for path in paths[:12]:
        p=Path(path)
        try:
            if not p.is_absolute() or p.resolve()!=p or not p.is_file():continue
            info=p.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or
                  info.st_size>min(8*1024**2,remaining)):continue
            if not info.st_size and p.suffix.lower() not in ('.py','.ifc'):continue
            remaining-=info.st_size
            raw=p.read_bytes()
            if len(raw)!=info.st_size:continue
            records[path]=dict(sha=hashlib.sha256(raw).hexdigest(),body=contents_key(p))
        except (OSError,ValueError,RuntimeError):continue
    return records


def same_at_start(start,now):
    """Report exact equality before considering container-level equivalence."""
    matches={}
    for name,current in now.items():
        old=start.get(name)
        if not old or not current.get('ok'):continue
        if old.get('sha') and current.get('sha')==old['sha']:
            matches[name]='same file bytes'
        elif old.get('body') and current.get('body')==old['body']:
            matches[name]='same extracted content'
    return matches


def inspect(path, level=4):
    p = Path(path)
    try:
        info = p.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("expected regular file")
        if not level:
            return {"ok": True}
        if not info.st_size:
            raise ValueError("empty")
        if level == 1:
            return {"ok": True}
        if info.st_size > 256 * 1024**2:
            raise ValueError("too large for automatic review")
        with p.open('rb') as f:
            h = hashlib.sha256()
            for block in iter(lambda: f.read(1024 * 1024), b""):
                h.update(block)
            digest = h.hexdigest()
        ext = p.suffix.lower()
        note = "bytes only"
        if ext == ".zip":
            with zipfile.ZipFile(p) as z:note=package(z,level)
        elif ext in (".xlsx", ".docx", ".pptx"):
            with zipfile.ZipFile(p) as z:note=office_summary(z,ext,level)
        elif ext == ".pdf":
            with p.open("rb") as f:
                if not f.read(8).startswith(b"%PDF-"):
                    raise ValueError("missing PDF header")
                f.seek(max(0, info.st_size - 2048))
                if b"%%EOF" not in f.read():
                    raise ValueError("missing PDF trailer")
            note = "PDF envelope only"
        elif ext == ".ifc":
            with p.open("rb") as f:
                if b"ISO-10303-21;" not in f.read(4096):
                    raise ValueError("missing STEP header")
                f.seek(max(0, info.st_size - 4096))
                if b"END-ISO-10303-21;" not in f.read():
                    raise ValueError("missing STEP trailer")
            note = "STEP envelope only, verify geometry separately"
        elif ext in (".py", ".json", ".csv", ".tsv", ".md", ".txt") and info.st_size < 16 * 1024**2:
            text = p.read_text(encoding="utf-8-sig")
            note=text_summary(ext,text,level)
        result=dict(ok=True, sha=digest, check=note, size=info.st_size)
        if path in globals().get('CONTENT_KEYS',()) and info.st_size<=8*1024**2:
            result['body']=contents_key(p)
        contract=globals().get('CHECKLIST',{}).get(str(path))
        if contract:
            try:result['contract_review']=globals()['review_contract'](path,contract)
            except Exception:result['contract_review']=['Check the requested labels manually.']
        return result
    except Exception as exc:
        return dict(ok=False, issue=f"{type(exc).__name__} {str(exc)[:155]}")


if __name__ == "__main__":
    if globals().get('OPENING_ONLY',False):
        print(json.dumps(opening(sys.argv[1:])))
    else:
        print(json.dumps({p: inspect(p) for p in sys.argv[1:]}))
