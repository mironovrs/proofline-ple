"""Choose nonoverlapping stock rectangles subject to shared setup charges.

The optimization only covers cell-local tests. Holes, total rectangle count,
product diversity and procurement costs enter the integer program. The caller
must check structural response for the resulting field before accepting it.
"""
import math
import numpy as np


def material_first(allowed,rates):
    """Least cost per cell before setup and grouping."""
    from tiling import sections,runs
    active=allowed.any(axis=0)
    price=np.where(allowed,np.asarray(rates)[:,None,None],np.inf)
    field=np.where(active,price.argmin(axis=0),-1)
    return field,min(runs(field),runs(field,True),sections(field),key=len)


def cover(p,eligible,max_cells=72,max_options=6500):
    """One bounded solve on a grid compressed at changes in stock eligibility.

    Enumerating rectangles across a long uniform strip is expensive. Using
    only changes in the eligibility signature as possible cut lines can miss
    designs that need additional internal edges. Keep this result as a proposal.
    """
    from scipy.optimize import Bounds,LinearConstraint,milp
    from scipy.sparse import coo_matrix
    from zoning import axes
    ok=np.asarray(eligible,bool)
    if ok.ndim!=3 or len(ok)!=len(p.choices) or not np.array_equal(ok.any(axis=0),p.active):
        raise ValueError('stock eligibility')
    if not np.any(p.active) or any(not (0<=x<math.inf) for x in p.setups.values()):
        raise ValueError('stock setup or site')
    ys,xs=axes(ok)
    m,n=len(ys)-1,len(xs)-1
    if m*n>max_cells:return
    local=ok[:,ys[:-1]][:,:,xs[:-1]]
    valid=local.any(axis=0)
    cell={}
    for b,l in zip(*np.nonzero(valid)):cell[b,l]=[]
    rect=[]
    costs=[]
    products={}
    max_entries=120000
    for b,l in cell:
        across=np.ones_like(local[:,0,:])
        for t in range(b+1,m+1):
            across&=local[:,t-1,:]
            mask=across[:,l].copy()
            if not mask.any():break
            for r in range(l+1,n+1):
                mask&=across[:,r-1]
                if not mask.any():break
                ids=np.flatnonzero(mask)
                max_entries-=(r-l)*(t-b)*len(ids)
                if len(rect)+len(ids)>max_options or max_entries<0:return
                area=float((xs[r]-xs[l])*(ys[t]-ys[b]))*p.dx*p.module
                for j in ids:
                    i=int(j)
                    amount=p.choices[i].rate*area+p.setups['Rectangle']
                    if not (0<=amount<math.inf):raise ValueError('stock prices')
                    number=len(rect)
                    products.setdefault(i,[]).append(number)
                    for x in range(l,r):
                        for y in range(b,t):cell[y,x].append(number)
                    costs.append(amount)
                    rect.append((i,int(xs[l]),int(ys[b]),int(xs[r]),int(ys[t])))
    # Binary variables for individual rectangles and shared setups. A single
    # selected rectangle activates a product, which activates both cost groups.
    rows=[]
    cols=[]
    values=[]
    low=[]
    high=[]
    def add(entries,ub,lb=-np.inf):
        for j,value in entries:
            rows.append(len(low))
            cols.append(j)
            values.append(value)
        low.append(lb)
        high.append(ub)
    def setup(children,kind,cap):
        variables={}
        for key,ids in children.items():
            idx=len(costs)
            costs.append(p.setups[kind])
            variables[key]=idx
            # At least one child and at most cap children when active.
            add([(k,1) for k in ids]+[(idx,-min(len(ids),cap))],0)
            add([(idx,1)]+[(k,-1) for k in ids],0)
        return variables
    for choices in cell.values():add(((i,1) for i in choices),1,1)
    add(((i,1) for i in range(len(rect))),p.maxrec)
    zones=setup(products,'Zone',p.maxrec)
    add(((i,1) for i in zones.values()),p.maxzones)
    for attr,kind,limit in [('gage','Gage',p.maxgages),('config','Pattern',p.maxpatterns)]:
        members={}
        for i,k in zones.items():members.setdefault(getattr(p.choices[i],attr),[]).append(k)
        active=setup(members,kind,p.maxzones)
        add(((i,1) for i in active.values()),limit)
    size=len(costs)
    mat=coo_matrix((values,(rows,cols)),shape=(len(low),size)).tocsc()
    sol=milp(costs,integrality=np.ones(size),bounds=Bounds(0,1),
             constraints=LinearConstraint(mat,low,high),
             options={'node_limit':512,'time_limit':4.,'mip_rel_gap':0.00001})
    if sol.x is None or not np.all(np.isfinite(sol.x)):return
    x=np.rint(sol.x)
    activity=mat@x
    if (np.max(abs(x-sol.x))>1.e-5 or (activity<low).any() or (activity>high).any() or
        not np.isin(x,[0,1]).all()):return
    field=np.full(p.active.shape,-1,int)
    selected=[r for r,z in zip(rect,x) if z]
    for i,l,b,r,t in selected:
        if np.any(field[b:t,l:r]!=-1) or not ok[i,b:t,l:r].all():
            raise ValueError('overlap or local failure')
        field[b:t,l:r]=i
    if not np.array_equal(field>=0,p.active):raise ValueError('cover lost area')
    return field,selected
