"""Checks on the free body of a singly tied vertical cut, in consistent units.

The load between consecutive breakpoints is affine. Soil stress is computed
from all higher layers and then multiplied by the local active coefficient.
The total and pore components remain separate. Only the exposed height is
integrated here. Any equivalent embedded reaction needs a separate model.
"""
from dataclasses import dataclass
import math


def finite(*values):
    if not all(math.isfinite(x) for x in values):
        raise ValueError('nonfinite load or geometry')


@dataclass(frozen=True)
class Strip:
    a:float
    b:float
    left:float
    right:float

    def __post_init__(self):
        finite(self.a,self.b,self.left,self.right)
        if self.a<0 or self.a>=self.b or min(self.left,self.right)<0:
            raise ValueError('pressure strip')

    def at(self,x):
        return self.left+(self.right-self.left)*(x-self.a)/(self.b-self.a)

    def integral(self,stop=math.inf):
        """Load and first moment about the surface down to depth stop."""
        x=min(stop,self.b)
        if x<=self.a:return 0.,0.
        h=x-self.a
        y=self.at(x)
        p=h*(self.left+y)/2
        return p,self.a*p+h*h*(self.left+2*y)/6


def resultant(strips,about=0.,stop=math.inf):
    rows=[s.integral(stop) for s in strips]
    p=math.fsum(t[0] for t in rows)
    return p,math.fsum(t[1] for t in rows)-about*p


def layers(profile,water_table,water_weight,surcharge=0.):
    """Triples of depth to layer base, saturated/bulk weight and active K.

    Zero cohesion credit. Apply a horizontal water table above a dry pit.
    A negative water-table depth would require explicit ponding loads.
    """
    finite(water_table,water_weight,surcharge)
    if water_table<0 or water_weight<=0 or surcharge<0:raise ValueError('surface')
    z=0.
    total=surcharge
    soil,water=[],[]
    def u(x):return water_weight*max(0.,x-water_table)
    for base,density,k in profile:
        finite(base,density,k)
        if base<=z or min(density,k)<=0:raise ValueError('layer order')
        cuts=[water_table,base] if z<water_table<base else [base]
        for x in cuts:
            end=total+(x-z)*density
            soil.append(Strip(z,x,k*(total-u(z)),k*(end-u(x))))
            water.append(Strip(z,x,u(z),u(x)))
            z,total=x,end
    if not soil:raise ValueError('no layers')
    return soil,water,total


def balance(load,driving,anchor,depth,penetration,net,reserve):
    """Separate the passive needed for equilibrium and the capacity at a trial safety factor."""
    finite(load,driving,anchor,depth,penetration,net,reserve)
    if min(load,driving,depth,penetration,reserve)<=0 or not 0<=anchor<depth:
        raise ValueError('reaction geometry')
    lever=depth+penetration/2-anchor
    passive=penetration*max(0.,net)
    capacity=passive*lever
    needed=driving/lever
    return dict(arm=lever,passive=passive,resisting=capacity,ratio=capacity/driving,
                needed=needed,tie=load-needed,residual=capacity/reserve-driving,
                allowable=passive/reserve,unsupported=reserve*driving-capacity)


def section(strips,anchor,reaction,depth):
    """Internal shear on the deeper face of the tie and moment of the upper segment."""
    p,m=resultant(strips,stop=depth)
    return p-(reaction if depth>=anchor else 0.),p*depth-m-reaction*max(0.,depth-anchor)


def bending(strips,anchor,reaction):
    """Global absolute peak including pressure jumps, the tie and both free boundaries."""
    strips=tuple(strips)
    finite(anchor,reaction)
    if not strips or not 0<=anchor<max(s.b for s in strips) or reaction<0:
        raise ValueError('tie outside span or compression reaction')
    cuts=sorted({0.,anchor,*(s.a for s in strips),*(s.b for s in strips)})
    candidates=list(cuts)
    for a,b in zip(cuts,cuts[1:]):
        if a<anchor:continue
        va=section(strips,anchor,reaction,a)[0]
        vb=section(strips,anchor,reaction,b)[0]
        if not va<0<vb:continue
        # Shear is monotone within each subspan since intensities are nonnegative.
        # Bisection also handles horizontal and nearly degenerate strips.
        for _ in range(52):
            mid=(a+b)/2
            if section(strips,anchor,reaction,mid)[0]<0:a=mid
            else:b=mid
        candidates.append((a+b)/2)
    return max(((x,section(strips,anchor,reaction,x)[1]) for x in sorted(candidates)),
               key=lambda pair:abs(pair[1]))


def seat(elevation,dip,free,bond,roof):
    """Length of actual bond below a horizontal material interface."""
    finite(elevation,dip,free,bond,roof)
    if not 0<dip<=90 or free<0 or bond<=0:raise ValueError('anchor shape')
    sine=math.sin(math.radians(dip))
    hit=(elevation-roof)/sine
    return (elevation-free*sine,elevation-(free+bond)*sine,
            min(bond,max(0.,free+bond-hit)),hit)


def heave(grade,base,weight,gamma,head,load_factor,minimum):
    """Plug pressure, factored ratio, limiting head and minimum standing grade."""
    finite(grade,base,weight,gamma,head,load_factor,minimum)
    if min(grade-base,weight,gamma,load_factor,minimum)<=0:raise ValueError('plug')
    pressure=gamma*max(0.,head-base)
    resistance=(grade-base)*weight*load_factor
    return (pressure,resistance/pressure if pressure>0 else math.inf,
            base+resistance/(minimum*gamma),base+minimum*pressure/(load_factor*weight))
