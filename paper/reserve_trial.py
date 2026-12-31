"""Synthetic modular plant. Verify the robust design and its limiting budget.
All sizes, prices, uncertainties and demands are artificial. No model or network.
"""
from pathlib import Path
import argparse
import csv
import itertools
from fractions import Fraction
from random import Random
import numpy as np
import robust


def generate(seed):
    # Four product families, 0 to 4 units each. A coefficient shock affects
    # every unit of its type. Capacity, cost and weight have different roles.
    rng=Random(seed)
    capacities=np.array([rng.randint(20,65) for _ in range(4)],dtype=np.int64)
    prices=np.array([rng.randint(3,10)+2*k for k in capacities],dtype=np.int64)
    weights=np.array([rng.randint(8,21) for _ in range(4)],dtype=np.int64)
    dr=np.array([rng.randint(2,int(k//3)) for k in capacities],dtype=np.int64)
    dw=np.array([rng.randint(0,5) for _ in range(4)],dtype=np.int64)
    target=2*int((capacities-dr).sum())-rng.randint(0,31)
    envelope=2*int((weights+dw).sum())+rng.randint(0,20)
    # The all-twos design is feasible even at the full uncertainty box.
    return capacities,prices,weights,dr,dw,target,envelope


def problem(case,gamma):
    c,p,w,dc,dw,target,envelope=case
    names='abcd'
    def row(coeff,rad,unit,name,**sense):
        return dict(a=dict(zip(names,coeff.tolist())),radius=dict(zip(names,rad.tolist())),
                    gamma=gamma,unit=unit,id=name,**sense)
    return dict(variables={k:dict(min=0,max=4,integer=True,cost=int(v)) for k,v in zip(names,p)},
                rows=[row(c,dc,'kW','capacity',min=target),row(w,dw,'kg','weight',max=envelope)])


def extreme(twice):
    """Integer lattice of half shocks. Every vertex at half-integer gamma is in this set."""
    return np.array([s for s in itertools.product(range(3),repeat=4) if sum(s)==twice],dtype=np.int64)


def independent(case):
    c,p,w,dc,dw,target,envelope=case
    x=np.array(list(itertools.product(range(5),repeat=4)),dtype=np.int64)
    cost=x@p
    opt=[]
    feasibility=[]
    for j in range(9):
        events=extreme(j)
        # Work entirely in doubled units. Equal budget suffices by monotonicity.
        cap_ok=np.min(x@(2*c-events*dc).T,axis=1)>=2*target
        mass_ok=np.max(x@(2*w+events*dw).T,axis=1)<=2*envelope
        feasible=cap_ok&mass_ok
        assert np.any(feasible)
        opt.append(int(cost[feasible].min()))
        feasibility.append(feasible)
    return x, cost, opt, np.array(feasibility)


def budget_by_vertices(load,spare):
    # Interpolate the worst total loss between successive full-shock vertices.
    # This calculation never sorts individual damage or uses solver coefficients.
    vertices=list(itertools.product((0,1),repeat=len(load)))
    h=[max(sum(int(a)*b for a,b in zip(load,v)) for v in vertices if sum(v)==j)
       for j in range(len(load)+1)]
    for j in range(1,len(h)):
        if h[j]>spare:return Fraction(j-1)+Fraction(int(spare)-h[j-1],h[j]-h[j-1])
    return Fraction(len(load))


def run(seed):
    case=generate(seed)
    c,p,w,dc,dw,target,envelope=case
    x,cost,optimal,feasible=independent(case)
    out=[]
    for j in [0,1,2,3,4,6,8]:
        gamma=j/2
        sol=robust.solve(problem(case,gamma))
        assert sol['status'].startswith('optimal'),(seed,j,sol['status'])
        plan=np.array([sol['values'][k] for k in 'abcd'])
        i,=np.nonzero(np.all(x==plan,axis=1))[0]
        assert feasible[j,i] and int(cost[i])==sol['cost']==optimal[j]
        cap=budget_by_vertices(dc*plan,c@plan-target)
        mass=budget_by_vertices(dw*plan,envelope-w@plan)
        max_gamma=min(cap,mass)
        critical=sol['least_reserve']
        claim=critical[0]['max_gamma'] if critical else 4
        assert abs(float(max_gamma)-claim)<=1.e-9
        assert all(bool(feasible[t,i])==(max_gamma>=Fraction(t,2)) for t in range(9))
        # Ties are left to HiGHS. Provide the full range over optimum designs.
        options=feasible[j]&(cost==optimal[j])
        survive=feasible[3,options]
        out.append(dict(seed=seed,gamma=gamma,cost=optimal[j],premium_pct=round(100*(optimal[j]/optimal[0]-1),7),
                        maximum_budget=str(max_gamma),passes_at_1_5=int(feasible[3,i]),
                        tied_designs=int(options.sum()),all_ties_pass=int(survive.all()),any_tie_passes=int(survive.any()),
                        modules=''.join(str(int(q)) for q in plan)))
    return out


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--out',type=Path,required=True)
    opt=ap.parse_args()
    records=[]
    for seed in range(1701,1829):records.extend(run(seed))
    for j in [0,.5,1,1.5,2,3,4]:
        sel=[r for r in records if r['gamma']==j]
        print(j,len(sel),sum(r['passes_at_1_5'] for r in sel),
              sum(r['all_ties_pass'] for r in sel),sum(r['any_tie_passes'] for r in sel),
              np.round(np.percentile([r['premium_pct'] for r in sel],[10,50,90]),3))
    with opt.out.open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(records[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(records)
