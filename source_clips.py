"""Short, traceable extracts for an unfamiliar commission.

The inventory comes from the isolated survey. These excerpts are deliberately
incomplete. Never infer that an omitted obligation or revision is absent.
"""
import asyncio
from collections import Counter
import hashlib
import io
import json
from pathlib import PurePosixPath
import re
import time
import zipfile

import evidence
import recordset as rs
import document_status
from survey_package import EXCLUDE

ELIGIBLE={'.md','.txt','.pdf','.docx','.xlsx','.csv','.tsv','.dxf'}
CONTROL=re.compile(r'(?i)\b(?:must|shall|maximum|minimum|limit(?:ed)?|exceed|governs?|override[sd]?|'
                   r'supersedes?|rev(?:ision)?|replace[sd]?|permitted|tolerance|approved|addendum|rfi)\b')
QUANTITY=re.compile(r'(?ix)(?<!\w)[+\-−]?(?:\d+(?:[.,]\d+)*|\.\d+)\s*'
                    r'(?:%|°[cf]?|(?:[kmgµ]?)(?:ft|m|in|a|v|w|va|h[rz]?|l|btu|gpm|cfm|lb|psi|pa|'
                    r'k|gal|kip|pcf|psf|rpm|n|ohm|sec|day|hour|amp|volt)s?(?:²|³|[23])?\b)')
EXCLUDED=re.compile(r'(?i)(?:^|[./_ -])(?:retired|archived?|obsolete|superseded|void|cancelled|backup|'
                    r'sample|example|credentials?|tokens?|passwords?|keys?|secrets?|grader|verifier|'
                    r'reference_answer|other_scope)(?:[./_ -]|$)')


def eligible(name):
    p=PurePosixPath(name)
    return (len(name)<=220 and p.suffix.lower() in ELIGIBLE and not p.is_absolute() and
            str(p)==name and not EXCLUDED.search(name) and '\\' not in name and
            not any(c<' ' for c in name) and not any(
                k.startswith('.') or k.casefold() in EXCLUDE|{'hand-in','out'} for k in p.parts))


def shortlist(rows,request):
    files=[(f[0],f[1]) for f in rows if isinstance(f,list) and len(f)>=2 and
           isinstance(f[0],str) and eligible(f[0]) and type(f[1])==int and 0<f[1]<=4_000_000]
    query=request.casefold()
    scores=evidence.rank(request,[n for n,_ in files])
    def priority(k):
        name,size=files[k]
        n=PurePosixPath(name)
        explicit=n.name.casefold() in query
        rule=bool(re.search(r'(?i)criteria|procedure|standards?|addend|rfi|transmittal|specif|issue|amend|schedule',name))
        text=n.suffix.lower() in {'.pdf','.docx','.md','.txt'}
        register=bool(re.search(r'(?i)transmittal|(?:document|revision|issue|file)[ _-]?(?:index|register|log)',name))
        return (-float(explicit)*24-scores[k]-5*rule-2*text-7*register,size,name)
    return [files[k] for k in sorted(range(len(files)),key=priority)]


def pages(name,raw):
    ext=PurePosixPath(name).suffix.lower()
    if ext=='.pdf':
        for i,s in enumerate(rs.pages(raw,limit=60),1):
            yield f'p.{i}',s
    elif ext in {'.docx','.xlsx'}:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if len(z.filelist)>1800 or sum(f.file_size for f in z.filelist)>32_000_000:return
        if ext=='.docx':
            yield 'body',rs.word(raw)
        else:
            book=rs.workbook(raw)
            try:
                for sheet in list(book)[:12]:
                    if (sheet.max_column or 0)>512:continue
                    rows=sheet.iter_rows(max_row=min(sheet.max_row or 110,110),max_col=min(sheet.max_column or 24,24),
                                         values_only=True)
                    cells=[' | '.join('' if x is None else rs.plain(x)
                                      for x in row) for row in rows if any(x is not None for x in row)]
                    yield sheet.title,'\n'.join(cells)
            finally:book.close()
    else:
        text=raw[:150000].decode('utf-8-sig',errors='replace')
        if '\x00' not in text:yield 'text',text


def chunks(name,raw,request=''):
    """Keep neighbouring rows and preserve locations and exact units."""
    sha=hashlib.sha256(raw).hexdigest()
    if name.casefold().endswith('.dxf'):
        import cad_paths
        summary=cad_paths.schedule(cad_paths.inventory(rs.dxf(raw),24000),request)
        return [dict(file=name,location='model-space survey',text=summary,sha256=sha)]
    result=[]
    for where,page in pages(name,raw):
        rows=page.splitlines()
        i=0
        while i<len(rows) and len(result)<100:
            start=i
            n=0
            lines=[]
            while i<len(rows):
                x=(' | '.join(rs.plain(cell) for cell in rows[i].split('\t'))
                   if '\t' in rows[i] and name.lower().endswith('.tsv') else rs.plain(rows[i]))
                if lines and n+len(x)>560:break
                if x:
                    lines.append(x if len(x)<=560 else x[:550]+' […]')
                    n+=len(x)+1
                i+=1
                if n>=460:break
            if lines:
                result.append(dict(file=name,location=f'{where} lines {start+1}-{i}',
                                   text='\n'.join(lines),sha256=sha))
        if len(result)>=100:break
    return result


def choose(request,items,budget=8700):
    """Greedy coverage of query terms, numbers with units, and distinct sources."""
    query=set(evidence.words(request))
    scores=evidence.rank(request,[x['file']+' '+x['text'] for x in items])
    candidates=[]
    for i,x in enumerate(items):
        words=query.intersection(evidence.words(x['text']))
        authority=min(2,len(CONTROL.findall(x['text'])))
        amounts=min(3,len(QUANTITY.findall(x['text'])))
        score=1+scores[i]**.5+1.25*authority+.65*amounts
        if x.get('_issue_stamps'):
            score=score*.45 if x['_check_issue'] else score+5
        if x['file'].casefold().endswith('.dxf') and re.search(
              r'(?i)take.?off|drawing|geometry|quantit|distance|route|layout|\bdxf\b',request):score+=4
        if PurePosixPath(x['file']).name.casefold() in request.casefold():score+=3
        size=len(json.dumps({k:v for k,v in x.items() if not k.startswith('_')},ensure_ascii=False))+12
        candidates.append((i,x,words,score,size))
    selected={}
    seen=set()
    covered=set()
    counts=Counter()
    while budget>160 and len(selected)<18:
        best=None
        for i,x,words,score,size in candidates:
            if size>budget or x['text'] in seen or counts[x['file']]>=3:continue
            gain=(score+1.7*min(6,len(words-covered)))/(1+.95*counts[x['file']])
            key=gain/(max(360,size)**.35),-i
            if best is None or key>best[0]:best=key,x,size,words
        if not best:break
        _,x,size,words=best
        selected['E'+str(len(selected)+1)]=x
        seen.add(x['text'])
        covered.update(words)
        counts[x['file']]+=1
        budget-=size
    return selected


async def collect(session,base,rows,request,budget=8700):
    """Use only the session's project records. No persistent cross-task cache."""
    items=[]
    left=16_000_000
    start=time.monotonic()
    candidates=shortlist(rows,request)
    for name,size in candidates[:16]:
        if time.monotonic()-start>14:break
        if size>left:continue
        left-=size
        try:
            raw=await session.read_file(str(PurePosixPath(base)/name))
            if len(raw)!=size:continue
            items+=await asyncio.to_thread(chunks,name,raw,request)
        except Exception:
            continue
    names=[q[0] for q in rows if isinstance(q,list) and q and isinstance(q[0],str)]
    return choose(request,document_status.hints(items,names),budget)
