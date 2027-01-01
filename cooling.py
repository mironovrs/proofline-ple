"""Cooling plant simulation. Read IDF objects as data. Never load code from project files."""
from collections import Counter,defaultdict
import csv
from dataclasses import dataclass
import io
import itertools
import math
import re
from types import SimpleNamespace as NS
import numpy as np
from shapely import box,Point,Polygon,union_all
import recordset as rs
from recordset import plain,numeric,number,lookup


COLLECT=[r'^task\.md$',r'^(?:DC-02|23_65|UFC_3-410|GSA_PBS|RFI-|VD-|M-401.*RevC|M-60|E-60|S-401|'
         r'LCD_.*PHOENIX|EC-01|UT-01|PW-LTR|WT-01|UFM_|WQP_|10_CFR|NISTIR.*xlsx|'
         r'EnergyPlus_datasets|EnergyPlus_src_)']
W_PER_TON=12000*.29307107017222


def objects(data):
    """Parse non-quoted IDF tables including null fields. Retain the exact curve designations."""
    out={}
    text=re.sub('!.*','',data.decode('utf-8-sig',errors='replace'))
    for body in text.split(';'):
        parts=list(map(plain,body.split(',')))
        if len(parts)<2:continue
        family,name=parts[:2]
        out[family,name]=parts[2:]
    return out


def stream(rec,q):
    return csv.DictReader(io.TextIOWrapper(io.BytesIO(rec.raw(q)),encoding='utf-8-sig',errors='replace',newline=''))


def climate(rec,p):
    vals=Counter()
    press=[]
    p.years=set()
    ids=set()
    p.reports=Counter()
    for item in rec.matches('LCD_.*PHOENIX'):
        for r in stream(rec,item):
            if r['REPORT_TYPE'].strip() not in ('FM-15','FM-16'):continue
            ids.add(r['STATION'])
            p.years.add(r['DATE'][:4])
            def field(k):
                m=re.match(r'^([+-]?\d+(?:\.\d+)?)',r['Hourly'+k].strip())
                return float(m[1]) if m else None
            wb,db,bar=map(field,('WetBulbTemperature','DryBulbTemperature','StationPressure'))
            if bar and 20<bar<32:press.append(bar)
            if wb is None or db is None:continue
            p.reports[r['REPORT_TYPE']]+=1
            vals[(wb,db)]+=1
    if len(ids)!=1 or len(p.years)!=3 or sum(vals.values())<20000:raise ValueError('climate coverage')
    p.station=next(iter(ids))
    p.pressure=np.mean(press)*3386.389
    p.count=sum(vals.values())
    w,d=np.repeat(np.array(list(vals)),list(vals.values()),axis=0).T
    p.design=float(np.quantile(w,.99))+p.adder
    p.failure=float(np.quantile(w,1-p.exception/100))+p.adder
    p.winter=float(np.quantile(d,.004))
    bins=Counter()
    for (wb,db),n in vals.items():
        w=2*math.floor(wb/2)+1
        bins[w,max(w,5*math.floor(db/5)+2.5)]+=n
    p.wet,p.dry,p.hours=np.array([(w,d,n*8760/p.count) for (w,d),n in sorted(bins.items())]).T
    if abs(sum(p.hours)-8760)>1e-6 or len(p.wet)<40:raise ValueError('weather roll-up')


def chemistry(rec,p):
    wt=p.wt=plain(rec.text('WT-01'))
    assays=defaultdict(dict)
    for r in stream(rec,'^WQP'):
        if r['ResultSampleFractionText'].lower()!='dissolved':continue
        if not r['ResultMeasure/MeasureUnitCode'].lower().startswith('mg/l'):continue
        key=r['CharacteristicName']
        if key=='Total dissolved solids' and not re.search(r'ROE|180 deg C|residue',str(r),re.I):continue
        try:v=float(r['ResultMeasureValue'])
        except ValueError:continue
        assays[r['ActivityStartDate']][key]=v
    required={'Calcium','Sulfate','Silica','Alkalinity','Total dissolved solids'}
    p.date=max(date for date,values in assays.items() if required<=values.keys())
    p.water=assays[p.date]
    p.ca=p.water['Calcium']*numeric('dissolved calcium multiplied by ([0-9.]+[0-9])',wt)
    p.tds=p.water['Total dissolved solids']
    p.alk=numeric('M-alkalinity at ([0-9.]+) ppm',wt)
    p.psi_min=numeric('Scaling Index of not less than ([0-9.]+[0-9])',wt)
    p.treat=numeric(r'billed at \$([0-9.]+) per',wt)
    ref=plain(rec.text('^UFM_'))
    b=ref.rsplit('Table A-2 Factor "B" for Temperature',1)[-1].split('Find value of "B"')[0]
    table=[]
    for row in re.findall(r'(\d{2,3}(?: (?:--|\d\.\d\d)){5})',b):
        lo,*seq=row.split()
        table.extend((float(lo)+2*j,float(z)) for j,z in enumerate(seq) if z!='--')
    p.B=np.asarray(table).T
    if len(table)<60:raise ValueError('temperature factor')
    p.ph_eq=numeric(r'pHeq = ([\d.]+) log TA',ref)*math.log10(p.alk)+numeric(r'log TA \+ ([\d.]+)',ref)
    # Use the lower published soluble threshold. The programme pH range straddles the high-pH criterion.
    p.silica_limit=numeric(r'maximum silica solubility is ([\d.]+) ppm',ref)/p.water['Silica']
    p.utility=plain(rec.text('^PW-LTR-014'))
    p.amend=plain(rec.text('^PW-LTR-019'))
    p.allotment={k:list(map(number,(x,y,z))) for k,x,y,z in re.findall(
        r'\b([A-Z]+) - [^|]+? \| ([\d,]+) \| ([\d,]+) \| ([\d,]+)',p.utility)}
    for k,x,y in re.findall(r'\b([A-Z]+) - [^|]+? \| ([\d,]+) \| ([\d,]+)',p.amend):
        if p.allotment[k][0]!=number(x):raise ValueError('allocation change history')
        p.allotment[k][0]=number(y)


def concentration(p,cwr):
    B=np.interp(cwr,*p.B)
    def psi(cycles):
        A=(np.log10(p.tds*cycles)-1)/10
        C=np.log10(p.ca*cycles)-.4
        D=math.log10(p.alk)
        return 2*(9.3+A+B-C-D)-p.ph_eq
    # PSI is affine in log10(cycles). This inversion avoids a chemistry search grid.
    cap=np.minimum(p.silica_limit,10**((psi(1.)-p.psi_min)/1.8))
    return cap,psi


def read(rec):
    p=NS()
    p.dc=rec.text('^DC-02')
    p.rfi=plain(rec.text('RFI-031'))
    p.motors=plain(rec.text('RFI-034'))
    p.spec=plain(rec.text('23_65_'))
    p.agency=plain(rec.text('^GSA_PBS'))
    ufc=plain(rec.text('^UFC_3-410'))
    p.adder=numeric(r'wet closed-circuit cooling towers, add ([\d.]+) °F',ufc)
    p.exception=numeric(r'evaporative machines\) at the ([0-9.]+)% evaporation design',p.agency)
    p.under=numeric(r'minimum ([\d.]+)-foot clearance must be maintained between the top of the roof',p.agency)
    p.space=numeric(r'Cooling tower or evaporative condensers [\d.]+ ([\d.]+)',p.agency)
    p.sound=numeric(r'sound power level .*?not exceed ([\d.]+) dB',p.spec)
    p.driftmax=numeric(r'not exceed ([\d.]+) percent of the design circulating',p.spec)
    climate(rec,p)
    chemistry(rec,p)
    p.curves=objects(rec.raw('datasets_Chillers'))
    york=next(v for (k,name),v in objects(rec.raw('datasets_Perf')).items()
              if k.lower()=='coolingtowerperformance:yorkcalc' and 'default' in name.lower())
    p.yr=np.array(york[:9],dtype=float)
    p.coef=np.array(york[9:],dtype=float).reshape(3,3,3)
    p.cells={}
    p.fans=rec.book('VD-02')
    drive=next(r[1] for r in p.fans['Drives'] if str(r[0]).startswith('Drive efficiency'))
    p.elim={k:float(v) for k,v in re.findall(r'(DE-\d+) Cellular PVC ([\d.]+)',plain(rec.text('VD-04')))}
    for row in rec.text('VD-01').splitlines():
        if not row.startswith('CTX-'):continue
        name,nom,minimum,maximum,hp,shaft,air,w,sep,h,op,ship,clr,db=row.split()
        fan=next(r for r in p.fans['FanData'] if r[0]==name)
        motor=next(r for r in p.fans['MotorData'] if r[0]==number(hp) and str(r[3]).startswith('Premium'))
        if number(air)!=fan[2] or number(shaft)!=fan[3] or number(hp)!=fan[4]:raise ValueError('fan mismatch')
        p.cells[name]=NS(name=name,nom=number(nom),qmin=number(minimum),qmax=number(maximum),
                     hp=number(hp),bhp=number(shaft),air=number(air),w=number(w),h=number(h),
                     weight=number(op),gap=number(clr),sound=number(db),low=float(fan[5]),free=float(fan[6]),
                     poles=int(motor[1]),enclosure=motor[2],eff=float(motor[4]),
                     kw=number(shaft)*.7457/(motor[4]/100*drive))
    p.chillers=rec.book('M-601')['ChillerSchedule']
    p.elec=rec.book('E-601')
    p.loads=rec.book('M-603')
    p.vendor=plain(rec.text('VD-03'))
    p.pump={}
    for line in p.dc.splitlines():
        items=line.split(' | ')
        if len(items)==7 and items[0] in p.loads and items[1][0].isdigit():
            p.pump[items[0]]=tuple(map(number,items[1:]))
    if set(p.pump)!=set(p.loads):raise ValueError('pump records')
    p.plants={k:plant(p,k) for k in p.loads}
    geometry(rec,p)
    return p


def plant(p,k):
    sched=[v for v in p.chillers if v[1]==k]
    if len({v[2] for v in sched})!=1:raise ValueError('mixed fleet')
    entry=sched[0]
    q=NS(name=k,count=len(sched),unit=entry[2],lwt=entry[4],pump=p.pump[k])
    limits=lookup(re.escape(q.unit)+r' ((?:[\d.]+ ){6}[\d.]+)',p.vendor)
    tag,rated,q.qmin,q.qmax,q.min_t,q.max_t,dp=map(number,limits.split())
    obj=p.curves['Chiller:Electric:EIR',q.unit]
    q.nominal=float(obj[0])/W_PER_TON
    q.cop=number(obj[1])
    q.cap,q.eir=[np.array(p.curves['Curve:Biquadratic',name][:10],float) for name in obj[6:8]]
    q.part=np.array(p.curves['Curve:Quadratic',obj[8]][:5],float)
    q.minimum,q.maximum,q.target,q.unload=map(number,obj[9:13])
    if not np.allclose([q.maximum,q.minimum,q.pump[0],dp],[entry[9],entry[8],rated,q.pump[3]]):
        raise ValueError('chiller schedule')
    rows=p.loads[k]
    q.db,q.tons=np.array([r[:2] for r in rows if isinstance(r[0],(int,float))]).T
    q.duty=float(next(r[1] for r in rows if str(r[0]).startswith('Design block')))
    q.load=np.interp(p.dry,q.db,q.tons)
    q.mcc=next(line.split(' | ')[-1] for line in p.dc.splitlines()
               if line.startswith(k+' | ') and 'MCC-' in line)
    q.spare=next(number(r[1]) for r in p.elec[q.mcc] if str(r[0]).startswith('Spare capacity'))
    q.retained=0.
    if q.mcc in p.motors.split('Question 2')[0]:
        hp=numeric(r'driven by a ([\d.]+) hp',p.motors)
        eta=numeric(r'efficiency of ([\d.]+) percent',p.motors)/100
        vfd=numeric(r'efficiency of ([\d.]+) at rated',p.motors)
        count=len(set(re.findall(r'\bEF-[A-Z]\d+\b',p.motors)))
        q.retained=hp*.7457*count/(eta*vfd)
        q.spare-=q.retained
    q.allocation,q.peak_water,q.peak_waste=p.allotment[k]
    return q


def geometry(rec,p):
    m=rs.dxf(rec.raw('M-401.*RevC')).modelspace()
    s=rs.dxf(rec.raw('S-401.*RevC')).modelspace()
    p.intake=[Point(tuple(q.dxf.center)[:2]) for q in m.query('CIRCLE[layer=="M-EQPM-INTK"]')]
    def zones(space,layer):
        for poly in space.query('LWPOLYLINE[layer=="'+layer+'"]'):
            if any(pt[0] for pt in poly.get_points('b')):raise ValueError('curved roof edge')
            g=Polygon(poly.get_points('xy'))
            if not g.is_valid or g.area<=0:raise ValueError('invalid roof polygon')
            texts=[q.dxf.text for q in space.query('TEXT[layer=="'+layer+'"]') if g.contains(Point(tuple(q.dxf.insert)[:2]))]
            yield g,plain(' '.join(texts))
    for g,t in zones(m,'M-EQPM-ZONE'):
        k=lookup(r'Equipment Zone (\w+)',t)
        p.plants[k].zone=g
        p.plants[k].frames=[]
    for g,t in zones(s,'S-ROOF-ZONE'):
        k=lookup(r'Framing Zone (\w+)-',t)
        p.plants[k].frames.append((g,numeric(r'SUPERIMPOSED LOAD ([\d.]+) PSF',t)))
    if not p.intake or not all(q.frames for q in p.plants.values()):raise ValueError('roof map')



def degc(t):return (t-32)/1.8


def quad(coeff,x):return coeff[0]+x*(coeff[1]+x*coeff[2])


def bi(coeff,x,y):
    x=np.clip(x,coeff[6],coeff[7])
    y=np.clip(y,coeff[8],coeff[9])
    return quad(coeff[:3],x)+y*(coeff[3]+coeff[5]*x+coeff[4]*y)


def chiller(q,count,tons,temperature):
    t=degc(temperature)
    t0=degc(q.lwt)
    cap=q.nominal*bi(q.cap,t0,t)
    ratio=tons/(count*cap)
    duty=np.minimum(ratio/q.minimum,1.)
    plr=np.clip(np.maximum(q.unload,ratio),q.part[3],q.part[4])
    input_kw=count*cap*(W_PER_TON/1000)/q.cop*bi(q.eir,t0,t)*quad(q.part,plr)*duty
    reject=tons*12000+input_kw*12000*1000/W_PER_TON
    return cap,ratio,input_kw,reject


def pump(q,qp):
    rated,lift,pipe,cond,eff,motor=q.pump
    head=lift+(pipe+cond)*(qp/rated)**2
    return qp*head/(3960*eff)*.7457/motor


def york(p,wb):
    """Polynomial grouped in powers of liquid/gas, then range, then wet bulb (°C)."""
    return tuple(tuple(quad(row,wb) for row in group) for group in p.coef)


def positive_root(c,b,a):
    # The lower, stable crossing of c + b*x + a*x**2 = 0. b is positive in the operating region.
    discr=b*b-4*a*c
    denom=b+np.sqrt(np.maximum(discr,0.))
    return np.divide(-2*c,denom,out=np.zeros_like(denom,dtype=float),where=denom>1e-14)


def attainable(coeff,entering_delta,flow_air):
    """Range from the water-inlet state at a prescribed fan speed."""
    const,first,second=(quad(triplet,flow_air) for triplet in zip(*coeff))
    return np.maximum(0.,positive_root(const-entering_delta,first+1.,second))


def controls(cell,coeff,entering_delta,needed,ratio):
    """Solve the low-speed cycling regime before using the modulating branch."""
    full=attainable(coeff,entering_delta,ratio)
    forced=attainable(coeff,entering_delta,ratio/cell.low)
    off=cell.free*full
    fan=np.divide(needed-off,forced-off,out=np.ones_like(full),where=forced>off+1.e-9)
    fan=np.where(needed<=off,0.,np.clip(fan,0.,1.))
    a,b,c=(quad(term,needed) for term in coeff)
    ff=positive_root(a+needed-entering_delta,b,c)
    speed=np.clip(ratio/np.maximum(ff,1.e-6),cell.low,1.)
    speed=np.where(needed>=full-1.e-6,1.,speed)
    mod=needed>forced+1.e-7
    fan=np.where(mod,1.,fan)
    speed=np.where(mod,speed,cell.low)
    avg=cell.free+fan*(speed-cell.free)
    if np.min(avg)<=0:raise ValueError('zero air mass')
    return avg,fan,cell.kw*speed**3*fan


def operating(p,q,cell,n,flow,wb,load,floor,offset,forced=False):
    """Evaluate every active machine count against its own converged water temperature."""
    wet=np.clip(degc(np.asarray(wb,dtype=float)),*p.yr[:2])
    ref=32+1.8*wet
    vals=york(p,wet)
    target=ref if forced else np.maximum(q.min_t,np.maximum(floor,wb+offset))
    low=max(cell.qmin,p.yr[6]*cell.nom)
    Q=np.asarray(flow,dtype=float)
    out=None
    for i in ([q.count] if forced else range(q.count,0,-1)):
        vol=Q*(i/q.count)
        cells=np.minimum(n,np.maximum(1,np.floor(vol/low+1.e-10))).astype(int)
        frac=vol/(cells*cell.nom)
        cws=target
        for step in range(10):
            cap,ratio,power,heat=chiller(q,i,load,cws)
            tr=heat/(500*vol*1.8)
            predicted=quad(tuple(quad(s,tr) for s in vals),frac)
            t_new=np.maximum(target,ref+1.8*predicted)
            error=abs(t_new-cws)
            cws=t_new
            if np.max(error)<1e-8:break
        cap,ratio,power,heat=chiller(q,i,load,cws)
        spread=heat/(500*vol)
        diff=(cws-ref)/1.8
        if forced:
            air=fan=1.
            unit=cell.kw
        else:
            air,fan,unit=controls(cell,vals,diff+spread/1.8,spread/1.8,frac)
        raw=dict(cws=cws,cap=cap*i,ratio=ratio,spread=spread,chiller=power,heat=heat,chillers=i,
                 cells=cells,vol=vol,frac=frac,air=air,plr=fan,fan=cells*unit,pump=pump(q,Q/q.count)*i,
                 approach=diff*1.8,cwr=cws+spread,residual=error)
        if out is None:out={key:np.broadcast_to(z,np.shape(cws)) for key,z in raw.items()}
        else:
            available=ratio<=1.+1.e-9
            out={key:np.where(available,z,out[key]) for key,z in raw.items()}
    out['kw']=out['pump']+out['chiller']+out['fan']
    return NS(**out)


def humidity_ratio(t,pressure):
    """Saturation pressure in Pa above liquid water (project psychrometric convention)."""
    K=t+273.15
    logp=(-5800.2206/K+1.3914993+K*(-.048640239+K*(4.1764768e-5-1.4452093e-8*K))+6.5459673*np.log(K))
    vap=np.exp(logp)
    return .62198*vap/np.maximum(pressure-vap,1000.)


def saturation_enthalpy(t,pressure):
    return 1004.84*t+humidity_ratio(t,pressure)*(2500940.+1858.95*t)


def saturated(p,c,state,wet,dry):
    """Solve moist-air outlet enthalpy in the saturated-exit water-use model."""
    db,wb=degc(dry),degc(wet)
    wet_h=humidity_ratio(wb,p.pressure)
    win=np.maximum(1.e-5,((2501-2.381*wb)*wet_h-(db-wb))/(2501+1.805*db-4.186*wb))
    density=p.pressure/(287.*(db+273.15)*(1+1.6077687*win))
    air=state.air*state.cells*c.air*.028316846592/60*density
    h=saturation_enthalpy(wb,p.pressure)+state.heat*(W_PER_TON/12000)/air
    # Invert the monotone saturated enthalpy relation by bracketed iteration.
    left=wb
    right=97.
    for _ in range(25):
        mid=(left+right)*.5
        under=saturation_enthalpy(mid,p.pressure)<h
        left,right=np.where(under,mid,left),np.where(under,right,mid)
    ts=(left+right)*.5
    wo=(h-1004.84*ts)/(2500940+1858.95*ts)
    tm=np.maximum((db+ts)*.5,4.)
    rho=1000*(1-(tm+288.9414)/(508929.2*(tm+68.12963))*(tm-3.9863)**2)
    return np.maximum(0.,air*(wo/(1+wo)-win/(1+win))/rho*60/.003785411784)


def balance(p,c,n,flow,state,wet,dry,cycles,drift,method):
    if method=='SATURATED-EXIT':evap=saturated(p,c,state,wet,dry)
    elif method=='LOSS-FACTOR':evap=state.vol*state.spread*.001
    else:raise ValueError('evaporation model')
    lost=flow/n*state.cells*state.air*(drift*.01)
    blow=np.maximum(evap/(cycles-1)-lost,0.)
    return np.stack((evap,lost,blow,evap+lost+blow),axis=-1)


def violations(p,q,c,st):
    low,high=p.yr[2:4]*1.8
    al,ah=p.yr[4:6]*1.8
    flow=st.frac*c.nom
    lg=st.frac/np.maximum(st.air,c.low)
    return dict(range_min=low/st.spread,range_max=st.spread/high,approach_min=al/np.maximum(st.approach,1.e-6),
                approach_max=st.approach/ah,minimum=p.yr[6]/st.frac,maximum=st.frac/p.yr[7],
                approach_temp=st.cws/q.max_t,temperature_floor=q.min_t/st.cws,
                cell_min=c.qmin/flow,cell_max=flow/c.qmax,liquid_to_gas=lg/p.yr[8],
                available=st.ratio,plr=st.ratio/q.maximum,residual=st.residual/.001)


def fits(p,q,c,n):
    """Pack clearance rectangles at frame and zone breakpoints with backtracking."""
    xmin,ymin,xmax,ymax=q.zone.bounds
    gap=c.gap
    valid=[(g,lim) for g,lim in q.frames if c.weight/(c.w*c.h)<=lim+1e-8]
    if not valid or n*c.w*c.h>q.zone.area:return
    # Candidate anchors include every mixed stack from either outer edge and every frame seam.
    targets=set()
    for w,h in [(c.w,c.h),(c.h,c.w)]:
        origins=[(xmin+gap,xmax-gap-w),(ymin+gap,ymax-gap-h)]
        for axis in (0,1):
            origins[axis]=set(origins[axis])
            for g,_ in valid:
                origins[axis].add(g.bounds[axis])
                origins[axis].add(g.bounds[axis+2]-(w,h)[axis])
        loc=[]
        for axis,bases in enumerate(origins):
            lo,hi=(xmin,ymin)[axis]+gap,(xmax,ymax)[axis]-gap-(w,h)[axis]
            coords={base+sign*(i*(c.w+gap)+j*(c.h+gap)) for base in bases for sign in (-1,1)
                    for i in range(n) for j in range(n-i) if lo<=base+sign*(i*(c.w+gap)+j*(c.h+gap))<=hi}
            loc.append(sorted(coords))
        targets.update((x,y,x+w,y+h) for x,y in itertools.product(*loc))
    rect=[]
    rectangular=q.zone.equals(box(*q.zone.bounds))
    for bounds in sorted(targets,key=lambda b:(b[1],b[0],b[2])):
        g=box(*bounds)
        if not rectangular and (not q.zone.covers(g) or q.zone.boundary.distance(g)<gap-1.e-8):continue
        lim=max((lim for f,lim in valid if f.covers(g)),default=0.)
        if lim>0 and all(g.distance(d)>=p.space-1e-8 for d in p.intake):rect.append((g,lim))
    if len(rect)<n:return
    # A feasibility clique. Adjacencies stored as integer bitsets.
    xs=np.array([g.bounds for g,_ in rect])
    pair=[]
    for i,(x,y,X,Y) in enumerate(xs):
        dx=np.maximum(np.maximum(0,x-xs[:,2]),xs[:,0]-X)
        dy=np.maximum(np.maximum(0,y-xs[:,3]),xs[:,1]-Y)
        flags=(np.arange(len(xs))>i)&(np.maximum(dx,dy)>=gap-1e-8)
        pair.append(int.from_bytes(np.packbits(flags,bitorder='little').tobytes(),'little'))
    visited=0
    def choose(active,path):
        nonlocal visited
        if len(path)==n:return [rect[i] for i in path]
        visited+=1
        if visited>100000:return
        while active.bit_count()+len(path)>=n:
            x=active&-active
            active^=x
            i=x.bit_length()-1
            r=choose(active&pair[i],path+[i])
            if r:return r
    return choose((1<<len(rect))-1,[])
