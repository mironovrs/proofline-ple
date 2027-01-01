"""Consistent translational and rotational load fields on a square mesh.

For translation integrate each shape function against weight. For rotation
integrate its product with each distance from the mass centre as well.
Integrating a nodal approximation to the weight a second time would change
the polar moment, especially for a heavy unit halfway along a coarse cell.
"""
from dataclasses import dataclass
import math
import numpy as np
from point_action import corners


@dataclass(frozen=True)
class Field:
    weight:np.ndarray
    centre:tuple
    polar:float
    unit_couple:np.ndarray
    off_grid:int
    position_error:float
    extended:int=0
    reach_cells:float=0.


def integrate(m,area_load,edges,points,overlay=None):
    """Uniform area intensity, (node run, line intensity), (x, y, weight).

    All units consistent. Weights here represent inertia under unit lateral
    coefficient. A positive unit couple is counterclockwise in plan.
    """
    h=float(m.h)
    density=float(area_load)
    origin=np.asarray(m.origin,float)
    p=np.asarray(m.pts,float)-origin
    cells=np.asarray(m.conn)
    if (h<=0 or density<0 or not math.isfinite(h+density) or not len(cells)
            or not np.isfinite(p).all() or p.shape!=(len(p),2)):
        raise ValueError('mesh or intensity')
    total=np.zeros(len(p))
    first=np.zeros_like(p)
    # Keep one record per source for an independent parallel-axis sum.
    sources=[]
    def record(w,c,local):
        if np.any(w<0) or not np.isfinite(w).all():raise ValueError('inertial weight')
        sources.append((np.atleast_1d(w),np.atleast_2d(c),np.atleast_1d(local)))
    def assign(ids,w,c):
        weights=np.broadcast_to(w,(len(ids),))
        np.add.at(total,ids,weights)
        np.add.at(first,ids,weights[:,None]*c)
    if overlay is None:
        # A corner shape integrates to A/4 and has its weighted centre
        # one third of the cell width from each adjacent edge.
        c=p[cells].mean(axis=1)
        w=np.full(len(c),h*h*density)
        record(w,c,h*h/6)
        for ids in cells.T:assign(ids,w/4,(2*c+p[ids])/3)
    else:
        if overlay.mesh is not m:raise ValueError('incompatible mesh')
        c=overlay.quad
        w=overlay.weights*density
        record(w,c,0.)
        for ids,v in zip(overlay.ids.T,overlay.basis.T):
            assign(ids,w*v,c)
    for raw,line_load in edges:
        ids=np.asarray(raw)
        if (ids.ndim!=1 or len(ids)<2 or ids.dtype.kind not in 'ui' or np.min(ids)<0 or
                np.max(ids)>=len(p) or len(set(ids))!=len(ids)):raise ValueError('line nodes')
        i,j=ids[:-1],ids[1:]
        gap=np.linalg.norm(p[j]-p[i],axis=1)
        if not np.allclose(gap,h,rtol=1.e-9,atol=1.e-10):raise ValueError('line continuity')
        w=gap*float(line_load)
        record(w,(p[i]+p[j])/2,gap**2/12)
        assign(i,w/2,(2*p[i]+p[j])/3)
        assign(j,w/2,(p[i]+2*p[j])/3)
    active=set(map(tuple,m.ij))
    off=0
    extended=0
    reach=0.
    worst=0.
    for x,y,load in points:
        r=np.array([x,y],float)-origin
        if overlay is not None:
            ids,b,gap=overlay.seat((x,y))
            extended+=gap>1.e-10
            reach=max(gap,reach)
        else:
            items=corners(*(r/h),active)
            ids=np.array([m.nodal[j,i] for i,j,_ in items])
            if min(ids)<0:raise ValueError('point seat outside active nodes')
            b=np.array([a for _,_,a in items])
        delta=float(np.linalg.norm(b@p[ids]-r))
        if abs(b.sum()-1)>1.e-11 or delta>1.e-8*h:raise ValueError('seat transfer')
        off+=len(ids)>1
        worst=max(delta,worst)
        w=float(load)
        record(w,r,0.)
        assign(ids,b*w,r)
    mass=math.fsum(float(w.sum()) for w,_,_ in sources)
    if not mass>0 or not math.isfinite(mass):raise ValueError('zero or invalid total weight')
    centre=sum((w@r for w,r,_ in sources),np.zeros(2))/mass
    polar=math.fsum(float(w@(local+np.sum((r-centre)**2,axis=1))) for w,r,local in sources)
    if not polar>0 or not math.isfinite(polar):raise ValueError('insufficient polar spread')
    shifted=first-total[:,None]*centre
    rotation=shifted[:,::-1]*[-1.,1.]/polar
    d=p-centre
    moment=d[:,0]@rotation[:,1]-d[:,1]@rotation[:,0]
    if (not np.isfinite(rotation).all() or abs(total.sum()/mass-1)>1.e-10 or
            np.linalg.norm(total@d)/mass>1.e-8*h or
            np.linalg.norm(rotation.sum(axis=0))*h>1.e-9 or abs(moment-1.)>1.e-9):
        raise ValueError('mass or moment closure')
    return Field(total,tuple(map(float,centre+origin)),polar,rotation.ravel(),off,worst,extended,reach)
