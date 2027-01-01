"""Independent geometry and a local clearance improvement for roof equipment."""
import math
from shapely import box


def separation(a,b):
    """Signed clear distance on the best separating axis of two rectangles."""
    x,y,r,t=a.bounds
    u,v,s,z=b.bounds
    return max(u-r,x-s,v-t,y-z)


def inspect(p,q,c,shapes):
    """Replay physical footprint, load limit and every required horizontal gap."""
    tol=1.e-6
    rows=[]
    slack=[]
    if not shapes:raise ValueError('missing equipment')
    for i,g in enumerate(shapes):
        x,y,r,t=g.bounds
        if not (g.is_valid and g.area>0 and g.equals(box(x,y,r,t)) and q.zone.covers(g)):
            raise ValueError('cell or roof envelope')
        dims=sorted([r-x,t-y])
        if max(abs(a-b) for a,b in zip(dims,sorted([c.w,c.h])))>tol:
            raise ValueError('wrong footprint')
        capacity=max((v for f,v in q.frames if f.covers(g)),default=0)
        if not 0<c.weight/g.area<=capacity+1.e-8:raise ValueError('frame load')
        rows.append((g,capacity))
        slack.append((q.zone.boundary.distance(g)-c.gap,'roof edge',i))
        for pt in p.intake:slack.append((g.distance(pt)-p.space,'outside air',i))
        for prev in shapes[:i]:slack.append((separation(g,prev)-c.gap,'cell access',i))
    if any(not math.isfinite(x) or x< -tol for x,*_ in slack):raise ValueError('equipment clearance')
    return rows,min(slack)


def improve(p,q,c,original):
    """Maximize a common extra clearance in the current separation pattern.

    Each tower can slide on its present frame. For every intake the original
    closest point defines a fixed supporting line. Requiring separation on
    its normal is sufficient for the true Euclidean gap, including corners.
    Use a second pass to minimize motion at the attained margin. Reopen every
    geometric inequality with the polygon kernel before accepting a move.
    """
    import numpy as np
    from scipy.optimize import linprog
    shapes=[g for g,v in original]
    initial,before=inspect(p,q,c,shapes)
    def result(rows,after):return rows,dict(initial=before[0],margin=after[0],limit=after[1],index=after[2]+1)
    stay=result(initial,before)
    n=len(shapes)
    if n>60 or not q.zone.equals(box(*q.zone.bounds)):return stay
    x0,y0,x1,y1=q.zone.bounds
    A=[]
    B=[]
    size=2*n
    bounds=[]
    def gap(row,free):
        a=np.zeros(size+1)
        for k,w in row:a[k]=w
        a[-1]=1.
        A.append(a)
        B.append(free)
    for i,(g,capacity) in enumerate(initial):
        x,y,r,t=g.bounds
        supports=[f for f,v in q.frames if f.covers(g) and v>=capacity and f.equals(box(*f.bounds))]
        if not supports:return stay
        u,v,s,z=max(supports,key=lambda f:f.area).bounds
        bounds.extend([(u-x,s-r),(v-y,z-t)])
        dx=2*i
        dy=dx+1
        for index,sign,distance in ((dx,-1,x-x0),(dx,1,x1-r),(dy,-1,y-y0),(dy,1,y1-t)):
            gap([(index,sign)],distance-c.gap)
        for pt in p.intake:
            vx=min(r,max(x,pt.x))-pt.x
            vy=min(t,max(y,pt.y))-pt.y
            d=math.hypot(vx,vy)
            if d<1.e-8:return stay
            gap([(dx,-vx/d),(dy,-vy/d)],d-p.space)
        for j,h in enumerate(shapes[:i]):
            l,b,R,T=h.bounds
            distance,index,sign=max([(x-R,0,1),(l-r,0,-1),(y-T,1,1),(b-t,1,-1)])
            gap([(2*i+index,-sign),(2*j+index,sign)],distance-c.gap)
    options={'maxiter':5000}
    best=linprog([0.]*size+[-1.],A_ub=A,b_ub=B,bounds=bounds+[(0,None)],method='highs',options=options)
    if not best.success or best.x[-1]<=before[0]+1.e-5:return stay
    target=best.x[-1]-1.e-7
    # t >= target. Auxiliary nonnegative variables majorize |movement|.
    eye=np.eye(size)
    mat=np.vstack([np.pad(np.asarray(A)[:,:size],((0,0),(0,size))),
                   np.hstack([eye,-eye]),np.hstack([-eye,-eye])])
    limit=np.r_[np.array(B)-target,np.zeros(2*size)]
    small=linprog([0.]*size+[1.]*size,A_ub=mat,b_ub=limit,
                  bounds=bounds+[(0,None)]*size,method='highs',options=options)
    move=(small if small.success else best).x
    shifted=[]
    for i,g in enumerate(shapes):
        dx,dy=(min(b,max(a,move[j])) for j,(a,b) in enumerate(bounds[2*i:2*i+2],2*i))
        l,b,r,t=g.bounds
        shifted.append(box(l+dx,b+dy,r+dx,t+dy))
    try:out,after=inspect(p,q,c,shifted)
    except ValueError:return stay
    if after[0]<target-1.e-6 or any(v+1.e-8<w for (_,v),(_,w) in zip(out,initial)):return stay
    return result(out,after)
