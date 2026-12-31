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


def envelopes(pipes,skids,losses,static,nu,speed,screen,kw):
    """Enumerate equal-flow parallel sets. Never extrapolate a pump curve.

    Main-path losses are serial. Multi-leg branch groups set velocity, and
    are excluded from the straight-through head by this design convention.
    """
    governing=max(pipes,key=lambda p:p.area)
    minimum=governing.area*60*GALLONS*speed
    upper=min((rated*math.sqrt(limit/drop) for drop,rated,limit in losses if drop>0),
              default=float('inf'))
    options=[]
    for n in range(1,len(skids)+1):
        for pumps in combinations(skids,n):
            draw=sum(p.kw for p in pumps)
            if draw>kw:continue
            def head(q):
                common=static+sum(p.evaluate(q,nu)[2] for p in pipes if p.legs==1)
                common+=sum(dp*(q/rated)**2 for dp,rated,_ in losses if dp>0)
                share=q/n
                common+=screen[0]*(share/screen[1])**2
                branches=[(common+p.hose.evaluate(share,nu)[2],p.pressure(share)) for p in pumps]
                need,available=min(branches,key=lambda r:r[1]-r[0])
                return need,available
            lo,hi=minimum,min(upper,n*min(p.curve[-1][0] for p in pumps))
            if hi<lo:continue
            need,have=head(lo)
            if need>have:continue
            for _ in range(40):
                mid=(lo+hi)/2
                need,have=head(mid)
                if need>have:hi=mid
                else:lo=mid
            # Retain part of the interval for operating margin and rounding.
            for fraction in (.12,.63,.94):
                q=round(minimum+(lo-minimum)*fraction,5)
                v,re,_=governing.evaluate(q,nu)
                need,have=head(q)
                if v<speed or need>have:continue
                options.append(dict(flow=q,segment=governing.tag,diameter=governing.inches,
                          velocity=v,reynolds=re,required=need,available=have,power=draw,
                          per_day=sum(p.rent for p in pumps),units=tuple(p.unit for p in pumps),
                          earliest=max(p.available for p in pumps),interval=(minimum,lo)))
    return options


def rinses(initial,makeup,threshold,eta):
    if not(initial>makeup and threshold>makeup and eta>0):raise ValueError('invalid rinse model')
    n=max(1,math.ceil(math.log((initial-makeup)/(threshold-makeup))/eta))
    return n,makeup+(initial-makeup)*math.exp(-eta*n)


def product_dose(ppm,water_lb_gal,volume,weight_fraction,product_density=1.):
    if min(water_lb_gal,volume,weight_fraction,product_density)<=0 or weight_fraction>1:
        raise ValueError('incompatible dosage basis')
    return ppm*1e-6*water_lb_gal*volume/(weight_fraction*product_density)
