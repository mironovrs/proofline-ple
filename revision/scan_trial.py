"""Check the tiled search against earlier direct runs, then scan each bounded lattice."""
import argparse
import csv
from pathlib import Path
import numpy as np
import lifecycle
import cooling
import reset_scan
from recordset import LocalRecords


def measure(records,folder):
    p=cooling.read(records)
    lifecycle.terms(records,p)
    with (folder/'reset_pairs.csv').open(encoding='utf-8-sig',newline='') as fp:
        previous=list(csv.DictReader(fp))
    rows=[]
    for i,q in enumerate(p.plants.values(),1):
        a=lifecycle.proposals(p,q,1,.001,stress=False)
        comparisons=agreements=0
        delta=0.
        for r in previous:
            if int(r['plant'])!=i:continue
            n=int(r['levels'])
            floors=np.unique(np.r_[np.linspace(q.min_t,q.max_t,n),a.F[0]])
            offsets=np.unique(np.r_[np.linspace(0,q.max_t-max(p.wet),n),a.O[0]])
            s=reset_scan.plant(p,q,a,(.001,),settings=(floors,offsets))
            comparisons+=1
            if (s.pairs!=int(r['pairs']) or s.profiles!=int(r['profiles']) or
                    s.passes[.001]!=int(r['valid_direct'])):
                raise ValueError('inconsistent eligibility')
            if s.passes[.001]:
                delta=max(delta,abs(s.choices[.001].cost-float(r['min_direct'])))
            agreements+=1
        if comparisons!=4 or delta>.005:raise ValueError('check smaller comparisons')
        full=reset_scan.plant(p,q,a,(0.,.0005,.001,.0015,.002,.0025,.003,.0035,.004))
        print(i,full.pairs,full.profiles,agreements,delta,flush=True)
        for reserve,point in full.choices.items():
            if point is None:raise ValueError('no eligible control')
            # Directly re-simulate every retained minimum with both settings active.
            z=lifecycle.evaluate(p,q,a.cell,a.n,a.Q[0],point.floor,point.offset,a.cycles[0],
                                 a.cls,a.mat,a.method)
            actual=float(z.cost.lcc[0])
            m=max(float(z.exceed[k][0]) for k in ('water','peak','makeup','blowdown'))
            if (abs(actual-point.cost)>.005 or m>1.-reserve+1.e-10 or z.worst[0]>1+1.e-9
                    or abs(m-point.metered)>1.e-10):raise ValueError('direct replay')
            rows.append(dict(plant=i,reserve=reserve,pairs=full.pairs,profiles=full.profiles,
                             eligible=full.passes[reserve],meter=point.metered,cost=point.cost,
                             replay=actual,increment=actual-full.choices[0.].cost,
                             smaller_grids=agreements,worst_difference=delta))
    with (folder/'reset_schedule.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    return rows


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    measure(LocalRecords.from_disk(args.project),args.out)
