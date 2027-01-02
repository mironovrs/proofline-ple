"""Reset controller experiment on one approved project.

Use a Python environment with the entry root on sys.path. Pass the original
project directory containing the participant's cooling design documents.
The experiment saves aggregate numerical diagnostics only. Measurements here
do not involve a task judge or a language model.
"""
import argparse
import csv
from pathlib import Path
from statistics import median
import time

import numpy as np
import cooling
import lifecycle
from recordset import LocalRecords


def bench(p,q,a,levels,repeat=3,surface=None):
    """Hold the selected hardware, flow and reserve convention fixed."""
    if repeat<1:raise ValueError('positive repetitions')
    n=levels
    floors=np.unique(np.r_[np.linspace(q.min_t,q.max_t,n),a.F[0]])
    offsets=np.unique(np.r_[np.linspace(0,q.max_t-max(p.wet),n),a.O[0]])
    f,o=np.meshgrid(floors,offsets,indexing='ij')
    count=int(f.size)
    flow=float(a.Q[0])
    def split():
        table=lifecycle.reset_table(p,q,a.cell,a.n,flow,floors,offsets,a.method)
        return table.cost,table.utilization,table.metered
    def direct():
        by_price,by_limit,by_meter=[],[],[]
        for start in range(0,count,128):
            s=slice(start,start+128)
            z=lifecycle.evaluate(p,q,a.cell,a.n,flow,f.ravel()[s],o.ravel()[s],reserve=.0008,method=a.method)
            by_price.append(z.cost.lcc)
            by_limit.append(z.worst)
            by_meter.append(np.maximum.reduce([z.exceed[k] for k in ('water','peak','makeup','blowdown')]))
        return tuple(np.concatenate(t).reshape(f.shape) for t in (by_price,by_limit,by_meter))
    def eligibility(x):
        cost,lim,meter=x
        if any(v.shape!=f.shape or not np.isfinite(v).all() for v in x):
            raise ValueError('incomplete reset evaluation')
        return (lim<=1.+1.e-9)&(meter<=1.-.001)
    def choice(x):
        cost=x[0]
        eligible=eligibility(x)
        valid=cost[eligible]
        return (int(eligible.sum()),float(min(valid)) if valid.size else None)
    # Both functions warmed once. Vary order to reduce drift.
    sa,da=split(),direct()
    tests=(direct,split)
    times={f:[] for f in tests}
    for i in range(repeat):
        for test in (tests if i%2==0 else tests[::-1]):
            start=time.perf_counter()
            test()
            times[test].append(time.perf_counter()-start)
    cost_diff,limit_diff,meter_diff=[float(abs(x-y).max()) for x,y in zip(sa,da)]
    changed_gate=(sa[1]<=1.+1.e-8)!=(da[1]<=1.+1.e-8)
    changed_eligible=eligibility(sa)!=eligibility(da)
    passed=int(np.count_nonzero(changed_gate|changed_eligible))
    nsplit,vsplit=choice(sa)
    ndirect,vdirect=choice(da)
    consistent=(nsplit==ndirect and ((vsplit is None and vdirect is None) or
        (vsplit is not None and vdirect is not None and abs(vsplit-vdirect)<.005)))
    if surface is not None and vdirect is not None:
        # Plot fractions of each search range without publishing the project
        # limits or its weather observations. Keep the extra occupied setting.
        def percent(axis):
            span=float(axis[-1]-axis[0])
            if span<=0:raise ValueError('single setting')
            return (axis-axis[0])/span*100
        y,x=percent(floors),percent(offsets)
        for i,j in np.ndindex(f.shape):
            eligible=da[1][i,j]<=1.+1.e-9 and da[2][i,j]<=1.-.001
            surface.append(dict(lower_percent=float(y[i]),offset_percent=float(x[j]),
                    valid=int(eligible),within_limits=int(da[1][i,j]<=1.+1.e-8),
                    excess_percent=100*(float(da[0][i,j])/vdirect-1) if eligible else ''))
    return dict(levels=levels,pairs=count,profiles=len(floors)+len(offsets),cost_error=cost_diff,
        utilization_error=limit_diff,permit_error=meter_diff,changed=passed,same_selection_value=int(consistent),
        changed_eligible=int(changed_eligible.sum()),changed_screen=int(changed_gate.sum()),
        valid_direct=ndirect,valid_split=nsplit,min_direct=vdirect,min_split=vsplit,
        seconds_direct=median(times[direct]),seconds_split=median(times[split]),
        **{f'seconds_{op}_{j+1}':v for op,k in [('split',split),('direct',direct)]
           for j,v in enumerate(times[k])},
        trials=repeat,weather_bins=len(p.hours))


def measure(records,folder,repeat=3,levels=(8,16,32,64)):
    p=cooling.read(records)
    lifecycle.terms(records,p)
    profiles=[]
    settings=[]
    surfaces=[]
    for i,q in enumerate(p.plants.values(),1):
        for safety in (.003,.001):
            scores=[]
            for mode in (False,True):
                start=time.perf_counter()
                a=lifecycle.proposals(p,q,1,safety,stress=False,refine=mode)
                elapsed=time.perf_counter()-start
                pairs,traces,accepted,missed=a.schedule_grid
                ok=bool(a.worst[0]<=1.+1.e-8)
                meter=max(a.exceed[t][0] for t in ('water','peak','makeup','blowdown'))
                scores.append(float(a.cost.lcc[0]))
                settings.append(dict(plant=i,reserve=safety,reset_search=int(mode),elapsed=elapsed,passed=int(ok),
                    present=scores[-1],extra_savings=scores[0]-scores[-1],max_ratio=float(a.worst[0]),
                    meter_ratio=float(meter),pairs=pairs,profiles=traces,passes=accepted,grids_omitted=missed,
                    direct_trials=a.tries,direct_pass=a.ok))
            if safety==.001:
                for size in levels:
                    cells=[] if size==max(levels) else None
                    row=bench(p,q,a,size,repeat,cells)
                    if cells:surfaces.extend(dict(plant=i,**v) for v in cells)
                    profiles.append(dict(plant=i,**row))
                    print(i,size,row['pairs'],row['changed'],row['cost_error'],flush=True)
    out=Path(folder)
    out.mkdir(exist_ok=True,parents=True)
    for name,data in [('controllers',settings),('pairs',profiles),('surface',surfaces)]:
        if not data:continue
        with (out/('reset_'+name+'.csv')).open('w',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=data[0].keys(),lineterminator='\n')
            w.writeheader()
            w.writerows(data)
    for row in profiles:
        if row['changed'] or not row['same_selection_value'] or row['cost_error']>=.005:
            raise ValueError('review differences before interpreting pairwise timings')
    return settings,profiles


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('--repeat',type=int,default=3)
    a=parser.parse_args()
    measure(LocalRecords.from_disk(a.project),a.out,a.repeat)
