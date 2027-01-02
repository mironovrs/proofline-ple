"""Create the new study tables from ordinary kit results.json reports.

The earlier table supplies the complete public roster and its grading types.
Read only measured scores, actor, local judge, elapsed time and generation
usage. Do not select or substitute files by grade. Missing observations in a
study are errors. A public release has a fixed omission list, counted as zero.
"""
import argparse
import csv
import json
from pathlib import Path
from statistics import mean

MODELS={'M':'ministral-8b','Q':'qwen35-9b'}
TYPES={'checks','checks-judge','rubric'}
COST=('agent_seconds','input_tokens','cached_input','output_tokens','reported_tokens')
NINE={'frame-extension-method','mv-conveyance-study','data-hall-device-takeoff','division-26-specifications',
      'heat-rejection-life-cycle-cost','cooling-water-flush-plan','wind-diaphragm-shear',
      'seismic-diaphragm-shear','roof-deck-design'}


def save(folder,name,rows):
    folder=Path(folder)
    folder.mkdir(exist_ok=True,parents=True)
    with (folder/(name+'.csv')).open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def prior(path):
    spec={}
    grades={}
    with Path(path).open(encoding='utf-8',newline='') as f:
        for r in csv.DictReader(f):
            if r['method']!='full':continue
            k=r['task']
            info=r['grading'],int(r['shareable'])
            key=r['actor'],k
            if (info[0] not in TYPES or info[1] not in (0,1) or key in grades
                    or spec.setdefault(k,info)!=info):raise ValueError('roster mismatch')
            grades[key]={s:float(r['grade_'+s]) for s in MODELS}|{s:int(r[s]) for s in COST}
            if info[0]=='checks' and grades[key]['M']!=grades[key]['Q']:raise ValueError('automatic grade')
    if (len(spec)!=29 or sum(t[0]=='checks' for t in spec.values())!=12 or sum(t[1] for t in spec.values())!=24
            or set(grades)!={(a,k) for a in MODELS for k in spec}):raise ValueError('incomplete earlier study')
    return spec,grades


def collect(files,actor,judge,expected,replay=False):
    found={}
    pending=set()
    for file in files:
        trial=json.loads(Path(file).read_text(encoding='utf-8'))
        if (trial['model']!='openai-compatible/'+MODELS[actor] or trial['judge_model']!=MODELS[judge]):
            raise ValueError('incorrect actor or judge in '+str(file))
        for r in trial['tasks']:
            k=r['id']
            # A paused job lists the remaining roster with empty metrics.
            # Keep all measured rows. Require exactly one later measurement
            # for each unrun case. Never substitute a second measured grade.
            if (not replay and r['measured'] is False and r['status']=='not run'
                    and r.get('seconds') is None and r.get('tokens') is None
                    and r.get('score')==0 and k in expected and k not in pending and k not in found):
                pending.add(k)
                continue
            # A failed artifact replay may be followed only by a new reading of
            # that immutable delivery. No missing score can enter the estimates.
            if (replay and trial.get('artifacts') is True and r['measured'] is False
                    and r.get('kind')=='grader failed' and r['status'].startswith('grader failed:')
                    and not r.get('tokens') and r.get('score')==0 and r.get('artifact')
                    and k in expected and k not in found):
                pending.add(k)
                continue
            if (k not in expected or k in found or r['measured'] is not True or
                type(r['score']) not in (float,int) or not 0<=r['score']<=1):
                raise ValueError('missing, unknown or duplicate result '+k)
            # The official runner can finish a failed judge request by
            # replaying the captured files, without regenerating the task.
            recovered=(r['status']=='ok; graded again from its deliverables'
                       and r.get('kind')=='ok' and r.get('reward')==r['score'])
            if r['status']!='ok' and not recovered:
                if not (replay and r['status'].startswith('artifacts empty:') and r['score']==0):
                    raise ValueError('review status on '+k)
            data={'score':r['score']}
            if not replay:
                t=r['tokens']
                if t is None:raise ValueError('no generation usage on '+k)
                values=[int(t.get(x) or 0) for x in ('input','cache','output')]
                if min(values)<0 or values[0]<values[1] or values[0]+values[2]<=0:
                    raise ValueError('invalid trial usage')
                data.update(dict(zip(COST,[r['seconds'],*values,values[0]+values[2]])))
            elif r.get('tokens'):raise ValueError('expected a replay')
            pending.discard(k)
            found[k]=data
    if pending:raise ValueError('unfinished cases '+str(sorted(pending)))
    if set(expected)!=set(found):raise ValueError('incomplete run '+str(sorted(set(expected)-set(found))))
    return found


def generation(spec,actor,runs,other):
    second='Q' if actor=='M' else 'M'
    primary=collect(runs,actor,actor,set(spec))
    eligible={t for t,(kind,_) in spec.items() if kind!='checks'}
    alternative=collect(other,actor,second,eligible,True)
    result={}
    for k in spec:
        p=primary[k]
        other_score=alternative[k]['score'] if k in eligible else p['score']
        result[actor,k]={actor:p['score'],second:other_score,**{s:p[s] for s in COST}}
    return result


def compare(folder,spec,old,new):
    rows=[]
    grouped=[]
    for a in MODELS:
        for t,(kind,share) in spec.items():
            previous=old[a,t]
            current=new[a,t]
            dm,dq=(current[s]-previous[s] for s in ('M','Q'))
            row=dict(task=t,actor=a,grading=kind,shareable=share,earlier_M=previous['M'],earlier_Q=previous['Q'],
                     current_M=current['M'],current_Q=current['Q'],delta_M=dm,delta_Q=dq,
                     worst_delta=min(dm,dq),best_delta=max(dm,dq))
            for s in COST:
                row['earlier_'+s]=previous[s]
                row[s]=current[s]
            rows.append(row)
        for group in ('all','checks','rubric','checks-judge','shareable'):
            selected=[r for r in rows if r['actor']==a and (group=='all' or group==r['grading']
                           or (group=='shareable' and r['shareable']))]
            def avg(col):return mean(r[col] for r in selected)
            r=dict(actor=a,scope=group,tasks=len(selected))
            for s in ('earlier_M','earlier_Q','current_M','current_Q','delta_M','delta_Q','worst_delta','best_delta'):
                r[s]=round(avg(s),9)
            # Sharp range over all common binary judge choices per task.
            if not (r['worst_delta']<=min(r['delta_M'],r['delta_Q'])<=max(r['delta_M'],r['delta_Q'])<=r['best_delta']):
                raise ValueError('inconsistent judge bounds')
            r['gains_both']=sum(x['worst_delta']>0 for x in selected)
            r['losses_both']=sum(x['best_delta']<0 for x in selected)
            r['ties_both']=sum(x['worst_delta']==x['best_delta']==0 for x in selected)
            r['other']=len(selected)-r['gains_both']-r['losses_both']-r['ties_both']
            for s in COST:
                for key in ('earlier_'+s,s):r[key]=sum(x[key] for x in selected)
            grouped.append(r)
    save(folder,'paired_dev',rows)
    save(folder,'paired_summary',grouped)
    return rows,grouped


def archives(folder,spec,groups):
    if any(spec[k][0]!='checks' for k in NINE):raise ValueError('archive type')
    rows=[]
    for actor in ('M',):
        for label in ('earlier','candidate'):
            found=collect(groups[actor,label],actor,actor,NINE)
            for k in spec:
                if k in NINE:rows.append(dict(actor=actor,method=label,task=k,**found[k]))
    save(folder,'general_archives',rows)
    return rows


def publication(folder,spec,files,repeat,alternate):
    shared={k for k,(_,s) in spec.items() if s}
    judged={k for k in shared if spec[k][0]!='checks'}
    initial=collect(files,'M','M',shared)
    again=collect(repeat,'M','M',shared,True)
    other=collect(alternate,'M','Q',judged,True)
    rows=[]
    for k,(g,allowed) in spec.items():
        score=replayed=second=0.
        if allowed:
            score=initial[k]['score']
            replayed=again[k]['score']
            second=other[k]['score'] if k in judged else score
            if g=='checks' and score!=replayed:raise ValueError('automatic replay discrepancy '+k)
        rows.append(dict(task=k,grading=g,shared=allowed,initial=score,replay_M=replayed,replay_Q=second,
                         **{s:initial[k][s] if allowed else 0 for s in COST}))
    save(folder,'public_issue',rows)
    return rows


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('roster',type=Path)
    ap.add_argument('output',type=Path)
    for name in ('m','q','mq','qm','earlier_m','earlier_q','candidate_m','candidate_q','submission','same','other'):
        ap.add_argument('--'+name.replace('_','-'),type=Path,nargs='+')
    opts=ap.parse_args()
    spec,old=prior(opts.roster)
    if opts.m or opts.q or opts.mq or opts.qm:
        current=generation(spec,'M',opts.m,opts.mq)|generation(spec,'Q',opts.q,opts.qm)
        _,table=compare(opts.output,spec,old,current)
        for r in table:
            if r['scope'] in ('all','checks'):print(r)
    if opts.earlier_m or opts.candidate_m or opts.earlier_q or opts.candidate_q:
        batches={(a,c):getattr(opts,c+'_'+a.lower()) for a in ('M',) for c in ('earlier','candidate')}
        archives(opts.output,spec,batches)
    if opts.submission or opts.same or opts.other:
        release=publication(opts.output,spec,opts.submission,opts.same,opts.other)
        print('Public over 29',*[mean(r[k] for r in release) for k in ('initial','replay_M','replay_Q')])
