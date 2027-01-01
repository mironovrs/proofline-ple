"""Build a membrane audit from issued wind coefficients, IFC openings and a framing plan."""
from dataclasses import dataclass
from types import SimpleNamespace
import csv
import math
import re
import collections
import copy
import numpy as np
import refinement
import wall_criteria
from shapely import contains_xy,Polygon
import recordset as rs
from recordset import plain,numeric,number,lookup
from membrane import Mesh,Line,rotation_force


@dataclass
class Panel:
    name:str
    side:str
    a:float
    b:float
    top:float
    thickness:float
    holes:list

    @property
    def length(self):return self.b-self.a


@dataclass
class Pier:
    panel:Panel
    a:float
    b:float
    k:float
    name:str


def legs(panel,height,min_width,ec,ratio,shear=1.2):
    """Split at ALL horizontal opening intervals. Do not retain narrow strips as hidden springs."""
    holes=sorted(panel.holes)
    left=panel.a
    for i,(start,end) in enumerate(holes+[(panel.b,panel.b)]):
        if not panel.a-1e-5<=start<=end<=panel.b+1e-5:raise ValueError('panel opening extends beyond ends')
        width=start-left
        if width+1.e-6>=min_width:
            L=12*width
            h=12*height
            area=L*panel.thickness
            I=area*L**2/12
            k=1/(h**3/(3*ec*I)+shear*h/(ratio*ec*area))
            yield Pier(panel,left,start,k,panel.name+'-'+str(i+1))
        left=max(left,end)


def reference(spec):
    """Execute the rectangular example supplied with a design method, at its own load level."""
    spec=plain(spec.split('9.8 Verification example')[-1])
    width=numeric(r'diaphragm ([\d.]+) ft',spec)
    depth=numeric(r'by ([\d.]+) ft',spec)
    step=numeric(r'mesh H = ([\d.]+)',spec)
    g=numeric(r"G' = ([\d.]+) kip/in",spec)
    ex=numeric(r'EAx = ([\d.,]+) ',spec)
    ey=numeric(r'EAy = ([\d.,]+) ',spec)
    area=numeric(r'of A = ([\d.]+) in',spec)
    k=numeric(r'of k = ([\d.]+) kip/in',spec)
    stations=[list(map(float,re.findall(r'[\d.]+',q))) for q in (
        lookup('line at x = (.+?) ft resisting',spec),lookup('line at y = (.+?) ft resisting',spec))]
    load=list(map(float,re.findall(r'([\d.]+) kip/ft on the y',spec)))
    bars={s:Line(*edge) for s,edge in zip('SNWE',[((0,0),(width,0)),((0,depth),(width,depth)),
                                              ((0,0),(0,depth)),((width,0),(width,depth))])}
    m=Mesh(width,depth,step,lambda x,y:np.zeros(len(x)))
    springs=[]
    for s,l in bars.items():
        for station in stations[l.axis]:
            springs.append((s,l.axis,k,m.locate([station,l.cross][::1-2*l.axis])))
    P=np.zeros((m.n,1))
    m.edge_load(bars['S'],P,load[0])
    m.edge_load(bars['N'],P,-load[1])
    steel=numeric('Es = ([0-9,]+) ksi',spec) if 'Es =' in spec else 29000.
    m.prepare(ex,ey,bars,springs)
    z=m.solve([12*g],[area*steel]*4,P,verify=True)
    ref=dict()
    def check(label,pat,actual):
        published=lookup(pat,spec)
        precision=len(published.partition('.')[2])
        ref[label]=(float(actual),number(published))
        if abs(actual-number(published))>.50001*10**(-precision):raise ValueError('reference mismatch: '+label)
    check('Elements',r'elements / nodes (\d+)',len(m.zone))
    check('Nodes',r'elements / nodes \d+ / (\d+)',len(m.pts))
    check('Resultant, kip',r'applied resultant, Y ([\d.]+)',P.sum())
    check('Left reaction, kip',r'reaction, x = 0 line ([\d.]+)',z.restoring[m.index=='W'].sum())
    check('Right reaction, kip',r'reaction, x = [1-9]\d* line ([\d.]+)',z.restoring[m.index=='E'].sum())
    check('Unit shear, plf',r'largest unit shear ([\d.]+)',abs(z.stress).max()*1000)
    check('Chord force, kip',r'largest chord bar force ([\d.]+)',abs(z.axial).max())
    check('Absolute Y travel, in',r'largest displacement, Y ([\d.]+)',abs(z.u[1::2]).max()*12)
    return ref


def geometry(rec,p):
    import ifcopenshell as ifc
    import ifcopenshell.util.element as element
    import ifcopenshell.util.unit as unit
    from extrusions import from_product
    f=ifc.file.from_string(rec.text('federated.*ifc'))
    scale=unit.calculate_unit_scale(f)/.3048
    book=rec.book('PC-S01')
    old={r[0]:r for r in book['PanelSchedule'][1:]}
    ft=lambda v:round(v/304.8,6)
    panels={}
    geometry={}
    holes={}
    for w in f.by_type('IfcWall'):
        d=element.get_psets(w)['Pset_PrecastPanel']
        if w.Name!=d['PanelMark']:raise ValueError('panel mark discrepancy')
        geometry[w.Name]=from_product(w,scale)
        panel=Panel(w.Name,d['WallLine'],ft(d['StartStationMm']),ft(d['EndStationMm']),
                    ft(d['TopElevationMm']),round(d['ThicknessMm']/25.4,6),[])
        for rel in w.HasOpenings:
            t=element.get_psets(rel.RelatedOpeningElement)['Pset_OpeningCommon']
            panel.holes.append((ft(t['StartStationMm']),ft(t['EndStationMm'])))
            holes[w.Name,len(panel.holes)-1]=(from_product(rel.RelatedOpeningElement,scale),
                                             ft(t['SillElevationMm']),ft(t['HeadElevationMm']))
        if w.Name in panels:raise ValueError('panel mark not unique')
        panels[w.Name]=panel
    if sum(len(w.holes) for w in panels.values())!=len(f.by_type('IfcOpeningElement')):
        raise ValueError('unassigned openings')
    p.added=[w.name for w in panels.values() if w.holes and old[w.name][7]=='none']
    p.changed=[w.name for w in panels.values() if abs(float(old[w.name][6])-w.top)>.05]
    p.panels=panels
    p.h=numeric(r'Top of deck bearing is ([\d.]+) ft',p.scan)
    p.screen=numeric(r'north elevation the top of panel is ([\d.]+) ft',p.scan)
    if max(w.top for w in panels.values())!=p.screen:raise ValueError('resolve wall heights')
    p.minleg=numeric(r'leg narrower than ([\d.]+) ft',p.spec)
    p.ec=numeric(r'Ec = ([\d.]+) ksi',p.spec)
    p.ratio=numeric(r'G = ([\d.]+) Ec',p.spec)
    p.concrete=numeric(r'unit weight ([\d.]+) pcf',p.spec)
    p.piers=[x for w in panels.values() for x in legs(w,p.h,p.minleg,p.ec,p.ratio,p.method.shear)]
    m=rs.dxf(rec.raw('S-201_.*dxf')).modelspace()
    plan=list(m.query('LWPOLYLINE[layer=="S-DECK-ZONE"]'))
    polygons=[Polygon(e.get_points('xy')) for e in plan]
    outer=max(polygons,key=lambda q:q.area)
    labels={t.dxf.text:tuple(t.dxf.insert)[:2] for t in m.query('TEXT[layer=="S-ANNO"]') if len(t.dxf.text)<8}
    p.zones={}
    other=[q for q in polygons if q!=outer]
    for name in sorted(k for k in labels if re.match(r'^Z\d+$',k)):
        found=[q for q in other if contains_xy(q,*labels[name])]
        if not found:raise ValueError('zone/annotation ambiguity')
        chosen=max(found,key=lambda g:g.area)
        p.zones[name]=chosen
        other.remove(chosen)
    for q in other:outer=outer.difference(q)
    if not outer.is_valid:raise ValueError('roof polygon')
    p.outline=outer
    p.zones={k:v.intersection(outer) for k,v in p.zones.items()}
    p.area=np.array([v.area for v in p.zones.values()])
    p.width,p.depth=outer.bounds[2:]
    if abs(sum(p.area)-outer.area)>.001:raise ValueError('incomplete zoning')
    p.bars={}
    p.grids=[]
    for e in m.query('LINE'):
        if e.dxf.layer not in ['S-CHORD','S-COLL','S-GRID']:continue
        l=Line(tuple(e.dxf.start)[:2],tuple(e.dxf.end)[:2])
        if e.dxf.layer=='S-GRID':
            p.grids.append(l)
            continue
        mid=l.midpoint()
        name=min((k for k in labels if '-' in k),key=lambda k:np.linalg.norm(mid-labels[k]))
        if name in p.bars:raise ValueError('bar annotations overlap')
        p.bars[name]=l
    p.lines={name[2:]:l for name,l in p.bars.items() if name.startswith('C-')}
    # Do not let a common mistake in two derived schedules pass as proof.
    # Check metadata against a separate geometric representation of every opening.
    errors=[]
    for w in panels.values():
        wall=p.lines[w.side]
        i=wall.axis
        b=geometry[w.name]
        errors.extend([b.lo[i]-w.a,b.hi[i]-w.b,b.extent(1-i)-w.thickness/12,b.hi[2]-w.top,b.lo[2]])
        if not b.lo[1-i]-1.e-5<=wall.cross<=b.hi[1-i]+1.e-5:
            raise ValueError('panel outside its grid line')
        for j,(start,end) in enumerate(w.holes):
            hole,sill,head=holes[w.name,j]
            errors.extend([hole.lo[i]-start,hole.hi[i]-end,hole.lo[2]-sill,hole.hi[2]-head])
    p.nchecks=len(errors)
    p.geometry_error=max(map(abs,errors))
    if p.geometry_error>1.e-5:raise ValueError('IFC sweeps and declared panel geometry disagree')
    p.shop=None
    if rec.matches('^PC-S02.*dxf'):
        import panel_comparison
        def verify_legs(w):
            strips=list(legs(w,p.h,p.minleg,p.ec,p.ratio,p.method.shear))
            return sum(q.b-q.a for q in strips),sum(q.k for q in strips)
        p.shop=panel_comparison.read(rs.dxf(rec.raw('^PC-S02.*dxf')),p.trans,panels,holes,verify_legs)
    for k,l in p.lines.items():
        if abs(sum(w.length for w in panels.values() if w.side==k)-l.length)>1.e-5:raise ValueError('incomplete facade')
        stations=sorted((w.a,w.b) for w in panels.values() if w.side==k)
        if any(abs(a-b)>1.e-5 for a,b in zip([l.start[l.axis]]+[e for s,e in stations],
                                             [s for s,e in stations]+[l.end[l.axis]])):
            raise ValueError('overlap, gap or reversed grid')
    p.length=np.array([l.length for l in p.bars.values()])
    return p


def velocity(z,p):
    kz=p.kz*(max(z,p.zmin)/p.zg)**p.exponent
    return p.mult*kz*p.kzt*p.kd*p.ke*p.speed**2


def wind(rec,p):
    p.ahj=rec.text('AHJ_Letter')
    p.survey=rec.text('ALTA-')
    p.wind=rec.text('Boundary.Layer.Wind')
    p.topo=rec.text('Topographic.Wind')
    p.speed=numeric(r'Basic wind speed V ([\d.]+) mph',p.ahj)
    p.kzt=numeric(r'is Kzt = ([\d.]+)\.',p.topo)
    p.bm=lookup(r'Site benchmark ([\w-]+) is',p.survey)
    p.elevation=numeric(r'\b'+re.escape(p.bm)+r' [\d,.]+ [\d,.]+ ([\d,.]+) ',p.survey)
    p.altitude_factor=numeric(r'Ke = exp\(-([\d.]+)',p.spec)
    p.ke=math.exp(-p.altitude_factor*p.elevation)
    p.kd=numeric(r'Kd = ([\d.]+)',p.spec)
    p.kz=numeric(r'Kz\(z\) = ([\d.]+)',p.spec)
    p.mult=numeric(r'q\(z\) = ([\d.]+)',p.spec)
    p.zmin=numeric(r'z not taken less than ([\d.]+) ft',p.spec)
    p.zg=numeric(r'\(z / ([\d.]+)\)',p.spec)
    p.exponent=numeric(r'\^\(([\d.]+)/',p.spec)/numeric(r'\^\([\d.]+/([\d.]+)\)',p.spec)
    p.asd=numeric(r'load combination ([\d.]+)W',p.spec)
    p.torsion=numeric(r'all line loads factored by ([\d.]+)',p.spec)
    p.q=velocity(p.h,p)
    p.cases={id:(int(az),float(e or 0)) for id,az,e in re.findall(
        r'(?m)^([A-Z]\d+) (\d+) deg .+?(?:full pressure -|torsional ([+-][\d.]+) B)\s*$',p.spec)}
    if not p.cases:raise ValueError('no wind cases')
    cp={}
    for r in csv.DictReader(rec.text('Cp.by.azimuth').splitlines(),strict=True):
        key=r['patch_id'],int(r['azimuth_deg'])
        if key in cp or not math.isfinite(float(r['cp'])):raise ValueError('ambiguous pressure coefficient')
        cp[key]=float(r['cp'])
    p.coef=cp
    bands=[(k,float(a),float(b)) for k,a,b in re.findall(r'(B\d+) = ([\d.]+) to ([\d.]+) ft',plain(p.wind))]
    if (not bands or bands[-1][-1]!=p.h or bands[0][1]!=0 or
        any(b<=a for k,a,b in bands) or len({k for k,a,b in bands})!=len(bands)
        or any(x[2]!=y[1] for x,y in zip(bands,bands[1:]))):
        raise ValueError('wind patch datum')
    p.pressure={}
    p.roof={}
    p.extra={}
    p.loads={k:np.zeros(len(p.cases)) for k in p.lines}
    p.patch={}
    for panel in p.panels.values():
        loads=[]
        for band,bot,top in bands+[('P',p.h,panel.top)]:
            q=p.q if band!='P' else velocity(top,p)
            pressure=np.array([q*cp[panel.name+'-'+band,az] for az,e in p.cases.values()])
            fact=p.asd*np.array([p.torsion if e else 1. for _,e in p.cases.values()])
            force=pressure*(top-bot)*panel.length*fact/1000
            transfer=force*((bot+top)*.5/p.h)
            loads.append(transfer)
            p.patch[panel.name,band]=(bot,top,force,transfer)
        p.extra[panel.name]=loads[-1]
        p.roof[panel.name]=np.sum(loads,axis=0)
        p.loads[panel.side]+=p.roof[panel.name]/p.lines[panel.side].length
    return p


def read(rec):
    p=SimpleNamespace(spec=rec.text('^EOR-.*criteria'),scan=rec.text('^SR-.*Scan'),
        conn=rec.text('KRS-CN'),owner=rec.text('Owners.Basis'),trans=rec.text('T-.*Transmittal'))
    p.method=wall_criteria.method(p.spec)
    p.bench=reference(p.spec)
    p.level={s:float(x) for s,x in re.findall(r'(L\d) H = ([\d.]+) ft',plain(p.spec))}
    p.steel=numeric('Es = ([0-9,]+) ksi',p.spec)
    geometry(rec,p)
    wind(rec,p)
    p.maxtravel=numeric(r'must not exceed ([\d.]+) in',p.spec)
    p.maxpier=12*p.h/p.method.drift
    p.types=int(numeric(r'not more than (\d+) distinct roof deck',p.owner))
    p.cap=numeric(r'capped at \$([\d,]+)',p.owner)
    p.weld=numeric(r'embed develops .{1,68}? of ([\d.]+) kips',p.conn)
    p.embed_spacing=numeric(r'not more than (\d+) ft',p.conn)
    p.weldprice=numeric(r'cost is \$([\d,]+) per embed',p.conn)
    p.base=numeric(r'allowable stress design shear of ([\d.]+) kips per foot',p.conn)
    p.tie=numeric(r'uplift capacity of ([\d.]+) kips',p.conn)
    p.tieprice=numeric(r'cost is \$([\d,]+) per panel',p.conn)
    p.anchor_factor=numeric(r'overturning moment .{1,120}?resisting moment is ([\d.]+) times',p.spec)
    framing=rec.book('SJ-201')
    for row in framing['Framing'][1:]:
        density=p.steel*row[4]/row[2]
        if 'north-south' in row[1]:
            p.ey=density
            p.joist_pitch=row[2]
            p.joist_area=row[4]
        if 'east-west' in row[1]:
            p.ex=density
            p.girder_pitch=row[2]
            p.girder_area=row[4]
    special=lookup(r'deck zone (Z\d+)',rec.text('SJ-201'))
    p.special=special
    p.bay_pitch=numeric(r'deck zone '+special+r'.{1,100}?to ([\d.]+) ft',rec.text('SJ-201'))
    p.bay_factor=p.joist_pitch/p.bay_pitch
    deck=rec.book('CDS-B')
    p.omega=numeric('omega_d = ([0-9.]+)\\.',rec.text('CDS-B'))
    p.spanfactor=numeric(r"multiply the tabulated G' by ([0-9.]+)\.",rec.text('CDS-B'))
    p.stiff=np.array([p.spanfactor if k==special else 1. for k in p.zones])
    p.barprice=numeric(r'cost is \$([\d.]+) per pound',rec.text('KRS-CH'))
    p.stock=[r for r in deck['Table 3 Diaphragm'][1:] if r[0]]
    p.plates=[r for r in rec.book('KRS-CH')['Table 1 Sections'][1:] if r[0]]
    p.g=np.array([row[-2] for row in p.stock])
    p.strength=np.array([row[-3] for row in p.stock])/p.omega
    p.rate=np.array([row[-1] for row in p.stock])
    p.rod=np.array([row[1] for row in p.plates])
    p.allow=np.array([min(row[-1],row[-2]) for row in p.plates])
    p.ratebar=np.array([row[2] for row in p.plates])*p.barprice
    wall_criteria.bind(p,rec.text('KRS-CH'))
    return p



def model(p,level='L2',segmented=False,variable=True):
    def owner(x,y):
        z=np.full(len(x),-1)
        for i,polygon in enumerate(p.zones.values()):
            z[contains_xy(polygon,x,y)]=i
        return z
    m=Mesh(p.width,p.depth,p.level[level],owner)
    if abs(m.area.sum()-p.outline.area)>1e-6:raise ValueError('area discrepancy')
    springs=[]
    for pier in p.piers:
        l=p.lines[pier.panel.side]
        xy=[(pier.a+pier.b)*.5,l.cross][::1-2*l.axis]
        springs.append((pier.name,l.axis,pier.k,m.locate(xy)))
    ey=p.ey
    if variable:ey=ey*np.where(m.zone==list(p.zones).index(p.special),p.bay_factor,1.)
    m.prepare(p.ex,ey,p.bars,springs)
    P=np.zeros((m.n,len(p.cases)))
    for k,line in p.lines.items():
        normal=1 if k[0] in 'SW' else -1
        if segmented:
            for w in p.panels.values():
                if w.side==k:m.edge_load(line,P,normal*p.roof[w.name]/w.length,(w.a,w.b))
        else:
            m.edge_load(line,P,normal*p.loads[k])
    rotations=[]
    for i,(az,e) in enumerate(p.cases.values()):
        axis=1 if az%180==0 else 0
        B=p.width if axis==1 else p.depth
        rotations.append(e*B*abs(P[axis::2,i].sum()))
    m.couple=np.array(rotations)
    P+=rotation_force(m.pts,m.area,m.couple)
    m.force=P
    m.panel_id=np.array([list(p.panels).index(w.panel.name) for w in p.piers])
    m.side_id=np.array([list(p.lines).index(w.panel.side) for w in p.piers])
    m.stations={(k,s):m.station(l,s) for k,l in p.lines.items() for s in p.method.points}
    m.level=level
    return m


def evaluate(p,m,deck,rods,verify=False):
    deck,rods=np.asarray(deck),np.asarray(rods)
    stiffness=p.g[deck]*p.stiff
    z=m.solve(stiffness*12,p.rod[rods]*p.steel,m.force,verify=verify)
    z.deck,z.rods,z.stiffness=deck,rods,stiffness
    z.level=m.level
    z.maxshear=np.zeros(len(deck))
    np.maximum.at(z.maxshear,m.zone,np.max(abs(z.stress),axis=1)*1000)
    z.panels=np.zeros((len(p.panels),len(p.cases)))
    z.rx=np.zeros((len(p.lines),len(p.cases)))
    np.add.at(z.panels,m.panel_id,z.restoring)
    np.add.at(z.rx,m.side_id,z.restoring)
    z.peak=np.max(abs(z.panels),axis=1)
    w=list(p.panels.values())
    length=np.array([v.length for v in w])
    z.own=np.array([v.thickness/12*v.top*v.length*p.concrete/1000 for v in w])
    z.embeds=np.maximum.reduce([np.ceil(z.peak/p.weld),np.ceil(length/p.embed_spacing),np.full(len(w),p.minimum)]).astype(int)
    z.unbalanced=np.maximum(z.peak*p.h-p.anchor_factor*z.own*length*.5,0.)
    z.tied=(z.unbalanced>1.e-7).astype(int)
    z.lines=np.max(z.bars,axis=1)
    z.pierdrift=np.max(abs(z.u[m.sd]),axis=1)*12
    z.prices=np.array([p.area@p.rate[deck],p.length@p.ratebar[rods],p.weldprice*z.embeds.sum(),p.tieprice*z.tied.sum()])
    z.cost=float(z.prices.sum())
    z.ratios={'Deck':max(z.maxshear/p.strength[deck]),'Axial':max(z.lines/p.allow[rods]),
              'Base shear':max(z.peak/(length*p.base)),'Tie-down':max(z.unbalanced/(length*p.tie)),
              'Relative travel':np.max(z.drift)/p.maxtravel,'Pier drift':max(z.pierdrift)/p.maxpier,
              'Deck variety':len(set(deck))/p.types,'Cost cap':z.cost/p.cap}
    z.key=abs(z.rx[list(p.lines).index(p.method.line),list(p.cases).index(p.method.case)])
    z.stations={k:abs(z.stress[i])*1000 for k,i in m.stations.items()}
    return z



def load_basis(p,m):
    """Unit roof resultants by line, plus one independent kip-ft couple."""
    A=np.zeros((m.n,len(p.lines)+1))
    for j,(name,line) in enumerate(p.lines.items()):
        sign=1 if name[0] in 'SW' else -1
        m.edge_load(line,A[:,j:j+1],sign/line.length)
    A[:,-1]=rotation_force(m.pts,m.area,1).ravel()
    return A


def load_box(p,m,cp,folds=None):
    """Uniform line averaging collapses independent wall patch boxes exactly to one box per line."""
    if not math.isfinite(cp) or cp<0:raise ValueError('coefficient bound')
    A=load_basis(p,m)
    n=len(p.lines)
    amounts=np.array([p.loads[key]*line.length for key,line in p.lines.items()])
    half=np.zeros_like(amounts)
    # Distinct panels and bands have disjoint coefficients. Their weights are positive.
    factor=p.asd*np.array([p.torsion if e else 1. for _,e in p.cases.values()])
    ids={k:j for j,k in enumerate(p.lines)}
    for (name,band),(lo,hi,_,_) in p.patch.items():
        w=p.panels[name]
        if band=='P':continue
        half[ids[w.side]]+=cp*p.q*(hi-lo)*w.length*.001*((lo+hi)*.5/p.h)*factor
    centre=np.vstack([amounts,m.couple])
    if not np.allclose(A@centre,m.force,rtol=1.e-10,atol=1.e-10):raise ValueError('load basis cannot replay')
    changes=np.zeros((len(p.cases),n+1,n))
    for i,(az,e) in enumerate(p.cases.values()):
        changes[i,:n,:]=np.diag(half[:,i])
        if e:
            axis=1 if az%180==0 else 0
            B=p.width if axis==1 else p.depth
            coeff=A[axis::2,:n].sum(0)
            f=coeff@amounts[:,i]
            if abs(f)<=abs(coeff)@half[:,i]:
                if folds is None:raise ValueError('pressure range crosses a torsion sign change')
                folds[i]=(e*B,f,coeff*half[:,i])
                continue
            changes[i,n]=e*B*np.sign(f)*coeff*half[:,i]
    return A,centre,changes


def relative(m,u):
    out=[]
    for j in (0,1):
        active=m.force_node==j
        average=np.average(u[m.sd[active]],weights=m.sk[active],axis=0)
        out.append(12*(u[j::2]-average))
    return np.vstack(out)


def pressure_bounds(p,m,z):
    """Exact scalar support functions. Never combine unrelated maxima into a fictitious load case."""
    cp=numeric(r'repeatability of the reported means is \+/- ([\d.]+) in Cp',p.wind)
    import folded_load
    folds={}
    A,t,D=load_box(p,m,cp,folds)
    unit=m.solve(z.stiffness*12,p.rod[z.rods]*p.steel,A,verify=True)
    if not np.allclose(unit.u@t,z.u,rtol=1.e-8,atol=1.e-9):raise ValueError('unit loads')
    def limit(h,i):
        scale,f,n=folds[i]
        return folded_load.extreme(h[:-1]@t[:-1,i],h@D[i],h[-1]*scale,f,n)
    def envelope(H):
        result=np.abs(H@t)+np.sum(abs(H@D),axis=-1).T
        for i in folds:
            result[:,i]=[limit(h,i)[0] for h in H]
        return result
    edges=np.zeros((len(p.panels),A.shape[1]))
    np.add.at(edges,m.panel_id,unit.restoring)
    panel=envelope(edges)
    widths=np.array([w.length for w in p.panels.values()])
    row,col=np.unravel_index(np.argmax(panel/widths[:,None]),panel.shape)
    sign=np.sign(edges[row]@t[:,col]) or 1.
    corner=sign*np.sign(edges[row]@D[col])
    if col in folds:corner=np.asarray(limit(edges[row],col)[1])
    actions=t[:,col]+D[col]@corner
    if col in folds:
        scale,f,n=folds[col]
        actions[-1]=scale*abs(f+n@corner)
    rhs=A@actions
    check=m.solve(z.stiffness*12,p.rod[z.rods]*p.steel,rhs,verify=True)
    observed=abs(check.restoring[m.panel_id==row].sum())
    if not math.isclose(observed,panel[row,col],rel_tol=1.e-8,abs_tol=1.e-7):raise ValueError('corner replay')
    need=panel.max(axis=1)
    lift=np.maximum(need*p.h-p.anchor_factor*z.own*widths*.5,0.)
    ratings={'Deck':np.max(1000*envelope(unit.stress)/p.strength[z.deck[m.zone],None]),
             'Axial':np.max(envelope(unit.axial)/p.allow[z.rods[m.group],None]),
             'Base shear':np.max(need/(widths*p.base)),'Tie-down':np.max(lift/(widths*p.tie)),
             'Relative travel':np.max(envelope(relative(m,unit.u)))/p.maxtravel,
             'Pier drift':np.max(12*envelope(unit.u[m.sd]))/p.maxpier}
    return SimpleNamespace(cp=cp,ratios=ratings,row=int(row),case=int(col),
             changes_direction=sorted(folds),
             predicted=float(panel[row,col]),observed=float(observed),vertex=corner,
             embeds=np.ceil(need/p.weld).astype(int),tied=(lift>1.e-7).astype(int))


def influence(p,m,z):
    """Gradient of the critical in-plane panel reaction wrt catalogue G' and bar areas."""
    denom=p.base*np.array([w.length for w in p.panels.values()])
    row,col=np.unravel_index(np.argmax(abs(z.panels)/denom[:,None]),z.panels.shape)
    mask=m.panel_id==row
    rhs=np.bincount(m.sd[mask],m.sk[mask],minlength=m.n)*np.sign(z.panels[row,col])
    k=m.stiffness(z.stiffness*12,p.rod[z.rods]*p.steel)
    from scipy.sparse.linalg import spsolve
    adj=spsolve(k,rhs)
    u=z.u[:,col]
    grad=-np.einsum('ei,ij,ej->e',adj[m.dof],m.ks,u[m.dof],optimize=True)
    dg=12*p.stiff*np.bincount(m.zone,grad,minlength=len(p.zones))
    ga=-(adj[m.second]-adj[m.first])*(u[m.second]-u[m.first])*p.steel/m.h
    da=np.bincount(m.group,ga,minlength=len(p.bars))
    return row,col,dg,da


def search(p,budget=320,refine=True):
    """Use an adjoint to seed coordinated moves. Every accepted move gets a fresh full solve."""
    m=model(p)
    n=len(p.zones)
    line_count=len(p.bars)
    order=np.argsort(p.rate)
    stats=[]
    seen=set()
    best=None
    feasible=[]
    def rank(z):
        quality=[max(0,t-target) for t,target in [
            (z.ratios['Deck'],.957),(z.ratios['Base shear'],.936),(z.ratios['Relative travel'],.913),
            (z.ratios['Axial'],.97),(z.ratios['Tie-down'],.99),(z.ratios['Pier drift'],.97)]]
        return (round(max(quality),7),round(sum(quality),7),round(z.cost,2))
    def attempt(x,y,stage):
        nonlocal best
        if len(stats)>=budget or len(set(x))>p.types:return None
        key=bytes(list(map(int,x))+list(map(int,y)))
        if key in seen:return None
        seen.add(key)
        z=evaluate(p,m,np.array(x),np.array(y))
        phys=max(v for k,v in z.ratios.items() if k!='Cost cap')
        stats.append((stage,z.cost,float(phys),float(z.ratios['Base shear']),float(z.ratios['Relative travel'])))
        if max(z.ratios.values())<=1:feasible.append((z.cost,z.deck,z.rods,rank(z)))
        if best is None or rank(z)<rank(best):best=z
        return z
    uniform=[]
    for i in order:
        z=attempt(np.full(n,i),np.zeros(line_count,int),'uniform')
        if z is not None:uniform.append(z)
    # Explore reductions in pressure at overloaded supports under a common deck choice.
    for seed in sorted(uniform,key=lambda z:z.cost+max(rank(z)[0],0)*175000)[:5]:
        row,col,dg,da=influence(p,m,seed)
        i=seed.deck[0]
        for j in (np.argmax(p.g),np.argsort(p.g)[len(order)//2]):
            x=seed.deck.copy()
            options=dg*(p.g[j]-p.g[i])/p.area
            for index in np.argsort(options)[:5]:
                if options[index]>=0:break
                x[index]=j
                attempt(x,seed.rods,'adjoint')
        for index in np.argsort(da/p.length)[:2]:
            if da[index]>=0:continue
            y=seed.rods.copy()
            y[index]=np.argmax(p.rod)
            attempt(seed.deck,y,'bar')
    rng=np.random.default_rng(974)
    for cycle in range(10):
        if len(stats)>=budget:break
        row,col,dg,da=influence(p,m,best)
        candidates=[]
        x,y=best.deck.copy(),best.rods.copy()
        for i,k in enumerate(x):
            surrogate=dg[i]*(p.g-p.g[k])
            choices=sorted(range(len(order)),key=lambda j:float(p.rate[j]+1.7*surrogate[j]))
            pool=list(dict.fromkeys([choices[0],choices[1],int(order[0]),*sorted(set(x)),int(np.argmax(p.g))]))
            for j in pool:
                if j==k or p.strength[j]<best.maxshear[i]*.9:continue
                xx=x.copy()
                xx[i]=j
                if len(set(xx))>p.types:continue
                cost=p.area[i]*(p.rate[j]-p.rate[k])
                if cost>0 and surrogate[j]>=0 and rank(best)[0]==0:continue
                candidates.append((cost+surrogate[j]*(23000 if rank(best)[0] else 900),xx,y))
        for i,k in enumerate(y):
            for j in (0,1,3,len(p.plates)-1):
                if j==k:continue
                yy=y.copy()
                yy[i]=j
                drop=da[i]*(p.rod[j]-p.rod[k])
                cost=p.length[i]*(p.ratebar[j]-p.ratebar[k])
                if cost>0 and (drop>=0 or rank(best)[0]==0):continue
                candidates.append((cost+drop*17000,x,yy))
        old=best
        evaluated=0
        for _,xx,yy in sorted(candidates,key=lambda item:item[0]):
            if attempt(xx,yy,'descent') is not None:evaluated+=1
            if evaluated>=21:break
        if old is best or cycle%3==2:
            for _ in range(18):
                xx=best.deck.copy()
                i,j=rng.choice(n,2,replace=False)
                xx[i]=rng.choice(order[:len(order)//2])
                xx[j]=rng.choice(order)
                attempt(xx,best.rods,'pair')
    if feasible:
        # A second load transfer convention retains the panel-by-panel distribution.
        # Prefer an option that also survives it, and reserve enough ties for both.
        alt=model(p,segmented=True,variable=False)
        shortlist=[]
        for _,xx,yy,score in sorted(feasible,key=lambda r:r[3])[:24]:
            check=evaluate(p,alt,xx,yy,True)
            primary=evaluate(p,m,xx,yy,True)
            robust=pressure_bounds(p,m,primary)
            extra_tie=np.sum(np.maximum(0,np.maximum(check.tied,robust.tied)-primary.tied))*p.tieprice
            extra_embeds=np.sum(np.maximum(0,np.maximum(check.embeds,robust.embeds)-primary.embeds))*p.weldprice
            cost=primary.cost+extra_tie+extra_embeds
            worst=max(*check.ratios.values(),*robust.ratios.values(),cost/p.cap)
            shortlist.append(((max(0,worst-1),cost,score[:2]),xx,yy))
        _,xx,yy=min(shortlist,key=lambda r:r[0])
        best=evaluate(p,m,xx,yy,True)
    p.trace=stats
    selected=finish(p,m,best)
    if not refine:return selected
    return refine_order(p,m,selected,min(6,budget//30))


def finish(p,m,best):
    alt=evaluate(p,model(p,segmented=True,variable=False),best.deck,best.rods,True)
    best.alt=alt.ratios
    best.box=pressure_bounds(p,m,best)
    best.nominal=(int(best.embeds.sum()),int(best.tied.sum()),float(best.cost))
    best.embeds=np.maximum.reduce([best.embeds,alt.embeds,best.box.embeds])
    best.tied=np.maximum.reduce([best.tied,alt.tied,best.box.tied])
    best.prices[2:]=[best.embeds.sum()*p.weldprice,best.tied.sum()*p.tieprice]
    best.cost=float(best.prices.sum())
    best.ratios['Cost cap']=best.cost/p.cap
    levels={}
    best.mesh_ratios={}
    for level in p.level:
        grid=m if level==m.level else model(p,level)
        z=best if level==m.level else evaluate(p,grid,best.deck,best.rods,True)
        levels[level]=(level,grid.h,len(grid.zone),float(np.max(abs(z.stress))*1000),float(z.key))
        best.mesh_ratios[level]=dict(z.ratios)
    gap=abs(levels['L2'][-1]-levels['L3'][-1])/levels['L3'][-1]
    best.ratios['Mesh convergence']=100*gap/p.method.change
    best.levels=levels
    best.gap=gap
    best.model=m
    return best


def extra_grid(p):
    """Keep the original reporting levels and the diagnostic mesh separate."""
    step=min(p.level.values())/2
    nx,ny=round(p.width/step),round(p.depth/step)
    if nx*ny>36000 or max(nx,ny)>1500:return None
    other=copy.copy(p)
    other.level={'audit':step}
    return model(other,'audit')


def resolve_field(p,grid,z):
    # This check measures shear only. The finer grid may not correspond to
    # a real bearing area. Never use an average in place of a local limit.
    result=grid.solve(z.stiffness*12,p.rod[z.rods]*p.steel,grid.force,verify=True)
    return refinement.measure(grid,result.stress,p.strength[z.deck],z.model.h)


def refine_order(p,m,selected,limit):
    """Seek a fully checked remedy for a local stress spike, or retain and flag it."""
    try:
        grid=extra_grid(p)
        if grid is None:return selected
        shear=selected.stiffness*12
        axial=p.rod[selected.rods]*p.steel
        state=grid.solve(shear,axial,grid.force,verify=True)
        strengths=p.strength[selected.deck]
        trigger=refinement.measure(grid,state.stress,strengths,m.h)
    except (ValueError,RuntimeError,ArithmeticError):
        selected.audit_error='Auxiliary mesh could not be reconciled.'
        return selected
    remaining=p.cap-selected.prices[1]
    def clears(z):
        return all(0<=v<=1 for ratios in (z.ratios,z.alt,z.box.ratios,z.mesh_ratios['L3'])
                   for v in ratios.values())
    force=not clears(selected)
    trials=refinement.alternatives(selected.deck,trigger.demand,p.area,p.rate,p.g,p.strength,
                                  p.types,remaining)
    def check(x):
        first=evaluate(p,m,x,selected.rods,True)
        if not all(0<=v<=1 for v in first.ratios.values()):return None
        z=finish(p,m,first)
        return z if clears(z) else None
    def solve(z):
        return resolve_field(p,grid,z)
    answer,detail,screened,tried=refinement.choose(selected,trigger,trials,check,solve,limit,force=force)
    slope=None
    if limit>=3 and (trigger.raw>1 or force):
        try:
            slope,_=refinement.influence(grid,state,shear,axial,strengths)
            extra=refinement.catalogue(selected.deck,trigger.demand,p.area,p.rate,p.g,
                    p.strength,p.types,remaining,slope,avoid=trials[:screened],limit=24)
            answer,detail,s,t=refinement.choose(selected,trigger,extra,check,solve,
                                    limit//2,previous=(answer,detail),force=force)
            screened+=s
            tried+=t
            if answer is selected and s<len(extra):
                # Spend a further small reserve only if no order has cleared
                # the regular checks and the auxiliary stress test together.
                answer,detail,s,t=refinement.choose(selected,trigger,extra[s:],check,solve,
                                        limit//2,force=force)
                screened+=s
                tried+=t
        except (ValueError,RuntimeError,ArithmeticError):
            answer.adjoint_warning='No additional verified solution from the coupled search.'
    if limit>=3 and detail.raw<=1 and detail.fixed<=1 and clears(answer):
        fixed=float(answer.prices[1]+p.weldprice*sum(
            max(p.minimum,math.ceil(v.length/p.embed_spacing)) for v in p.panels.values()))
        def lower(x):return fixed+float(p.area@p.rate[x])
        floor=fixed+float(np.sum(p.area)*np.min(p.rate))
        before=answer.cost
        if floor<before-1.e-7 and min(p.tieprice,p.weldprice)>=0:
            try:
                # Reuse the initial tangent only for that same material order.
                if answer is not selected:
                    shear=answer.stiffness*12
                    strengths=p.strength[answer.deck]
                    state=grid.solve(shear,axial,grid.force,verify=True)
                    slope=None
                if slope is None:
                    slope,_=refinement.influence(grid,state,shear,axial,strengths)
                options=refinement.savings(answer.deck,detail.demand,p.area,p.rate,p.g,
                                           p.strength,p.types,before-fixed,slope,16)
                answer,detail,s,t=refinement.trim(answer,detail,options,lower,check,solve,limit//2)
                answer.repricing=(before,floor,s,t)
                screened+=s
                tried+=t
            except (ValueError,RuntimeError,ArithmeticError):
                answer.adjoint_warning='No additional verified solution from cost reduction.'
    answer.field=detail
    answer.additional_checks=clears(answer)
    answer.refined=(trigger,selected.cost,screened,tried)
    return answer
