"""Evaluate mutually exclusive plant alternatives in base-date dollars after a construction lag."""
import csv
import math
import re
from types import SimpleNamespace as NS
import numpy as np
from recordset import plain,numeric,number,lookup,workbook
import cooling as c
import control_grid as bands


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
    # Material changes only fixed charges. All operating terms cancel in
    # the comparison. Verify this assumption before using a batch winner.
    if not mat:
        mat=min(options,key=lambda k:float(options[k].lcc[0]))
        if any(np.any(v.lcc+1.e-6<options[mat].lcc) for v in options.values()):
            raise ValueError('material cost depends on the operating point')
    cost=options[mat]
    stability=psi(cycles)
    exceed={'water':annual[:,3]/q.allocation,'peak':demand/q.spare,'makeup':day[:,3]/q.peak_water,
            'blowdown':day[:,2]/q.peak_waste,'scaling':p.psi_min/np.maximum(stability,1.e-12),
            'silica':cycles/p.silica_limit,'cycle domain':np.where(cycles>1,0.,np.inf),
            'min flow':q.qmin*q.count/Q,'max flow':Q/(q.qmax*q.count)}
    for prefix,state in [('design',dp),('loss',loss),('annual',z)]:
        for key,val in c.violations(p,q,cell,state).items():
            exceed[prefix+' '+key]=val.max(1) if val.ndim==2 else val
    worst=np.maximum.reduce(list(exceed.values()))
    return NS(**{k:v for k,v in locals().items() if k in (
                'Q','F','O','cell','n','dp','loss','lim','cycles','z','peak','cls','billed','record','raw',
                'annual','day','energy','demand','mat','cost','exceed','worst','method')},
              index=stability)


def reset_table(p,q,cell,n,flow,floors,offsets,method='SATURATED-EXIT',reserve=.0008):
    """Price all resets for fixed equipment and flow. No monotonicity of kW is assumed."""
    import reset_grid
    cuts=reset_grid.Cuts(p.wet,floors,offsets)
    f,o=cuts.settings(q.min_t)
    if np.ndim(flow)!=0 or flow<=0:raise ValueError('one positive flow for the bank')
    a=evaluate(p,q,cell,n,float(flow),f,o,reserve=reserve,method=method)
    if (np.ptp(a.cycles)>0 or np.min(a.cycles)<=1 or np.ptp(a.cost.inv)>0):
        raise ValueError('inconsistent chemistry or capital')
    def volume(rows):return cuts.combine(rows*p.hours*.06)
    annual=cuts.combine(a.z.kw*p.hours)
    peak=cuts.combine(a.z.kw,True)
    makeup=volume(a.raw[:,:,3])
    sewer=volume(a.raw[:,:,2])
    billed=prices(p,cell,n,a.cls,a.mat,annual,peak,makeup,sewer)
    used=makeup if method=='SATURATED-EXIT' else volume(a.record[:,:,3])
    metered=np.maximum.reduce([used/q.allocation,peak/q.spare,
        cuts.event(p.design,a.day[:,3])/q.peak_water,cuts.event(p.design,a.day[:,2])/q.peak_waste])
    # All other bounds depend on hardware, flow or full-fan operation, except the
    # individual weather limits, which must be combined BEFORE taking a maximum.
    fixed=[]
    for name,val in a.exceed.items():
        if name.startswith('annual ') or name in ('water','peak','makeup','blowdown'):continue
        if not np.allclose(val,val[0],rtol=1.e-10,atol=1.e-9):raise ValueError('variable design bound')
        fixed.append(float(val[0]))
    limits=np.maximum.reduce(list(c.violations(p,q,cell,a.z).values()))
    worst=np.maximum(max(fixed),np.maximum(metered,cuts.combine(limits,True)))
    return reset_grid.Trade(cuts,billed.lcc,worst,metered)


def reset_points(p,q,cell,n,lo,hi,leaders,method,safety,budget):
    """Scan adjacent staging regimes and low-cost flows, then re-solve the winning pairs."""
    low=max(cell.qmin,p.yr[6]*cell.nom)
    warmest=float(np.max(p.wet))
    # A full discretization of flow is unnecessary for the inner schedule comparison.
    # Retain exact incumbent controls so it cannot be lost to a coarser mesh.
    f0,o0=leaders[0][2:]
    x0=leaders[0][1]
    flows={x0,lo,hi}
    flows.update(x[1] for x in leaders[:3])
    for i in range(1,q.count+1):
        for k in range(2,n+1):
            t=round(low*k*q.count/i,9)
            if lo<=t<=hi:
                flows.update((math.ceil(100*t)*.01,(math.ceil(100*t)-1)*.01))
    flows.update(np.linspace(lo,hi,5 if budget==1 else 9))
    allowed={round(float(v),2) for v in flows}
    ordered=sorted((v for v in allowed if lo-1.e-8<=v<=hi+1.e-8),key=lambda v:(v not in (lo,hi),abs(v-x0),v))
    scanned=[]
    pairs=profiles=valid=skipped=0
    highest=math.floor(100*(q.max_t-warmest))/100.
    if highest<0:return [],(0,0,0,0)
    def scan(x,y,z,coarse):
        nonlocal pairs,profiles,valid,skipped
        def grid(a,b,t,step,extra):
            values=np.r_[np.arange(a,b,step),a,b,t,t+np.arange(-6,7)*extra]
            return np.unique(np.clip(np.round(values,2),a,b))
        if coarse:
            floors=grid(q.min_t,q.max_t,y,.5,.1)
            offsets=grid(0.,highest,z,.25,.05)
        else:
            floors=grid(max(q.min_t,y-.6),min(q.max_t,y+.6),y,.04,.01)
            offsets=grid(max(0.,z-.42),min(highest,z+.42),z,.02,.01)
        try:
            trade=reset_table(p,q,cell,n,x,floors,offsets,method)
            ix,jx=trade.select(safety)
        except (ValueError,ArithmeticError):
            skipped+=1
            return
        profiles+=len(floors)+len(offsets)
        pairs+=int(trade.cost.size)
        valid+=int(np.sum(trade.utilization<=1.+1.e-8))
        for i,j in zip(ix,jx):
            rank=(max(0.,trade.utilization[i,j]-1.-1.e-9),
                  max(0.,trade.metered[i,j]-1.+safety),trade.cost[i,j])
            scanned.append((rank,float(x),float(floors[i]),float(offsets[j])))
    for x in ordered[:10 if budget==1 else 16]:scan(x,f0,o0,True)
    if scanned:
        _,x,y,z=min(scanned)
        for v in np.unique(np.round(np.clip(x+np.array([-2.,-.3,0.,.3,2.]),lo,hi),2)):
            if lo-1.e-8<=v<=hi+1.e-8:scan(v,y,z,False)
    return [v[1:] for v in sorted(scanned)],(pairs,profiles,valid,skipped)


def basic(p,q):
    return evaluate(p,q,*p.reference[q.name])



def proposals(p,q,budget=1,safety=.003,method='SATURATED-EXIT',stress=True,refine=True):
    """Enumerate feasible counts first. Then refine continuous setpoints near cost and resource limits."""
    tries,ok=0,0
    trace=[]
    leading=[]
    reference=[]
    visits=np.zeros(4,dtype=int)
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
        reference.append(best[0][0])
        if refine:
            trial,statistics=reset_points(p,q,cell,n,lo,hi,best,method,safety,budget)
            visits+=statistics
            # A table candidate must pass the original physical model in one piece.
            if trial:test(*np.unique(np.asarray(trial,dtype=float),axis=0).T)
        score,Q,F,O=best[0]
        leading.append((score,cell,n,Q,F,O,loc))
        trace.append((cell.name,n,*score,Q,F,O))
    if not leading:raise ValueError('no roof-compatible alternatives')
    score,cell,n,Q,F,O,loc=min(leading,key=lambda v:v[0])
    a=evaluate(p,q,cell,n,Q,F,O,reserve=.0008,method=method)
    if stress:a=protect(p,q,a)
    import clearance
    a.loc,a.layout=clearance.improve(p,q,cell,loc)
    a.tries=tries
    a.ok=ok
    a.trace=trace
    a.schedule_grid=tuple(map(int,visits))
    a.grid_cost=min(reference)[2]
    a.grid_feasible=min(reference)[0]<=1.e-8
    a.baseline=basic(p,q)
    a.saved=float(a.baseline.cost.lcc[0]-a.cost.lcc[0])
    a.cws=math.ceil(2*(float(a.dp.cws[0])+.15))/2
    a.margin=margins(p,q,a)
    return a


def audit(p,q,a):
    """Re-solve all 27 combinations at fixed hardware and assigned chemistry."""
    flow,reset,salt=bands.perturbed(a.Q[0],a.O[0],a.cycles[0])
    z=evaluate(p,q,a.cell,a.n,flow,a.F[0],reset,salt,a.cls,a.mat,a.method)
    k=bands.CENTRE
    if not np.allclose([z.worst[k],z.annual[k,3],z.demand[k],z.cost.lcc[k]],
                       [a.worst[0],a.annual[0,3],a.demand[0],a.cost.lcc[0]],
                       rtol=2.e-8,atol=1.e-6):
        raise ValueError('nominal control replay')
    return bands.screen(z,q.allocation,q.spare,p.psi_min)


def protect(p,q,a):
    """Find a same-equipment reserve option without pricing it as the issued order."""
    a.control=audit(p,q,a)
    a.backup=None
    a.tested=a.protected=0
    if a.control.passed==len(bands.CUBE):return a
    cell,n=a.cell,a.n
    lo=max(cell.nom*p.yr[6]*n,cell.qmin*n,q.qmin*q.count)
    hi=min(cell.nom*p.yr[7]*(n-1),cell.qmax*(n-1),q.qmax*q.count)
    rows=bands.settings(a.Q[0],a.F[0],a.O[0],lo,hi,q.max_t-p.wet.max())
    if not len(rows):return a
    def cap(Q):
        state=c.operating(p,q,cell,n,Q,p.design,q.duty,0,0,True)
        return c.concentration(p,state.cwr)[0]
    def run(Q,F,O,co):
        return evaluate(p,q,cell,n,Q,F,O,co,a.cls,a.mat,a.method)
    low=max(cell.qmin,p.yr[6]*cell.nom)
    supplement=bands.secondary(rows,a.Q[0],a.F[0],a.O[0],q.count,n,low,lo,hi,
                               q.min_t,q.max_t,p.wet.max())
    costs=[]
    for offered in (rows,supplement):
        if not len(offered):continue
        targets=bands.salt_targets(offered[:,0],cap)
        mask=targets+min(bands.SALT)>1
        offered,targets=offered[mask],targets[mask]
        ok=bands.reduced(offered,targets,run)
        a.tested+=len(offered)
        a.protected+=int(ok.sum())
        valid=offered[ok]
        salt=targets[ok]
        for i in range(0,len(valid),100):
            batch=valid[i:i+100]
            co=salt[i:i+100]
            center=run(*batch.T,co)
            costs.extend(zip(center.cost.lcc,batch,co))
    for _,control,co in sorted(costs,key=lambda t:t[0]):
        b=run(*control,co)
        b.control=audit(p,q,b)
        if b.control.passed!=len(bands.CUBE):continue
        if b.cost.lcc[0]<=a.cost.lcc[0]+1.e-6 or a.worst[0]>1+bands.TOL:
            b.tested,b.protected,b.backup=a.tested,a.protected,None
            return b
        a.backup=b
        break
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
