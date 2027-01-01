"""Shear and bending envelopes for line intensity and concentrated equipment.

A station is required at every change of intensity. Equipment can lie at any
position. Reactions are computed from resultants. A separate march integrates
one-sided shear and checks the end conditions. Downward loads are positive.
"""
from bisect import bisect_right
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Envelope:
    reactions:tuple
    moments:tuple
    shear:tuple        # maximum magnitude in each open bay, either face
    peak:tuple         # maximum absolute moment in the closed interval
    where:tuple        # an attaining location for each moment
    total:float


def integrate(stations,intensity,points,fixed=None):
    s=tuple(map(float,stations))
    q=tuple(map(float,intensity))
    if (len(q)+1!=len(s) or not q or not all(math.isfinite(x) for x in s+q)
            or any(t<=r for r,t in zip(s,s[1:])) or fixed not in (None,'left','right')):
        raise ValueError('unsupported span')
    L=s[-1]-s[0]
    lumps=[(r+.5*(t-r),(t-r)*w) for r,t,w in zip(s,s[1:],q)]
    changes=[{} for _ in s]
    for x,w in points:
        x,w=float(x),float(w)
        if not (s[0]<=x<=s[-1] and math.isfinite(w)):raise ValueError('point outside beam')
        j=bisect_right(s,x)-1
        changes[j].setdefault(x,[]).append(w)
        lumps.append((x,w))
    total=math.fsum(w for x,w in lumps)
    first=math.fsum(w*(x-s[0]) for x,w in lumps)
    last=math.fsum(w*(s[-1]-x) for x,w in lumps)
    a,b=last/L,first/L
    left=right=0.
    if fixed=='left':a,b,left=total,0.,-first
    if fixed=='right':a,b,right=0.,total,-last
    v,m=a,left
    magnitude=[]
    peak=[]
    where=[]
    moments=[left]
    for j,w in enumerate(q):
        start,end=s[j:j+2]
        cuts=changes[j]
        locations=sorted({start,end,*cuts})
        largest=0.
        maximum=abs(m)
        location=start
        for x,y in zip(locations,locations[1:]):
            v-=math.fsum(cuts.get(x,()))
            length=y-x
            other=v-length*w
            largest=max(largest,abs(v),abs(other))
            # Moment is quadratic between concentrated loads. Its derivative
            # is shear, so an interior extremum is possible only at V = 0.
            if w and 0<v/w<length:
                z=abs(m+.5*v*(v/w))
                if z>maximum:maximum,location=z,x+v/w
            m+=.5*(v+other)*length
            if abs(m)>maximum:maximum,location=abs(m),y
            v=other
        magnitude.append(largest)
        peak.append(maximum)
        where.append(location)
        moments.append(m)
    v-=math.fsum(changes[-1].get(s[-1],()))
    scale=max(1.,math.fsum(abs(w) for x,w in lumps))
    error=max(abs(a+b-total),abs(v+b),abs(m-right)/L)
    if (not all(math.isfinite(x) for x in (a,b,total,error,v,*moments,*magnitude,*peak,*where)) or
            error>2.e-9*scale):
        raise ValueError('line equilibrium')
    moments[-1]=right
    return Envelope((a,b),tuple(moments),tuple(magnitude),tuple(peak),tuple(where),total)
