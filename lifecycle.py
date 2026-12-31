"""Evaluate mutually exclusive plant alternatives in base-date dollars after a construction lag."""
import csv
import math
import re
from types import SimpleNamespace as NS
import numpy as np
from recordset import plain,numeric,number,lookup,workbook
import cooling as c


def present(rate,annual_change,start,end):
    """Discount real escalated expenditure in years (start, end] to time zero."""
    if not (0<=start<end and rate>-1 and annual_change>-1):raise ValueError('discount interval')
    return math.fsum(((1+annual_change)/(1+rate))**k for k in range(start+1,end+1))


def renew(rate,years,life,occupied,capital):
    # Equipment is first in service at occupied. Never replace at the terminal instant.
    repl=list(range(occupied+life,years,life))
    last=repl[-1] if repl else occupied
    rem=(life-years+last)/life
    return (capital*sum((1+rate)**-y for y in repl),capital*rem/(1+rate)**years)


def terms(rec,p):
    p.ec=rec.text('EC-01')
    p.tariff=rec.text('UT-01')
    p.reference={}
    for line in p.ec.splitlines():
        r=line.split(' | ')
        if len(r)==9 and r[0] in p.plants:
            p.reference[r[0]]=(p.cells[r[2]],int(r[1]),number(r[3]),
                    numeric('floor ([0-9.]+)',r[4]),numeric('offset ([0-9.]+)',r[4]),number(r[5]),r[6],r[7])
    p.price=rec.book('VD-05')
    p.base={r[0]:r[1] for r in p.price['BudgetPricing'] if r[0] in p.cells}
    p.extra={r[1]:r[2] for r in p.price['Options'] if isinstance(r[2],(float,int))}
    p.service={r[0]:r[1:3] for r in p.price['ServiceLife'] if isinstance(r[1],(int,float)) and not r[0].startswith('G-')}
    p.fix=[r[1] for r in p.price['Installation'] if isinstance(r[1],(int,float))]
    p.erect=int(numeric(r'construction period is (\d+) year',p.ec))
    limit=numeric(r'long-?est life, not to exceed (\d+) years',rec.text('^10_CFR.*436'))
    years=min(int(limit),max(v[0] for v in p.service.values()))
    p.end=years+p.erect
    b=workbook(rec.raw('NISTIR.*xlsx'))
    try:
        split=next(row[2] for row in b['State by Census Division'].values if row[1]=='Arizona')
        p.division=split
        rates={row[0].strip(':'):row[1] for row in b['DiscountRateMemo'].values if isinstance(row[0],str)}
        p.rate=rates['DOE Real Discount Rate']
        p.inflation=rates['Implied Long-term Inflation Rate']
        prog=next(t for t in b if t.title.startswith('UPV - DOE'))
        values=next(r for r in prog.values if r[3:6]==(split,'Commercial','Electricity') and r[1]=='ref')
        p.year=values[0]
        if str(p.year) not in p.ec:raise ValueError('factor edition')
        p.upv_e=values[5+p.end]-values[5+p.erect]
        row=next(t for t in b if t.title.startswith('Indices - Non-Energy'))
        uniform={r[7]:r[8] for r in row.values if type(r[7])==int and type(r[8]) in (float,int)}
        p.upv_non=uniform[p.end]-uniform[p.erect]
        if abs(p.upv_non-present(p.rate,0.,p.erect,p.end))>.002:raise ValueError('discount check')
    finally:b.close()
    p.escalation=numeric('increase by ([0-9.]+) percent per year',p.utility)/100
    p.real=(1+p.escalation)/(1+p.inflation)-1.
    p.upv_w=present(p.rate,p.real,p.erect,p.end)
    p.water_price,p.sewer=[number(x) for x in re.findall(r'billed at \$([\d.]+) per 1,000 gallons',p.utility)]
    p.kwh=numeric(r'Energy charge \| \$([\d.]+) per kWh',p.tariff)
    p.demand=numeric(r'Demand charge \| \$([\d.]+) per kW',p.tariff)
    p.emp={}
    motor=plain(rec.text('^10_CFR.*431')).split('TABLE 5 TO PARAGRAPH (h)')[-1].split('TABLE 6 TO')[0]
    for hp in {r.hp for r in p.cells.values()}:
        row=lookup(r'\b'+str(int(hp))+r'/[\d.]+ \.{3,} ((?:[\d.]+ ){6})',motor)
        p.emp[hp]=float(row.split()[4])
    return p


def prices(p,cell,n,mark,mat,annual_kw,peak,makeup,sewer):
    life,om=p.service[mat]
    each=(p.base[cell.name]*(1+p.extra[mat])+p.extra[mark]+p.extra[cell.name]+
          p.fix[0]*cell.weight+p.fix[1])
    inv=each*n+p.fix[2]
    en=annual_kw*p.kwh+12*p.demand*peak
    water=makeup*p.water_price+sewer*p.sewer
    routine=n*om+makeup*p.treat
    pve,pvw,pvo=en*p.upv_e,water*p.upv_w,routine*p.upv_non
    replace,salvage=renew(p.rate,p.end,life,p.erect,each*n)
    lcc=inv+pve+pvw+pvo+replace-salvage
    return NS(inv=inv,en=en,water=water,routine=routine,pve=pve,pvw=pvw,pvo=pvo,
              replace=replace,salvage=salvage,lcc=lcc)


def fleet(p,q):
    for n in range(q.count,12,q.count):
        for model,cell in p.cells.items():
            if cell.sound>p.sound or cell.bhp>cell.hp or cell.eff<p.emp[cell.hp]:continue
            lo=max(cell.nom*p.yr[6]*n,cell.qmin*n,q.qmin*q.count)
            hi=min(cell.nom*p.yr[7]*(n-1),cell.qmax*(n-1),q.qmax*q.count)
            if hi<lo:continue
            loc=c.fits(p,q,cell,n)
            if loc:yield n,cell,lo,hi,loc


def evaluate(p,q,cell,n,flow,floor,offset,co=None,elim=None,mat=None,method='LOSS-FACTOR',reserve=.002):
    """Vector of designs x joint weather bins. Metering constraints and LCC have distinct water bases."""
    Q,F,O=np.broadcast_arrays(np.atleast_1d(flow).astype(float),np.atleast_1d(floor),np.atleast_1d(offset))
    Q,F,O=Q.ravel(),F.ravel(),O.ravel()
    dp=c.operating(p,q,cell,n,Q,p.design,q.duty,0,0,True)
    loss=c.operating(p,q,cell,n-1,Q,p.failure,q.duty,0,0,True)
    lim,psi=c.concentration(p,dp.cwr)
    cycles=np.full_like(Q,co) if co is not None else np.floor((lim-reserve)*1000)/1000.
    z=c.operating(p,q,cell,n,Q[:,None],p.wet,q.load,F[:,None],O[:,None])
    peak=c.operating(p,q,cell,n,Q,p.design,q.duty,F,O)
    cls=elim or min((k for k,v in p.elim.items() if v<=p.driftmax),key=p.extra.get)
    def water(run,wet,dry,how):
        return c.balance(p,cell,n,Q[:,None] if run is z else Q,run,wet,dry,
                         cycles[:,None] if run is z else cycles,p.elim[cls],how)
    raw=water(z,p.wet,p.dry,'SATURATED-EXIT')
    billed=np.einsum('ijk,j->ik',raw,p.hours)*.06
    record=raw if method=='SATURATED-EXIT' else water(z,p.wet,p.dry,method)
    annual=np.einsum('ijk,j->ik',record,p.hours)*.06
    day=water(peak,p.design,q.db[-1],method)*1440.
    energy=np.column_stack([component@p.hours for component in (z.chiller,z.fan,z.pump,z.kw)])
    if not np.allclose(energy[:,:3].sum(1),energy[:,3]) or not np.allclose(annual[:,:3].sum(1),annual[:,3]):
        raise ValueError('annual reconciliation')
    demand=z.kw.max(1)
    options={k:prices(p,cell,n,cls,k,energy[:,3],demand,billed[:,3],billed[:,2]) for k in ([mat] if mat else p.service)}
    if not mat:mat=min(options,key=lambda k:float(options[k].lcc[0]))
    cost=options[mat]
    exceed={'water':annual[:,3]/q.allocation,'peak':demand/q.spare,'makeup':day[:,3]/q.peak_water,
            'blowdown':day[:,2]/q.peak_waste,'scaling':p.psi_min/psi(cycles),
            'min flow':q.qmin*q.count/Q,'max flow':Q/(q.qmax*q.count)}
    for prefix,state in [('design',dp),('loss',loss),('annual',z)]:
        for key,val in c.violations(p,q,cell,state).items():
            exceed[prefix+' '+key]=val.max(1) if val.ndim==2 else val
    worst=np.maximum.reduce(list(exceed.values()))
    return NS(**{k:v for k,v in locals().items() if k in (
                'Q','F','O','cell','n','dp','loss','lim','cycles','z','peak','cls','billed','record',
                'annual','day','energy','demand','mat','cost','exceed','worst','method')},
              index=psi(cycles))


def basic(p,q):
    return evaluate(p,q,*p.reference[q.name])



def proposals(p,q,budget=1,safety=.003,method='SATURATED-EXIT'):
    """Enumerate feasible counts first. Then refine continuous setpoints near cost and resource limits."""
    tries,ok=0,0
    trace=[]
    leading=[]
    for n,cell,lo,hi,loc in fleet(p,q):
        best=[]
        def test(Q,F,O):
            nonlocal tries,ok
            if len(Q)==0:return
            a=evaluate(p,q,cell,n,Q,F,O,reserve=.0008,method=method)
            tries+=len(a.Q)
            ok+=int((a.worst<=1+1e-8).sum())
            # Reserve small metering and panel tolerances if the fleet can meet them.
            penalties=np.maximum(0,a.worst-1.-1.e-9)
            scarcity=np.maximum.reduce([a.exceed['water'],a.exceed['peak'],a.exceed['makeup'],a.exceed['blowdown']])
            reserve=np.maximum(0.,scarcity-1+safety)
            rank=np.lexsort((a.cost.lcc,reserve,penalties))
            for idx in rank[:5]:
                best.append(((float(penalties[idx]),float(reserve[idx]),float(a.cost.lcc[idx])),
                             float(a.Q[idx]),float(a.F[idx]),float(a.O[idx])))
            best.sort()
            del best[8:]
        def grid(xs,ys,zs):
            x,y,z=np.meshgrid(xs,ys,zs,indexing='ij')
            vals=np.unique(np.column_stack((x.ravel(),y.ravel(),z.ravel())),axis=0)
            for i in range(0,len(vals),128):test(*vals[i:i+128].T)
        grid(np.round(np.linspace(lo,hi,9*budget),1),np.arange(q.min_t,min(q.min_t+20.,q.max_t-4),5),
             np.arange(0.,q.max_t-p.wet.max()+.01,2.))
        for step in (1.,.25,.05):
            _,x,y,z=best[0]
            grid(np.unique(np.round(np.clip(x+np.arange(-5,6)*step*10,lo,hi),2)),
                 np.unique(np.clip(y+np.arange(-2,3)*step*2,q.min_t,q.max_t-3)),
                 np.unique(np.clip(z+np.arange(-4,5)*step,0,q.max_t-p.wet.max())))
        score,Q,F,O=best[0]
        leading.append((score,cell,n,Q,F,O,loc))
        trace.append((cell.name,n,*score,Q,F,O))
    if not leading:raise ValueError('no roof-compatible alternatives')
    score,cell,n,Q,F,O,loc=min(leading,key=lambda v:v[0])
    a=evaluate(p,q,cell,n,Q,F,O,reserve=.0008,method=method)
    a.loc=loc
    a.tries=tries
    a.ok=ok
    a.trace=trace
    a.baseline=basic(p,q)
    a.saved=float(a.baseline.cost.lcc[0]-a.cost.lcc[0])
    a.cws=math.ceil(2*(float(a.dp.cws[0])+.15))/2
    a.margin=margins(p,q,a)
    return a


def sensitivity(p,q,a):
    """Keep installed equipment fixed while perturbing weather reset, flow and salt setpoint."""
    shifts=np.array([(1.,0.,0.),(.995,0.,0.),(1.005,0.,0.),(1.,-.5,0.),
                     (1.,.5,0.),(1.,0.,-.02),(1.,0.,.02)])
    z=evaluate(p,q,a.cell,a.n,a.Q[0]*shifts[:,0],a.F[0],a.O[0]+shifts[:,1],
               a.cycles[0]+shifts[:,2],a.cls,a.mat,a.method)
    names=['Scheduled','Flow −0.5%','Flow +0.5%','Offset −0.5 °F','Offset +0.5 °F','COC −0.02','COC +0.02']
    return [(v,q.allocation-z.annual[i,3],q.spare-z.demand[i],z.index[i]-p.psi_min,
             ', '.join(n for n,ratios in z.exceed.items() if ratios[i]>1+1e-8) or 'Within screens')
            for i,v in enumerate(names)]


def margins(p,q,a):
    c=a.cell
    flow=a.Q[0]
    pp,pc=flow/q.count,flow/a.n
    covered=cooling_area(a)
    return {'water allocation':1-a.annual[0,3]/q.allocation,'electrical capacity':1-a.demand[0]/q.spare,
            'roof area':1-covered/q.zone.area,'structural capacity':min(1-c.weight/(v*g.area) for g,v in a.loc),
            'condenser flow limit':min(pp/q.qmin-1,1-pp/q.qmax,pc/c.qmin-1,1-pc/c.qmax),
            'tower capability':(a.cws-a.dp.cws[0])/(a.cws-p.design)}


def cooling_area(a):
    from shapely import union_all
    return union_all([g.buffer(a.cell.gap,join_style='mitre') for g,_ in a.loc]).area
