"""Independent time-indexed test of priority decoding. No PLE records needed for the finite experiment."""
from __future__ import annotations
from pathlib import Path
import argparse
import collections
import itertools
import json
import csv
import time

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix
from schedule import Block, Use, replay, priority_decoder, optimize


def release(block):
    return max([block.duration]+[u.stop for u in block.uses])


def window(blocks,capacities,reference,radius,seconds=15):
    """Minimize sum of completions within integer shifts, preserving both end limits."""
    prior=replay(blocks,capacities,reference)
    final=prior['makespan']
    last=max(reference[b.key]+release(b) for b in blocks)
    choices={}
    tags=[]
    costs=[]
    levels=collections.defaultdict(dict)
    for b in blocks:
        k=b.key
        start=reference[k]
        lo=max(0,start-radius)
        hi=min(final-b.duration,last-release(b),start+radius)
        choices[k]=[]
        for s in range(lo,hi+1):
            j=len(tags)
            choices[k].append((s,j))
            tags.append((k,s))
            costs.append(s+b.duration)
            for u in b.uses:
                if not u.amount:continue
                for d in range(s+u.first,s+u.stop):
                    row=levels[u.resource,d]
                    row[j]=row.get(j,0.)+u.amount
    li,co,val=[],[],[]
    low,high=[],[]
    def add(items,bottom=-np.inf,top=np.inf):
        for j,c in items:
            if not c:continue
            li.append(len(low))
            co.append(j)
            val.append(c)
        low.append(bottom)
        high.append(top)
    for k,options in choices.items():
        add([(j,1) for t,j in options],1,1)
    durations={b.key:b.duration for b in blocks}
    # A successor starting by t consumes a predecessor finish by t.
    for b in blocks:
        for parent in sorted(b.after):
            pre=choices[parent]
            for t,_ in choices[b.key]:
                if pre[-1][0]+durations[parent]<=t:continue
                add([(j,1) for s,j in choices[b.key] if s<=t]+
                    [(j,-1) for s,j in pre if s+durations[parent]<=t],top=0)
    for (r,day),row in sorted(levels.items()):
        max_use={}
        for j,a in row.items():
            k=tags[j][0]
            max_use[k]=max(max_use.get(k,0.),a)
        if sum(max_use.values())>capacities[r]+1.e-9:
            add(row.items(),top=capacities[r])
    n=len(tags)
    A=coo_matrix((val,(li,co)),shape=(len(low),n)).tocsc()
    out=milp(costs,integrality=np.ones(n),bounds=Bounds(0,1),
             constraints=LinearConstraint(A,low,high),
             options=dict(time_limit=seconds,mip_rel_gap=0.0,disp=False))
    result=dict(variables=n,constraints=A.shape[0],status=int(out.status),
                old=prior['sum_completion'],old_finish=final,old_release=last)
    starts=reference
    if out.x is not None and out.fun<=result['old']+.00001:
        pick=np.flatnonzero(out.x>.5)
        starts=dict(tags[j] for j in pick)
        assert len(pick)==len(blocks)==len(starts)
        assert all(abs(starts[k]-reference[k])<=radius for k in starts)
        assert abs(sum(costs[j] for j in pick)-out.fun)<1.e-5
    valid=replay(blocks,capacities,starts)
    result.update(new=valid['sum_completion'],finish=valid['makespan'],
                  days_later=sum(starts[k]>reference[k] for k in starts),
                  release=max(starts[b.key]+release(b) for b in blocks))
    assert result['new']<=result['old'] and result['finish']<=final and result['release']<=last
    return starts,result


def jobs(masks,d):
    return [Block(chr(65+i),d,set(),[Use('crane',j,j+1,1) for j in range(d) if v>>j&1])
            for i,v in enumerate(masks)]


def enumerate_masks(n,d):
    """One unit crane, identical lengths, no precedence. Nonempty binary work masks."""
    largest=(n-1)*d
    # A sum-minimizer starts at zero. In sorted starts a gap bigger than d lets
    # the whole suffix move a day earlier without overlapping any prefix job.
    # Thus max(start) <= (n-1)d. A sequential schedule bounds the objective.
    upper=d*n*(n-1)//2
    schedules=sorted((sum(t),t) for t in itertools.product(range(min(upper,largest)+1),repeat=n)
                     if min(t)==0 and sum(t)<=upper)
    pairs=list(itertools.combinations(range(n),2))
    total=bad=miss=0
    worst=None
    for masks in itertools.combinations_with_replacement(range(1,1<<d),n):
        total+=1
        blocks=jobs(masks,d)
        keys,decode,_,_=priority_decoder(blocks,{'crane':1},n*d)
        serial=min(decode(dict(zip(keys,rank)))[0] for rank in itertools.permutations(range(n)))[1]
        for s,plan in schedules:
            if s+n*d>serial:raise AssertionError('no constructive schedule')
            res=[p<<day for p,day in zip(masks,plan)]
            if all(not res[i]&res[j] for i,j in pairs):break
        else:raise AssertionError('incomplete search')
        exact=s+n*d
        replay(blocks,{'crane':1},dict(zip(keys,plan)))
        gap=serial-exact
        if gap:
            bad+=1
            miss+=gap
            if worst is None or gap>worst['gap']:
                worst=dict(masks=[format(v,'0'+str(d)+'b')[::-1] for v in masks],
                           starts=plan,priority=serial,exact=exact,gap=gap)
    return dict(blocks=n,days=d,total=total,missed=bad,total_loss=miss,worst=worst)


def schedule_study(root,out,radius):
    from search import parse_frame
    p=parse_frame(root)
    deadline=int(p.rules['programme_deadline_days'])
    rows=[]
    for seed in range(710,730):
        starts,old=optimize(p.blocks,p.caps,deadline,1024,seed)
        t=time.perf_counter()
        _,r=window(p.blocks,p.caps,starts,radius)
        r.update(seed=seed,radius=radius,seconds=round(time.perf_counter()-t,4))
        rows.append(r)
        print(seed,r['status'],r['old'],r['new'],r['seconds'],flush=True)
        with out.open('w',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--frame',type=Path)
    ap.add_argument('--out',type=Path)
    ap.add_argument('--radius',type=int,default=3)
    args=ap.parse_args()
    if args.frame:
        schedule_study(args.frame,args.out,args.radius)
    else:
        results=[enumerate_masks(n,d) for n,d in ((3,4),(3,5),(4,4))]
        print(json.dumps(results,indent=2))
        if args.out:args.out.write_text(json.dumps(results,indent=2),encoding='utf-8')
