"""What can verified duct labels establish when the purchased quantities are known?

All inputs come from fresh design calculations. Publish only aggregate counts
and indexed whole-project prices. This experiment supplies no field approvals.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter
from itertools import product, permutations as raw_permutations
from pathlib import Path

import numpy as np
import cables
import installation
from placement import portfolio
from recordset import LocalRecords


def zeta(table):
    """At mask S, count all layouts whose set of changed positions is a subset of S."""
    a=list(table)
    bit=1
    while bit<len(a):
        for m in range(len(a)):
            if m&bit:
                a[m]+=a[m^bit]
        bit*=2
    return a


def analyze(issued,layouts,fail,mode):
    """Return all counts, including the number of minimum sufficient check sets.

    A check of position j fixes its observed label to the issued label. A
    failing arrangement remains possible iff it differs only outside the
    checked positions. Mask zero is the issued arrangement itself.
    """
    n=len(issued)
    assert 0<n<=14 and len(layouts)==len(fail)
    N=1<<n
    freq=[0]*N
    bad=[0]*N
    for v,failed in zip(layouts,fail):
        d=sum(1<<j for j,(a,b) in enumerate(zip(issued,v)) if a!=b)
        freq[d]+=1
        bad[d]+=int(failed)
    assert freq[0]==1 and bad[0]==0
    count,defects=zeta(freq),zeta(bad)
    assert defects[-1]==sum(fail)
    allowed=[j for j,i in enumerate(issued) if mode=='all' or i>=0]
    A=sum(1<<j for j in allowed)
    # Independent exhaustive check, using literal label equality, for every
    # allowed set. No bit-mask transform is used by this comparison.
    match=(np.asarray(layouts)==np.asarray(issued))
    fails=np.asarray(fail,dtype=bool)
    bysize=Counter()
    safe=Counter()
    best=n+1
    ways=0
    for seen in range(N):
        if seen&A != seen:
            continue
        hidden=N-1-seen
        positions=[j for j in allowed if seen&(1<<j)]
        compatible=np.all(match[:,positions],axis=1)
        assert count[hidden]==int(compatible.sum())
        assert defects[hidden]==int(np.count_nonzero(compatible & fails))
        k=seen.bit_count()
        bysize[k]+=1
        if not defects[hidden]:
            safe[k]+=1
            if k<best:
                best,ways=k,count[hidden]
            elif k==best:
                ways=max(ways,count[hidden])
    assert best<=len(allowed)
    for k in range(len(allowed)+1):
        assert bysize[k]==math.comb(len(allowed),k)
        if k:
            assert safe[k]*bysize[k-1]>=safe[k-1]*bysize[k]
    return dict(checks=best,sufficient=safe[best],possible=bysize[best],
                compatible=ways,layouts=len(layouts),bad=defects[-1],
                eligible=len(allowed))


def synthetic(seed=4621,ncases=96):
    rng=np.random.default_rng(seed)
    layouts=panels=0
    for t in range(ncases):
        n=t%6+2
        issued=tuple(int(x) for x in rng.integers(-1,3,n))
        cases=sorted(set(raw_permutations(issued)))
        layouts+=len(cases)
        fraction=(t%7)/6
        failed=[x!=issued and rng.random()<fraction for x in cases]
        for mode in ('all','occupied'):
            results=analyze(issued,cases,failed,mode)
            panels+=1
            if sum(failed)==0:
                assert results['checks']==0 and results['compatible']==len(cases)
            elif sum(failed)==len(cases)-1 and mode=='all':
                # Leaving two different unobserved labels permits a swap.
                assert results['checks']==n-max(Counter(issued).values())
    return dict(seed=seed,cases=ncases,layouts=layouts,panels=panels)


def assess(p,b,lines):
    issued=[-1]*len(b.slots)
    watts=[]
    for i,o in enumerate(lines):
        for label in o.slots:
            j=b.slots.index(label)
            assert issued[j]==-1
            issued[j]=i
        watts.append(p.lf*o.line.ccc*(o.line.actual/o.sets)**2*o.phase.hot)
    issued=tuple(issued)
    possibilities=list(installation.permutations(issued))
    fail={k:[] for k in ('thermal','no_larger','exact')}
    evaluation=installation.evaluate(p,b,lines)
    for v,record in zip(possibilities,evaluation,strict=True):
        kind,thermal,exact,*_=record
        assert (v==issued)==(kind=='issued')
        adequate=thermal
        if thermal:
            heat=b.influence@np.asarray([watts[i] if i>=0 else 0 for i in v])
            match=True
            for i,o in enumerate(lines):
                max_rise=max(q for q,j in zip(heat,v) if i==j)
                smallest=cables.sizes(p,o.line,o.phase.metal,o.sets,rise=max_rise)[0]
                required=cables.egc(p,o.line,o.phase,smallest)
                if required is None or required.area>o.ground.area:
                    adequate=False
                if o.ground!=required:
                    match=False
            assert match==exact
        fail['thermal'].append(not thermal)
        fail['no_larger'].append(not adequate)
        fail['exact'].append(not (thermal and exact))
    result={}
    for mode in ('all','occupied'):
        for name,flags in fail.items():
            result[mode,name]=analyze(issued,possibilities,flags,mode)
        assert result[mode,'thermal']['checks']<=result[mode,'no_larger']['checks']
        assert result[mode,'no_larger']['checks']<=result[mode,'exact']['checks']
    return result


def run(source,reference):
    p=cables.read(source)
    base=cables.solve(p)
    choices=cables.groups(p)
    banks=[k for k in p.banks if k in choices]
    audits={k:[assess(p,p.banks[k],col) for col in choices[k]] for k in banks}
    def locate(key,solution):
        chosen=[solution.plan[o.line.id] for o in choices[key][0]]
        def key_of(x):
            return [(v.line.id,v.phase,v.sets,v.slots,v.ground) for v in x]
        return next(j for j,t in enumerate(choices[key]) if key_of(t)==key_of(chosen))
    def info(solution,criterion):
        return [audits[k][locate(k,solution)][criterion] for k in banks]
    solved={}
    def price(caps,criterion):
        keep=tuple(tuple(i for i,s in enumerate(audits[k]) if s[criterion]['checks']<=q)
                   for k,q in zip(banks,caps))
        if keep not in solved:
            groups=choices.copy()
            for k,indices in zip(banks,keep):
                groups[k]=[choices[k][i] for i in indices]
            solved[keep]=portfolio(p,groups)
        return solved[keep]
    rows=[]
    with reference.open(newline='',encoding='utf-8-sig') as f:
        costs={r['condition']:float(r['cost_index']) for r in csv.DictReader(f) if r['requested_K']=='0'}
    for criterion in product(('all','occupied'),('thermal','no_larger','exact')):
        mode,condition=criterion
        start=info(base,criterion)
        final_limit=sum(v['checks'] for v in start)
        # Exact over all bank allocations. Only caps attained by a menu item
        # can change that bank's feasible set. Feasible sets are nested.
        levels=[sorted({item[criterion]['checks'] for item in audits[k]}) for k in banks]
        candidates=[]
        for caps in product(*levels):
            if sum(caps)>final_limit:continue
            got=price(caps,criterion)
            if got:
                solution,gap=got
                candidates.append((sum(caps),solution,gap))
        previous=math.inf
        for limit in range(final_limit+1):
            trials=[v for v in candidates if v[0]<=limit]
            assert trials
            used,solution,gap=min(trials,key=lambda t:(t[1].cost,t[0]))
            tests=info(solution,criterion)
            actual=sum(v['checks'] for v in tests)
            assert actual<=used<=limit
            total=math.prod(t['layouts'] for t in tests)
            good=math.prod(t['layouts']-t['bad'] for t in tests)
            minimum_ways=math.prod(t['sufficient'] for t in tests)
            all_sets=math.comb(sum(t['eligible'] for t in tests),actual)
            compatible=math.prod(t['compatible'] for t in tests)
            assert 1<=minimum_ways<=all_sets and 1<=compatible<=good<=total
            price_index=100*solution.cost/base.cost
            assert 100-1e-6<=price_index<=previous+1e-6
            previous=price_index
            if limit==0:
                assert abs(price_index-costs[condition])<1e-6 and total==good
            if limit==final_limit:
                assert abs(price_index-100)<1e-6
            rows.append(dict(slots=mode,condition=condition,limit=limit,minimum=actual,
                   cost_index=round(price_index,7),relative_gap=round(gap,10),
                   layouts=total,pass_layouts=good,eligible=sum(t['eligible'] for t in tests),
                   sufficient_sets=minimum_ways,all_sets=all_sets,max_consistent=compatible))
    common=dict(banks=len(banks),columns=sum(len(audits[k]) for k in banks),
                configurations=len(solved),points=len(rows))
    return common,rows


if __name__=='__main__':
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('inputs',type=Path,nargs='?')
    args.add_argument('--reference',type=Path,default=Path(__file__).parent/'tables'/'placements.csv')
    args.add_argument('--out',type=Path)
    opt=args.parse_args()
    audit={'synthetic':synthetic()}
    if opt.inputs:
        assert opt.out
        audit['study'],data=run(LocalRecords.from_disk(opt.inputs),opt.reference)
        with opt.out.open('w',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(data[0]),lineterminator='\n')
            w.writeheader()
            w.writerows(data)
    print(json.dumps(audit,sort_keys=True))
