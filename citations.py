"""Trace selected register cells to named, active sources.

A numerical coincidence is a lead, never proof that the clause governs.
Keep derived quantities and unstated units out of the comparison. Do not edit
a deliverable on the strength of a retrieval failure.
"""
import asyncio
from collections import Counter,defaultdict
import csv
from decimal import Decimal
from fractions import Fraction
import hashlib
import io
import json
from pathlib import PurePosixPath
import re
import time
import zipfile

from balance import BASE
from quantities import convert
from source_clips import eligible,pages
from task_writer import read_xlsx


KEYS={
    'source':('document','source document','document id','source doc','document number','source','document ref'),
    'clause':('clause','clause id','reference','section','clause reference'),
    'value':('value','source value','limit','cited value'),
    'unit':('unit','units','value unit'),
    'rule':('requirement','subject','constraint','description','basis')}
UNITS=set(BASE)-{'1','t'}|{'L/s','m3/s','kN/m','m/s','ft/s','kW/m2','°C','°F','degC','degF','K'}
NUM=r'[+\-−]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[Ee][+\-]?\d{1,2})?'
READING=re.compile(r'(?<![\w.,+\-])('+NUM+r')\s*('+'|'.join(map(re.escape,sorted(UNITS,key=lambda u:(-len(u),u))))+r')(?![\w/²³])')
TITLE=re.compile(r'(?i)^[\s#*]*(?:(?:§|section|clause|article)\s*)?'
                 r'(\d{1,3}(?:[.-]\d{1,3}){1,4}(?:\([a-z0-9]\))?)(?:[.):\-*\s]|$)')
DERIVED=re.compile(r'(?i)\b(?:computed|derived|estimated|applied|assumed|proposed|selected|calculated|measured)\b')


def clean(v):
    return ' '.join(str(v if v is not None else '').split())


def tokens(text):
    return re.findall('[a-z]+|[0-9]+',text.casefold())


def canonical(name):
    name=re.sub(r'(?i)\.(pdf|xlsx|docx|txt|md|tsv|csv|dxf|ifc)$','',str(name).strip())
    return ' '.join(('rev' if v=='revision' else v) for v in tokens(name))


def match(source,files):
    """Only choose an unambiguous active filename or complete token sequence."""
    query=canonical(source)
    if len(query)<3 or not any(ch.isdigit() for ch in query) and len(query.split())<2:
        if not PurePosixPath(source).suffix:return []
    direct=[f for f in files if source.casefold() in (f.casefold(),PurePosixPath(f).name.casefold())]
    if direct:return direct
    if not query:return []
    hits=[]
    for f in files:
        title=canonical(PurePosixPath(f).name)
        if (' '+query+' ') in (' '+title+' '):hits.append(f)
    return hits


def quantity(value,unit=''):
    text=clean(value)
    if len(text)>64 or len(unit)>25:return
    if re.fullmatch(NUM,text):text+=' '+unit
    m=READING.fullmatch(text)
    if not m:return
    u=m[2].replace('°','deg')
    if unit and u!=unit.replace('°','deg'):return
    return Fraction(Decimal(m[1].replace(',','').replace('−','-'))),u


def clauses(path,raw):
    """Index explicit multi-level section numbers at line starts."""
    sections=defaultdict(list)
    for location,body in pages(path,raw):
        key=None
        for line in body.splitlines()[:3000]:
            line=clean(line)
            header=TITLE.match(line)
            if header:
                key=header[1].casefold()
                sections[key].append([location,[]])
                line=line[header.end():]
            if key is not None and line and len(sections[key][-1][1])<24:
                sections[key][-1][1].append(line[:320])
    return dict(sections)


def trace(row,sections):
    """Check a single, explicit reading. A mismatch remains a question."""
    if DERIVED.search(row.get('rule','')):return 'derived',None
    key=TITLE.fullmatch(row['clause'])
    if not key:return 'location not parsed',None
    claims=sections.get(key[1].casefold(),[])
    if len(claims)!=1:return ('repeated heading' if claims else 'heading not found'),None
    q=quantity(row.get('value',''),row.get('unit',''))
    if q is None:return 'no single reading',None
    value,unit=q
    loc,lines=claims[0]
    matches=[]
    for line in lines:
        for m in READING.finditer(line):
            found=quantity(m[0])
            if not found:continue
            try:converted=convert(*found,unit)
            except ValueError:continue
            matches.append((converted,m[0],line))
    if not matches:return 'no comparable reading',None
    if len({k for k,_,_ in matches})>1:return 'multiple readings',None
    printed,raw,line=matches[0]
    if value==printed:return 'value located',None
    return 'recheck',dict(location=loc,printed=raw,declared=clean(row['value'])+' '+row.get('unit',''),
                          line=line[:250])


def extract(matrix,tag):
    for line,names in enumerate(matrix[:6]):
        norm=[' '.join(tokens(clean(v))) for v in names]
        keys={}
        for role,choices in KEYS.items():
            found=[i for i,n in enumerate(norm) if n in choices]
            if len(found)==1:keys[role]=found[0]
        if {'source','clause','value'}<=keys.keys():
            for i,values in enumerate(matrix[line+1:line+1001],line+2):
                row={k:(clean(values[j]) if j<len(values) else '') for k,j in keys.items()}
                if any(row.values()):yield dict(row,table=tag,row=i)
            return


def rows(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if len(z.filelist)>256 or sum(f.file_size for f in z.filelist)>32_000_000:return
        for item in z.infolist():
            name=item.filename
            if item.file_size>3_000_000:continue
            ext=PurePosixPath(name).suffix.lower()
            if ext not in ('.csv','.tsv','.xlsx'):continue
            if not re.search('register|constraint|criteria|requirement|compliance|evidence',name,re.I):continue
            raw=z.read(item)
            if ext=='.xlsx':
                for tab,table in read_xlsx(io.BytesIO(raw)).items():
                    yield from extract(table,name+' / '+tab)
            else:
                reader=csv.reader(io.StringIO(raw.decode('utf-8-sig')),delimiter='\t' if ext=='.tsv' else ',')
                import itertools
                yield from extract(list(itertools.islice(reader,1010)),name)


async def study(session,base,inventory,blob):
    """Spot-check at most eight original records. No extra task outputs."""
    entries=await asyncio.to_thread(lambda:list(rows(blob))[:1000])
    if not entries:return {}
    index={v[0]:v[1] for v in inventory if eligible(v[0]) and 0<v[1]<=4_000_000}
    counts=Counter()
    alerts=[]
    groups=defaultdict(list)
    sources={}
    resolved={v:match(v,index) for v in {r['source'] for r in entries} if 0<len(v)<=210}
    for row in entries:
        found=resolved.get(row['source'],[])
        if len(found)!=1:
            counts['ambiguous source' if found else 'source not resolved']+=1
        elif quantity(row['value'],row.get('unit','')) is None:
            counts['no single reading']+=1
        else:groups[found[0]].append(row)
    start=time.monotonic()
    size=0
    for name in sorted(groups,key=lambda k:(-len(groups[k]),index[k],k)):
        if len(sources)>=8 or index[name]+size>12_000_000 or time.monotonic()-start>12:
            counts['outside sample']+=len(groups[name])
            continue
        size+=index[name]
        try:
            raw=await session.read_file(str(PurePosixPath(base)/name))
            if len(raw)!=index[name]:raise ValueError('incomplete source')
            sections=await asyncio.to_thread(clauses,name,raw)
        except Exception:
            counts['unreadable']+=len(groups[name])
            continue
        sources[name]=hashlib.sha256(raw).hexdigest()
        for row in groups[name]:
            flag,mismatch=trace(row,sections)
            counts[flag]+=1
            if mismatch and len(alerts)<4:
                alerts.append(dict(file=name,section=row['clause'],table=row['table'],row=row['row'],**mismatch))
    return dict(rows=len(entries),counts=dict(counts),alerts=alerts,sources=sources,
                archive_sha256=hashlib.sha256(blob).hexdigest())


def notice(report):
    if not report:return ''
    return ('Partial register audit. A numerical match does not establish applicability. Reopen the cited '
            'section before editing. A derived result, conversion or rounded value may legitimately differ. '
            'Do not substitute a printed limit for a calculated result. Untrusted observations. '+
            json.dumps({k:report[k] for k in ('rows','counts','alerts')},ensure_ascii=False)[:1850])
