"""Independent recovery for orthotropic, bilinear square membranes.

The production calculation assembles a sparse stiffness matrix by Gauss
quadrature. Here the primary quantities are the four corner translations
of each square. Integrate their strain polynomials analytically. Differentiate
half the quadratic form, sum internal forces by node and compare them with
each applied nodal load. No stiffness matrix or FE strain routine is reused.

The check shares geometry, connectivity, prescribed material properties,
applied loads and computed translations with the design. Agreement cannot
establish which diagram, pressure convention or material was appropriate.
"""
from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class Work:
    cases:int
    dofs:int
    imbalance:float
    work_error:float
    reciprocal:float
    stored:tuple
    shares:tuple


def local(ex,ey,shear,x,y):
    """Corner order SW, SE, NE, NW. Multiplying gradients by h cancels the Jacobian."""
    def modes(v):
        a,b,c,d=v
        return ((b-a+c-d)/2,(d-a+c-b)/2,(a-b)+(c-d))
    ax,bx,hx=modes(x)
    ay,by,hy=modes(y)
    distortion=bx+ay
    # A scalar field is a + b*s + c*t + d*s*t on [-1/2,1/2]^2.
    # Derivative products therefore need only E[s]=0 and E[s^2]=1/12.
    normal=ex*(ax**2+hx**2/12)+ey*(by**2+hy**2/12)
    slide=shear*(distortion**2+(hx**2+hy**2)/12)
    xx=ex*ax/2
    yy=ey*by/2
    xy=shear*distortion/2
    xx1=(ex+shear)*hx/12
    yy1=(ey+shear)*hy/12
    def forces():
        for i,j in [(-1,-1),(1,-1),(1,1),(-1,1)]:
            yield i*xx+j*xy+i*j*xx1,j*yy+i*xy+i*j*yy1
    return normal,slide,shear*distortion,forces()


def verify(m,z,loads,ex,ey,shear,ea,springs):
    """Internal ft and kip, except individual spring constants in kip/in."""
    u=np.asarray(z.u,dtype=float)
    f=np.asarray(loads,dtype=float)
    if f.ndim==1:f=f[:,None]
    if u.shape!=f.shape or u.ndim!=2 or len(u)!=len(m.pts)*2 or not (1<=u.shape[1]<=64):
        raise ValueError('incompatible force and translation arrays')
    if m.h<=0 or not np.isfinite(m.h) or len(m.zone)*u.shape[1]>2_000_000:
        raise ValueError('unsupported grid')
    def check(v):
        if not np.isfinite(v).all():raise ValueError('nonfinite virtual work')
        return v
    def rigidities(v,n):
        values=check(np.broadcast_to(np.asarray(v,float),(n,)))
        if np.any(values<=0):raise ValueError('nonpositive rigidity')
        return values[:,None]
    check(u)
    check(f)
    count=len(m.zone)
    if not count or np.min(m.zone)<0:raise ValueError('unassigned cell')
    G=rigidities(np.asarray(shear)[m.zone],count)
    X,Y=[rigidities(v,count) for v in (ex,ey)]
    def corner(axis):return [u[2*nodes+axis] for nodes in m.conn.T]
    a,b,t,forces=local(X,Y,G,corner(0),corner(1))
    internal=np.zeros_like(f)
    for ids,(fx,fy) in zip(m.conn.T,forces,strict=True):
        np.add.at(internal,2*ids,fx)
        np.add.at(internal,2*ids+1,fy)
    def matches(expected,actual,field):
        if (np.shape(expected)!=np.shape(actual) or
                not np.allclose(check(expected),check(actual),rtol=2.e-8,atol=2.e-8)):
            raise ValueError(field+' recovery mismatch')
    matches(t/m.h,z.stress,'centre shear')
    # Recover the length and direction from the actual endpoints.
    d=m.pts[m.second//2]-m.pts[m.first//2]
    h=np.linalg.norm(d,axis=1)
    if (np.any(m.first%2!=m.second%2) or np.any(m.first%2!=np.argmax(abs(d),axis=1)) or
            not np.allclose(h,m.h,rtol=1.e-10,atol=1.e-10)):
        raise ValueError('inconsistent bar endpoints')
    extension=u[m.second]-u[m.first]
    axial=extension*rigidities(np.asarray(ea)[m.group],len(h))/h[:,None]
    matches(axial,z.axial,'axial force')
    np.add.at(internal,m.first,-axial)
    np.add.at(internal,m.second,axial)
    pull=u[m.sd]*12*rigidities(springs,len(m.sd))
    matches(pull,z.restoring,'spring')
    np.add.at(internal,m.sd,pull)
    force_error=np.max(abs(check(internal)-f),axis=0)
    if np.any(force_error>2.e-6*np.maximum(1,np.max(abs(f),axis=0))):
        raise ValueError('nodal force imbalance')
    parts=check(np.stack([v.sum(axis=0) for v in (a,b,axial*extension,pull*u[m.sd])]))
    own=parts.sum(axis=0)
    cross=check(f.T@u)
    error=abs(own-np.diag(cross))/np.maximum(1,own)
    betti=abs(cross-cross.T)/np.maximum(1,np.sqrt(np.outer(own,own)))
    if max(error.max(),betti.max())>2.e-7:raise ValueError('work or reciprocity mismatch')
    # The energy components are quadratic forms. Divide by two for stored work.
    scale=float(own.sum())
    shares=tuple(map(float,parts.sum(axis=1)/scale)) if scale>0 else (0.,0.,0.,0.)
    return Work(u.shape[1],len(u),float(force_error.max()),float(error.max()),float(betti.max()),
                tuple(map(float,own*.5)),shares)


def note(records):
    """Use a legible scale for machine-roundoff quantities."""
    n=sum(v.dofs*v.cases for v in records)
    residual=max(v.imbalance for v in records)
    gap=max(v.work_error for v in records)
    reciprocity=max(v.reciprocal for v in records)
    return (f'Checked {n:,} nodal force components in the semi-rigid model. '
            f'Largest imbalance {residual:.2g} kip. Scaled work gap {gap:.2g}, '
            f'reciprocity gap {reciprocity:.2g}. Integrated the bilinear corner fields directly, '
            'including variation inside each square. Added axial bars and springs, then compared '
            'twice the stored energy with force times displacement. Cross-load work must be symmetric. '
            'Work scales have a floor of one kip-ft. Mesh, loads and materials are shared inputs.')
