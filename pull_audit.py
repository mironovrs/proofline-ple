"""Independent takeoff of cable pulls from issued polylines and structures.

The reviewer starts with the printed station geometry. Resolve each bend
by atan2 and use the amplifier on every upstream contribution to tension.
Spans are horizontal as in the catalog equations. This is not a grade
profile, arc-length correction or a substitute for a field pull plan.
"""
from dataclasses import dataclass, replace
import re
import math
from collections import Counter


@dataclass(frozen=True)
class Way:
    method:str
    diameter:float
    coordinates:tuple


@dataclass(frozen=True)
class Event:
    distance:float
    turn:float
    radius:float
    drag:float
    factor:float
    ratio:float
    fill_limit:float=40.

    @property
    def side(self):
        return .5*self.factor if 0<self.ratio<2.8 else (3*self.factor-2)/3


def force(events,feed,weight):
    """Expand accumulated friction as a sum of amplified straight-section drags."""
    if not (math.isfinite(feed) and math.isfinite(weight) and feed>=0 and weight>0):
        raise ValueError('bad unit weight or feed')
    terms=[(feed,0.)]
    log=0.
    turns=[]
    for e in events:
        if not (all(math.isfinite(v) for v in (e.drag,e.factor,e.ratio,e.distance,e.radius,e.turn)) and
                e.factor>=1 and e.drag>=0 and e.ratio>=0 and e.distance>=0 and e.turn>=0):
            raise ValueError('invalid pull data')
        if e.turn:
            if e.radius<=0 or e.distance or e.turn>math.pi:raise ValueError('invalid bend')
            log+=e.turn*e.drag*e.factor
            if log>100:raise ValueError('amplification out of range')
            turns.append((log,e.side/e.radius,len(terms)))
        else:
            terms.append((weight*e.distance*e.drag*e.factor,log))
    def total(t,n):
        return math.fsum(a*math.exp(t-b) for a,b in terms[:n])
    peak=max((s*total(t,n) for t,s,n in turns),default=0.)
    return total(log,len(terms)),peak


def manufacturing(text):
    """Only apply a common tolerance if both quantities have the same explicit allowance."""
    data=' '.join(text.lower().split())
    matches=re.findall(r'(?:weights? and (?:outside )?diameters?|(?:outside )?diameters? and weights?)'
                     r'[^.;]{0,135}?tolerances? (?:of )?(?:\+\s*/?\s*[-−]|±)\s*'
                     r'(\d+(?:\.\d+)?)\s*(?:percent\b|%)',data)
    if len(matches)==1:
        fraction=float(matches[0])/100
        if 0<fraction<1:return fraction
    return None


def rescale(events,d):
    """Vary the common outside diameter multiplier, keeping the duct and bends fixed."""
    trial=[]
    for event in events:
        if not event.ratio:
            trial.append(event)
            continue
        ratio=event.ratio/d
        if ratio<=2 or 2.8<=ratio<=3.2:raise ValueError('outside pulling formula domain')
        c=ratio-1
        factor=c/math.sqrt(c*c-1) if ratio<2.8 else 1+4/(3*c*c)
        trial.append(replace(event,ratio=ratio,factor=factor))
    return trial


def direction_test(events,lo,hi):
    """Bound forward minus reverse tension over a common diameter interval.

    Feed cancels between orientations. The remaining difference is proportional
    to positive weight. Each drag times the subsequent bend amplification is
    nondecreasing on a branch. Use opposing endpoints and subdivide as needed.
    """
    if events==events[::-1] or not any(e.turn for e in events):return 'tie'
    def diff(d):
        trial=rescale(events,d)
        return force(trial,0.,1.)[0],force(reversed(trial),0.,1.)[0]
    a,b=diff(lo),diff(hi)
    pending=[(lo,hi,a,b,0)]
    while pending:
        left,right,x,y,depth=pending.pop()
        guard=1.e-10*max(1.,y[0],y[1])
        if y[0]+guard<=x[1]:continue
        if x[0]>x[1]+guard or y[0]>y[1]+guard:return 'can reverse'
        if depth==5:return 'recheck'
        middle=(left+right)/2
        z=diff(middle)
        pending.extend([(left,middle,x,z,depth+1),(middle,right,z,y,depth+1)])
    return 'retained'


def envelope(events,feed,weight,eye,side,od_tol,weight_tol):
    """Check all common OD and total weight multipliers in the given rectangle.

    A diameter sweep can cross the entire jam band with both endpoints clear.
    Only evaluate the mechanical maximum if every section stays in one valid
    branch. On each branch the friction correction and the sidewall factor
    increase with OD. Feed, friction and all summands in force() are nonnegative.
    """
    if (not all(0<=v<1 for v in (od_tol,weight_tol)) or
        not all(math.isfinite(v) and v>0 for v in (eye,side)) or not events):
        raise ValueError('bad uncertainty limits')
    lo,hi=1-od_tol,1+od_tol
    flags=[]
    max_fill=0.
    jam_at=None
    for e in events:
        if not e.ratio:continue
        if not math.isfinite(e.ratio) or not math.isfinite(e.fill_limit) or min(e.ratio,e.fill_limit)<=0:
            raise ValueError('bad duct')
        low,high=e.ratio/hi,e.ratio/lo
        if low<=3.2+1.e-12 and high>=2.8-1.e-12:
            jam_at=max(lo,min(hi,e.ratio/3.))
        fill=300/low**2
        max_fill=max(max_fill,fill)
        if fill>e.fill_limit+1.e-10 or low<=2:flags.append('fill')
    if jam_at is not None:flags.append('jam')
    q=dict(fill=max_fill,jam_at=jam_at,od_tol=od_tol,weight_tol=weight_tol,
           direction='hold',tension=None,side=None)
    if not flags:
        t,s=force(rescale(events,hi),feed,weight*(1+weight_tol))
        q.update(tension=t,side=s,direction=direction_test(events,lo,hi))
        if t>eye:flags.append('eye')
        if s>side:flags.append('bearing')
    q['status']=', '.join(sorted(set(flags))) or 'within'
    return q


def drag_limit(events,feed,weight,eye,side,upper=2.):
    """Bracket the first limit under a common increase in all drag coefficients.

    All summands are nonnegative and monotone in that factor. Direction,
    weights, winding back-tension, fill and geometry stay fixed. Report the
    last feasible factor, which is only a lower bound if the search is capped.
    """
    def usage(scale):
        trial=[Event(e.distance,e.turn,e.radius,e.drag*scale,e.factor,e.ratio) for e in events]
        t,s=force(trial,feed,weight)
        return max(t/eye,s/side)
    if not math.isfinite(upper) or upper<=1. or min(eye,side)<=0:raise ValueError('bad friction study')
    if usage(1.)>1.:raise ValueError('baseline pull already exceeds capacity')
    if usage(upper)<=1.:return upper,None
    lo,hi=1.,upper
    for _ in range(32):
        mid=(lo+hi)/2
        if usage(mid)>1.:hi=mid
        else:lo=mid
    return lo,hi


def lengths(ways):
    lines=[]
    station=0.
    previous=None
    for part in ways:
        if len(part.coordinates)<2:raise ValueError('empty way')
        if previous is not None and math.dist(previous,part.coordinates[0])>2.e-5:raise ValueError('open route')
        for a,b in zip(part.coordinates,part.coordinates[1:]):
            if len(a)!=2 or len(b)!=2:raise ValueError('plan coordinates required')
            length=math.dist(a,b)
            if not math.isfinite(length) or length<=1.e-6:raise ValueError('short or invalid segment')
            lines.append((station,station+length,a,b,part))
            previous=b
            station+=length
    if not lines:raise ValueError('empty route')
    return lines


def position(lines,x,y):
    if not all(map(math.isfinite,(x,y))):raise ValueError('nonfinite structure point')
    near=[]
    for start,stop,(a,b),(c,d),_ in lines:
        length=stop-start
        along=((x-a)*(c-a)+(y-b)*(d-b))/length
        t=max(0.,min(length,along))
        dist=math.hypot(x-a-t*(c-a)/length,y-b-t*(d-b)/length)
        if dist<.00005:near.append(start+t)
    if not near or max(near)-min(near)>.0001:raise ValueError('structure outside route or ambiguous position')
    return min(near)


def section(p,part,wire):
    tag=part.method
    if tag.startswith('TRAY'):return p.drag['tray'],1.,0.
    if tag in ('JB','JS'):tag='RMC'
    bore=p.conduits[tag,part.diameter][1]
    ratio=bore/wire.od
    if ratio<=2 or 2.8<=ratio<=3.2:raise ValueError('invalid diameter or jamming')
    if 300/ratio**2>(30 if tag=='HDD' else 40)+1.e-7:raise ValueError('duct fill')
    c=ratio-1
    factor=c/math.sqrt(c*c-1) if ratio<2.8 else 1+4/(3*c*c)
    return p.drag[{'UE':'CE','EMT':'RMC'}.get(tag,tag)],factor,ratio,(30. if tag=='HDD' else 40.)


def events_for(p,lines,wire,lo,hi,inside,head,tail):
    spans=[(max(lo,a),min(b,hi),end[0]-start[0],end[1]-start[1],part)
              for a,b,start,end,part in lines if min(b,hi)-max(lo,a)>1.e-5]
    if not spans or len(spans)>1200:raise ValueError('bad number of pull spans')
    events=[]
    lengths=[]
    tangents=[]
    for j,(a,b,u,v,part) in enumerate(spans):
        if part.method=='OH':raise ValueError('unbroken aerial crossing on underground pull')
        pipe=section(p,part,wire)
        if not j and head:events.append(Event(0.,math.pi/2,p.site.vertical/12,*pipe))
        events.append(Event(b-a,0.,0.,*pipe))
        if j==len(spans)-1:
            if tail:events.append(Event(0.,math.pi/2,p.site.vertical/12,*pipe))
            continue
        _,_,x,y,_=spans[j+1]
        q=math.atan2(abs(u*y-v*x),u*x+v*y)
        if q<1.e-5:continue
        r=(p.site.tray if part.method.startswith('TRAY') else p.site.rigid)/12 if inside else p.site.sweep
        if q>math.pi/2+.001:raise ValueError('turn over ninety degrees')
        events.append(Event(0.,q,r,*pipe))
        lengths.append(b)
        tangents.append(r*math.tan(q/2))
    bounds=[lo]+lengths+[hi]
    cuts=[0.]+tangents+[0.]
    if any(b-a<r+s-.001 for a,b,r,s in zip(bounds,bounds[1:],cuts,cuts[1:])):
        raise ValueError('insufficient tangent allowance')
    if inside and math.fsum(e.turn for e in events)>math.radians(p.site.turn_total+.002):
        raise ValueError('excessive accumulated turn')
    if any(e.turn and e.radius<wire.min_radius for e in events):raise ValueError('cable bending radius')
    return events


def review(p,job,wire,ways,structures,pulls):
    lines=lengths(ways)
    points={'START':(0.,True),'END':(lines[-1][1],True)}
    named=set(points)
    for key,kind,x,y in structures:
        if not key or key in named:raise ValueError('duplicate structure')
        named.add(key)
        station=position(lines,x,y)
        if kind=='POLE':continue
        if kind not in ('RISER_POLE','MH','PULLBOX'):raise ValueError('unsupported pull station')
        points[key]=(station,kind=='RISER_POLE')
    ids=sorted(points,key=lambda k:points[k][0])
    pairs={}
    for i,j in zip(ids,ids[1:]):
        lo,hi=points[i][0],points[j][0]
        if hi-lo<1.e-5:raise ValueError('coincident structures')
        held=math.fsum(max(0.,min(b,hi)-max(a,lo)) for a,b,_,_,part in lines if part.method=='OH')
        if held>.00005:
            if abs(hi-lo-held)>.0001 or not (points[i][1] and points[j][1]):
                raise ValueError('missing pole transition')
            continue
        pairs[frozenset((i,j))]=(i,j)
    remaining=Counter(q[0] for q in pulls)
    if any(n!=1 or not key for key,n in remaining.items()):raise ValueError('duplicate pull ID')
    receipts=[]
    limit=min(p.eyelimit,2*p.factor*wire.mils)
    tol=manufacturing(getattr(p,'sheet',''))
    for serial,x,y,L,T,S,J,F in pulls:
        pair=pairs.pop(frozenset([x,y]),None)
        if not pair:raise ValueError('pull skips or repeats a section')
        i,j=pair
        lo,head=points[i]
        hi,tail=points[j]
        events=events_for(p,lines,wire,lo,hi,job.building,head,tail)
        if x!=i:events.reverse()
        tension,side=force(events,p.feed,3*wire.weight)
        reverse,_=force(reversed(events),p.feed,3*wire.weight)
        jam=min(e.ratio for e in events)
        fill=300/jam**2 if jam else 0.
        if (tension>reverse+.025 or tension>limit+.025 or side>p.side+.025 or
              (not job.building and hi-lo>600.001)):
            raise ValueError('pull load, distance or direction')
        for a,b,tol in [(L,hi-lo,.001),(T,tension,.025),(S,side,.025),(J,jam,1.e-5),(F,fill,1.e-4)]:
            if not math.isfinite(float(a)) or abs(a-b)>tol:raise ValueError('printed pull differs '+str(serial))
        factor,upper=drag_limit(events,p.feed,3*wire.weight,limit,p.side)
        receipts.append(dict(id=serial,tension_lb=tension,other_lb=reverse,side_lb_ft=side,
                            use=max(tension/limit,side/p.side),bends=sum(e.turn>0 for e in events),
                            friction_safe=factor,friction_hi=upper,
                            allowance=(envelope(events,p.feed,3*wire.weight,limit,p.side,tol,tol)
                                       if tol is not None else None)))
    if pairs or not receipts:raise ValueError('missing non-aerial pull')
    return receipts


def recheck(p,tables):
    out=[]
    for job in p.jobs.values():
        def rows(tab):return [r for r in tables[tab][1:] if r[0]==job.id]
        choices=rows('Items')
        if len(choices)!=1:raise ValueError('circuit row')
        wire=p.catalog[str(choices[0][2])]
        ways=[]
        for i,row in enumerate(rows('Segments'),1):
            if row[1]!=i:raise ValueError('unordered segment')
            ways.append(Way(row[2],row[7],tuple(tuple(map(float,x.split(','))) for x in row[3].split(';'))))
        out+=review(p,job,wire,ways,[r[1:5] for r in rows('Structures')],[r[1:9] for r in rows('Pulls')])
    if len(out)!=len(tables['Pulls'])-1:raise ValueError('unplaced pull')
    return out
