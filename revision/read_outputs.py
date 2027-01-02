"""Independent, shallow delivery check on our local Kit exports.

Use the same file signatures and lists as the earlier study, supplied by
screen.py on PYTHONPATH. Read only the exported artifact, the score report
for its task ID and the written request for the Word filenames. Never load
application state, run a generated script or open evaluator internals.
Output contains counts and comparisons, no source text or file paths.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import screen


def visible(folder):
    for root,dirs,names in os.walk(folder,followlinks=False):
        root=Path(root)
        dirs[:]=[d for d in dirs if not d.startswith('.') and not (root/d).is_symlink()]
        for n in names:
            if n.startswith('.'):continue
            f=root/n
            if f.is_symlink() or not f.is_file() or f.stat().st_size>95*1024**2:
                raise ValueError('unsupported file')
            yield f


def opened(k,files,tasks):
    if k in screen.FLEX:
        options=[f for f in files if 'output' in f.parts and f.suffix.lower() in ('.docx','.pdf','.md','.txt')]
        if not options:return 'no-file'
        return 'open' if any(screen.valid(f.name,screen.raw(f)) for f in options) else 'parse'
    if k in screen.DOCS:
        request=(tasks/k/'instruction.md').read_text(encoding='utf-8-sig')
        ids=re.findall(r'(?<![\w.-])[\w.-]+\.docx\b',request,re.I)
        if not ids:raise ValueError('confirm expected document naming')
        name=ids[-1]
    elif k.startswith('data-hall-mep-routing'):name='solution.py'
    elif k=='data-center-site-model':name='model.ifc'
    elif k in screen.ZIP:name='submission.zip'
    else:raise ValueError('unknown output category')
    found=[f for f in files if f.name==name]
    if not found:return 'no-file'
    if len(found)>1:return 'multiple'
    b=screen.raw(found[0])
    if k in screen.ZIP:return screen.container_test(k,b)
    return 'open' if screen.valid(name,b) else 'parse'


def audit(folder,tasks,k):
    folder=folder.resolve()
    manifest=[]
    files=list(visible(folder))
    for f in files:
        with f.open('rb') as fp:digest=hashlib.file_digest(fp,'sha256').digest()
        manifest.append((f.relative_to(folder).as_posix(),f.stat().st_size,digest))
    return dict(screen=opened(k,files,tasks),files=len(files),size=sum(r[1] for r in manifest)),sorted(manifest)


def runs(roots,tasks):
    mapped={}
    pending=set()
    for root in roots:
        result=json.loads((root/'results.json').read_text(encoding='utf-8'))
        for item in result['tasks']:
            k=item['id']
            if not re.fullmatch('[a-z0-9-]+',k) or k in mapped:
                raise ValueError('invalid or duplicate task')
            # A paused run lists unstarted tasks. Each must appear once in
            # a later report, with the original measured observations intact.
            if (item['measured'] is False and item.get('status')=='not run'
                    and item.get('seconds') is None and item.get('tokens') is None
                    and item.get('score')==0 and k not in pending):
                pending.add(k)
                continue
            if item['measured'] is not True:
                raise ValueError('expected one measured observation per task')
            folder=root/'artifacts'/k/'files'
            if root.resolve() not in folder.resolve().parents:raise ValueError('outside run')
            mapped[k]=audit(folder,tasks,k)
            pending.discard(k)
    if pending:raise ValueError('missing continuation for '+str(sorted(pending)))
    return mapped


def output(m,q,tasks,out):
    groups={'M':runs(m,tasks),'Q':runs(q,tasks)}
    if groups['M'].keys()!=groups['Q'].keys() or len(groups['Q'])!=29:
        raise ValueError('need the same 29 tasks')
    rows=[]
    for k in sorted(groups['M']):
        left=groups['M'][k][1]
        right=groups['Q'][k][1]
        for a,samples in groups.items():
            r=samples[k][0]
            rows.append(dict(task=k,actor=a,**r,same_files=int(bool(left) and left==right)))
    with out.open('w',encoding='utf-8',newline='') as fp:
        dest=csv.DictWriter(fp,fieldnames=rows[0],lineterminator='\n')
        dest.writeheader()
        dest.writerows(rows)
    return rows


if __name__=='__main__':
    from collections import Counter
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tasks',type=Path,required=True)
    p.add_argument('--m',type=Path,required=True,nargs='+')
    p.add_argument('--q',type=Path,required=True,nargs='+')
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    table=output(a.m,a.q,a.tasks,a.out)
    print(Counter((r['actor'],r['screen']) for r in table))
    print(sum(r['same_files'] for r in table)//2,'matching sets of visible files')
