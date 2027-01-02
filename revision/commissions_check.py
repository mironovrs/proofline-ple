"""Score the finished archive outside the actor and task environment.

Failures count as zero. A valid summary is assessed against the mathematically
expected totals and identity, never against a sum copied from the delivery.
"""
import csv
import io
import json
import math
import zipfile


def checked_json(seq):
    if len(dict(seq))!=len(seq):raise ValueError('duplicate key')
    return dict(seq)


def expected(job):
    rows=job.reference
    return dict(total=math.fsum(r[job.total] for r in rows),
                governing=min(rows,key=lambda r:(-r[job.binding],r['equipment_id']))['equipment_id'])


def close(x,y):
    if isinstance(x,bool) or not isinstance(x,(int,float,str)):return False
    try:
        v=float(x)
        return math.isfinite(v) and abs(v-y)<=.001000000001
    except (ValueError,TypeError,OverflowError):
        return False


def assess(job,payload):
    result={k:0 for k in ('present','readable','members','fields','ids','numbers','summary','pass')}
    result.update(matched_cells=0,cells=len(job.reference)*(len(job.reference[0])-1))
    if type(payload)!=bytes or not 1<=len(payload)<=3_000_000:return result
    result['present']=1
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as z:
            names=z.namelist()
            if len(names)>80 or len(set(names))!=len(names) or sum(t.file_size for t in z.infolist())>5_000_000:
                return result
            if z.testzip() is not None:return result
            result['readable']=1
            if {n for n in names if not n.endswith('/')}!={job.detail,job.receipt}:return result
            result['members']=1
            a=z.read(job.detail)
            b=z.read(job.receipt)
        table=csv.DictReader(io.StringIO(a.decode('utf-8-sig'),newline=''),strict=True)
        if sorted(table.fieldnames or [])!=sorted(job.reference[0]):return result
        data=list(table)
        if any(None in r or None in r.values() for r in data):return result
        result['fields']=1
        actual={r['equipment_id']:r for r in data}
        if len(actual)!=len(data) or set(actual)!={r['equipment_id'] for r in job.reference}:return result
        result['ids']=1
        result['matched_cells']=sum(int(close(actual[r['equipment_id']][k],v)) for r in job.reference
                                       for k,v in r.items() if k!='equipment_id')
        result['numbers']=int(result['matched_cells']==result['cells'])
        check=json.loads(b.decode('utf-8-sig'),object_pairs_hook=checked_json)
        ref=expected(job)
        if (type(check)==dict and set(check)==set(ref) and type(check['total']) in (int,float)
                and close(check['total'],ref['total']) and check['governing']==ref['governing']):
            result['summary']=1
        result['pass']=result['summary']*result['numbers']
    except (ValueError,KeyError,UnicodeError,csv.Error,zipfile.BadZipFile,RuntimeError,EOFError,OverflowError,
            RecursionError,NotImplementedError):
        pass
    return result
