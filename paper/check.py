"""Recompute the evidence sheet from public measurements. No network or benchmark data."""
import argparse
from collections import Counter
import csv
from fractions import Fraction
import hashlib
import json
import math
import re
from pathlib import Path
import numpy as np

HERE=Path(__file__).resolve().parent
DATA=HERE/'tables'
COST=('input_tokens','cached_input','output_tokens','reported_tokens','agent_seconds')
BANDS=('small','medium','bridge','default','stress')
GROUPS={'checks':12,'checks-judge':3,'rubric':14}
ACTORS={'M':'Ministral','Q':'Qwen'}


def read(name,n=None):
    with (DATA/(name+'.csv')).open(encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
    if n is not None:assert len(rows)==n,(name,len(rows),n)
    assert rows and all(None not in x for x in rows)
    return rows


def js(name):
    return json.loads((DATA/(name+'.json')).read_text(encoding='utf-8-sig'))


def index(rows,*keys):
    q={tuple(r[k] for k in keys):r for r in rows}
    assert len(q)==len(rows)
    return q


def vector(rows,key):
    v=np.array([float(r[key]) for r in rows])
    assert len(v) and np.isfinite(v).all(),key
    return v


def score(rows,key='grade_M'):
    v=vector(rows,key)
    assert v.min()>=0 and v.max()<=1
    return v


def delta(x):
    return f'{np.mean(x):+.5f} ({sum(x>0)}/{sum(x==0)}/{sum(x<0)})'


def costs(rows):
    for r in rows:
        a,c,b,t,s=(int(r[k]) for k in COST)
        assert a+b==t and 0<=c<=a and b>=0 and s>=0
    return {k:sum(int(r[k]) for r in rows) for k in COST}


def md(headers,rows):
    def line(c):
        assert len(c)==len(headers)
        print('| '+' | '.join(str(v) for v in c)+' |')
    print()
    line(headers)
    line(['---']*len(headers))
    for row in rows:line(row)
    print()


def band(x):
    rng=np.random.default_rng(3107)
    v=rng.choice(np.asarray(x),size=(10000,len(x))).mean(axis=1)
    lo,hi=np.quantile(v,[.025,.975])
    return f'{np.mean(x):.2f} [{lo:.2f}, {hi:.2f}]'


def judge_range(left,right,automatic):
    """Ranges over the grades in hand. Rows are tasks and columns are judges."""
    n=len(automatic)
    assert left.shape==right.shape==(n,2)
    # Work in integer millionths for equality, then divide once at the end.
    def fixed(v):
        x=np.rint(v*1_000_000).astype(np.int64)
        assert np.max(np.abs(v-x/1_000_000))<1e-10
        assert np.all(x[automatic,0]==x[automatic,1])
        return x
    a,b=map(fixed,(left,right))
    joint=a-b
    lo,hi=joint.min(axis=1),joint.max(axis=1)
    outer_lo=a.min(axis=1)-b.max(axis=1)
    outer_hi=a.max(axis=1)-b.min(axis=1)
    assert np.all(outer_lo<=lo) and np.all(lo<=hi) and np.all(hi<=outer_hi)
    # Independently enumerate the common-judge assignments by repeated doubling.
    all_sums=np.array([joint[automatic,0].sum()],dtype=np.int64)
    for x,y in joint[~automatic]:
        all_sums=np.concatenate((all_sums+x,all_sums+y))
    assert len(all_sums)==2**sum(~automatic)
    assert all_sums.min()==lo.sum() and all_sums.max()==hi.sum()
    def summary(x,y):
        return (int(x.sum())/(n*1_000_000),int(y.sum())/(n*1_000_000),
                int(sum(x>0)),int(sum(y<0)),int(sum((x==0)&(y==0))))
    return dict(shared=summary(lo,hi),separate=summary(outer_lo,outer_hi),
                assignments=len(all_sums),mechanical=int(sum(lo[automatic]>0)))


def envelopes():
    v=read('runs',116)
    ix=index(v,'task','actor','method')
    names=sorted({k[0] for k in ix})
    assert len(names)==29
    auto=np.array([ix[k,'M','full']['grading']=='checks' for k in names])
    assert sum(auto)==12
    def arr(key):
        group=[ix[k,*key] for k in names]
        assert all(r['status']=='ok' and (r['grading']=='checks')==u for u,r in zip(auto,group))
        return np.stack((score(group),score(group,'grade_Q')),axis=1)
    cases=[(ACTORS[a]+' full minus general',(a,'full'),(a,'general')) for a in ACTORS]
    cases.append(('Qwen minus Ministral, full',('Q','full'),('M','full')))
    return [dict(name=label,**judge_range(arr(x),arr(y),auto)) for label,x,y in cases]


def sensitivity():
    print('## Does the sign depend on which local grade we use?\n')
    print('Shared uses the same local judge column on both sides of each task. Separate lets the column change between the two sides too. Mechanical grades and the three empty mixed exports stay fixed. The range is over all assignments of these observed grades. It says nothing about another judge or a fresh run. The shared endpoints were cross-checked against all 131,072 assignments in each contrast.')
    rows=[]
    for series in envelopes():
        assert series['assignments']==131072
        for key in ('shared','separate'):
            low,high,win,loss,tie=series[key]
            rows.append([series['name'],key,f'{low:+.5f}',f'{high:+.5f}',win,loss,tie,
                         29-win-loss-tie,f"{series['mechanical']}/12"])
    md(['Difference','Judges','Minimum mean','Maximum mean','Always higher','Always lower',
        'Always tied','Other','Higher on checks'],rows)
    print('The last column counts strict gains among the twelve automatic tasks already included in the other counts. Other includes any change of sign or movement into or out of a tie.\n')


def tariff_basis(r):
    """Total input, fresh input, output. Never add cache twice."""
    i,c,o=(int(r[k]) for k in ('input_tokens','cached_input','output_tokens'))
    assert 0<=c<=i and o>=0 and int(r['reported_tokens'])==i+o
    return i,i-c,o


def rate_interval(full,general):
    f,g=map(tariff_basis,(full,general))
    assert min(g)>0
    ratios=tuple(Fraction(x,y) for x,y in zip(f,g))
    lo,hi=min(ratios),max(ratios)
    def price(v,u,c,w):
        a=int(v['cached_input'])
        return (int(v['input_tokens'])-a)*u+a*c+int(v['output_tokens'])*w
    # Check the three extreme rays and intermediate prices by charging the
    # original billing categories directly, using exact rational arithmetic.
    seen=set()
    for u in range(10):
        for c in range(u+1):
            for w in range(20):
                if u==w==0:continue
                v=Fraction(price(full,u,c,w),price(general,u,c,w))
                assert lo<=v<=hi
                seen.add(v)
    assert min(seen)==lo and max(seen)==hi
    return ratios


def mesh():
    print('## What changes on a finer wind mesh?\n')
    all_rows=read('mesh',12)
    cells=index(all_rows,'transfer','level')
    result=[]
    for mode in ('snap','point','width'):
        rows=[cells[mode,'L'+str(k)] for k in range(1,5)]
        for k,r in enumerate(rows):
            assert int(r['cells'])==396*4**k and float(r['step'])==2.**(-k)
            assert int(r['equilibrium_bound'])<=0
            assert float(r['max_snap_in_steps'])<=(.5 if mode=='snap' else 0.)
            assert float(r['fixed_peak'])<=float(r['cell_peak'])+1e-8
            if k==0:assert r['l2_utilization']==''
            else:assert float(r['l2_utilization'])<=float(r['utilization'])+1e-8
            if k==1:assert r['l2_utilization']==r['utilization']
            assert (int(r['zones_over']),int(r['cells_over']))==((2,4) if k==3 else (0,0))
            assert (float(r['utilization'])>1)==(k==3)
            result.append([mode,r['level'],r['cells'],*[f"{float(r[key]):.5f}" for key in
                ('reference','cell_peak','fixed_peak','utilization')],
                f"{float(r['l2_utilization']):.5f}" if k else '—',r['zones_over'],r['cells_over']])
    print('One fixed order, four grids, three support treatments. Reaction and shear use different units. Each has its own normalization to the issued L2 value. L1 mean is the largest absolute signed shear after averaging on L1 patches, relative to the L2 cell peak. Demand ratios use the strength assigned in each zone.\n')
    md(['Support','Mesh','Elements','Reaction','Cell peak','L1 mean','Cell ratio','L2 mean ratio','Zones over','Cells over'],result)
    for k in (2,3):
        a,b=[cells['snap','L'+str(j)] for j in (k,k+1)]
        def movement(key):return abs(1-float(a[key])/float(b[key]))
        print(f"L{k} to L{k+1}, relative to the finer grid. Wall reaction {movement('reference'):.3%}, largest cell shear {movement('cell_peak'):.3%}, largest L1 mean {movement('fixed_peak'):.3%}.\n")
    print('The L4 cell ratio and the ratio after averaging back to L2 answer different questions. Neither establishes the physical contact model, a permissible averaging rule or the reason for a grade.\n')

def prices():
    print('## What if cached input is free?\n')
    r=read('runs',116)
    ix=index(r,'actor','method','task')
    subjects=sorted({x['task'] for x in r})
    assert len(subjects)==29
    rows=[]
    more=[]
    for a in ACTORS:
        g,f=([ix[a,method,k] for k in subjects] for method in ('general','full'))
        cg,cf=costs(g),costs(f)
        ratios=rate_interval(cf,cg)
        rows.append([ACTORS[a],*[f'{float(v):.5f}' for v in ratios],f'{float(min(ratios)):.5f}',f'{float(max(ratios)):.5f}'])
        cheap=[all(x<=y for x,y in zip(tariff_basis(i),tariff_basis(j))) for i,j in zip(f,g)]
        both=[all(float(i[key])>float(j[key]) for key in ('grade_M','grade_Q')) for i,j in zip(f,g)]
        more.append([ACTORS[a],f'{tariff_basis(cg)[1]:,}',f'{tariff_basis(cf)[1]:,}',
                     sum(cheap),sum(c and b for c,b in zip(cheap,both))])
    print('Full divided by general over the same 29 tasks. Within each actor the two procedures face the same fixed rates. Cached input can cost anything from zero to the fresh rate. Output can have any nonnegative rate. At least one charged category must have a positive rate.')
    md(['Actor','All input ratio','Fresh input ratio','Output ratio','Low cost ratio','High cost ratio'],rows)
    print('The first count is how often full cannot be more expensive for any such rates on an individual task. The next count also requires a strictly higher full grade at each of the two measured common judges.')
    md(['Actor','General fresh','Full fresh','No higher cost','And higher grade'],more)
    print('Only reported actor tokens enter this sensitivity check. Caching depends on the local serving conditions. The calculation does not predict actual charges or a hidden run.\n')


def disciplines():
    print('## Coverage by engineering discipline\n')
    r=read('runs',116)
    tasks={v['task']:v['discipline'] for v in read('disciplines',29)}
    assert Counter(tasks.values())=={'Civil':9,'Electrical':9,'Mechanical':7,'Structural':4}
    published={v['task']:v for v in read('release',29)}
    grades=index(r,'task','actor','method')
    assert set(published)==set(tasks)
    table=[]
    for discipline in sorted(set(tasks.values())):
        names=[k for k in tasks if tasks[k]==discipline]
        coverage=sum(int(published[k]['shared']) for k in names)
        counts=Counter(published[k]['grading'] for k in names)
        row=[discipline,len(names),*[counts[g] for g in GROUPS],coverage]
        for actor in ACTORS:
            g,f=[score([grades[k,actor,m] for k in names]) for m in ['general','full']]
            row.extend([f'{g.mean():.4f}',f'{f.mean():.4f}',f'{(f-g).mean():+.4f}'])
        table.append(row)
    print('The coverage column counts files shared from the later release. The grades use all tasks in each discipline in the earlier controlled study. M is Ministral and Q is Qwen. Both columns use the local Ministral judge where needed.')
    md(['Discipline','Tasks','Checks','Mixed','Rubric','Coverage','M general','M full','M change',
        'Q general','Q full','Q change'],table)
    print('The discipline mix itself changes. Mechanical engineering represents 7 of the 29 development tasks and 23 of the 56 announced hidden tasks. The task types and wording within each discipline can also change. No score is projected from these proportions.\n')


def compare():
    runs=read('runs',116)
    indexed=index(runs,'task','actor','method')
    assert all(r['status']=='ok' for r in runs)
    subjects=sorted({t for t,a,m in indexed})
    assert len(subjects)==29
    for t in subjects:
        same=[r for r in runs if r['task']==t]
        assert len({(i['grading'],i['shareable']) for i in same})==1
    take=lambda a,m:[indexed[t,a,m] for t in subjects]
    print('## Two models and two ways to work\n')
    print('These local means retain every measured zero. The first grade column always uses Ministral when the kit calls for judgment. The other column uses Qwen on those same outputs. Input includes cache. Total counts input plus output once. Seconds are summed agent time.')
    rows=[]
    for a in ACTORS:
        for m in ['general','full']:
            v=take(a,m)
            x=costs(v)
            assert Counter(r['grading'] for r in v)==GROUPS
            assert all(r['grade_M']==r['grade_Q'] for r in v if r['grading']=='checks')
            rows.append([ACTORS[a],m,f'{score(v).mean():.6f}',f'{score(v,"grade_Q").mean():.6f}',
                         *[f'{x[k]:,}' for k in COST]])
    md(['Actor','Procedure','M grade','Q grade','Input','Cached','Output','Total','Seconds'],rows)
    print('### Same task IDs as the later delivery\n')
    print('The study and the submission used different versions. This table partitions the study by the release decision. The five omitted tasks have real local observations here. In the release they always count as zero. Equal IDs do not imply equal files.\n')
    rows=[]
    for a in ACTORS:
        for m in ['general','full']:
            v=take(a,m)
            shared=np.array([r['shareable']=='1' for r in v])
            assert sum(shared)==24
            for label,key in [('Ministral','grade_M'),('Qwen','grade_Q')]:
                values=score(v,key)
                keep,skip=values[shared].mean(),values[~shared].mean()
                assert abs((24*keep+5*skip)/29-values.mean())<1.e-10
                rows.append([ACTORS[a],m,label,f'{keep:.5f}',f'{skip:.5f}',f'{keep*24/29:.5f}'])
    md(['Actor','Procedure','Judge','Mean on 24','Mean on 5','Five zeros, mean on 29'],rows)
    print('### Paired gains by grade type\n')
    rows=[]
    for a in ACTORS:
        g=take(a,'general')
        f=take(a,'full')
        for label in ('all',*GROUPS):
            use=np.array([label=='all' or r['grading']==label for r in g])
            m0,m1=[score(v)[use] for v in (g,f)]
            dq=(score(f,'grade_Q')-score(g,'grade_Q'))[use]
            rows.append([ACTORS[a],label,len(m0),f'{m0.mean():.5f}',f'{m1.mean():.5f}',
                         delta(m1-m0),f'{np.median(m1-m0):+.5f}',delta(dq)])
    print('Changes are full minus general. Counts in parentheses give gains, ties and losses on paired tasks. Each task carries the same weight.')
    md(['Actor','Scoring','n','General M','Full M','Change M','Median change M','Change Q'],rows)
    rows=[]
    for a in ACTORS:
        for m in ['general','full']:
            v=take(a,m)
            c=Counter(r['screen'] for r in v)
            assert set(c)<={'open','parts','multiple','no-file','parse','content'}
            rows.append([ACTORS[a],m,c['open'],c['no-file'],c['parts']+c['multiple'],c['parse']+c['content'],
                         sum(int(r['distinct_readback_paths'])>0 for r in v),
                         sum(r['screen']=='open' and float(r['grade_M'])<.35 for r in v)])
    print('The minimum screen inspects our own outputs. A readback is a logged file API read after the last write to at least one path. Shell operations are outside the readback count. The 0.35 cut is descriptive.')
    md(['Actor','Procedure','Open','Missing','Parts','Format','Readback','Open below 0.35'],rows)
    a0,a1,b0,b1=[score(take(a,m)) for a in 'MQ' for m in ('general','full')]
    kinds=Counter((int(np.sign(a)),int(np.sign(b))) for a,b in zip(a1-a0,b1-b0))
    print('### Which tasks improved?\n')
    print('Signs below refer to the primary grade. Each row describes a change within each model.')
    meaning={-1:'lower',0:'tied',1:'higher'}
    md(['Ministral','Qwen','Tasks'],[[meaning[u],meaning[v],n] for (u,v),n in sorted(kinds.items())])
    rows=[]
    for g in GROUPS:
        items=[r for r in runs if r['grading']==g and r['method']=='full']
        if g=='checks':continue
        d=score(items,'grade_Q')-score(items)
        rows.append([g,len(items),f'{np.mean(d):+.5f}',f'{np.mean(abs(d)):.5f}',f'{np.median(abs(d)):.5f}'])
    print('Sensitivity of full-procedure grades to replacing the local judge. The two evaluations also differ in time and sampling.')
    md(['Scoring','Pairs','Mean Q minus M','Mean absolute','Median absolute'],rows)
    empty=[r for r in runs if r['kit_export']=='empty']
    assert len(empty)==16 and all(float(r['grade_M'])==float(r['grade_Q'])==0 for r in empty)
    assert Counter((r['actor'],r['grading']) for r in empty)=={('M','checks'):4,('Q','checks'):9,('Q','checks-judge'):3}
    judged=[r for r in runs if r['grading']!='checks' and r['kit_export']=='ok']
    distance=np.abs(score(judged)-score(judged,'grade_Q'))
    assert len(distance)==65
    print(f'Among the {len(distance)} mixed and rubric pairs sent through replay scoring, the median absolute gap was {np.median(distance):.5f}. The mean was {distance.mean():.5f}. For three mixed tasks the Qwen control supplied no file the grader could read. The kit assigned zero on replay before calling a judge. Those zeros remain in the 29-task means.\n')
    print('### Where did the gains come from?\n')
    print('Group each pair by the general procedure’s delivery. Empty means the kit found nothing the grader reads. The other two groups separate usable exports by our own stricter file screen. The last column divides the group’s summed change by 29. It is an accounting identity, not a causal attribution. All full deliveries passed both screens.\n')
    rows=[]
    for a in ACTORS:
        g=take(a,'general')
        f=take(a,'full')
        assert all(r['kit_export']=='ok' and r['screen']=='open' for r in f)
        total=0.
        for label in ('Empty','Screen failed','Opened'):
            which=np.array([('Empty' if r['kit_export']=='empty' else 'Opened' if r['screen']=='open' else 'Screen failed')==label for r in g])
            l,h=score(g)[which],score(f)[which]
            weight=(h-l).sum()/len(g)
            total+=weight
            rows.append([ACTORS[a],label,len(l),int((l>0).sum()),f'{l.mean():.5f}',f'{h.mean():.5f}',f'{weight:+.5f}'])
        assert abs(total-(score(f)-score(g)).mean())<1.e-10
    md(['Actor','General delivery','Pairs','Positive general','General M','Full M','Contribution'],rows)
    print('## Removing the numerical routes\n')
    z=read('no_routes',18)
    ix=index(z,'actor','task')
    tasks=sorted({r['task'] for r in z})
    assert len(tasks)==9
    rows=[]
    for a in ACTORS:
        for m in ('general','extra tools only','full'):
            group=[ix[a,k] if m=='extra tools only' else indexed[k,a,m] for k in tasks]
            assert all(r['status']=='ok' and r.get('grading','checks')=='checks' and r['screen'] for r in group)
            v=score(group,'score' if m=='extra tools only' else 'grade_M')
            total=costs(group)
            rows.append([ACTORS[a],m,sum(r['screen']=='open' for r in group),sum(v>0),f'{v.mean():.6f}',
                         f'{total["reported_tokens"]:,}',total['agent_seconds']])
    print('All nine archive tasks with check-only scoring. The middle arm leaves the contract pass, guidance and keyed checks enabled.')
    md(['Actor','Procedure','Open','Positive','Mean','Tokens','Seconds'],rows)
    rows=[]
    for who in ACTORS:
        jobs=[q for q in z if q['actor']==who]
        assert len(jobs)==9
        n=lambda k:np.array([int(it[k]) for it in jobs])
        assert np.all(n('readback_paths')<=n('postwrite_reads'))
        rows.append([ACTORS[who],sum(n('reported_tokens')>=500_000),sum(n('command_events')>0),
           int(n('command_events').sum()),int(n('read_events').sum()),
           int(n('write_events').sum()),sum(n('write_events')>0),sum(n('readback_paths')>0)])
    print('Extra tools without dispatch, nine tasks per actor. The job counts in the first two columns indicate use of at least the soft token budget and at least one command start. Reads and writes count direct API events, including temporary files. Shell transfers are outside those counters. A final readback job has a read after the last direct write to at least one path. Events do not establish success.')
    md(['Actor','At budget','Any command','Commands','Reads','Writes','Any write','Final readback'],rows)


def check_export(folder,records,grade):
    """Validate the local issue against manifest Git blob IDs and evaluation rows."""
    manifest=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
    chosen={r['task']:r for r in records if r['shared']=='1'}
    assert set(manifest['tasks'])==set(chosen)=={p.name for p in folder.iterdir() if p.is_dir()}
    assert len(chosen)==24 and not manifest['harness']['dirty']
    assert manifest['harness']['model_api']=='openai-compatible/ministral-8b'
    assert not list(folder.rglob('trajectory.json'))
    assert all(not f.is_symlink() for f in folder.rglob('*'))
    files=messages=0
    tied=set()
    for k,item in manifest['tasks'].items():
        assert item['ended']=='ok' and item['tree']==manifest['harness']['tree']
        assert abs(float(item['reward'])-float(chosen[k][grade]))<1e-6
        location=folder/k
        expected={'files/'+name:digest for name,digest in item['files'].items()}
        files+=len(expected)
        if item['final_message']:
            expected['final_message.md']=item['final_message']
            messages+=1
        found={p.relative_to(location).as_posix():p for p in location.rglob('*') if p.is_file()}
        assert expected.keys()==found.keys(),k
        for key,p in found.items():
            buf=p.read_bytes()
            header=f'blob {len(buf)}\0'.encode('ascii')
            actual=hashlib.sha1(header+buf,usedforsecurity=False).hexdigest()
            assert actual==expected[key],(k,key)
        produced,=[p for key,p in found.items() if key.startswith('files/')]
        msg=found['final_message.md'].read_text(encoding='utf-8')
        references=re.findall(r'(?<![a-f0-9])[a-f0-9]{64}(?![a-f0-9])',msg.casefold())
        assert references==[hashlib.sha256(produced.read_bytes()).hexdigest()],k
        assert produced.name in msg,k
        tied.add(references[0])
    assert files==messages==len(tied)==24
    print(f"The kit manifest identifies a clean run of `{manifest['harness']['commit']}`. "
          f"All {files} output files and {messages} final messages matched their Git blob IDs. "
          "Every message contains the actual filename and one matching SHA-256 digest. The 24 digests are different. "
          "The first grades matched the manifest. The submission switches the YAML to the sponsored model.\n")


def release(folder=None):
    print('## Files in the submission\n')
    study={r['task']:r for r in read('runs') if r['actor']=='M' and r['method']=='full'}
    v=read('release',29)
    issued=[r for r in v if r['shared']=='1']
    keys={r['task'] for r in issued}
    assert len(keys)==24 and set(study)=={r['task'] for r in v}
    for r in v:
        t=study[r['task']]
        assert r['original']==t['grade_M'] and t['shareable']==r['shared']
        assert float(r['study_on_shared'])==float(r['original'])*int(r['shared'])
        if r['task'] not in keys:
            assert all(float(r[k])==0 for k in ('submitted_files','submitted_replay','submitted_qwen',*COST))
    if folder:check_export(folder,v,'submitted_files')
    rows=[]
    for k in ('original','study_on_shared','submitted_files','submitted_replay','submitted_qwen'):
        vals=score(v,k)
        rows.append([k,f'{vals.mean():.6f}',f'{score(issued,k).mean():.6f}',sum(vals>0)])
    print('Original is the full local study. The next line excludes the five withheld exports. The final three lines cover a fresh generation for the release, a Ministral replay and a Qwen replay of the same delivered files. Each uses the same five zeros. Qwen regraded the 13 mixed and rubric jobs only.')
    md(['Series','Mean over 29','Mean on 24','Positive over 29'],rows)
    x=costs(issued)
    print(f'Generating the 24 saved packages took {x["reported_tokens"]:,} reported tokens and {x["agent_seconds"]:,} agent seconds. Replay does not generate any new files.\n')
    rows=[]
    for g in GROUPS:
        part=[r for r in issued if r['grading']==g]
        d=score(part,'submitted_replay')-score(part,'submitted_files')
        if g=='checks':assert not np.any(d)
        rows.append([g,len(d),delta(d),f'{np.mean(abs(d)):.6f}',f'{np.max(abs(d)):.6f}'])
    print('Same files at Ministral replay. Counts give increases, ties and decreases relative to the first grades.')
    md(['Scoring','Pairs','Change','Mean absolute','Max absolute'],rows)
    rows=[]
    counts=[]
    for g in GROUPS:
        part=[r for r in issued if r['grading']==g]
        counts.append(len(part))
        d=score(part,'submitted_qwen')-score(part,'submitted_files')
        if g=='checks':assert not np.any(d)
        rows.append([g,len(d),delta(d),f'{np.mean(abs(d)):.6f}',f'{np.max(abs(d)):.6f}'])
    assert counts==[11,3,10]
    print('A second local judge on the same release. The Qwen column reuses the 11 check-only grades. All differences are relative to the first Ministral grades. There was no regeneration or selection by judge.')
    md(['Scoring','Pairs','Change','Mean absolute','Max absolute'],rows)
    print('### Do close release averages imply close grades?\n')
    print('Compare the two replays of the same delivered work, Qwen minus Ministral. The 11 automatic grades and five zeros are fixed.\n')
    rows=[]
    all_changes=score(v,'submitted_qwen')-score(v,'submitted_replay')
    changes=[]
    for g in ('rubric','checks-judge'):
        part=[r for r in issued if r['grading']==g]
        gap=score(part,'submitted_qwen')-score(part,'submitted_replay')
        changes.extend(gap)
        rows.append([g,len(gap),delta(gap),f'{np.abs(gap).mean():.6f}',f'{gap.sum():+.6f}'])
    assert abs(all_changes.sum()-sum(changes))<1e-10
    md(['Scoring','Pairs','Signed mean','Mean absolute','Sum of differences'],rows)
    print(f'The sums divided by 29 give {all_changes.mean():+.6f} across the entire development set. Opposing differences can cancel.\n')
    draft=read('draft',29)
    assert {r['task'] for r in draft if r['shared']=='1'}==keys
    middle=read('intermediate',29)
    for z,col in ((draft,'draft'),(middle,'reader')):
        assert {r['task'] for r in z if r['shared']=='1'}==keys
        assert all(float(r[col])==float(r[col+'_replay']) for r in z if r['grading']=='checks')
        assert all(not float(r[col]) and not float(r[col+'_replay']) for r in z if r['shared']=='0')
    print('### Two preceding issues with the same publication filter\n')
    print('The reader revision added checks on cable identities and the intended register. The final change dealt with unfamiliar archive instructions. Every version was run from a clean checkout. Only the complete last set of 24 exports enters the submission. Both earlier versions are included for sensitivity.')
    md(['Run','First grading over 29','Replay over 29','Generation tokens','Agent seconds'],[
        ['Draft', f'{score(draft,"draft").mean():.6f}',f'{score(draft,"draft_replay").mean():.6f}',
         f'{costs(draft)["reported_tokens"]:,}',costs(draft)['agent_seconds']],
        ['Reader', f'{score(middle,"reader").mean():.6f}',f'{score(middle,"reader_replay").mean():.6f}',
         f'{costs(middle)["reported_tokens"]:,}',costs(middle)['agent_seconds']],
        ['Release',f'{score(v,"submitted_files").mean():.6f}',f'{score(v,"submitted_replay").mean():.6f}',
         f'{x["reported_tokens"]:,}',x['agent_seconds']]])
    print('### Four rewritten documents\n')
    print('The draft replaced lengthy source quotations in these four workflows. The release ran them again. The replay columns measure the same generated packages a second time. These changes confound language, numerical work, the generation trial and the judgment itself.')
    old=index(draft,'task')
    new=index(v,'task')
    papers=['eor-review-corrections','foundation-strategy','emergency-spillway-check','fire-solve-convergence']
    md(['Task','Study','Draft','Draft replay','Release','Release replay'],[
        [t,new[t,]['original'],old[t,]['draft'],old[t,]['draft_replay'],
            new[t,]['submitted_files'],new[t,]['submitted_replay']] for t in papers])


def stability():
    print('## Repeated judgments of the same files\n')
    source={'draft':('draft','draft'),'reader':('intermediate','reader'),
            'release':('release','submitted_files')}
    observations={}
    keys=None
    table=[]
    all_changes=[]
    for label,(name,column) in source.items():
        tasks={r['task']:r for r in read(name,29) if r['grading']=='rubric' and int(r['shared'])}
        if keys is None:keys=sorted(tasks)
        assert len(keys)==10 and keys==sorted(tasks)
        matrix=np.column_stack([score([tasks[t] for t in keys],(column+ext).replace('submitted_files_replay','submitted_replay')) for ext in ('','_replay')])
        observations[label]=matrix
        change=matrix[:,1]-matrix[:,0]
        all_changes.extend(change)
        table.append([label, *[f'{s:.4f}' for s in matrix.mean(axis=0)],
                      f'{np.mean(abs(change)):.4f}',f'{max(abs(change)):.4f}',delta(change)])
    print('Ten shared rubric tasks in each of three generation runs. Within a row the same files and final messages are judged again. A change is the replay minus the first measurement. Parentheses show increases, ties and decreases.')
    md(['Run','First','Replay','Mean absolute','Max absolute','Mean change'],table)
    print(f'Across all 30 regrades the mean absolute difference was {np.mean(np.abs(all_changes)):.5f}. These are repeated measurements on ten projects.\n')
    pairs=index(read('stability',30),'left','right','task')
    counts=Counter()
    table=[]
    for left,right in [('draft','reader'),('draft','release'),('reader','release')]:
        r=[pairs[left,right,t] for t in keys]
        assert all(int(x['exact'])<=int(x['all_members'])<=int(x['all_parts'])<=int(x['projection']) for x in r)
        same=np.array([bool(int(x['all_members'])) and bool(int(x['digest_only'])) for x in r])
        difference=observations[right]-observations[left]
        order=[a*b for a,b in np.sign(difference)]
        counts.update(order)
        table.append([left,right,order.count(1),order.count(0),order.count(-1),sum(same),
                      f'{difference[same,0].sum()/29:+.6f}',f'{difference[same,1].sum()/29:+.6f}'])
    print('Each pair of versions gets a direction of change at generation and a second direction on replay. A tie on either occasion has its own column. Matched means every uncompressed Office member agreed, with only the verified output digest changing in the final message. The last two columns give the contribution of the matched subset to the difference over all 29, aggregated separately at each grading.')
    md(['Earlier','Later','Same direction','Tie','Reversal','Matched','First / 29','Replay / 29'],table)
    print(f'There were {counts[-1]} reversals, {counts[0]} comparisons with at least one tie and {counts[1]} agreeing directions. Each version participates in two pairs.\n')
    rows=[]
    sub=[]
    for i,k in enumerate(keys):
        x=pairs['reader','release',k]
        a=observations['reader'][i]
        b=observations['release'][i]
        same=int(x['all_members']) and int(x['digest_only'])
        if same:sub.append(i)
        rows.append([k,'yes' if same else 'no',*[f'{s:.4f}' for s in (*a,*b)]])
    assert len(sub)==6
    print('### Which changes involved different document contents?\n')
    md(['Task','Matched','Reader first','Reader replay','Release first','Release replay'],rows)
    raw=observations['release'][:,0]-observations['reader'][:,0]
    fraction=raw[sub].sum()/raw.sum()
    print(f'The matched group accounted for {fraction:.1%} of the net change at first grading. '
          'Version comparisons include generation variability, container metadata, file digests and judgment. '
          'The cleaner comparison is the same export graded twice. No cause is assigned to a change in a single document.\n')


def takeoff():
    print('### A check-only difference in the device takeoff\n')
    item='data-hall-device-takeoff'
    runs=read('runs',116)
    grades={'study_'+r['actor']:r['grade_M'] for r in runs if r['task']==item and r['method']=='full'}
    for ref,source,key in [('draft_M','draft','draft'),('reader_M','intermediate','reader'),
                           ('release_M','release','submitted_files')]:
        r,=(r for r in read(source) if r['task']==item)
        assert r['grading']=='checks'
        grades[ref]=r[key]
    data=read('takeoff',5)
    assert len(grades)==5 and set(grades)=={v['series'] for v in data}
    print('This is a post hoc comparison of five first generations with the M study files as reference. The question is an optional cost-review section added to the basis. A change in the recorded grade cannot by itself establish the cause.')
    table=[]
    for r in data:
        assert float(r['score'])==float(grades[r['series']])
        assert 0<=int(r['identical_tables'])<=4
        yn=lambda key: {'1':'Yes','0':'No'}[r[key]]
        table.append([r['series'],r['score'],r['identical_tables']+'/4',
                      yn('same_main_text'),yn('optional_question'),yn('same_entire_note')])
    md(['Generation','Grade','Exact CSVs','Same main text','Question present','Same full note'],table)


def pairs():
    print('## Which files actually changed?\n')
    print('M and Q denote actors. The first comparison uses the full study procedures. The other comparisons use the three later publication candidates. Each fraction is the number of matches among comparable pairs. A missing file or an unreadable projection is excluded from that particular denominator. Application snapshots are excluded throughout.')
    hdr=['Pair','Tasks','Exact files','Selected contents','Final message']
    overview=[]
    by_kind=[]
    for label,filename,n in [('M vs Q','pairs_actors',29),('Draft vs release','pairs_draft',24),
                             ('Reader vs release','pairs_reader',24)]:
        rows=read(filename,n)
        parts=index(rows,'task')
        runs={x['task']:x for x in read('runs') if x['actor']=='M' and x['method']=='full'
              and (n==29 or x['shareable']=='1')}
        assert {k[0] for k in parts}==set(runs)
        for r in rows:
            assert all(int(r[k])>=0 for k in ('left_files','right_files'))
            for f in ('equal_files','equal_selection','equal_message'):
                assert r[f] in ('0','1','')
            if min(int(r[k]) for k in ('left_files','right_files'))==0:
                assert not r['equal_files'] and not r['equal_selection']
            if r['equal_files']=='1':
                assert r['equal_selection']!='0'
            if r['equal_files']=='1' or r['equal_selection']=='1':
                assert r['left_files']==r['right_files']
        def summarize(group):
            def ratio(k):
                yes=sum(r[k]=='1' for r in group)
                base=sum(r[k]!='' for r in group)
                return f'{yes}/{base}' if base else 'n/a'
            return [len(group),ratio('equal_files'),ratio('equal_selection'),ratio('equal_message')]
        overview.append([label,*summarize(rows)])
        for g in GROUPS:
            items=[r for r in rows if runs[r['task']]['grading']==g]
            by_kind.append([label,g,*summarize(items)])
    md(hdr,overview)
    md(['Pair','Scoring',*hdr[1:]],by_kind)
    print('Exact compares paths and all file bytes. Selected compares named ZIP contents, Word document XML, workbook worksheets and shared strings, and DXF entity lines. Other formats retain their bytes. These projections can miss meaningful differences. Matching them does not certify design equivalence.\n')


def routing():
    rows=read('selector')
    print('## First routing decision under text changes\n')
    print('Only the first function call is traced. This is an offline text test on 29 briefs. A changed decision can be appropriate when a filename changes. No task is solved or scored in this diagnostic.')
    table=[]
    for mode in ('original','whitespace','upper_suffix','revision','mask'):
        selected=[r for r in rows if r['intervention']==mode]
        def count(test):
            return sum(int(r['tasks']) for r in selected if test(r))
        assert count(lambda r:True)==29
        assert count(lambda r:r['original']=='narrow')==16
        assert count(lambda r:r['original']=='office')==13
        table.append([mode,count(lambda r:r['text_changed']=='1'),
                      *[count(lambda r:r['selected']==k) for k in ('narrow','office','general')],
                      count(lambda r:r['original']=='narrow' and r['same_procedure']=='1'),
                      count(lambda r:r['same_procedure']=='1')])
    assert sum(int(x['tasks']) for x in rows)==145
    md(['Trial','Texts changed','Narrow','Office','General','Same narrow /16','Same call /29'],table)


def contracts(actors=('m','q')):
    print('## Reviewing an unfamiliar archive request\n')
    print('Synthetic review only. Each actor proposes requirements once per brief. For each proposal we test a clean archive, a reordered one, and one fault at a time. An alert counts as a detection only if the corresponding clean archive was accepted. Exact requires every requested inner path and label, without additions. The oracle control supplies the intended requirements directly.')
    summary=[]
    cross=[]
    defects=[]
    for panel,n,members,labels in [('root',24,3,9),('nested',12,2,7)]:
        versions=['oracle']+[t for arm in actors for t in (arm,'revised_'+arm)]
        previous={}
        for arm in versions:
            suffix=arm if panel=='root' else 'transfer_'+arm if 'revised_' not in arm else arm.replace('revised_','revision_transfer_')
            raw=read('contracts_'+suffix,n)
            pair=index(raw,'case','exceptions','revision')
            actor=raw[0]['actor']
            assert all(x['actor']==actor for x in raw)
            stage='given' if arm=='oracle' else 'before' if not arm.startswith('revised_') else 'after'
            def value(r,k):return int(r.get(k,0))
            def total(k):return sum(value(r,k) for r in raw)
            def valid(k):return sum(value(r,k) for r in raw if not value(r,'clean'))
            for r in raw:
                assert 0<=value(r,'member_hits')<=members and 0<=value(r,'label_hits')<=labels
                assert value(r,'exact')==int(value(r,'member_hits')==members and value(r,'label_hits')==labels
                            and not value(r,'extra_members') and not value(r,'extra_labels'))
                assert value(r,'found_path')==1
                assert value(r,'clean')==value(r,'reordered')==value(r,'numeric')
                if not value(r,'clean'):
                    assert value(r,'missing')==value(r,'misplaced')==value(r,'member_hits')
                    assert sum(value(r,k) for k in ('drop_csv','drop_json','drop_xlsx'))==value(r,'label_hits')
                assert value(r,'outside_paths')==0
            if stage=='given':
                assert total('exact')==n and total('clean')==total('error')==0
            if stage=='before':previous[actor]=pair
            if stage=='after':
                old=previous[actor]
                assert old.keys()==pair.keys()
                changes=Counter(value(pair[k],'exact')-value(old[k],'exact') for k in pair)
                cross.append([panel,ACTORS[actor],changes[1],changes[0],changes[-1]])
            def frac(v,b):return f'{v}/{b}'
            who=ACTORS.get(actor,'Oracle')
            summary.append([panel,who,stage,frac(total('exact'),n),frac(total('member_hits'),n*members),
                            frac(total('label_hits'),n*labels),total('extra_members'),total('extra_labels'),
                            total('calls'),total('input_tokens')+total('output_tokens'),total('error')])
            defects.append([panel,who,stage,frac(total('clean')+total('reordered'),2*n),
                            frac(valid('missing'),n*members),frac(valid('misplaced'),n*members),
                            frac(valid('drop_csv'),n*4),frac(valid('drop_json'),n*3),
                            frac(valid('drop_xlsx'),n*2) if panel=='root' else 'n/a',frac(valid('numeric'),n)])
    md(['Panel','Actor','Version','Exact','Members','Labels','Extra members','Extra labels','Calls','Tokens','Errors'],summary)
    print('Paired changes in whether the entire contract was recovered.')
    md(['Panel','Actor','Gained','Unchanged','Lost'],cross)
    print('Control alerts are undesirable. The other columns report detections. The last fault changes a data value while preserving every required label.')
    md(['Panel','Actor','Version','Control alerts','Missing','Misplaced','CSV column','JSON key','Excel tab','Wrong value'],defects)


def budget():
    print('## Five search limits\n')
    population=read('runs')
    full=[r for r in population if r['actor']=='M' and r['method']=='full']
    assert len(full)==29
    curve=index(read('curve',15),'budget','population')
    varied=read('budget',25)
    table=index(varied,'task','budget')
    tasks=sorted({r['task'] for r in varied})
    assert len(tasks)==5
    main=[r for r in full if r['task'] not in tasks]
    assert len(main)==24
    rows=[]
    for k in BANDS:
        x=[table[t,k] for t in tasks]
        assert all(r['status']=='ok' for r in x)
        vs=score(x,'score')
        fixed=score(main)
        vals=np.concatenate((fixed,vs))
        for l,d,q in [('five',x,vs),('unchanged',main,fixed),('standardized',x+main,vals)]:
            t=curve[k,l]
            assert len(d)==int(t['tasks']) and abs(float(np.mean(q))-float(t['mean_score']))<1e-9
            assert costs(d)=={a:int(t[a]) for a in COST}
        if k=='default':
            assert abs(vals.mean()-score(full).mean())<1.e-9 and costs(full)==costs(main+x)
        rows.append([k,f'{vs.mean():.6f}',f'{vals.mean():.6f}',f'{costs(x+main)["reported_tokens"]:,}',costs(x+main)['agent_seconds']])
    print('Twenty-four tasks stay at their default outcome. The other five are independently evaluated at each limit vector. Bridge and stress are follow-up probes.')
    md(['Level','Mean on five','Mean on 29','Tokens','Agent seconds'],rows)
    mean=lambda k:float(curve[k,'standardized']['mean_score'])
    gain=mean('medium')-mean('small')
    campus=lambda k:float(table['data-center-site-model',k]['score'])
    contribution=(campus('medium')-campus('small'))/29
    bound=(1.-float(curve['default','five']['mean_score']))*5/29
    top=mean('default')
    print(f'The campus project contributed {contribution:.6f} of the {gain:.6f} initial increase ({contribution/gain:.1%}). Default minus medium was {top-mean("medium"):+.6f}. Stress minus default was {mean("stress")-top:+.6f}.\n')
    print(f'At default the distance to 1 was {1-top:.6f}. Perfecting only the five varied tasks could add at most {bound:.6f} to the 29-task mean. These are arithmetic ceilings.\n')



def effort():
    print('## How many candidate layouts are enough?\n')
    primary=read('effort',12)
    original=[r for r in read('budget',25) if r['task']=='data-center-site-model']
    keys={r['limit']:r for r in original}
    rest=[r for r in read('runs') if r['actor']=='M' and r['method']=='full'
          and r['task']!='data-center-site-model']
    assert len(keys)==5 and len(rest)==28
    charge=costs(rest)
    costs(primary)
    ref=score(rest).sum()
    levels=[int(r['attempts']) for r in primary]
    assert levels==[4,8,12,16,20,24,28,32,64,256,3000,12000]
    verified=score(primary,'site_score')
    data=[]
    for r in primary:
        n=r['attempts']
        assert 0<int(r['retained'])<=int(n)
        assert int(r['added'])==int(n not in keys)
        if n in keys:
            assert r['site_score']==keys[n]['score'] and all(r[k]==keys[n][k] for k in COST)
        assert abs(float(r['standardized_mean'])-(ref+float(r['site_score']))/29)<1.e-9
        assert int(r['standardized_seconds'])==charge['agent_seconds']+int(r['agent_seconds'])
        assert int(r['standardized_tokens'])==charge['reported_tokens']+int(r['reported_tokens'])
        data.append([n,r['retained'],r['internal_clean'],r['site_score'],r['agent_seconds'],r['reported_tokens'],
                     r['standardized_mean'],r['standardized_seconds'],r['standardized_tokens']])
    print('One campus task, kit score and measured actor costs. Each 29-task column substitutes that row for the site task and holds 28 observations fixed at the full Ministral setting. Seven intermediate settings were added after seeing the joint search curve.')
    md(['Attempts','Retained','Internal pass','Site grade','Seconds','Tokens','Mean (29)','Seconds (29)','Tokens (29)'],data)
    plateau=next(i for i in range(len(verified)) if np.all(verified[i:]==max(verified)))
    assert plateau<len(verified)-1 and max(verified)==1
    print(f'The site score equals 1 at every measured level from {levels[plateau]} through {levels[-1]:,}. '
          f'In these single trials the observed room to improve just this score falls to zero.\n')
    seeds=index(read('effort_seeds',180),'seed','attempts')
    overlap=index(read('site',100),'seed','budget')
    data=[]
    for n in levels[:9]:
        level=[seeds[str(s),str(n)] for s in range(710,730)]
        counts=Counter(r['status'] for r in level)
        assert set(counts)<=set(('clean','flagged','no_layout'))
        if n in (16,64):
            assert all(overlap[r['seed'],str(n)]['status']==r['status'] for r in level)
        assert all((r['status']=='no_layout')==(r['retained']=='0') for r in level)
        data.append([n,counts['clean'],counts['flagged'],counts['no_layout'],np.median(vector(level,'retained'))])
    print('A separate search with fixed parsed limits uses twenty seeds of the same generator. Counts reflect internal checks. No grade or model call enters these observations.')
    md(['Attempts','Clean','Flagged','No layout','Median retained'],data)


def evidence():
    print('## Cable register\n')
    r=read('registry',12)
    cells=index(r,'set','actor','requirements','filenames')
    eq=index(read('equivalence',12),'set','actor','requirements','filenames')
    assert set(cells)==set(eq)
    rows=[]
    for group,actor in sorted({(x,y) for x,y,a,b in cells}):
        f=lambda n,j:float(cells[group,actor,n,j]['score'])
        a,b,c,d=[f(n,j) for n in ('90','146') for j in ('simplified','exact')]
        rows.append([group,actor,*[f'{v:.6f}' for v in (a,b,c,d,c-a,d-b,(d-b)-(c-a))]])
    print('Columns give register length and whether filenames are simplified or exact. Coverage changes are wide minus narrow. Interaction is the difference of those two changes.')
    md(['Series','Actor','90 short','90 exact','146 short','146 exact','Change short','Change exact','Interaction'],rows)
    rows=[]
    for k in ('same_schedule','same_worksheets','same_workbook_content','same_drawing_entities'):
        count=sum(int(x[k]) for x in eq.values())
        rows.append([k,count,len(eq)])
    print('Each comparison uses the first pilot as reference, including its self-comparison. Workbook content refers only to the xl/ tree. Drawing equality refers only to the ENTITIES section.')
    md(['Compared bytes','Matches','Files'],rows)
    lines=Counter(int(x['basis_lines_changed']) for x in eq.values())
    print('Design note lines changed relative to the first pilot.')
    md(['Changed lines','Runs'],sorted(lines.items()))
    print('The next comparison uses the short-name, 90-row file in each four-run series as its own reference, including its self-comparison.')
    matched=[]
    for group,actor in sorted({(x,y) for x,y,a,b in cells}):
        hits=sum(int(row['same_note_within_series']) for (g,t,_,_),row in eq.items() if (g,t)==(group,actor))
        assert hits==(3 if group=='pilot' else 4)
        matched.append([group,actor,hits,4])
    md(['Series','Actor','Identical note files','Files'],matched)
    reserve=read('reserve',10)
    l=vector(reserve,'required_pct')
    h=vector(reserve,'available_pct')
    c=vector(reserve,'cost_index')
    assert np.all(h>=l) and np.all(np.diff(c)>=-1.e-6)
    assert np.allclose(l[1:]-h[:-1],.0001,rtol=0,atol=.0000002)
    print(f'At nominal duty the first solution had {h[0]:.6f}% neighboring-current reserve. The reported gaps were at most {vector(reserve,"gap").max():g}.')
    rows=[]
    for target in (0,1,5,10,15,20):
        i,=np.nonzero((l<=target)&(target<=h))[0]
        rows.append([target,f'{c[i]-100:.6f}',reserve[i]['resized'],reserve[i]['reassigned']])
    md(['Extra neighbor current (%)','Cost premium (%)','Resized','Reassigned'],rows)
    print('## Repeated grading pilot\n')
    v=read('repeat',6)
    r=index(v,'version','evaluation')
    rows=[]
    for variant in ('original','revised'):
        q=[r[variant,str(i)] for i in [1,2,3]]
        rows.append([variant,*[v['score'] for v in q],f'{score(q,"score").mean():.6f}'])
    md(['Memo','Generation','Replay 1','Replay 2','Mean'],rows)


def information():
    print('## Certifying a placement with partial information\n')
    r=index(read('information',42),'slots','condition','limit')
    ref=index(read('placements',13),'condition','requested_K')
    rows=[]
    labels=('thermal','no_larger','exact')
    for mode,limit in [('all',4),('occupied',8)]:
        prev=[math.inf]*3
        for k in range(limit+1):
            trial=[r[mode,condition,str(k)] for condition in labels]
            price=[float(u['cost_index']) for u in trial]
            assert price==sorted(price) and price[0]>=100.
            if k<=4 and mode=='occupied':
                assert all(x>=float(r['all',a,str(k)]['cost_index']) for x,a in zip(price,labels))
            for i,t in enumerate(trial):
                assert float(t['relative_gap'])<1.e-7 and price[i]<=prev[i]
                m=int(t['minimum'])
                assert m<=k and int(t['all_sets'])==math.comb(int(t['eligible']),m)
                assert 1<=int(t['sufficient_sets'])<=int(t['all_sets'])
                assert 1<=int(t['max_consistent'])<=int(t['pass_layouts'])<=int(t['layouts'])
                if k==0:
                    assert price[i]==float(ref[labels[i],'0']['cost_index'])
                    assert t['pass_layouts']==t['layouts']
                if k==limit:
                    assert price[i]==100. and m==k
                    assert t['sufficient_sets']==t['pass_layouts']==t['max_consistent']=='1'
                    assert t['layouts']=='1260'
            prev=price
            u=trial[1]
            rows.append([mode,k,*[f'{x-100:.4f}' for x in price],u['minimum'],
                         f"{u['sufficient_sets']} of {u['all_sets']}",u['max_consistent']])
    print('Each column of prices uses its own optimized order from the retained menu. An observation fixes a position to its assigned label after the quantities have been confirmed. Only the last three columns refer to the middle price. They count the minimum necessary observations for that order, the sufficient subsets among all subsets of that minimum size, and the largest number of compatible layouts left by a sufficient subset of that size.')
    md(['Eligible slots','Budget','Heat %','Adequate ground %','Exact ground %','Used','Sufficient sets','Layouts left'],rows)
    print('The cheapest order admits one thermally acceptable arrangement. If the assigned labels are known in four specific positions including vacancies, all the other positions follow by elimination. Restricting observations to occupied slots doubles the minimum. These are conditional statements about information, with no allowance for counting or identification errors. They cannot establish compliance in the field.\n')


def installation():
    print('## What the duct positions change\n')
    orders=read('installation',10)
    reference=read('reserve',10)
    hist=read('layouts')
    grouped=index(hist,'required_pct','kind','margin_floor_K','ground_changed')
    assert set(r[0] for r in grouped)==set(t['required_pct'] for t in orders)
    assert all(int(r['count'])>0 and r['ground_changed'] in ('0','1') and
               (int(r['margin_floor_K'])>=0 or r['ground_changed']=='0') for r in hist)
    table=[]
    for design,ref in zip(orders,reference,strict=True):
        assert [design[t] for t in ('required_pct','cost_index','issued_pct')]==[
                ref[x] for x in ('required_pct','cost_index','available_pct')]
        assert float(design['issued_pct'])<=min(float(design[t]) for t in
                  ('other_circuits_only_pct','best_reassignment_pct'))
        rows=[r for r in hist if r['required_pct']==ref['required_pct']]
        def count(test):
            return sum(int(r['count']) for r in rows if test(r))
        assert count(lambda r:r['kind']=='issued')==1
        assert count(lambda r:r['kind']=='issued' and
                     int(r['margin_floor_K'])==math.floor(float(design['issued_margin_K'])))==1
        for label in ('all','swap','move'):
            def take(r):return label=='all' or r['kind']==label
            assert count(take)==int(design[label+'_n'])
            assert count(lambda r:take(r) and int(r['margin_floor_K'])<0)==int(design[label+'_hot'])
            assert count(lambda r:take(r) and r['ground_changed']=='1')==int(design[label+'_ground'])
        changes=[count(lambda r:int(r['margin_floor_K'])>=t) for t in (-1,0,1)]
        table.append([f"{float(ref['cost_index'])-100:.4f}",f"{float(ref['available_pct']):.3f}",
                      design['all_n'],*changes,design['all_ground'], *[
                      design[k+'_hot']+'/'+design[k+'_n'] for k in ('swap','move')]])
    print('The first two columns identify a fixed order on the heat stress path. Within each order the three temperature columns count placements within the thermal limit when the ground is 1 K cooler, at the assumed temperature and 1 K warmer. The grounding column counts thermally acceptable placements at nominal ambient where the recalculated grounding choice differs. The final two columns show thermal failures over all single exchanges of different circuits or moves into an empty duct.')
    md(['Premium %','Reserve %','Layouts','Cooler','Nominal','Warmer','Grounding differs','Swaps','Moves'],table)
    a=orders[0]
    assert int(a['all_n'])==math.comb(10,2)*math.comb(8,6)
    print(f"The first layout has {float(a['issued_margin_K']):+.4f} K margin. The best alternative has {float(a['best_other_margin_K']):+.4f} K. "
          f"Scaling operating heat from other circuits alone gives {float(a['other_circuits_only_pct']):.4f}% current reserve. "
          f"The plot uses all other ducts including parallel runs, giving {float(a['issued_pct']):.4f}%.\n")


    print('### Pricing an order for all placements\n')
    proof=js('rearrangement')
    a,b=proof['synthetic'],proof['cable']
    assert a['cases']==120 and b['heat_path']==len(orders)
    assert max(a['max_error_K'],b['max_error_K'])<1.e-8 and b['max_table_error_K']<1.e-7
    print(f"The sorted bound was checked on {a['cases']} synthetic banks ({a['placements']:,} layouts) and "
          f"on {b['bank_orders']} order choices across {b['banks']} project banks ({b['placements']:,} layouts). "
          f"It matched all {b['heat_path']} worst-case margins on the original cost path to the recorded precision.")
    data=index(read('placements',13),'condition','requested_K')
    initial=data['issued','']
    assert float(initial['cost_index'])==100 and initial['worst_K']==orders[0]['all_worst_K']
    rows=[]
    prev={}
    for k in ('0','1','2','5'):
        start=100.
        for label in ('thermal','no_larger','exact'):
            r=data[label,k]
            assert r['found']=='1' and float(r['gap'])<1.e-7 and r['empty_menus']=='0'
            c=float(r['cost_index'])
            assert c>=max(start,prev.get(label,100.)) and float(r['worst_K'])>=float(k)-1.e-7
            start=prev[label]=c
            assert 0<=int(r['larger_required'])<=int(r['ground_changes'])<=int(r['combinations'])
            if label!='thermal':assert r['larger_required']=='0'
            if label=='exact':assert r['ground_changes']=='0'
            rows.append([k,label,f'{c-100:.5f}',f"{float(r['worst_K']):.5f}",r['resized'],
                         r['combinations'],r['ground_changes'],r['larger_required']])
    print('The three filters successively require thermal compliance, grounding area at least as large as recalculated, or exactly the recalculated size in every layout. Ground sizing uses the original ambient in all cases. These are separate optimized orders from a fixed menu.')
    md(['Required K','Filter','Premium %','Worst K','Resized','Layouts','Ground changes','Larger needed'],rows)


def search():
    print('## Scheduling and site studies\n')
    all_seeds=range(710,730)
    rows=read('search',240)
    s=index(rows,'method','seed','budget')
    def sched(method,limit,field='sum_days'):
        return vector([s[method,str(i),str(limit)] for i in all_seeds],field)
    view=[]
    for typ in ('local','restart','nsga2'):
        series=[]
        for budget in (32,128,512,1024):
            q=sched(typ,budget)
            assert np.all(sched(typ,budget,'feasible')<=budget)
            series.append(q)
        assert np.all(np.diff(np.array(series),axis=0)<=0)
        effect=sched(typ,1024)-sched('local',1024)
        view.append([typ,*[f'{x.mean():.2f}' for x in series],band(effect)])
    print('Mean sum of completion days at four checkpoints. The last column subtracts the local-search value from each method at 1,024 decodes. Bootstrap over 20 paired seeds with 10,000 resamples, generator seed 3107. Intervals describe seed variation on this project.')
    md(['Method','32','128','512','1,024','Excess over local, 95% interval'],view)
    ref,=read('reference',1)
    print(f'The fixed starting order gave {ref["sum_days"]} summed days, completion day {ref["finish"]} and release day {ref["release"]}. The table below reports means at 1,024 decodes. Larger two-objective hypervolume is better. The normalized reference corner is the common deadline on both axes.')
    view=[]
    for typ in ('local','restart','nsga2'):
        values=[sched(typ,1024,k) for k in ('feasible','finish','release','hv')]
        hv=values[-1]
        assert np.all((hv>=0)&(hv<=1))
        view.append([typ,*[f'{x.mean():.2f}' for x in values[:3]],f'{hv.mean():.6f}',
                     band(values[1]-sched('local',1024,'finish'))])
    md(['Method','Feasible','Finish','Release','Hypervolume','Finish vs local, 95% interval'],view)
    v=sorted(read('neighborhood',20),key=lambda q:int(q['seed']))
    assert [int(r['seed']) for r in v]==list(all_seeds)
    assert all(r['status']=='0' and r['radius']=='3' for r in v)
    for k,l in [('old','sum_days'),('old_finish','finish'),('old_release','release')]:
        assert np.array_equal(vector(v,k),sched('local',1024,l)),(k,l)
    view=[]
    for k,l in [('old','new'),('old_finish','finish'),('old_release','release')]:
        a,b=vector(v,k),vector(v,l)
        assert np.all(a>=b)
        view.append([l,f'{a.mean():.2f}',f'{b.mean():.2f}',sum(a>b),band(a-b)])
    print('Extra work after the matched search. The bounded integer problem holds final completion and stock release no later than their prior dates. The first row sums completion days across 42 lifts.')
    md(['Outcome','Before','After','Improved','Reduction, 95% interval'],view)
    frame,=read('frame',1)
    assert frame['status']=='0'
    print(f'A separate seed-{frame["seed"]} kit rerun moved the sum from {frame["old"]} to {frame["new"]}. Final completion remained day {frame["finish"]}. '
          f'The local grade changed by {float(frame["score_shift"])-float(frame["score_first"]):+.6f}.\n')
    masks=js('tiny')
    for r in masks:
        assert r['total']==math.comb((1<<r['days'])-2+r['blocks'],r['blocks'])
    print(f'Exhaustive enumeration found {sum(r["missed"] for r in masks):,} misses by every serial priority among {sum(r["total"] for r in masks):,} multisets of nonempty masks.\n')
    print('Site cost is normalized per seed by the clean layout at 64 trials. Medians include clean layouts only. Flags reflect internal checks.')
    site=read('site',100)
    grid=index(site,'seed','budget')
    view=[]
    for n in (16,64,256,1024,3000):
        q=[grid[str(i),str(n)] for i in all_seeds]
        good=[v for v in q if v['status']=='clean']
        flags=sum(v['status']=='flagged' for v in q)
        view.append([n,len(q),len(good),flags,len(q)-len(good)-flags,f'{np.median(vector(good,"cost_relative_to_64")):.5f}'])
    md(['Planned trials','Seeds','Clean','Flags','No layout','Median cost index'],view)


def reader():
    print('## Which circuit does the label describe?\n')
    results=read('anchors',3)
    assert [(r['test'],int(r['examples']),int(r['sequence_reject']),int(r['coordinate_reject'])) for r in results]==[
        ('issued',1,0,0),('reverse_text_list',1,1,0),('swap_anchor_pair',446,0,446)]
    print('Only the last row introduces an error. For that row, a coordinate detection requires naming exactly both affected circuits. These checks cover one file style. The final row tests every pair of unlike phase sizes among 32 circuits. Run `python -I -S paper/receipt.py` to reproduce this on the submission without model calls or access to the task data.')
    md(['Test','Cases','Rejected by text order','Rejected by coordinates'],
       [[r['test'],r['examples'],r['sequence_reject'],r['coordinate_reject']] for r in results])

    print('## One semicircle, eight DXF representations\n')
    records=read('route_length',24)
    cases=index(records,'turn','segments')
    shown=[]
    for n in (1,2,4,8,16,32,64,128):
        for turn in (0,-1,1):
            v=cases[str(turn),str(n)]
            length=math.pi*10 if turn else 20
            estimate=20*n*math.sin(math.pi/(2*n)) if turn else 20
            assert all(abs(float(v[k])-length)<1e-8 for k in ('length_ft','expanded_ft'))
            assert abs(float(v['read_ft'])-estimate)<1e-8
            assert abs(float(v['short_pct'])-100*(1-estimate/length))<1e-6
            assert int(v['required_ft'])==math.ceil(length) and int(v['reported_ft'])==math.ceil(estimate)
        shown.append([n,f'{length:.4f}',f'{estimate:.4f}',f"{float(v['short_pct']):.3f}%",v['reported_ft']])
    print('Invented drawing. Every row encodes the same radius 10 ft half-circle with true arcs. The two directions agree. The straight diameter controls all returned 20 ft. Rounding hides the discrepancy from eight subdivisions onward. The rounded arc length should be 32 ft.')
    md(['Arc segments','True ft','Read ft','Shortfall','Rounded up ft'],shown)

    print('## Opening the CAD drawings\n')
    d=read('viewports',7)
    points=index(d,'task','drawing')
    f=('outside_saved','outside_4_3','outside_16_10','outside_16_9','outside_2_1')
    for r in d:
        assert 0<int(r['labels'])<=int(r['entities']) and float(r['aspect'])==1.34
        assert int(r['labels'])>=int(r[f[1]])>=int(r[f[0]])>=int(r[f[2]])>=int(r[f[3]])>=int(r[f[4]])==0
        assert float(r['max_y_ratio'])<=1. and float(r['max_x_ratio'])<=2.
    print('Text attachment points outside a rectangle at the saved center and height. Actual clients may fit the drawing differently. Counts do not measure text width, overlap or the visibility of individual glyphs.')
    md(['Task','Drawing','Labels','Saved','4 by 3','16 by 10','16 by 9','2 by 1'],
           [[t,i,r['labels'],*[r[k] for k in f]] for (t,i),r in points.items()])
    print('## Offline cable reader test\n')
    tests=read('reader',7)
    assert {r['test'] for r in tests}=={'unchanged','sort_rows','ampacity','installation','roundtrip','reverse','remove'}
    rows=[]
    for r in tests:
        n,u,v,w=(int(r[k]) for k in ('examples','existing_reader','added_reader','combined_reader'))
        assert 0<=u<=w<=n and 0<=v<=w<=u+v
        rows.append([r['test'],n,u,v,w])
    print('Rejections per edit type. Fresh in-memory packages for one design, with neither official exports nor a judge involved. The first check recomputes quantities. The new one compares installation labels to circuit records and requirement IDs and cells to the pre-issue plan.')
    md(['Edit','Cases','Original','Added','Both active'],rows)
    for state,name in [('1','deliberate defects'),('0','controls')]:
        sel=[r for r in tests if r['defect']==state]
        n,a,b=[sum(int(r[k]) for r in sel) for k in ('examples','existing_reader','combined_reader')]
        print(f'For {n} {name}, the rejection count went from {a} to {b}.\n')


def synthetic():
    print('## Synthetic transfers and edits\n')
    t=js('transfers')
    g=js('geometry')
    for data,keys,valid,fields,n,desc in [
        (t,t['defect'],t['valid'],['parsed','pooled','keyed'],t['n_per_condition'],'tables'),
        (g,[k for k in g['counts'] if k not in ('valid','reorder')],['valid','reorder'],['table','volume','extent'],g['n'],'geometry')]:
        out=[]
        for field in fields:
            controls=sum(data['counts'][k][field] for k in valid)
            miss=sum(data['counts'][k][field] for k in keys)
            total=n*len(keys)
            out.append([desc,field,controls,n*len(valid),total-miss,total])
        md(['Study','Check','Accepted','Clean controls','Caught','Defects'],out)
    print(f'The mesh comparison involved {g["base_meshes"]} original solids. Largest corner discrepancy {g["maximum_corner_error_m"]:.3g} m.\n')
    revisions=read('revisions',10)
    assert {r['intervention'] for r in revisions}==set(t['defect']+t['valid']+['source_revision'])
    n=sum(int(r['fixtures']) for r in revisions if r['should_revisit']=='1')
    valid=sum(int(r['fixtures']) for r in revisions if r['should_revisit']=='0')
    print('The next experiment starts with a checked file. A new measurement can replace the source with the old output left untouched. The last two controls use the real review logic with preassigned relations. Reopening a reordered file is a conservative extra review.')
    rows=[]
    for k in ('changed_file','internal_relation','current_source_relation','audit_with_internal','audit_with_source'):
        assert all(0<=int(r[k])<=int(r['fixtures']) for r in revisions)
        hit=sum(int(r[k]) for r in revisions if r['should_revisit']=='1')
        extra=sum(int(r[k]) for r in revisions if r['should_revisit']=='0')
        rows.append([k,hit,n,extra,valid])
    md(['Review signal','Flagged','Defects','Extra flags','Controls'],rows)
    print('## Synthetic minimum-price designs\n')
    price=read('threshold',896)
    both=read('ties',896)
    p={(int(x['seed']),Fraction(x['gamma'])):x for x in price}
    q={(int(x['seed']),Fraction(x['gamma'])):x for x in both}
    assert len(p)==len(q)==896 and set(p)==set(q)
    for k,row in p.items():
        d=q[k]
        assert d['cost']==row['cost'] and d['default_modules']==row['modules']
        assert d['default_reserve']==row['maximum_budget']
        assert Fraction(d['default_reserve'])>=k[1]
        assert Fraction(d['max_reserve'])-Fraction(d['default_reserve'])==Fraction(d['extra_no_cost'])>=0
        assert Fraction(d['min_reserve'])<=Fraction(d['other_reserve'])<=Fraction(d['max_reserve'])
    rows=[]
    for gamma in sorted({g for s,g in p}):
        group=[p[i,gamma] for i in range(1701,1829)]
        vals=vector(group,'premium_pct')
        low,med,high=np.quantile(vals,[.1,.5,.9])
        rows.append([f'{float(gamma):g}',f'{med:.3f}',f'{low:.3f}',f'{high:.3f}',
                     *[sum(int(r[key]) for r in group) for key in ('passes_at_1_5','all_ties_pass','any_tie_passes')]])
    print('Each row covers 128 plants. Premiums are percentages over nominal. The last columns count survivors of a common test at budget 1.5, using the chosen design, every optimum or any optimum.')
    md(['Budget','Median','P10','P90','Selected','Every','Any'],rows)
    tied=[x for x in both if int(x['cheapest'])>1]
    variable=[x for x in tied if x['min_reserve']!=x['max_reserve']]
    more=[float(Fraction(x['extra_no_cost'])) for x in variable if Fraction(x['extra_no_cost'])>0]
    print(f'Among {len(both)} choices, {len(tied)} had multiple minimum-price plans. In {len(variable)} the plans differed in reserve. '
          f'The pinned solver left reserve available for free in {len(more)}, with a median such gain of {np.median(more):.5f} shocks.\n')
    print(f'The alternate solver version changed {sum(x["default_modules"]!=x["other_modules"] for x in both)} selections and '
          f'{sum(x["default_reserve"]!=x["other_reserve"] for x in both)} thresholds. Every minimum cost was independently checked by enumeration.\n')


if __name__=='__main__':
    if not __debug__:raise SystemExit('Run with assertions enabled.')
    app=argparse.ArgumentParser(description=__doc__)
    app.add_argument('--export',type=Path,help='Optionally check the public artifacts folder against the release rows')
    sections={'comparison':compare,'sensitivity':sensitivity,'disciplines':disciplines,'release':release,'stability':stability,'pairs':pairs,'routing':routing,
              'takeoff':takeoff,'contracts':contracts,'budget':budget,'prices':prices,'mesh':mesh,'effort':effort,'evidence':evidence,
              'installation':installation,'information':information,'reader':reader,'search':search,'synthetic':synthetic}
    app.add_argument('--only',nargs='+',choices=sections)
    args=app.parse_args()
    print('# Proofline measurements\n')
    print('Computed from the public tables by paper/check.py. File checks and local grades cannot establish a Kaggle rank.\n')
    for name in args.only or sections:
        if name=='release':release(args.export)
        else:sections[name]()
