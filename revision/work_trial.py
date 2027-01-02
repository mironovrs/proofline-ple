"""What can static closure miss in a membrane calculation?

Only synthetic meshes. Perturb one reported load vector after solving.
The third perturbation is in the null space of the reaction and work
tests. Each field changes, while material properties, solutions, applied
force units, support points and all reported support reactions stay fixed.
"""
from pathlib import Path
import csv
import numpy as np
from membrane import Line,Mesh
import virtual_work


def generate(rng,i):
    h=rng.choice([.5,1.25,2.5,4.,7.5])
    nx,ny=rng.integers(7,18),rng.integers(4,14)
    width,height=nx*h,ny*h
    def zones(x,y):
        v=(x>.4*width).astype(int)+2*(y>.6*height).astype(int)
        if i%2:v[(x>.35*width)&(x<.62*width)&(y>.25*height)&(y<.71*height)]=-1
        return v
    mesh=Mesh(width,height,h,zones)
    lines=[Line(*a) for a in [((0,0),(width,0)),((width,height),(0,height)),
                              ((0,height),(0,0)),((width,0),(width,height))]]
    springs=[]
    for k,line in enumerate(lines):
        points=mesh.along(line)[0]
        for j in rng.choice(points,size=3,replace=False):
            springs.append((k,line.axis,rng.uniform(30,3000),int(j)))
    if i%3==0:springs.append(springs[0])
    x=rng.uniform(1200,22000,len(mesh.zone))
    y=rng.uniform(1000,25000,len(mesh.zone))
    bars={str(j):ln for j,ln in enumerate(lines)} if i%7 else {}
    mesh.prepare(x,y,bars,springs)
    g=rng.uniform(150,1600,4)
    ea=rng.uniform(18000,260000,len(bars))
    f=rng.normal(size=(mesh.n,4))
    z=mesh.solve(g,ea,f,verify=True)
    ks=[q[2] for q in springs]
    return mesh,z,f,(x,y,g,ea,ks)


def disagreements(m,z,f):
    # The first seven nodes on the lower edge have the same ordinate.
    ids=2*np.flatnonzero(m.pts[:,1]==0)[:7]
    assert len(ids)==7
    base=np.array([1.,0,0,0,0,0,0])
    dipole=np.array([1.,-1.,0,0,0,0,0])
    # Make the perturbation orthogonal to the displacement vectors in
    # all four load cases. These seven edge forces do real local
    # work, but the contributions cancel in the global cross-products.
    A=np.vstack([np.ones(len(ids)),z.u[ids].T])
    null=np.linalg.svd(A,full_matrices=True)[2][-1]
    for name,q in [('intact',0*base),('one_node',base),('opposed',dipole),('orthogonal',null)]:
        other=f.copy()
        other[ids,0]+=q/np.linalg.norm(q) if np.linalg.norm(q)>0 else q
        yield name,other


def test(m,z,original,load,params):
    try:m.balance(z.u,load)
    except ValueError:global_ok=False
    else:global_ok=True
    # Give the work control perfect knowledge of the unperturbed internal
    # quadratic form. A tolerance is needed only for finite precision.
    ref=original.T@z.u
    now=load.T@z.u
    energy=np.max(abs(np.diag(now-ref)))
    reciprocal=np.max(abs(now-now.T))
    work_ok=max(energy,reciprocal)<=2.e-7*max(1,np.max(abs(ref)))
    try:
        diagnostic=virtual_work.verify(m,z,load,*params)
        local_ok=True
    except ValueError as exc:
        if str(exc)!='nodal force imbalance':raise
        diagnostic=None
        local_ok=False
    return dict(resultant=int(global_ok),work=int(work_ok),nodal=int(local_ok),
                gap=float(energy),betti=float(reciprocal),imbalance=diagnostic.imbalance if local_ok else '')


def study(n=360,seed=6372201):
    rng=np.random.default_rng(seed)
    for i in range(n):
        m,z,f,params=generate(rng,i)
        for k,rhs in disagreements(m,z,f):
            yield dict(case=i,load=k,elements=len(m.zone),dofs=m.n,
                       cases=f.shape[1],**test(m,z,f,rhs,params))


def example(target):
    """Keep the seven coordinates and the load changes in the first case."""
    m,z,f,params=generate(np.random.default_rng(6372201),0)
    ids=2*np.flatnonzero(m.pts[:,1]==0)[:7]
    samples=[]
    for kind,rhs in disagreements(m,z,f):
        diff=rhs-f
        if not np.allclose(diff[ids,0]@z.u[ids,:],diff[:,0]@z.u):raise ValueError('incomplete strip')
        for i,j in enumerate(ids):
            samples.append(dict(load=kind,index=i,position_ft=float(m.pts[j//2,0]),delta_kip=float(diff[j,0]),
                                **{'u'+str(c+1)+'_ft':float(z.u[j,c]) for c in range(4)}))
    with target.open('w',encoding='utf-8',newline='') as fp:
        wr=csv.DictWriter(fp,fieldnames=samples[0],lineterminator='\n')
        wr.writeheader()
        wr.writerows(samples)


def surface(target):
    """Horizontal displacement in the first load case, before any edits."""
    m,z,_,_=generate(np.random.default_rng(6372201),0)
    if len(m.conn)!=m.nx*m.ny:raise ValueError('surface requires the full example rectangle')
    with target.open('w',encoding='utf-8',newline='') as fp:
        wr=csv.writer(fp,lineterminator='\n')
        wr.writerow(['x_ft','y_ft','u_ft'])
        for (x,y),u in zip(m.pts,z.u[::2,0],strict=True):wr.writerow([float(x),float(y),float(u)])


def write(target):
    surface(target.with_name('field.csv'))
    example(target.with_name('work_example.csv'))
    data=list(study())
    with target.open('w',encoding='utf-8',newline='') as fp:
        w=csv.DictWriter(fp,fieldnames=data[0],lineterminator='\n')
        w.writeheader()
        w.writerows(data)
    result={}
    for k in ('intact','one_node','opposed','orthogonal'):
        group=[r for r in data if r['load']==k]
        result[k]=dict(n=len(group),**{t:sum(r[t] for r in group) for t in ('resultant','work','nodal')},
                       combined=sum(r['resultant']*r['work'] for r in group))
    result['components']=sum(r['dofs']*r['cases'] for r in data if r['load']=='intact')
    result['worst_clean']=max((r['imbalance'] for r in data if r['load']=='intact' and r['nodal']),default=None)
    return result


if __name__=='__main__':
    import sys
    print(write(Path(sys.argv[1])))
