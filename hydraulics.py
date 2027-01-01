"""Incompressible flow calculations in ft, s, US gal. Resistance is dimensionless."""
from dataclasses import dataclass
from itertools import combinations
import math

GALLONS=12**3/231
G=32.174


def friction(reynolds,relative):
    if not (reynolds>0 and 0<=relative<.2):raise ValueError('invalid flow')
    if reynolds<2000:return 64/reynolds
    # Fixed point in 1/sqrt(f). Verify the implicit residual.
    x=6.
    for _ in range(60):
        rhs=-2*math.log10(relative/3.7+2.51*x/reynolds)
        if abs(x-rhs)<1e-10:return 1/(rhs*rhs)
        x=rhs
    raise ValueError('Colebrook iteration did not converge')


@dataclass(frozen=True)
class Pipe:
    tag:str
    inches:float
    length:float
    legs:int
    equivalent:float
    roughness:float

    @property
    def area(self):return self.legs*math.pi*(self.inches/24)**2

    @property
    def volume(self):return self.area*self.length*GALLONS

    def evaluate(self,gpm,nu):
        velocity=gpm/(60*GALLONS*self.area)
        diameter=self.inches/12
        re=velocity*diameter/nu
        f=friction(re,self.roughness/diameter)
        return velocity,re,f*(self.length/diameter+self.equivalent)*velocity**2/(2*G)


@dataclass(frozen=True)
class Pump:
    unit:str
    curve:tuple
    hose:Pipe
    kw:float
    rent:float
    available:float=0.

    def pressure(self,q):
        for (x,a),(y,b) in zip(self.curve,self.curve[1:]):
            if x<=q<=y and y>x:return a+(b-a)*(q-x)/(y-x)
        return -math.inf


def validate(pipes,skids,losses,static,nu,speed,screen,kw,usable,scale):
    if (not pipes or not skids or len({p.unit for p in skids})!=len(skids) or
        not all(math.isfinite(x) for x in (nu,speed,*screen,static,kw,usable)) or
        not (0<usable<=1 and nu>0 and speed>0 and screen[0]>=0 and screen[1]>0 and kw>0 and static>=0) or
        type(scale)!=int or not 1<=scale<=1_000_000):
        raise ValueError('invalid hydraulic duty')
    for dp,rated,limit in losses:
        if not (0<=dp<math.inf and 0<rated<math.inf and 0<=limit<math.inf):
            raise ValueError('invalid component losses')
    for p in [*pipes,*(u.hose for u in skids)]:
        if not (0<p.inches<math.inf and 0<=p.length<math.inf and 0<=p.equivalent<math.inf and
                0<=p.roughness<.2*p.inches/12 and p.legs>=1 and int(p.legs)==p.legs):
            raise ValueError('invalid pipe data')
    for p in skids:
        if (len(p.curve)<2 or any(not (0<=q<math.inf and 0<=h<math.inf) for q,h in p.curve)
            or any(y<=x or b>a for (x,a),(y,b) in zip(p.curve,p.curve[1:]))
            or not 0<=p.kw<math.inf or p.hose.legs!=1):
            raise ValueError('need monotone pump curve')


def window(pipes,pumps,losses,static,nu,speed,screen,usable,scale=100000,all_banks=False):
    """First and last feasible integer ticks for a validated, fixed fleet.

    Darcy head grows with q. On the turbulent branch, with y=q sqrt(f),
    q=-2 y log10(A+B/y), increasing for y>0 in the physical domain.
    On the laminar branch head is linear. Switching from 64/Re at 2000 to
    Colebrook increases head. Flat supplier segments are harmless. Each
    upper constraint therefore changes truth value at most once.
    """
    governing=max(pipes,key=lambda p:p.area)
    n=len(pumps)
    serial=[p for p in pipes if all_banks or p.legs==1]
    min_pump=max(p.curve[0][0] for p in pumps)
    max_pump=min(p.curve[-1][0] for p in pumps)
    def turns_on(k):
        q=k/scale
        return q/n>=min_pump and q/(60*GALLONS*governing.area)>=speed
    def point(k):
        q=k/scale
        share=q/n
        if not min_pump<=share<=max_pump:return None,'curve'
        drops=[dp*(q/rated)**2 for dp,rated,_ in losses]
        for i,(drop,(_,_,cap)) in enumerate(zip(drops,losses)):
            if drop>cap:return None,'component '+str(i+1)
        common=static+sum(p.evaluate(q,nu)[2] for p in serial)
        common+=sum(drops)+screen[0]*(share/screen[1])**2
        branches=[(common+p.hose.evaluate(share,nu)[2],p.pressure(share),p.unit) for p in pumps]
        need,have,name=min(branches,key=lambda r:usable*r[1]-r[0])
        if need>usable*have:return None,'head '+name
        for _,power,key in branches:
            if power<=0:return None,'head '+key
        v,re,_=governing.evaluate(q,nu)
        fraction=min(1-a/b for a,b,_ in branches if b>0)
        return dict(flow=q,segment=governing.tag,diameter=governing.inches,velocity=v,reynolds=re,
                    required=need,available=have,branch=name,min_fraction=fraction,
                    power=sum(p.kw for p in pumps),per_day=sum(p.rent for p in pumps),
                    units=tuple(p.unit for p in pumps),earliest=max(p.available for p in pumps)),None
    # Start with an exclusive upper sentinel even at a non-integral curve endpoint.
    end=math.ceil(max_pump*n*scale)+1
    if end>10**14:raise ValueError('flow resolution too fine')
    if not turns_on(end):return None
    a,b=0,end
    while b-a>1:
        mid=(a+b)//2
        if turns_on(mid):b=mid
        else:a=mid
    first=b
    if first==end or point(first)[0] is None:return None
    a,b=first,end
    while b-a>1:
        mid=(a+b)//2
        if point(mid)[0] is None:b=mid
        else:a=mid
    stop=point(b)[1]
    if turns_on(first-1) or not stop:raise ArithmeticError('failed flow bracket')
    return first,a,stop,point


def envelopes(pipes,skids,losses,static,nu,speed,screen,kw,usable=1.,scale=100000,all_banks=False):
    """Enumerate equal-flow parallel sets. Never extrapolate a pump curve.

    For a main path with lateral takeoffs, multi-leg groups set the velocity
    criterion only. Set all_banks to include one common loss across each bank
    of identical legs connected in series with the other groups.
    """
    validate(pipes,skids,losses,static,nu,speed,screen,kw,usable,scale)
    options=[]
    for n in range(1,len(skids)+1):
        for pumps in combinations(skids,n):
            if sum(p.kw for p in pumps)>kw:continue
            span=window(pipes,pumps,losses,static,nu,speed,screen,usable,scale,all_banks)
            if span is None:continue
            low,high,stop,point=span
            ticks={low+round((high-low)*fraction) for fraction in (.12,.63,.94,1.)}
            for k in sorted(ticks):
                case,_=point(k)
                if case is None:raise ArithmeticError('non-monotone duty')
                case.update(interval=(low/scale,high/scale),next_stop=stop,scale=scale)
                options.append(case)
    return options


def confirm(row,group,units,usable=1.):
    """Rebuild the hydraulic margin using only project geometry and issued flow.

    Recover Darcy f by bisection of its implicit residual. This shares the
    physical assumptions and input records with the planner. It does not call
    the planner's flow, resistance, interpolation or fleet search methods.
    """
    q=float(row['flow_gpm'])
    if not units or not 0<q<math.inf or not 0<usable<=1:raise ValueError('invalid duty')
    def line(p,flow):
        diameter=p.inches/12
        v=(flow*231/60/1728)/(p.legs*math.pi*diameter**2/4)
        reynolds=diameter*v/group['nu']
        if reynolds<2000:
            f=64/reynolds
        else:
            left,right=0.,1.
            for _ in range(60):
                f=(left+right)/2
                inv=1/math.sqrt(f)
                res=inv+2*math.log10(p.roughness/(3.7*diameter)+2.51*inv/reynolds)
                if res>0:left=f
                else:right=f
            if abs(res)>1e-8:raise ValueError('head residual')
        return v,reynolds,f*(p.length+p.equivalent*diameter)/diameter*v*v/(2*G)
    def near(field,value):
        if not math.isclose(float(row[field]),value,abs_tol=1.1e-6,rel_tol=1.e-10):
            raise ValueError('hydraulic discrepancy at '+field)
    losses=[group['lift']]
    governing=False
    for p in group['pipes']:
        v,re,head=line(p,q)
        if v<group['speed']-1e-9 or v+1e-6<float(row['velocity_fps']):
            raise ValueError('velocity or governing section')
        if str(p.tag)==row['governing_segment']:
            governing=True
            near('velocity_fps',v)
            near('reynolds',re)
            near('governing_id_in',p.inches)
        if p.legs==1:losses.append(head)
    if not governing:raise ValueError('governing segment missing')
    for dp,rated,limit in group['losses']:
        delta=dp*(q/rated)**2
        if delta>limit+1e-9:raise ValueError('device pressure drop limit')
        losses.append(delta)
    share=q/len(units)
    screen,basis=group['screen']
    losses.append(screen*(share/basis)**2)
    duties=[]
    for u in units:
        if not u.curve[0][0]<=share<=u.curve[-1][0]:
            raise ValueError('out of pump curve range')
        i=next(i for i in range(1,len(u.curve)) if u.curve[i][0]>=share)
        (a,p),(b,r)=u.curve[i-1:i+1]
        supply=((b-share)*p+(share-a)*r)/(b-a)
        need=math.fsum(losses)+line(u.hose,share)[2]
        margin=usable*supply-need
        if not (math.isfinite(margin) and margin>=-1.e-8):raise ValueError('branch pressure shortfall')
        duties.append((margin,need,supply))
    margin=min(j[0] for j in duties)
    for m,need,supply in duties:
        if m<=margin+1e-8 and math.isclose(need,float(row['required_head_ft']),rel_tol=0,abs_tol=1.1e-6):
            if math.isclose(supply,float(row['skid_head_avail_ft']),rel_tol=0,abs_tol=1.1e-6):
                return margin
    raise ValueError('reported limiting pump duty')


def rinses(initial,makeup,threshold,eta):
    if not(initial>makeup and threshold>makeup and eta>0):raise ValueError('invalid rinse model')
    n=max(1,math.ceil(math.log((initial-makeup)/(threshold-makeup))/eta))
    return n,makeup+(initial-makeup)*math.exp(-eta*n)


def product_dose(ppm,water_lb_gal,volume,weight_fraction,product_density=1.):
    if min(water_lb_gal,volume,weight_fraction,product_density)<=0 or weight_fraction>1:
        raise ValueError('incompatible dosage basis')
    return ppm*1e-6*water_lb_gal*volume/(weight_fraction*product_density)
