"""Conditional paired search study. Run against your authorized project directories."""
import argparse
import csv
import json
import sys
import time
from pathlib import Path
import numpy as np
from pymoo.algorithms.moo.nsga2 import NSGA2
from pymoo.core.problem import ElementwiseProblem
from pymoo.indicators.hv import HV
from pymoo.optimize import minimize
from pymoo.util.nds.non_dominated_sorting import NonDominatedSorting

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from temporary import Frame,INPUTS
from issue import records
from schedule import priority_decoder,optimize,replay
from campus import design
from engineering import verify_exchange

SEEDS=range(710,730)
N=1024
BUDGETS=(32,128,512,N)


def write(target,rows):
    with open(target,'w',encoding='utf-8',newline='') as f:
        out=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        out.writeheader()
        out.writerows(rows)


def parse_frame(root):
    p=next(root.rglob('*temporary_works_procedure.md'))
    base=p.parent.parent
    inputs={n:records((base/folder/(n+'.csv')).read_text(encoding='utf-8-sig'))
            for folder,names in INPUTS.items() for n in names.split()}
    inputs['parameters']=records(next(p.parent.glob('*_parameters.csv')).read_text(encoding='utf-8-sig'))
    return Frame(inputs,p.read_text(encoding='utf-8-sig'))


def run_nsga(frame,deadline,seed):
    ids,decode,_,_=priority_decoder(frame.blocks,frame.caps,deadline)
    rows=[]
    elite=[]
    class Programme(ElementwiseProblem):
        def _evaluate(self,x,out,*args,**kwargs):
            key,starts,release=decode(dict(zip(ids,x)))
            out['F']=[key[1],key[2]]
            out['G']=[release-deadline]
            rows.append([len(rows)+1,key[2],key[1],release])
            if not elite or key<elite[0]:
                elite[:]=[key,starts]
    job=Programme(n_var=len(ids),n_obj=2,n_ieq_constr=1,xl=0,xu=1)
    result=minimize(job,NSGA2(pop_size=32),('n_gen',N//32),seed=seed,verbose=False)
    assert result.algorithm.evaluator.n_eval==len(rows)==N
    return elite[1],rows


def feasible_front(rows,deadline,n):
    valid=[r for r in rows if r[3]<=deadline]
    if not valid:
        return None,[],0.
    points=np.unique(np.array([(r[1],r[2]) for r in valid]),axis=0)
    front=points[NonDominatedSorting().do(points,only_non_dominated_front=True)]
    hv=HV(ref_point=np.ones(2))(front/np.array([deadline,n*deadline]))
    return min(valid,key=lambda r:(r[2],r[1])),front,float(hv)


def schedule_study(root,out):
    frame=parse_frame(root)
    deadline=int(frame.rules['programme_deadline_days'])
    rows=[]
    pareto=[]
    for seed in SEEDS:
        for method in ('restart','local','nsga2'):
            before=time.perf_counter()
            if method=='nsga2':
                starts,plans=run_nsga(frame,deadline,seed)
            else:
                starts,info=optimize(frame.blocks,frame.caps,deadline,N,seed,method)
                plans=info['samples']
            seconds=time.perf_counter()-before
            check=replay(frame.blocks,frame.caps,starts)
            if method=='restart' and seed==min(SEEDS):
                ref=plans[0]
                print('Issued order',ref,flush=True)
                write(out/'reference.csv',[dict(finish=ref[1],sum_days=ref[2],release=ref[3],
                       count=len(frame.blocks),deadline=deadline)])
            for count in BUDGETS:
                best,front,area=feasible_front(plans[:count],deadline,len(frame.blocks))
                if count==N and best:
                    assert best[2]==check['sum_completion'] and best[1]==check['makespan']
                    assert max(starts[b.key]+max([b.duration]+[u.stop for u in b.uses])
                               for b in frame.blocks)<=deadline
                    for x,y in front:
                        pareto.append(dict(method=method,seed=seed,finish=x,sum_days=y))
                rows.append(dict(method=method,seed=seed,budget=count,
                        feasible=sum(r[3]<=deadline for r in plans[:count]),
                        sum_days=best[2] if best else None,finish=best[1] if best else None,
                        release=best[3] if best else None,hv=round(area,9),
                        seconds_full=round(seconds,5) if count==N else None))
        print('Completed seed',seed,[r['sum_days'] for r in rows[-9::4]],flush=True)
        write(out/'programmes.csv',rows)
        write(out/'fronts.csv',pareto)
    print(json.dumps(inference(rows),indent=2))


def inference(rows):
    a={m:{int(r['seed']):int(r['sum_days']) for r in rows if r['method']==m and
          int(r['budget'])==N and r['sum_days']} for m in ['local','restart','nsga2']}
    stats={}
    for baseline in ['restart','nsga2']:
        common=sorted(set(a['local'])&set(a[baseline]))
        delta=np.array([a[baseline][s]-a['local'][s] for s in common])
        if not len(delta):continue
        means=np.random.default_rng(3107).choice(delta,(10000,len(delta))).mean(axis=1)
        stats[baseline]=dict(seeds=len(delta),reduction=delta.mean(),
            wins=int(sum(delta>0)),ties=int(sum(delta==0)),
            ci95=list(np.quantile(means,[.025,.975])))
    return stats


def site_study(root,out):
    data=json.loads(next(root.rglob('agent_view.json')).read_text(encoding='utf-8'))
    rows=[]
    for seed in SEEDS:
        for n in [16,64,256,1024,3000]:
            try:
                raw,log=design(data,n,seed)
                verify_exchange(raw,data)
                rows.append(dict(seed=seed,budget=n,candidates=log['candidates'],
                       status='flagged' if log['flags'] else 'clean',
                       final_cost=round(log['costs'][-1],4),peak_db=round(log['peak_db'],4)))
            except ValueError as exc:
                if 'no layout' not in str(exc):raise
                rows.append(dict(seed=seed,budget=n,candidates=0,status='no_layout',final_cost=None,peak_db=None))
        write(out/'site.csv',rows)
        print('Completed site seed',seed,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--frame',type=Path)
    parser.add_argument('--site',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    opt=parser.parse_args()
    opt.out.mkdir(exist_ok=True,parents=True)
    if opt.frame:schedule_study(opt.frame,opt.out)
    if opt.site:site_study(opt.site,opt.out)
