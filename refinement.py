"""A change in sampling area can dominate a mesh comparison.

The service mesh defines acceptance. The finer mesh is a diagnostic. Report
both the most-loaded fine cell and the largest signed average over an original
cell, using a distinct column for each load case and one capacity per zone.
"""
from dataclasses import dataclass
import math
import numpy as np


@dataclass(frozen=True)
class Field:
    step: float
    count: int
    overloads: int
    raw: float
    fixed: float
    zone: int
    case: int
    x: float
    y: float
    demand: tuple


def measure(grid,stress,capacity,reference):
    """Stress in kip/ft. Capacity and returned zone demands in lb/ft."""
    stress=np.asarray(stress,float)
    capacity=np.asarray(capacity,float)
    n=round(reference/grid.h)
    if n<1 or not math.isclose(n*grid.h,reference,rel_tol=1.e-10):
        raise ValueError('incompatible cell size')
    if (stress.ndim!=2 or len(stress)!=len(grid.zone) or not stress.size
            or not np.isfinite(stress).all() or capacity.ndim!=1
            or not np.isfinite(capacity).all() or (capacity<=0).any()
            or np.min(grid.zone)<0 or np.max(grid.zone)>=len(capacity)):
        raise ValueError('invalid field or capacity')
    # Mesh guarantees one record per integer coordinate. Make sure a block
    # never crosses a zone boundary or a hole, even for equal strengths.
    keys,idx,size=np.unique(grid.ij//n,axis=0,return_inverse=True,return_counts=True)
    idx=idx.ravel()
    owner=np.full(len(keys),-1,dtype=int)
    np.maximum.at(owner,idx,grid.zone)
    if np.any(size!=n*n) or np.any(owner[idx]!=grid.zone):
        raise ValueError('incomplete or mixed block')
    summed=np.zeros((len(keys),stress.shape[1]))
    np.add.at(summed,idx,stress)
    ratio=abs(stress)*1000/capacity[grid.zone,None]
    fixed=abs(summed)*(1000/(n*n))/capacity[owner,None]
    row,column=np.unravel_index(ratio.argmax(),ratio.shape)
    demand=np.zeros(len(capacity))
    np.maximum.at(demand,grid.zone,abs(stress).max(axis=1)*1000)
    return Field(float(grid.h),len(ratio),int((ratio.max(axis=1)>1).sum()),
                 float(ratio.max()),float(fixed.max()),int(grid.zone[row]),int(column),
                 *map(float,grid.centres[row]),tuple(map(float,demand)))


def alternatives(deck,demand,area,price,g,strength,kinds,available,limit=20):
    """Catalogue moves with a fixed set of bars.

    A prescribed shear and a prescribed strain give two different estimates
    of what a material swap might do. Explore the cheapest, the best fixed-
    shear and the best stiffness-sensitive designs. Estimates order solves
    only. All acceptance decisions require reassembly and equilibrium.
    """
    deck=np.asarray(deck,dtype=int)
    area,price,g,strength,demand=(np.asarray(v,float) for v in (area,price,g,strength,demand))
    if (deck.ndim!=1 or area.shape!=deck.shape or demand.shape!=deck.shape or
            price.ndim!=1 or price.shape!=strength.shape or price.shape!=g.shape or
            any((a<=0).any() for a in (area,g,strength)) or
            any(not np.isfinite(a).all() for a in (area,price,g,strength,demand)) or
            not math.isfinite(available) or np.any(deck<0) or np.any(deck>=len(g))):
        raise ValueError('catalogue or zone data')
    ratios=demand/strength[deck]
    active=np.flatnonzero(ratios>1)
    if not active.size or limit<=0:return []
    groups=[active]
    for i in sorted(active,key=lambda i:-ratios[i])[:4]:
        groups.extend([[i],np.flatnonzero(deck==deck[i])])
    groups.append(np.flatnonzero(np.isin(deck,deck[active])))
    groups.append(np.arange(len(deck)))
    choices={}
    def add(x):
        key=tuple(map(int,x))
        if key in choices or len(set(key))>kinds or np.array_equal(x,deck):return
        money=float(area@price[x])
        if money>available+1.e-7:return
        base=demand/strength[x]
        changed=base*(g[x]/g[deck])
        # Do not keep a move that cannot help any currently critical zone.
        if not np.any(np.minimum(base,changed)[active]<ratios[active]-1.e-10):return
        m=float(max(base))
        s=float(max(changed))
        centre=float(max(base*np.sqrt(g[x]/g[deck])))
        choices[key]=(max(0,m-1),max(0,centre-1),max(0,s-1),money,m,centre,s)
    for indices in groups:
        for j in range(len(strength)):
            x=deck.copy()
            x[indices]=j
            add(x)
    # A critical zone may warrant a new grade when the distinct-type cap
    # already binds. Consolidate a cheaper low-utilization grade elsewhere.
    used=sorted(set(deck))
    if len(used)==kinds and len(used)>1:
        for i in used:
            for j in used:
                if i==j:continue
                x=np.where(deck==i,j,deck)
                for k in range(len(strength)):
                    trial=x.copy()
                    trial[active]=k
                    add(trial)
    orders=((0,3,4),(1,3,5),(2,3,6),(4,3),(5,3),(6,3))
    streams=[sorted(choices,key=lambda x:tuple(choices[x][i] for i in order)) for order in orders]
    kept={}
    for batch in zip(*streams):
        for key in batch:
            kept[key]=None
            if len(kept)==limit:break
        if len(kept)==limit:break
    return [np.asarray(key,dtype=int) for key in kept]


def choose(incumbent,diagnosis,trials,check,solve,limit=6,previous=None,force=False):
    """Retain the incumbent unless a *fully* checked repair clears both tests.

    'check' returns a verified object or None. 'solve' returns a new Field.
    Both must correspond to this exact material order. No partial credit for
    reducing one peak if any engineering constraint fails.
    """
    if diagnosis is None or (diagnosis.raw<=1 and not force):
        return incumbent,diagnosis,0,0
    best,field=(incumbent,diagnosis) if previous is None else previous
    if best is not incumbent and (field is None or not all(0<=v<=1 for v in (field.raw,field.fixed))):
        raise ValueError('infeasible initial repair')
    offered=reruns=0
    for trial in trials:
        if reruns>=limit:break
        offered+=1
        verified=check(trial)
        if verified is None or not math.isfinite(verified.cost):continue
        if best is not incumbent and verified.cost>=best.cost-1.e-7:continue
        reruns+=1
        detail=solve(verified)
        if detail is None or not all(0<=v<=1 for v in (detail.raw,detail.fixed)):continue
        best,field=verified,detail
    return best,field,offered,reruns


def savings(deck,demand,area,price,g,strength,kinds,available,slope,limit=16):
    """Propose lower cost orders after the first feasible design.

    Interleave a finite or local catalogue with downward substitutions.
    Explicitly try the universal cheapest cover. With a fixed non-deck cost
    floor it supplies a valid lower bound, even if the cover is infeasible.
    """
    x=np.asarray(deck,int)
    demand,area,price,g,strength=map(np.asarray,(demand,area,price,g,strength))
    n=len(x)
    if limit<1 or n==0 or kinds<1:return []
    floor=float(price.min()*area.sum())
    if floor>=available-1.e-7:return []
    cheap=int(np.argmin(price))
    uniform=tuple([cheap]*n)
    seen={tuple(x)}
    pool={}
    def add(key):
        if key in seen or len(set(key))>kinds:return
        seen.add(key)
        order=np.asarray(key,dtype=int)
        cost=float(price[order]@area)
        if cost>=available-1.e-7:return
        delta=slope@(g[order]/g[x]-1.)
        peak=float(np.max(abs(demand+delta)/strength[order]))
        alternate=float(np.max(abs(demand+.5*delta)/strength[order]))
        pool[key]=(cost,peak,max(peak,alternate),sum(order!=x))
    add(uniform)
    for y in catalogue(x,demand,area,price,g,strength,kinds,available,slope,limit=4*limit):
        add(tuple(y))
    grades=list(dict.fromkeys([*np.argsort(price)[:8],*sorted(set(x))]))
    for j in grades[:14]:
        add(tuple([j]*n))
        cheaper=price[j]<price[x]
        changed=x.copy()
        for i in np.argsort(-area*(price[x]-price[j]))[:32]:
            if not cheaper[i]:continue
            trial=x.copy()
            trial[i]=j
            add(tuple(trial))
            if demand[i] <= strength[j]:
                changed[i]=j
                add(tuple(changed))
    # Each ranking defines a different tradeoff. No predicted peak is used
    # to certify or permanently blacklist a candidate.
    def nominal(k):
        cost,peak,risk,changes=pool[k]
        return (max(0.,peak-1.),cost,risk,changes)
    def conservative(k):
        cost,peak,risk,changes=pool[k]
        return (max(0.,risk-.99),cost,risk,changes)
    def local(k):
        cost,peak,risk,changes=pool[k]
        return (max(0.,peak-1.),changes,cost,peak)
    streams=[sorted(pool,key=key) for key in (nominal,pool.get,conservative,local)]
    orders={}
    if uniform in pool:orders[uniform]=None
    for batch in zip(*streams):
        for order in batch:
            orders[order]=None
        if len(orders)>=limit:break
    return [np.asarray(key,dtype=int) for key in list(orders)[:limit]]


def trim(incumbent,diagnosis,trials,lower,check,solve,limit=3):
    """Safe incumbent. Only a strictly cheaper, independently solved move may replace it.

    lower(x) must charge each irrevocable item once, including any unavoidable
    non-deck costs. It must not include estimates of optional connection work.
    """
    if diagnosis is None or not all(0<=v<=1 for v in (diagnosis.raw,diagnosis.fixed)):
        raise ValueError('begin with a verified design')
    best,field=incumbent,diagnosis
    count=fine=0
    for x in trials:
        if fine>=limit:break
        bound=lower(x)
        if not math.isfinite(bound) or bound>=best.cost-1.e-7:continue
        count+=1
        proposed=check(x)
        if proposed is None or not math.isfinite(proposed.cost):continue
        if proposed.cost<bound-1.e-6:raise ValueError('invalid lower cost bound')
        if proposed.cost>=best.cost-1.e-7:continue
        fine+=1
        detail=solve(proposed)
        if detail is None or not all(0<=v<=1 for v in (detail.raw,detail.fixed)):continue
        best,field=proposed,detail
    return best,field,count,fine


def influence(grid,result,shear,ea,capacity,limit=8):
    """Fixed-cell gradients in lb/ft per fractional change in zone stiffness.

    Differentiate K u = f and the signed local observable at the active cell
    of each selected zone. The direct derivative of the constitutive law is
    as important as load redistribution. At ties this uses a single active
    branch. Derivatives propose orders and never certify them.
    """
    from membrane import strain
    from scipy.sparse.linalg import splu
    shear=np.asarray(shear,float)
    capacity=np.asarray(capacity,float)
    if shear.shape!=capacity.shape or not len(shear) or limit<1:raise ValueError('zones')
    if not np.all(np.isfinite(shear)&np.isfinite(capacity)&(shear>0)&(capacity>0)):
        raise ValueError('invalid section')
    active=[]
    for z in range(len(shear)):
        ids=np.flatnonzero(grid.zone==z)
        if not len(ids):continue
        row,col=np.unravel_index(abs(result.stress[ids]).argmax(),result.stress[ids].shape)
        r=ids[row]
        value=result.stress[r,col]*1000.
        active.append((abs(value)/capacity[z],z,r,col,value))
    selected=sorted(active,reverse=True)[:limit]
    slope=np.zeros((len(shear),len(shear)))
    if not selected:return slope,[]
    rhs=np.zeros((grid.n,len(selected)))
    for j,(_,z,r,col,value) in enumerate(selected):
        rhs[grid.dof[r],j]=np.sign(value)*1000*shear[z]*strain()[2]/grid.h
    mat=grid.stiffness(shear,ea)
    adj=splu(mat.tocsc()).solve(rhs,trans='T')
    if not np.allclose(mat.T@adj,rhs,rtol=1.e-7,atol=2.e-6):
        raise ValueError('adjoint residual')
    for j,(_,z,r,col,value) in enumerate(selected):
        derivatives=-np.einsum('ei,ij,ej->e',adj[grid.dof,j],grid.ks,result.u[grid.dof,col],optimize=True)
        slope[z]=shear*np.bincount(grid.zone,derivatives,minlength=len(shear))
        slope[z,z]+=abs(value)
    if not np.isfinite(slope).all():raise ValueError('nonfinite gradient')
    return slope,[(int(z),int(r),int(col)) for _,z,r,col,_ in selected]


def coupled(deck,demand,area,price,g,strength,kinds,available,slope,avoid=(),limit=14):
    """One or two changes, including changes *outside* the critical zone.

    Consider the most influential nonlocal zones and the most heavily loaded
    ones. Rank using the adjoint model and a fixed-shear model to diversify
    proposals when a different cell becomes critical.
    """
    x=np.asarray(deck,int)
    g,price,area,demand,strength=map(np.asarray,(g,price,area,demand,strength))
    if slope.shape!=(len(x),len(x)):raise ValueError('gradient shape')
    rho=demand/strength[x]
    critical=np.flatnonzero(rho>1)
    if not len(critical) or limit<=0:return []
    sensitivity=np.max(abs(slope[critical])/strength[x[critical],None],axis=0)
    active=list(dict.fromkeys([*np.argsort(-rho)[:4],*np.argsort(-sensitivity)[:5]]))
    omit={tuple(v) for v in avoid}
    omit.add(tuple(x))
    scored={}
    def add(y):
        key=tuple(y)
        if key in omit or key in scored or len(set(key))>kinds:return
        cost=float(area@price[y])
        if cost>available+1.e-7:return
        shift=g[y]/g[x]-1.
        adjusted=abs(demand+slope@shift)/strength[y]
        fixed=demand/strength[y]
        delta=np.maximum(0.,adjusted-1)
        if (adjusted[critical]>=rho[critical]).all() and (fixed[critical]>=rho[critical]).all():return
        scored[key]=(float(max(delta)),float(sum(delta)),float(max(adjusted)),cost,
                     float(np.maximum(0,fixed-1).max()),float(max(abs(shift))))
    # Bound effort in large catalogues independently of the fine-solve limit.
    grades=list(dict.fromkeys([*np.argsort(price)[:8],*np.argsort(-strength)[:5],*sorted(set(x))]))
    for i in active:
        for j in grades:
            if x[i]==j:continue
            y=x.copy()
            y[i]=j
            add(y)
            for k in active:
                if i>=k:continue
                for other in dict.fromkeys([j,*map(int,np.unique(x))]):
                    if other==x[k]:continue
                    pair=y.copy()
                    pair[k]=other
                    add(pair)
    orders=((0,1,3,2),(4,3,0,2),(2,3),(0,5,3))
    streams=[sorted(scored,key=lambda m:tuple(scored[m][j] for j in fields)) for fields in orders]
    kept={}
    for batch in zip(*streams):
        for key in batch:
            kept[key]=None
            if len(kept)==limit:break
        if len(kept)==limit:break
    return [np.array(key,dtype=int) for key in kept]

def catalogue(deck,demand,area,price,g,strength,kinds,available,slope,avoid=(),limit=18):
    """Consider changes in several zones at once for small discrete families.

    Bound both combinatorial work and memory. Enumerate material assignments
    in the linearized surrogate only. A low estimated ratio is not a pass.
    For larger instances defer to a bounded set of coupled moves.
    """
    from itertools import combinations,product
    x=np.asarray(deck,int)
    g,price,area,demand,strength=map(np.asarray,(g,price,area,demand,strength))
    n,m=len(x),len(price)
    types=min(kinds,m)
    if n<1 or types<1 or limit<1:return []
    upper=math.comb(m,types)*types**n
    if n>22 or upper>65536 or n*upper>840000:
        return coupled(x,demand,area,price,g,strength,kinds,available,slope,avoid,limit)
    combos=np.array(list(product(range(types),repeat=n)),int)
    options=np.unique(np.vstack([np.asarray(s)[combos] for s in combinations(range(m),types)]),axis=0)
    cost=price[options]@area
    options=options[cost<=available+1.e-7]
    cost=cost[cost<=available+1.e-7]
    if not len(options):return []
    jumps=g[options]/g[x]-1.
    d=jumps@slope.T
    caps=strength[options]
    ratio=np.abs(demand+d)/caps
    fixed=demand/caps
    elastic=demand*(1+jumps)/caps
    # Compare predictions on either side of the nominal tangent. A switch
    # in the critical cell often makes the most optimistic projection wrong.
    modest=np.abs(demand+.6*d)/caps
    penalty=np.maximum(0,ratio-1).sum(axis=1)
    peak=ratio.max(axis=1)
    mid=modest.max(axis=1)
    risk=np.maximum(peak,mid)
    fixed_peak=fixed.max(axis=1)
    strain_peak=elastic.max(axis=1)
    changed=(options!=x).sum(axis=1)
    orders=[(np.maximum(0,peak-1),cost,peak),(risk,cost),(np.maximum(0,mid-1),cost,mid),
            (penalty,changed,peak,cost),(np.maximum(0,fixed_peak-1),cost,peak),
            (peak,cost),(np.maximum(0,strain_peak-1),cost,peak),(cost,peak)]
    ranks=[np.lexsort(keys[::-1]) for keys in orders]
    exclude={tuple(row) for row in avoid}
    exclude.add(tuple(x))
    result=[]
    for batch in zip(*ranks):
        for j in batch:
            key=tuple(options[j])
            if key in exclude:continue
            exclude.add(key)
            result.append(options[j].copy())
            if len(result)==limit:return result
    return result
