"""Audit the archived rows and summarize paired general-controller outcomes.

Inputs are four directories of CSVs, optionally accompanied by saved synthetic
archives. No simulation input or controller output message is needed. A missing
observation is an error. A recorded failure remains in the denominator.
"""
import argparse
import csv
from hashlib import sha256
from pathlib import Path
from statistics import mean

from commissions import TASKS,commission
from commissions_check import assess

STAGES=('present','readable','members','fields','ids','numbers','pass')
METRICS=(*STAGES,'summary','matched_cells','cells','tokens','turns','prompt','cached','output',
         'calls','task_exec','reads','writes','attempted_check','build_calls')
ACTORS={'M':'ministral-8b','Q':'qwen35-9b'}


def audit(directory,actor,readback=False):
    reference={}
    for i,(_,tag,*_) in enumerate(TASKS):
        for v in range(2):
            job=commission(i,v)
            reference[job.name]=(tag,v,job)
    with (directory/'runs.csv').open(encoding='utf-8',newline='') as f:
        rows=list(csv.DictReader(f))
    out={}
    for r in rows:
        k=r['job']
        if k not in reference or k in out:raise ValueError('unknown or duplicate observation '+k)
        tag,v,job=reference[k]
        if (r['actor']!=ACTORS[actor] or r['family']!=tag or int(r['split_files'])!=v
                or not r['image']):raise ValueError('configuration mismatch '+k)
        for field in METRICS:
            r[field]=int(r[field])
            if r[field]<0:raise ValueError(field)
        bits=[r[s] for s in STAGES]
        if (any(b not in (0,1) for b in [*bits,r['summary']]) or sorted(bits,reverse=True)!=bits
                or bits[-1]!=min(bits[-2],r['summary']) or r['summary']>r['ids']):
            raise ValueError('inconsistent checkpoint flags '+k)
        n=len(job.reference)*(len(job.reference[0])-1)
        if (r['cells']!=n or r['matched_cells']>n or r['numbers']!=int(r['matched_cells']==n)
                or (r['matched_cells']>0 and not r['ids'])):
            raise ValueError('cell counts '+k)
        if not (0<=r['cached']<=r['prompt'] and r['turns']>=r['calls']>0 and
                0<r['output']+r['prompt']<=r['tokens']):
            raise ValueError('usage '+k)
        if readback:
            path=directory/'delivered'/(k+'.zip')
            blob=path.read_bytes() if path.exists() else None
            if (sha256(blob).hexdigest() if blob else '')!=r['digest']:
                raise ValueError('archive fingerprint mismatch '+k)
            for name,value in assess(job,blob).items():
                if value!=r[name]:raise ValueError('changed score '+k+' '+name)
        out[tag,v]=r
    if len(out)!=len(reference):raise ValueError('incomplete run '+str(directory))
    return out


def transitions(a,b,keys):
    before=sum(a[k]['pass'] for k in keys)
    after=sum(b[k]['pass'] for k in keys)
    n=len(keys)
    gains=sum(a[k]['pass']<b[k]['pass'] for k in keys)
    lost=sum(a[k]['pass']>b[k]['pass'] for k in keys)
    if after-before!=gains-lost:raise AssertionError('paired identity')
    return dict(n=n,before=before,after=after,gained=gains,lost=lost,
                both=before-lost,neither=n-before-gains,change=(after-before)/n)


def summary(root,readback):
    paired=[]
    overall=[]
    family=[]
    sample=[]
    images=set()
    bank={}
    for actor in ('M',):
        a,b=[audit(root/(system+actor),actor,readback) for system in ('r','p')]
        bank[actor]=(a,b)
        for label,group in [('earlier',a),('candidate',b)]:
            for k,r in sorted(group.items()):
                images.add(r['image'])
                sample.append(dict(actor=actor,controller=label,family=k[0],format=k[1],
                        **{name:r[name] for name in METRICS},seconds=float(r['seconds']),error=r['exception']))
            sums={s:sum(r[s] for r in group.values()) for s in METRICS}
            consistent=sum(group[tag,0]['pass'] and group[tag,1]['pass'] for tag,version in group if version==0)
            overall.append(dict(actor=actor,controller=label,n=len(group),both_forms=consistent,
                seconds=round(sum(float(r['seconds']) for r in group.values()),3),**sums))
        for condition in ['all',0,1]:
            keys=[k for k in a if condition=='all' or k[1]==condition]
            paired.append(dict(actor=actor,format=condition,**transitions(a,b,keys)))
    if len(images)!=1:raise ValueError('runtime changed')
    for tag in sorted({k[0] for k in bank['M'][0]}):
        values={}
        for actor,(a,b) in bank.items():
            for system,g in [('prior',a),('new',b)]:
                values[actor+'_'+system]=sum(g[tag,i]['pass'] for i in [0,1])
        values['change']=sum(values[a+'_new']-values[a+'_prior'] for a in bank)/(2*len(bank))
        family.append(dict(family=tag,**values))
    sensitivity=[]
    for row in [None,*family]:
        selected=[r for r in family if r is not row]
        sensitivity.append(dict(omitted=row['family'] if row else 'none',
             mean_difference=mean(r['change'] for r in selected),families=len(selected)))
    return dict(transfer_summary=overall,transfer_pairs=paired,transfer_families=family,
                transfer_influence=sensitivity,transfer_sample=sample)


def write(root,folder,readback):
    tables=summary(Path(root),readback)
    folder=Path(folder)
    folder.mkdir(exist_ok=True,parents=True)
    for name,rows in tables.items():
        with (folder/(name+'.csv')).open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
            w.writeheader()
            w.writerows(rows)
    for r in tables['transfer_pairs']:print(r)
    return tables


if __name__=='__main__':
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('input')
    args.add_argument('output')
    args.add_argument('--readback',action='store_true')
    cfg=args.parse_args()
    write(cfg.input,cfg.output,cfg.readback)
