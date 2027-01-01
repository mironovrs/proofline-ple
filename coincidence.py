"""Associate redundant sightings without using the same view twice.

For a fixed mark, different sightings can represent one device only if every
pair has distinct views and is strictly inside a common distance threshold.
Split the compatibility graph. For each small overlap, minimize the number
of device groups, then the total squared distance to group centroids.
This is a graphic counting convention, not a physical clearance check.
"""
from collections import Counter,defaultdict
from dataclasses import dataclass
from functools import lru_cache
from math import floor,fsum,hypot,isfinite


@dataclass(frozen=True)
class Match:
    groups:tuple
    ambiguous:int
    ties:int
    largest:float


def view(p):return p.sheet,getattr(p,'view','')


def partition(items,radius=6):
    if not isfinite(radius) or radius<=0:raise ValueError('invalid match scale')
    v=sorted(items,key=lambda p:(p.mark,view(p),p.x,p.y,getattr(p,'source','')))
    if len(v)>24000:raise ValueError('too many sightings')
    cells=defaultdict(list)
    edges=[set() for _ in v]
    checks=0
    for i,p in enumerate(v):
        if not (isfinite(p.x) and isfinite(p.y)):raise ValueError('invalid observation')
        x,y=floor(p.x/radius),floor(p.y/radius)
        for k in range(x-1,x+2):
            for l in range(y-1,y+2):
                for j in cells.get((p.mark,k,l),()):
                    checks+=1
                    if checks>150000:raise ValueError('crowded registration')
                    q=v[j]
                    if view(q)!=view(p) and hypot(p.x-q.x,p.y-q.y)<radius:
                        edges[i].add(j)
                        edges[j].add(i)
        cells[p.mark,x,y].append(i)
    left=set(range(len(v)))
    groups=[]
    conflicts=ties=0
    largest=0.
    for i in range(len(v)):
        if i not in left:continue
        queue=[i]
        left.remove(i)
        for j in queue:
            for k in edges[j]:
                if k in left:
                    left.remove(k)
                    queue.append(k)
        if len(queue)==1:
            groups.append((v[i],))
            continue
        if len(queue)>16:raise ValueError('unresolved dense overlap')
        ids=sorted(queue)
        _,_,picks,many,draw=_cover([v[k] for k in ids],ids,edges)
        conflicts+=many
        ties+=draw
        for indices in picks:
            group=tuple(v[ids[k]] for k in indices)
            ds=[hypot(p.x-q.x,p.y-q.y) for p in group for q in group]
            largest=max(largest,max(ds))
            if largest>=radius or len(set(map(view,group)))!=len(group):
                raise ValueError('incompatible device grouping')
            groups.append(group)
    if sum(map(len,groups))!=len(v):raise ValueError('lost an observation')
    return Match(tuple(groups),conflicts,ties,largest)


def _cover(points,ids,edges):
    adj=[sum(1<<j for j,k in enumerate(ids) if k in edges[i]) for i in ids]
    def cliques(members,pool):
        yield members
        while pool:
            bit=pool&-pool
            pool^=bit
            j=bit.bit_length()-1
            yield from cliques((*members,j),pool&adj[j])
    @lru_cache(None)
    def loss(group):
        xs=[points[j].x for j in group]
        ys=[points[j].y for j in group]
        x=fsum(xs)/len(xs)
        y=fsum(ys)/len(ys)
        return fsum((a-x)**2+(b-y)**2 for a,b in zip(xs,ys))
    explored=0
    @lru_cache(None)
    def visit(mask):
        nonlocal explored
        if not mask:return 0,0.,(),False,False
        start=(mask&-mask).bit_length()-1
        winner=None
        many=draw=False
        for group in cliques((start,),mask&adj[start]):
            explored+=1
            if explored>140000:raise ValueError('unresolved overlapping references')
            sub=mask^sum(1<<j for j in group)
            n,error,tail,more,equal=visit(sub)
            v=(n+1,error+loss(group),(group,)+tail)
            if winner is None or v[0]<winner[0]:
                winner,many,draw=v,more,equal
            elif v[0]==winner[0]:
                many=True
                if abs(v[1]-winner[1])<=1.e-10:draw=True
                elif v[1]<winner[1]:draw=equal
                winner=min(v,winner)
        return *winner,many,draw
    return visit((1<<len(points))-1)


def issue(match,selector=None):
    """Keep an observed coordinate. The mean is used only to assign an owner."""
    result=[]
    disputed=0
    for group in match.groups:
        x=fsum(p.x for p in group)/len(group)
        y=fsum(p.y for p in group)/len(group)
        owner=selector(x,y) if selector and len(group)>1 else None
        options=[p for p in group if p.sheet==owner]
        if len(group)>1 and not options and len({p.sheet for p in group})>1:disputed+=1
        result.append(min(options or group,key=lambda p:(hypot(x-p.x,y-p.y),view(p),p.x,p.y)))
    return result,disputed


@dataclass(frozen=True)
class Stability:
    few:int
    many:int
    exact_edges:bool
    changed:tuple


def sensitivity(items,radius=6,shift=1):
    """Enclose the minimum count under bounded displacement of each observation.

    The distance of a pair may change by at most twice the shift. Every
    compatible edge of the inner graph survives. No new edge can appear
    outside the outer graph. Adding edges never increases a minimum clique
    cover count. This bounds the counting rule only. Identity, group
    membership, location and the actual quantity can remain uncertain.
    """
    if not (isfinite(shift) and isfinite(radius) and 0<=2*shift<radius):
        raise ValueError('invalid registration stress')
    points=list(items)
    if len(points)>24000 or any(not isfinite(p.x) or not isfinite(p.y) for p in points):
        raise ValueError('invalid sightings')
    def counts(tol,inner):
        try:
            parts=partition(points,tol)
        except ValueError as exc:
            if not str(exc).startswith(('unresolved ','crowded ')):raise
            # A crude upper limit keeps all observations. A matching lower
            # limit keeps the busiest view for each mark.
            if inner:return Counter(p.mark for p in points),False
            out=Counter()
            for (mark,_),n in Counter((p.mark,view(p)) for p in points).items():
                out[mark]=max(out[mark],n)
            return out,False
        return Counter(g[0].mark for g in parts.groups),True
    few,outer=counts(radius+2*shift,False)
    many,inner=counts(radius-2*shift,True)
    if any(n>many[k] for k,n in few.items()):raise ValueError('count order')
    changed=tuple((k,few[k],many[k]) for k in sorted(many) if few[k]!=many[k])
    return Stability(sum(few.values()),sum(many.values()),outer and inner,changed)
