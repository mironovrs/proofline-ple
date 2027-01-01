"""Load state along a mixed medium-voltage route and least-pull segmentation."""
from dataclasses import dataclass
from types import SimpleNamespace
import re
import math
import bisect
import numpy as np
from shapely.geometry import LineString,Point
from corridor import angle,stations,terrain
from recordset import plain,numeric,number,lookup


def tables(p):
    data=plain(p.sheet)
    dimensions=re.findall(r'([\d/]+) (?:AWG|kcmil) [\d.]+ ([\d,]+) ([\d.]+) ([\d.]+) ([\d.]+)',data.split('4. Installation')[0])
    fault={s:list(map(float,[a,b,c,d])) for s,a,b,c,d in re.findall(
        r'([\d/]+) (?:AWG|kcmil) ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+)',data.split('4.10 Conductor')[-1])}
    p.catalog={s:SimpleNamespace(name=s,mils=number(mils),od=float(od),weight=float(w),min_radius=float(r)/12,
                                fault=fault[s]) for s,mils,od,w,r in dimensions if s in fault}
    p.times=list(map(float,re.findall(r'([\d.]+) s ',data.split('4.10 Conductor')[-1].split('1/0 AWG')[0])))
    p.drag={'CE':numeric(r'PVC conduit \(.{1,43}?\) ([\d.]+)',data),'HDD':numeric(r'HDPE conduit \(.+?\) ([\d.]+)',data),
           'RMC':numeric(r'steel conduit / EMT ([\d.]+)',data),'tray':numeric(r'tray with rollers ([\d.]+)',data)}
    p.feed=numeric(r'feed-in tension of (\d+) lb',data)
    p.reel=numeric(r'reel is ([\d,]+) ft',data)
    approved=plain(p.rec.text('^SUB-33'))
    p.side=numeric(r'Maximum sidewall bearing pressure: ([\d,]+) lb',approved)
    p.eyelimit=numeric(r'not to exceed ([\d,]+) lb',approved)
    p.factor=numeric(r'unchanged: ([\d.]+) lb per circular mil',approved)
    guide=numeric(r'\(SWBP\) at any bend is ([\d,]+) lb',data)
    if guide!=p.side:
        p.findings.append((p.rec.one('^TD-.*pdf').name,'4.2 sidewall bearing',
            f'Catalog {guide:g} lb/ft exceeds the approved {p.side:g} lb/ft.',
            'Use the approved submittal limit on sweeps and riser elbows.'))
    p.ratings={tab:{tuple([str(r[0]),*r[1:-1]]):r[-1] for r in p.tables[tab][4:]}
               for tab in ('Ductbank','Single_Conduit_in_Earth','Direct_Burial','Air')}
    for k in ('Depth_Correction_Ductbank','Earth_Ambient_Correction'):
        q=p.tables[k]
        header=[int(lookup(r'_(\d+)_',name)) for name in q[3][1:]]
        p.ratings[k]={str(r[0]):list(zip(header,r[1:])) for r in q[4:]}
    p.rho_values=sorted({r[2] for r in p.tables['Ductbank'][4:]})
    p.depths=sorted({r[2] for r in p.tables['Single_Conduit_in_Earth'][4:]})
    p.counts=sorted({r[1] for r in p.tables['Ductbank'][4:]})
    p.ambient=numeric(r'earth ambient temperature is (\d+)',p.standard)
    p.outside=numeric(r'ACSR tables at (\d+) C',p.standard)
    p.acsr={str(r[0]):(r[5],r[3]) for r in p.tables['ACSR'][4:]}
    p.spans={k:int(d) for k,d in re.findall(r'([\d./]+) ACSR (\d+) ft',p.standard)}
    return p


def ceiling(x,options):
    return next(z for z in options if z>=x)


def rating(p,c,segments,wire,n):
    k=wire.name
    bores=sum(s.path.length for s in segments if s.tag in ('HDD','JB','JS'))
    underground=sum(s.path.length for s in segments if s.tag not in ('OH','RMC','EMT','TRAY-EN','TRAY-LD'))
    fraction=bores/underground if underground else 0.
    ratings=[]
    ambient=next(rate for v,rate in p.ratings['Earth_Ambient_Correction'][k] if v>=p.ambient)
    for s in segments:
        if s.tag=='OH':continue
        if s.tag in ('RMC','EMT','TRAY-EN','TRAY-LD'):
            unit='covered tray' if s.tag.startswith('TRAY') else 'conduit in air'
            ratings.append(p.ratings['Air'][k,unit,p.outside])
            continue
        rho=ceiling(s.rho,p.rho_values)
        if s.tag in ('HDD','JB','JS','UE'):
            if s.tag!='UE' and fraction<=p.site.omit_pct/100:continue
            val=p.ratings['Single_Conduit_in_Earth'][k,rho,ceiling(s.cover,p.depths),c.lf,20]
        elif s.tag=='DB':val=p.ratings['Direct_Burial'][k,rho,c.lf,30,20]
        else:
            count=ceiling(n,p.counts)
            val=p.ratings['Ductbank'][k,count,rho,c.lf,30,20]
            val*=next(rate for d,rate in p.ratings['Depth_Correction_Ductbank'][k] if d>=s.cover)
        ratings.append(val*ambient)
    return min(ratings)


def cable_limit(p,w):
    return min(p.eyelimit,2*p.factor*w.mils)


def pipe(p,s,wire):
    lookup={'JB':'RMC','JS':'RMC','DB':'CE'}
    t=lookup.get(s.tag,s.tag)
    if t.startswith('TRAY'):return (0.,0.,1.,p.drag['tray'])
    if t=='OH':return (0.,0.,1.,0.)
    inside=p.conduits[t,s.diameter][1]
    jam=inside/wire.od
    fill=300/jam**2
    wc=1/math.sqrt(1-1/(jam-1)**2) if 2<jam<2.8 else 1+4/(3*(jam-1)**2)
    return jam,fill,wc,p.drag[{'UE':'CE','EMT':'RMC'}.get(t,t)]


def eligible(p,c,segments,wire,n):
    if wire.fault[bisect.bisect_left(p.times,c.clear)]<c.fault:return False
    if n*rating(p,c,segments,wire,n)<c.load:return False
    for s in segments:
        if s.tag in ('DB','OH'):continue
        jam,fill,_,_=pipe(p,s,wire)
        if 2.8<=jam<=3.2 or fill>(30 if s.tag=='HDD' else 40):return False
    return True


def tension(p,events,w,backward):
    tension=p.feed
    side=0.
    for length,turn,radius,jam,fill,wc,f in (reversed(events) if backward else events):
        if turn:
            tension*=math.exp(turn*f*wc)
            factor=wc/2 if 0<jam<2.8 else (3*wc-2)/3
            side=max(side,tension/radius*factor)
        else:
            tension+=wc*f*length*3*w.weight
    return tension,side


def pull_state(p,profile,w,start,end,head,tail):
    sections,turns,height,arc=profile
    events=[]
    a,b=start,end
    if head:events.append((0,math.pi/2,p.site.vertical/12,*sections[0][2]))
    for x,y,pipe_data in sections:
        if x>=end or y<=start:continue
        prev=max(start,x)
        for z,turn in turns:
            if z<=max(start,x)+1.e-6 or z>end-1.e-6 or z>y:continue
            events.extend([(z-prev,0,0,*pipe_data),(0,turn,arc,*pipe_data)])
            prev=z
        events.append((min(end,y)-prev,0,0,*pipe_data))
    if tail:events.append((0,math.pi/2,p.site.vertical/12,*sections[-1][2]))
    main=min(tension(p,events,w,backward)+(backward,) for backward in (False,True))
    load,side,backward=main
    bending=sum(x[1] for x in events)
    jam,fill=min(((event[3],event[4]) for event in events),key=lambda q:q[0])
    return SimpleNamespace(start=a,end=b,reverse=backward,length=b-a,tension=load,side=side,
                           jam=jam,fill=fill,bending=bending,
                           radius=min((event[2] for event in events if event[1]),default=math.inf))


def pulls(p,c,path,segments,w,ids=('START','END'),pad_start=False,pad_end=False,spacing=15):
    """Shortest path over candidate structure stations. Evaluate both pulling directions per edge."""
    s=stations(path)
    pts=list(path.coords)
    turns=[(s[j],angle(*pts[j-1:j+2])) for j in range(1,len(pts)-1)]
    arc=(p.site.tray if segments[0].tag.startswith('TRAY') else p.site.rigid)/12 if c.building else p.site.sweep
    profile=([(q.a,q.b,pipe(p,q,w)) for q in segments],turns,p.site.rise if c.building else p.site.pit,arc)
    cap=cable_limit(p,w)
    def valid(q):
        return (q.side<=p.side and q.tension<=cap and q.radius>=w.min_radius and
                (not c.building or q.bending<=math.radians(p.site.turn_total+1.e-6)))
    span=path.length
    if (c.building or span<=(200 if pad_start or pad_end else 600)):
        q=pull_state(p,profile,w,0,span,True,True)
        if valid(q):
            q.ids=ids[::-1] if q.reverse else ids
            return [],[q]
    grid=set(np.arange(spacing,span-spacing+1,spacing).tolist())
    grid.update(z for z,_ in turns)
    all_stations=[0.]
    for pos in sorted(grid):
        x=path.interpolate(pos)
        if any(0.01<abs(pos-z)<arc*math.tan(theta/2)+3 for z,theta in turns):continue
        if not c.building:
            if p.fuel.distance(x)<200 or p.pavement.distance(x)<50 or p.rail.distance(x)<10:continue
            if p.buffer.distance(x)<9 or p.rootzones.distance(x)<8 or p.build.distance(x)<9:continue
            if any(axis.distance(x)<p.site.along+4.5 for axis,_,_ in p.utilities.values()):continue
            if any(q.tag in ('JB','JS','HDD') and q.a-7<pos<q.b+7 for q in segments):continue
        all_stations.append(pos)
    all_stations.append(span)
    valid_paths={0.:(0.,[],[])}
    for j,end in enumerate(all_stations[1:],1):
        for start in reversed(all_stations[:j]):
            if start not in valid_paths:continue
            if end-start>600 and not c.building:break
            if end-start<min(18,span/4):continue
            if (start==0 and pad_start or end==span and pad_end) and end-start>200:continue
            q=pull_state(p,profile,w,start,end,start==0,end==span)
            if not valid(q):continue
            cost,nodes,cur=valid_paths[start]
            cost+=1+.02*((q.tension/cap)**2+(q.side/p.side)**2)+.01*(q.length/600)**2
            if end not in valid_paths or cost<valid_paths[end][0]:
                valid_paths[end]=(cost,nodes+([end] if end!=span else []),cur+[q])
    if span not in valid_paths:return None
    _,nodes,states=valid_paths[span]
    structures=[]
    kind='PULLBOX' if c.building else 'MH'
    for i,station in enumerate(nodes,1):
        pt=path.interpolate(station)
        if c.building:protect,wet='none',False
        else:soil,protect,wet,rho=terrain(p,LineString([pt.coords[0],(pt.x+.001,pt.y)]),p.site.pit)
        structures.append(SimpleNamespace(name=f'{c.id}-{kind}{ids[0][:1]}{i}',kind=kind,
             x=pt.x,y=pt.y,protect=protect,wet=wet,guys=0,dead=False,height=None))
    names=[ids[0]]+[s.name for s in structures]+[ids[-1]]
    for i,q in enumerate(states):
        q.ids=(names[i],names[i+1])[::(-1 if q.reverse else 1)]
    return structures,states
