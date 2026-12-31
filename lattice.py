"""Small-strain rectangular roof diaphragm. Feet in plan, kip and inch internally."""
from dataclasses import dataclass
import numpy as np
from scipy import sparse
from scipy.sparse.linalg import splu


@dataclass(frozen=True)
class Frame:
    axis:int
    wall:float
    start:float
    end:float
    k:float
    name:str=''


@dataclass(frozen=True)
class Case:
    action:str
    axis:int
    force:float
    eccentricity:float=0.
    multiplier:float=1.
    collector:float=1.


class Grid:
    """Axial lines + one constant shear mode per panel + discrete frame springs.

    Displacement order is u,v at each node, x varying fastest. The panel B row
    averages the two differences on opposed sides for each displacement gradient.
    """
    def __init__(self,width,depth,dx,dy,axial,edge,frames,drag=None):
        self.nx=nx=round(width/dx)
        self.ny=ny=round(depth/dy)
        if abs(nx*dx-width)>1.e-6 or abs(ny*dy-depth)>1.e-6 or min(nx,ny)<1:
            raise ValueError('incompatible bay lengths')
        self.size=width,depth
        self.step=dx,dy
        self.area=dx*dy*144
        self.ndof=n=2*(nx+1)*(ny+1)
        self.dofs=np.arange(n).reshape(ny+1,nx+1,2)
        x,y=np.meshgrid(np.arange(nx+1)*dx,np.arange(ny+1)*dy)
        self.xy=np.array([x.ravel(),y.ravel()])
        def operator(ids,values):
            ids=np.reshape(ids,(-1,len(values)))
            ind=np.repeat(np.arange(len(ids)),len(values))
            return sparse.csr_matrix((np.tile(values,len(ids)),(ind,ids.ravel())),shape=(len(ids),n))
        p=self.dofs
        ids=np.concatenate([p[:-1,:-1],p[:-1,1:],p[1:,1:],p[1:,:-1]],axis=2)
        a,b=1/(24*dy),1/(24*dx)
        self.B=operator(ids,[-a,-b,-a,b,a,b,a,-b])
        self.frames=[]
        weights=np.zeros(n)
        for f in frames:
            ends=[]
            for loc in (f.start,f.end):
                xy=(loc,f.wall) if f.axis==0 else (f.wall,loc)
                i,j=round(xy[0]/dx),round(xy[1]/dy)
                if (not 0<=i<=nx or not 0<=j<=ny or abs(xy[0]-i*dx)>1.e-5
                        or abs(xy[1]-j*dy)>1.e-5 or f.k<=0):
                    raise ValueError('frame connection is off grid')
                d=p[j,i,f.axis]
                weights[d]+=f.k/2
                ends.append(d)
            self.frames.append((f,ends))
        self.weights=weights
        self.bars=[]
        stiffness=sparse.diags(weights,format='csr')
        for axis in (0,1):
            dofs=p[:,:,axis] if axis==0 else p[:,:,axis].T
            members=np.stack([dofs[:,:-1],dofs[:,1:]],axis=-1)
            border=np.zeros(members.shape[:2],dtype=bool)
            border[[0,-1]]=True
            k=(axial[axis]+edge*border)/(12*self.step[axis])
            D=operator(members,[-1.,1.])
            stiffness+=D.T@sparse.diags(k.ravel())@D
            targets=np.zeros_like(border)
            centers=(np.arange(members.shape[1])+.5)*self.step[axis]
            for f,_ in self.frames:
                if f.axis==axis:
                    reach=drag if drag is not None else f.end-f.start
                    targets[round(f.wall/self.step[1-axis])]|=(centers>=f.start-reach)&(centers<=f.end+reach)
            self.bars.append((sparse.diags(k.ravel())@D,border.ravel(),targets.ravel()))
        self.k0=stiffness
        self._data={}

    def loading(self,c):
        force=c.force*c.multiplier
        axis=c.axis
        ortho=1-axis
        dof=self.dofs[:,:,axis]
        if axis==1:dof=dof.T
        w=np.ones_like(dof,dtype=float)
        w[[0,-1],:]*=.5
        w[:,[0,-1]]*=.5
        if c.action=='wind':w[:,1:-1]=0.
        elif c.action!='seismic':raise ValueError(c.action)
        rhs=np.zeros(self.ndof)
        rhs[dof]=force*w/w.sum()
        # A self-equilibrated edge couple has no resultant. Distribute by tributary length.
        if c.eccentricity:
            shape=np.ones(dof.shape[1])
            shape[[0,-1]]=.5
            edge=force*c.eccentricity*shape/shape.sum()
            rhs[dof[0]]-=edge
            rhs[dof[-1]]+=edge
        if abs(rhs.sum()-force)>1.e-8:raise ValueError('force imbalance')
        arms=self.xy[ortho]-self.size[ortho]/2
        if abs(arms@rhs[axis::2]-force*c.eccentricity*self.size[ortho])>1.e-6:
            raise ValueError('application point error')
        return rhs

    def analyse(self,g,cases,regularizer=1.e-6):
        """One sparse factorization, many loads. No stabilizer is counted as a real support."""
        g=np.asarray(g,dtype=float).reshape(-1)
        if len(g)!=self.nx*self.ny or np.any(g<0) or not np.isfinite(g).all():
            raise ValueError('invalid panel shear stiffness')
        cases=tuple(cases)
        if cases not in self._data:
            self._data[cases]=np.stack([self.loading(c) for c in cases],axis=1)
        rhs=self._data[cases]
        K=self.k0+self.B.T@sparse.diags(g*self.area)@self.B+sparse.eye(self.ndof)*regularizer
        u=splu(K.tocsc()).solve(rhs)
        residual=np.max(np.abs(K@u-rhs),axis=0)
        if not np.all(np.isfinite(u)) or residual.max()>1.e-4:raise ValueError('equilibrium residual')
        flows=(self.B@u)*g[:,None]*12000
        bar_forces=[D@u for D,_,_ in self.bars]
        out=[]
        for j,c in enumerate(cases):
            d=c.axis
            disp=u[d::2,j]
            springs=np.array([u[ids,j] for f,ids in self.frames if f.axis==d])
            # Diaphragm distortion is measured relative to the moving supports.
            # Subtract the translation and rotation of the chord joining the two
            # mean frame-line displacements. Keep absolute roof travel separately.
            anchor=[(f.wall,float(u[ids,j].mean())) for f,ids in self.frames if f.axis==d]
            ends=sorted(set(x for x,_ in anchor))
            y0=[np.mean([v for x,v in anchor if x==s]) for s in ends]
            reference=np.interp(self.xy[1-d],ends,y0) if ends else np.zeros_like(disp)
            chord=abs(bar_forces[1-d][self.bars[1-d][1],j]).max(initial=0.)
            collector=abs(bar_forces[d][self.bars[d][2],j]).max(initial=0.)
            load=c.force*c.multiplier
            reaction=(self.weights[d::2]@disp)
            out.append(dict(q=abs(flows[:,j]).reshape(self.ny,self.nx),
                          displacement=float(abs(disp-reference).max()),
                          travel=float(abs(disp).max()),
                          vector=float(np.hypot(u[0::2,j],u[1::2,j]).max()),
                          chord=float(chord),collector=float(collector*c.collector),
                          storey=float(np.mean(abs(springs))) if springs.size else 0.,
                          imbalance=float(abs(load-reaction)/abs(load)),
                          stability=float(regularizer*abs(u[:,j]).sum()/abs(load)),
                          residual=float(residual[j])))
        return out


def series(strips,n,void_policy='cut'):
    """Effective panel G' for stacked strips of equal depth.

    A complete cut has no shear path in this model. The alternative homogenized
    policy is a sensitivity test with the surviving height fraction as penalty.
    """
    strips=np.asarray(strips,float)
    if strips.shape[0]%n:raise ValueError('last strip is fractional')
    stack=strips.reshape(-1,n,strips.shape[1])
    live=stack>0
    count=live.sum(axis=1)
    flex=np.divide(1.,stack,out=np.zeros_like(stack),where=live).sum(axis=1)
    geff=np.divide(count,flex,out=np.zeros_like(flex),where=flex>0)
    if void_policy=='cut':return np.where(count==n,geff,0.)
    if void_policy=='net':return geff*count/n
    raise ValueError(void_policy)


def member_adjoint(grid,g,cases,regularizer=1.e-6):
    """Gradient of the active absolute collector force w.r.t. panel stiffness.

    For a fixed bar selector L, z solves K z = L^T. The derivative of L u
    is -area * (B z) * (B u) for each independent panel modulus. At a tie
    this returns one branch derivative; always re-solve after a change.
    """
    g=np.asarray(g,float)
    K=grid.k0+grid.B.T@sparse.diags(g.ravel()*grid.area)@grid.B+sparse.eye(grid.ndof)*regularizer
    lu=splu(K.tocsc())
    U=lu.solve(np.column_stack([grid.loading(c) for c in cases]))
    out=[]
    for j,c in enumerate(cases):
        D,_,mask=grid.bars[c.axis]
        mapped=D[mask]*c.collector
        u=U[:,j]
        force=mapped@u
        i=int(np.argmax(np.abs(force)))
        row=mapped[i].toarray().ravel()*np.sign(force[i])
        z=lu.solve(row,trans='T')
        gradient=-grid.area*(grid.B@u)*(grid.B@z)
        out.append((abs(float(force[i])),gradient.reshape(g.shape)))
    return sorted(out,key=lambda r:-r[0])


def pullback(field,panel_gradient,n):
    """Derivative through the harmonic-mean series rule with cuts."""
    field=np.asarray(field,float)
    valid=field>0
    eff=series(field,n)
    numerator=np.repeat(panel_gradient*eff**2/n,n,axis=0)
    return np.divide(numerator,field**2,out=np.zeros_like(field),where=valid)
