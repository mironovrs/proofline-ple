"""Independent small-instance audits. Run python studies/checks.py from the repository root."""
import itertools
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace as Record

import numpy as np
from shapely.geometry import box
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

import ground
from membrane import Line
import support
import wind


def facade(seed):
    """Make an asymmetric two-zone plate on eight elastic supports, unrelated to any benchmark job."""
    r=np.random.default_rng(seed)
    nx=int(r.integers(6,11))
    ny=int(r.integers(4,8))
    hz=3.
    a,b=hz*nx,hz*ny
    x=hz*int(r.integers(2,nx-1))
    outline=box(0,0,a,b)
    lines=dict(S=Line((0,0),(a,0)),E=Line((a,0),(a,b)),
               N=Line((0,b),(a,b)),W=Line((0,0),(0,b)))
    p=Record(width=a,depth=b,ex=4500.,ey=7300.,level={'L2':hz},outline=outline,
             zones={'left':box(0,0,x,b),'right':box(x,0,a,b)},bars=lines,lines=lines,
             special='right',bay_factor=r.uniform(1,1.4),stiff=np.array([1.,1.05]),
             cases={'X':(90,0.),'T':(0,.12),'U':(90,-.12)},g=r.uniform(15,35,2),
             rod=r.uniform(2,7,4),steel=29000.,wind='Repeatability of the reported means is +/- 0.04 in Cp.',
             panels={},piers=[],loads={},patch={},weld=3.,embed_spacing=6.,base=.5,minimum=2,
             method=Record(line='W',case='X',points=(.25,.5,.75)),
             ratebar=np.array([6.,8.,9.,10.]),rate=np.array([2.,3.]),strength=np.array([150.,275.]),
             anchor_factor=.65,concrete=145.,tie=19.,tieprice=1500.,weldprice=165.,
             allow=np.array([12.,18.,22.,24.]),maxtravel=.4,maxpier=.8,types=2,cap=20000.,
             q=38.,h=14.,asd=.55,torsion=.75)
    p.length=np.array([line.length for line in p.bars.values()])
    p.area=np.array([g.area for g in p.zones.values()])
    for name,l in lines.items():
        inward=name in 'SW'
        amp=r.uniform(.09,.24,size=3)
        p.loads[name]=amp*(1 if inward else -1.)
        for k in range(2):
            tag=name+str(k)
            w=wind.Panel(tag,name,k*l.length/2,(k+1)*l.length/2,16.,8.,[])
            p.panels[tag]=w
            p.piers.append(wind.Pier(w,w.a,w.b,r.uniform(7.,58.),tag))
            p.patch[tag,'wall']=(0.,p.h,None,None)
    mesh=wind.model(p)
    ans=wind.evaluate(p,mesh,np.arange(2),np.arange(4),True)
    return p,mesh,ans


def gradients(p,m,z):
    row,col,dg,da=wind.influence(p,m,z)
    q=np.r_[p.g,p.rod]
    def objective(x):
        result=m.solve(12*x[:2]*p.stiff,p.steel*x[2:],m.force[:,col],verify=True)
        return abs(result.restoring[m.panel_id==row,0].sum())
    ref=np.r_[dg,da]
    errors=[]
    for h in (1.e-2,1.e-3,1.e-4,1.e-5):
        d=np.diag(q*h)
        approx=np.array([(objective(q+v)-objective(q-v))/(2*u*h) for u,v in zip(q,d)])
        errors.append(np.linalg.norm((approx-ref)*q)/max(1.e-9,np.linalg.norm(ref*q)))
    return errors


def extreme_error(p,m,z):
    robust=wind.pressure_bounds(p,m,z)
    A,t,D=wind.load_box(p,m,robust.cp)
    signs=np.array(list(itertools.product((-1.,1.),repeat=len(p.lines)))).T
    # Solve every signed vertex under the actual applied forces, bypassing the
    # unit-response reduction and differentiating neither stiffness nor loads.
    forces=[]
    for case,(az,e) in enumerate(p.cases.values()):
        rhs=A[:,:-1]@(t[:-1,case,None]+D[case,:-1]@signs)
        axis=1 if az%180==0 else 0
        moment=e*(p.width if axis==1 else p.depth)*abs(rhs[axis::2].sum(0))
        forces.append(rhs+A[:,-1,None]*moment)
    from copy import copy
    mm=copy(m)
    mm.force=np.hstack(forces)
    pp=copy(p)
    pp.cases=list(range(mm.force.shape[1]))
    pp.method=copy(p.method)
    pp.method.case=pp.cases[0]
    complete=wind.evaluate(pp,mm,z.deck,z.rods,True)
    return max(abs(complete.ratios[k]-v) for k,v in robust.ratios.items())


def line_case(seed):
    r=np.random.default_rng(seed)
    n=int(r.integers(3,6))
    p=Record(move=350.,dia=18.,ns=6.,motion=r.uniform(0.,.07))
    grids=[]
    source=[]
    x=0
    for j in range(n):
        x+=r.integers(3,16)
        alternatives=[]
        groups=[]
        for flag in (0,1):
            count=int(r.integers(1,4))
            s=r.uniform(.1,.85,count)
            price=r.integers(100,300,count)
            groups.append((np.arange(count),np.full(count,flag),np.full(count,flag*10),s,price))
            alternatives.extend((float(a),float(b),flag) for a,b in zip(s,price))
        source.append(alternatives)
        grids.append(Record(a=Record(station=x),by_depth={30:tuple(groups)},area=np.ones(3)*50,q=np.ones(3)))
    limits=[(b.a.station-a.a.station)*12/p.move*.997 for a,b in zip(grids,grids[1:])]
    # Exhaustive product of alternatives and endpoint movement errors.
    truth={0:math.inf,1:math.inf}
    checked=0
    for picks in itertools.product(*source):
        checked+=1
        if not all(max(abs(u[0]*(1+e*p.motion)-v[0]*(1+f*p.motion))
            for e,f in ((1,1),(1,-1),(-1,1),(-1,-1)))<=delta
            for u,v,delta in zip(picks,picks[1:],limits)):continue
        k=max(t[2] for t in picks)
        truth[k]=min(truth[k],sum(t[1] for t in picks))
    for flag in (0,1):
        chosen=support.chain(p,grids,30,bool(flag))
        value=sum(t.cost for t in chosen) if chosen else math.inf
        if value!=truth[flag]:raise AssertionError((seed,flag,value,truth[flag]))
    return checked,sum(math.isfinite(x) for x in truth.values())


def fixed_case(seed):
    r=np.random.default_rng(seed)
    n=int(r.integers(3,10))
    p=Record(slots=int(r.integers(1,5)),rig=int(r.integers(50,350)))
    groups=[[Record(cost=int(r.integers(30,780)),improved=f,pad=Record(tag=str(i))) for f in (0,1)]
            for i in range(n)]
    found,frontier=support.programme(p,groups)
    brute=[math.inf]*(n+1)
    for flags in itertools.product((0,1),repeat=n):
        m=sum(flags)
        value=sum(g[f].cost for g,f in zip(groups,flags))+(m+p.slots-1)//p.slots*p.rig
        brute[m]=min(brute[m],value)
    if [q.cost for q in frontier]!=brute or found.cost!=min(brute):
        raise AssertionError('fixed charges')
    return 2**n


def stress_error(seed):
    # Independent quadrature of the differential vertical stress.
    t,w=np.polynomial.legendre.leggauss(48)
    rng=np.random.default_rng(seed)
    x,y=rng.uniform(-8.,8.,2)
    b,l,z=rng.uniform(2.,11.,3)
    q=rng.uniform(300,6000)
    r2=(x+t[:,None]*b/2)**2+(y+t[None,:]*l/2)**2+z*z
    value=3*q*z**3/(2*math.pi)*b*l/4*(w@(r2**(-2.5))@w)
    return abs(value-ground.rectangle_stress(x,y,z,b,l,q))/q


def run(n=100):
    derivative=[]
    envelope=[]
    layers=[]
    fixed=[]
    rect=[]
    for k in range(1410,1410+n):
        p,m,z=facade(k)
        derivative.append(gradients(p,m,z))
        envelope.append(extreme_error(p,m,z))
        layers.append(line_case(k))
        fixed.append(fixed_case(k))
        rect.append(stress_error(k))
    err=np.asarray(derivative)
    return {'instances_per_test':n,'first_seed':1410,
        'central_relative_step':[.01,.001,.0001,.00001],
        'gradient_median_relative_l2':np.median(err,axis=0).tolist(),
        'gradient_max_relative_l2':np.max(err,axis=0).tolist(),
        'scalar_envelope_max_absolute_dc_error':float(max(envelope)),
        'wind_vertices':48*n,'fixed_charge_assignments':sum(fixed),
        'chain_combinations':sum(i for i,j in layers),
        'chain_feasible_states':sum(j for i,j in layers),'chain_states':2*n,
        'peak_normalized_rectangle_discrepancy':float(max(rect))}


if __name__=='__main__':
    print(json.dumps(run(),indent=2))
