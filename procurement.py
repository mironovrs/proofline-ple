"""Discrete group selection, price bands and the cost of extra capacity."""
import math
import numpy as np
from types import SimpleNamespace


def tray(c):
    return 'tray' in c.install.lower()


def totals(lines):
    """Achievable tray conductor counts as a sum of small discrete sets."""
    available={0}
    for c in lines:
        available={n+c.ccc*s for s in range(1,c.sets+1) for n in available}
        if len(available)>8000:raise ValueError('too many conductor counts')
    return sorted(available)


def master(p,options,ntray,discount,reserve=0):
    """Multiple-choice MILP. Integer flags track the union of large phase sizes."""
    from scipy.optimize import Bounds, LinearConstraint, milp
    from scipy.sparse import csc_matrix
    columns=[col for group in options.values() for col in group]
    m=len(columns)
    large=sorted({o.phase.size for col in columns for o in col if o.phase.area>p.catalog['CU','1'].area})
    count=m+len(large)
    rows=[]
    lb=[]
    ub=[]
    def add(row,lo=-np.inf,hi=np.inf):
        rows.append(np.pad(row,(0,count-len(row))))
        lb.append(lo)
        ub.append(hi)
    def vector(f):
        return np.array([sum(f(o) for o in col) for col in columns],float)
    start=0
    for group in options.values():
        idx=np.arange(m)
        stop=start+len(group)
        add((idx>=start)&(idx<stop),1,1)
        for k,size in enumerate(large):
            row=np.zeros(count)
            for i in range(start,stop):row[i]=any(o.phase.size==size for o in columns[i])
            if row.any():
                row[m+k]=-1
                add(row,hi=0)
        start=stop
    add(np.arange(count)>=m,hi=p.max_size)
    add(vector(lambda o:o.sets*o.line.ccc if tray(o.line) else 0),ntray,ntray)
    add(vector(lambda o:o.width),hi=p.tray*p.use)
    for k,path in p.paths.items():
        end=p.lines[k]
        inherited=vector(lambda o:o.pct if o.line.id in path[:-1] else 0)
        own=vector(lambda o:o.pct if o.line.id==k else 0)
        if end.mode=='pump':
            add(inherited+own,hi=p.running-reserve)
            add(inherited+own*(end.lra/end.vd),hi=p.starter-reserve)
        elif end.mode=='branch':
            add(own,hi=p.branch-reserve)
            add(inherited+own,hi=p.total-reserve)
        else:add(inherited+own,hi=p.feeder-reserve)
    conductor=vector(lambda o:o.length)
    if discount:add(conductor,p.break_ft)
    elif p.discount and math.isfinite(p.break_ft):
        if not np.all(conductor==np.rint(conductor)):raise ValueError('integral conductor footages required')
        add(conductor,hi=math.ceil(p.break_ft)-1)
    cost=np.pad(vector(lambda o:o.price(discount)),(0,len(large)))
    res=milp(cost,integrality=np.ones(count),bounds=Bounds(0,1),
             constraints=LinearConstraint(csc_matrix(np.array(rows,dtype=float)),lb,ub),
             options={'time_limit':30,'mip_rel_gap':1e-8})
    if res.x is None:return
    bits=np.rint(res.x)
    activity=np.asarray(rows)@bits
    if (not np.all(np.isin(bits,[0,1])) or np.max(abs(res.x-bits))>1.e-5 or
        np.any(activity<np.array(lb)-1e-7) or np.any(activity>np.array(ub)+1e-7)):
        raise ValueError('portfolio violates a discrete constraint')
    selected=[o for i,col in enumerate(columns) if bits[i] for o in col]
    plan={o.line.id:o for o in selected}
    if set(plan)!=set(p.lines) or len(plan)!=len(selected):raise ValueError('incomplete choice')
    expected=p.discount if sum(o.length for o in selected)>=p.break_ft else 0
    if discount!=expected or not math.isclose(sum(o.price(discount) for o in selected),res.fun,abs_tol=1.e-5):
        raise ValueError('portfolio price or price band')
    return SimpleNamespace(plan=plan,ntray=ntray,cost=float(res.fun),discount=discount,
                           bound=float(res.mip_dual_bound),status=res.status,columns=m)


def portfolios(p,common,trays,reserve=0,uplift=0):
    """Price a specified buffer on conductor ampacity while holding actual loads fixed.

    Preserve the grounding basis and the code minimum throughout. The buffer
    filters otherwise admissible purchases. It is not a forecast of higher
    demand, which would also change thermal coupling and voltage drop.
    """
    if not (0<=uplift<math.inf and 0<=reserve<math.inf):raise ValueError('invalid reserve')
    def eligible(options):
        if not uplift:return options
        return {k:[column for column in rows if all(
            o.amp*o.sets+1.e-8>=o.line.current*(1+uplift) for o in column)]
            for k,rows in options.items()}
    base=eligible(common)
    frontier=[]
    if not all(base.values()):return frontier
    for n,add in trays:
        extra=eligible(add)
        if not all(extra.values()):continue
        if base.keys()&extra.keys():raise ValueError('duplicate choice group')
        options={**base,**extra}
        bands=(0,p.discount) if p.discount and math.isfinite(p.break_ft) else (0,)
        for d in bands:
            solution=master(p,options,n,d,reserve)
            if solution:frontier.append(solution)
    return frontier
