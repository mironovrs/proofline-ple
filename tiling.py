"""Rectangular schedules for a labelled cell complex with holes."""
from functools import lru_cache
import numpy as np


def runs(grid,flip=False):
    """Sweep both axes so cutting an opening naturally leaves continuous strips."""
    a=grid.T if flip else grid
    open_={}
    output=[]
    for y,row in enumerate(a):
        cuts=np.r_[0,np.flatnonzero(row[:-1]!=row[1:])+1,len(row)]
        add={}
        for l,r in zip(cuts[:-1],cuts[1:]):
            tag=int(row[l])
            if tag<0:continue
            k=tag,int(l),int(r)
            add[k]=open_.pop(k,y)
        for (tag,l,r),b in open_.items():output.append((tag,l,b,r,y))
        open_=add
    output.extend((tag,l,b,r,len(a)) for (tag,l,r),b in open_.items())
    if flip:return [(t,y,x,Y,X) for t,x,y,X,Y in output]
    return output


def sections(grid):
    """Smallest slicing dissection for a fixed label field.

    Compress consecutive identical rows and columns. A constant region costs
    one rectangle or zero when absent. Non-slicing dissections are outside
    this recurrence, so the count is a feasible upper bound in general.
    """
    ys=np.r_[0,np.flatnonzero((grid[:-1]!=grid[1:]).any(axis=1))+1,len(grid)]
    xs=np.r_[0,np.flatnonzero((grid[:,:-1]!=grid[:,1:]).any(axis=0))+1,grid.shape[1]]
    a=grid[np.ix_(ys[:-1],xs[:-1])]
    if a.size>130:return min(runs(grid),runs(grid,True),key=len)
    # Rectangle equality from sums and sums of squares.
    def cumulative(arr):
        return np.pad(arr.astype(np.int64).cumsum(axis=0).cumsum(axis=1),((1,0),(1,0))).tolist()
    s=cumulative(a)
    q=cumulative(a.astype(np.int64)**2)
    @lru_cache(maxsize=None)
    def split(x,y,u,v):
        sx=s[v][u]-s[v][x]-s[y][u]+s[y][x]
        qx=q[v][u]-q[v][x]-q[y][u]+q[y][x]
        if sx*sx==qx*(u-x)*(v-y):
            if a[y,x]<0:return ()
            return ((int(a[y,x]),int(xs[x]),int(ys[y]),int(xs[u]),int(ys[v])),)
        best=None
        for b in range(y+1,v):
            val=split(x,y,u,b)+split(x,b,u,v)
            if best is None or len(val)<len(best):best=val
        for c in range(x+1,u):
            val=split(x,y,c,v)+split(c,y,u,v)
            if best is None or len(val)<len(best):best=val
        return best
    result=list(split(0,0,a.shape[1],a.shape[0]))
    split.cache_clear()
    return result


def largest(mask,k=8):
    """Streaming stack of heights, returning the k largest distinct histogram rectangles."""
    heights=np.zeros(mask.shape[1]+1,int)
    records=set()
    for y,row in enumerate(mask):
        heights[:-1]=(heights[:-1]+1)*row
        stack=[]
        for x,h in enumerate(heights):
            pos=x
            while stack and stack[-1][1]>h:
                l,d=stack.pop()
                records.add((int((x-l)*d),l,int(y-d+1),x,y+1))
                pos=l
            if h and (not stack or stack[-1][1]<h):
                stack.append((pos,h))
    return sorted(records,reverse=True)[:k]
