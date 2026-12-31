"""Compare exact reserves at minimum cost. Inputs are synthetic modules only.

The default report uses the submitted SciPy version. --second can describe
a run of reserve_trial.py on another installation. Each resulting design is
checked directly against the complete equal-cost set.
"""
import argparse
import csv
from fractions import Fraction
from pathlib import Path
from statistics import median

import numpy as np
from reserve_trial import generate, independent, budget_by_vertices


def table(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
    out={(int(r['seed']),Fraction(r['gamma'])):r for r in rows}
    assert len(out)==len(rows)==7*128
    return out


def plans(seed):
    case=generate(seed)
    c,prices,w,dc,dw,target,envelope=case
    x,cost,opt,feasible=independent(case)
    for t in (0,1,2,3,4,6,8):
        result={}
        for u in x[feasible[t] & (cost==opt[t])]:
            key=''.join(str(int(q)) for q in u)
            gamma=min(budget_by_vertices(dc*u,c@u-target),
                      budget_by_vertices(dw*u,envelope-w@u))
            assert gamma>=Fraction(t,2)
            result[key]=gamma
        yield Fraction(t,2),opt[t],result


def compare(first,second=None):
    rows=[]
    for seed in range(1701,1829):
        for g,price,reserves in plans(seed):
            def check(tab):
                r=tab[seed,g]
                plan=r['modules']
                assert int(r['cost'])==price and int(r['tied_designs'])==len(reserves)
                assert Fraction(r['maximum_budget'])==reserves[plan]
                assert int(r['passes_at_1_5'])==int(reserves[plan]>=Fraction(3,2))
                return plan
            a=check(first)
            b=check(second) if second else None
            best=min(reserves,key=lambda k:(-reserves[k],k))
            row=dict(seed=seed,gamma=str(g),cost=price,cheapest=len(reserves),
                     min_reserve=str(min(reserves.values())),max_reserve=str(reserves[best]),
                     safest_modules=best,default_modules=a,default_reserve=str(reserves[a]),
                     extra_no_cost=str(reserves[best]-reserves[a]))
            if b is not None:
                row.update(other_modules=b,other_reserve=str(reserves[b]))
            rows.append(row)
    return rows


if __name__=='__main__':
    here=Path(__file__).resolve().parent
    parser=argparse.ArgumentParser()
    parser.add_argument('--first',type=Path,default=here/'tables'/'threshold.csv')
    parser.add_argument('--second',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    opt=parser.parse_args()
    rows=compare(table(opt.first),table(opt.second) if opt.second else None)
    ties=[r for r in rows if r['cheapest']>1]
    variable=[r for r in ties if r['min_reserve']!=r['max_reserve']]
    gains=[Fraction(r['extra_no_cost']) for r in rows if r['extra_no_cost']!='0']
    print(f'{len(ties)} ties, {len(variable)} with different reserves. '
          f'{len(gains)} designs can improve for free.')
    print('Median positive gain',float(median(gains)) if gains else '-')
    if opt.second:
        for k in ('modules','reserve'):
            print(k,'changed',sum(r['default_'+k]!=r['other_'+k] for r in rows))
    with opt.out.open('w',encoding='utf-8',newline='') as f:
        out=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        out.writeheader()
        out.writerows(rows)
