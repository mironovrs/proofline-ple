"""Seismic model with joint condensation, accidental torsion and three idealisations."""
import csv
from collections import Counter
import json
import functools
import math
import re
from types import SimpleNamespace
import numpy as np
from shapely import Polygon,box,contains_xy
from scipy.sparse.linalg import splu
import coupled
import beam_cuts
import inertia
import section_envelope
import document_status
import survey
import recordset as rs
from recordset import plain,numeric,number,lookup
from membrane import Mesh,Line,consistent


COLLECT=['^task.md$',r'^(?:ERC-|ERL-|RFI-|SDC-|BDS-|RPC_|GEO-202[0-9]|OBD-|T-202|DAP-|PR-|A-101_|'
         r'S-201_|PC-10|PC-30|PCS-|M-601|PROC-|UFC_|FEMA_P-2192|USGS_ASCE7-22_|CDDC-SV|'
         r'seismic_calc|constraint_reg|design_record|design_basis|diaphragm_plan|CP_control|29_CFR_1926)',r'\.ply$']


def split_runs(wall,length,logs,h,step):
    """The log replaces detail coordinates. Separate raised openings from foundation gaps."""
    cuts=sorted((r.a,r.b,r) for r in logs.values() if r.wall==wall)
    cursor=0.
    out=[]
    for a,b,r in cuts+[(length,length,None)]:
        if a<cursor or b>length+1e-6:raise ValueError('inconsistent openings')
        candidates=[]
        if a>cursor:candidates.append((cursor,a,'pier',1.))
        if r and r.raised:candidates.append((a,b,'spandrel',1-r.height/h))
        for lo,hi,kind,solid in candidates:
            L=hi-lo
            n=math.ceil(L/step-1.e-9)
            members=[step]*(n-1)+[L-step*(n-1)]
            out.append(SimpleNamespace(wall=wall,a=lo,b=hi,kind=kind,solid=solid,panels=members,
                                       key=f'{wall}-{len(out)+1:02d}'))
        cursor=b
    return out


def steel_area(section):
    label=section.split()[0].upper()
    if label.startswith('W'):return int(label.split('X')[1])*144/490
    if label.startswith('L'):
        from fractions import Fraction
        d,b,t=map(lambda x:float(Fraction(x)),label[1:].split('X'))
        return t*(d+b-t)
    raise ValueError('unknown member')


def issue_index(rec):
    """Resolve the transmittal and the separately issued drawings and code library."""
    sheet=rec.one('^T-.*Transmittal')
    index=document_status.transmittal(rec.text(sheet))
    project=['OBD-CDDC-B','RFI-041','SDC-02','DAP-2','PR-07','GEO-2026-071','M-601',
             'PCS-014','ERC-07','ERL-2026-08','PROC-114','CDDC-SV-2026-041']
    included={k:'^'+re.escape(k)+'_' for k in project}
    included.update({'BDS-2026-DT':'^BDS-','RPC-CAT-2026':'^RPC_'})
    library={'29 CFR 1926.704':'^29_CFR_1926','UFC 3-301-01':'^UFC_3-301-01',
             'FEMA P-2192-V1':'^FEMA_P-2192-V1','A-101':'^A-101_','S-201':'^S-201_',
             'PC-101':'^PC-101_'}
    local,chosen=document_status.select(rec,index,included,library)
    chosen['T-2026-118']=sheet.name
    return local,chosen


def parse(rec):
    p=SimpleNamespace()
    rec,p.issued=issue_index(rec)
    p.template=json.loads(rec.text('design_record'))
    p.spec=rec.text('SDC-0')
    p.dap=rec.text('DAP-2')
    p.check=coupled.verify(p.dap)
    if max(c[-1] for c in p.check)>.501:raise ValueError('reference case')
    p.erc=rec.text('ERC-')
    p.rpc=rec.text('RPC_')
    p.deck=rec.text('BDS-')
    p.rfi=rec.text('RFI-')
    p.arch=rec.text('A-101_.*REV[1-9].dxf')
    p.pcd=rec.text('PC-101_')
    p.step=numeric('membrane mesh on a ([0-9.]+) ft',p.dap)
    p.ea=numeric('([0-9,]+) kip/in is the smeared',p.dap)
    p.steel=numeric('E = ([0-9,]+) ksi',p.dap)
    p.h=numeric(r"TOP OF ROOF DECK EL\. \+([\d.]+)'",p.arch)
    p.top=numeric(r"TOP OF PARAPET EL\. \+([\d.]+)'",p.arch)
    p.psf=numeric(r'ROOF DEAD LOAD .{1,100}?= ([\d.]+) PSF',p.arch)
    p.panel=numeric(r'SOLID NORMAL.WEIGHT PRECAST CONCRETE PANELS, ([\d.]+) PSF',p.arch)
    p.t=numeric(r"PANELS ARE ([\d.]+)""",p.pcd)
    p.mod=numeric(r"NOMINAL ([\d.]+)'",p.pcd)
    p.fc=numeric(r"f' *c = ([\d,]+) psi",p.dap)
    p.travel=numeric(r'permissible value is ([\d.]+) in',p.spec)
    p.fasten=numeric(r'grid line X = ([\d.]+) ft',p.erc)
    p.brace=numeric(r'brace capacity, each ([\d.]+) kip',p.erc)
    p.brace_gap=numeric(r'brace spacing along the wall ([\d.]+) ft',p.erc)
    p.reduce=numeric(r'load is taken as ([\d.]+) times',p.erc)
    p.ecc=numeric(r'eccentricity of ([\d.]+) %',p.spec)/100
    p.risk=lookup(r'assigned Risk Category ([IV]+)',p.spec)
    p.site=lookup(r'is Site Class (\w+) from the measured',plain(p.spec))
    p.ie=numeric(r'is therefore I *e = ([\d.]+)',p.spec)
    p.hazard=rec.one(r'USGS_ASCE7-22_RiskCat'+p.risk+'_SiteClass'+p.site+'_')
    p.issued[p.hazard.name]=p.hazard.name
    if rec.matches('^CP_control'):
        cp=rec.one('^CP_control')
        p.issued[cp.name]=cp.name
    hazard=json.loads(rec.text(p.hazard))['response']['data']
    p.sds,p.sd1,p.sdc,p.s1=map(hazard.get,('sds','sd1','sdc','s1'))
    p.systems=systems(rec,p)
    p.cases={k:(int(direction=='Y'),int(sign),mass,ortho=='100/30',stage)
             for k,direction,sign,mass,ortho,stage in re.findall(
               r'(?m)^([A-Z]\d+) +([XY]) +([+-]1) +(\w+) +([-\d/]+) +(\w+)',p.spec)}
    if not p.cases:raise ValueError('load cases')
    register_rates(rec,p)
    build_geometry(rec,p)
    return p


def systems(rec,p):
    # The design criteria point to the bearing-wall rows, not the building-frame rows.
    ufc=plain(rec.text('^UFC_'))
    table=ufc.split('A. Bearing Wall Systems',1)[-1][:2300]
    table=table.replace('2-1/2','2.5').replace('2–1/2','2.5')
    if not re.search(r'diaphragms.+?reduced by|reduced by .+?flexible',plain(p.spec),re.I):
        raise ValueError('check overstrength basis')
    out={}
    for key,tag in [('ordinary','Ordinary precast shear walls'),('intermediate','Intermediate precast shear walls'),
                    ('special','Special reinforced concrete shear walls')]:
        match=re.search(tag+r'.{1,68}? (\d+) ([\d.]+) (\d+) (NL|NP) (NL|NP) (NL|NP|\d+)[a-z]?',table,re.I)
        if not match:raise ValueError('missing system '+key)
        R,omega,cd,_,_,limit=match.groups()
        if p.sdc!='D':raise ValueError('review design category')
        allowed=(limit=='NL' or (limit!='NP' and float(limit)>=p.h))
        om=float(omega)-(.5 if float(omega)>=2.5 else 0.)
        # ELF, approximate period of the other-structural-systems row.
        T=.02*p.h**.75
        factor=p.ie/float(R)
        cs=max(min(p.sds,p.sd1/T)*factor,.044*p.sds*p.ie,.01,.5*p.s1*factor if p.s1>=.6 else 0.)
        cf=float(np.clip(cs,.2*p.sds*p.ie,.4*p.sds*p.ie))
        name=key+'_precast'
        out[name]=SimpleNamespace(name=name,R=float(R),om=om,cd=float(cd),cs=cs,cf=cf,T=T,limit=limit,allowed=allowed)
    return out


def register_rates(rec,p):
    rows=rec.book('PROC-')['RATES']
    p.rates={r[1]:number(r[4]) for r in rows if r[1] and type(r[-1]) in (int,float)}
    p.cap=next(number(r[4]) for r in rows if str(r[0]).startswith('CAPITAL CAP'))
    p.plates={r[1]:steel_area(r[2]) for r in rows if r[0] and 'drag strut' in str(r[0]) and r[1] in p.rates}
    p.bars=list(p.plates)
    p.stock={s:(number(sn),number(g)) for s,sn,g in re.findall(
        r'(?m)^(P\d+) .+?\) *([\d.]+) +([\d.]+) *$',p.deck)}
    p.phi=numeric(r'factor design use . = ([\d.]+)',p.deck)
    p.jc={s:(float(a),float(b)) for s,a,b in re.findall(
        r'(?m)^(JC\d+) .+?(\d+) +(\d+) (?:intermediate|special)',p.rpc)}
    p.jc['JC0']=(0.,0.)
    p.base={s:number(a) for s,a in re.findall(r'(?m)^(BA\d+) .+? ([\d.]+) *$',p.rpc)}
    p.wall={s:number(a) for s,a in re.findall(r'(?m)^(WA\d+) .+? ([\d.]+) *$',p.rpc)}
    p.wa_spacing=list(map(int,re.findall(r'(\d+) ft',lookup('available spacings .+? are (.+?)\\.',plain(p.rpc)))))
    p.phic=numeric(r'Use . = ([\d.]+) for shear on',p.rpc)
    p.mech=[(r[0],float(r[2]),float(r[3]),number(r[4])/1000,int(r[5]))
            for r in rec.book('M-601')['RTU SCHEDULE'] if str(r[0]).startswith('RTU-')]
    p.npanel=Counter(row[1] for row in rec.book('PCS-014')['PANEL CASTING'] if row[1] in ('N','S','E','W'))
    if len(p.plates)!=4 or not p.stock or not p.base or not p.wall or not p.mech:raise ValueError('catalogues')


def build_geometry(rec,p):
    m=rs.dxf(rec.raw('S-201_.*dxf')).modelspace()
    polygons=lambda name:[Polygon(e.get_points('xy')) for e in m.query('LWPOLYLINE') if e.dxf.layer==name]
    gross=min(polygons('WALL'),key=lambda g:g.area)
    p.openings=polygons('ROOF')
    net=gross
    for o in p.openings:net=net.difference(o)
    p.roof=net
    p.width,p.depth=gross.bounds[2:]
    p.run={'S':p.width,'N':p.width,'W':p.depth,'E':p.depth}
    zone_map={e.dxf.text:tuple(e.dxf.insert)[:2] for e in m.query('TEXT') if e.dxf.text in p.template['deck_zones']}
    p.zones={}
    for k in p.template['deck_zones']:
        found=[g for g in polygons('DECK') if contains_xy(g,*zone_map[k])]
        if len(found)!=1:raise ValueError('zone overlap')
        p.zones[k]=net.intersection(found[0])
    p.area=np.array([v.area for v in p.zones.values()])
    if abs(sum(p.area)-net.area)>.001:raise ValueError('zone area')
    body=p.structure=plain(rec.text('S-201_.*dxf'))
    p.lines={}
    for name in p.template['collector_lines']:
        a=re.search(re.escape(name)+r" \S+ \(([XY])\) [XY] = ([\d.]+)' ([\d.]+)' ([\d.]+)'",body)
        axis=int(a[1]=='Y')
        cross,lo,hi=map(float,a.groups()[1:])
        p.lines[name]=Line((lo,cross)[::1-2*axis],(hi,cross)[::1-2*axis])
    sizes={k:float(v) for k,v in re.findall(r"([\w]+-\d+) [\d.]+'-\d+\" x ([\d.]+)'-",body)}
    p.logs={}
    for r in csv.DictReader(rec.text('ERL-').splitlines()):
        if r['wall'] not in p.run:continue
        k=r['panel']
        a=number(r['erected_start_ft'])
        b=a+number(r['erected_width_ft'])
        p.logs[k]=SimpleNamespace(key=k,wall=r['wall'],a=a,b=b,height=sizes[k],
                                  raised=k.startswith('L-'),note=r['surveyor_note'])
    p.segments=[s for k,v in p.run.items() for s in split_runs(k,v,p.logs,p.h,p.mod)]
    # Consistent gravity weights from the wall moment at the base, per foot of line.
    p.trib=p.top**2/(2*p.h)
    p.parapet=p.panel*(p.trib-p.h/2)
    p.w_mass={k:v*p.trib*p.panel/1000 for k,v in p.run.items()}
    p.roofweight=p.psf*net.area/1000
    p.equipment=sum(w for _,x,y,w,phase in p.mech if phase==1)
    p.W=p.roofweight+p.equipment+sum(p.w_mass.values())
    p.wpx=np.array([p.roofweight+p.equipment+sum(p.w_mass[k] for k in w) for w in ['WE','SN']])
    p.span=np.array([p.depth,p.width])
    p.ka=np.minimum(2.,1+p.span/100)
    p.survey=None
    if len(rec.matches(r'\.ply$'))==1 and rec.matches('^CP_control'):
        try:
            p.survey=survey.inspect(rec,p)
        except (ValueError, KeyError, IndexError, AttributeError, np.linalg.LinAlgError):
            pass  # The basis records a hold for missing or ambiguous control.
    return p



def state(p,erect=False):
    """Geometry, discrete mass and load paths independent of trial material choice."""
    g=SimpleNamespace(erect=erect)
    width=p.fasten if erect else p.width
    g.dims=np.array((width,p.depth))
    g.sides=[Line((0,y),(width,y)) for y in (0,p.depth)]+[Line((x,0),(x,p.depth)) for x in (0,width)]
    def owner(x,y):
        zi=np.full(len(x),-1)
        for i,z in enumerate(p.zones.values()):
            zi[contains_xy(z,x,y)]=i
        return zi
    m=g.m=Mesh(width,p.depth,p.step,owner)
    net=p.roof.intersection(box(0.,0.,width,p.depth))
    # Keep the specified element selection for stiffness. Integrate the
    # actual deck including slivers beside the stepped opening boundary.
    from roof_load import Overlay
    ends=np.array([v for ln in p.lines.values() for v in (ln.start,ln.end)]).reshape(-1,2).T
    g.overlay=Overlay(m,net,list(p.zones.values()),ends)
    g.bar={}
    g.mapping=[]
    for i,(k,ln) in enumerate(p.lines.items()):
        a,b=[tuple(np.rint(np.minimum(pt,g.dims)/p.step)*p.step) for pt in (ln.start,ln.end)]
        if a==b or (ln.axis==1 and ln.cross>width):continue
        g.bar[k]=Line(a,b)
        g.mapping.append(i)
    g.seat=[]
    g.run=np.zeros(len(p.segments))
    for j,s in enumerate(p.segments):
        if erect and s.wall=='E':continue
        line=g.sides[list(p.run).index(s.wall)]
        if s.a>=line.length:continue
        ids,t=m.along(line)
        g.run[j]=min(s.b,line.length)-s.a
        v=consistent(t,s.a,s.a+g.run[j])/(s.b-s.a)
        g.seat.extend((j,line.axis,w,node) for node,w in zip(ids,v) if w>0)
    # Section reductions for all zones. An empty zone is inactive at that stage.
    sections=[]
    g.which=[]
    for i in range(len(p.zones)):
        for axis in (0,1):
            sel=m.zone==i
            for line in np.unique(m.ij[sel,axis]):
                mask=sel&(m.ij[:,axis]==line)
                sections.append(mask/mask.sum())
                g.which.append(i)
    from scipy.sparse import csr_matrix
    g.sec=csr_matrix(np.array(sections))
    g.keys=[(0,'erection'),(1,'erection')] if erect else [(i,j) for j in ('base','future') for i in (0,1)]
    g.mass=np.zeros((len(m.pts),len(g.keys)))
    g.inertial=[]
    g.loads=[]
    if any(k not in (1,2) or not (0<=x<=p.width and 0<=y<=p.depth and w>0)
           for _,x,y,w,k in p.mech):
        raise ValueError('check equipment stage, location and weight')
    for j,(d,phase) in enumerate(g.keys):
        # Work on the actual point coordinates. A seat in an opening needs
        # a support detail before its weight can be assigned to any cell.
        plant=[(x,y,w) for name,x,y,w,k in p.mech
               if x<=width and (k==1 or phase=='future')]
        edges=[]
        sources=[(net.area*p.psf/1000,net.centroid.x,net.centroid.y)]
        sources.extend((w,x,y) for x,y,w in plant)
        for i,side in enumerate(g.sides):
            if side.axis==d or (erect and i==3):continue
            ids,_=m.along(side)
            rate=p.trib*p.panel/1000
            edges.append((ids,rate))
            sources.append((side.length*rate,*((np.asarray(side.start)+side.end)/2)))
        field=inertia.integrate(m,p.psf/1000,edges,plant,g.overlay)
        # Compare with polygon moments, schedule rows and line midpoints.
        total=math.fsum(item[0] for item in sources)
        centre=[math.fsum(t[0]*t[axis] for t in sources)/total for axis in (1,2)]
        if (abs(field.weight.sum()-total)>1.e-7 or
                not np.allclose(field.centre,centre,rtol=0.,atol=1.e-6)):
            raise ValueError('mass centroid differs from project geometry')
        g.inertial.append(field)
        g.loads.append((math.fsum(rate for ids,rate in edges),[(t[1-d],t[2]) for t in plant]))
        g.mass[:,j]=field.weight
    if not erect and not np.allclose(g.mass[:,:2].sum(0),p.wpx):raise ValueError('weight path')
    g.columns=[(d,sign,phase) for d,phase in g.keys for sign in [1,-1]]
    g.unit=np.zeros((m.n,len(g.columns)))
    g.couple=g.unit.copy()
    for j,(d,sign,phase) in enumerate(g.columns):
        mass=g.mass[:,j//2]
        g.unit[d::2,j]=mass
        g.couple[:,j]=g.inertial[j//2].unit_couple*(sign*p.ecc*g.dims[1-d]*mass.sum())
    return g


def rigid_response(m,shear,ea,rhs):
    """Split off 3 rigid motions. Avoid cancellation under 10^7 membrane scaling."""
    from scipy import sparse
    from membrane import strain
    scale=1.e7
    a=m.locate((0,0))
    b=m.locate((m.h*m.nx,0))
    free=np.setdiff1d(np.arange(m.n),[2*a,2*a+1,2*b+1])
    R=np.zeros((m.n,3))
    R[::2,0]=R[1::2,1]=1.
    R[::2,2]=-m.pts[:,1]
    R[1::2,2]=m.pts[:,0]
    K=m.stiffness(shear,ea/scale,soften=scale)
    H=m.kfix@R
    lhs=sparse.bmat([[K[free,:][:,free],sparse.csc_matrix(H[free])],
                     [sparse.csc_matrix(H[free].T),sparse.csc_matrix(R.T@H)]],format='csc')
    y=splu(lhs).solve(np.vstack([rhs[free],R.T@rhs]))
    w=np.zeros_like(rhs)
    w[free]=y[:-3]
    u=w+R@y[-3:]
    error=np.max(abs(K@w+H@y[-3:]-rhs))
    if error>1e-5:raise ValueError('rigid projection residual')
    m.balance(u,rhs)
    grad=np.einsum('i,eis->es',strain()[2],w[m.dof])/m.h
    stress=grad*shear[m.zone,None]*scale
    force=(w[m.second]-w[m.first])*(ea[m.group]/m.h)[:,None]
    return SimpleNamespace(u=u,restoring=u[m.sd]*m.sk[:,None],stress=stress,axial=force,error=error)


@functools.lru_cache(maxsize=4096)
def condensed(widths,t,h,fc,k,solid):
    return coupled.segment(widths,t,h,fc,k,solid)


def support(p,joints):
    values=[]
    for s in p.segments:
        typ,num=joints[s.wall]
        k=p.jc[typ][1]*num
        values.append(condensed(tuple(s.panels),p.t,p.h,p.fc,k,s.solid))
    return values


def segment_matrix(p):
    return np.array([[int(s.wall==wall) for s in p.segments] for wall in p.run])


def flexible(p,g,k,coeff):
    """Use both faces of each cut, plus intermediate point loads and zero-shear locations."""
    if not hasattr(g,'beam_sections'):
        g.beam_sections={}
        g.beam_proofs={}
    n=len(g.columns)
    z=np.zeros((len(p.zones),n))
    t=np.zeros((len(p.lines),n))
    r=np.zeros((len(p.segments),n))
    q=np.zeros((4,n))
    m=g.m
    wmat=segment_matrix(p)
    for col,(d,sig,phase) in enumerate(g.columns):
        if col%2:continue
        x=m.pts[:,1-d]
        span=g.dims[1-d]
        tangent=2*d
        # The partial roof has no return support on its eastern edge. Its
        # flexible idealisation is a cantilever with moment at the west root.
        overhang=g.erect and d==1
        strip=g.overlay.strips[1-d]
        xsec=strip.stations
        breadth=strip.breadth
        if col not in g.beam_sections:
            edge,points=g.loads[col//2]
            fixed='left' if overhang else None
            exact,check=strip.reductions(p.psf/1000,edge,points,fixed)
            # An extension transfers an equivalent couple, so only the end
            # resultants need match this second reduction on the FE mesh.
            fe=beam_cuts.solve(np.arange(0.,span+.01,m.h),x,g.mass[:,col//2],fixed)
            if not np.allclose([*fe.reactions,fe.moments[0]],[*check.reactions,check.moments[0]],
                               rtol=1.e-9,atol=1.e-6):
                raise ValueError('membrane and beam load resultants disagree')
            # Geometry and unit loads are fixed throughout the section
            # search. Prove the peak once before trying steel options.
            if len(xsec)<=181 and len(points)<=160:
                import beam_box
                proof=beam_box.solve(dict(system='beam',fixed=fixed or 'simple',
                    stations=xsec.tolist(),line=(breadth*p.psf/1000+edge).tolist(),
                    points=[list(map(float,t)) for t in points]))
                readings=proof['actions']
                targets={'moment':max(exact.peak),'shear':max(exact.shear),
                         'left':abs(exact.reactions[0]),'right':abs(exact.reactions[1])}
                if not all(row['exact'] and math.isclose(row['absolute'],targets[key],abs_tol=1.e-6,rel_tol=1.e-10)
                           for key,row in readings.items()):
                    raise ValueError('check the section extrema between grid stations')
                g.beam_proofs[col]=readings
            g.beam_sections[col]=exact
        cuts=g.beam_sections[col]
        left,right=np.asarray(cuts.reactions)*coeff
        q[tangent:tangent+2,col]=[left,right]
        for j,F in enumerate([left,right]):
            v=wmat[tangent+j]*k
            if v.sum()>0:r[:,col]+=v*F/v.sum()
        v=np.abs(cuts.shear)*coeff
        mmax=np.asarray(cuts.peak)*coeff
        flow=v/breadth
        np.maximum.at(z[:,col],strip.zone,1000*flow[strip.index])
        for i,(key,ln) in enumerate(p.lines.items()):
            # Chords run in the beam direction. Opening returns see local section demands.
            if ln.axis==d or key not in g.bar or key.startswith('DR-'):continue
            a,b=ln.start[1-d],ln.end[1-d]
            mask=(xsec[1:]>a)&(xsec[:-1]<b)
            if np.any(mask):t[i,col]=max((mmax/breadth)[mask])
    for matrix in (q,z,t,r):matrix[:,1::2]=matrix[:,0::2]
    return dict(zone=z,axial=t,segment=r,wall=q)


def recover(p,g,sol):
    m=g.m
    n=len(g.columns)
    z=np.zeros((len(p.zones),n))
    r=np.zeros((len(p.segments),n))
    t=np.zeros((len(p.lines),n))
    np.maximum.at(z,g.which,g.sec@abs(sol.stress)*1000)
    np.add.at(r,m.index,sol.restoring)
    np.maximum.at(t,np.asarray(g.mapping)[m.group],abs(sol.axial))
    return dict(zone=z,axial=t,segment=abs(r),wall=abs(segment_matrix(p)@r))


def stage(p,g,system,patterns,sections,walls):
    m=g.m
    coeff=system.cf*(p.reduce if g.erect else 1.)
    springs=[(j,d,w*walls[j].k,n) for j,d,w,n in g.seat]
    k=np.array([v.k for v in walls])*g.run/[s.b-s.a for s in p.segments]
    m.prepare(12*p.ea,12*p.ea,g.bar,springs)
    shear=np.array([12*p.stock[s][1] for s in patterns])
    ea=p.steel*np.array([p.plates[sections[i]] for i in g.mapping])
    # Compute responses to translation and rotation bases in one factorization.
    n=len(g.columns)
    rigid=rigid_response(m,shear,ea,coeff*np.hstack([g.unit,g.couple]))
    Ax=np.ones(n)
    for col,(d,sig,phase) in enumerate(g.columns):
        idx=[m.locate((0,0)),m.locate((0,g.dims[1]) if d==0 else (g.dims[0],0))]
        right=2*np.asarray(idx)+d
        drift=abs(rigid.u[right,col]+rigid.u[right,col+n])
        Ax[col]=np.clip((max(drift)/(1.2*drift.mean()))**2,1.,3.)
    for attr in ('u','restoring','stress','axial'):
        a=getattr(rigid,attr)
        setattr(rigid,attr,a[:,:n]+Ax*a[:,n:])
    rhs=coeff*(g.unit+g.couple*Ax)
    semi=m.solve(shear,ea,rhs,verify=True)
    fx=flexible(p,g,k,coeff)
    datasets=(fx,recover(p,g,rigid),recover(p,g,semi))
    out={key:np.maximum.reduce([d[key] for d in datasets]) for key in fx}
    out['travel']=np.array([np.max(abs(semi.u[2*m.along(line)[0]+1-line.axis]),axis=0)
                             for line in g.sides])*12*system.cd/p.ie
    out['drift']=np.array([np.max(abs(semi.u[2*m.along(line)[0]+line.axis]),axis=0)
                            for line in g.sides])*12*system.cd/p.ie
    own=np.zeros_like(out['segment'])
    for j,(d,sig,phase) in enumerate(g.columns):
        for i,s in enumerate(p.segments):
            if (s.wall in 'EW')==bool(d):
                own[i,j]=g.run[i]*p.panel*p.trib/1000*system.cs*(p.reduce if g.erect else 1)
    out['support']=out['segment']+own
    out['direct']=segment_matrix(p)@own
    signed=np.zeros((len(p.segments),n))
    np.add.at(signed,m.index,rigid.restoring)
    return SimpleNamespace(keys=g.columns,ax=Ax,out=out,models=datasets,error=max(semi.error,rigid.error),
                           rigid_signed=signed)


def rigid_check(p,a):
    """Rebuild the limit reactions directly from wall coordinates and applied moments.

    In rigid motion all seats on a given wall line move together in the
    direction of its springs. Only their total stiffness enters each segment.
    Never recover a sign from an envelope or silently set a detached support.
    """
    from rigid_limit import Plate
    records=[]
    for g,stage_result in zip(p.states,a.stages,strict=True):
        on=[]
        springs=[]
        for i,s in enumerate(p.segments):
            line=g.sides[list(p.run).index(s.wall)]
            length=0. if g.erect and s.wall=='E' else max(0.,min(s.b,line.length)-s.a)
            if not length:continue
            k=a.walls[i].k*12*length/(s.b-s.a)
            springs.append((line.axis,line.cross,k))
            on.append(i)
        p0=Plate(springs)
        group='erection' if g.erect else 'complete'
        coeff=a.system.cf*(p.reduce if g.erect else 1.)
        cases=[]
        for j,(d,sign,phase) in enumerate(stage_result.keys):
            mass=g.mass[:,j//2]
            weight=math.fsum(mass)
            center=tuple(math.fsum(u*mass)/weight for u in g.m.pts.T)
            F=coeff*weight
            twist=sign*F*p.ecc*g.dims[1-d]*stage_result.ax[j]
            force=[F if d==0 else 0.,F if d==1 else 0.,twist]
            target=np.zeros(len(p.segments))
            target[on]=p0.reaction(center,force)[0]
            actual=stage_result.rigid_signed[:,j]
            if not np.isfinite(actual).all() or not np.isfinite(target).all():
                raise ValueError('nonfinite support reaction')
            # The signed support totals are a static identity for any stiffness.
            eq=np.asarray([sum(actual[i] for i,s in enumerate(p.segments)
                         if g.sides[list(p.run).index(s.wall)].axis==k) for k in (0,1)])
            if max(abs(eq-force[:2]))>1.e-5:raise ValueError('rigid support equilibrium')
            cases.append(float(max(abs(target-actual))))
        records.append((group,*p0.center,max(cases),len(cases)))
    return records


def corner_work(p,a):
    """Rebuild the selected semi-rigid states after the optimizer has reused its mesh."""
    import virtual_work
    results=[]
    walls=support(p,a.joints)
    for g,prior in zip(p.states,a.stages,strict=True):
        coeff=a.system.cf*(p.reduce if g.erect else 1.)
        rhs=coeff*(g.unit+g.couple*prior.ax)
        springs=[(j,d,w*walls[j].k,n) for j,d,w,n in g.seat]
        m=g.m
        axial=12*p.ea
        shear=[12*p.stock[k][1] for k in a.pat]
        bars=[p.steel*p.plates[a.sections[i]] for i in g.mapping]
        m.prepare(axial,axial,g.bar,springs)
        solved=m.solve(shear,bars,rhs,verify=True)
        for field,v in recover(p,g,solved).items():
            if not np.allclose(v,prior.models[2][field],rtol=1.e-8,atol=1.e-7):
                raise ValueError('semi-rigid response changed during selection')
        results.append(virtual_work.verify(m,solved,rhs,axial,axial,shear,bars,[s[2] for s in springs]))
    return virtual_work.note(results)


def limit_note(p,a):
    rows=rigid_check(p,a)
    return (corner_work(p,a)+'\n\nIndependent check on signed reactions before combining load cases. '
            'At infinite in-plane stiffness, the two translations at the centre of rigidity are the '
            'force components divided by their respective spring totals. Divide torque about this '
            'centre by the sum of stiffness times squared lever arm to recover rotation. '
            'Compare each spring group against the prescribed finite multiplier of 10^7. '
            'The difference includes the remaining membrane flexibility.\n\n'
            '|Stage|Centre X (ft)|Centre Y (ft)|Signed cases|Largest segment difference (kip)|\n'
            '|---|---:|---:|---:|---:|\n'+
            '\n'.join(f'|{name}|{x:.3f}|{y:.3f}|{n}|{r:.4e}|' for name,x,y,r,n in rows))


def combine(p,final,temp):
    out={k:[] for k in final.out}
    ax=[]
    for name,(d,sign,phase,ortho,stage_name) in p.cases.items():
        a=temp if stage_name=='erection' else final
        j=a.keys.index((d,sign,phase))
        h=a.keys.index((1-d,sign,phase))
        ax.append(a.ax[j])
        for k,b in a.out.items():
            val=b[:,j].copy()
            if ortho:val+=.3*b[:,h]
            out[k].append(val)
    return SimpleNamespace(**{k:np.column_stack(v) for k,v in out.items()},ax=np.array(ax),
                           stages=(final,temp),error=max(final.error,temp.error))



def quantities(p,system,patterns,sections,joints,base,anchor):
    rows=[]
    for k,n in p.npanel.items():rows.append(('SFRS',k,system.name,n))
    for k,g,d in zip(p.zones,p.area,patterns):rows.append(('Deck',k,d,float(g)))
    for k,s in zip(p.lines,sections):rows.append(('Steel',k,s,p.lines[k].length))
    for k,L in p.run.items():
        typ,num=joints[k]
        count=sum(len(s.panels)-1 for s in p.segments if s.wall==k)
        if num:rows.append(('Connector',k,typ,num*count))
        rows.append(('Base',k,base[k],p.npanel[k]))
        mark,spacing=anchor[k]
        rows.append(('Wall ties',k,mark,L/spacing))
    return [(fam,item,mark,num,p.rates[mark],num*p.rates[mark]) for fam,item,mark,num in rows]


def wall_anchor(p):
    # Lf runs parallel to the wall being anchored. Keep the 1.4 steel check explicit.
    ka={k:min(1.+L/100,2.) for k,L in p.run.items()}
    fp={k:max(.4*p.sds,.2)*val*p.ie*p.panel*p.trib for k,val in ka.items()}
    return ka,fp


def ratio(a,b):
    if b<=0:return 0. if a<=1e-8 else 1e6
    return a/b


def sizes(p,sys,pat,sections,joints,wall,a):
    a.system=sys
    a.pat=tuple(pat)
    a.sections=tuple(sections)
    a.joints=joints.copy()
    a.walls=wall
    a.ka,a.fp=wall_anchor(p)
    a.panel=np.array([max(q.hold) for q in wall])*a.support.max(1)
    a.joint=np.array([max(abs(q.joint),default=0.) for q in wall])*a.support.max(1)
    a.base={}
    a.anch={}
    a.limits={}
    a.governing={}
    a.depth={}
    a.span={}
    a.stress=a.zone.max(1)/(p.phi*np.array([p.stock[k][0] for k in pat]))
    a.axial_amp=np.array([sys.om if name.startswith('DR-') else 1. for name in p.lines])
    # Lower-bound steel yield assumption. A connected leg and splice check still needs the shop details.
    a.capacity=np.array([.9*(50 if s in p.bars[2:] else 36)*p.plates[s] for s in sections])
    a.steel=a.axial_amp*a.axial.max(1)/a.capacity
    a.story=.015*p.h*12
    a.ratio={'deck':max(a.stress),'steel':max(a.steel)}
    for i,k in enumerate(p.run):
        ids=[j for j,s in enumerate(p.segments) if s.wall==k]
        hold=max(a.panel[ids])
        baselist=sorted(p.base,key=p.rates.get)
        base=a.base[k]=next((v for v in baselist if p.phic*p.base[v]>=1.05*hold),baselist[-1])
        typ,n=joints[k]
        tr=max(a.joint[ids])
        hwa=1.4*a.fp[k]/1000
        # Align the anchor rows with joist seats. Match the subdiaphragm to a 4-bay collector.
        spacing=numeric(r"JOISTS AT ([\d.]+)'-0",p.structure)
        candidates=[(p.rates[mark]*p.run[k]/d,mark,d)
                    for mark in p.wall for d in p.wa_spacing
                    if hwa*d<=p.phic*p.wall[mark] and d%spacing==0 and p.run[k]%d==0]
        if not candidates:raise ValueError('anchor schedule')
        _,mark,d=min(candidates)
        a.anch[k]=(mark,d)
        a.span[k]=4*d
        a.depth[k]=2*d
        drift=max(a.drift[i])
        if k=='E':
            drift=max(d for name,d in zip(p.cases,a.drift[i]) if p.cases[name][4]!='erection')
        limits={'base_anchor':hold/(p.phic*p.base[base]),
                'wall_anchorage':hwa*d/(p.phic*p.wall[mark]),
                'joint_connector':ratio(tr,p.phic*n*p.jc[typ][0]),
                'diaphragm_deflection':max(a.travel[i])/p.travel,
                'story_drift':drift/a.story,
                'subdiaphragm':a.span[k]/(2.5*a.depth[k])}
        a.limits[k]=limits
        a.governing[k]=max(limits,key=limits.get)
        a.ratio[k]=max(limits.values())
    a.costrows=quantities(p,sys,pat,sections,joints,a.base,a.anch)
    a.cost=sum(z[-1] for z in a.costrows)
    a.ratio['cap']=a.cost/p.cap
    a.peak=max(a.ratio.values())
    return a


def evaluate(p,sys,pat,sections,joints):
    if not sys.allowed:raise ValueError('height restriction')
    if sys.name.startswith('special') and any(v[0]!='JC3' for v in joints.values()):
        raise ValueError('joint qualification')
    w=support(p,joints)
    if not hasattr(p,'states'):p.states=state(p),state(p,True)
    a=combine(p,*(stage(p,g,sys,pat,sections,w) for g in p.states))
    return sizes(p,sys,pat,sections,joints,w,a)


def lower_bound(p,sys):
    """Independent cost floor. Omit even mandatory drag steel, ties and joints."""
    return ((p.rates[sys.name]+min(p.rates[k] for k in p.base))*sum(p.npanel.values())
            +sum(p.area)*min(p.rates[k] for k in p.stock)
            +sum(v.length for k,v in p.lines.items() if not k.startswith('DR-'))*min(p.rates[k] for k in p.plates))


def optimise(p,budget=180,margin=.04):
    import random
    rng=random.Random(606)
    visited={}
    tested=[]
    alt={}
    choices=sorted(p.stock,key=p.rates.get)
    simple=[min(p.plates,key=p.rates.get)]*len(p.lines)
    def score(a):
        violation=max(0.,a.peak-1)
        reserve=max(0.,max(a.stress)-(1-margin))+max(0.,a.travel.max()/p.travel-(1-margin))
        return (violation>0,violation,reserve>0,reserve,a.cost,a.peak)
    def attempt(sys,pat,steel,joints):
        key=(sys.name,tuple(pat),tuple(steel),tuple(joints.items()))
        if key not in visited:
            z=evaluate(p,sys,pat,steel,joints)
            visited[key]=z
            tested.append(z)
        return visited[key]
    for sys in p.systems.values():
        bound=lower_bound(p,sys)
        if not sys.allowed or bound>p.cap:
            alt[sys.name]=('SDC/height' if not sys.allowed else 'cost floor',bound)
            continue
        for conn in ([('JC3',1)] if sys.name.startswith('special') else [('JC0',0),('JC1',1),('JC2',1)]):
            for typ in choices:
                z=attempt(sys,[typ]*len(p.zones),simple,{k:conn for k in p.run})
                if conn[0]=='JC0':
                    alt[typ]=(z.cost,max(z.stress),z.travel.max(),z.peak)
    if not tested:raise ValueError('no viable system')
    # Start with individually feasible changes. Reanalyse after every mutation, including price changes.
    for _ in range(budget*5):
        if len(visited)>=budget:break
        pool=sorted(tested,key=score)
        a=pool[0] if rng.random()<.57 else rng.choice(pool[:10])
        pat=list(a.pat)
        steel=list(a.sections)
        joints=a.joints.copy()
        if max(a.steel)>1:
            idx=int(np.argmax(a.steel))
            steel[idx]=p.bars[min(len(p.bars)-1,p.bars.index(steel[idx])+1)]
        elif rng.random()<.10:
            key=rng.choice(list(joints))
            joints[key]=rng.choice([('JC1',1),('JC2',1),('JC0',0)]) if a.system.name.startswith('intermediate') else ('JC3',2)
        else:
            for i in rng.sample(range(len(pat)),rng.choice([1,1,1,2,2,3])):
                pos=choices.index(pat[i])
                jump=1 if a.stress[i]>1-margin or rng.random()<.20 else -1
                pat[i]=choices[max(0,min(pos+jump,len(choices)-1))]
        attempt(a.system,pat,steel,joints)
    best=min(tested,key=score)
    while len(visited)<budget+2*len(p.zones):
        trial=[]
        for i,k in enumerate(best.pat):
            if k==choices[0]:continue
            pat=list(best.pat)
            pat[i]=choices[choices.index(k)-1]
            trial.append(attempt(best.system,pat,best.sections,best.joints))
        update=min([best]+trial,key=score)
        if update is best:break
        best=update
    best.alternatives=alt
    best.n=len(visited)
    best.feasible=sum(z.peak<=1 for z in tested)
    return best
