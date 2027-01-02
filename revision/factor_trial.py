"""Independent enumeration of extreme load cases on invented single spans."""
from collections import Counter
import csv
from itertools import combinations,product
import json
from pathlib import Path
import random

import beam_box
import section_envelope


def vertices(n,g):
    # Saturating vertices suffice. An unused allowance cannot increase
    # a linear functional beyond its value at a saturated extreme.
    full=int(g)
    tail=g-full
    for ids in combinations(range(n),full):
        other=[i for i in range(n) if i not in ids] if tail else [None]
        for j in other:
            for signs in product([-1,1],repeat=full+int(tail>0)):
                z=[0]*n
                for a,b in zip(ids,signs):z[a]=b
                if tail:z[j]=tail*signs[-1]
                yield z


def trial(rng,i):
    n=i%5+1
    gamma=rng.randint(0,2*n)/2
    mode=['simple','left','right'][i%3]
    s=[0]
    for j in range(1+i%7):s.append(s[-1]+rng.randint(2,8))
    def v():return [rng.randint(-64,64)/8 for _ in range(n+1)]
    points=[[rng.randint(0,s[-1]*4)/4,v()] for _ in range(i%6)]
    if points and i%7==0:points.append([points[0][0],v()])
    q=[v() for _ in s[:-1]]
    doc=dict(system='beam',fixed=mode,stations=s,line=q,points=points,
             factors=[str(j) for j in range(n)],gamma=gamma)
    maximum=dict(moment=0.,shear=0.,left=0.,right=0.)
    count=0
    for z in vertices(n,gamma):
        count+=1
        def weight(row):return row[0]+sum(k*t for k,t in zip(row[1:],z))
        r=section_envelope.integrate(s,[weight(row) for row in q],
            [(x,weight(row)) for x,row in points],None if mode=='simple' else mode)
        trial=dict(moment=max(r.peak),shear=max(r.shear),left=abs(r.reactions[0]),right=abs(r.reactions[1]))
        for k,w in trial.items():maximum[k]=max(maximum[k],w)
    m=maximum['moment']
    delta=(1 if i%2 else -1)*max(.001,m*.0001)
    limit=max(0.,m+delta)
    doc['limits']={'moment':limit}
    data=beam_box.solve(doc)
    errors=0
    gap=0.
    miss=0.
    for k,target in maximum.items():
        row=data['actions'][k]
        low,high=row['absolute'],row['upper']
        errors+=int(low>target+1.e-7 or high<target-1.e-7)
        gap=max(gap,high-low)
        miss=max(miss,abs(low-target))
    status=data['assessment']['status']
    wrong=status!='review' and ((status=='within')!=(limit>=m))
    return dict(case=i,end=mode,drivers=n,gamma=gamma,combinations=count,
                splits=data['subdivisions'],exact=int(data['actions']['moment']['exact']),
                misses=errors,width=gap,difference=miss,status=status,wrong=int(wrong))


def write(target):
    rng=random.Random(397193)
    rows=[trial(rng,i) for i in range(480)]
    with Path(target).open('w',encoding='utf-8',newline='') as fp:
        dest=csv.DictWriter(fp,fieldnames=rows[0].keys(),lineterminator='\n')
        dest.writeheader()
        dest.writerows(rows)
    return dict(n=len(rows),decisions=dict(Counter(r['status'] for r in rows)),
        **{k:sum(r[k] for r in rows) for k in ('combinations','misses','wrong','exact')},
        refined=sum(r['splits']>0 for r in rows),
        **{k:max(r[k] for r in rows) for k in ('splits','difference','width')})


if __name__=='__main__':
    import sys
    print(json.dumps(write(sys.argv[1]),allow_nan=False))
