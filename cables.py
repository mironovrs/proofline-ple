"""Cable selection for radial installations with coupled Neher–McGrath heat transfer.

A column represents an entire thermal group (bank, tray or independent raceway).
The master prices all circuits together, including path budgets and order breaks.
Only supports the stated heat equations and record conventions, not generic NEC design.
"""
import csv
from dataclasses import dataclass
from itertools import product, combinations
import math
import re
from types import SimpleNamespace
import numpy as np
from recordset import plain, lookup, numeric, dxf

# Copper EGC mapping by the next standard maximum OCPD. NFPA 70, Table 250.122.
COPPER=((20,'12'),(60,'10'),(100,'8'),(200,'6'),(300,'4'),(400,'3'),(500,'2'),
        (600,'1'),(800,'1/0'),(1000,'2/0'),(1200,'3/0'),(1600,'4/0'))
INCH=.0254
TAU=math.tau


def word_count(x):
    counts='zero one two three four five six seven eight nine ten'.split()
    return int(x) if x.isdigit() else counts.index(x.lower())


@dataclass(frozen=True)
class Wire:
    size:str
    metal:str
    area:float
    od:float
    r:float
    pvc:float
    steel:float
    table:tuple
    reference:float
    costs:tuple
    termination:tuple
    hot:float


def products(rec):
    text=rec.text(r'wire_engineering')
    rows=rec.text(r'wire_price').splitlines()
    csv_rows=list(csv.reader(x for x in rows if x.strip() and not x.lstrip('" ').startswith('#')))
    prices={row[0]:list(map(float,row[1:])) for row in csv_rows[1:]}
    ref=lookup(r'4\.4 Reference raceway(.+?)4\.5 Ambient',plain(text))
    reference={k:float(v) for k,v in re.findall(r'(\d+(?:/0| kcmil)?) (\d+(?:\.\d+)?)\b',ref)}
    ids={}
    for line in text.split('4.6.1 Rigid steel')[-1].split('4.7 Construction')[0].splitlines():
        if re.fullmatch(r'[\d. ]+',line.strip()):
            parts=list(map(float,line.split()))
            for i in range(0,len(parts),3):
                size,inside,section=parts[i:i+3]
                if abs(math.pi*inside**2/4-section)>.01:raise ValueError('conduit area')
                ids[size]=inside
    conduit={numeric(r'([\d.]+) inch',r[0]):tuple(r[2:4]) for r in rec.book('unit_price')['Unit prices'][1:]
             if 'rigid steel' in r[0].lower()}
    catalog={}
    sections=re.split(r'4\.3 Aluminium',text)
    for metal,offset,coefficient,part in zip(('CU','AL'),(1,4),(
            numeric(r'a = (0\.\d+)',text),numeric(r'and (0\.\d+) per kelvin for aluminium',text)),sections,strict=True):
        for line in part.splitlines():
            m=re.fullmatch(r'(\d+(?:/0| kcmil)?) (\d+)( [\d.]+){10}',line.strip())
            if not m:continue
            size=m[1]
            area,od,r,xp,xs,*table=map(float,line[len(size):].split())
            price=prices[size]
            if abs(area-price[0])>max(5,.002*area):raise ValueError('price key')
            rh=r*(1+coefficient*(90-20))/(1+coefficient*(75-20))/(1000*12*INCH)
            catalog[metal,size]=Wire(size,metal,area,od,r,xp,xs,tuple(table),reference[size],
                                      tuple(price[offset:offset+2]),tuple(price[-3:-1]),rh)
    if len(catalog)!=2*len(prices) or not set(conduit)<=ids.keys():raise ValueError('catalog')
    return catalog,conduit,ids


def bank_sections(doc,rho):
    result={}
    parts=re.split(r'SECTION - DUCT BANK (DB-\d+)',plain(doc))
    for name,text in zip(parts[1::2],parts[2::2],strict=True):
        width=numeric(r'ENCASEMENT ([\d.]+) IN WIDE',text)
        height=numeric(r'WIDE x ([\d.]+) IN DEEP',text)
        cover=numeric(r'TOP OF ENCASEMENT ([\d.]+)',text)
        inside=numeric(r'([\d.]+) IN INSIDE',text)
        outside=numeric(r'([\d.]+) IN OUTSIDE',text)
        slots=re.findall(r'(\w+) X ([\d.]+) DEPTH ([\d.]+) AVAILABLE',text)
        xy=np.array([(float(x),float(y)) for s,x,y in slots])
        names=tuple(s for s,x,y in slots)
        if cover<24 or inside>=outside or len(set(names))!=len(names):raise ValueError('bank')
        dx=xy[:,0,None]-xy[:,0]
        depth=xy[:,1]
        r=np.hypot(dx,depth[:,None]-depth)
        image=np.hypot(dx,depth[:,None]+depth)
        np.fill_diagonal(r,1.)
        np.fill_diagonal(image,1.)
        influence=np.log(image/r)*rho/TAU
        result[name]=SimpleNamespace(name=name,slots=names,xy=xy,influence=influence,
            cover=cover,L=cover+height/2,db=math.sqrt(4*width*height/math.pi),inside=inside,outside=outside)
    return result


def parameters(rec):
    p=SimpleNamespace()
    p.catalog,p.conduit,p.ids=products(rec)
    p.standard_key=rec.one(r'EDS.*rev\d+').name
    s=p.standard=plain(rec.text(p.standard_key))
    p.edition=lookup(r'EDS-\d+ Rev \d+',s,0)
    criteria=p.ufc=plain(rec.text('UFC_3-501-01'))
    interior=plain(rec.text('UFC_3-520-01'))
    geo=plain(rec.text('GEO-'))
    site=plain(rec.text('G-001'))
    p.codes={'adopted_by':lookup(r'(UFC \d-\d+-\d+ DOD BUILDING CODE)',site),
             'nfpa70_edition':int(numeric(r'\(NEC\), (\d{4})',site)),
             'ibc_edition':int(numeric(r'\(IBC\), (\d{4})',site)),
             'precedence':'The most restrictive applicable requirement governs.'}
    p.project=lookup(r'PROJECT (\S+)',site)
    p.origin=lookup(r'GOVERNMENT OWNERSHIP AT ([\w-]+ SECONDARY LUGS)',plain(rec.text('E-601')))
    if p.origin.split()[0] not in rec.text('WRPU') or 'MOST RESTRICTIVE' not in site:
        raise ValueError('ownership or code conflict')
    p.rho=numeric(r'stable with moisture content and is ([\d.]+) K',geo)
    p.native=numeric(r'NATIVE soil is ([\d.]+)',geo)
    p.enc=numeric(r'encasement concrete.*?resistivity of ([\d.]+) K',geo)
    p.banks=bank_sections(rec.text('E-619'),p.rho)
    climate=list(csv.DictReader(rec.text('NOAA_').lstrip('\ufeff').splitlines()))
    if len(climate)<365:raise ValueError('incomplete year')
    p.dry=math.ceil((max(float(r['DLY-TMAX-NORMAL']) for r in climate)-32)/1.8)
    p.earth=(np.mean([float(r['DLY-TAVG-NORMAL']) for r in climate])-32)/1.8+numeric(r'site documents, plus (\d+) K',s)
    p.roof=p.dry+numeric(r'on the roof, add (\d+) K',s)
    p.plenum=numeric(r'ceiling cavity and return plenum, levels .*? (\d+) branch',rec.text('M-501'))
    p.hot=numeric(r'fire pump room \d+ (\d+) every',rec.text('M-501'))
    p.sun=numeric(r'\bS = (\d+) W/m',s)
    p.alpha=numeric(r'alpha_s = ([\d.]+)',s)
    p.film=numeric(r'\bh = ([\d.]+) W/',s)
    p.kt=numeric(r'k_t = 1 \+ ([\d.]+)',s)
    p.rhoi=numeric(r'rho_i = ([\d.]+)',s)
    p.rhop=numeric(r'rho_pvc = ([\d.]+)',s)
    p.air=numeric(r'air space ([\d.]+) K',s)
    p.lf=numeric(r'load factor of (\d+) percent',s)/100
    p.allow=numeric(r'allowance of ([\d.]+) feet',s)
    p.max_size=word_count(lookup(r'more than (\w+) distinct phase',s))
    p.max_sets=word_count(lookup(r'more than (\w+) parallel sets',s))
    p.factor=numeric(r'not less than (\d+) percent of the continuous',s)/100
    p.starter=numeric(r'line terminals fall not more than (\d+) percent',s)
    p.running=numeric(r'not more than (\d+) percent below it',s)
    p.min_al=lookup(r'aluminum conductors of equivalent .*?for #(\d+) AWG',interior)
    p.spare=numeric(r'empty space and (\d+)% spare capacity',interior)
    p.feeder=numeric(r'feeders and service conductors must be limited to (\d+)%',criteria)
    p.branch=numeric(r'and branch circuits must be limited to (\d+)%',criteria)
    p.total=numeric(r'with no greater than (\d+)% total',criteria)
    p.loss=numeric(r'plus (\d+)% transformer loss',criteria)/100
    p.receptacle=numeric(r'must use (\d+)% of the circuit.s capacity',criteria)/100
    p.tray=numeric(r'([\d.]+) inch usable width',rec.text('26_05_33'))
    p.fill=numeric(r'Conduit fill: not more than (\d+) percent',s)/100
    p.use=numeric(r'(\d+) percent of the usable tray width',s)/100
    price=rec.text('wire_price')
    p.break_ft=numeric(r'reaches ([\d,]+) feet',price)
    p.discount=numeric(r'deduct (\d+) percent',price)/100
    return p


@dataclass(frozen=True)
class Circuit:
    id:str
    label:str
    start:str
    end:str
    kind:str
    volts:float
    phases:int
    ocpd:float
    actual:float
    pf:float
    install:str
    sheet:str
    continuous:str
    mode:str
    length:int
    plan:float
    rise:float
    current:float
    vd:float
    lra:float
    ccc:int
    bank:str
    ambient:float
    cap:int
    largest:float
    sets:int


def read(rec):
    p=parameters(rec)
    equipment=rec.book('equipment_schedule')['Equipment'][1:]
    p.equipment={q[0]:q for q in equipment}
    motors=rec.book('motor_schedule')['Motors and packaged equipment'][1:]
    lra={r[1]:r[5] for r in motors}
    rows=rec.book('connected_load')['Connected loads'][1:]
    rises=dict(re.findall(r"([\w-]+) RISE ([\d.]+)'",plain(rec.text('E-618'))))
    plans={}
    for sheet in sorted(set(row[11] for row in rows)):
        doc=dxf(rec.raw(sheet))
        for ent in doc.modelspace().query('LWPOLYLINE'):
            layer=ent.dxf.layer
            if layer.startswith('E-RTE-'):
                xy=ent.get_points('xy')
                plans[sheet,layer[6:]]=plans.get((sheet,layer[6:]),0)+sum(
                    math.dist(a,b) for a,b in zip(xy,xy[1:]))
    p.lines={}
    for row in rows:
        key,desc,a,b,kind,v,ph,oc,load,pf,install,sheet,cont=row
        eq=[p.equipment[k] for k in (a,b)]
        largest=min(p.catalog['CU',str(r[5])].area for r in eq)
        sets=min(p.max_sets,*(r[6] for r in eq))
        cap=min(60 if oc<=100 else 75,*(r[4] for r in eq))
        elevated=any(re.search(r'motor control cent|fire pump',r[1],re.I) for r in eq)
        rise=float(rises[key])
        plan=plans[sheet,key]
        length=math.ceil(plan+rise+2*p.allow-1e-8)
        service=kind.lower().startswith('service')
        xfmr='transformer' in kind.lower()
        base=kind.lower()=='feeder'
        fire='fire pump' in kind.lower()
        if service:
            current=eq[1][2]
            vd=oc
        elif base:
            current=max(oc,(p.factor if cont=='yes' else 1)*load)
            vd=oc
        else:
            current=oc if 'branch circuit' in kind.lower() else p.factor*load
            vd=(p.receptacle*oc if 'receptacle' in kind.lower() else
                load*(1+p.loss) if 'primary' in kind.lower() and xfmr else load)
        mode='feeder' if base or xfmr or service else 'pump' if fire else 'branch'
        bank=next((k for k in p.banks if k in install),'')
        ambient=p.earth if bank else p.roof if 'tray' in install else p.hot if elevated else p.plenum
        p.lines[key]=Circuit(*row,mode,length,plan,rise,current,vd,lra[key] if fire else 0,
            3 if ph==3 else 2,bank,ambient,cap,largest,sets)
    parents={c.end:c.id for c in p.lines.values()}
    p.paths={}
    for c in p.lines.values():
        path=[c.id]
        while p.lines[path[0]].start in parents:
            k=parents[p.lines[path[0]].start]
            if k in path:raise ValueError('cyclic source')
            path.insert(0,k)
        if p.lines[path[0]].start!=p.origin.split()[0]:raise ValueError('disconnected')
        p.paths[c.id]=path
    return p


def tray(c):
    return 'tray' in c.install.lower()


def limit(c,w):
    return w.table[(3 if tray(c) else 0)+(c.cap==75)]


def heat(p,c,w,ntray=0,rise=0):
    """Return conductor thermal ampacity, excluding the lug limit. Rise may be an array."""
    if c.bank:
        b=p.banks[c.bank]
        # Dc is the equal-area diameter in inches. All other lengths cancel in log ratios.
        dc=math.sqrt(w.area)/1000
        ri=p.rhoi*math.log(w.od/dc)/TAU
        rd=p.rhop*math.log(b.outside/b.inside)/TAU+p.air
        re=p.rho*math.log(4*b.L/b.outside)/TAU
        rb=(p.enc-p.rho)*math.log(4*b.L/b.db)/TAU
        return np.sqrt(np.maximum(90-c.ambient-rise,0)/(c.ccc*w.hot*(ri+rd+re+rb)))
    if tray(c):
        diameter=w.od*INCH
        rth=1/(math.pi*diameter*p.film)
        solar=p.alpha*p.sun*diameter*rth
        return math.sqrt(max(0,90-c.ambient-solar)/(w.hot*rth*(1+p.kt*(ntray-3))))
    return w.table[2]*math.sqrt((90-c.ambient)/(90-30))*min(1,math.sqrt(3/c.ccc))


def allowable(p,c,w,sets,ntray=0,rise=0):
    return min(limit(c,w),heat(p,c,w,ntray,rise))*sets>=c.current-1.e-7


def voltage(c,w,sets):
    k=math.sqrt(3.) if c.phases==3 else 2.
    x=w.pvc if c.bank or tray(c) else w.steel
    drop=k*c.vd*c.length/1000*(w.r*c.pf+x*math.sqrt(1-c.pf**2))/sets
    return x,drop,drop*100/c.volts


@dataclass(frozen=True)
class Option:
    line:Circuit
    phase:Wire
    ground:Wire
    smallest:Wire
    sets:int
    race:float
    slots:tuple
    rise:float
    amp:float
    thermal:float
    ntray:int
    x:float
    v:float
    pct:float
    cables:tuple
    lugs:tuple
    conduit:tuple
    length:int
    width:float

    def price(self,discount):
        return (1-discount)*sum(self.cables)+sum(self.lugs)+sum(self.conduit)


def sizes(p,c,metal,sets,ntray=0,rise=0):
    return [w for w in p.catalog.values() if w.metal==metal and w.area<=c.largest
            and (metal=='CU' or w.area>=p.catalog['CU',p.min_al].area)
            and (sets==1 or w.area>=p.catalog['CU','1/0'].area)
            and allowable(p,c,w,sets,ntray,rise)]


def fitting(p,c,w,eg):
    def ok(inside):
        return ((c.ccc*w.od**2+eg.od**2)<=p.fill*inside**2 and
                (c.ccc!=2 or not (2.8<inside/w.od<3.2)))
    if c.bank:return 0 if ok(p.banks[c.bank].inside) else None
    if tray(c):return 0
    return next((r for r in sorted(p.conduit) if r>=w.reference and ok(p.ids[r])),None)


def egc(p,c,w,smallest):
    minsize=next(k for amps,k in COPPER if c.ocpd<=amps)
    area=p.catalog['CU',minsize].area*(w.area/smallest.area)
    return next((v for v in p.catalog.values() if v.metal=='CU' and v.area>=area-1e-6),None)


def option(p,c,w,sets,smallest,ntray=0,rise=0,slots=()):
    eg=egc(p,c,w,smallest)
    if not eg:return
    race=fitting(p,c,w,eg)
    if race is None:return
    thermal=float(heat(p,c,w,ntray,rise))
    amp=min(limit(c,w),thermal)
    x,v,pct=voltage(c,w,sets)
    if pct>dict(feeder=p.feeder,pump=p.running,branch=p.branch)[c.mode]+1e-7:return
    run=sets*c.length
    cables=tuple((a*c.ccc+b)*run for a,b in zip(w.costs,eg.costs))
    lugs=tuple(a*2*sets for a in w.termination)
    conduit=tuple(a*run for a in p.conduit.get(race,(0,0)))
    width=(w.od*c.ccc+eg.od)*sets if tray(c) else 0
    return Option(c,w,eg,smallest,sets,race,slots,rise,amp,thermal,ntray,x,v,pct,cables,lugs,conduit,
                  run*(c.ccc+1),width)


def independent(p,c,n=0):
    for sets in range(1,c.sets+1):
        for metal in ('CU','AL'):
            choices=sizes(p,c,metal,sets,n)
            for w in choices:
                o=option(p,c,w,sets,choices[0],n)
                if o:yield (o,)


def partitions(pool,counts):
    if not counts:
        yield ()
        return
    for group in combinations(pool,counts[0]):
        remain=tuple(i for i in pool if i not in group)
        for rest in partitions(remain,counts[1:]):
            yield (group,)+rest


def thermal_headroom(p,o):
    """Scale neighbouring operating currents together. Own required ampacity stays fixed.

    Heat from other ducts is quadratic in the scale. Even with many neighbours,
    its worst case in a box of nonnegative currents occurs at all upper endpoints.
    """
    c,w=o.line,o.phase
    if not c.bank or not o.rise:return math.inf
    if limit(c,w)*o.sets<c.current-1e-7:return 0.
    budget=90.-c.ambient
    self_heat=(budget-o.rise)*(c.current/o.sets/o.thermal)**2
    return math.sqrt(max(0.,(budget-self_heat)/o.rise))


def thermal_columns(p,bank,lines,neighbor_factor=1.):
    """Enumerate disjoint assignments, eliminating equivalent permutations within a set."""
    options=[]
    for counts in product(*(range(1,c.sets+1) for c in lines)):
        if sum(counts)>len(bank.slots):continue
        ranges=[]
        for c,n in zip(lines,counts):
            ranges.append([w for metal in ('CU','AL') for w in sizes(p,c,metal,n)
                           if voltage(c,w,n)[-1]<=p.feeder])
        if not all(ranges):continue
        nways=math.factorial(len(bank.slots))//math.factorial(len(bank.slots)-sum(counts))
        for n in counts:nways//=math.factorial(n)
        if nways>150000:raise ValueError('unsupported group size')
        assignments=list(partitions(tuple(range(len(bank.slots))),counts))
        index=np.array([sum(q,()) for q in assignments])
        # Each row represents one assignment; include the mirror of every other active duct.
        influence=bank.influence[index[:,:,None],index[:,None,:]]
        groups=np.repeat(np.eye(len(counts)),counts,axis=0)
        coupled=influence@groups
        at=np.cumsum([0]+list(counts))
        for choices in product(*ranges):
            power=[p.lf*c.ccc*(c.actual/n)**2*w.hot for c,n,w in zip(lines,counts,choices)]
            rises=coupled@power
            worst=np.maximum.reduceat(rises,at[:-1],axis=1)
            util=np.column_stack([n*heat(p,c,w,rise=worst[:,i]*neighbor_factor**2)/c.current
                                  for i,(c,n,w) in enumerate(zip(lines,counts,choices))])
            margins=util.min(axis=1)
            if np.max(margins)<1-1.e-9:continue
            # Reconsider the minimum admissible size at this assignment. A different
            # assignment can change the grounding allowance, hence its price.
            base_indices=[]
            for i,(c,n,w) in enumerate(zip(lines,counts,choices)):
                base=sizes(p,c,w.metal,n)
                base_indices.append(np.argmax(np.array(
                    [heat(p,c,t,rise=worst[:,i])*n>=c.current-1.e-7 for t in base]),axis=0))
            types=np.ravel_multi_index(tuple(base_indices),(len(p.catalog),)*len(lines))
            for key in np.unique(types[margins>=1-1.e-9]):
                loc=np.argmax(np.where(types==key,margins,-1))
                column=[]
                for i,(c,n,w) in enumerate(zip(lines,counts,choices)):
                    ids=tuple(bank.slots[j] for j in assignments[loc][i])
                    rise=float(worst[loc,i])
                    base=sizes(p,c,w.metal,n,rise=rise)
                    if base:
                        item=option(p,c,w,n,base[0],rise=rise,slots=ids)
                        if item:column.append(item)
                if len(column)==len(lines):options.append(tuple(column))
    return options


def groups(p,neighbor_factor=1.):
    if not math.isfinite(neighbor_factor) or neighbor_factor<1:raise ValueError('invalid neighbour stress')
    choices={}
    for name,b in p.banks.items():
        lines=[c for c in p.lines.values() if c.bank==name]
        if lines:choices[name]=thermal_columns(p,b,lines,neighbor_factor)
    for c in p.lines.values():
        if not (c.bank or tray(c)):
            choices[c.id]=list(independent(p,c))
    if not all(choices.values()):
        raise ValueError('no admissible cable for '+','.join(k for k,v in choices.items() if not v))
    return choices


def width_groups(p):
    lines=[c for c in p.lines.values() if tray(c)]
    counts=sorted({sum(ns) for ns in product(*[range(c.ccc,c.ccc*c.sets+1,c.ccc) for c in lines])})
    for n in counts:
        choices={c.id:list(independent(p,c,n)) for c in lines}
        if all(choices.values()):yield n,choices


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
    else:add(conductor,hi=p.break_ft-1)
    cost=np.pad(vector(lambda o:o.price(discount)),(0,len(large)))
    res=milp(cost,integrality=np.ones(count),bounds=Bounds(0,1),
             constraints=LinearConstraint(csc_matrix(np.array(rows,dtype=float)),lb,ub),
             options={'time_limit':30,'mip_rel_gap':1e-8})
    if res.x is None:return
    plan={o.line.id:o for i,col in enumerate(columns) if res.x[i]>.5 for o in col}
    if set(plan)!=set(p.lines):raise ValueError('incomplete choice')
    return SimpleNamespace(plan=plan,ntray=ntray,cost=float(res.fun),discount=discount,
                           bound=float(res.mip_dual_bound),status=res.status,columns=m)


def solve(p,reserve=0,neighbor_factor=1.):
    common=groups(p,neighbor_factor)
    frontier=[]
    for n,add in width_groups(p):
        for d in (0,p.discount):
            solution=master(p,{**common,**add},n,d,reserve)
            if solution:frontier.append(solution)
    if not frontier:raise ValueError('no complete cable portfolio')
    sol=min(frontier,key=lambda s:s.cost)
    if min(thermal_headroom(p,o) for o in sol.plan.values())<neighbor_factor-1.e-6:
        raise ValueError('thermal headroom disagreement')
    sol.scenarios=[(s.ntray,s.discount,s.cost,s.bound,s.status) for s in frontier]
    sol.cumulative={k:sum(sol.plan[r].pct for r in path) for k,path in p.paths.items()}
    return sol
