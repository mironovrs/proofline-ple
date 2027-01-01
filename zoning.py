"""Local stock eligibility and rectangle charges on a masked grid.

The partitioning step proposes designs. It cannot certify lateral response.
The packing lower bound holds for every rectangular schedule on this grid.
"""
from functools import lru_cache
import math
import numpy as np


def axes(ok):
    """First row or column of each run of identical option masks, plus edge."""
    return (np.r_[0,np.flatnonzero(np.any(ok[:,1:]!=ok[:,:-1],axis=(0,2)))+1,ok.shape[1]],
            np.r_[0,np.flatnonzero(np.any(ok[:,:,1:]!=ok[:,:,:-1],axis=(0,1)))+1,ok.shape[2]])


def integral(field):
    return np.pad(field.astype(np.int32).cumsum(-2).cumsum(-1),((0,0),(1,0),(1,0)))


def packing(eligible,limit=96):
    """Return mutually incompatible cells (column, row), a verifiable witness.

    In one rectangle a single stock option must cover the bounding box of
    every two cells in it. Cells with disjoint feasible boxes need separate
    rectangles. Sampling and greedy clique selection can weaken this bound.
    """
    ok=np.asarray(eligible,bool)
    ys,xs=axes(ok)
    cells=[(int(x),int(y)) for y in ys[:-1] for x in xs[:-1] if ok[:,y,x].any()]
    if len(cells)>limit:
        cells=[cells[k] for k in np.linspace(0,len(cells)-1,limit,dtype=int)]
    if not cells:return []
    prefix=integral(~ok)
    x,y=np.asarray(cells).T
    adj=[]
    for u,v in cells:
        l,r=np.minimum(x,u),np.maximum(x,u)+1
        b,t=np.minimum(y,v),np.maximum(y,v)+1
        bad=prefix[:,t,r]-prefix[:,b,r]-prefix[:,t,l]+prefix[:,b,l]
        adj.append(set(map(int,np.flatnonzero((bad>0).all(axis=0)))))
    best=[]
    for first in sorted(range(len(cells)),key=lambda i:(-len(adj[i]),i)):
        if len(adj[first])+1<=len(best):continue
        group=[first]
        left=adj[first].copy()
        while left:
            pick=max(left,key=lambda i:(len(adj[i]&left),len(adj[i]),-i))
            group.append(pick)
            left.intersection_update(adj[pick])
        if len(group)>len(best):best=group
    return [cells[k] for k in best]


def partition(eligible,unit_cost,fee,indices):
    """Minimum direct plus rectangle cost under cuts along the compressed grid.

    Charge each cell its own area before calling. Allowed materials are fixed
    for this proposal. Count other setup fees, limits and global mechanics
    afterwards. Empty cells receive no material and no charge.
    """
    palette=np.array(sorted(set(indices)),int)
    ok=np.asarray(eligible,bool)
    if not len(palette) or ok.ndim!=3 or not 0<=fee<math.inf:raise ValueError('partition parameters')
    if palette[0]<0 or palette[-1]>=len(ok):raise ValueError('unknown product')
    price=np.asarray(unit_cost,float)[palette]
    if not np.all(np.isfinite(price)&(price>=0)):raise ValueError('prices')
    active=ok.any(axis=0)
    local=ok[palette]
    if np.any(active!=local.any(axis=0)):return None
    ys,xs=axes(local)
    ny,nx=len(ys)-1,len(xs)-1
    if ny*nx>135 or max(ny,nx)>30:return None
    reduced=local[:,ys[:-1]][:,:,xs[:-1]]
    valid=reduced.any(axis=0)
    size=integral(valid[None])[0].tolist()
    forbidden=integral(~reduced)
    cheapest=np.where(reduced,price[:,None,None],np.inf).min(axis=0)
    # Cost relaxation within any rectangle, ignoring internal boundaries.
    lower=np.where(valid,cheapest,0.)*np.diff(ys)[:,None]*np.diff(xs)
    lower=np.pad(lower.cumsum(0).cumsum(1),((1,0),(1,0))).tolist()
    @lru_cache(maxsize=None)
    def best(l,b,r,t):
        count=size[t][r]-size[b][r]-size[t][l]+size[b][l]
        if not count:return 0.,()
        value=math.inf
        rect=()
        if count==(r-l)*(t-b):
            mask=forbidden[:,t,r]+forbidden[:,b,l]-forbidden[:,t,l]-forbidden[:,b,r]
            choices=np.flatnonzero(mask==0)
            if len(choices):
                j=choices[np.argmin(price[choices])]
                value=price[j]*(xs[r]-xs[l])*(ys[t]-ys[b])+fee
                rect=((int(palette[j]),int(xs[l]),int(ys[b]),int(xs[r]),int(ys[t])),)
                bound=lower[t][r]+lower[b][l]-lower[t][l]-lower[b][r]+2*fee
                if value<=bound:return value,rect
        def cuts():
            for i in range(l+1,r):yield best(l,b,i,t),best(i,b,r,t)
            for i in range(b+1,t):yield best(l,b,r,i),best(l,i,r,t)
        for (x,a),(y,c) in cuts():
            if (x+y,len(a)+len(c))<(value,len(rect)):
                value,rect=x+y,a+c
        if not math.isfinite(value):raise ValueError('incomplete partition')
        return float(value),rect
    value,rect=best(0,0,nx,ny)
    best.cache_clear()
    return value,list(rect)


def propose(p,eligible,limit):
    """Mix cheap and stiff products, preserving both stock and hole boundaries."""
    ok=np.asarray(eligible,bool)
    costs=np.array([c.rate for c in p.choices])*p.dx*p.module
    stiffness=np.array([c.G for c in p.choices])
    valid=np.flatnonzero(ok[:,p.active].any(axis=1))
    full=np.flatnonzero(ok[:,p.active].all(axis=1))
    if not len(valid) or not np.array_equal(ok.any(axis=0),p.active):return
    groups=[tuple(valid)]
    # Greedy set cover also works when no single stock product fits the roof.
    for sign in (-1,1):
        chosen=[]
        left=p.active.copy()
        for _ in range(min(p.maxzones,10)):
            counts=ok[:,left].sum(axis=1)
            i=max(valid,key=lambda j:(counts[j],sign*stiffness[j],-costs[j],-j))
            if not counts[i]:break
            chosen.append(i)
            left&=~ok[i]
            if not left.any():
                groups.append(tuple(chosen))
                break
    if len(full):
        prices=sorted(full,key=lambda i:costs[i])
        stiff=sorted(full,key=lambda i:-stiffness[i])
        count=ok[:,p.active].sum(axis=1)
        cheaper=sorted(valid,key=lambda i:-(max(costs[stiff[0]]-costs[i],0)*count[i]))
        high=list(dict.fromkeys([stiff[0],prices[0],stiff[len(stiff)//2],*stiff[1:4]]))
        for low in cheaper[:6]:
            for i in high:
                if costs[low]<costs[i]:groups.append((low,i))
    seen=set()
    trials=0
    for palette in dict.fromkeys(tuple(sorted(set(g))) for g in groups):
        if trials>=limit:return
        trials+=1
        result=partition(ok,costs,p.setups['Rectangle'],palette)
        if result is None:continue
        _,rect=result
        layout=np.full(p.active.shape,-1,int)
        for i,l,b,r,t in rect:layout[b:t,l:r]=i
        key=layout.tobytes()
        if key in seen:continue
        seen.add(key)
        yield layout,rect
