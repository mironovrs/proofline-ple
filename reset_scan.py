"""Exhaust a bounded setpoint grid at fixed hardware, flow and water chemistry.

Each profile supplies additive cost and metered usage, peak demand and other
utilizations by weather bin. One additional event contributes no annual hours.
The annual objective includes a demand charge on the maximum, not the sum of
the two one-sided peaks. Store scans along weather, then combine in tiles.
"""
from dataclasses import dataclass
import math
import numpy as np
from reset_grid import axis


@dataclass(frozen=True)
class Point:
    cost:float
    floor:float
    offset:float
    metered:float
    worst:float


@dataclass(frozen=True)
class Result:
    pairs:int
    profiles:int
    passes:dict
    choices:dict
    rows:int


def grid(a,b):
    if not math.isfinite(a+b) or a>b or min(a,b)<-1000 or max(a,b)>1000:
        raise ValueError('unsupported setpoint interval')
    i=math.ceil(100*a-1.e-9)
    j=math.floor(100*b+1.e-9)
    if i>j or j-i>8192:raise ValueError('unavailable hundredth-degree grid')
    return np.arange(i,j+1)/100.


def bank(values,weather,order,one,reverse,batch):
    """No full set of model states or weather-by-pair tensor remains in memory."""
    n,m=len(values),len(weather)
    traces=[np.zeros((n,m+1)) for _ in range(4)]
    event=np.empty(n)
    for start in range(0,n,batch):
        sl=slice(start,min(n,start+batch))
        count=len(values[sl])
        cost,use,peak,other,day=one(values[sl],reverse)
        for k,r in enumerate((cost,use,peak,other)):
            v=np.asarray(r,float)
            if (v.shape!=(count,m) or not np.isfinite(v).all()
                    or (k!=0 and (v<0).any())):raise ValueError('invalid annual profile')
            op=np.add if k<2 else np.maximum
            ordered=v[:,order]
            if reverse:
                traces[k][sl,:-1]=op.accumulate(ordered[:,::-1],axis=1)[:,::-1]
            else:traces[k][sl,1:]=op.accumulate(ordered,axis=1)
        if len(axis(day))!=count or np.min(day)<0:raise ValueError('invalid design-day profile')
        event[sl]=day
    return (*traces,event)


def search(weather,floors,offsets,design,one,constant,peak_cost,reserves=(0.,.001,.003),
           batch=128,tile=180000):
    """Scan all pairs. Cost ties keep the first row-major schedule."""
    w,f,o=map(axis,(weather,floors,offsets))
    n,m=len(f),len(o)
    if (type(batch)!=int or not 1<=batch<=256 or type(tile)!=int or not m<=tile<=500000
        or not math.isfinite(constant+peak_cost) or not math.isfinite(design) or peak_cost<0
        or min(o)<0 or not reserves or len(reserves)>10 or len(set(reserves))!=len(reserves)
        or any(not 0<=s<1 for s in reserves) or np.any(np.diff(f)<=0) or np.any(np.diff(o)<=0)
        or n*m>24_000_000 or (n+m)*len(w)>3_000_000):raise ValueError('unsupported scan')
    order=np.argsort(w,kind='stable')
    lo=bank(f,w,order,one,False,batch)
    hi=bank(o,w,order,one,True,batch)
    w=w[order]
    passes={s:0 for s in reserves}
    choices={s:None for s in reserves}
    rows=max(1,tile//m)
    j=np.arange(m)[None,:]
    for start in range(0,n,rows):
        end=min(start+rows,n)
        i=np.arange(start,end)[:,None]
        # Addition, comparison and tie convention match the controller.
        k=np.column_stack([np.searchsorted(w+x,f[start:end],side='right') for x in o])
        cost=lo[0][i,k]+hi[0][j,k]+constant
        peak=np.maximum(lo[2][i,k],hi[2][j,k])
        cost+=peak*peak_cost
        other=np.maximum(lo[3][i,k],hi[3][j,k])
        demand=np.maximum(peak,lo[1][i,k]+hi[1][j,k])
        event=np.where(f[i]>=design+o[j],lo[4][i],hi[4][j])
        np.maximum(demand,event,out=demand)
        if not (np.isfinite(cost).all() and np.isfinite(demand).all()):
            raise ValueError('nonfinite sums')
        for s in reserves:
            eligible=(other<=1.+1.e-9)&(demand<=1.-s)
            count=int(np.sum(eligible))
            if not count:continue
            passes[s]+=count
            a,b=np.unravel_index(np.argmin(np.where(eligible,cost,np.inf)),cost.shape)
            value=float(cost[a,b])
            if choices[s] is None or value<choices[s].cost:
                choices[s]=Point(value,float(f[start+a]),float(o[b]),float(demand[a,b]),
                                 float(max(demand[a,b],other[a,b])))
    return Result(n*m,n+m,passes,choices,rows)


def plant(p,q,a,reserves=(0.,.001,.003),*,settings=None):
    """Count the bounded design grid, retaining the original reserve and cost assumptions."""
    import lifecycle as life
    import cooling
    floor=grid(q.min_t,q.max_t)
    offset=grid(0.,q.max_t-max(p.wet))
    if settings is not None:
        floor,offset=map(axis,settings)
        if min(floor)<q.min_t:raise ValueError('floor below machine bound')
    fixed=life.prices(p,a.cell,a.n,a.cls,a.mat,0.,0.,0.,0.).lcc
    peak_cost=12.*p.demand*q.spare*p.upv_e
    def profile(x,is_offset):
        f,o=(q.min_t,x) if is_offset else (x,0.)
        u=life.evaluate(p,q,a.cell,a.n,float(a.Q[0]),f,o,float(a.cycles[0]),a.cls,a.mat,a.method)
        if not all(np.ptp(u.exceed[k])<1e-10 for k in u.exceed
                   if k not in ('water','peak','makeup','blowdown') and not k.startswith('annual ')):
            raise ValueError('control changes a fixed constraint')
        uniform=max(float(v[0]) for k,v in u.exceed.items()
                    if k not in ('water','peak','makeup','blowdown') and not k.startswith('annual '))
        limits=np.maximum.reduce(list(cooling.violations(p,q,a.cell,u.z).values()))
        cost=p.hours*(p.upv_e*p.kwh*u.z.kw+.06*(u.raw[:,:,3]*(p.upv_w*p.water_price+p.upv_non*p.treat)
                            +u.raw[:,:,2]*p.upv_w*p.sewer))
        water=u.record[:,:,3]*(.06*p.hours/q.allocation)
        event=np.maximum(u.exceed['makeup'],u.exceed['blowdown'])
        return cost,water,u.z.kw/q.spare,np.maximum(limits,uniform),event
    return search(p.wet,floor,offset,p.design,profile,fixed,peak_cost,reserves)


def resolve(p,q,a,scan,safety):
    """Require direct physical replay and retain a cheaper or better reserved existing design."""
    import lifecycle as life
    point=scan.choices[safety]
    if point is None:return a
    z=life.evaluate(p,q,a.cell,a.n,a.Q[0],point.floor,point.offset,a.cycles[0],a.cls,a.mat,a.method)
    def meter(v):
        return float(max(v.exceed[k][0] for k in ('water','peak','makeup','blowdown')))
    for x,y,tol in [(z.cost.lcc[0],point.cost,1e-5),(meter(z),point.metered,1e-10),
                    (z.worst[0],point.worst,1.e-10)]:
        if not np.isclose(x,y,rtol=0,atol=tol):raise ValueError('profile bank did not replay')
    if z.worst[0]>1.+1e-9 or meter(z)>1.-safety+1.e-10:raise ValueError('unconfirmed reserve')
    if a.worst[0]<=1.+1.e-9 and meter(a)<=1.-safety+1.e-10 and a.cost.lcc[0]+1e-6<point.cost:
        return a
    for name in ('baseline','cws','loc','layout','trace','tries','ok','schedule_grid','grid_cost','grid_feasible'):
        setattr(z,name,getattr(a,name))
    z.tries+=1
    z.ok+=1
    z.saved=float(z.baseline.cost.lcc[0]-z.cost.lcc[0])
    z.margin=life.margins(p,q,z)
    z.control=life.audit(p,q,z)
    z.tested,z.protected,z.backup=0,0,None
    if hasattr(a,'backup') and a.backup is not None and a.backup.cost.lcc[0]>z.cost.lcc[0]:
        z.tested,z.protected,z.backup=a.tested,a.protected,a.backup
    z.exhaustive=scan
    z.meter_reserve=safety
    return z


def describe(name,a):
    s=a.exhaustive
    r=a.meter_reserve
    winner=s.choices[r]
    if not winner or not all(math.isclose(float(x),y,abs_tol=1.e-7,rel_tol=0) for x,y in (
            (a.F[0],winner.floor),(a.O[0],winner.offset),(a.cost.lcc[0],winner.cost))):
        raise ValueError('schedule no longer agrees with search')
    return (f'{name} at fixed equipment, flow and salt setpoint. '
            f'{s.passes[r]:,} of {s.pairs:,} floor and offset pairs passed with a {r*100:g}% '
            f'metering reserve. The calculation used {s.profiles:,} annual profiles. '
            f'The lowest present cost on this 0.01 °F grid is USD {winner.cost:,.2f}. '
            f'The lowest without a reserve is USD {s.choices[0.].cost:,.2f}. '
            'The grid covers floors within the machine temperature limits and nonnegative offsets '
            'up to the upper limit less the warmest binned wet bulb. '
            'This comparison does not bound savings at another flow or between grid points.')
