"""Integrate a rectilinear loaded domain independently of the stiffness mesh.

A centre test can remove a square although the actual deck extends into
it. Extend one adjacent bilinear displacement field only over that narrow
fringe. The adjoint transfer is a force plus a small balancing couple.
Its coefficients can have either sign. No extra stiffness or material is
placed in an opening. A point in a physical void needs an explicit detail.
"""
from dataclasses import dataclass
import itertools
import math
import numpy as np
from shapely import contains_xy, covers, get_coordinates, points


@dataclass(frozen=True)
class Strip:
    stations:np.ndarray
    breadth:np.ndarray
    zone:np.ndarray
    index:np.ndarray

    def reductions(self,density,line,loads,fixed):
        """Integrate continuously. Check by an independent work projection."""
        import section_envelope
        import beam_cuts
        s=self.stations
        q=self.breadth*density+line
        exact=section_envelope.integrate(s,q,loads,fixed)
        # A uniformly loaded bay contributes half its load to either end.
        half=np.diff(s)*q/2
        w=np.r_[half,0.]+np.r_[0.,half]
        for x,p in loads:
            j=max(0,min(len(half)-1,int(np.searchsorted(s,x))-1))
            t=(x-s[j])/(s[j+1]-s[j])
            if not 0<=t<=1:raise ValueError('seat outside beam')
            w[j]+=(1-t)*p
            w[j+1]+=t*p
        grid=beam_cuts.solve(s,s,w,fixed)
        if not np.allclose([*exact.moments,*exact.reactions],[*grid.moments,*grid.reactions],
                           rtol=1.e-9,atol=1.e-6):
            raise ValueError('flexible section reconciliation')
        return exact,grid


class Overlay:
    def __init__(self,m,shape,zones,stations=((),())):
        """All geometry in physical coordinates. Zones partition the net roof."""
        self.mesh=m
        self.shape=shape
        if not shape.is_valid or shape.area<=0 or not zones:
            raise ValueError('need a valid net plan')
        self.active=set(map(tuple,m.ij))
        coords=[get_coordinates(g) for g in [shape,*zones]]
        axes=[]
        for d,n in enumerate((m.nx,m.ny)):
            grid=m.origin[d]+np.arange(n+1)*m.h
            raw=np.concatenate([grid,np.asarray(stations[d],float),*(x[:,d] for x in coords)])
            cuts=np.unique(raw[(raw>=grid[0])&(raw<=grid[-1])])
            if len(cuts)>800:raise ValueError('subdivide the plan')
            if np.min(np.diff(cuts))<1.e-9*m.h:raise ValueError('ambiguous edge coordinates')
            axes.append(cuts)
        if math.prod(len(s)-1 for s in axes)>80000:raise ValueError('plan resolution')
        a,b=axes
        left,right=[(s[1:]+s[:-1])/2 for s in axes]
        i,j=np.nonzero(contains_xy(shape,left[:,None],right[None,:]))
        centre=np.column_stack([left[i],right[j]])
        size=np.column_stack([np.diff(a)[i],np.diff(b)[j]])
        area=size.prod(axis=1)
        if (not math.isclose(math.fsum(area),shape.area,rel_tol=1.e-11) or
                not np.allclose(area@centre/shape.area,shape.centroid.coords[0],rtol=0.,atol=1.e-8*m.h)):
            raise ValueError('net area or first moments')
        from shapely import get_rings,get_parts
        for g in [shape,*zones]:
            for ring in get_rings(get_parts(g)):
                delta=np.diff(get_coordinates(ring),axis=0)
                if np.any((delta!=0).all(axis=1)):raise ValueError('orthogonal edges required')
        owner=np.full(len(i),-1)
        for k,z in enumerate(zones):
            take=contains_xy(z,*centre.T)
            if np.any(owner[take]!=-1):raise ValueError('zone overlap')
            owner[take]=k
        if np.any(owner==-1):raise ValueError('unassigned deck')
        self.strips=[]
        for axis,(idx,s) in enumerate(zip((i,j),axes)):
            breadth=np.bincount(idx,weights=size[:,1-axis],minlength=len(s)-1)
            if np.min(breadth)<=0:raise ValueError('discontinuous diaphragm')
            pairs=np.unique(np.column_stack((owner,idx)),axis=0)
            self.strips.append(Strip(s,breadth,pairs[:,0],pairs[:,1]))
        self.fringe=0.
        self.reach=0.
        at=[]
        for xy,wh,weight in zip(centre,size,area):
            address,reached=self.cell(xy,wh)
            at.append(address)
            if reached>1.e-10:self.fringe+=weight
            self.reach=max(reached,self.reach)
        # A Q4 shape times a linear arm has separate degree at most two.
        # Two Gauss points on each axis integrate it exactly.
        signs=np.array(list(itertools.product((-1.,1.),repeat=2)))
        q=centre[:,None,:]+size[:,None,:]*signs[None,:,:]/math.sqrt(12.)
        self.quad=q.reshape(-1,2)-m.origin
        self.weights=np.repeat(area/4,4)
        self.ids,self.basis=self.shape_values(self.quad,np.repeat(np.array(at),4,axis=0))

    def cell(self,xy,wh):
        m=self.mesh
        p=(np.asarray(xy)-m.origin)/m.h
        width=np.asarray(wh)/m.h
        i,j=np.floor(p).astype(int)
        # No diagonal jumps. Choose the most local adjacent element on
        # which the whole patch fits including a half cell of extension.
        choices=[]
        for a,b in itertools.product(range(i-1,i+2),range(j-1,j+2)):
            if (a,b) not in self.active:continue
            u,v=np.maximum(0.,np.abs(p-[a+.5,b+.5])+(width-1)/2)
            if min(u,v)>1.e-10 or max(u,v)>.5000000001:continue
            choices.append((max(u,v),a,b))
        if not choices:raise ValueError('no attached face within half a cell')
        reach,a,b=min(choices)
        return (a,b),reach

    def shape_values(self,relative,at):
        m=self.mesh
        u,v=(relative/m.h-at).T
        x,y=at.T
        ids=np.column_stack([m.nodal[y+b,x+a] for a,b in ((0,0),(1,0),(1,1),(0,1))])
        basis=np.column_stack([(1-u)*(1-v),u*(1-v),u*v,(1-u)*v])
        err=(basis[:,:,None]*(m.pts[ids]-m.origin)).sum(axis=1)-relative
        if (ids.min()<0 or np.max(abs(basis.sum(1)-1))>1.e-11 or
                np.max(abs(err))>1.e-8*m.h):
            raise ValueError('incompatible kinematics')
        return ids,basis

    def seat(self,xy):
        if not covers(self.shape,points(xy)):raise ValueError('seat outside actual roof')
        a,gap=self.cell(xy,(0.,0.))
        x=np.asarray(xy)-self.mesh.origin
        ids,basis=self.shape_values(x[None,:],np.array([a]))
        used=abs(basis[0])>1.e-14
        return ids[0,used],basis[0,used],gap
