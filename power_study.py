"""Power design studies driven by IFC axes, conductor tables and current utility data."""
from collections import defaultdict
from dataclasses import dataclass,replace
import math
import re
from types import SimpleNamespace
from recordset import plain,numeric,number,lookup
from path_design import levels,select


def active_revision(rec,key):
    trans=next(iter(rec.book('Transmittal').values()))
    revisions={re.sub(r'\s','',str(r[1])) for r in trans if str(r[0]).lower().startswith(key.lower())
               and str(r[3]).lower().startswith('current')}
    direct=rec.matches('^'+re.escape(key))
    selected=[r for r in direct if any(v.lower() in r.name.lower() for v in revisions)]
    if not selected and len(direct)==1:selected=direct
    if len(selected)!=1:raise ValueError('check transmittal for '+key)
    return selected[0]


def route_model(model):
    """Deduplicate parallel raceways by run. Ignore non-power systems downstream."""
    from ifcopenshell.util.element import get_psets
    from ifcopenshell.util.unit import calculate_unit_scale
    scale=calculate_unit_scale(model)
    by_reference=defaultdict(lambda:defaultdict(list))
    for segment in model.by_type('IfcCableCarrierSegment'):
        ps=get_psets(segment)
        ref=ps['Pset_CableCarrierSegmentTypeCommon']['Reference']
        inches=round(ps['Pset_CableCarrierSegmentTypeConduitSegment']['NominalDiameter']*scale/.0254,6)
        run=segment.Name.rsplit('-',2)[-2]
        axis=next(q for q in segment.Representation.Representations if q.RepresentationIdentifier=='Axis')
        points=[pt.Coordinates for pt in axis.Items[0].Points]
        length=sum(math.dist(a,b) for a,b in zip(points,points[1:]))*scale/.3048
        by_reference[ref][run].append((length,inches))
    return by_reference


@dataclass(frozen=True)
class Path:
    name:str
    parent:str
    dest:str
    volts:float
    load:float
    material:str
    length:float
    ducts:int
    race:float
    emergency:bool
    alternate:bool


def parse(rec):
    import ifcopenshell
    model=ifcopenshell.file.from_string(rec.text(r'\.ifc$'))
    p=SimpleNamespace(rec=rec,model=model,findings=[],criteria=[],installation=plain(rec.text('^IES-')),
                      owner=plain(rec.text(active_revision(rec,'OPR'))),scope=rec.text('^SOW'),
                      guide=plain(rec.text('^FDB-')),solar=plain(rec.text('^PCB-')),
                      one=plain(rec.text(active_revision(rec,'E-601'))),sc=plain(rec.text('^SCB-')))
    p.utility=plain(rec.text(active_revision(rec,lookup(r'utility.*?(UP-\d+) Rev \d+',rec.text('DD-')))))
    p.code=plain(rec.text('UFC_3-520'))
    p.ambient=plain(rec.text('S-001'))
    p.pf=numeric(r'design power factor is ([\d.]+)',p.guide)
    p.fill=numeric(r'must not exceed (\d+) percent of the interior',p.installation)
    p.ordinary=numeric(r'(\d+) percent maximum for feeders',p.installation)
    p.emergency=numeric(r'emergency system to (\d+) percent',p.installation)
    p.combined=numeric(r'(\d+) percent maximum total',p.installation)
    p.life=lookup(r'(\w+-\w+) \(Article 700',p.scope)
    p.copper={}
    for s,r,x,area,a,oc in re.findall(r'(?m)^(\d+(?:/0)?) ([\d.]+) ([\d.]+) ([\d.]+) (\d+) (\d+)\s*$',rec.text('^CDS-')):
        p.copper[s]=SimpleNamespace(size=s,r=float(r),x=float(x),area=float(area),amp=float(a))
    p.races={'EMT':{},'RMC':{},'PVC':{}}
    for l in rec.text('^RDS-').replace('not made','NA').splitlines():
        if re.fullmatch(r'[\d.]+ (?:[\d.]+|NA) (?:[\d.]+|NA) (?:[\d.]+|NA)',l.strip()):
            size,*areas=l.split()
            for mat,a in zip(p.races,areas):
                if a!='NA':p.races[mat][float(size)]=float(a)
    if not p.copper or not all(p.races.values()):raise ValueError('incomplete tables')
    routes=route_model(model)
    p.lines={}
    pattern=(r'\b([\w-]+) (utility transformer secondary|[\w-]+) ([\w-]+) (\d+) ([\d.]+) '
             r'(PVC Schedule \d+|(?:electrical metallic tubing|rigid metal conduit) \((?:EMT|RMC)\))')
    for match in re.finditer(pattern,p.guide):
        key,parent,dest,v,current,material=match.groups()
        runs=routes[key]
        lengths=[sum(l for l,s in items) for items in runs.values()]
        sizes={s for items in runs.values() for l,s in items}
        if len(sizes)!=1 or max(lengths)-min(lengths)>.1:raise ValueError('unequal parallel raceways')
        life=p.life in (parent,dest)
        alt=parent.startswith('GEN-')
        mat=lookup('(EMT|RMC|PVC)',material)
        if key in p.lines:raise ValueError('repeated feeder')
        p.lines[key]=Path(key,parent,dest,int(v),float(current),mat,round(max(lengths),5),
                          len(runs),sizes.pop(),life,alt)
    if not p.lines or len(set(c.dest for c in p.lines.values() if not c.alternate))<2:raise ValueError('topology')
    topology(p)
    return p


def topology(p):
    """Resolve both independent sources by destination before inheriting duty."""
    primary={c.dest:k for k,c in p.lines.items() if not c.alternate}
    if len(primary)!=sum(not c.alternate for c in p.lines.values()):
        raise ValueError('more than one normal feed')
    p.parents={}
    p.backup={}
    for k,c in p.lines.items():
        if c.alternate:
            if c.dest not in primary or primary[c.dest] in p.backup or c.parent in primary:
                raise ValueError('unresolved independent standby feed')
            p.backup[primary[c.dest]]=k
        elif c.parent=='utility transformer secondary':
            p.parents[k]=None
        elif c.parent in primary:
            p.parents[k]=primary[c.parent]
        else:raise ValueError('unresolved source')
    p.order=levels(p.parents)
    for k in p.order:
        line=p.lines[k]
        emergency=(p.life in (line.parent,line.dest) or
                   (p.parents[k] is not None and p.lines[p.parents[k]].emergency))
        p.lines[k]=replace(line,emergency=emergency)
        if k in p.backup:
            alt=p.lines[p.backup[k]]
            if alt.volts!=line.volts:raise ValueError('transfer voltage mismatch')
            p.lines[alt.name]=replace(alt,emergency=emergency)


def check_feeder(p,c,s,n,race):
    wire=p.copper[s]
    order=list(p.copper)
    eg=order[order.index(s)-1] if s.isdigit() and int(s)>=250 else s
    occupied=4*wire.area+p.copper[eg].area
    fill=100*occupied/p.races[c.material][race]
    vd=math.sqrt(3)*c.load*(wire.r*p.pf+wire.x*math.sqrt(1-p.pf**2))*c.length/(1000*n)
    return dict(feeder=c.name,route_length_ft=c.length,sets=n,size=s,raceway_in=race,vd_pct=100*vd/c.volts,
                fill_pct=fill,allowable_ampacity_a=wire.amp*n,egc_size=eg,material=c.material,
                limit_pct=p.emergency if c.emergency else p.ordinary,design_a=c.load,
                model_raceway_in=c.race,model_runs=c.ducts)


def design_feeders(p):
    p.feed={}
    catalog={}
    for k,c in p.lines.items():
        choices=[]
        for race in sorted(size for size in p.races[c.material] if size>=c.race):
            for n in range(1,c.ducts+1):
                for s in p.copper:
                    if n>1 and s.isdigit() and int(s)<250:continue
                    r=check_feeder(p,c,s,n,race)
                    if r['allowable_ampacity_a']<c.load or r['vd_pct']>r['limit_pct'] or r['fill_pct']>p.fill:continue
                    choices.append(r)
            if choices:break
        if not choices:raise ValueError('no eligible feeder for '+k)
        catalog[k]=sorted(choices,key=lambda r:(r['sets'],r['size']))
    # Keep the smallest admissible race for each run. Minimize the sum of
    # installed conductor envelope area times length, not copper mass or price.
    metrics={k:[(r['vd_pct'],r['sets']*r['route_length_ft']*
                 (4*p.copper[r['size']].area+p.copper[r['egc_size']].area)) for r in rows]
             for k,rows in catalog.items()}
    chosen=select(p.parents,p.backup,metrics,p.combined)
    for k,c in p.lines.items():
        b=catalog[k][chosen[k]]
        p.feed[k]=b
        if b['raceway_in']!=c.race:
            p.findings.append((p.rec.one(r'\.ifc$').name,'Feeder '+k+' / IFC cable carrier',
                f'The {c.race:g} in {c.material} run has no feasible copper selection for '
                f'{c.load:g} A within fill and voltage limits at {c.length:.2f} ft.',
                f'Increase to {b["raceway_in"]:g} inch {c.material}, the smallest feasible size. '
                'Issue model correction to the Contracting Officer before installation.'))
        old=re.search(r'FEEDER '+re.escape(k)+r': (?:\((\d+)\) SETS )?4-#([\d/]+) CU',p.one)
        if old and old[2] in p.copper:
            q=check_feeder(p,c,old[2],int(old[1] or 1),c.race)
            cases=[]
            if q['fill_pct']>p.fill:cases.append(f'fill {q["fill_pct"]:.2f}%')
            if q['vd_pct']>q['limit_pct']:cases.append(f'drop {q["vd_pct"]:.3f}%')
            if q['allowable_ampacity_a']<c.load:cases.append(f'{q["allowable_ampacity_a"]:g} A capacity')
            if q['sets']>c.ducts:cases.append('too many parallel sets')
            if cases:p.findings.append((active_revision(p.rec,'E-601').name,'Feeder '+k,
                 'Preliminary selection fails on '+', '.join(cases),
                 f'Use {b["sets"]} set(s) of size {b["size"]} in {b["raceway_in"]:g} in {c.material}.'))
    def upstream(k,alternate=False):
        if k not in p.lines:return 0
        c=p.lines[k]
        if alternate:
            c=next((x for x in p.lines.values() if x.alternate and x.dest==c.dest),c)
        return p.feed[c.name]['vd_pct']+upstream(p.parents.get(c.name),alternate)
    for k,r in p.feed.items():
        r['normal_chain_pct']=None if p.lines[k].alternate else upstream(k)
        r['max_chain_pct']=max(upstream(k),upstream(k,True))
        r['total_headroom_pct']=p.combined-r['max_chain_pct']
        r['branch_budget_pct']=max(0.,min(r['total_headroom_pct'],p.ordinary))
        r['remaining_scope']='Allow for unmodeled downstream branch circuits before release'
    return p.feed


def complex_z(magnitude,xr):
    return magnitude*complex(1,xr)/math.hypot(1,xr)


def faults(p):
    utility=p.utility
    primary=numeric(r'primary ([\d.]+) MVA',utility)
    ratio=numeric(r'MVA, X/R = ([\d.]+)',utility)
    kva=numeric(r'([\d.]+) kVA, \d+Y/',utility)
    z=numeric(r'Z = ([\d.]+) %',utility)
    xr=numeric(r'%, X/R = ([\d.]+)',utility)
    initial=complex_z(1/(primary*1e6),ratio)+complex_z(z/100/(kva*1e3),xr)
    dry={k:complex_z(float(z)/100/(float(va)*1e3),float(r)) for k,va,z,r in
         re.findall(r'(?m)^(T-\w+) ([\d.]+) ([\d.]+) ([\d.]+)',p.rec.text('^SCB-'))}
    standard={int(v):[int(s) for s in levels.split(', ')] for v,levels in
              re.findall(r'(\d+) V equipment (\d+(?:, \d+)*)',p.sc)}
    floors={208:numeric(r'less than (\d+) kA symmetrical interrupting rating for voltages 240',p.code),
            480:numeric(r'(\d+) kA symmetrical interrupting rating for 480',p.code)}
    upstream={}
    motors=defaultdict(float)
    factor=numeric(r'Add (\d+) times the full-load',p.sc)
    for block in p.one.split('FEEDER ')[1:]:
        f=re.match(r'([\w-]+):',block)
        amps=re.search(r'MOTOR LOADS.*?TOTAL FLA ([\d.]+) A',block)
        if f and amps and f[1] in p.parents and p.lines[f[1]].volts==480:
            k=f[1]
            while k in p.parents and p.lines[k].volts==480:
                motors[k]+=factor*float(amps[1])/1000
                k=p.parents[k]
    buses=[]
    for k in p.order:
        c=p.lines[k]
        feeder=p.feed[k]
        wire=p.copper[feeder['size']]
        path=complex(wire.r,wire.x)*c.length/(1000*feeder['sets'])
        # Store impedance divided by V^2. The resulting 1/VA quantity simply adds
        # through all ideal turns ratios, including nonstandard secondary voltages.
        source=initial if p.parents[k] is None else upstream[p.parents[k]]
        upstream[k]=source+dry.get(c.parent,0)+path/c.volts**2
        if c.dest in dry:continue
        zz=upstream[k]*c.volts**2
        fault=c.volts/(math.sqrt(3)*abs(zz))/1e3
        total=fault+motors[k]
        rating=next(x for x in standard[c.volts] if x>=max(total,floors[c.volts]))
        buses.append(dict(bus=c.dest,voltage_v=c.volts,available_fault_ka=total,specified_rating_ka=rating,
                          source_ka=fault,motors_ka=motors[k],r_ohm=zz.real,x_ohm=zz.imag))
    p.fault=buses
    p.findings.append((p.rec.one('^SCB-').name,'Table 2, preliminary results',
        'Outdated transformer and source data. The method is retained under DD-03.',
        f'Use {primary:g} MVA supply and {kva:g} kVA utility transformer, Z {z:g}%. '
        'Replace the totals and ratings with the ShortCircuit schedule.'))
    return buses


def steps(p):
    gen=plain(p.rec.text('^GEN-'))
    gsb=plain(p.rec.text('^GSB-'))
    transient=lookup(r'10\.7 Generator performance(.+)',p.installation)
    p.dip=numeric(r'dip must not exceed (\d+) percent',transient)
    p.recovery=numeric(r'rated voltage within (\d+) seconds',transient)
    p.gen_kw=numeric(r'Rating, standby ([\d.]+) kW',gen)
    p.gen_kva=numeric(r'Rating, standby [\d.]+ kW / ([\d.]+) kVA',gen)
    p.gen_pf=numeric(r'Rated power factor ([\d.]+)',gen)
    p.xd=numeric(r'saturated\) ([\d.]+) per unit',gen)
    p.tc=numeric(r'recovery, seconds\) = ([\d.]+)',gsb)
    p.slope=numeric(r'\+ ([\d.]+) x dip',gsb)
    loads=p.rec.book('M-601')['Generator transfer loads'][1:]
    demand={q[0]:(q[4],q[5]) for q in loads}
    first={q[0] for q in loads if q[2]==p.life}
    if not first or len(demand)!=len(loads):
        raise ValueError('missing priority or duplicate tag')
    from pickup import plan,number
    machine=number(p.gen_kva)/number(p.xd)
    maximum=number(p.gen_kw)/number(p.gen_pf)
    schedule=plan(demand,first,source=machine,kva=maximum,dip=p.dip,
                  intercept=p.tc,slope=p.slope,seconds=p.recovery)
    p.steps=[]
    for step,(ids,x,before,dip,t) in enumerate(schedule,1):
        after=before+sum(number(demand[k][0]) for k in ids)
        p.steps.append(dict(step=step,loads=', '.join(ids),step_kva_start=float(x),
                            voltage_dip_pct=float(dip),recovery_s=float(t),
                            prior_running_kva=float(before),total_running_kw=float(number(p.gen_pf)*after)))
    return p.steps
