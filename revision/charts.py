"""Figures for the revision study, regenerated from measured rows."""
from pathlib import Path
import argparse
import csv
from collections import defaultdict
import math
from statistics import median

import numpy as np
from matplotlib.colors import LinearSegmentedColormap
import plates as art
from plates import Plate,INK,TEAL,BLUE,GOLD,MUTE,PAPER,SOFT,GRID,RED,blend


SLATE='#516875'


ROOT=Path(__file__).resolve().parent
DATA=ROOT/'tables'


def rows(name):
    with (DATA/(name+'.csv')).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def edge(axis):
    v=np.asarray(axis,float)
    if len(v)<2 or np.any(np.diff(v)<=0):raise ValueError('distinct grid coordinates')
    return np.r_[v[0],(v[:-1]+v[1:])*.5,v[-1]]


def reset():
    BANK=rows('reset_pairs')
    if not BANK or any(int(r['changed']) or not int(r['same_selection_value']) or
                       float(r['cost_error'])>=.005 for r in BANK):
        raise ValueError('review differences before making the figure')
    surfaces=defaultdict(list)
    for r in rows('reset_surface'):surfaces[int(r['plant'])].append(r)
    # Display the tightest grid by valid fraction, breaking ties in issued order.
    pick=min(surfaces,key=lambda i:(sum(int(v['valid']) for v in surfaces[i])/len(surfaces[i]),i))
    grid=surfaces[pick]
    xs=sorted({float(r['offset_percent']) for r in grid})
    ys=sorted({float(r['lower_percent']) for r in grid})
    z=np.full((len(ys),len(xs)),np.nan)
    seen=set()
    for r in grid:
        ij=ys.index(float(r['lower_percent'])),xs.index(float(r['offset_percent']))
        if ij in seen:raise ValueError('duplicate reset')
        seen.add(ij)
        if int(r['valid']):z[ij]=float(r['excess_percent'])
    if len(seen)!=z.size or abs(np.nanmin(z))>1.e-6:raise ValueError('grid incomplete')
    best=np.unravel_index(np.nanargmin(z),z.shape)
    total=sum(int(r['pairs']) for r in BANK)
    profiles=sum(int(r['profiles']) for r in BANK)
    selected=sum(np.isfinite(z).ravel())
    speed=median(float(r['seconds_direct'])/float(r['seconds_split']) for r in BANK)
    maximum=float(np.nanmax(z))
    p=Plate()
    p.header('B','Thermal control','One weather sweep for each dial setting',
        f'Three cooling plants. The split calculation used {profiles:,} annual profiles for {total:,} pairs. All feasibility decisions matched.')
    p.text(65,236,'A     /     COST ABOVE THE BEST FEASIBLE PAIR',20,'x',TEAL)
    p.text(838,236,'B     /     WORK PER SEARCH GRID',20,'x',TEAL)
    p.rule(790,225,790,790)
    p.text(65,277,f'Plant {pick}   ·   {int(selected):,} of {z.size:,} pairs eligible',24,'b',INK)
    p.text(838,277,f'{speed:.1f}× median speedup across {len(BANK)} paired timings',24,'b',INK)
    x0,x1,y0,y1=133,734,330,678
    def X(t):return x0+(t-xs[0])/(xs[-1]-xs[0])*(x1-x0)
    def Y(t):return y1-(t-ys[0])/(ys[-1]-ys[0])*(y1-y0)
    cmap=LinearSegmentedColormap.from_list('cost',[TEAL,'#59B28F','#F4D691','#C35B35','#732911'])
    cmap.set_bad('#DFE3E1')
    limit=max(1.e-6,maximum)
    p.ax.pcolormesh(X(edge(xs)),Y(edge(ys)),np.ma.masked_invalid(z),cmap=cmap,shading='flat',
                    edgecolors='none',vmin=0,vmax=limit,zorder=3)
    p.rule(x0,y1,x1,y1,MUTE,1.3,z=4)
    for t in np.linspace(xs[0],xs[-1],5):
        p.rule(X(t),y1,X(t),y1+6,MUTE)
        p.text(X(t),y1+23,f'{t:.1f}',18,'s',MUTE,'center')
    for t in np.linspace(ys[0],ys[-1],5):
        p.rule(x0-6,Y(t),x0,Y(t),MUTE)
        p.text(x0-13,Y(t),f'{t:.1f}',18,'s',MUTE,'right')
    p.text(70,305,'Floor, % of range',17,'s',MUTE)
    p.text((x0+x1)/2,y1+52,'Offset above wet bulb, % of range',20,'s',MUTE,'center')
    bx,by=X(xs[best[1]]),Y(ys[best[0]])
    p.dot(bx,by,10,PAPER,INK,2.1,7)
    p.dot(bx,by,4,INK,z=8)
    p.text(65,782,'0%',18,'b',INK)
    for k in range(90):p.rect(104+2*k,774,2.3,16,cmap(k/89))
    p.text(294,782,f'{maximum:.2f}%',18,'b',INK)
    p.rect(390,774,17,17,'#DFE3E1',SLATE,.8)
    p.text(416,782,'Outside limits or reserve',18,'s',MUTE)
    p.dot(637,782,7,PAPER,INK,1.5)
    p.dot(637,782,3,INK)
    p.text(653,782,'Best pair',18,'s',MUTE)
    groups=defaultdict(list)
    for r in BANK:groups[int(r['levels'])].append(r)
    levels=sorted(groups)
    top=10**math.ceil(math.log10(max(int(r['pairs']) for r in BANK)))
    low=10**math.floor(math.log10(min(int(r['profiles']) for r in BANK)))
    def SX(i):return 925+i*556/max(1,len(levels)-1)
    def SY(n):return 612-258*math.log(n/low)/math.log(top/low)
    p.text(838,315,'Simulated annual profiles, log scale',18.5,'s',MUTE)
    t=low
    while t<=top:
        p.rule(906,SY(t),1503,SY(t),GRID)
        p.text(893,SY(t),f'{int(t):,}',17,'s',MUTE,'right')
        t*=10
    for series,col,label in [('pairs',INK,'All pairs'),('profiles',TEAL,'Split')]:
        run=[(SX(k),SY(median(int(v[series]) for v in groups[x]))) for k,x in enumerate(levels)]
        p.path(run,col,3.8,z=5)
        for k,(x,y) in enumerate(run):
            n=int(median(int(v[series]) for v in groups[levels[k]]))
            p.dot(x,y,6,col,z=7)
            p.text(x,y-20 if series=='pairs' else y+21,f'{n:,}',18,'b',col,'center')
    for k,l in enumerate(levels):p.text(SX(k),663,str(l),18.5,'s',MUTE,'center')
    p.text(1202,694,'Regular settings per dial, plus the incumbent',19,'s',MUTE,'center')
    p.rect(839,720,696,83,blend(PAPER,TEAL,.067))
    p.text(854,745,'Each weather bin uses the larger of two targets.',21,'b')
    p.text(854,777,'Sum energy on each side of the crossover. Keep the larger peak.',19.5,'r',MUTE,maxw=656)
    for x,label,col in [(1218,'All pairs',INK),(1381,'Split',TEAL)]:
        p.rule(x,313,x+23,313,col,4)
        p.text(x+31,313,label,18.3,'b',col)
    p.foot('Fixed hardware, flow and chemistry. The map shows the smallest eligible fraction. Timings exclude initial search.',
           'LOCAL    /    SIMULATION')
    p.save('reset')


LABEL={'pump':'Pump electricity','branch':'Voltage drop','filter':'Parallel filters','support':'Wall reactions',
       'mix':'Water mixing','event':'Thermal exposure','earth':'Truck dispatch','battery':'Backup energy'}


def transfer():
    details=rows('transfer_sample')
    sample={(r['actor'],r['controller'],r['family'],int(r['format'])):r for r in details}
    if len(details)!=len(sample) or len(sample)!=32:raise ValueError('all 32 trials required')
    actors=['M']
    controllers=['earlier','candidate']
    names=list(LABEL)
    def pair(a,t,r):
        return tuple(int(sample[a,s,t,r]['pass']) for s in controllers)
    def color(b):return {(0,1):TEAL,(1,0):RED,(0,0):SLATE,(1,1):BLUE}[b]
    changed=[pair(a,t,r) for a in actors for t in names for r in [0,1]]
    gains=changed.count((0,1))
    losses=changed.count((1,0))
    p=Plate()
    p.header('C','New commissions','Can the agent deliver an unfamiliar calculation?',
            f'Across 16 pairs of runs, the revision gained {gains} complete answers and lost {losses}. Each format repeats the same physical problem.')
    p.text(65,236,'A     /     EVERY REQUIRED NUMBER AND FILE',20,'x',TEAL)
    p.text(849,236,'B     /     WHERE THE HANDOVER BROKE',20,'x',TEAL)
    p.rule(803,222,803,794)
    columns=[455,641]
    for j,a in enumerate(actors):
        start,end=columns[2*j]-86,columns[2*j+1]+86
        p.text((start+end)/2,277,art.MODEL[a],23.5,'b',INK,'center')
        p.rule(start,299,end,299,INK,1.4)
        for k,s in enumerate(['Single','Split']):p.text(columns[2*j+k],321,s,19,'s',MUTE,'center')
    p.text(65,321,'Project',20,'s',MUTE)
    for i,t in enumerate(names):
        y=360+i*43
        p.text(65,y,LABEL[t],21,'s',INK)
        p.rule(65,y+21,761,y+21,GRID,.9)
        for j,a in enumerate(actors):
            for r in [0,1]:
                v=pair(a,t,r)
                c=color(v)
                x=columns[j*2+r]
                p.rect(x-86,y-17,172,34,blend(PAPER,c,.12))
                p.text(x,y,{(0,1):'Gained',(1,0):'Lost',(1,1):'Both',(0,0):'Neither'}[v],18.3,'b',
                       c if v!=(0,0) else MUTE,'center')
    p.text(65,735,'Single    One input and two files at the archive root.',20.2,'s')
    p.text(65,769,'Split       Two shuffled inputs and two nested files.',20.2,'s')
    levels=['present','readable','members','fields','ids','numbers','pass']
    heads=['At destination','ZIP opens','Right files','Right columns','Every ID','All cell values','Summary too']
    p.text(850,282,'Cumulative passes, Ministral',21.5,'s',MUTE)
    x0,x1=1100,1505
    def X(n):return x0+(x1-x0)*n/16
    for j in range(0,17,4):
        p.rule(X(j),337,X(j),704,GRID,1)
        p.text(X(j),319,j,18,'s',MUTE,'center')
    for i,(tag,label) in enumerate(zip(levels,heads)):
        y=363+i*52
        p.text(850,y,label,20.5,'s',INK)
        for c,system in enumerate(controllers):
            m=sum(int(r[tag]) for r in details if r['controller']==system)
            col=TEAL if c else INK
            h=y-10+c*20
            p.rule(x0,h,X(m),h,col,9)
            p.text(X(m)+9,h,str(m),16.7,'b',col)
    for x,c,l in [(852,INK,'Earlier agent'),(1100,TEAL,'Revised agent')]:
        p.rule(x,750,x+30,750,c,8)
        p.text(x+41,750,l,20,'b',c)
    p.foot('One run per exercise, format and version. Eight original exercises. The checker uses independent numbers and a tolerance of 0.001.',
           'SYNTHETIC    /    ARCHIVES')
    p.save('transfer')



def signed(v):
    if 0<abs(v)<.0005:return f'{v:+.5f}'.replace('-','−')
    return '0.000' if not v else f'{v:+.3f}'.replace('-','−')


def grades():
    data=rows('paired_dev')
    by={(r['task'],r['actor']):r for r in data}
    order=list(art.NAMES)
    if set(by)!={(t,a) for t in order for a in ('M','Q')} or len(data)!=58:
        raise ValueError('29 paired evaluations per actor required')
    count={(r['actor'],r['scope']):r for r in rows('paired_summary')}
    auto=[t for t in order if by[t,'M']['grading']=='checks']
    mixed=[t for t in order if t not in auto]
    p=Plate(h=1140)
    p.header('D','Paired evaluation','How much did each local grade move?',
        'Change from the earlier study to the revised controller. The left panel uses automatic checks. On the right each pair of files has two judges.')
    p.text(65,235,'A     /     12 AUTOMATIC TASKS',20,'x',TEAL)
    p.text(844,235,'B     /     17 TASKS WITH JUDGMENT',20,'x',TEAL)
    p.rule(805,222,805,1037,GRID)
    p.text(65,279,'Current grade and change',21,'s',MUTE)
    p.text(845,279,'Change under each judge',21,'s',MUTE)
    p.dot(1214,277,5.5,TEAL)
    p.text(1230,277,'Ministral',19,'b',TEAL)
    p.poly([(1366,270),(1373,277),(1366,284),(1359,277)],BLUE)
    p.text(1382,277,'Qwen',19,'b',BLUE)
    amax=max(.05,max(abs(float(by[t,a]['delta_M'])) for t in auto for a in ('M','Q')))
    bmax=max(.05,max(abs(float(by[t,a]['delta_'+j])) for t in mixed for a in ('M','Q') for j in ('M','Q')))
    bmax=math.ceil(bmax*10)/10
    actors=['M','Q']
    for j,a in enumerate(actors):
        x=425+235*j
        p.text(x,325,art.MODEL[a]+' actor',22,'b',INK,'center')
        p.rule(x-105,347,x+107,347,INK,1.3)
        p.text(x-68,367,'Grade',17,'s',MUTE,'center')
        p.text(x+38,367,'Change',17,'s',MUTE,'center')
        x=1184+242*j
        p.text(x,325,art.MODEL[a]+' actor',22,'b',INK,'center')
        p.rule(x-109,347,x+110,347,INK,1.3)
        for t in [-1,0,1]:
            q=x+t*85
            p.rule(q,384,q,934,MUTE if not t else GRID,.85)
            p.text(q,367,'0' if t==0 else f'{t*bmax:+.1f}'.replace('-','−'),16.6,'s',MUTE,'center')
    for i,t in enumerate(auto):
        y=407+i*38
        p.text(65,y,art.NAMES[t]+('  †' if by[t,'M']['shareable']=='0' else ''),20.5,'s',INK,maxw=246)
        p.rule(64,y+18,769,y+18,GRID,.8)
        for j,a in enumerate(actors):
            x=425+235*j
            r=by[t,a]
            score=float(r['current_M'])
            delta=float(r['delta_M'])
            p.text(x-68,y,f'{score:.3f}',20,'s',INK,'center')
            color=TEAL if delta>0 else RED if delta<0 else MUTE
            p.rect(x-12,y-15,110,30,blend(PAPER,color,.055+.145*abs(delta)/amax))
            p.text(x+43,y,signed(delta),19.8,'b',color,'center')
    p.rule(65,868,768,868,INK,1.6)
    p.text(65,893,'12-task mean',21,'b')
    for j,a in enumerate(actors):
        x=425+235*j
        score=float(count[a,'checks']['current_M'])
        delta=float(count[a,'checks']['delta_M'])
        p.text(x-68,893,f'{score:.3f}',21,'b',INK,'center')
        p.text(x+43,893,signed(delta),21,'b',TEAL if delta>=0 else RED,'center')
    for i,t in enumerate(mixed):
        y=402+i*32.5
        p.rule(842,y+15.5,1536,y+15.5,GRID,.68,z=1)
        p.text(844,y,art.NAMES[t]+('  †' if by[t,'M']['shareable']=='0' else ''),19.5,'s',INK,maxw=224)
        for j,a in enumerate(actors):
            x=1184+242*j
            r=by[t,a]
            delta=[float(r['delta_'+judge]) for judge in ['M','Q']]
            m,q=[x+v/bmax*85 for v in delta]
            p.rule(m,y-3.7,q,y+3.7,SLATE,1.85)
            p.dot(m,y-3.7,4.7,TEAL)
            p.poly([(q,y-1.6),(q+5.3,y+3.7),(q,y+9),(q-5.3,y+3.7)],BLUE)
    p.rect(65,954,1472,83,blend(PAPER,TEAL,.058))
    p.text(85,981,'Mean change over all 29 tasks',22,'b')
    p.text(85,1012,'Range if the same judge reads both versions of each task',19.4,'r',MUTE)
    for j,a in enumerate(actors):
        x=690+435*j
        r=count[a,'all']
        p.text(x,980,art.MODEL[a]+' actor',20.5,'b')
        p.text(x,1011,signed(float(r['worst_delta']))+'  to  '+signed(float(r['best_delta'])),21,'s',INK)
    p.foot('†   Omitted from the public export. Each endpoint uses one run. The ranges span judge assignments. Sampling error is unmeasured.',
           'LOCAL    /    ALL 29 TASKS')
    p.save('paired')


def process():
    p=Plate()
    p.header('A','Procedure','What survives the last edit?',
             'File names and numbers fail in different ways. A check belongs to the source records and the exact delivery it inspected.')
    p.text(65,238,'01     /     READ THE REQUEST',20,'x',TEAL)
    p.text(539,238,'02     /     PREPARE THE DESIGN',20,'x',TEAL)
    p.text(1078,238,'03     /     CHECK THE DELIVERY',20,'x',TEAL)
    def group(x,y,width,title,lines,color):
        p.rule(x,y,x+width,y,color,3.8,z=4)
        p.text(x,y+39,title,28,'b',color,maxw=width)
        for j,line in enumerate(lines):
            p.text(x,y+87+32*j,line,22,'r',INK,maxw=width)
    group(66,296,344,'Read issued records',[
        'Identify the current revision,','scope, units and locations.','Resolve explicit file names.'],INK)
    group(66,524,344,'Is there a procedure?',[
        'Recognize a supported design','from the brief and the files.','Leave ambiguous cases open.'],INK)
    p.arrow(236,463,236,509,INK,1.9)
    group(539,296,425,'Specialist calculation',[
        'Parse a supported engineering model.','Search within its physical limits.','Ask the model for a focused review.'],TEAL)
    group(539,524,425,'General controller',[
        'Inspect, calculate and save a draft.','For a new ZIP, build typed members','and keep a readable version.'],BLUE)
    p.path([(416,585),(459,585),(459,374),(514,374)],TEAL,2.4)
    p.arrow(497,374,524,374,TEAL)
    p.text(482,352,'YES',16,'x',TEAL,'center')
    p.arrow(416,607,523,607,BLUE)
    p.text(473,631,'OPEN',16,'x',BLUE,'center')
    group(1078,296,451,'Reopen the saved file',[
        'Match required records and units.','Compare calculations, labels and','drawing locations where supported.'],INK)
    group(1078,524,451,'Check again after edits',[
        'Track changed files by digest.','Replay applicable comparisons.','Report unresolved assumptions.'],INK)
    p.arrow(976,373,1062,373,TEAL)
    p.path([(976,608),(1017,608),(1017,388)],BLUE,2.25)
    p.arrow(1017,388,1062,388,BLUE)
    p.arrow(1290,461,1290,508,INK)
    p.rect(65,739,1470,64,blend(PAPER,TEAL,.065))
    p.text(87,772,'Example',20.6,'x',TEAL)
    p.text(218,772,'A wire label can move to the wrong row without changing a single word. Read its plotted location and the circuit ID together.',21,'s',INK,maxw=1295)
    p.foot('Checks vary by task. A digest identifies a file. An engineer still has to establish the right inputs and physical model.',
           'PROOFLINE    /    METHOD')
    p.save('procedure')


def efficiency():
    """Keep procedure changes separate from changes of numerical search caps."""
    from cost_trial import BANDS,LIMITS
    data=rows('cost_actors')
    actor={(r['actor'],r['method']):r for r in data}
    if len(data)!=4 or len(actor)!=4 or any(int(r['n'])!=29 for r in data):raise ValueError('cost arms')
    caps=rows('cost_caps')
    grid={(r['task'],r['budget']):r for r in caps}
    if len(caps)!=25 or len(grid)!=25:raise ValueError('search observations')
    bank=rows('cost_series')
    curve={(r['scope'],r['budget']):r for r in bank}
    if len(bank)!=10 or len(curve)!=10:raise ValueError('search cells')
    scores=[float(curve['standardized',c]['score_M']) for c in BANDS]
    mu=scores[BANDS.index('default')]
    if abs(mu-float(actor['M','candidate']['score_M']))>1e-8:raise ValueError('budget reference')
    possible=sum(max(float(grid[t,c]['score']) for c in BANDS)-float(grid[t,'default']['score'])
                 for t in LIMITS)/29
    p=Plate(h=1110)
    p.header('E','Efficiency','Where does more search help?',
             'A compares two procedures across all 29 tasks. B changes five search limits with the revised agent. Both use the same local Ministral judge.')
    p.rule(797,227,797,1003,GRID)
    p.text(65,235,'A     /     SCORE AND MODEL USAGE',20,'x',TEAL)
    p.text(842,235,'B     /     NUMERICAL SEARCH',20,'x',TEAL)
    p.text(65,281,'Mean score on all 29 tasks',25,'b')
    p.text(842,281,'Mean score with 24 tasks held fixed',25,'b')
    vals=[int(r['reported_tokens'])/1e6 for r in data]
    lo=math.floor(math.log10(min(vals))-.04)
    hi=math.ceil(math.log10(max(vals))+.04)
    top=min(1.,math.ceil((max(float(r['score_M']) for r in data)+.08)*5)/5)
    top=max(.4,top)
    def y(v):return 614-v/top*242
    for j,key in enumerate(('M','Q')):
        L=126+j*336
        R=L+270
        def x(v):return L+(math.log10(v)-lo)/(hi-lo)*(R-L)
        p.text((L+R)/2,331,art.MODEL[key]+' actor',22,'b',INK,'center')
        for g in np.arange(0,top+.001,.2):
            p.rule(L,y(g),R,y(g),INK if g==0 else GRID,1.3)
            p.text(L-12,y(g),f'{g:.1f}',17.8,'s',MUTE,'right')
        for n in range(lo,hi+1):
            v=10.**n
            p.rule(x(v),614,x(v),620,MUTE,1.4)
            p.text(x(v),640,f'{v:g}',17.8,'s',MUTE,'center')
        for m,c,label in (('general',MUTE,'General'),('candidate',TEAL,'Revised')):
            r=actor[key,m]
            u=x(float(r['reported_tokens'])/1e6)
            v=y(float(r['score_M']))
            p.dot(u,v,8.5,c,PAPER,2,z=4)
            sign=1 if u<(L+R)/2 else -1
            p.text(u+sign*16,v-16,label,19.5,'b',c,'left' if sign==1 else 'right')
    p.text(414,681,'Million reported tokens across 29 tasks  ·  log scale',20,'s',MUTE,'center')
    p.rule(65,724,753,724,INK,1.4)
    for k,t in zip((65,352,521,743),('Actor and procedure','Grade','Tokens','Seconds')):
        p.text(k,753,t,19.2,'b',MUTE,'left' if k==65 else 'right')
    for i,(a,m) in enumerate([(a,m) for a in ('M','Q') for m in ('general','candidate')]):
        v=actor[a,m]
        level=796+i*47
        color=INK if m=='general' else TEAL
        if m=='candidate':p.rect(60,level-22,694,44,blend(PAPER,TEAL,.058))
        p.text(65,level,art.MODEL[a]+'   /   '+('General' if m=='general' else 'Revised'),20.5,'s',color)
        for x,s in [(352,f"{float(v['score_M']):.4f}"),(521,f"{int(v['reported_tokens']):,}"),
                     (743,f"{int(v['agent_seconds']):,}")]:
            p.text(x,level,s,20.5,'b',color,'right')
    p.text(65,995,'The general controls come from the earlier study.',19,'r',MUTE)
    p.text(842,330,'Ministral actor    /    Enlarged vertical scale',20.5,'s',MUTE)
    l,h=925,1491
    X=lambda i:l+(h-l)*i/(len(BANDS)-1)
    spread=max(.001,max(scores)-min(scores))
    step=min(f*10.**k for k in range(-5,1) for f in (1,2,2.5,5) if f*10.**k>=spread/4)
    bottom=math.floor((min(scores)-step*.35)/step)*step
    upper=math.ceil((max(scores)+step*.75)/step)*step
    Y=lambda v:614-(v-bottom)/(upper-bottom)*236
    for g in np.arange(bottom,upper+step*.1,step):
        p.rule(l,Y(g),h,Y(g),GRID,1.25)
        p.text(l-13,Y(g),f'{g:.4f}' if step<.001 else f'{g:.3f}',17.6,'s',MUTE,'right')
    line=[(X(i),Y(v)) for i,v in enumerate(scores)]
    p.path(line,INK,2.25)
    for i,((u,v),grade) in enumerate(zip(line,scores)):
        color=TEAL if BANDS[i]=='default' else INK
        p.dot(u,v,7.5,color,PAPER,1.6)
        p.text(u+63 if i==0 else u,v+1 if i==0 else v-23,f'{grade:.4f}',18.2,'b',color,'center')
        p.text(u,643,BANDS[i].title(),18.6,'s',color,'center')
        seconds=int(curve['five',BANDS[i]]['agent_seconds'])
        p.text(u,672,f'{seconds:,} s',18.5,'b',color,'center')
    p.text(1196,706,'Requested search regime and seconds for the five reruns',18.8,'s',MUTE,'center')
    p.rule(842,737,1532,737,INK,1.4)
    p.text(842,764,'Task',19,'b',MUTE)
    for j,k in enumerate(BANDS):p.text(1061+108*j,764,k.title(),18.5,'b',MUTE,'center')
    for i,(t,lbl) in enumerate(zip(LIMITS,['Site plan','Frame lifts','Wind','Roof deck','Seismic'])):
        level=803+34*i
        p.text(842,level,lbl,18.7,'s',INK)
        for j,k in enumerate(BANDS):
            v=float(grid[t,k]['score'])
            p.text(1061+108*j,level,f'{v:.4f}',18.1,'b' if k=='default' else 's',
                   TEAL if k=='default' else INK,'center')
    p.text(842,989,f'Choosing each budget in hindsight adds {possible:.4f} to the 29-task mean.',19.1,'s',MUTE,maxw=685)
    p.foot('One trial per cell. Input tokens include cache. Seconds are local wall time for the agent. Caps specify different kinds of work.',
           'LOCAL    /    USAGE')
    p.save('efficiency')


def breakdown():
    paired=rows('paired_dev')
    inspected=rows('output_files')
    tasks=list(art.NAMES)
    actors=['M','Q']
    keys={(t,a) for t in tasks for a in actors}
    checks={(r['task'],r['actor']):r for r in inspected}
    labs={(r['task'],r['actor']):r for r in paired}
    if set(checks)!=keys or set(labs)!=keys or len(paired)!=58 or len(inspected)!=58:
        raise ValueError('need complete result and file checks')
    groups=[[k for k in tasks if labs[k,'M']['grading']==s] for s in ('checks','checks-judge','rubric')]
    if list(map(len,groups))!=[12,3,14]:raise ValueError('grading split')
    def values(t,a):return [float(labs[t,a]['current_'+j]) for j in actors]
    def classify(t,a):
        if checks[t,a]['screen']!='open':return 0
        x,y=values(t,a)
        if max(x,y)<.50:return 1
        if min(x,y)<.50:return 2
        return 3
    counts=[[sum(classify(t,a)==i for t in tasks) for a in actors] for i in range(4)]
    passed=58-sum(counts[0])
    p=Plate(h=1330)
    p.header('F','Delivery failures','How often did readable files still score poorly?',
             f'The file check passed {passed} of 58 deliveries. Among these, {sum(counts[1])} scored below 0.50 on both readings. That cut is descriptive.')
    p.text(65,236,'A     /     ALL 29 TASKS',20,'x',TEAL)
    p.text(908,236,'B     /     FIRST POINT OF CONCERN',20,'x',TEAL)
    p.rule(862,222,862,1215,GRID)
    p.text(66,277,'Local score',20.5,'s',MUTE)
    for j,a in enumerate(actors):
        x=438+j*255
        p.text(x,272,art.MODEL[a]+' actor',22,'b',INK,'center')
        p.rule(x-116,294,x+117,294,INK,1.3)
        for u,key in enumerate(('File','M judge','Q judge')):
            p.text(x+79*(u-1),313,key,16.9,'s',MUTE,'center')
    start=338
    for title,group in zip(('Automatic checks','Checks with a judge','Rubric with a judge'),groups):
        p.text(65,start,title,18.3,'b',TEAL)
        for n,t in enumerate(group):
            y=start+26*(n+1)
            p.rule(65,y+13,808,y+13,GRID,.7)
            p.text(65,y,art.NAMES[t]+('  †' if not int(labs[t,'M']['shareable']) else ''),18.6,'s',INK,maxw=244)
            for j,a in enumerate(actors):
                x=438+255*j
                result=checks[t,a]['screen']
                lbl={'open':'Open','parse':'Parse','no-file':'Absent','parts':'Part','content':'Inside',
                     'multiple':'Several'}[result]
                p.text(x-79,y,lbl,16.6,'s',MUTE if result=='open' else RED,'center')
                for u,v in enumerate(values(t,a)):
                    left=x+79*u
                    fill=art.score_color(v)
                    p.rect(left-38,y-10.9,76,21.8,fill)
                    p.text(left,y,f'{v:.3f}',17.8,'b',art.label_color(fill),'center')
        start+=len(group)*26+48
    p.text(908,279,'Count of tasks for each actor',24,'b',INK)
    for j,a in enumerate(actors):
        x=910+204*j
        p.rule(x,325,x+27,325,INK if j==0 else TEAL,8)
        p.text(x+38,325,art.MODEL[a],19.5,'s',INK)
    def X(n):return 925+534*n/29
    for g in (0,5,10,15,20,25,29):
        p.rule(X(g),385,X(g),742,GRID,1)
        p.text(X(g),365,g,17.5,'s',MUTE,'center')
    for i,desc in enumerate(('File screen failed','Open, both grades below 0.50',
                             'Open, one grade below 0.50','Open, both at least 0.50')):
        y=402+90*i
        p.text(923,y,desc,20,'s',INK)
        for j,a in enumerate(actors):
            v=counts[i][j]
            row=y+30+26*j
            p.rule(X(0),row,X(v),row,INK if j==0 else TEAL,9.5)
            p.text(X(v)+11,row,v,17.8,'b',INK)
    p.rule(908,765,1533,765,INK,1.4)
    p.text(909,800,'How much depends on the judge?',23.5,'b')
    judged=groups[1]+groups[2]
    for j,a in enumerate(actors):
        vals=[abs(values(t,a)[0]-values(t,a)[1]) for t in judged]
        y=847+41*j
        p.text(909,y,art.MODEL[a],19.7,'s',INK)
        p.text(1102,y,f'{sum(vals)/len(vals):.3f} mean gap',19.7,'s',INK)
        p.text(1350,y,f'{max(vals):.3f} largest',19.7,'s',INK)
    p.text(908,931,'Absolute differences on the 17 tasks with judgment.',18.5,'r',MUTE)
    p.rect(908,993,625,220,blend(PAPER,TEAL,.058))
    for i,line in enumerate(['Open means the expected file can be read.','Selected archives also need specific members.',
                             'The check omits app state and engineering values.',
                             'The automatic score is repeated in both columns.']):
        p.text(931,1036+43*i,line,20.2,'s' if not i else 'b',INK,maxw=581)
    p.foot('†   Excluded from the public export. Each cell represents one run or its replay. The 0.50 split has no role in competition scoring.',
           'LOCAL    /    58 RUNS')
    p.save('breakdown')


def stamps():
    from stamps import EDITS,TIMES,ARMS,summarize
    counts,stats=summarize(DATA)
    p=Plate(h=1118)
    a,b=(stats[k]['all_edits'][0] for k in ARMS)
    p.header('G','After the check','When does the last check expire?',
             f'A source or output changed in 288 trials. The initial controller warned in {a} of them. The revision warned in {b}.')
    p.text(65,236,'A     /     WARNINGS PER 12 TRIALS',20,'x',TEAL)
    p.rule(1016,226,1016,1007,GRID)
    p.text(1054,236,'B     /     WHAT THE EDIT CHANGED',20,'x',TEAL)
    for col,name in enumerate(('During the test','At normal finish','After two reviews')):
        x=438+216*col
        p.text(x,281,name,21.5,'b',INK,'center',maxw=212)
        p.rule(x-96,303,x+96,303,INK,1.4)
        for j,label in enumerate(('Initial','Revised')):
            p.text(x+45*(2*j-1),324,label,17.5,'s',MUTE if not j else TEAL,'center')
    gs=[(0,'CONTROL'),(2,'EQUATION STILL HOLDS'),(5,'EQUATION BROKEN'),(8,'EVIDENCE LOST')]
    pos=346
    for i,(key,(name,s,t,_)) in enumerate(EDITS.items()):
        for start,label in gs:
            if i==start:
                pos+=18
                p.text(65,pos,label,16.9,'x',MUTE)
                p.rule(333,pos,968,pos,GRID,1)
                pos+=31
        p.text(65,pos,name,20.2,'s',INK,maxw=256)
        for col,phase in enumerate(TIMES):
            for j,k in enumerate(ARMS):
                x=438+216*col+45*(2*j-1)
                n=counts[key,phase,k]
                color=TEAL if j else SLATE
                alert=(n if s or t else 12-n)
                p.rect(x-42,pos-19,84,38,blend(PAPER,color,.06+.94*n/12))
                if alert!=12:
                    p.rect(x-42,pos-19,5,38,GOLD)
                p.text(x,pos,n,21,'b',PAPER if n>=8 else INK,'center')
        pos+=45
    p.rect(66,1000,7,18,GOLD)
    p.text(85,1010,'A gold edge marks a missed change or a warning in the control group.',18.5,'s',MUTE)
    for i,(key,label) in enumerate([('control','No participating file changed'),('same','Equation still holds'),
                                    ('broken','Equation no longer holds'),('unavailable','No comparison possible')]):
        y=285+i*121
        p.text(1054,y,label,21.5,'b',INK,maxw=473)
        for j,k in enumerate(ARMS):
            n,den=stats[k][key]
            row=y+35+j*31
            p.text(1055,row,'Initial' if not j else 'Revised',17.6,'s',MUTE)
            p.rule(1160,row,1405,row,GRID,11)
            if n:p.rule(1160,row,1160+245*n/den,row,TEAL if j else SLATE,11)
            p.text(1528,row,f'{n} / {den}',18.5,'b',INK,'right')
    p.rule(1053,756,1534,756,INK,1.35)
    p.text(1054,794,'Cost on unedited files',23.5,'b',INK)
    p.text(1054,832,'Mean reads per trial, across all three times',18.8,'r',MUTE)
    for j,key in enumerate(('Controller','Source','Output','Total')):
        p.text([1054,1305,1423,1527][j],878,key,17.3,'s',MUTE,'right' if j else 'left')
    p.rule(1054,897,1534,897,GRID)
    for j,k in enumerate(ARMS):
        x,y=stats[k]['quiet_reads']
        y0=928+43*j
        p.text(1054,y0,'Initial' if j==0 else 'Revised',20.5,'b',INK if j==0 else TEAL)
        for col,num in enumerate((x,y,x+y)):
            p.text([1305,1423,1527][col],y0,f'{num:.1f}',20,'s' if col<2 else 'b',INK,'right')
    p.foot('Twelve synthetic energy bills. The test begins with a valid check. A warning records a stale test, even when the arithmetic still holds.',
           'CONTROLLED    /    NO MODEL')
    p.save('stamps')


def mechanics():
    """Show the first edge, fixed in advance. Both panels use recorded measurements."""
    import math
    raw=rows('work')
    sample=rows('work_example')
    groups=('intact','one_node','opposed','orthogonal')
    bank={(int(q['case']),q['load']):q for q in raw}
    if len(raw)!=1440 or set(bank)!={(i,v) for i in range(360) for v in groups}:
        raise ValueError('incomplete membrane tests')
    first={(q['load'],int(q['index'])):q for q in sample}
    if len(first)!=len(sample) or set(first)!={(k,i) for i in range(7) for k in groups}:
        raise ValueError('example rows')
    def vector(k,col):
        return np.array([float(first[k,j][col]) for j in range(7)])
    grid=vector('intact','position_ft')
    if not np.all(np.diff(grid)>0):raise ValueError('edge locations')
    u=np.stack([vector('intact',f'u{i+1}_ft') for i in range(4)])
    totals={}
    for s in groups:
        a=vector(s,'delta_kip')
        if not (np.isfinite(a).all() and np.allclose(grid,vector(s,'position_ft')) and
                np.isclose(np.linalg.norm(a),int(s!='intact'))):
            raise ValueError('invalid edge pattern')
        if s in ('opposed','orthogonal') and abs(a.sum())>1.e-10:raise ValueError('resultant')
        if s=='orthogonal' and np.max(abs(u@a))>1.e-10:raise ValueError('projection')
        flags=np.array([[int(bank[i,s][v]) for v in ('resultant','work','nodal')] for i in range(360)])
        if not np.isin(flags,[0,1]).all():raise ValueError('bad force flags')
        totals[s]=[int(flags[:,0].sum()),int(np.prod(flags[:,:2],axis=1).sum()),int(flags[:,2].sum())]
    p=Plate(h=1050)
    p.header('H','Loads at the boundary','A global balance can miss a local error',
             'The edge loads change after a solve. The translations and reported reactions stay fixed. Only the local force check looks at each node.')
    p.text(65,236,'A     /     ADDED HORIZONTAL LOAD',20,'x',TEAL)
    p.text(901,236,'B     /     PASSED CHECKS',20,'x',TEAL)
    p.rule(865,219,865,938,GRID)
    p.text(66,277,'One edge of the first synthetic roof. Seven equally spaced nodes.',20,'r',MUTE,maxw=748)
    p.text(900,277,'How many of 360 models pass each check?',20,'r',MUTE,maxw=626)
    p.text(1102,326,'Overall',18.5,'b',SLATE,'center')
    p.text(1260,326,'Overall + work',18.5,'b',SLATE,'center')
    p.text(1434,326,'Local',18.5,'b',TEAL,'center')
    p.text(1102,352,'force, moment',17.2,'r',MUTE,'center')
    p.text(1260,352,'and reciprocity',17.2,'r',MUTE,'center')
    p.text(1434,352,'every node',17.2,'r',MUTE,'center')
    for j in range(7):
        x=261+86*j
        p.text(x,322,chr(65+j),18.6,'b',MUTE,'center')
        p.rule(x,344,x,828,GRID,.9)
    for i,(tag,title,caption) in enumerate(zip(groups,
          ('No change','One force','Opposed pair','Seven forces'),
          ('Original loads','One node','Net zero','Net work zero'))):
        y=402+125*i
        p.text(66,y-14,title,23,'b',INK,maxw=183)
        p.text(66,y+18,caption,17.4,'r',MUTE,maxw=182)
        p.rule(224,y,815,y,SLATE,1.3)
        v=vector(tag,'delta_kip')
        for k,a in enumerate(v):
            x=261+86*k
            col=BLUE if a>=0 else RED
            if abs(a)<.0005:
                p.dot(x,y,3.8,SLATE)
            else:
                edge=y-a*45
                p.rect(x-13,min(y,edge),26,abs(y-edge),col)
                p.text(x,edge-13*math.copysign(1,a),f'{a:+.4f}'.replace('-','−'),16.4,'s',col,'center')
        for j,(x,n) in enumerate(zip((1102,1260,1434),totals[tag])):
            c=TEAL if j==2 else SLATE
            p.rect(x-67,y-28,134,56,blend(PAPER,c,.05+.16*n/360))
            p.text(x,y,n,28,'b',c,'center')
        label='Valid' if i==0 else 'Edited'
        p.text(900,y,label,18.3,'b',TEAL if not i else INK)
        if i<3:p.rule(900,y+62.5,1533,y+62.5,GRID,1.)
    p.rule(65,855,818,855,INK,1.4)
    p.rule(900,855,1533,855,INK,1.4)
    p.text(65,883,'Bars show signed change along the edge, in kip.',20,'s',INK)
    p.text(65,918,'For each edit the root sum of squared load changes equals 1 kip.',18.5,'r',MUTE,maxw=744)
    p.text(900,883,'The last pattern cancels work in all four cases.',20,'s',INK,maxw=628)
    p.text(900,918,'The local check recovers forces from corner translations.',18.5,'r',MUTE,maxw=632)
    p.foot('The edits deliberately preserve specific tests. They demonstrate blind spots. Their frequency in real projects is unknown.',
           'CONTROLLED    /    NO MODEL')
    p.save('mechanics')


def positions():
    sample=rows('beam_example')
    real=rows('application')
    trials=rows('inertia')
    if len(real)!=6 or len(trials)!=240 or len(sample)!=101:raise ValueError('missing load records')
    if [float(r['x_m']) for r in sample]!=[i/10 for i in range(101)]:raise ValueError('missing section')
    if any(max(float(r[q]) for q in ('support_error_kip','station_moment_error_kip_ft'))>1.e-6 for r in real):
        raise ValueError('verify the transfer of loads')
    peak={k:max(float(r[k]) for r in sample) for k in ('snapped','distributed','continuous')}
    if peak!=dict(snapped=75,distributed=55,continuous=63):raise ValueError('example peak')
    simple=[r for r in trials if r['edge']=='simple']
    hidden=sum(int(r['peak_away']) for r in simple)
    fixed=[r for r in trials if r['edge']!='simple']
    root=sum(int(r['peak_away']) for r in fixed)
    p=Plate(h=1100)
    p.header('I','Applying the loads','The right reactions can hide a missed peak',
             'An example with three stations explains two errors we tested separately on the seismic roof.')
    p.text(65,235,'A     /     EXAMPLE BEAM',20,'x',TEAL)
    p.text(833,235,'B     /     SEISMIC ROOF     ·     DEVELOPMENT TASK',20,'x',TEAL)
    p.rule(789,221,789,846)
    p.text(65,279,'20 kN at 3 m, plus 2 kN/m throughout',25,'b',INK)
    p.text(833,279,'Two steps, measured separately',25,'b',INK)
    p.text(65,320,'Bending moment, kN·m',19.5,'s',MUTE)
    X=lambda x:132+58.5*x
    Y=lambda v:698-4.33*v
    for v in [0,20,40,60,80]:
        p.rule(X(0),Y(v),X(10),Y(v),INK if v==0 else GRID,1.3 if v==0 else 1.)
        p.text(112,Y(v),str(v),18,'s',MUTE,'right')
    for s in [0,5,10]:
        p.rule(X(s),Y(80),X(s),Y(0),GRID,1.)
        p.text(X(s),Y(0)+26,str(s),19,'s',MUTE,'center')
    p.rule(X(3),Y(80),X(3),Y(0),SLATE,1.05,ls='--')
    p.text(X(3),Y(0)+26,'3',19,'b',INK,'center')
    p.text(X(10),Y(0)+54,'Distance along the beam, m',19,'s',MUTE,'right')
    for name,color,dash in [('snapped',RED,'--'),('distributed',BLUE,'-.'),('continuous',TEAL,'-')]:
        pts=[(X(float(r['x_m'])),Y(float(r[name]))) for r in sample]
        p.path(pts,color,4.2 if name=='continuous' else 3.2,dash=dash)
        x,y=min(pts,key=lambda v:v[1])
        p.dot(x,y,6.7,color,PAPER,2,z=8)
        offset={'continuous':(-4,-24),'snapped':(23,-13),'distributed':(5,28)}[name]
        p.text(x+offset[0],y+offset[1],f'{peak[name]:.0f}',22,'x',color,'center')
    for x,label,col,style in [(65,'Nearest node',RED,'--'),(298,'Shared load',BLUE,'-.'),(517,'Continuous',TEAL,'-')]:
        p.rule(x,805,x+45,805,col,3.8,ls=style)
        p.text(x+60,805,label,19.5,'s',INK)
    p.text(833,328,'1',22,'x',TEAL)
    p.text(866,328,'Moving equipment to the nearest node shifts the centre.',21,'r',INK,maxw=667)
    p.text(833,366,'2',22,'x',TEAL)
    p.text(866,366,'With positions fixed, grid readings can still miss a peak.',21,'r',INK,maxw=667)
    p.rule(832,413,1536,413,INK,1.5)
    p.text(833,446,'Stage and axis',19,'s',MUTE)
    p.text(1129,438,'1   Shift',19,'s',TEAL,'center')
    p.text(1129,468,'% of cell width',17,'s',MUTE,'center')
    p.text(1400,438,'2   Peak missed, %',19,'s',TEAL,'center')
    p.text(1320,468,'Shear',17,'s',MUTE,'center')
    p.text(1474,468,'Moment',17,'s',MUTE,'center')
    p.rule(833,487,1535,487,GRID,1.1)
    def percent(v):
        return '0' if v<1.e-8 else '<0.001' if v<.001 else f'{v:.3f}'
    for j,r in enumerate(real):
        y=516+51*j
        p.text(833,y,r['stage'].capitalize()+'   /   '+r['axis'],21,'s',INK,maxw=206)
        shift=100*float(r['centre_shift_cells'])
        for x,v in [(1129,shift),(1320,float(r['shear_shortfall_pct'])),(1474,float(r['moment_shortfall_pct']))]:
            p.text(x,y,percent(v),19,'m',TEAL if v>=1.e-8 else SLATE,'center')
        p.rule(833,y+25,1535,y+25,INK if j==5 else GRID,1.4 if j==5 else .9)
    p.text(833,830,'Peak missed = shortfall relative to continuous integration.',18.5,'s',MUTE,maxw=704)
    p.rule(65,866,1535,866,INK,1.3)
    p.text(65,900,'WHAT THE GRID MISSES',17.5,'x',TEAL)
    p.text(65,942,'Sharing the point load gives the correct reactions of 24 and 16 kN.',21.2,'r',INK,maxw=735)
    p.text(65,977,'The peak is 63 kN·m at 3 m. The three grid stations miss it.',21.2,'r',INK,maxw=735)
    p.text(833,900,'ADDITIONAL TEST    /    240 SYNTHETIC ROOFS',17.5,'x',TEAL)
    p.text(833,942,f'Moment peaked off grid for {hidden} of {len(simple)} simple spans',21.2,'r',INK)
    p.text(833,977,f'and {root} of {len(fixed)} cantilevers. Each case used a different layout.',21.2,'r',INK,maxw=699)
    p.foot('Panel B holds the structural assumptions fixed. The reported shortfalls describe forces before combinations or member sizing.',
           'SECTION CHECKS    /    NO MODEL')
    p.save('positions')


def checkpoints():
    """Two-point observation under simultaneous static and work constraints."""
    import edge_checks as ec
    info, rows_by_roof = ec.summarize(DATA)
    first = rows_by_roof['lower', 0]
    best = max(first, key=first.get)
    strip = ec.strip(ec.keyed(ec.table(DATA, 'strips'))['lower',0])
    rank, projector = ec.project(strip)
    if rank != 5:raise ValueError('review example')
    fixed = info['fixed_pair']
    p = Plate(h=1032)
    p.header('J','Structural checks','Which two forces should we check again?',
             'Seven loads on a roof edge can change while total force, moment and work in four load cases stay the same.')
    p.rule(711,219,711,803,GRID)
    p.text(65,235,'A     /     ONE SOLVED ROOF',20,'x',TEAL)
    p.text(65,281,'The hardest edit to see',33,'strong',INK,maxw=613)
    p.text(65,323,'Bars show signed changes in horizontal load, in kip.',22,'r',MUTE,maxw=614)
    p.text(65,355,'Colour marks the two forces we check again.',22,'r',MUTE,maxw=614)
    for name,y,pair,c in [('Ends',506,'AG',BLUE),('Chosen for this roof',731,best,TEAL)]:
        idx=[ec.NODES.index(n) for n in pair]
        g=first[pair]
        pr=np.array(projector)
        # Lift the shortest measured direction back to the constrained seven-vector.
        q=pr[:,idx]@np.linalg.eigh(pr[np.ix_(idx,idx)])[1][:,0]
        q/=np.linalg.norm(q)
        if q[np.argmax(abs(q))]<0:q=-q
        if abs(np.linalg.norm(q[idx])-g)>1e-10 or abs(q.sum())>1e-10 or np.max(abs(np.array(strip)@q))>1e-10:
            raise ValueError('plotted load change')
        p.text(65,y-102,name+'   ·   '+' + '.join(pair),24,'b',c,maxw=393)
        p.text(672,y-102,f'{100*g:.1f}% visible',24,'b',c,'right',maxw=196)
        p.rule(64,y,672,y,SLATE,1.3)
        for k,letter in enumerate(ec.NODES):
            x=96+91*k
            yy=y-63*q[k]
            chosen=k in idx
            p.rect(x-12,min(y,yy),24,abs(y-yy),c if chosen else '#83949A',z=3)
            p.dot(x,y,5 if chosen else 3,PAPER if chosen else MUTE,c if chosen else 'none',2.2)
            v=f'{q[k]:+.2f}'.replace('-','−')
            p.text(x,yy+(-17 if q[k]>0 else 17),v,18.3,'b' if chosen else 'r',c if chosen else MUTE,'center',maxw=83)
    for k,n in enumerate(ec.NODES):p.text(96+91*k,592,n,20,'b',INK,'center')
    p.rule(65,574,672,574,GRID)
    p.text(754,235,'B     /     240 NEW SYNTHETIC ROOFS',20,'x',TEAL)
    p.text(754,281,'Minimum visible share of an edit',33,'strong',INK,maxw=779)
    p.text(754,323,'Each dot is one roof. The line marks the median.',22,'r',MUTE,maxw=776)
    p.text(754,355,'Further right means even the hardest edit is easier to see.',22,'r',MUTE,maxw=776)
    def X(v):return 764+751*v/.8
    for j in range(5):
        val=j/5
        p.rule(X(val),424,X(val),754,GRID,1)
        p.text(X(val),782,f'{100*val:.0f}%',19.5,'r',MUTE,'center')
    series=[rows_by_roof['upper',i] for i in range(240)]
    for base,key,name,c,values in [
        (462,'ends','Read the ends  ·  A + G',BLUE,[v['AG'] for v in series]),
        (587,'fixed','Reuse one pair  ·  '+' + '.join(fixed),RED,[v[fixed] for v in series]),
        (712,'chosen','Choose for each roof',TEAL,[max(v.values()) for v in series])]:
        mid=median(values)
        if max(values)>=.8 or abs(mid-info['upper'][key]['median'])>1e-10:raise ValueError('axis or median')
        p.text(754,base-57,name,24,'b',c,maxw=550)
        p.text(1535,base-57,f'{100*mid:.1f}% median',24,'b',c,'right',maxw=222)
        # Stack equal-width bins symmetrically. Exact x coordinates are preserved.
        bins=defaultdict(list)
        for v in values:bins[round(X(v)/5)].append(v)
        tallest=max(map(len,bins.values()))
        gap=min(5.,68/max(tallest-1,1))
        for bucket in bins.values():
            for j,v in enumerate(sorted(bucket)):
                p.dot(X(v),base+(j-(len(bucket)-1)/2)*gap,min(2.15,.45*gap),c)
        p.rule(X(mid),base-40,X(mid),base+40,INK,2.7,z=6)
    p.rule(65,822,1535,822,INK,1.4)
    p.text(65,855,'WHAT THE PERCENTAGE MEANS',18,'x',TEAL)
    p.text(65,895,'Size is the square root of the sum of squared changes.',21.4,'r',INK,maxw=635)
    p.text(65,927,'Each edit has size 1 kip. Each pair faces its own worst edit.',21.4,'r',INK,maxw=635)
    p.text(754,855,'KEEP THE ORIGINAL PRECISION',18,'x',TEAL)
    lost=info['upper']['rounding']['0.001']['skipped']
    p.text(754,895,f'Rounding movement to 0.001 inch left {lost} of 240 roofs without',21.4,'r',INK,maxw=775)
    p.text(754,927,'enough independent information for the two-point guarantee.',21.4,'r',INK,maxw=775)
    p.foot('The fixed pair had the best median on 360 earlier roofs. Only seven specified loads can change. All movements stay fixed.',
           'CONTROLLED    /    NO MODEL')
    p.save('checkpoints')


def readings():
    """Compare two M readings of the same files, with Q as a separate reference."""
    published=[r for r in rows('public_issue') if r['shared']=='1']
    used=[r for r in published if r['grading']!='checks']
    if (len(used),len(published))!=(13,24):raise ValueError('release roster changed')
    if any(float(r['initial'])!=float(r['replay_M']) for r in published if r['grading']=='checks'):
        raise ValueError('check repeated automatic measurements')
    def shift(r):return float(r['replay_M'])-float(r['initial'])
    ordered=sorted(used,key=lambda r:(-shift(r),r['task']))
    avg=math.fsum(shift(r) for r in ordered)/len(ordered)
    absolute=math.fsum(abs(shift(r)) for r in ordered)/len(ordered)
    before,after=[math.fsum(float(r[k]) for r in published)/29 for k in ('initial','replay_M')]
    p=Plate(h=994)
    p.header('K','Repeated grades','A stable mean can hide unstable grades',
             'The same 13 deliveries went to Ministral twice. Each row shows a change in judgment with the files held fixed.')
    p.text(65,236,'TASK',18.5,'x',TEAL)
    x0=353
    def X(t):return x0+570*t
    for j in range(6):
        x=X(j/5)
        p.rule(x,259,x,781,GRID,1)
        p.text(x,236,f'{j/5:.1f}',19,'s',MUTE,'center')
    for x,label in [(1040,'FIRST'),(1158,'REPLAY'),(1321,'CHANGE'),(1535,'QWEN')]:
        p.text(x,236,label,18.5,'x',TEAL if label!='QWEN' else BLUE,'right')
    p.rule(1393,216,1393,781,GRID,1.3)
    for n,r in enumerate(ordered):
        y=279+n*40
        k=r['task']
        a,b,q=[float(r[col]) for col in ('initial','replay_M','replay_Q')]
        c=TEAL if b>a else RED if b<a else MUTE
        p.text(65,y,art.NAMES[k],21.5,'s',INK,maxw=264)
        p.rule(X(a),y,X(b),y,c,3.8,z=3)
        p.dot(X(a),y,8,PAPER,c,2.1,z=4)
        p.dot(X(b),y,6.6 if a!=b else 4.1,c,z=5)
        p.text(1040,y,f'{a:.3f}',20.5,'r',MUTE,'right')
        p.text(1158,y,f'{b:.3f}',20.5,'s',INK,'right')
        p.text(1321,y,f'{b-a:+.3f}'.replace('-','−') if a!=b else '0.000',21.5,'b',c,'right')
        p.text(1535,y,f'{q:.3f}',20.5,'s',BLUE,'right')
    p.rule(65,790,1535,790,INK,1.4)
    for x,label,open_ in [(75,'First M reading',True),(302,'Second M reading',False)]:
        p.dot(x,826,7.5,PAPER if open_ else INK,INK,2)
        p.text(x+18,826,label,20.5,'s',INK)
    p.text(650,826,f'Mean absolute shift  {absolute:.4f}',22,'b',INK)
    p.text(1078,826,f'Mean signed shift  {avg:+.4f}'.replace('-','−'),22,'b',INK)
    p.text(65,878,f'With 11 unchanged automatic grades and five missing tasks scored zero, the mean moved from {before:.4f} to {after:.4f}.',
           24,'s',INK,maxw=1460)
    p.foot('Qwen read each of these files once. Differences between readings include any change in the evaluation context.',
           'LOCAL    /    FIXED EXPORT')
    p.save('readings')


def mixing(selected=None):
    """Compare two balance equations on the original synthetic split-file attempt."""
    import json
    from fractions import Fraction as F
    import thermal_receipts as heat
    if selected is None:
        candidates=[r for r in heat.load(DATA) if
                    (r['actor'],r['controller'],r['family'],str(r['format']))==('M','candidate','mix','1')]
        if len(candidates)!=1 or candidates[0]['status']!='ready':raise ValueError('mixing record')
        selected=json.loads(candidates[0]['values'])
    job=heat.roster()['mix','1']
    src=heat.sources(job)
    checks=heat.evaluate(job,selected)
    if not (len(checks)==7 and heat.loss_pattern(job,checks)==7 and
            all(not h[2] and c[2] for h,c in checks.values())):raise ValueError('check balance signs')
    chosen='048'
    example=src[chosen]
    hot,cold=checks[chosen]
    mh,mc,th,tc,loss=[F(example[k]) for k in ('hot_L_s','cold_L_s','hot_C','cold_C','loss_kW')]
    actual=(heat.CP*(mh*th+mc*tc)-loss)/(heat.CP*(mh+mc))
    duty=heat.CP*mh*(th-actual)
    out=F(selected[chosen]['mixed_C'])
    issued=F(selected[chosen]['cooling_kW'])
    if abs(out-actual)<1 or abs(duty-issued)<100:raise ValueError('example changed')
    p=Plate(h=953)
    p.header('L','Energy balance','An exact sum still missed the heat loss',
             'The file and its summary agreed. All 14 values missed their targets. A second equation exposes the discrepancy.')
    p.text(65,234,'ONE MIXER    /    ROW '+chosen,20,'x',TEAL)
    p.text(735,234,'COLD SIDE    /    ALL SEVEN ROWS',20,'x',TEAL)
    p.rule(694,221,694,833,GRID,1.3)
    p.text(65,280,f'Hot    {float(mh):.0f} kg/s at {float(th):.0f} °C',24,'b',RED,maxw=238)
    p.text(65,521,f'Cold   {float(mc):.0f} kg/s at {float(tc):.0f} °C',24,'b',BLUE,maxw=238)
    p.path([(65,314),(211,314),(272,372)],RED,5)
    p.arrow(266,366,282,382,RED,4,19)
    p.path([(65,484),(211,484),(272,426)],BLUE,5)
    p.arrow(266,432,282,416,BLUE,4,19)
    p.dot(324,399,48,PAPER,INK,2.6)
    p.text(324,398,'MIX',21,'x',INK,'center')
    p.arrow(373,399,649,399,TEAL,4.4,23)
    p.text(407,331,'REPORTED OUTLET',17,'x',TEAL)
    p.text(405,367,f'{float(out):.4f} °C',33,'strong',INK)
    p.text(406,436,f'Balance gives {float(actual):.4f} °C',22,'s',MUTE,maxw=252)
    p.arrow(324,449,324,580,RED,2.8,19)
    p.text(342,570,f'{float(loss):,.0f} kW to the room',23,'b',RED)
    p.rule(65,605,650,605,INK,1.25)
    p.text(65,638,'HEAT GIVEN UP BY HOT WATER',18,'x',TEAL)
    p.text(65,688,f'The file reports {float(issued):,.1f} kW.',24.2,'s',INK)
    p.text(65,727,f'Hot side    Gap of {abs(float(hot[0])):.4f} kW, within tolerance.',22,'r',INK,maxw=585)
    p.text(65,765,f'Cold side   Gap of {float(cold[0]):,.4f} kW, limit {float(cold[1]):.4f} kW.',22,'b',RED,maxw=585)
    p.text(65,814,f'Both sides together give {float(duty):,.3f} kW.',23,'b',INK,maxw=585)
    p.text(735,278,'Absolute discrepancy divided by the rounding allowance',23.5,'s',INK,maxw=797)
    start=844
    step=83
    def X(t):
        if not 0.001<=t<=100000:raise ValueError('adjust log scale')
        return start+step*(math.log10(t)+3)
    p.rect(start,357,3*step,365,blend(PAPER,TEAL,.058))
    for j in range(-3,6):
        x=X(10**j)
        p.rule(x,357,x,722,TEAL if j==0 else GRID,1.85 if j==0 else 1.0)
        if j in (-3,-2,-1,0,1,2,3,4):
            t=format(10.**j,',g')
            if j>2:t=f'{10**j:,}'
            p.text(x,744,t,18.3,'b' if j==0 else 's',TEAL if j==0 else MUTE,'center')
    p.text(735,334,'ID',18,'x',MUTE)
    p.text(965,334,'WITHIN LIMIT',17.5,'x',TEAL,'center')
    p.text(1301,334,'EXCEEDS LIMIT',17.5,'x',RED,'center')
    for i,k in enumerate(sorted(checks)):
        y=386+51*i
        gap,allow,_=checks[k][1]
        l=F(src[k]['loss_kW'])
        original=abs(gap/allow)
        revised=abs((gap-l)/allow)
        x1,x2=X(revised),X(original)
        if k==chosen:p.rect(726,y-20,803,40,blend(PAPER,INK,.06),z=1)
        p.text(735,y,k,20,'m',INK if k==chosen else MUTE)
        p.rule(x1,y,x2,y,blend(MUTE,PAPER,.4),1.9,z=3)
        p.dot(x1,y,7.8,PAPER,TEAL,3,z=4)
        p.poly([(x2,y-9.3),(x2+9.3,y),(x2,y+9.3),(x2-9.3,y)],RED)
    p.dot(749,793,7.8,PAPER,TEAL,3)
    p.text(769,793,'Ignore room loss',22,'s',TEAL)
    p.poly([(1033,783.7),(1042.3,793),(1033,802.3),(1023.7,793)],RED)
    p.text(1054,793,'Include the specified loss',22,'s',RED)
    p.text(735,840,'Each error matches the stated heat loss within rounding.',23,'b',INK,maxw=790)
    p.foot('I supplied the equations after delivery. A matching residual suggests an omission, but cannot tell us what the model did.',
           'SYNTHETIC    /    MINISTRAL')
    p.save('mixing')


PLOTS={'procedure':process,'paired':grades,'reset':reset,'transfer':transfer,
       'efficiency':efficiency,'breakdown':breakdown,'stamps':stamps,'mechanics':mechanics,'positions':positions,
       'checkpoints':checkpoints,'readings':readings,'mixing':mixing}


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--figures',nargs='+',choices=list(PLOTS),default=list(PLOTS))
    parser.add_argument('--tables',type=Path,default=DATA)
    parser.add_argument('--out',type=Path,default=ROOT/'figures')
    args=parser.parse_args()
    DATA=args.tables
    art.OUT=args.out
    art.PROOF=args.out.parent/'previews'
    for k in args.figures:PLOTS[k]()
