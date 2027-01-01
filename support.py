"""Discrete spread and aggregate-pier candidates. Geometry is in inches, soil depths in ft."""
import math
from functools import lru_cache
from types import SimpleNamespace as Record
import numpy as np
from bearing_review import selection


def effective(p,a,depth,gwt):
    """Vertical effective stress in ksf from the three local strata."""
    t1=np.minimum(a.first,depth)
    t2=np.minimum(a.second,depth)-t1
    t3=depth-t1-t2
    return (p.layers[0].wt*t1+p.layers[1].wt*t2+p.layers[2].wt*t3-p.water*np.maximum(0,depth-gwt))/1000


def capacity(p,pad,a,b,l,d,water_depth=None):
    """Terzaghi, Meyerhof and Brinch Hansen, service vertical, horizontal ground and base."""
    layer=np.where(d<a.first,0,np.where(d<a.second,1,2))
    soil=p.layers
    phi=np.radians(np.array([s.phi for s in soil])[layer])
    cohesion=np.array([s.coh for s in soil])[layer]
    gamma=np.array([s.wt for s in soil])[layer]
    groundwater=pad.gwt if water_depth is None else water_depth
    surcharge=effective(p,a,d,groundwater)
    # Average the logged effective weight from D to D+B. Do not rely on any
    # increase in unit weight below the bearing stratum for the design value.
    average=(effective(p,a,d+b,groundwater)-surcharge)/b
    gamma=np.minimum(average,(gamma-p.water*np.clip(1+(d-groundwater)/b,0,1))/1000)
    ratio=b/l
    nq=np.exp(np.pi*np.tan(phi))*np.tan(np.pi/4+phi/2)**2
    nc=(nq-1)/np.tan(phi)
    kp=np.tan(np.pi/4+phi/2)**2
    k=np.where(d/b<1,d/b,np.arctan(d/b))
    tc,tq,tg=np.array([p.tz[s.phi] for s in soil]).T[:,layer]
    ter=(cohesion*tc*(1+0.3*ratio)+surcharge*tq+.5*gamma*b*tg*(1-.2*ratio))
    mg=(nq-1)*np.tan(1.4*phi)
    m1=(1+.2*kp*ratio)*(1+.2*k*np.sqrt(kp))
    m2=(1+.1*kp*ratio)*(1+.1*k*np.sqrt(kp))
    mey=cohesion*nc*m1+(surcharge*nq+.5*gamma*b*mg)*m2
    hg=1.5*(nq-1)*np.tan(phi)
    h1=(1+ratio*(nq/nc)*np.cos(phi))*(1+k*(1-np.sin(phi))**2*nq/nc)
    h2=(1+ratio*np.sin(phi))*(1+2*k*np.tan(phi)*(1-np.sin(phi))**2)
    han=cohesion*nc*h1+surcharge*nq*h2+.5*gamma*b*hg*(1-.4*ratio)
    return np.stack((ter,mey,han))/pad.fs-surcharge,phi,layer


def slab(p,pad,a,B,L):
    """Find the smallest modular thickness satisfying both shear sections."""
    fu=a.strength*1000/(B*L)
    overhang=(B-a.support)/2
    vc=.75*2*np.sqrt(pad.fc)
    d1=fu*overhang/(fu+vc)
    if a.wall:
        d2=np.zeros_like(d1)
    else:
        # Pu - qu(c+d)^2 <= phi 4 sqrt(fc) 4(c+d)d
        beta=8*vc
        aa=fu+beta
        bb=(2*fu+beta)*a.support
        cc=fu*a.support**2-a.strength*1000
        d2=(-bb+np.sqrt(np.maximum(bb**2-4*aa*cc,0)))/(2*aa)
    ht=np.maximum(p.thin,p.step*np.ceil((np.maximum(d1,d2)+p.cover)/p.step))
    dep=ht-p.cover
    mu=fu*overhang**2/2
    disc=dep**2-2*mu/(.9*.85*pad.fc)
    demand=2*mu/(.9*p.fy*(dep+np.sqrt(np.maximum(disc,0))))
    # One bar callout per direction. On deep members use the same mat each face.
    layers=np.where(ht>36,2,1)
    target=np.maximum(demand,np.maximum(p.rho,p.thick)*ht/layers)
    ratio=np.full(len(B),np.inf)
    bar=np.zeros(len(B),dtype=int)
    spacing=np.zeros(len(B),dtype=int)
    for size,area in {4:.20,5:.31,6:.44,7:.60,8:.79}.items():
        pitch=np.minimum(p.maxbar,np.floor(area/target+1e-10))
        quantity=area/np.maximum(pitch,1)*layers/ht
        better=(pitch>=3)&(quantity<ratio)&(disc>=0)
        bar[better]=size
        spacing[better]=pitch[better]
        ratio[better]=quantity[better]
    return ht,ratio,bar,spacing,d1,d2


def stability(p,pad,a,b,l,h,d,phi,water_depth=None):
    groundwater=pad.gwt if water_depth is None else water_depth
    cover=np.maximum(d-h,0.)
    concrete_weight=b*l*h*p.rc/1000
    soil_weight=np.maximum(b-a.support/12,0)*l*effective(p,a,cover,groundwater)
    sub=np.minimum(h,np.maximum(0,d-groundwater))*b*l*p.water/1000
    weight=concrete_weight-sub+soil_weight
    # Rankine passive with zero interface friction. Ignore cohesion and all face shear.
    kp=np.tan(np.pi/4+phi/2)**2
    passive=.5*kp*l*(p.layers[0].wt*d*d-p.water*np.maximum(0,d-groundwater)**2)/1000
    shear=((a.vertical+.6*weight)*np.tan(2*phi/3)+.5*passive)/abs(a.wind)
    eccentricity=12*abs(a.moment)/a.axial
    uplift=.6*(a.dead+weight)/a.uplift
    return shear,eccentricity,uplift


def excavation(p,b,l,d):
    """Exact integral of the rectangular cut, side slopes beyond the working bench."""
    w=b+2
    length=l+2
    rise=np.maximum(0,d-p.cut)
    return (w*length*d+(w+length)*p.slope*rise**2+4/3*p.slope**2*rise**3)/27


def plan_grid(p,pad,a,maxwidth=372):
    minimum=max(p.strip,a.support+p.extra) if a.wall else p.iso
    upper=min(maxwidth,a.length) if a.wall else maxwidth
    widths=np.arange(p.step*math.ceil(minimum/p.step),upper+1,p.step)
    depths=np.arange(p.step*math.ceil(p.minD/p.step),p.deep+1,p.step)
    W,H=np.meshgrid(widths,depths)
    B=W.ravel();D=H.ravel()
    L=np.full_like(B,a.length) if a.wall else B
    b,l,d=B/12,L/12,D/12
    ht,rho,bar,spacing,d1,d2=slab(p,pad,a,B,L)
    admissible,phi,layer=capacity(p,pad,a,b,l,d)
    wet=max(0,pad.gwt-getattr(p,'season',0.))
    if wet<pad.gwt:
        seasonal=capacity(p,pad,a,b,l,d,wet)[0]
        admissible=np.minimum(admissible,seasonal)
    q=a.service/(b*l)
    bound=selection(p,admissible)
    mask=(bound>=q)&(ht<=D)&np.isfinite(rho)
    separation=getattr(p,'separation',0.)
    if separation>0:
        mask&=(np.minimum(abs(d-a.first),abs(d-a.second))>separation)
    if a.wall:
        slide,ecc,lift=stability(p,pad,a,b,l,ht/12,d,phi,wet)
        mask&=(slide>=p.slide)&(B>=6*ecc)&(lift>=1.5)
    else:
        slide=lift=np.zeros_like(q);ecc=0.
    volume=b*l*ht/12
    concrete=volume/27
    lbs=volume*2*rho*p.steel
    cut=excavation(p,b,l,d)
    base=concrete*p.mix[pad.fc]+lbs*p.rebar+cut*p.excav+(cut-concrete)*p.backfill
    # Compress only the service-feasible width/depth pairs for the settlement analysis.
    ids=np.flatnonzero(mask)
    return Record(a=a,B=B[ids],L=L[ids],D=D[ids],area=(b*l)[ids],ht=ht[ids],rho=rho[ids],
        bar=bar[ids],space=spacing[ids],d1=d1[ids],d2=d2[ids],q=q[ids],bound=bound[ids],
        methods=admissible[:,ids],layer=layer[ids],base=base[ids],slide=slide[ids],
        lift=lift[ids],ecc=ecc,cut=cut[ids],vol=concrete[ids],lbs=lbs[ids],minimum=minimum)


def settlement(p,pad,grid):
    """Layer midpoint sum at the required discretization, also returning suffix integrals."""
    lower=np.empty((len(grid.B),p.maxpier+1),float)
    es=np.array([lay.moduli[pad.pos] for lay in p.layers])
    # Reuse the cumulative stress influence at contacts and pier depths for all elevations.
    for width in np.unique(grid.B):
        ids=np.flatnonzero(grid.B==width)
        b=width/12
        l=grid.L[ids[0]]/12
        height=max(p.integration,4*b)
        z=(np.arange(round(height/p.dz))+.5)*p.dz
        weight=p.dz*12*grid.a.service/((b+z)*(l+z))
        suffix=np.append(np.cumsum(weight[::-1])[::-1],0.)
        d=grid.D[ids,None]/12
        contacts=[np.searchsorted(z,x-d,side='left') for x in (grid.a.first,grid.a.second)]
        start=np.rint(np.arange(p.maxpier+1)/p.dz).astype(int)[None,:]
        lower[ids]=suffix[start]/es[0]
        for j,c in enumerate(contacts,1):
            lower[ids]+=suffix[np.maximum(start,c)]*(1/es[j]-1/es[j-1])
    if not np.all(lower>0) or np.any(np.diff(lower,axis=1)>1e-7):raise ValueError('settlement integration')
    return lower


def packing(p,b,l):
    """Conservative finite grid, with all installed pier sections inside the footing."""
    diameter=p.dia/12
    gap=diameter+p.gap
    pitch=math.sqrt(.75)*gap
    def slots(size,step,offset=0):
        return np.maximum(0,1+np.floor((size-diameter-offset+1e-9)/step)).astype(int)
    def stagger(w,h):
        m=slots(h,pitch)
        return (m+1)//2*slots(w,gap)+m//2*slots(w,gap,gap/2)
    return np.maximum.reduce((slots(b,gap)*slots(l,gap),stagger(b,l),stagger(l,b)))


def grid_options(p,pad,grid):
    """For each basic geometry, list settlement and incremental cost of each constructible count/depth."""
    grid.comp=settlement(p,pad,grid)
    limit=p.total/(1+getattr(p,'motion',0.))
    area=math.pi*(p.dia/24)**2
    max_ratio=area/(math.sqrt(.75)*(p.dia/12+p.gap)**2)
    upper=np.minimum(np.floor(grid.area*max_ratio/area).astype(int),packing(p,grid.B/12,grid.L/12))
    required=np.maximum(p.minratio,(grid.q*1000*p.ns/p.maxstress-1)/(p.ns-1))
    low=np.ceil(required*grid.area/area-1e-9).astype(int)
    grid.by_depth={}
    for depth in np.unique(grid.D):
        j=np.flatnonzero(grid.D==depth)
        shallow=j[grid.comp[j,0]<=limit]
        raw=(shallow,np.zeros_like(shallow),np.zeros_like(shallow),grid.comp[shallow,0],grid.base[shallow])
        lengths=np.maximum(upper[j]-low[j]+1,0)
        idx=np.repeat(j,lengths)
        if not len(idx):
            grid.by_depth[depth]=(raw,None)
            continue
        count=low[idx]+np.arange(len(idx))-np.repeat(np.cumsum(lengths)-lengths,lengths)
        ratio=count*area/grid.area[idx]
        stress=1000*grid.q[idx]*p.ns/(1+ratio*(p.ns-1))
        compression=stress/(144*pad.kg)
        depth_options=np.arange(p.minpier,p.maxpier+1)
        s=grid.comp[idx,p.minpier:]+compression[:,None]
        i,k=np.nonzero((s<=limit)&(stress[:,None]<=p.maxstress))
        ix=idx[i]
        n=count[i]
        t=depth_options[k]
        amount=grid.base[ix]+n*t*p.perft+grid.area[ix]*p.working/9
        grid.by_depth[depth]=(raw,(ix,n,t,s[i,k],amount))
    return grid


def ranges(source,values,target,span,radius=0.):
    """Min-cost predecessor under independent multiplicative movement errors.

    max |s_i(1+e_i)-s_j(1+e_j)| = |s_i-s_j| + radius*(s_i+s_j)
    for nonnegative movements and independent errors bounded by radius. This still
    defines a contiguous (possibly empty) interval in the ordered predecessor set.
    """
    if not 0<=radius<1 or span<0:raise ValueError('movement uncertainty')
    order=np.argsort(source,kind='stable')
    x=source[order]
    left=np.searchsorted(x,((1+radius)*target-span)/(1-radius),'left')
    stop=np.searchsorted(x,((1-radius)*target+span)/(1+radius),'right')
    valid=stop>left
    index=np.full(len(target),-1,dtype=int)
    if not valid.any():return index
    cost=values[order]
    levels=np.zeros((len(x).bit_length(),len(x)),dtype=np.int32)
    levels[0]=np.arange(len(x))
    for k in range(1,len(levels)):
        width=1<<(k-1)
        a,b=levels[k-1,:-width],levels[k-1,width:]
        levels[k,:-width]=np.where(cost[a]<=cost[b],a,b)
    lo=left[valid];hi=stop[valid]
    k=np.floor(np.log2(hi-lo)).astype(int)
    i,j=levels[k,lo],levels[k,hi-(1<<k)]
    index[valid]=order[np.where(cost[i]<=cost[j],i,j)]
    return index


def chain(p,grids,d,improved,allocation=np.inf):
    """Two-state shortest path on the column line. State records whether a rig is needed."""
    lower=[]
    sets=[]
    for grid in grids:
        if d not in grid.by_depth:return
        spread,pier=grid.by_depth[d]
        choices=[q for q in (spread,pier) if q is not None and len(q[0]) and (improved or q is spread)]
        if not choices:return
        lower.append(min(float(c[-1].min()) for c in choices))
        sets.append(choices)
    if sum(lower)>=allocation:return
    history=[]
    for j,(grid,group) in enumerate(zip(grids,sets)):
        spare=allocation-sum(lower)+lower[j]
        ix,count,t,s,cost=[np.concatenate(values) for values in zip(*group)]
        keep=cost<=spare
        ix,count,t,s,cost=(v[keep] for v in (ix,count,t,s,cost))
        if not len(ix):return
        deficit=allocation-sum(lower[j+1:])
        if not j:
            from_id=np.full(len(s),-1)
            active=count>0
            value=cost
        else:
            prev=history[-1]
            span=(grid.a.station-grids[j-1].a.station)*12/p.move
            if span<=0:raise ValueError('station order')
            span*=.997  # small guard against read-back rounding at a soil contact
            choices=[]
            # With a pier, the previous state no longer matters. Without one, preserve both.
            for use,where in [(False,~prev.active),(True,prev.active),(True,np.ones(len(prev.s),bool))]:
                # Choice order encodes the two transitions into a spread footing and the one into a pier.
                idx=np.flatnonzero(count>0 if len(choices)==2 else count==0)
                before=np.flatnonzero(where)
                if not len(idx) or not len(before):
                    choices.append(None)
                    continue
                rows=ranges(prev.s[before],prev.value[before],s[idx],span,getattr(p,'motion',0.))
                ok=rows>=0
                choices.append((idx[ok],before[rows[ok]],np.full(ok.sum(),use)))
            take=[c for c in choices if c is not None and len(c[0])]
            if not take:return
            idx,from_id,active=[np.concatenate(x) for x in zip(*take)]
            ix,count,t,s,cost=(v[idx] for v in (ix,count,t,s,cost))
            value=cost+prev.value[from_id]
        viable=value<=deficit
        if not viable.any():return
        history.append(Record(g=grid,ix=ix[viable],count=count[viable],t=t[viable],s=s[viable],own=cost[viable],
                        active=active[viable],value=value[viable],prev=from_id[viable]))
    allowed=np.flatnonzero(history[-1].active==improved)
    if not len(allowed):return
    cur=allowed[np.argmin(history[-1].value[allowed])]
    picked=[]
    for h in reversed(history):
        k=h.ix[cur]
        n=int(h.count[cur])
        area=math.pi*(p.dia/24)**2
        ratio=n*area/h.g.area[k]
        stress=1000*h.g.q[k]*p.ns/(1+ratio*(p.ns-1)) if n else 0
        picked.append(Record(a=h.g.a,grid=h.g,idx=k,pier=n,depth=int(h.t[cur]),
                     settlement=float(h.s[cur]),ratio=float(ratio),stress=float(stress),cost=float(h.own[cur])))
        cur=h.prev[cur]
    return list(reversed(picked))


def best(p,pad,grids,improved):
    """Admissible lower bound with all adjacency constraints relaxed, for each shared depth."""
    options=[]
    for d in sorted(set.intersection(*(set(g.by_depth) for g in grids))):
        floor=0
        first_pier=math.inf
        for g in grids:
            choices=g.by_depth[d] if improved else g.by_depth[d][:1]
            low=[v[-1].min() for v in choices if v is not None and len(v[0])]
            if not low:break
            floor+=min(low)
            if improved and choices[1] is not None and len(choices[1][0]):
                first_pier=min(first_pier,float(choices[1][-1].min()-min(low)))
        else:
            if improved:
                # The relaxed problem still requires at least one treated unit.
                if not math.isfinite(first_pier):continue
                floor+=first_pier
            pumping=math.ceil(max(0,d/12-pad.gwt)*p.pump)
            fixed=pumping*p.dewater+int(improved)*p.modtest
            options.append((float(floor+fixed),int(d),pumping,fixed))
    if not options:return
    incumbent=np.inf
    chosen=None
    for lb,d,pumping,fixed in sorted(options):
        if lb>=incumbent:break
        items=chain(p,grids,d,improved,incumbent-fixed)
        if not items:continue
        value=sum(v.cost for v in items)+fixed
        if value<incumbent:
            incumbent=value
            chosen=Record(d=d,improved=improved,pad=pad,items=items,pump=pumping,lower=min(options)[0],
                       cost=value,tests=int(improved))
    return chosen


def solve_pad(p,pad,maxwidth=372):
    grids=[grid_options(p,pad,plan_grid(p,pad,a,maxwidth)) for a in pad.units]
    solutions=[best(p,pad,grids,flag) for flag in (False,True)]
    if not all(solutions):raise ValueError('incomplete alternative analysis '+pad.tag)
    for g in grids:g.by_depth.clear()
    for b in solutions:
        utilization=[]
        for j,r in enumerate(b.items):
            g=r.grid;k=r.idx
            if g.B[k]>=maxwidth and not r.a.wall:raise ValueError('width search truncated')
            levels={'BEARING':g.q[k]/g.bound[k],'SETTLEMENT':r.settlement/p.total,'MIN_WIDTH':g.minimum/g.B[k]}
            if r.a.wall:levels.update({'OVERTURNING':6*g.ecc/g.B[k],'SLIDING':p.slide/g.slide[k],'UPLIFT':1.5/g.lift[k]})
            r.angular=0.
            for ix in (j-1,j+1):
                if not 0<=ix<len(b.items):continue
                q=b.items[ix]
                r.angular=max(r.angular,abs(r.settlement-q.settlement)/(12*abs(r.a.station-q.a.station)))
            levels['ANGULAR_DISTORTION']=r.angular*p.move
            r.governs=max(levels,key=levels.get)
            r.utilization=levels
            utilization.extend((value,tag) for tag,value in levels.items())
        b.use,b.governs=max(utilization)
    return solutions


def programme(p,alternatives,rig_price=None):
    """Solve the fixed-charge campus problem by sorting site-specific savings."""
    rig=p.rig if rig_price is None else rig_price
    priority=sorted(range(len(alternatives)),key=lambda i:alternatives[i][1].cost-alternatives[i][0].cost)
    programmes=[]
    for m in range(len(priority)+1):
        chosen=[group[int(i in priority[:m])] for i,group in enumerate(alternatives)]
        rigs=math.ceil(m/p.slots)
        charges=rigs*rig
        names=[b.pad.tag for b in chosen if b.improved]
        assignments={f'RIG-{i+1}':names[i*p.slots:(i+1)*p.slots] for i in range(rigs)}
        programmes.append(Record(chosen=chosen,rigs=rigs,fee=charges,assignment=assignments,pads=names,
            cost=sum(v.cost for v in chosen)+charges))
    return min(programmes,key=lambda q:q.cost),programmes


def solve(p):
    p.alts=[solve_pad(p,pad) for pad in p.pads]
    p.winner,p.frontier=programme(p,p.alts)
    return p.winner


def audit_margins(p,choice,season,separation,radius):
    """Re-price no items. Test the chosen geometry against independent sensitivities."""
    water=angular=total=0.
    close=0
    for group in choice.chosen:
        pad=group.pad
        last=None
        for r in group.items:
            i=r.idx
            b,l,d=[v[i]/12 for v in (r.grid.B,r.grid.L,r.grid.D)]
            check=capacity(p,pad,r.a,b,l,d,max(0,pad.gwt-season))[0]
            bound=min(float(selection(p,check)),float(r.grid.bound[i]))
            water=max(water,float(r.grid.q[i]/bound))
            close+=int(min(abs(d-r.a.first),abs(d-r.a.second))<=separation)
            total=max(total,(1+radius)*r.settlement/p.total)
            if last:
                delta=abs(r.settlement-last.settlement)+radius*(r.settlement+last.settlement)
                angular=max(angular,delta*p.move/(12*(r.a.station-last.a.station)))
            last=r
    return Record(cost=choice.cost,water=water,angular=angular,total=total,close=close)


def guarded(p):
    """Quantify the premium over the nominal solution, with the same prices and physical model."""
    p.season=p.separation=p.motion=0.
    original=solve(p)
    p.season=p.fluctuation
    p.separation=.5*p.dz
    p.motion=.01
    p.nominal=audit_margins(p,original,p.season,p.separation,p.motion)
    answer=solve(p)
    p.audit=audit_margins(p,answer,p.season,p.separation,p.motion)
    if p.audit.close or max(p.audit.water,p.audit.angular,p.audit.total)>1+1e-8:
        raise ValueError('sensitivity failure')
    return answer
