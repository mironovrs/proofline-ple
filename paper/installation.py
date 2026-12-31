"""Counterfactual duct positions, with unchanged orders. Counts only. No kit exports.

Requires authorized cable inputs. Work from recomputed designs at the cost-path
breaks. These interventions describe the adopted heat model at fixed duty. They
are not frequency estimates, field instructions, or construction approvals.
"""
from collections import Counter
import argparse
import csv
from itertools import combinations, product
import math
from pathlib import Path
import numpy as np

import cables
from recordset import LocalRecords


def permutations(values):
    """Enumerate multiset placements. Labels index circuit groups, -1 is vacant."""
    counts=Counter(values)
    partial=[]
    def visit():
        if len(partial)==len(values):
            yield tuple(partial)
            return
        for label in counts:
            if counts[label]:
                counts[label]-=1
                partial.append(label)
                yield from visit()
                partial.pop()
                counts[label]+=1
    yield from visit()


def changes(placed):
    one={}
    for i,j in combinations(range(len(placed)),2):
        a,b=placed[i],placed[j]
        if a==b:continue
        v=list(placed)
        v[i],v[j]=b,a
        assert tuple(v) not in one
        one[tuple(v)]='move' if -1 in (a,b) else 'swap'
    return one


def evaluate(p,b,lines):
    """Rebuild the thermal model directly from positions and compare each result."""
    placed=[-1]*len(b.slots)
    power=[]
    room=[]
    for i,o in enumerate(lines):
        for slot in o.slots:
            k=b.slots.index(slot)
            assert placed[k]==-1
            placed[k]=i
        assert len(o.slots)==o.sets
        c,w=o.line,o.phase
        power.append(p.lf*c.ccc*(c.actual/o.sets)**2*w.hot)
        # Direct heating at sizing duty. Only neighbor terms use operating load.
        rad=p.air+(p.rhoi*math.log(1000*w.od/math.sqrt(w.area))+
             p.rhop*math.log(b.outside/b.inside)+p.rho*math.log(b.db/b.outside)+
             p.enc*math.log(4*b.L/b.db))/math.tau
        own=(c.current/o.sets)**2*c.ccc*w.hot*rad
        room.append(90-c.ambient-own)
        assert room[-1]>=0 and cables.limit(c,w)*o.sets>=c.current-1e-7
    xy=b.xy
    kernel=[[0. if i==j else p.rho/math.tau*math.log(
             math.hypot(u-x,v+y)/math.hypot(u-x,v-y))
             for j,(u,v) in enumerate(xy)] for i,(x,y) in enumerate(xy)]
    assert np.allclose(kernel,b.influence,rtol=1e-11,atol=1e-12)
    start=tuple(placed)
    one=changes(start)
    count=0
    for v in permutations(start):
        count+=1
        worst=[0.]*len(lines)
        scale=other=math.inf
        margin=math.inf
        watts=np.array([power[i] if i>=0 else 0. for i in v])
        rises=b.influence@watts
        for j,i in enumerate(v):
            if i<0:continue
            mates=math.fsum(kernel[j][k]*power[t] for k,t in enumerate(v) if t==i)
            cross=math.fsum(kernel[j][k]*power[t] for k,t in enumerate(v) if t>=0 and t!=i)
            rise=mates+cross
            assert math.isclose(rise,rises[j],rel_tol=1e-11,abs_tol=1e-10)
            worst[i]=max(worst[i],rise)
            margin=min(margin,room[i]-rise)
            if rise>0:scale=min(scale,math.sqrt(room[i]/rise))
            if cross>0:other=min(other,math.sqrt(max(0.,room[i]-mates)/cross))
        thermal=margin>=-1e-7
        check=True
        ground=True
        for i,o in enumerate(lines):
            c,w=o.line,o.phase
            yes=cables.allowable(p,c,w,o.sets,rise=worst[i])
            check=check and yes
            if thermal:
                base=cables.sizes(p,c,w.metal,o.sets,rise=worst[i])
                assert w in base
                if cables.egc(p,c,w,base[0])!=o.ground:ground=False
            if v==start:assert math.isclose(worst[i],o.rise,rel_tol=1e-10,abs_tol=1e-9)
        assert check==thermal
        if v==start:assert thermal and ground
        kind='issued' if v==start else one.get(v,'other')
        yield kind,thermal,ground,scale,other,margin
    denominator=math.prod(math.factorial(k) for k in Counter(start).values())
    assert count==math.factorial(len(placed))//denominator


def census(p,sol):
    bybank=[]
    for name,b in p.banks.items():
        lines=[o for o in sol.plan.values() if o.line.bank==name]
        if lines:bybank.append(list(evaluate(p,b,lines)))
    assert math.prod(map(len,bybank))<=2_000_000
    for group in product(*bybank):
        kind,t,g,s,u,h=zip(*group)
        edits=[i for i in kind if i!='issued']
        name='issued' if not edits else edits[0] if len(edits)==1 else 'other'
        yield name,all(t),all(g),min(s),min(u),min(h)


def pct(scale):
    return round(100*(scale-1),7) if math.isfinite(scale) else ''


def summary(rows):
    results={}
    for key in ('swap','move','all'):
        items=[r for r in rows if key=='all' or r[0]==key]
        results[key+'_n']=len(items)
        results[key+'_hot']=sum(not r[1] for r in items)
        results[key+'_ground']=sum(r[1] and not r[2] for r in items)
        results[key+'_worst_K']=round(min((r[-1] for r in items),default=0),7)
    return results


def path(source,hist=None):
    p=cables.read(source)
    threshold=1.
    first=None
    while threshold<=1.2:
        sol=cables.solve(p,neighbor_factor=threshold)
        assert not any(state for *_,state in sol.scenarios)
        if first is None:first=sol.cost
        rows=list(census(p,sol))
        if hist is not None:
            bins=Counter((k,math.floor(margin),int(t and not g))
                         for k,t,g,_,_,margin in rows)
            for (kind,kelvin,recheck),count in sorted(bins.items()):
                hist.append(dict(required_pct=pct(threshold),kind=kind,
                                 margin_floor_K=kelvin,ground_changed=recheck,count=count))
        (nominal,)=[r for r in rows if r[0]=='issued']
        limit=min(cables.thermal_headroom(p,o) for o in sol.plan.values())
        assert math.isclose(nominal[3],limit,rel_tol=1e-10)
        matched=[r[3] for r in rows if r[1] and r[2]]
        assert matched and max(matched)>=limit-1e-10
        assert nominal[4]>=nominal[3]-1e-10
        yield dict(required_pct=pct(threshold),cost_index=round(sol.cost/first*100,7),
                   issued_pct=pct(limit),other_circuits_only_pct=pct(nominal[4]),
                   issued_margin_K=round(nominal[5],7),
                   best_other_margin_K=round(max(r[-1] for r in rows if r[0]!='issued'),7),
                   best_reassignment_pct=pct(max(matched)),**summary(rows))
        threshold=limit+1e-6


if __name__=='__main__':
    app=argparse.ArgumentParser(description=__doc__)
    app.add_argument('inputs',type=Path)
    app.add_argument('--out',type=Path,required=True)
    app.add_argument('--hist',type=Path)
    opt=app.parse_args()
    obs=[]
    hist=[]
    for r in path(LocalRecords.from_disk(opt.inputs),hist):
        obs.append(r)
        print(len(obs),r['issued_pct'],r['swap_hot'],r['move_hot'],r['all_hot'],flush=True)
    for name,table in ((opt.out,obs),(opt.hist,hist)):
        if name is None:continue
        with name.open('w',newline='',encoding='utf-8') as f:
            writer=csv.DictWriter(f,fieldnames=list(table[0]),lineterminator='\n')
            writer.writeheader()
            writer.writerows(table)
