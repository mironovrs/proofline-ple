"""CSV and ZIP interchange for multi-document assignments."""
import csv
import hashlib
import io
import json
from pathlib import PurePosixPath
import zipfile


def table(rows):
    if not rows:
        raise ValueError('empty schedule')
    buf=io.StringIO(newline='')
    writer=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader()
    for row in rows:
        if set(row)!=set(rows[0]):
            raise ValueError('inconsistent columns')
        writer.writerow(row)
    return buf.getvalue()


def records(text):
    return list(csv.DictReader(io.StringIO(text.lstrip('\ufeff')),strict=True))


def bundle(files):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as archive:
        for name,value in sorted(files.items()):
            if PurePosixPath(name).is_absolute() or '..' in PurePosixPath(name).parts:
                raise ValueError('unsafe package member')
            if name.endswith('.csv') and isinstance(value,list):
                value=table(value)
            if name.endswith('.json') and not isinstance(value,(bytes,str)):
                value=json.dumps(value,indent=2,allow_nan=False)
            if not value:
                raise ValueError('empty package member')
            archive.writestr(zipfile.ZipInfo(name),value,compress_type=zipfile.ZIP_DEFLATED)
    return stream.getvalue()


def reopen(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if len(set(archive.namelist()))!=len(archive.namelist()) or archive.testzip():
            raise ValueError('invalid ZIP directory or CRC')
        found={}
        for name in archive.namelist():
            val=archive.read(name)
            if name.endswith('.csv'):
                val=records(val.decode('utf-8-sig'))
                if not val or any(None in row or None in row.values() for row in val):
                    raise ValueError('empty or ragged CSV')
            if name.endswith('.json'):
                val=json.loads(val)
            found[name]=val
        return found


async def deliver(agent,name,data,*,replace_slot=None):
    import staged
    path=agent.path(name)
    plan=getattr(agent,'bindings',None)
    if replace_slot is not None:
        # A supplied starter can occupy the generator or IFC slot. Only
        # replace that particular named output and only if it still has
        # the bytes observed at task entry. An arbitrary adjacent file
        # was never part of this agreement.
        if (replace_slot not in ('output/solution.py','submission/model.ifc')
                or not plan or path!=agent.path(plan.output_name(replace_slot))
                or path not in plan.paths):
            raise ValueError('unconfirmed starter path')
    index=None
    if plan and plan.outer==path:
        import bindings
        data,index=bindings.adapt_zip(data,plan)
    if not hasattr(agent,'issued_hashes'):agent.issued_hashes={}
    previous=agent.issued_hashes.get(path,'absent')
    if previous=='absent' and plan and (plan.outer==path or replace_slot is not None):
        previous=getattr(agent,'opening',{}).get(path,{}).get('sha','absent')
    await staged.put(agent.session,path,data,previous)
    result=await agent.session.read_file(path)
    if result!=data:
        raise ValueError('byte mismatch after write')
    digest=hashlib.sha256(result).hexdigest()
    agent.issued_hashes[path]=digest
    if index is not None:
        result=bindings.checked_view(result,index)
    return result,digest
