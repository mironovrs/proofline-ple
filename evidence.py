"""Index issued records at run time, with pages and line ranges that remain auditable."""
from collections import Counter,defaultdict
from dataclasses import dataclass
from pathlib import PurePosixPath
import asyncio
import io
import math
import re
import time
import recordset as rs


STOP=set('the then and one any what are each case this them was all date from not when shall do does '
         'who how before whether they that have with can your will those for has you more about its our '
         'record records written here his their out per there them item items any where which been please '
         'memo note document review give needs save named put project what why draft need over what into '
         'pdf csv xlsx docx dxf txt file files filesystem output est may first second tell only'.split())
SUFFIXES={'.csv','.tsv','.docx','.xlsx','.xlsm','.dxf','.txt','.md','.pdf','.json','.png','.jpeg',
          '.jpg','.log','.eml','.rtf','.xml','.html','.yaml','.yml','.inp','.dat','.out'}


def words(text):
    return [t for t in re.findall(r'[a-z]{2,}|[0-9]{2,}',text.casefold())
            if t not in STOP and (len(t)>2 or t.isdigit())]


def rank(query,texts,k1=1.35,b=.65):
    """Okapi BM25 on token counts. Prefer matching project codes to boilerplate."""
    counts=[Counter(words(s)) for s in texts]
    query=Counter(words(query))
    df=Counter(t for c in counts for t in c if t in query)
    n=len(counts)
    avg=max(1,sum(c.total() for c in counts)/max(1,n))
    weights={w:math.log1p((n-f+.5)/(f+.5))*(1+math.log(query[w]))*
             (1.35 if w.isdigit() and len(w)>=3 else 1.) for w,f in df.items()}
    result=[]
    for c in counts:
        denom=k1*(1-b+b*c.total()/avg)
        result.append(sum(weights[t]*v*(1+k1)/(v+denom) for t,v in c.items() if t in weights))
    return result


def selection(records,prompt):
    files=[f for f in records.items if rs.active(f.path) and f.size<=9_900_000 and f.size>0
           and (PurePosixPath(f.path).suffix.lower() in SUFFIXES or
                f.name in {'controlDict','fvSchemes','fvSolution','p_rgh','snappyHexMeshDict','blockMeshDict'}) and
           not re.search(r'(^|/)(?:\.[^/]*|node_modules|__pycache__)(?:/|$)',f.path)]
    scores=rank(prompt,[r.name+' '+str(PurePosixPath(r.path).parent)[-85:] for r in files])
    for i,r in enumerate(files):
        if r.name.lower() in prompt.lower():scores[i]+=200
        if re.search(r'form|template|criteria|procedure|standards|addendum|RFI-|transmittal|register|checklist',r.name,re.I):
            scores[i]+=2
        if re.search(r'sample|example|pricing|obsolete|historic|archive|billing|superseded',r.name,re.I):
            scores[i]-=3
    return [r for _,r in sorted(zip(scores,files),key=lambda p:(-p[0],p[1].size,p[1].path))]


def blocks(name,raw):
    ext=PurePosixPath(name).suffix.lower()
    if ext=='.pdf':
        pages=rs.pages(raw,limit=175)
        if sum(len(rs.plain(s)) for s in pages)<40*len(pages) and len(pages)<=15:
            try:pages=rs.pages(raw,limit=15,ocr=True,scale_factor=2.5)
            except ValueError:pass
        for i,page in enumerate(pages,1):
            yield f'p.{i}',page
    elif ext in {'.xlsx','.xlsm'}:
        book=rs.workbook(raw)
        try:
            for tab in book:
                if (tab.max_column or 0)>512 or (tab.max_row or 0)>80000:continue
                batch=[]
                for i,row in enumerate(tab.iter_rows(values_only=True),1):
                    line=' | '.join('' if x is None else str(x) for x in row).strip(' |')
                    if line:batch.append(str(i)+'  '+line)
                    if i%18==0 and batch:
                        yield tab.title,'\n'.join(batch)
                        batch=[]
                    if i>=12000:break
                if batch:yield tab.title,'\n'.join(batch)
        finally:book.close()
    elif ext in {'.png','.jpg','.jpeg'}:
        from PIL import Image
        im=Image.open(io.BytesIO(raw))
        if im.width*im.height<36_000_000:
            im.thumbnail((3400,3400))
            value,confidence=rs.scan(im.convert('RGB'),11)
            if confidence>=32:yield f'OCR {confidence}%',value
    elif ext=='.eml':
        import email
        from email.policy import default
        mail=email.message_from_bytes(raw,policy=default)
        body=mail.get_body(preferencelist=('plain','html'))
        if body:yield str(mail['date']),str(mail['subject'])+'\n'+body.get_content()
    else:
        text=rs.content(name,raw)
        lines=text.splitlines()
        for i in range(0,len(lines),32):
            yield f'L{i+1}–{min(len(lines),i+32)}','\n'.join(lines[i:i+32])


@dataclass
class Passage:
    ref:str
    title:str
    location:str
    data:str
    pos:int

    def show(self):
        return f'[{self.ref}] {self.title} · {self.location}\n{self.data}'


class Index:
    def __init__(self):
        self.items=[]
        self.titles={}
        self.errors=[]
        self.bytes=0

    def insert(self,name,locs):
        tag='R'+str(len(self.titles)+1)
        n=0
        for loc,txt in locs:
            clean='\n'.join(rs.plain(v) for v in txt.splitlines() if v.strip())
            if not clean:continue
            for start in range(0,len(clean),1440):
                passage=clean[max(0,start-85):start+1440]
                self.items.append(Passage(tag,name,loc,passage,len(self.items)))
                self.titles[tag]=name
                n+=len(passage)
                if n>=200000:break
            if n>=200000:break
        return tag if n else None

    def read(self,f,raw,title=None):
        try:return self.insert(title or f.name,blocks(f.name,raw))
        except Exception as e:self.errors.append((f.name,type(e).__name__))

    def aligned(self,issued):
        """A search result and a memo must share one identifier namespace.

        A different order of ingestion, a missing OCR page or an extra
        attachment must never silently change an existing citation. Unknown
        titles receive new tags. Duplicate names need path disambiguation.
        """
        if (len(set(issued.values()))!=len(issued) or
                any(not re.fullmatch('R[1-9][0-9]*',k) for k in issued.values())):
            raise ValueError('invalid record dictionary')
        counts=Counter(self.titles.values())
        used=set(issued.values())
        next_id=1
        out=Index()
        mapping={}
        for key,title in self.titles.items():
            if counts[title]>1:
                out.errors.append((title,'Ambiguous title'))
                continue
            tag=issued.get(title)
            if not tag:
                while 'R'+str(next_id) in used:next_id+=1
                tag='R'+str(next_id)
                used.add(tag)
            out.titles[tag]=title
            mapping[key]=tag
        for p in self.items:
            if p.ref not in mapping:continue
            tag=mapping[p.ref]
            if out.titles[tag]!=p.title:raise ValueError('source index mismatch')
            # The bracketed keys on passage headers belong to this session.
            # Preserve text from earlier documents as literal observations only.
            body=re.sub(r'\[(R[1-9][0-9]*)\]',r'(embedded \1)',p.data)
            out.items.append(Passage(tag,p.title,p.location,body,p.pos))
        out.errors.extend(self.errors)
        out.bytes=self.bytes
        return out

    def search(self,question,limit=28000,refs=None,diverse=True):
        candidates=[p for p in self.items if not refs or p.ref in refs]
        if not candidates or limit<=0:return ''
        scores=rank(question,[p.data+' '+p.title+' '+p.location for p in candidates])
        # Each successive block from the same document pays a redundancy penalty.
        seen=Counter()
        group=defaultdict(list)
        for s,p in sorted(zip(scores,candidates),key=lambda r:(-r[0],r[1].pos)):
            weight=(1.+seen[p.ref]*.45)**(.8 if diverse else .15)
            group[p.ref].append(((s+.01)/weight,p))
            seen[p.ref]+=1
        ordered=sorted((r for g in group.values() for r in g),key=lambda r:(-r[0],r[1].pos))
        picked=[]
        for _,p in ordered:
            txt=p.show()
            if len(txt)<=limit:
                picked.append(p)
                limit-=len(txt)+2
            elif not picked and limit>250:
                return txt[:limit]
            if limit<140:break
        return '\n\n'.join(p.show() for p in sorted(picked,key=lambda r:r.pos))

    def catalog(self,limit=6000):
        return '\n'.join(f'[{k}] {v}' for k,v in self.titles.items())[:limit]


async def collect(agent,records,prompt,selected=(),max_docs=55,max_bytes=62_000_000,seconds=120):
    idx=Index()
    files=selection(records,prompt)
    names=Counter(f.name for f in files)
    data={f.path:i for i,f in enumerate(selected)}
    files.sort(key=lambda f:data.get(f.path,len(data)))
    start=time.monotonic()
    pictures=0
    for f in files[:max_docs]:
        if idx.bytes+f.size>max_bytes:continue
        if time.monotonic()-start>seconds:break
        if re.search(r'\.(?:jpg|jpeg|png)$',f.name,re.I):
            pictures+=1
            if pictures>7:continue
        try:
            import file_versions
            raw=await file_versions.read(agent,f.path)
            if len(raw)!=f.size:raise ValueError('incomplete')
            idx.bytes+=len(raw)
            records.files[f.path]=raw
            title=f.name if names[f.name]==1 else '/'.join(PurePosixPath(f.path).parts[-3:])
            await asyncio.to_thread(idx.read,f,raw,title)
        except Exception as e:idx.errors.append((f.name,type(e).__name__))
    return idx


def codes(text):
    return set(re.findall(r'\[(R[0-9]+)\]',text))


def register_citations(text,shown,issued,idx):
    """Allow citations only to labels supplied in the review packet."""
    tags=codes(text)
    if tags-codes(shown):return False
    names={k:v for v,k in issued.items()}
    if len(issued)!=len(names):return False
    pending={}
    for k in tags:
        title=idx.titles.get(k,names.get(k))
        if not title or names.get(k,title)!=title or issued.get(title,k)!=k:return False
        pending[title]=k
    if len(pending)!=len(tags):return False
    for title,k in sorted(pending.items(),key=lambda item:int(item[1][1:])):
        issued[title]=k
    return True


def numbers(text):
    return {float(x.replace(',','')) for x in
            re.findall(r'(?<![\d.,])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?',text)
            if len(x)<20}


def unsupported(text,evidence):
    """Review candidates, not a proof of factual entailment. Ignore common list indices."""
    from reportcheck import Register
    vals=numbers(text)-numbers(evidence)
    typed=Register(evidence).compare(text)[1]
    return (sorted(typed)+sorted(v for v in vals if v>10 or v%1))[:60]
