"""Independent bounded actions followed by one change of load direction.

Find max |a + m x + k |b + n x|| on [-1,1]^d. In a torsion model b + n x
is the signed resultant and k carries eccentricity and response to torque.
One kink can invalidate extrapolation from all original box corners.
"""
import math


def dot(a,b):
    return math.fsum(x*y for x,y in zip(a,b))


def half_space(weights,offset,normal):
    """Maximize w x with offset + n x >= 0. Keep one feasible witness.

    Start at an unconstrained optimum, breaking ties towards the constraint.
    Each adverse coordinate can be moved through distance two. The price
    per unit of relief is |w_i/n_i|, so fractional knapsack is exact. At
    most one variable finishes in the interior, even with repeated prices.
    """
    if offset+math.fsum(map(abs,normal))<0:return None
    x=[1. if w>0 or w==0 and n>=0 else -1. for w,n in zip(weights,normal)]
    need=-offset-dot(x,normal)
    if need<=0:return x
    moves=sorted((abs(w/n),i) for i,(w,n) in enumerate(zip(weights,normal)) if n*x[i]<0)
    for _,i in moves:
        flow=abs(normal[i])
        if need>=2*flow:
            x[i]=-x[i]
            need-=2*flow
        else:
            x[i]*=1-need/flow
            break
    if offset+dot(x,normal)<-1.e-11*max(1.,abs(offset),math.fsum(map(abs,normal))):
        raise ValueError('infeasible load witness')
    return x


def extreme(a,m,k,b,n):
    if len(m)!=len(n) or not all(math.isfinite(z) for z in (a,k,b,*m,*n)):
        raise ValueError('inconsistent folded load')
    best=None
    for side in (-1,1):
        v=[side*t for t in n]
        for direction in (-1,1):
            weights=[direction*(q+k*r) for q,r in zip(m,v)]
            x=half_space(weights,side*b,v)
            if x is None:continue
            val=abs(a+dot(m,x)+k*abs(b+dot(n,x)))
            if not math.isfinite(val):raise ValueError('load arithmetic overflow')
            if best is None or val>best[0]:best=val,x
    if best is None:raise ValueError('empty load box')
    return best
