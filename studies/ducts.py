"""Trace the cost of a reserve on mutual heating. Takes a local, authorized input directory.

Always hold the schedule's own duty, termination values and voltage limits fixed.
Each row reports changes relative to the original design, without job identifiers.
"""
from pathlib import Path
import argparse
import csv
import math
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

import cables
import cable_issue
from recordset import LocalRecords


def reserve_path(rec,end=1.20):
    p=cables.read(rec)
    first=None
    previous=-math.inf
    a=1.
    while a<=end:
        solution=cables.solve(p,neighbor_factor=a)
        if first is None:first=solution
        if any(state!=0 for *_,state in solution.scenarios):
            raise RuntimeError('at least one master was not solved to its requested tolerance')
        if solution.cost<previous-.011:raise ValueError('reserve should not lower the minimum')
        # Replay against the unmodified calculation data and independently reconstruct the stress.
        cable_issue.replay(cable_issue.issue(rec,p,solution),p)
        margin=min(cables.thermal_headroom(p,o) for o in solution.plan.values())
        if not math.isfinite(margin) or margin<a-1e-8:raise ValueError('invalid reciprocal limit')
        for o in solution.plan.values():
            if o.rise==0:continue
            bank=p.banks[o.line.bank]
            power={}
            for x in solution.plan.values():
                if x.line.bank!=o.line.bank:continue
                for pos in x.slots:
                    power[pos]=p.lf*x.line.ccc*(a*x.line.actual/x.sets)**2*x.phase.hot
            def coords(k):return bank.xy[bank.slots.index(k)]
            for pos in o.slots:
                x,y=coords(pos)
                other=0.
                for k,watts in power.items():
                    if k==pos:continue
                    u,v=coords(k)
                    other+=watts*p.rho/math.tau*math.log(math.hypot(u-x,v+y)/math.hypot(u-x,v-y))
                w=o.phase
                rad=(p.rhoi*math.log(1000*w.od/math.sqrt(w.area))+
                     p.rhop*math.log(bank.outside/bank.inside)+p.rho*math.log(bank.db/bank.outside)+
                     p.enc*math.log(4*bank.L/bank.db))/math.tau+p.air
                self_heat=(o.line.current/o.sets)**2*o.line.ccc*w.hot*rad
                if o.line.ambient+other+self_heat>90+1e-6:raise ValueError('slot thermal balance')
        changed=sum((o.phase,o.sets)!=(first.plan[k].phase,first.plan[k].sets) for k,o in solution.plan.items())
        moved=sum(set(o.slots)!=set(first.plan[k].slots) for k,o in solution.plan.items() if o.slots)
        yield dict(required_pct=round(100*(a-1),7),available_pct=round(100*(margin-1),7),
                   cost_index=round(solution.cost/first.cost*100,7),resized=changed,reassigned=moved,
                   gap=round(abs(solution.cost-solution.bound)/solution.cost,9))
        # Until the first binding threshold, this plan remains feasible. Tightening the box
        # can only remove plans. Probe 1e-6 past it to avoid sitting on a solver tolerance.
        previous=solution.cost
        a=margin+1e-6


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('inputs',type=Path)
    ap.add_argument('out',type=Path)
    opt=ap.parse_args()
    rows=list(reserve_path(LocalRecords.from_disk(opt.inputs)))
    with opt.out.open('w',newline='',encoding='utf-8') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows),'segments with unaltered circuit obligations')
