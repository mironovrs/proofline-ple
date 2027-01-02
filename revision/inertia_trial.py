"""Independent quadrature of invented roof loads, separate from the design."""
import csv
from pathlib import Path
import math
import numpy as np

from membrane import Mesh
import inertia
import section_envelope
from beam_cuts import solve


def model(rng,k):
    nx,ny=rng.integers(5,15,size=2)
    h=float(rng.choice([.5,2.,4.,8.,12.]))
    def owner(x,y):
        return np.where((x>h*1.1)&(y>h*1.1)&(x<3.1*h)&(y<3.1*h)&(k%2==1),-1,0)
    m=Mesh(nx*h,ny*h,h,owner)
    edge=[(row,rng.uniform(.015,.8)) for row in [m.nodal[0,:],m.nodal[-1,:]]]
    pts=[]
    for j in range(1+k%9):
        cell=m.ij[rng.integers(len(m.ij))]
        v=rng.uniform(.03,.97,size=2)
        pts.append((*(h*(cell+v)),float(rng.uniform(1.,27.))))
    return m,rng.uniform(.02,.135),edge,pts


def quadrature(m,area,edges,points):
    """Two-point Gauss in each coordinate, then project using tent distances."""
    h=m.h
    sample=[]
    g=[.5-.5/math.sqrt(3),.5+.5/math.sqrt(3)]
    for x,y in m.centres:
        sample.extend((x+(a-.5)*h,y+(b-.5)*h,area*h*h/4) for a in g for b in g)
    for ids,intensity in edges:
        for i,j in zip(ids,ids[1:]):
            sample.extend((*(m.pts[i]*a+m.pts[j]*(1-a)),h*intensity/2) for a in g)
    sample.extend(points)
    p=np.asarray(sample,float)
    c=np.average(p[:,:2],weights=p[:,2],axis=0)
    d=p[:,:2]-c
    polar=np.sum(p[:,2]*np.sum(d*d,axis=1))
    # Basis evaluated at all integration points, independent of connectivity.
    A=np.maximum(0.,1.-abs(m.pts[:,None]-p[None,:,:2])/h).prod(axis=2)
    loads=p[:,2,None]*np.column_stack([np.ones(len(p)),-d[:,1]/polar,d[:,0]/polar])
    return c,polar,A@loads


def sections(m,area,edges,points,k):
    w=m.h
    s=np.arange(m.nx+1)*w
    intensity=area*w*np.bincount(m.ij[:,0])+sum(r for ids,r in edges)
    impulses=[(x,z) for x,y,z in points]
    fixed=[None,'left','right'][k%3]
    b=section_envelope.integrate(s,intensity,impulses,fixed)
    def moment(x):
        # Split the beam at x. Balance moments of all the loads on one side.
        q=np.clip(x-s[:-1],0,w)
        along=np.sum(intensity*q*(x-s[:-1]-.5*q))
        lump=sum(z*max(x-xp,0.) for xp,z in impulses)
        if fixed=='left':
            # Free part on the right, no assumption about the root moment.
            r=np.clip(s[1:]-x,0,w)
            return -np.sum(intensity*r*(s[1:]-x-.5*r))-sum(z*max(xp-x,0.) for xp,z in impulses)
        return b.reactions[0]*x-along-lump
    discrepancy=0.
    for i,(x,y) in enumerate(zip(s,s[1:])):
        q=[x,*sorted({t for t,z in impulses if x<t<y}),y]
        candidates=list(q)
        slopes=[]
        for a,end in zip(q,q[1:]):
            centre=(a+end)/2
            # Reconstruct the quadratic on the interval from three moments.
            m1,m2,m3=map(moment,[a,centre,end])
            v=2*(m1-2*m2+m3)
            u=m3-m1-v
            slopes.extend((abs(u/(end-a)),abs((u+2*v)/(end-a))))
            if v and 0<-u/(2*v)<1:candidates.append(a-(end-a)*u/(2*v))
        maximum=max(abs(moment(t)) for t in candidates)
        discrepancy=max(discrepancy,abs(b.peak[i]-maximum),abs(abs(moment(b.where[i]))-maximum),
                        abs(b.shear[i]-max(slopes)))
    return b,discrepancy


def evaluate(k,rng):
    m,area,edges,points=model(rng,k)
    field=inertia.integrate(m,area,edges,points)
    centroid,polar,loads=quadrature(m,area,edges,points)
    moment_error=float(max(abs(polar-field.polar)/polar,np.max(abs(field.centre-centroid))/m.h))
    nodal_error=float(np.max(abs(loads-np.column_stack((field.weight,field.unit_couple.reshape(-1,2))))))
    old=inertia.integrate(m,area,edges,[]).weight.copy()
    for x,y,w in points:
        j=np.argmin(((m.pts-[x,y])**2).sum(axis=1))
        old[j]+=w
    drift=float(np.linalg.norm(np.average(m.pts,axis=0,weights=old)-centroid)/m.h)
    beam,discrepancy=sections(m,area,edges,points,k)
    fixed=[None,'left','right'][k%3]
    # At grid stations the consistent nodal reduction must have exactly the
    # same moments and reactions as integrating the actual positions.
    check=solve(np.arange(m.nx+1)*m.h,m.pts[:,0],field.weight,fixed)
    def gap(a,b):return max(abs(x-y) for x,y in zip(a,b,strict=True))
    station_error=max(gap(beam.moments,check.moments),gap(beam.reactions,check.reactions))
    if max(moment_error,nodal_error)>1.e-8 or station_error>1.e-7 or discrepancy>1.e-6:
        raise ValueError((k,moment_error,nodal_error,station_error,discrepancy))
    return dict(case=k,points=len(points),edge='simple' if fixed is None else fixed,grid_bias=drift,
                transfer_error=nodal_error,relative_error=moment_error,section_error=discrepancy,
                station_error=station_error,peak_away=int(max(beam.peak)-max(check.peak)>1.e-7),
                shear_away=int(max(beam.shear)-max(abs(x) for x in check.shear)>1.e-7))


def study(out,n=240):
    rng=np.random.default_rng(430639)
    cases=[evaluate(i,rng) for i in range(n)]
    with Path(out).open('w',encoding='utf-8',newline='') as fp:
        dest=csv.DictWriter(fp,fieldnames=cases[0].keys(),lineterminator='\n')
        dest.writeheader()
        dest.writerows(cases)
    return dict(cases=len(cases),points=sum(x['points'] for x in cases),
          shifted=sum(x['grid_bias']>1.e-8 for x in cases),
          median_drift=float(np.median([r['grid_bias'] for r in cases])),
          **{k:sum(r[k] for r in cases) for k in ('shear_away','peak_away')},
          **{k:max(r[k] for r in cases) for k in ('transfer_error','relative_error','station_error','section_error')})


if __name__=='__main__':
    import sys
    print(study(sys.argv[1]))
