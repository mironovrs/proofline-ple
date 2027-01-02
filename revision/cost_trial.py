"""Cost comparison for two agents and two model families.

Use earlier locked runs for the general control. Keep the 29-task candidate
unchanged. For five numerical searches vary the algorithmic caps, keeping
the other 24 observations fixed. Reuse the default observations exactly once.
No hidden model pricing or exchange rate is assumed.
"""
import argparse
import csv
from pathlib import Path
from statistics import mean
import kit_delta


BANDS=('small','medium','bridge','default','stress')
LIMITS={
    'data-center-site-model':('PLAN_SAMPLES',(4,32,256,3000,12000)),
    'frame-extension-method':('SCHEDULE_SAMPLES',(2,64,256,1024,4096)),
    'wind-diaphragm-shear':('MEMBRANE_SAMPLES',(30,105,190,320,1000)),
    'roof-deck-design':('DECK_SAMPLES',(3,45,90,180,720)),
    'seismic-diaphragm-shear':('SEISMIC_SAMPLES',(90,120,180,240,600))}


def read(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as fp:return list(csv.DictReader(fp))


def independent_costs(row):
    x={k:int(row[k]) for k in kit_delta.COST}
    if (x['input_tokens']<x['cached_input'] or min(x.values())<0
           or x['reported_tokens']!=x['input_tokens']+x['output_tokens']):
        raise ValueError('inconsistent token partition')
    x['uncached_input']=x['input_tokens']-x['cached_input']
    return x


def summarize(group):
    costs=[independent_costs(r) for r in group]
    values={k:sum(r[k] for r in costs) for k in costs[0]}
    return dict(n=len(costs),score_M=mean(float(r['M']) for r in group),
                score_Q=mean(float(r['Q']) for r in group),**values)


def cohort(roster,paired):
    spec,_=kit_delta.prior(roster)
    if set(LIMITS)-spec.keys() or any(spec[k][0]!='checks' for k in LIMITS):
        raise ValueError('invalid numerical subgroup')
    data={}
    def add(a,v,t,row,columns):
        key=(a,v,t)
        if key in data:raise ValueError('duplicate cost key')
        q={j:float(row[c+j]) for j,c in zip(('M','Q'),columns)}
        if not (0<=q['M']<=1 and 0<=q['Q']<=1):raise ValueError('invalid score')
        if spec[t][0]=='checks' and q['M']!=q['Q']:raise ValueError('conflicting automatic scores')
        data[key]={**q,**independent_costs(row)}
    for r in read(roster):
        if r['method']=='general':add(r['actor'],'general',r['task'],r,['grade_']*2)
    for r in read(paired):
        add(r['actor'],'candidate',r['task'],r,['current_']*2)
    if set(data)!={(a,v,t) for t in spec for a in ('M','Q') for v in ('general','candidate')}:
        raise ValueError('incomplete cost study')
    return spec,data


def measure(roster,paired,setting,folder):
    spec,data=cohort(roster,paired)
    actor_rows=[]
    for a in ('M','Q'):
        for method in ('general','candidate'):
            rows=[data[a,method,t] for t in spec]
            actor_rows.append(dict(actor=a,method=method,**summarize(rows)))
    built=[]
    series=[]
    default={t:data['M','candidate',t] for t in spec}
    for i,level in enumerate(BANDS):
        if level=='default':
            v={k:default[k] for k in LIMITS}
        else:
            group=kit_delta.collect(setting[level],'M','M',set(LIMITS))
            v={k:dict(M=x['score'],Q=x['score'],**independent_costs(x)) for k,x in group.items()}
        for k,(name,limits) in LIMITS.items():
            built.append(dict(task=k,budget=level,setting=name,limit=limits[i],score=v[k]['M'],
                              **independent_costs(v[k])))
        for scope,group in [('five',list(v.values())),('standardized',list((default|v).values()))]:
            series.append(dict(budget=level,scope=scope,**summarize(group)))
    picks={r['budget']:r for r in series if r['scope']=='standardized'}
    ref=next(r for r in actor_rows if r['actor']=='M' and r['method']=='candidate')
    for col in ('score_M','score_Q',*kit_delta.COST):
        if picks['default'][col]!=ref[col]:raise ValueError('different re-used default')
    kit_delta.save(folder,'cost_actors',actor_rows)
    kit_delta.save(folder,'cost_caps',built)
    kit_delta.save(folder,'cost_series',series)
    return actor_rows,built,series


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('roster',type=Path)
    p.add_argument('paired',type=Path)
    p.add_argument('folder',type=Path)
    for k in BANDS:
        if k!='default':p.add_argument('--'+k,type=Path,nargs='+',required=True)
    opt=p.parse_args()
    args={k:getattr(opt,k) for k in BANDS if k!='default'}
    actors,caps,series=measure(opt.roster,opt.paired,args,opt.folder)
    for row in [*actors,*series]:
        print(row.get('method',row.get('budget')),row.get('actor',row.get('scope')),row['n'],
              round(row['score_M'],6),row['reported_tokens'],row['agent_seconds'])
