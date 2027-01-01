"""Conveyance screening and explicit comparison of capital costs."""
from types import SimpleNamespace
import itertools
import math
from shapely.geometry import LineString,Point
from corridor import terminals,candidates,geometry,reduce_line
import cable_pull as cp
from mv_takeoff import price
from tariffs import roll,bond


def alternatives(job):
    return ('RMC','EMT','TRAY-EN','TRAY-LD') if job.building else ('CEDB','UEDB','DBC','HDD','OH')


def evaluate(p,job,kind,path,segments,n,w,plans,clause,ok=True,acsr=None):
    nodes,states=plans
    rating=cp.rating(p,job,segments,w,n) if ok else 0
    d=SimpleNamespace(kind=kind,job=job,path=path,segments=segments,n=n,w=w,acsr=acsr,nodes=nodes,
                     pulls=states,clause=clause,ok=ok,amps=rating)
    return price(p,d)


def check(p,job,path,kind):
    """Bounded catalogue search, subject to material/thermal and then installation constraints."""
    for n in range(1,5):
        for diameter in ([5] if job.building else [d for d in (5,6) if d>=p.site.duct_min]):
            try:
                segments=geometry(p,path,n,diameter,kind)
                if not job.building:
                    # No bend part way through a jack or a bore, no shared works.
                    if any(len(s.path.coords)>2 and s.tag in ('HDD','JS','JB') for s in segments):continue
                    weights={s.tag:sum(z.path.length for z in segments if s.tag==z.tag) for s in segments}
                    if weights.get('CE',0)<max(weights.values()):continue
                for w in sorted(p.catalog.values(),key=lambda wire:p.material['CBL-'+wire.name][1]):
                    if not cp.eligible(p,job,segments,w,n):continue
                    plans=cp.pulls(p,job,path,segments,w,pad_end=job.dst.startswith('TX'))
                    if plans is None:continue
                    clause=('IEDS 5.1-5.3, UFGS 26 20 00 3.1.6.7' if job.building else
                            'IEDS 4.2-4.8, UFC 3-550-01 3-11.2.1')
                    yield evaluate(p,job,kind,path,segments,n,w,plans,clause)
                    break
            except (KeyError,StopIteration,ValueError):
                continue


def viable_pole(p,pt):
    return (p.limit.covers(pt) and not p.no_air.intersects(pt) and p.build.distance(pt)>=p.site.pole_build and
        p.pavement.distance(pt)>=p.site.pole_setback and not p.rail.intersects(pt) and p.buffer.distance(pt)>1 and
        p.rootzones.distance(pt)>2 and all(u.distance(pt)>p.site.along+1 for u,od,top in p.utilities.values()))


def angles(p,pt,other):
    """Permitted riser candidates within a single short equipment pull."""
    if p.no_air.contains(pt) and p.no_air.boundary.distance(pt)>200:return []
    candidates=[]
    bearing=math.atan2(other.y-pt.y,other.x-pt.x)
    for r in (40,70,105,145,180,195,199):
        for i in range(-12,13):
            theta=bearing+i*math.pi/12
            pole=Point(pt.x+r*math.cos(theta),pt.y+r*math.sin(theta))
            if not viable_pole(p,pole):continue
            stub=LineString([pt,pole])
            if p.build.buffer(-.01).intersects(stub) or p.rootzones.distance(stub)<2.5:continue
            if any(stub.intersects(road) for road in p.roads) or p.buffer.intersects(stub):continue
            if p.rail.intersects(stub):continue
            candidates.append((r+.5*pole.distance(other),pole))
    return [q for _,q in sorted(candidates,key=lambda v:v[0])[:10]]


def pole_line(p,job,acsr,air,forced=False):
    for add in range(6):
        intervals=math.ceil(air.length/p.spans[acsr])+add
        joints=[air.interpolate(i/intervals,normalized=True) for i in range(intervals+1)]
        if forced or all(viable_pole(p,q) for q in joints):break
    else:return
    poles=[]
    for i,pt in enumerate(joints):
        riser=i in (0,intervals)
        poles.append(SimpleNamespace(name=f'{job.id}-P{i+1}',kind='RISER_POLE' if riser else 'POLE',
               x=pt.x,y=pt.y,guys=int(riser),dead=riser,height=p.site.pole,protect='none',wet=False))
    for j,(a,b) in enumerate(zip(joints,joints[1:])):
        if LineString([a,b]).intersects(p.pavement):poles[j].height=poles[j+1].height=p.site.pole_road
    return poles


def bundle(p,job,acsr,r1,r2,a,b,prior,forced=False):
    air=LineString([r1,r2])
    if not forced and air.intersects(p.no_air):return
    east=LineString([a,r1])
    west=LineString([r2,b])
    path=reduce_line([a.coords[0],r1.coords[0],r2.coords[0],b.coords[0]])
    if not forced:
        if not path.is_simple or air.length<east.length+west.length: return
        if p.build.intersects(air) or p.limit.covers(path) is False:return
        if any(job.bus and o.bus and job.bus!=o.bus and min(east.distance(z),west.distance(z))<p.site.separate+.05
               for o,z in prior):return
    poles=pole_line(p,job,acsr,air,forced)
    if not poles:return
    span=SimpleNamespace(tag='OH',path=air,cover=None,rows=None,cols=None,diameter=None,
                         spares=None,reinforce=False,soil=None,protect='none',wet=False,a=0,b=air.length)
    for n in range(1,4):
        for dia in (5,6):
            if dia<p.site.duct_min:continue
            heads=geometry(p,east,n,dia)
            tails=geometry(p,west,n,dia)
            ss=heads+[span]+tails
            for w in p.catalog.values():
                if not forced and not cp.eligible(p,job,ss,w,n):continue
                if forced and n*cp.rating(p,job,ss,w,n)<job.load and w!=list(p.catalog.values())[-1]:continue
                left=cp.pulls(p,job,east,heads,w,('START',poles[0].name),pad_end=True)
                right=cp.pulls(p,job,west,tails,w,(poles[-1].name,'END'),pad_start=True,pad_end=True)
                if forced:left=right=([],[])
                if not left or not right:continue
                nodes=left[0]+poles+right[0]
                result=evaluate(p,job,'OH',path,ss,n,w,(nodes,left[1]+right[1]),
                      'IEDS 4.1 and 4.9, UFC 3-550-01 3-10'+
                      ('. No prevailing compliant aerial alignment at this duty in surveyed corridor.' if forced else ''),
                      not forced,acsr)
                return result


def aerial(p,job,base,prior):
    a=Point(base.path.coords[0])
    b=Point(base.path.coords[-1])
    conductor=next((k for k,(rating,strength) in p.acsr.items() if rating>=job.load),None)
    choices=[]
    if conductor is not None:
        for x,y in itertools.product(angles(p,a,b),angles(p,b,a)):
            try:
                result=bundle(p,job,conductor,x,y,a,b,prior)
                if result:choices.append(result)
            except (ValueError,KeyError,StopIteration):continue
            if len(choices)>=10:break
    if choices:return min(choices,key=lambda q:q.direct)
    straight=LineString([a,b])
    ends=min(100,straight.length*.16)
    return bundle(p,job,conductor or max(p.acsr,key=lambda k:p.acsr[k][0]),straight.interpolate(ends),
                  straight.interpolate(-ends),a,b,prior,forced=True)


def options(p,job,prior,tries=9):
    paths=candidates(p,job,prior)
    if job.building:
        paths.sort(key=lambda r:(sum(abs(b[0]-a[0])*abs(b[1]-a[1])>1.e-6
                                      for a,b in zip(r.coords,r.coords[1:])),r.length))
    choices=[]
    for i,path in enumerate(paths):
        alternatives_here=list(check(p,job,path,'RMC' if job.building else 'CEDB'))
        choices.extend(alternatives_here)
        if i+1>=tries and choices:break
    if not choices:raise ValueError('no eligible base path for '+job.id)
    base=min(choices,key=lambda q:q.direct)
    base.count=len(choices)
    rows=[base]
    if job.building:
        exclusions={'EMT':'UFGS 26 20 00 3.1.6.7, MV requires rigid or intermediate metal conduit.',
             'TRAY-EN':f'IEDS 5.1, A-501 and E-101, discontinuous clear space for tray plus {p.site.tray_access:g} in access.',
             'TRAY-LD':'UFC 3-520-01 Table 3-1, exposed ladder fails the enclosure provision.'}
    else:
        exclusions={'UEDB':'IEDS 4.2, UFC 3-550-01 3-11.2.1, concrete encasement required.',
                    'DBC':'IEDS 4.2 prohibits direct burial on the primary system.',
                    'HDD':'IEDS 4.3, UFC 3-550-01 3-11.4.1 limit bores to local crossings.'}
    for kind,rule in exclusions.items():
        if kind=='TRAY-EN':
            trial=[d for path in paths if p.available.covers(path) for d in check(p,job,path,kind)]
            if trial:
                rows.append(min(trial,key=lambda d:d.direct))
                continue
        diameter=4 if kind=='EMT' else (6 if kind=='HDD' else base.segments[0].diameter)
        segs=geometry(p,base.path,base.n,diameter,kind)
        d=evaluate(p,job,kind,base.path,segs,base.n,base.w,(base.nodes,[]),rule,False)
        rows.append(d)
    if not job.building:rows.append(aerial(p,job,base,prior))
    selected=min((d for d in rows if d.ok),key=lambda d:d.direct)
    for d in rows:d.chosen=d==selected
    selected.count=len(choices)
    prior.append((job,selected.path))
    return rows


def book_costs(p,results):
    principal=sum(sum(roll(p.mark,d.direct)[:4]) for group in results for d in group if d.chosen)
    p.mark['bond_rate_pct']=bond(p,principal)
    for group in results:
        for d in group:d.ledger=roll(p.mark,d.direct)
    return principal
