"""Minimum-length spine and lateral choices on a finite drawing grid.

Rows sorted by y are covered by contiguous groups. One feasible branch
can cover each group. Its x extent, elevation, obstacles and load reach
are already reflected in that offer. Select increasing y coordinates with
minimum spacing. A cut at the first unserved row is a sufficient state.
"""
from bisect import bisect_right
from dataclasses import dataclass
import math


@dataclass(frozen=True,order=True)
class Offer:
    start:int
    end:int
    y:float
    length:float
    penalty:float=0.
    drift:float=0.


def optimize(n,offers,feed,separation):
    """Prefix minima over predecessor positions replace quadratic pair scans.

    Bill the negative-side extension from the inlet at the first branch
    and the positive-side extension at the last. This prices the full
    spine range with the inlet inside or outside the branch interval.
    """
    if type(n) is not int or not 1<=n<=300 or not math.isfinite(feed) or not (
            math.isfinite(separation) and separation>0):raise ValueError('invalid service envelope')
    batches=[[] for _ in range(n)]
    total=0
    for b in offers:
        if not (type(b.start) is int and type(b.end) is int and 0<=b.start<b.end<=n and
            all(math.isfinite(x) for x in (b.y,b.length,b.penalty,b.drift)) and
            b.length>0 and b.penalty>=0 and b.drift>=0):
            raise ValueError('invalid lateral bid')
        batches[b.start].append(b)
        total+=1
        if total>180000:raise ValueError('split the drawing study')
    front=[{} for _ in range(n+1)]
    for i,group in enumerate(batches):
        if i and not front[i]:continue
        pos=sorted(front[i])
        prefix=[]
        for y in pos:
            cur=front[i][y]
            prefix.append(min(cur,prefix[-1]) if prefix else cur)
        front[i].clear()
        for b in group:
            if i:
                j=bisect_right(pos,b.y-separation)-1
                if j<0:continue
                quote,real,count,drift,prev=prefix[j]
            else:
                quote=real=max(0.,feed-b.y)
                count,drift,prev=0,0.,()
            paid=b.length+(max(0.,b.y-feed) if b.end==n else 0.)
            key=(quote+paid+b.penalty,real+paid,count+1,drift+b.drift,prev+(b,))
            old=front[b.end].get(b.y)
            if old is None or key<old:front[b.end][b.y]=key
    if not front[-1]:return None
    optimum=min(front[-1].values())
    path=optimum[-1]
    coordinates=[feed]+[b.y for b in path]
    length=math.fsum(b.length for b in path)+max(coordinates)-min(coordinates)
    if (path[0].start!=0 or path[-1].end!=n or
        any(a.end!=b.start or b.y-a.y<separation-1.e-7 for a,b in zip(path,path[1:])) or
        not math.isclose(length,optimum[1],abs_tol=1.e-6) or
        not math.isclose(length+math.fsum(b.penalty for b in path),optimum[0],abs_tol=1.e-6)):
        raise ValueError('lateral replay disagreement')
    return optimum


def lower(rows,coverage,reach,feed):
    """Relaxation for one full X run per row fed by one Y spine.

    Rows with disjoint intervals of eligible branch positions cannot share
    a lateral. Take the heaviest disjoint subfamily, then add a minimum
    transverse span. No obstructions, fees, cooler taps or safety buffers.
    """
    windows=sorted((r['y']+reach,r['y']-reach,coverage*(r['end']-r['x'])) for r in rows)
    top=[]
    best=[0.]
    for high,low,cost in windows:
        # A shared endpoint can serve both rows.
        from bisect import bisect_left
        j=bisect_left(top,low)
        best.append(max(best[-1],best[j]+cost))
        top.append(high)
    y_min=min([feed]+[v[0] for v in windows])
    y_max=max([feed]+[v[1] for v in windows])
    return best[-1]+y_max-y_min
