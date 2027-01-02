"""Recompute paired results from the public tables, using decimal scores.

One row is a problem, one actor and one procedure. A judge replay never
becomes a new generation. A different judge may be used for each task in
the sensitivity analysis, but that judge must read both versions. These are
ranges over the observed readings. No sampling distribution is assumed.
"""
import argparse
from collections import Counter
import csv
from decimal import Decimal as D
from itertools import product
from pathlib import Path
from statistics import mean

ACTORS=('M','Q')
COSTS=('agent_seconds','input_tokens','cached_input','output_tokens','reported_tokens')
EXPECTED=Counter({'checks':12,'checks-judge':3,'rubric':14})


def require(test,reason):
    if not test:raise ValueError(reason)


def rows(root,table):
    p=Path(root)/(table+'.csv')
    with p.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f,strict=True)
        data=list(reader)
        require(data and len(reader.fieldnames)==len(set(reader.fieldnames)),table+' header')
        require(all(None not in row and None not in row.values() for row in data),table+' ragged row')
        return data


def keys(items,*cols):
    def index(r):return tuple(r[c] for c in cols)
    result={index(r):r for r in items}
    require(len(result)==len(items),'duplicate record')
    return result


def same(x,y):
    if abs(D(str(x))-D(str(y)))>D('0.0000000006'):raise ValueError('inconsistent aggregate')


def point(r,c):
    x=D(r[c])
    require(x.is_finite() and 0<=x<=1,'score out of range')
    return x


def usage(r,pre='',empty=False):
    sec,prompt,hit,out,total=[int(r[pre+k]) for k in COSTS]
    require(min(sec,prompt,hit,out,total,prompt-hit)>=0 and total==prompt+out,'usage')
    require((total==0)==empty and (not empty or sec==0),'unmeasured usage')
    return sec,prompt,hit,out,total


def band(v):
    """Sharp endpoints by separability. The two readings of one task are paired."""
    return tuple(mean(f(x) for x in v) for f in (min,max))


def drop_one(v):
    """Range of fixed-judge means when removing exactly one whole problem."""
    return (sum(v)-max(v))/(len(v)-1),(sum(v)-min(v))/(len(v)-1)


def direction(a,b):
    if min(a,b)>0:return 'up'
    if max(a,b)<0:return 'down'
    if a==b==0:return 'equal'
    return 'mixed'


def study(old,root):
    history=keys(rows(old,'runs'),'task','actor','method')
    spec={t:(r['grading'],r['shareable']) for (t,a,v),r in history.items() if a=='M' and v=='full'}
    require(Counter(x[0] for x in spec.values())==EXPECTED,'grading mix')
    require(Counter(x[1] for x in spec.values())==Counter({'1':24,'0':5}),'public split')
    require(set(history)==set(product(spec,ACTORS,('general','full'))),'earlier observations')
    data=keys(rows(root,'paired_dev'),'task','actor')
    require(set(data)==set(product(spec,ACTORS)),'paired observations')
    checks=keys(rows(root,'paired_summary'),'actor','scope')
    scopes=('all','checks','checks-judge','rubric','shareable')
    require(set(checks)==set(product(ACTORS,scopes)),'paired summaries')
    for (t,a,v),r in history.items():
        usage(r)
        require(spec[t]==(r['grading'],r['shareable']),'earlier roster')
        m,q=[point(r,'grade_'+j) for j in ACTORS]
        if spec[t][0]=='checks':require(m==q,'automatic control')
    dif={}
    for (t,a),r in data.items():
        prior=history[t,a,'full']
        require(spec[t]==(r['grading'],r['shareable']),'new roster')
        require(usage(r,'earlier_')==usage(prior),'costs for earlier method')
        usage(r)
        pair=[]
        for j in ACTORS:
            x,y=point(r,'earlier_'+j),point(r,'current_'+j)
            require(x==point(prior,'grade_'+j),'earlier score')
            same(y-x,r['delta_'+j])
            pair.append(y-x)
        if spec[t][0]=='checks':require(pair[0]==pair[1],'automatic replay')
        dif[t,a]=tuple(pair)
        same(min(pair),r['worst_delta'])
        same(max(pair),r['best_delta'])
    for (a,kind),r in checks.items():
        sample=[t for t,(g,s) in spec.items() if kind in ('all',g) or (kind=='shareable' and s=='1')]
        require(len(sample)==int(r['tasks']),'paired count')
        for c in ['earlier_M','earlier_Q','current_M','current_Q','delta_M','delta_Q','worst_delta','best_delta']:
            same(mean(D(data[t,a][c]) for t in sample),r[c])
        for k in COSTS:
            for c in (k,'earlier_'+k):require(sum(int(data[t,a][c]) for t in sample)==int(r[c]),'cost sums')
        s=Counter(direction(*dif[t,a]) for t in sample)
        for k,c in zip(('up','down','equal','mixed'),('gains_both','losses_both','ties_both','other')):
            require(s[k]==int(r[c]),'direction counts')
    return spec,data,history,dif


def comparison(spec,dif):
    report=[]
    for actors in (('M',),('Q',),ACTORS):
        sample={t:tuple(mean(dif[t,a][i] for a in actors) for i in (0,1)) for t in spec}
        results=list(sample.values())
        lo,hi=band(results)
        row=dict(actor=''.join(actors),n=len(results),lower=lo,upper=hi)
        for i,j in enumerate(ACTORS):
            v=[x[i] for x in results]
            left,right=drop_one(v)
            row[j]=mean(v)
            row[j+'_min']=left
            row[j+'_max']=right
        report.append(row)
    winners=[]
    for index,name in [(0,'M'),(1,'Q'),(None,'both')]:
        tally=Counter()
        for t in spec:
            a,b=(dif[t,k] for k in ACTORS)
            if index is None:
                x,y=direction(*a),direction(*b)
                outcome='sensitive' if 'mixed' in (x,y) else (
                    'both' if x==y=='up' else 'M only' if x=='up' else 'Q only' if y=='up' else 'neither')
            else:
                x,y=a[index],b[index]
                outcome='both' if min(x,y)>0 else 'M only' if x>0 else 'Q only' if y>0 else 'neither'
            tally[outcome]+=1
        winners.append([name,*[tally[s] for s in ('both','M only','Q only','neither','sensitive')]])
    return report,winners


def releases(spec,old,root):
    before=keys(rows(old,'release'),'task')
    after=keys(rows(root,'public_issue'),'task')
    require(set(before)==set(after)=={(t,) for t in spec},'public roster')
    records=[]
    for name,group,cols in (('Initial',before,['submitted_files','submitted_replay','submitted_qwen']),
                            ('Revised',after,['initial','replay_M','replay_Q'])):
        scores=[]
        for t,(g,s) in spec.items():
            r=group[t,]
            require(r['grading']==g and r['shared']==s,'public mask')
            grades=tuple(point(r,k) for k in cols)
            if s=='0':require(max(grades)==0,'omitted scores')
            if g=='checks':require(len(set(grades))==1,'replay moved automatic score')
            if name=='Revised':usage(r,empty=s=='0')
            scores.append(grades)
        drift=[abs(x-y) for t,(x,y,_) in zip(spec,scores) if spec[t][0]!='checks' and spec[t][1]=='1']
        records.append([name,*map(mean,zip(*scores)),mean(drift),max(drift)])
    return records


def actor_gap(spec,data,matched):
    """Split the M minus Q actor gap without replacing any primary grade."""
    focus=set(matched)
    if not focus or not focus < set(spec):
        raise ValueError('need matched rows and a complement')
    out=[]
    for j in ACTORS:
        col='current_'+j
        gap={t:point(data[t,'M'],col)-point(data[t,'Q'],col) for t in spec}
        total=sum(gap.values())
        absolute=sum(abs(x) for x in gap.values())
        for label,subset in [('All',set(spec)),('Matching reports',focus),('Remaining',set(spec)-focus)]:
            subtotal=sum(gap[t] for t in subset)
            weight=sum(abs(gap[t]) for t in subset)
            out.append([j,label,len(subset),subtotal,subtotal/len(subset),
                        subtotal/total if total else 'undefined',weight/absolute if absolute else 'undefined'])
    return out


def render(columns,data):
    def label(x):return f'{x:.6f}' if isinstance(x,D) else str(x)
    body=[columns,['---']*len(columns),*data]
    require(all(len(r)==len(columns) for r in body),'table width')
    return '\n'.join('| '+' | '.join(map(label,r))+' |' for r in body)


def ordinary(spec,data,experiments):
    """Compare the two general controllers, then restore revised dispatch."""
    from kit_delta import NINE
    arms=('earlier','candidate')
    tasks=sorted(NINE)
    require(len(tasks)==9 and all(spec[t][0]=='checks' for t in tasks),'archive subset')
    records=keys(experiments,'task','actor','method')
    observed=tuple(sorted({a for _,a,_ in records}))
    require(observed in (('M',),ACTORS) and set(records)==set(product(tasks,observed,arms)),'archive cohort')
    groups=[]
    effects=[]
    for actor in observed:
        vectors=[]
        for key,label in (('earlier','First controller'),('candidate','Revised controller'),
                          ('routed','Revised with dispatch')):
            trial=([data[t,actor] for t in tasks] if key=='routed' else
                   [records[t,actor,key] for t in tasks])
            scores=[point(x,'current_M' if key=='routed' else 'score') for x in trial]
            costs=[usage(v) for v in trial]
            vectors.append(scores)
            groups.append([actor,label,len(scores),sum(v>0 for v in scores),mean(scores),
                           sum(c[-1] for c in costs),sum(c[0] for c in costs)])
        for label,(left,right) in zip(('Change controller','Restore dispatch'),zip(vectors,vectors[1:])):
            changes=[b-a for a,b in zip(left,right)]
            effects.append([actor,label,sum(x>0 for x in changes),sum(x==0 for x in changes),
                            sum(x<0 for x in changes),mean(changes),*drop_one(changes)])
    return groups,effects


def evaluate(old,root,with_release=False,with_archives=False):
    spec,data,history,dif=study(old,root)
    bounds,winners=comparison(spec,dif)
    main=[]
    for a in ACTORS:
        for method in ('general','full','revised'):
            bank=[history[t,a,method] if method!='revised' else data[t,a] for t in spec]
            key='current_' if method=='revised' else 'grade_'
            m,q=[mean(point(r,key+j) for r in bank) for j in ACTORS]
            secs,ins,hits,outs,tokens=map(sum,zip(*(usage(r) for r in bank)))
            main.append([a,{'full':'initial','general':'general','revised':'revised'}[method],m,q,
                         ins-hits,hits,outs,tokens,secs])
    report=[
        '# Paired local measurements',
        'M denotes Ministral 8B and Q denotes Qwen 3.5 9B. Both generated work. Each local judge read the '
        'same output where the task called for judgment. Twelve automatic tasks have one score recorded twice. '
        'The general and initial rows come from the earlier study. '
        'The revision is a later pass on the same roster. A row is an average of 29 grades. Usage is summed once.',
        render(['Actor','Procedure','M grade','Q grade','Fresh input','Cache','Output','Tokens','Seconds'],main),
        '## How much changes with the judge?',
        'Each entry below is a mean change from initial to revised on the same task and actor. '
        'A common judge reads both versions per task. The last row averages actors within task before '
        'choosing a judge. Summing the smaller of the two differences on each task gives the lowest possible '
        'mean over these choices. Taking the larger gives the highest. The two endpoints describe observed '
        'judgments only. They give no estimate of uncertainty on new tasks.',
        render(['Actor','M change','Q change','Lowest','Highest'],
               [[r['actor'],r['M'],r['Q'],r['lower'],r['upper']] for r in bounds]),
        'For a fixed judge, omit each of the 29 tasks in turn. The ranges below bound the mean change on '
        'the remaining 28. Each omission removes both versions and, for MQ, both actors.',
        render(['Actor','M minimum','M maximum','Q minimum','Q maximum'],
               [[r['actor'],r['M_min'],r['M_max'],r['Q_min'],r['Q_max']] for r in bounds]),
        '## Whose grade increased?',
        'A positive change is a gain. A tie counts as no increase. In the last row each actor must '
        'have the same direction under both judges, including ties. Any disagreement for either actor '
        'puts the task in the sensitive column.',
        render(['Judge','Both actors','Only M','Only Q','Neither','Sensitive'],winners)]
    if (root/'reissue.csv').is_file():
        from reissue import cohort
        selected=cohort(root,old)
        report.extend(['## Do the largest grade gaps imply different work?',
            'Subtract the current Q actor grade from the M actor grade on each task under one judge. '
            'On three report tasks the two actors and the M export have identical document members. '
            'The recorded messages differ only by a file digest. The binary wrappers differ and one '
            'grade per actor came from generation, the other from replay. See the [matching rule](METHODS.md#do-two-reports-say-the-same-thing).',
            render(['Task','M actor, M judge','Q actor, M judge','M actor, Q judge','Q actor, Q judge'],
                   [[t,*[point(data[t,a],"current_"+j) for j in ACTORS for a in ACTORS]] for t in selected]),
            'The signed share divides the group sum by the 29-task sum. It can exceed one or fall below zero '
            'when effects offset. The absolute share uses sums of absolute gaps instead. '
            'The remaining rows show sensitivity to the three records. All 29 stay in the reported means.',
            render(['Judge','Subset','Tasks','Sum','Mean','Signed share','Absolute share'],
                   actor_gap(spec,data,selected))])
    if with_archives:
        groups,effects=ordinary(spec,data,rows(root,'general_archives'))
        report.extend(['## Nine archive tasks with automatic scores',
            'The first two conditions keep each controller and its tools but bypass domain dispatch. '
            'The third uses the same nine observations from the revised full run. Each comparison '
            'uses the same model on the same nine tasks. The last two columns of the second table '
            'show the smallest and largest mean change when leaving one task out.',
            render(['Actor','Procedure','Tasks','Above zero','Mean','Tokens','Seconds'],groups),
            render(['Actor','Intervention','Higher','Equal','Lower','Change','Low','High'],effects)])
        if (root/'archive_screen.csv').is_file():
            trial=keys(rows(root,'general_archives'),'task','actor','method')
            checks=keys(rows(root,'archive_screen'),'task','actor','method')
            require(checks.keys()==trial.keys(),'archive screen')
            summary=[]
            for actor in sorted({a for _,a,_ in trial}):
                for method in ('earlier','candidate'):
                    group={k:r['screen'] for k,r in checks.items() if k[1:]==(actor,method)}
                    opened=[k for k,s in group.items() if s=='open']
                    n=sum(s=='no-file' for s in group.values())
                    summary.append([actor,method,n,len(group)-len(opened)-n,len(opened),
                                    sum(point(trial[k],'score')==0 for k in opened)])
            report.extend(['The archive screen counts deliveries that passed basic format checks. '
                           'The last column counts scores of zero among these readable deliveries. '
                           'Both controllers ran with specialist dispatch off.',
                           render(['Actor','Controller','No named ZIP','Other format issue','Readable','Readable with zero'],summary)])
    if with_release:
        report.extend(['## Separately generated release files',
            'Both exports use identical eligibility masks. All three means include five fixed zeros. '
            'The last two columns measure the absolute change from the original M grade to another '
            'M reading of the very same files, on shared tasks requiring judgment.',
            render(['Export','First M','Replay M','Replay Q','Mean movement','Largest movement'],
                   releases(spec,old,root))])
    return '\n\n'.join(report)+'\n'


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('earlier',type=Path)
    p.add_argument('current',type=Path)
    p.add_argument('--release',action='store_true')
    p.add_argument('--archives',action='store_true')
    p.add_argument('--write',type=Path)
    a=p.parse_args()
    result=evaluate(a.earlier,a.current,a.release,a.archives)
    if a.write:a.write.write_text(result,encoding='utf-8',newline='\n')
    else:print(result,end='')
