"""Vectorized Q4 membrane, axial members and springs. ft, kip and radians internally."""
from dataclasses import dataclass
from types import SimpleNamespace
import math
import numpy as np
from scipy import sparse
from scipy.sparse.linalg import splu


def strain(xi=0.,eta=0.):
    """Engineering shear; coordinates mapped to a square with unit edge length."""
    dx=.5*np.array([eta-1,1-eta,1+eta,-1-eta])
    dy=.5*np.array([xi-1,-1-xi,1+xi,1-xi])
    b=np.zeros((3,8))
    b[0,0::2]=b[2,1::2]=dx
    b[1,1::2]=b[2,0::2]=dy
    return b


def elements():
    # The area Jacobian cancels the 1/H^2 gradient term for square elements.
    q=1/math.sqrt(3)
    b=np.array([strain(a,b) for a in [-q,q] for b in [-q,q]])
    return np.einsum('gij,gik->ijk',b,b)*.25


def rotation_force(points,masses,moment):
    """Pure couple at the mass centroid, zero resultant, any number of load columns."""
    d=points-np.average(points,axis=0,weights=masses)
    polar=np.sum(masses*np.sum(d*d,axis=1))
    if polar<=0:raise ValueError('zero polar inertia')
    f=d[:,::-1]*[-1,1]*masses[:,None]/polar
    return f.reshape(-1,1)*np.asarray(moment).reshape(1,-1)


def consistent(nodes,a,b):
    """Integral of nodal hats over [a,b]. Works for panels ending partway through an edge."""
    s,t=nodes[:-1],nodes[1:]
    if b<=a or np.any(t<=s) or a<nodes[0]-1e-6 or b>nodes[-1]+1e-6:raise ValueError('support span')
    left,right=np.maximum(a,s),np.minimum(b,t)
    length=np.maximum(right-left,0)
    p=length*(.5*(right+left)-s)/(t-s)
    out=np.zeros(len(nodes))
    out[1:]+=p
    out[:-1]+=length-p
    if not math.isclose(out.sum(),b-a,abs_tol=1.e-6):raise ValueError('load length')
    return out


@dataclass(frozen=True)
class Line:
    start:tuple
    end:tuple

    def __post_init__(self):
        if sum(a!=b for a,b in zip(self.start,self.end))!=1:raise ValueError('need axial alignment')

    @property
    def axis(self):return int(self.start[0]==self.end[0])
    @property
    def cross(self):return self.start[1-self.axis]
    @property
    def length(self):return abs(self.start[self.axis]-self.end[self.axis])
    def midpoint(self):return .5*(np.asarray(self.start)+np.asarray(self.end))


class Mesh:
    """Cell ownership is evaluated once per mesh; bar, spring and deck choices remain variables."""
    def __init__(self,width,depth,step,ownership,origin=(0,0)):
        self.h=step
        self.origin=np.array(origin,dtype=float)
        self.nx,self.ny=round(width/step),round(depth/step)
        if max(self.nx,self.ny)>1500 or self.nx*self.ny>90000:raise ValueError('mesh limit')
        ix,iy=np.meshgrid(np.arange(self.nx),np.arange(self.ny))
        ids=np.column_stack([ix.ravel(),iy.ravel()])
        zones=np.asarray(ownership(*((ids+.5)*step+self.origin).T),dtype=int)
        self.ij=ids[zones>=0]
        self.zone=zones[zones>=0]
        self.centres=(self.ij+.5)*step+self.origin
        corners=self.ij[:,None,:]+np.array([(0,0),(1,0),(1,1),(0,1)])
        index=corners[:,:,1]*(self.nx+1)+corners[:,:,0]
        u,b=np.unique(index.reshape(-1),return_inverse=True)
        self.conn=b.reshape((-1,4))
        self.pts=np.column_stack((u%(self.nx+1),u//(self.nx+1)))*step+self.origin
        self.dof=(2*self.conn[:,:,None]+[0,1]).reshape((-1,8))
        self.n=2*len(self.pts)
        self.area=np.bincount(self.conn.ravel())*step**2/4
        self.nodal=np.full((self.ny+1,self.nx+1),-1,dtype=int)
        self.nodal[u//(self.nx+1),u%(self.nx+1)]=np.arange(len(u))
        self.big=(self.n,self.n)

    def locate(self,xy):
        p=(np.asarray(xy)-self.origin)/self.h
        ix,iy=np.rint(p).astype(int).T
        if np.any((ix<0)|(iy<0)|(ix>self.nx)|(iy>self.ny)):raise ValueError('outside diaphragm')
        nodes=self.nodal[iy,ix]
        if np.any(nodes<0):raise ValueError('node in opening')
        return nodes

    def along(self,line):
        axis=line.axis
        a,b=sorted((line.start[axis],line.end[axis]))
        t=np.arange(a,b+.1*self.h,self.h)
        xy=np.full((len(t),2),line.cross,dtype=float)
        xy[:,axis]=t
        ids=self.locate(xy)
        if len(t)<2 or abs(t[-1]-b)>1.e-6:raise ValueError('edge discretization')
        return ids,t

    def station(self,line,fraction):
        c=self.centres
        a=line.axis
        s,t=sorted((line.start[a],line.end[a]))
        mask=(c[:,a]>s)&(c[:,a]<t)&np.isclose(np.abs(c[:,1-a]-line.cross),self.h/2,atol=1.e-8)
        ids=np.flatnonzero(mask)
        if not len(ids):raise ValueError('missing boundary cell')
        return ids[np.argmin(abs(c[ids,a]-(s+fraction*(t-s))))]

    def edge_load(self,line,P,loads,span=None):
        ids,x=self.along(line)
        if span is None:span=(x[0],x[-1])
        P[2*ids+1-line.axis]+=consistent(x,*span)[:,None]*loads

    def scatter(self,values):
        i,j=np.broadcast_arrays(self.dof[:,:,None],self.dof[:,None,:])
        return sparse.coo_matrix((values.ravel(),(i.ravel(),j.ravel())),shape=self.big).tocsc()

    def prepare(self,ex,ey,bars,springs):
        """One or more springs per support, represented as (id, axis, stiffness_kip_in, node)."""
        self.k0,self.k1,self.ks=elements()
        self.frame=np.broadcast_to(ex,(len(self.zone),))[:,None,None]*self.k0
        self.frame+=np.broadcast_to(ey,(len(self.zone),))[:,None,None]*self.k1
        self.bars=list(bars)
        edges=[]
        for i,k in enumerate(self.bars):
            l=bars[k]
            nodes,_=self.along(l)
            d=2*nodes+l.axis
            edges.extend((x,y,i) for x,y in zip(d,d[1:]))
        self.springs=springs
        self.sd=np.array([2*p+k for _,k,v,p in springs],dtype=int)
        self.sk=12*np.array([v for _,k,v,p in springs])
        self.force_node=np.array([k for _,k,v,p in springs])
        self.index=np.array([i for i,*_ in springs])
        self.first,self.second,self.group=np.asarray(edges,dtype=int).reshape((-1,3)).T
        self.kfix=sparse.diags(np.bincount(self.sd,self.sk,minlength=self.n),format='csc')
        return self

    def stiffness(self,shear,ea,soften=1.):
        """shear is per zone, kip/ft. EA is per bar line, kip."""
        v=np.asarray(shear)[self.zone]
        k=self.scatter(soften*(self.frame+v[:,None,None]*self.ks))
        x,y=self.first,self.second
        ka=soften*np.asarray(ea)[self.group]/self.h
        kb=sparse.coo_matrix((np.r_[ka,ka,-ka,-ka],(np.r_[x,y,x,y],np.r_[x,y,y,x])),shape=self.big)
        return k+kb.tocsc()+self.kfix

    def solve(self,shear,ea,loads,soften=1.,verify=False):
        loads=np.asarray(loads,dtype=float).reshape(self.n,-1)
        K=self.stiffness(shear,ea,soften)
        lu=splu(K)
        u=lu.solve(loads)
        resid=np.max(abs(K@u-loads))
        if resid>2.e-6*max(1,np.max(abs(loads))) or not np.isfinite(u).all():
            raise ValueError(f'equilibrium residual {resid:.4g}')
        if verify:
            self.balance(u,loads)
        n=loads.shape[1]
        grad=np.einsum('i,eis->es',strain()[2],u[self.dof])/self.h
        s=grad*np.asarray(shear)[self.zone,None]*soften
        force=(u[self.second]-u[self.first])*(np.asarray(ea)[self.group]*soften/self.h)[:,None]
        r=u[self.sd]*self.sk[:,None]
        rel=[]
        for j in range(2):
            ix=self.force_node==j
            avg=np.average(u[self.sd[ix]],weights=self.sk[ix],axis=0)
            rel.append(np.max(abs(u[j::2]-avg),axis=0)*12)
        bars=np.zeros((len(self.bars),n))
        np.maximum.at(bars,self.group,np.abs(force))
        return SimpleNamespace(u=u,restoring=r,stress=s,axial=force,bars=bars,drift=np.asarray(rel),error=resid)

    def balance(self,u,loads):
        residual=loads-self.kfix@u
        torque=self.pts[:,0]@residual[1::2]-self.pts[:,1]@residual[0::2]
        if np.max(abs(torque))>1.e-4 or np.max(abs(residual.reshape(-1,2,u.shape[1]).sum(0)))>1.e-5:
            raise ValueError('global force or torque balance')
