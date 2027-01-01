"""Create office, CAD and text files from bounded data returned by a task.

No file paths are resolved by this renderer. All member names are ZIP names.
The only input to it is JSON. It never imports or runs a solver's program.
"""
import csv
import hashlib
import io
import json
from pathlib import PurePosixPath
import zipfile

from briefpaths import clean
import issue
import probe

LIMIT=8_000_000


def rows(obj):
    if not isinstance(obj,list) or not obj:raise ValueError('need data rows')
    if isinstance(obj[0],dict):
        names=list(obj[0])
        if not all(isinstance(d,dict) and set(d)==set(names) for d in obj):
            raise ValueError('record keys differ')
        obj=[names]+[[d[k] for k in names] for d in obj]
    if not isinstance(obj[0],list) or not 1<=len(obj[0])<=300:
        raise ValueError('missing headers')
    if len(obj)>75000 or any(not isinstance(r,list) or len(r)!=len(obj[0]) for r in obj):
        raise ValueError('row width or row count')
    if len(set(obj[0]))!=len(obj[0]) or not all(isinstance(k,str) and k.strip() for k in obj[0]):
        raise ValueError('distinct nonempty column labels required')
    if any(type(x) not in (str,int,float,bool,type(None)) for r in obj for x in r):
        raise ValueError('table cells must be scalars')
    return obj


def render(name,obj,forms=None):
    ext=PurePosixPath(name).suffix.lower()
    if ext in ('.csv','.tsv'):
        if isinstance(obj,str):
            obj=list(csv.reader(io.StringIO(obj,newline=''),delimiter='\t' if ext=='.tsv' else ',',strict=True))
        buf=io.StringIO(newline='')
        csv.writer(buf,lineterminator='\n',delimiter='\t' if ext=='.tsv' else ',').writerows(rows(obj))
        return buf.getvalue().encode('utf-8')
    if ext=='.json':
        if isinstance(obj,str):obj=json.loads(obj,object_pairs_hook=probe.unambiguous)
        return json.dumps(obj,ensure_ascii=False,allow_nan=False,indent=2).encode('utf-8')
    if ext in ('.md','.txt','.py','.ifc') and isinstance(obj,str):
        return obj.encode('utf-8')
    if ext in ('.docx','.pdf','.xlsx','.dxf'):
        if ext in ('.xlsx','.dxf') and not isinstance(obj,dict):
            raise ValueError('worksheet or drawing needs a structured object')
        import workbench
        if ext=='.xlsx':
            if 'fill_template' in obj:
                from form_issue import issue_form
                return issue_form(obj,forms or {})
            sheets=obj.get('sheets',obj)
            return workbench.schedule('schedule.xlsx',{'sheets':{k:rows(v) for k,v in sheets.items()}})
        if ext=='.dxf':
            if not isinstance(obj,dict) or not obj.get('entities'):raise ValueError('missing geometry')
            return workbench.drawing('drawing.dxf',obj)
        if isinstance(obj,str) and obj.strip():
            obj={'title':PurePosixPath(name).stem,'sections':[{'heading':'Engineering basis','paragraphs':obj.split('\n\n')}]}
        return workbench.report('note'+ext,obj)
    raise ValueError('use direct project tools for this format')


def inspect_bytes(blob):
    if type(blob) is not bytes or not 1<=len(blob)<=LIMIT:raise ValueError('archive size')
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        brief=probe.package(z,4)
        checks={q.filename:hashlib.sha256(z.read(q)).hexdigest() for q in z.infolist() if not q.is_dir() and q.file_size<=16*1024**2}
        if len(checks)!=sum(not q.is_dir() for q in z.infolist()):raise ValueError('large entry')
    return checks,brief


def assemble(doc,forms=None):
    payload=json.loads(doc,object_pairs_hook=probe.unambiguous)
    probe.finite(payload)
    if not isinstance(payload,dict) or not 1<=len(payload)<=80:
        raise ValueError('expected 1 to 80 named outputs')
    files={}
    names=set()
    total=0
    for name,obj in payload.items():
        if (len(name)>220 or name.startswith('/') or not clean(name) or name.casefold() in names
                or any(ord(c)<32 for c in name) or not name.strip() or name.strip()!=name):
            raise ValueError('unsafe, empty or duplicate relative name')
        names.add(name.casefold())
        try:
            raw=render(name,obj,forms)
            if not raw or len(raw)>LIMIT:raise ValueError('empty or large')
            total+=len(raw)
            if total>32_000_000:raise ValueError('package too large for the typed writer')
            probe.check_member(name,raw,4)
        except Exception as exc:
            raise ValueError(name+': '+type(exc).__name__+' '+str(exc)[:155]) from exc
        files[name]=raw
    blob=issue.bundle(files)
    checks,note=inspect_bytes(blob)
    if checks!={k:hashlib.sha256(v).hexdigest() for k,v in files.items()}:raise ValueError('member changed')
    return blob,checks,note
