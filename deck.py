"""Gravity, anchorage, snow and semi-rigid roof diaphragm design with a stock catalogue."""
from dataclasses import dataclass
from itertools import groupby
from types import SimpleNamespace
import re
import math
import numpy as np
from recordset import lookup,number,numeric,plain
from lattice import Grid,Frame,Case,series

COLLECT=[r'^task\.md$',r'^T-.*Transmittal',r'Roof.*\.ifc$',r'^EOR-.*Criteria_Roof',
         r'^LAT-.*Lateral',r'^SNOW-',r'.*Steel_Deck_Catalogue',r'^Joist_and_',r'^Deck_Stock',
         r'^Cost_Plan',r'^OBD-.*docx',r'TEMPLATE\.xlsx$',r'.*Model_Note',r'^S-501',
         r'^UFC_3-301-01',r'^29_CFR_1926']


@dataclass(frozen=True)
class Bounds:
    name:str
    left:float
    bottom:float
    right:float
    top:float
    height:float


def footprint(model):
    """Transform actual IFC extrusions into the building grid. Refuse non-rectangular sections."""
    import ifcopenshell as ifc
    import ifcopenshell.util.unit as unit
    from extrusions import from_product
    doc=ifc.file.from_string(model.decode('utf-8-sig'))
    to_feet=unit.calculate_unit_scale(doc)/.3048
    def to_box(p):
        body=from_product(p,to_feet)
        return Bounds(body.name,*body.lo[:2],*body.hi[:2],round(body.extent(2),6))
    def members(k):return [to_box(p) for p in doc.by_type(k)]
    slab,=members('IfcSlab')
    if slab.left or slab.bottom:raise ValueError('verify project origin')
    return slab,members('IfcOpeningElement'),members('IfcBuildingElementProxy'),members('IfcWall')


@dataclass(frozen=True)
class Spec:
    gage:int
    nails:int
    kind:str
    ns:int
    weight:float
    shear:float
    G:float
    strength:float
    pressure:float
    bearing:float
    flex:float
    rate:float
    @property
    def config(self):
        return self.nails,self.kind,self.ns


def options(p):
    import span_table
    cat=p.manual
    flat=plain(cat)
    limit=int(numeric(r'heavier than (\d+) gage',flat))
    modulus=numeric(r'modulus of elasticity used throughout this manual is E = ([,\d]+)',flat)*1000
    weight={int(g):(float(t),float(w),float(ix),float(sn)) for g,t,w,ix,sp,sn in re.findall(
        r'(?m)^(\d\d) (0\.\d+) ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+)\s*$',cat)}
    end={int(g):number(q) for g,q in re.findall(r'(?m)^(\d\d) ([\d,]+)\s*$',cat)}
    pull={int(g):float(f) for g,t,f in re.findall(r'(?m)^(\d\d) (0\.\d+) (\d+)\s*$',cat)}
    fy=numeric(r'Fy = ([\d.]+) ksi',flat)
    factor=numeric(r'safety factor is Omega_b = (\d+\.\d+)',flat)
    delta=numeric(r'delta = ([\d.]+) w',flat)
    head=numeric(r'd_head = ([\d.]+) in',flat)
    fu=numeric(r'Fu = ([\d.]+) ksi',flat)
    coef=numeric(r'Pnov = ([\d.]+) d_head',flat)
    cap=head*fu*coef*1000
    # Decode the reference equations separately from the rows they predict.
    # A row transposition can otherwise preserve apparent strength and mass.
    def coefficients(symbol):
        expr=(re.escape(symbol)+r' = ([\d.]+) x \(t / t_\d+\)\^([\d.]+) x \(n / ([\d.]+)\)\^([\d.]+)'
              r' x \(1 \+ ([\d.]+) \(ns - (\d+)\)')
        match=re.search(expr,flat)
        if not match:raise ValueError('missing diaphragm reference equation')
        return tuple(map(float,match.groups()))
    shear,rigidity=map(coefficients,('Sn',"G'"))
    tref=numeric(r't_\d+ = ([\d.]+) in',flat)
    qref=numeric(r'Qs_screw = (\d+) lb',flat)
    qs={k:int(v) for k,v in re.findall(r'(?m)^(\S+) [^\n]+? (\d+) gage \d+ and thinner\s*$',cat)}
    gages,limits=re.search(r'(?m)^Gage ([\d ]+)\s*\nBuckling limit on Sn \(plf\) ([\d, ]+)',cat).groups()
    buckling=dict(zip(map(int,gages.split()),map(number,limits.split()),strict=True))
    p.tables=SimpleNamespace(fy=fy,factor=factor,delta=delta,modulus=modulus/1000,head=head,fu=fu,
                             coef=coef,thickness=tref,reference=qref,weight=weight,bearing=end,
                             pull=pull,qs=qs,buckling=buckling,shear=shear,rigidity=rigidity,
                             bp=limit,rows=0,max_q=0.,max_g=0.)
    p.tables.uniform=span_table.allowable(cat,p.dx)
    p.tables.diaphragm=span_table.shear_tables(cat,p.dx)
    g=None
    counts=sorted(set(map(int,re.findall(r'ns=(\d+)',cat))))
    for ln in cat.splitlines():
        m=re.fullmatch(r'5\.\d+ Gage (\d+)',ln.strip())
        if m:g=int(m[1])
        row=ln.replace(',','').split()
        if not re.match(r'^36/\d+ ',ln) or not g or g not in p.rates or p.lead.get(g,math.inf)>p.delivery:continue
        n=int(row[0].split('/')[1])
        kind=row[1]
        if kind=='BP' and g<limit:continue
        t,w,ix,sn=weight[g]
        if abs(pull[g]-cap*t)>1.01:raise ValueError('pull-over units')
        capacity=1000*fy/factor*sn/(p.dx**2*12/10)
        if g not in p.tables.diaphragm or abs(p.tables.uniform[g]-capacity)>.501:
            raise ValueError('bending units or table span')
        flex=delta*(12*p.dx)**4/(12*modulus*ix)
        for ns,q,k in zip(counts,row[2::2],row[3::2],strict=True):
            if p.dx*12/(ns+1)>p.spacing:continue
            def reconstruct(a):
                base,u,n0,v,b,s0=a
                return base*(t/tref)**u*(n/n0)**v*(1+b*(ns-s0)*qs[kind]/qref)
            err=abs(qfloat(q)-min(buckling[g],reconstruct(shear)))
            gap=abs(float(k)-reconstruct(rigidity))
            p.tables.rows+=1
            p.tables.max_q=max(err,p.tables.max_q)
            p.tables.max_g=max(gap,p.tables.max_g)
            if err>.500001 or gap>.050001:raise ValueError('catalogue and diaphragm equations disagree')
            unit=p.rates[g]+(p.rates['support']*n+p.rates[kind]*ns)/(p.cover*p.dx)
            yield Spec(g,n,kind,ns,w,p.phi*qfloat(q),float(k),capacity,
                       p.phit*pull[g]*n/(p.cover*p.dx),end[g],flex,unit)


def qfloat(v):
    return float(v.replace(',',''))


def read(rec):
    transmittal=rec.text(r'^T-.*Transmittal')
    import deck_sources as sources
    index=sources.current_revisions(transmittal)
    criteria=sources.released(rec,index,'^EOR-.*Criteria_Roof')
    current=sources.released(rec,index,r'Roof.*\.ifc$')
    if current.name not in rec.text('.*Model_Note'):raise ValueError('IFC note does not identify this model')
    p=SimpleNamespace()
    p.eor=criteria.name.split('_')[0]
    p.lat=rec.one('^LAT-.*Lateral').name.split('_')[0]
    p.study=rec.one('^SNOW-').name.split('_')[0]
    p.catalogue=rec.one('.*Steel_Deck_Catalogue').name.split('_Steel')[0].replace('_',' ')
    p.criteria=raw=rec.text(criteria)
    p.report=report=rec.text('^LAT-.*Lateral')
    p.manual=rec.text('.*Steel_Deck_Catalogue')
    p.revision=lookup(re.escape(p.eor)+r' (Rev \w+)',raw)
    p.manual_title=lookup('('+re.escape(p.catalogue)+r' Roof Deck Design Manual)',p.manual)
    p.owner=rec.one('^OBD-.*docx').name.split('_')[0]
    p.transmittal=rec.one(r'^T-.*Transmittal').name.split('_')[0]
    p.pricelist=lookup(r'(CP-[A-Za-z0-9-]+)',rec.one('^Cost_Plan').name)
    flat=plain(raw)
    def val(pattern):return numeric(pattern,flat)
    def lat(pattern):return numeric(pattern,report)
    p.slab,p.openings,p.proxies,p.walls=footprint(rec.raw(current))
    p.mdl=current.name
    p.width=p.slab.right
    p.depth=p.slab.top
    joists=rec.book('^Joist_and_')['Joists']
    dims={tuple(map(float,j[3:5])) for j in joists if re.fullmatch(r'J\d+',str(j[0]))}
    p.leg,p.seat=(min(float(j[k]) for j in joists if re.fullmatch(r'J\d+',str(j[0]))) for k in (6,7))
    p.minleg=numeric(r'steel supports of not less than ([\d.]+) in thickness',p.manual)
    p.minseat=val(r'bear not less than ([\d.]+) in')
    if p.leg<p.minleg or p.seat<p.minseat:raise ValueError('joist detail outside deck manual')
    (p.dy,p.dx),=dims
    p.module=val(r'on sidelap lines in the y direction \(a ([\d.]+) ft')
    p.stack=round(p.dy/p.module)
    p.cover=numeric(r'(\d+) in cover width',p.manual)/12
    if p.stack*p.module!=p.dy or f"{int(p.dx)} ft-0 in span" not in p.manual:
        raise ValueError('irregular diaphragm cells or unsupported span')
    p.pg=numeric(r'Ground snow load, pg ([\d.]+) psf',rec.text('^SNOW-'))
    if p.pg!=val(r'ground snow load pg = ([\d.]+) psf'):raise ValueError('snow discrepancy')
    p.Ce=val(r'exposure factor Ce = ([\d.]+)')
    p.Ct=val(r'thermal factor Ct = ([\d.]+)')
    p.Is=val(r'Snow importance factor Is ([\d.]+)')
    p.pf=.7*p.Ce*p.Ct*p.Is*p.pg
    p.density=min(30,.13*p.pg+14)
    p.live=val(r'unreduced roof live load Lr = ([\d.]+) psf')
    p.dead=val(r'Collateral dead load, total ([\d.]+)')
    p.roof=val(r'Roofing, insulation and cover board ([\d.]+)')
    p.V=val(r'V = ([\d.]+) mph')
    p.h=val(r'mean roof height is h = ([\d.]+) ft')
    p.factors=[val(k+r' ([\d.]+)')for k in ('Kz','Kzt','Kd','Ke')]
    p.qh=.00256*math.prod(p.factors)*p.V**2
    p.internal=val(r'GCpi \+/- ([\d.]+)')
    p.external=[float(c) for c in re.findall(r'(?m)^Zone [^\n]+? (-[\d.]+) -[\d.]+ -[\d.]+\s*$',raw)]
    p.a=max(3,.04*min(p.width,p.depth),min(.1*min(p.width,p.depth),.4*p.h))
    p.uplift=[abs(float(c)) for c in re.findall(r'(?m)^Zone [^\n]+? -[\d.]+ (-[\d.]+) -[\d.]+\s*$',raw)]
    if len(p.uplift)!=4:raise ValueError('check external pressure table')
    if not np.allclose(p.internal-np.asarray(p.external),p.uplift,rtol=0,atol=.00001):
        raise ValueError('net uplift coefficient sign check')
    p.SDS=val(r'SDS ([\d.]+)')
    p.Ie=val(r'Seismic importance factor Ie ([\d.]+)')
    p.R=val(r'braced frames\) R ([\d.]+)')
    p.omega=val(r'Overstrength factor Omega_0 ([\d.]+)')
    p.sw=val(r'effective seismic weight is ([\d.]+) psf')
    p.snowshare=val(r'(\d+) per cent of the flat roof snow load')/100
    p.threshold=val(r'flat roof snow load exceeds (\d+) psf')
    p.mass=p.sw+p.pf*p.snowshare*(p.pf>p.threshold)
    p.fpx=p.SDS*p.Ie*min(.4,max(.2,1/p.R))*p.mass*p.width*p.depth/1000
    p.wind=[lat(r'Along '+d+r' \(normal to the .*? walls\) ([\d.]+)') for d in 'xy']
    p.wfrac=lat(r'Wind Case 2 applies (\d+) per cent')/100
    p.wecc=lat(r'at an eccentricity of ([\d.]+) times')
    p.secc=val(r'at an eccentricity of ([\d.]+) x')
    p.phi=val(r'phi_d = ([\d.]+)')
    p.phit=val(r'phi_t = ([\d.]+)')
    p.deflection=val(r'exceed span / (\d+)')
    p.motion=val(r'exceed ([\d.]+) in\. The computed')
    p.flextest=val(r'exceeds ([\d.]+) times the average')
    p.spacing=val(r'not more than (\d+) in centres')
    p.bound=int(val(r'not less than the 36/(\d+) support'))
    p.lap=int(val(r'not less than (\d+) sidelap connectors'))
    p.maxrec=int(val(r'not more than (\d+) rectangles'))
    p.maxgages=int(val(r'not more than (\d+) deck gages'))
    p.maxpatterns=int(val(r'not more than (\d+) attachment patterns'))
    p.maxzones=int(val(r'not more than (\d+) zones'))
    p.chord=lat(r'governing capacity of the chord line is ([\d.]+) kip')
    p.collector=lat(r'of the collector ([\d.]+) kip')
    axial=[lat(s+r' [\d.]+ ([0-9,]+)') for s in (r'Joist girder',r'Joist \(chord area[^)]+\)')]
    edge=lat(r'Perimeter edge member \([^)]+\) [\d.]+ ([0-9,]+)')
    p.axial=axial+[edge]
    frames=[]
    for ln in report.splitlines():
        m=re.match(r'(BF-\S+) ([XY]) grid [^()]+\([xy] = ([\d.]+) ft\) ([\d.]+) ([\d.]+) .+? ([\d.]+)\s*$',ln)
        if m:
            frames.append(Frame('XY'.index(m[2]),*map(float,m.groups()[2:]),m[1]))
    if set(f.axis for f in frames)!={0,1}:raise ValueError('frame schedule')
    p.grid=Grid(p.width,p.depth,p.dx,p.dy,axial,edge,frames)
    p.lead={int(r[0]):int(r[3]) for r in rec.book('^Deck_Stock')['Availability'] if str(r[0]).isdigit()}
    p.delivery=numeric(r'within (\d+) weeks of release',rec.text('^OBD-.*docx'))
    sources.join(rec,p,index)
    sources.standards(rec,p)
    prices=rec.book('^Cost_Plan')
    p.rates={}
    for row in prices['Rates']:
        name=row[0]
        if not isinstance(row[2],(float,int)):continue
        if 'gage' in name:key=int(lookup(r'(\d+) gage',name))
        elif 'Support' in name:key='support'
        else:key=name.split(',')[1].strip()
        p.rates[key]=float(row[2])
    p.setups={r[0].split()[0]:float(r[2]) for r in prices['Indirects'] if isinstance(r[2],(float,int))}
    p.choices=sorted(options(p),key=lambda c:c.rate)
    return p


def bands(p):
    """Return all triangular bands with origin, outward sign and extent.

    For a face checked from either wind direction, retain each applicable
    triangle until after evaluation. Clipping can change both peak and reach.
    """
    base=p.pf/p.density
    for box in p.proxies+p.walls:
        parapet=box in p.walls
        clear=box.height-base
        if clear<=0 or (not parapet and clear<=2.):continue
        for f,axis,side,v,lo,hi in (
            ('W',0,-1,box.left,box.bottom,box.top),
            ('E',0,1,box.right,box.bottom,box.top),
            ('S',1,-1,box.bottom,box.left,box.right),
            ('N',1,1,box.top,box.left,box.right)):
            width=p.width if not axis else p.depth
            if parapet:
                if not box.name.upper().split('-')[-1].startswith(f):continue
                side=-side
                v={'N':box.bottom,'S':box.top,'E':box.left,'W':box.right}[f]
                fetches=[(width,.75)]
            else:
                fetches=[(v if side<0 else width-v,.75),
                         (box.right-box.left if axis==0 else box.top-box.bottom,1.)]
            name='PARAPET' if parapet else box.name
            for dist,factor in fetches:
                hd=factor*max(0.,.43*max(dist,20)**(1/3)*(p.pg+10)**.25-1.5)
                if hd<=0:continue
                peak=p.density*min(hd,clear)
                w=(4*hd if hd<=clear else min(4*hd**2/clear,8*clear))
                yield name,f,axis,v,side,lo,hi,peak,w


def demands(p):
    """Take the supremum over each 2D cell, avoiding evaluation only at its centroid."""
    shape=(p.grid.ny*p.stack,p.grid.nx)
    y,x=np.indices(shape,dtype=float)
    x*=p.dx
    y*=p.module
    p.x,p.y=x,y
    p.active=np.ones(shape,bool)
    for hole in p.openings:
        p.active&=~((x<hole.right)&(x+p.dx>hole.left)&(y<hole.top)&(y+p.module>hole.bottom))
    p.snow=np.full((3,*shape),p.pf)
    p.drifts={}
    for name,f,axis,origin,sign,lo,hi,peak,reach in bands(p):
        c=2 if name=='PARAPET' else 0 if name.startswith('MEP') else 1
        a,b,da,db=(y,x,p.module,p.dx) if axis else (x,y,p.dx,p.module)
        d=sign*(a-origin)
        inside=(b<hi)&(b+db>lo)&(d+(da if sign>0 else 0)>-1.e-7)
        near=np.maximum(0.,d-(da if sign<0 else 0))
        extra=np.where(inside,np.maximum(0.,peak*(1-near/reach)),0.)
        # Non-overlapping scenario categories, no addition of independent winds.
        j=(0,2,1)[c]
        p.snow[j]=np.maximum(p.snow[j],p.pf+extra)
        if (peak,reach)>p.drifts.get((name,f),(0.,0.))[:2]:
            p.drifts[name,f]=(peak,reach,origin,origin+sign*reach)
    p.livecases=np.concatenate([np.full_like(p.snow[:1],p.live),p.snow])
    p.gravity=p.livecases.max(axis=0)
    # Negative pressures are converted to magnitudes before subtraction of restoring weight.
    xx=np.minimum(x,p.width-x-p.dx)
    yy=np.minimum(y,p.depth-y-p.module)
    corner=(xx<p.a)&(yy<p.a)
    p.vacuum=p.qh*np.select([corner,np.minimum(xx,yy)<p.a,np.minimum(xx,yy)<2*p.a],
                             p.uplift[:3],default=p.uplift[-1])
    surround=np.pad(p.active,1)
    p.edge=p.active&~(surround[:-2,1:-1]&surround[2:,1:-1]&surround[1:-1,:-2]&surround[1:-1,2:])
    p.cases={}
    for axis in (0,1):
        p.cases[f'S0{5+axis}']=[Case('wind',axis,p.wind[axis])]+[
            Case('wind',axis,p.wind[axis],s*p.wecc,p.wfrac) for s in (-1,1)]
        p.cases[f'S0{7+axis}']=[Case('seismic',axis,p.fpx,s*p.secc) for s in (-1,1)]
    p.order=['S05','S06','S07','S08','S10']
    p.rhs=sum((p.cases[k] for k in p.order[:-1]),[])
    return p


def local_ratio(p,c):
    gravity=p.gravity+c.weight+p.dead
    uplift=p.vacuum-.9*(p.roof+c.weight)
    return np.maximum.reduce([gravity/c.strength, p.gravity*c.flex/(p.dx*12/p.deflection),
                              .5*gravity*p.dx/c.bearing, uplift/c.pressure,
                              p.edge*max(p.bound/c.nails,p.lap/c.ns)])


def envelope(p,stiffness,policy='cut'):
    field=series(stiffness,p.stack,policy)
    responses=p.grid.analyse(field,p.rhs)
    rows=[]
    i=0
    for case in p.order[:-1]:
        count=len(p.cases[case])
        subset=responses[i:i+count]
        record={k:max(r[k] for r in subset) for k in ('displacement','travel','chord','collector','stability','residual','imbalance')}
        # Compare each distorted shape with the support movement under that
        # same load. The largest displacement need not give the largest ratio.
        flexible=any(r['displacement']>p.flextest*r['storey'] for r in subset)
        record['class']='FLEXIBLE' if flexible else 'SEMI-RIGID'
        record['q']=np.repeat(np.maximum.reduce([r['q'] for r in subset]),p.stack,axis=0)
        record['case']=case
        record['axis']='XY'[p.cases[case][0].axis]
        rows.append(record)
        i+=count
    rows.append(dict(rows[2],collector=rows[2]['collector']*p.omega,case=p.order[-1]))
    return rows


def summary(p,indices,policy='cut'):
    specs=set(map(int,indices[p.active]))
    stiffness=np.zeros(p.active.shape)
    cap=np.full_like(stiffness,np.inf)
    checks=[]
    for i in specs:
        m=indices==i
        opt=p.choices[i]
        stiffness[m]=opt.G
        cap[m]=opt.shear
        checks.append(float(local_ratio(p,opt)[m].max()))
    if np.any((indices>=0)!=p.active):raise ValueError('incomplete or extraneous roof')
    rows=envelope(p,stiffness,policy)
    ratios=dict(local=max(checks),shear=float(max(np.max(r['q']/cap) for r in rows)),
                movement=max(r['displacement']/p.motion for r in rows),
                chord=max(r['chord']/p.chord for r in rows),
                collector=max(r['collector']/p.collector for r in rows),
                stability=max(r['stability']/.02 for r in rows))
    return rows,ratios


def pricing(p,layout,rectangles):
    price=sum(p.choices[i].rate*(r-l)*(t-b)*p.dx*p.module for i,l,b,r,t in rectangles)
    distinct={i for i,*rest in rectangles}
    gauges={p.choices[i].gage for i in distinct}
    patterns={p.choices[i].config for i in distinct}
    if (len(rectangles)>p.maxrec or len(gauges)>p.maxgages or
        len(patterns)>p.maxpatterns or len(distinct)>p.maxzones):
        return math.inf
    return (price+len(distinct)*p.setups['Zone']+len(rectangles)*p.setups['Rectangle']+
            len(gauges)*p.setups['Gage']+len(patterns)*p.setups['Pattern'])


def collector_strips(p,indices):
    """Propose de-stiffening strips between the controlling frame bays.

    Filter by sign of the physical adjoint, then use full redistribution to
    evaluate a candidate. The linear prediction is never a capacity check.
    """
    from lattice import member_adjoint,pullback
    field=np.where(p.active,np.array([c.G for c in p.choices])[indices],0)
    panels=series(field,p.stack)
    for d,scen in enumerate(('S07','S08')):
        action,derivative=member_adjoint(p.grid,panels,p.cases[scen])[0]
        if action*(p.omega if d==0 else 1)<.84*p.collector:continue
        pixel=pullback(field,derivative,p.stack)
        for wall in sorted({f.wall for f,_ in p.grid.frames if f.axis==d}):
            frames=sorted((f for f,_ in p.grid.frames if f.axis==d and f.wall==wall),key=lambda f:f.start)
            for a,b in zip(frames,frames[1:]):
                if a.end>=b.start:continue
                for factor in [1,2,.6,1.5]:
                    x,y=(p.x,p.y) if d==0 else (p.y,p.x)
                    width=p.module if d==0 else p.dx
                    dist=abs(y+width/2-wall)
                    stripe=(x>=a.end)&(x<b.start)&(dist<p.dy*factor)&p.active
                    if pixel[stripe].sum()>0:yield stripe


def robust(p,layout):
    """Check all modeled scenarios and a second assumption for cut panels."""
    rows,r=summary(p,layout)
    _,net=summary(p,layout,'net')
    limits={k:max(v,net[k]) for k,v in r.items()}
    return rows,limits


def rank_design(limits,cost):
    violation=sum(max(v-1.0000001,0) for v in limits.values())
    margin=max(v for k,v in limits.items() if k!='local')
    return (violation>0,round(violation,6),cost*(1+max(margin-.95,0)),cost)


def optimise(p,budget=180,prune=.01):
    """Local load envelopes, physically directed strips and cost-driven rectangle exchange."""
    from tiling import sections,runs,largest
    import zoning
    import stock_cover
    feasible=np.array([local_ratio(p,c)<=1+1e-10 for c in p.choices])
    feasible[:,~p.active]=False
    ids=np.flatnonzero(feasible[:,p.active].all(axis=1))
    if not np.array_equal(feasible.any(axis=0),p.active):raise ValueError('no local stock option for a cell')
    if any(not (0<=v<math.inf) for v in p.setups.values()):raise ValueError('setup costs')
    trials=[]
    seen={}
    best=None
    def check(field,stage,proposal=None):
        nonlocal best
        if len(trials)>=budget:return
        signature=field.tobytes()
        if signature in seen and proposal is None:return
        if len(np.unique(field[p.active]))>min(p.maxzones,p.maxpatterns*p.maxgages):return
        rect=min(runs(field),runs(field,True),key=len)
        if proposal is not None and len(proposal)<len(rect):rect=proposal
        if len(rect)>p.maxrec+3:return
        if len(rect)>p.maxrec:rect=sections(field)
        cost=pricing(p,field,rect)
        if not math.isfinite(cost) or cost>=seen.get(signature,math.inf):return
        seen[signature]=cost
        if best and not best[0][0] and stage=='patch' and cost>best[1]*(1+prune):return
        rows,limits=robust(p,field)
        key=rank_design(limits,cost)
        trials.append(dict(stage=stage,cost=round(cost,2),**limits))
        if best is None or key<best[0]:
            best=(key,cost,field.copy(),rect,rows,limits)
    ids=sorted(ids,key=lambda i:-p.choices[i].G)
    for i in ids:
        check(np.where(p.active,i,-1),'uniform')
        if len(trials)>=budget:break
    if len(trials)<budget:
        field,rect=stock_cover.material_first(feasible,[v.rate for v in p.choices])
        check(field,'material first',rect)
        stock=stock_cover.cover(p,feasible)
        if stock is not None:check(stock[0],'shared setups',stock[1])
    if len(trials)<budget:
        for field,rect in zoning.propose(p,feasible,min(16,max(3,budget//9))):
            check(field,'partition',rect)
            if len(trials)>=budget:break
    for i in ids:
        if len(trials)>=budget:break
        full=np.where(p.active,i,-1)
        for region in collector_strips(p,full):
            valid=np.flatnonzero(feasible[:,region].all(axis=1))
            for j in sorted(valid,key=lambda j:-p.choices[j].G):
                if p.choices[j].G<p.choices[i].G:
                    check(np.where(region,j,full),'adjoint')
    if not best:raise ValueError('roof cannot be partitioned within the limit')
    for epoch in range(5):
        _,_,field,rect,rows,oldlimits=best
        rate=np.array([c.rate for c in p.choices])[field]
        shear=np.maximum.reduce([r['q'] for r in rows])
        patches=[]
        for i,c in enumerate(p.choices):
            eligible=feasible[i]&(rate>c.rate)&(shear<=c.shear*.995)
            if eligible.sum()<8:continue
            for n,l,b,r,t in largest(eligible,6):
                if n<12:continue
                saving=(rate[b:t,l:r]-c.rate).sum()*p.dx*p.module
                patches.append((float(saving),int(i),l,b,r,t))
            for old,l,b,r,t in rect:
                if eligible[b:t,l:r].all():
                    patches.append(((p.choices[old].rate-c.rate)*(r-l)*(t-b)*p.dx*p.module,i,l,b,r,t))
        for _,i,l,b,r,t in sorted(patches,reverse=True):
            trial=field.copy()
            trial[b:t,l:r]=i
            check(trial,'patch')
            if len(trials)>=budget:break
        if field is best[2] or len(trials)>=budget:break
    _,_,field,rect,rows,limits=best
    rect=min(rect,sections(field),key=len)
    direct=pricing(p,field,rect)
    packing=zoning.packing(feasible)
    lower=(np.where(feasible,np.array([c.rate for c in p.choices])[:,None,None],np.inf)
           .min(axis=0)[p.active].sum()*p.dx*p.module+sum(p.setups[k] for k in ('Gage','Pattern','Zone'))
           +len(packing)*p.setups['Rectangle'])
    if lower>direct+1.e-6 or len(packing)>len(rect):raise ValueError('inconsistent rectangle lower bound')
    return dict(indices=field,rect=rect,rows=rows,limits=limits,cost=round(direct,2),
                bound=round(float(lower),2),packing=packing,trials=trials)
