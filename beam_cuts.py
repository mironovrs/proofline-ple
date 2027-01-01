"""Nodal loads on a simple span or fixed-free line, in any consistent units.

The load sense is positive down. Sagging moment is positive. Each result
contains one moment per station and one shear per open bay. A nodal load
at a bearing enters its reaction but creates no spurious internal shear.
"""
from bisect import bisect_left
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Cuts:
    reactions:tuple
    moments:tuple
    shear:tuple
    peak:tuple
    total:float


def solve(stations,x,forces,fixed=None):
    """Integrate from the statically determined end. Check both boundaries."""
    s=tuple(map(float,stations))
    if (len(s)<2 or not all(math.isfinite(z) for z in s) or
        any(a>=b for a,b in zip(s,s[1:])) or fixed not in (None,'left','right')):
        raise ValueError('unsupported span')
    L=s[-1]-s[0]
    groups=[[] for _ in s]
    for p,w in zip(x,forces,strict=True):
        if not math.isfinite(p) or not math.isfinite(w):raise ValueError('nonfinite load')
        i=bisect_left(s,p)
        if i and (i==len(s) or abs(p-s[i-1])<abs(p-s[i])):i-=1
        if abs(p-s[i])>1.e-10*L:raise ValueError('provide a station at every load')
        groups[i].append(float(w))
    loads=tuple(map(math.fsum,groups))
    total=math.fsum(loads)
    first=math.fsum((p-s[0])*w for p,w in zip(s,loads))
    last=math.fsum((s[-1]-p)*w for p,w in zip(s,loads))
    if fixed is None:
        a,b=last/L,first/L
        ma=mb=0.
    elif fixed=='left':
        a,b=total,0.
        ma,mb=-first,0.
    else:
        a,b=0.,total
        ma,mb=0.,-last
    # The moment on the clamped end is a reaction, not zero. Starting at
    # the free end avoids subtracting two large nearly equal moments there.
    moments=[0.]*len(s)
    shear=[0.]*(len(s)-1)
    if fixed=='left':
        v=-b
        for j in range(len(s)-1,0,-1):
            v+=loads[j]
            shear[j-1]=v
            moments[j-1]=moments[j]-v*(s[j]-s[j-1])
    else:
        v=a
        for j in range(len(s)-1):
            v-=loads[j]
            shear[j]=v
            moments[j+1]=moments[j]+v*(s[j+1]-s[j])
    tol=2.e-10*max(1.,math.fsum(map(abs,loads)))
    if (not all(math.isfinite(v) for v in (a,b,ma,mb,*moments,*shear)) or
        abs(a+b-total)>tol or abs(shear[0]+loads[0]-a)>tol or
        abs(loads[-1]-shear[-1]-b)>tol or
        abs(moments[0]-ma)>L*tol or abs(moments[-1]-mb)>L*tol):
        raise ValueError('beam force or moment imbalance')
    moments[0],moments[-1]=ma,mb
    peaks=tuple(max(abs(a),abs(b)) for a,b in zip(moments,moments[1:]))
    return Cuts((a,b),tuple(moments),tuple(shear),peaks,total)
