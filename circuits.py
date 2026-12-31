"""Trace tie-in bounded circuits from vector drawings through plant and testing schedules.

The data contract is deliberately narrow. Unsupported units, missing duties,
unresolved links or contradictory tests must not be silently filled in.
"""
from collections import defaultdict
import csv
import io
import math
import re
from hydraulics import Pipe,Pump,envelopes,rinses,product_dose
from recordset import plain,lookup,numeric,number,pages

COLLECT=[r'^task\.md$',r'^M-(?:60\d|ISO|PID)',r'^(?:CX|VD|SI|SW|RFI|TR)-',
         r'^(?:01_91|23_21|23_25|UFC_3-230|40_CFR_403|29_CFR_1910|DOE-HDBK|E-701|C-101)']


def first(book):
    return next(iter(book.values()))


def named(rows,fields):
    # Match each issued column to a unique heading, independent of order.
    header=[plain(t).lower() for t in rows[0]]
    keys={}
    for key,prefix in fields.items():
        matches=[i for i,h in enumerate(header) if h.startswith(prefix.lower())]
        if prefix.lower() in header:matches=[header.index(prefix.lower())]
        if len(matches)!=1:raise ValueError('incompatible column '+prefix)
        keys[key]=matches[0]
    return [{k:r[i] for k,i in keys.items()} for r in rows[1:] if r[0] is not None]


def parse_duty(v):
    pressure,flow=map(number,re.search(r'Pressure drop, clean\s+([\d.]+) ft.*?flow of ([\d.]+) gpm',plain(v),re.I).groups())
    return pressure,flow


def read_skids(rec,rough,temp):
    delivery=plain(rec.text('^SI-.*Skid'))
    inventory=plain(rec.text('^SW-.*Construction_Water'))
    units=dict.fromkeys(re.findall(r'\bFS-\d+-[A-Z]\b',inventory))
    hose=numeric(r'supply plus return ([\d.]+) ft',temp)
    for f in rec.matches(r'^VD-.*FlushSkid.*pdf$'):
        text=rec.text(f)
        code=lookup(r'\b(FS-\d+)\b',text)
        curve=tuple((number(x),number(y)) for x,y in re.findall(
            r'(?m)^[ \t]*([\d.]+)[ \t]+([\d.]+)[ \t]*$',text))
        diameter=numeric(r'hose connection ([\d.]+) in',text)
        power=numeric(r'connected load ([\d.]+) kW',text)
        price=numeric(r'Rental rate \$([\d,.]+)',text)
        if not curve or any(y[0]<=x[0] or y[1]>x[1] for x,y in zip(curve,curve[1:])):
            raise ValueError('nonmonotone pump data')
        for u in units:
            if u.rsplit('-',1)[0]!=code:continue
            delayed=re.search(re.escape(u)+r' will be delivered[^.]+?hour (\d+)',delivery,re.I)
            units[u]=Pump(u,curve,Pipe('hose',diameter,hose,1,0,rough),power,price,
                          int(delayed[1]) if delayed else 0)
    if not units or not all(units.values()):raise ValueError('incomplete pump supply record')
    return units


def tie_groups(rec):
    pipes=named(first(rec.book('^M-.*Pipe_Schedule')),{
       'id':'line no','material':'material','diameter':'inside diameter (in)','legs':'parallel legs',
       'length':'length per leg (ft)','eq':'fittings and valves sum l/d','sheet':'p&id'})
    plant=named(first(rec.book('^M-.*Equipment_Schedule')),{
       'id':'tag','desc':'description','volume':'hold-up volume (gal)','surface':'wetted','dp':'pressure drop',
       'flow':'rated flow','limit':'max allowable pressure','temp':'max temperature','particle':'max particle',
       'rating':'pressure rating','bypass':'isolation','sheet':'p&id'})
    valves=named(first(rec.book('^M-.*Tie-In_Schedule')),{
       'tag':'tag','id':'circuit designation','loc':'tie-in location','sheet':'p&id','desc':'circuit description'})
    ties={r['tag']:r for r in valves}
    line={str(r['id']):r for r in pipes}
    equipment={r['id']:r for r in plant}
    groups={}
    # Traverse each drawing's ordered tag groups, ending at the two tie-ins.
    for f in rec.matches(r'^M-PID.*dxf$'):
        tags=rec.text(f).splitlines()
        lines=[]
        components=[]
        endpoints=[]
        for tag in map(str.strip,tags):
            symbol=re.search(r'-PCW-(\d+)-',tag)
            if symbol and symbol[1] in line:
                lines.append(symbol[1])
            if tag in equipment:components.append(tag)
            if tag not in ties:continue
            endpoints.append(tag)
            if len(endpoints)<2:continue
            meta=ties[tag]
            cid=meta['id']
            if (not lines or cid in groups or any(ties[t]['id']!=cid for t in endpoints) or
                    not f.name.startswith(meta['sheet'])):
                raise ValueError('inconsistent drawing boundaries')
            groups[cid]=dict(loc=meta['loc'],ties=endpoints,lines=[line[x] for x in lines],
                             equipment=[equipment[x] for x in components],sheet=meta['sheet'])
            lines,components,endpoints=[],[],[]
    for key,source in [('lines',line),('equipment',equipment)]:
        used=[str(x['id']) for g in groups.values() for x in g[key]]
        if sorted(used)!=sorted(source):raise ValueError('missing or duplicated '+key)
    if sorted(ties)!=sorted(t for c in groups.values() for t in c['ties']):
        raise ValueError('incomplete valve coverage')
    for f in rec.matches(r'^M-ISO.*dxf$'):
        for block in re.split(r'(?m)(?=^\w+\s+PCW\s+)',rec.text(f)):
            if not block.strip():continue
            cid=block.split()[0]
            if cid not in groups:continue
            def elev(s):
                m=re.search(s+r'''\s*([+-]?\d+)'[- ]([\d.]+)"''',block)
                return int(m[1])+number(m[2])/12
            groups[cid].update(lift=elev(r'HIGH POINT EL\.')-elev(r'TIE-IN EL\.'),
                               drain=lookup(r'DRAIN\s+(\S+)',block),iso=f.name.split('_')[0])
    return dict(sorted(groups.items()))


def tests(rec,groups,piping):
    ratio,rated,floor,mins=map(float,re.search(
        r'at ([\d.]+) times the system operating pressure of ([\d.]+) psig,.*?less than ([\d.]+) psig,.*?less than ([\d.]+) minutes',
        plain(piping)).groups())
    psi=max(ratio*rated,floor)
    files={f.name.split('_')[0]:f for f in rec.matches(r'^TR-.*pdf')}
    log=csv.DictReader(io.StringIO(rec.text('^CX-.*Hydrostatic.*csv')))
    records={r['circuit_tie_in']:r for r in log}
    for cid,g in groups.items():
        key=next((k for k in records if all(t in k for t in g['ties'])),None)
        r=records.get(key,{})
        chart=r.get('chart_record','')
        accepted=False
        if chart in files and r.get('result','').upper()=='PASS':
            evidence=plain(rec.text(files[chart],ocr=True))
            accepted=(all(tag in evidence for tag in g['ties']) and
                      numeric(r'applied: ([\d.]+) psig',evidence)>=psi and
                      numeric(r'Hold: ([\d.]+) minutes',evidence)>=mins and
                      r['test_date'] in evidence and 'no loss' in evidence.lower() and
                      'leakage: none' in evidence.lower())
        g.update(accepted=accepted,chart=chart,psi=psi,hydro=mins/60)
        if any(psi>e['rating'] for e in g['equipment']):raise ValueError('test exceeds component rating')


def trace(rec):
    spec=plain(rec.text('^23_25_'))
    piping=rec.text('^23_21_')
    ufc=plain(rec.text('^UFC_3-230-'))
    temp=rec.text('^VD-.*Hose')
    rough={k:numeric(k+r'[^0-9]+(0\.\d+)',piping)
           for k in ('Carbon steel, new','Galvanized steel, new','Copper, drawn','Temporary lay-flat flush hose')}
    pumps=read_skids(rec,rough['Temporary lay-flat flush hose'],temp)
    screen=parse_duty(temp)
    groups=tie_groups(rec)
    tests(rec,groups,piping)
    viscosity=numeric(r'kinematic viscosity ([\d.e+-]+) ft',spec)
    base=numeric(r'sufficient water velocity \(([\d.]+) feet per second',ufc)
    speed_s,speed_b=map(float,re.search(
        r"namely ([\d.]+) ft/s for .*? and ([\d.]+) ft/s otherwise",spec).groups())
    panels=named(first(rec.book('^SW-.*Power')),{'name':'tie-in','power':'available kw'})
    power={p['name']:p['power'] for p in panels}
    for cid,g in groups.items():
        pipes=[]
        for r in g['lines']:
            e=next(v for k,v in rough.items() if r['material'].lower().startswith(k.split(',')[0].lower()))
            pipes.append(Pipe(str(r['id']),r['diameter'],r['length'],int(r['legs']),r['eq'],e))
        bank=' '.join(e['desc'] for e in g['equipment']).lower()
        limited=any(q in bank for q in ['plate-and-frame','plate heat exchanger','cold-plate'])
        speed=max(base,speed_s if limited else speed_b)
        flush=sum(p.volume for p in pipes)
        total=flush+sum(e['volume'] for e in g['equipment'])
        bypass=[]
        restrictions=[]
        for e in g['equipment']:
            if e['bypass'].lower().startswith('no bypass'):
                flush+=e['volume']
                restrictions.append((e['dp'],e['flow'],e['limit']))
            else:bypass.append(e['id'])
        capacity=power[g['loc']]
        choices=envelopes(pipes,list(pumps.values()),restrictions,g['lift'],viscosity,speed,screen,capacity)
        if not choices:raise ValueError('no hydraulic envelope '+cid)
        g.update(volume=flush,system=total,bypass=bypass,options=choices,kw=capacity,
                 speed=speed,bank=bank,pipes=pipes)
    return groups,pumps



def standard(rec):
    u=plain(rec.text('^UFC_3-230-'))
    project=plain(rec.text(r'^23_25_'))
    spec=lookup(r'(SECTION \d+ \d+ \d+)',project)
    criteria=lookup(r'\b(UFC \d+-\d+-\d+),',project)
    lab=plain(rec.text(r'^SW-.*Analysis',ocr=True))
    conduct=numeric(r'conductance \([^)]+\) ([\d.]+)',lab)
    ph=numeric(r'pH \(units\) ([\d.]+)',lab)
    hardness=numeric(r'hardness \([^)]+\) ([\d.]+)',lab)
    degrees=numeric(r'Temperature at sampling \([^)]+\) ([\d.]+)',lab)
    # Compare independent rasterizations, rejecting uncertain OCR numerals.
    # This screening decision is valid only for the current laboratory lot.
    from collections import Counter
    ions=Counter()
    for scale in (2.,4.,4.5):
        trial=pages(rec.raw(r'^SW-.*Analysis'),limit=1,ocr=True,scale_factor=scale)[0]
        try:
            cl,so4=[numeric(k+r' \([^)]+\) ([0-9]+(?:\.[0-9]+)?)\s',trial) for k in ('Chloride','Sulfate')]
        except ValueError:continue
        ions[cl,so4]+=1
        if ions[cl,so4]>=2:break
    if not ions or max(ions.values())<2:raise ValueError('recheck laboratory ions')
    (cl,so4),_=ions.most_common(1)[0]
    nitrite_limit=numeric(r'\(CL\s*\+\s*SO4\)\s*concentrations?\s*>\s*(\d+)\s*ppm',u)
    if not ('Table 6-2 Selection Guidelines' in u and 'paragraph text' in project):
        raise ValueError('treatment selection authority not identified')
    polymer=tuple(map(number,re.search(r'addition of about ([\d.]+) to ([\d.]+) ppm of active polymer',u,re.I).groups()))
    contact=numeric(r'circulate \(for (\d+) hours\) a sufficient amount',u)
    circulate=numeric(r'circulate for (\d+) minutes\. e\. Take a sample',u)/60
    ratio,tol,lower,upper=map(number,re.search(
        r'conductivity ±([\d.]+) percent.{0,9}pH ±([\d.]+) pH units from ([\d.]+) to ([\d.]+)\.',u,re.I).groups())
    lo=max(ph-tol,lower)
    hi=min(ph+tol,upper)
    if lo>hi:raise ValueError('empty rinse control band')
    # A PDF text layer sometimes loses the superscript boundary in 10^n.
    closed=lookup(r'Table 6-3 Microbiological Control Guidelines for Closed Water Systems (.{0,220}Total aerobic bacteria .{1,40})',u)
    exponent=lookup(r'Total aerobic bacteria\s*<\s*10\s*\^?\s*(\d)\b',closed)
    maintenance=lookup(r'6-2\.2\.5 Polysilicate-Azole Treatment Program\.(.+?)6-2\.3',u)
    silica=tuple(map(number,re.search(r'polysilicate level of (\d+) to (\d+) ppm',maintenance).groups()))
    service=tuple(map(number,re.search(r'pH of ([\d.]+) to ([\d.]+)\.',maintenance).groups()))
    soft=numeric(r'hardness is over ([\d.]+) ppm',maintenance)
    azole=numeric(r'minimum of (\d+) ppm of tolyltriazole',maintenance)
    def film(name):
        return list(map(number,re.search(name+r' (\d+)-(\d+) (?:ppm|days) as \w+ ([\d.]+)-([\d.]+) (\d+)-(\d+) days',u,re.I).groups()))
    silica_film=film('Polysilicate')
    azole_film=film('Tolyl?triazole')
    vendor=plain(rec.text('^VD-.*ColdPlate'))
    service_limit=numeric(r'pH in service [\d.]+ to ([\d.]+)',vendor)
    if 'aluminum' not in maintenance.lower():raise ValueError('check treatment recommendation')
    data=dict(doc=criteria,spec=spec,conduct=conduct,ph=ph,hardness=hardness,soft=soft,
         chloride=cl,sulfate=so4,nitrite_limit=nitrite_limit,
         temperature=degrees,polymer=polymer[0],contact=contact,circulate=circulate,
         cond_max=conduct*(1+ratio/100),rinse_ph=[lo,hi],ph_window=[lower,upper],ph_tolerance=tol,
         bacteria=10**int(exponent),silica=silica,service=service,azole=azole,
         silica_film=silica_film,azole_film=azole_film,service_limit=service_limit,
         density=numeric(r'density of ([\d.]+) lb/gal',project),
         mixing=[number(x) for x in re.findall(r'eta = ([\d.]+) for',project,re.I)])
    if len(data['mixing'])!=2:raise ValueError('displacement classes')
    return data


def treat(rec,groups,criteria):
    """Use a compatible silicate program, keeping addition and residual distinct."""
    c=criteria
    quote=rec.book('^VD-.*Chemicals')
    products=named(first(quote),{
        'code':'product code','label':'product','role':'function','species':'active species',
        'fraction':'active content','density':'density','pack':'package quantity','unit':'unit',
        'price':'price per','lead':'lead time','application':'application rate'
    })
    notes=plain(' '.join(str(row[1]) for row in quote['Notes'] if row[1]))
    def select(role,needle=''):
        found=[row for row in products if row['role']==role and needle in row['label'].lower()]
        if len(found)!=1:raise ValueError('ambiguous chemical selection '+role)
        return found[0]
    for cid,g in groups.items():
        surface=' '.join(e['surface'] for e in g['equipment'])
        wetted=surface.replace('aluminium fin (dry)','').lower()
        materials=wetted+' '+' '.join(str(x['material']).lower() for x in g['lines'])
        copper='copper' in materials
        aluminium=bool(re.search('alumin(i)?um',materials))
        zinc='galvanized' in materials
        cleaner=select('cleaner','neutral' if aluminium or zinc else 'alkaline')
        inhibit=select('inhibitor','polysilicate')
        azole=select('azole')
        pd=select('dispersant')
        code=re.escape(cleaner['code'])
        spent,spentph=map(number,re.search(code+r'(?: cleaning solution has a typical conductivity of|,) ([\d,]+) microS/cm and a pH of ([0-9.]+)[;.]',notes,re.I).groups())
        eta=c['mixing'][0 if any(q in g['bank'] for q in ('cold-plate manifold bank','coil bank')) else 1]
        n,endpoint=rinses(spent,c['conduct'],c['cond_max'],eta)
        steps=[]
        f=c['silica_film']
        az=c['azole_film']
        m=c['silica']
        pH1=(max(f[2],az[2] if copper else f[2]),min(f[3],az[3] if copper else f[3]))
        pH2=(max(c['service'][0],pH1[0]),min(c['service'][1],pH1[1],c['service_limit']))
        days=max(f[4],az[4] if copper else f[4])
        if max(pH1[0],pH2[0])>min(pH1[1],pH2[1]) or m[0]<f[0]:raise ValueError('incompatible treatment')
        program='Polysilicate-Azole'
        def step(stage,product,target,ph,ref,added=None,qty=None):
            if qty is None:
                qty=product_dose(target if added is None else added,c['density'],g['system'],
                            product['fraction']/100,product['density'] if product['unit']=='gal' else 1.)
            steps.append(dict(circuit_id=cid,stage=stage,
                  program=program if stage!='CHEM_CLEAN' else 'pre-operational cleaning',
                  product_id=product['code'],active_species=product['species'] or '',
                  target_ppm=target,basis_volume_gal=round(g['system'],6),product_quantity=round(qty,8),
                  product_unit=product['unit'],packages=math.ceil(qty/product['pack']),
                  ph_target_lo=ph[0],ph_target_hi=ph[1],hold_days=days if stage=='PASSIVATE' else '',
                  source_doc='VD-06' if target=='' else c['doc'],source_clause=ref))
        rate=numeric(r'([\d.]+) gal per',cleaner['application'])
        denominator=numeric(r'per ([\d,]+) gal',cleaner['application'])
        step('CHEM_CLEAN',cleaner,'',(spentph,spentph),'Note 4a',qty=rate*g['system']/denominator)
        step('CHEM_CLEAN',pd,c['polymer'],(spentph,spentph),'5-3.6')
        step('PASSIVATE',inhibit,f[0],pH1,'Table 5-15')
        if copper:step('PASSIVATE',azole,max(c['azole'],az[0]),pH1,'Table 5-14')
        step('FINAL_FILL',inhibit,m[0],pH2,'6-2.2.5',added=m[0]-f[0])
        if copper:
            # Include the target even when the retained azole needs no addition.
            step('FINAL_FILL',azole,c['azole'],pH2,'6-2.2.5',added=max(0,c['azole']-az[0]))
        metals={}
        for name,exists in [('zinc',zinc),('copper',any('copper' in r['material'].lower() for r in g['lines']))]:
            if exists:
                tail=notes.split('total '+name+' taken up')[1].split('on other circuits')[0]
                metals[name]=numeric(r'([\d.]+) mg/L for '+code,tail)
        g.update(copper=copper,aluminium=aluminium,zinc=zinc,spent=spent,spentph=spentph,eta=eta,
                 n=n,endpoint=endpoint,chem=steps,hold=days*24,metals=metals)
    return {r['code']:r for r in products}



def allocation(rec):
    water=plain(rec.text('^SW-.*Construction_Water'))
    changes=rec.text('^SI-.*Water')
    reply=rec.text('^RFI-.*Discharge')
    issue=rec.matches('^SW-.*Discharge')
    originals=[f for f in issue if not re.search(r'_Rev\w+',f.name,re.I)]
    amendments=[f for f in issue if f not in originals]
    if len(originals)!=1 or len(amendments)!=1:raise ValueError('check discharge permit revisions')
    base=plain(rec.text(originals[0],ocr=True))
    amendment=plain(rec.text(amendments[0],ocr=True))
    if not ('supersedes' in amendment and 'remain in force' in amendment):
        raise ValueError('check permit scope')
    price=tuple(map(number,re.findall(r'\$([\d.]+) per 1,000',water)))
    limits={}
    for line in changes.splitlines():
        day=re.search(r'Project day (\d+)',line)
        if day:
            limits[int(day[1])]=(0 if 'No metered' in line else numeric(r'reduced to ([\d,]+) gallons',line))
    lo,hi=map(number,re.search(r'pH ([\d.]+) to ([\d.]+) units',base).groups())
    metal={k:numeric(k+r', total ([\d.]+) mg/L',base) for k in ('zinc','copper','molybdenum')}
    solids=numeric(r'Total suspended solids ([\d.]+) mg/L',base)
    milestones=first(rec.book('^CX-.*Milestones'))
    deadlines={r[0]:r[2]*24 for r in milestones[1:]}
    def date(what):
        return next(deadlines[r[0]] for r in milestones[1:] if what in r[1].lower())
    return dict(meter=numeric(r'limited by the utility agreement to ([\d,]+) gallons',water),
                supplemental=numeric(r'trucked in, up to ([\d,]+) gallons',water),
                exceptions=limits,rates=price,shift_price=numeric(r'at \$([\d.]+) per shift',water),
                haul=numeric(r'facility at \$([\d.]+)',reply),
                discharge=numeric(r'Volume charge \$([\d.]+)',amendment),
                manhole=lookup(r'manhole ([A-Z\d-]+)',amendment),
                cap=numeric(r'authorization ([\d,]+) gallons',amendment),
                old_cap=numeric(r'authorization ([\d,]+) gallons',base),metals=metal,solids=solids,
                temp=numeric(r'Temperature not to exceed ([\d.]+)',base),ph_range=(lo,hi),
                valid=lookup(r'Revision ([A-Z]) issued',amendment),test_due=date('hydrostat'),
                clean_due=date('chemical clean'),hold_due=date('film formation'),due=date('turned over'))


def split_time(a,b,period):
    """Yield the exact occupied fraction of each touched period."""
    if b<=a:raise ValueError('nonpositive occupancy')
    for day in range(math.floor(a/period),math.ceil(b/period)):
        share=min(b,(day+1)*period)-max(a,day*period)
        if share>1e-8:yield day,share/(b-a)


def supply(limits,day):
    return limits['exceptions'].get(day,limits['meter'])


def stages(groups,criteria,limits):
    """One-use matching of clean rinse streams by nonincreasing displacement volume."""
    sequence=sorted(groups,key=lambda k:-groups[k]['volume'])
    work={}
    effluent=0.
    for i,k in enumerate(sequence):
        g=groups[k]
        v=g['volume']
        inlet=sequence[i-1] if i else None
        outlet=sequence[i+1] if i+1<len(sequence) else None
        donated=groups[outlet]['volume'] if outlet else 0
        if donated>v:raise ValueError('insufficient cascade')
        g.update(inlet=inlet,outlet=outlet,donated=donated)
        operations={}
        if not g['accepted']:operations['HYDRO']=(v,v)
        operations.update(INITIAL_FLUSH=(v,v),CHEM_CLEAN=(v,v),
                          DRAIN_RINSE=((g['n']-int(bool(inlet)))*v,(g['n']-1)*v-donated),
                          PASSIVATE=(0,0),HOLD=(0,0),FINAL_FILL=(g['system']-v,0))
        for stage,(draw,waste) in operations.items():
            unsafe=stage=='CHEM_CLEAN' and any(conc>limits['metals'][name] for name,conc in g['metals'].items())
            ph=g['spentph'] if stage=='CHEM_CLEAN' else criteria['ph']
            unsafe=unsafe or not limits['ph_range'][0]<=ph<=limits['ph_range'][1] or criteria['temperature']>limits['temp']
            route='NONE' if waste<.00001 else ('HAUL' if unsafe else 'SEWER')
            if route=='SEWER':effluent+=waste
            work[k,stage]=dict(draw=draw,waste=waste,route=route,ph=ph)
    if effluent>limits['cap']:
        # Minimum additional haul is a subset-cover problem. Meet-in-the-middle
        # enumerates eligible batches without splitting a declared discharge.
        from bisect import bisect_left
        candidates=[(v['waste'],k) for k,v in work.items() if v['route']=='SEWER']
        if len(candidates)>36:raise ValueError('discharge search exceeds planning bound')
        def subsets(items):
            a=[(0.,())]
            for z,key in items:a.extend([(t+z,ks+(key,)) for t,ks in a])
            return sorted(a)
        cut=len(candidates)//2
        right=subsets(candidates[cut:])
        deficit=effluent-limits['cap']
        choices=[]
        for t,ks in subsets(candidates[:cut]):
            q=bisect_left(right,(deficit-t,()))
            if q<len(right):choices.append((t+right[q][0],ks+right[q][1]))
        for key in min(choices)[1]:work[key]['route']='HAUL'
    return sequence,work


def occupancies(g,q,c):
    one=g['volume']/(60*q)
    return dict(HYDRO=g['hydro'],INITIAL_FLUSH=one,CHEM_CLEAN=max(c['contact'],one),
                DRAIN_RINSE=g['n']*one,PASSIVATE=one+c['circulate'],HOLD=g['hold'],
                FINAL_FILL=(g['system']-g['volume'])/(60*q)+c['circulate'])


def ledger(events,work,pumps,limits):
    water=defaultdict(float)
    shifts=defaultdict(float)
    rentals=defaultdict(float)
    for (cid,stage),(a,b,duty) in events.items():
        if stage=='HOLD':continue
        for day,frac in split_time(a,b,24):
            water[day]+=work[cid,stage]['draw']*frac
            if duty:
                for unit in duty['units']:rentals[unit,day]+=frac*(b-a)
        for shift,frac in split_time(a,b,12):shifts[shift]+=frac*(b-a)
    trucked=sum(max(0,x-supply(limits,d)) for d,x in water.items())
    if (any(x>supply(limits,d)+limits['supplemental']+.00001 for d,x in water.items()) or
           max(shifts.values(),default=0)>12.00001 or max(rentals.values(),default=0)>24.00001):
        raise ValueError('utility, crew or plant limit')
    total=sum(water.values())
    cost=dict(skid_rental=sum(pumps[k].rent for k,d in rentals),
              attended_shifts=len(shifts)*limits['shift_price'],
              water=((total-trucked)*limits['rates'][0]+trucked*limits['rates'][1])/1000)
    return water,shifts,rentals,cost


def plan(groups,criteria,limits,pumps):
    order,work=stages(groups,criteria,limits)
    # The single workface policy releases all temporary pumps for film formation.
    # A shift can contain several jobs. Only charge it once.
    events={}
    t=0
    for cid in order:
        g=groups[cid]
        if not g['accepted']:
            events[cid,'HYDRO']=(t,t+g['hydro'],None)
            t+=g['hydro']
    if t>limits['test_due']:raise ValueError('testing milestone')
    candidates=0
    for cid in order:
        g=groups[cid]
        best=None
        for opt in g['options']:
            if opt['required']>.99*opt['available']:continue
            base=max(t,opt['earliest'])
            durations=occupancies(g,opt['flow'],criteria)
            n=work[cid,'DRAIN_RINSE']['draw']
            lower=n/(limits['meter']+limits['supplemental'])
            # Explore starts near shift boundaries and durations around daily
            # water limits. An occupied buffer is costed as a full reservation.
            hours={durations['DRAIN_RINSE']}
            for length in (lower,n/limits['meter']):
                for j in (0,1,2,4,6):
                    hours.add(max(durations['DRAIN_RINSE'],(math.ceil(2*length)+j)*12))
            for a in sorted({base,*[12*i for i in range(math.ceil(base/12),math.ceil(base/12)+7)]}):
                for rinse in sorted(hours):
                    curr=a
                    proposal=events.copy()
                    for stage in ('INITIAL_FLUSH','CHEM_CLEAN','DRAIN_RINSE','PASSIVATE'):
                        duration=rinse if stage=='DRAIN_RINSE' else durations[stage]
                        last=round(curr+math.ceil(duration*1e5)/1e5,5)
                        proposal[cid,stage]=(curr,last,opt)
                        curr=last
                    if proposal[cid,'CHEM_CLEAN'][1]>limits['clean_due'] or curr+g['hold']>limits['hold_due']:continue
                    candidates+=1
                    try:_,_,_,cost=ledger(proposal,work,pumps,limits)
                    except ValueError:continue
                    # A small time preference prevents late, apparently cheap
                    # work from consuming later circuits' schedule slack.
                    key=(sum(cost.values())+curr*limits['shift_price']/96,curr,opt['power'])
                    if best is None or key<best[0]:best=key,proposal,curr,opt
        if not best:raise ValueError('no serial fit '+cid)
        _,events,t,g['duty']=best
        events[cid,'HOLD']=(t,t+g['hold'],None)
    t=math.ceil(max(v[1] for v in events.values())/24)*24
    for cid in sorted(order,key=lambda k:groups[k]['duty']['units']):
        g=groups[cid]
        opt=g['duty']
        last=round(t+math.ceil(occupancies(g,opt['flow'],criteria)['FINAL_FILL']*1e5)/1e5,5)
        events[cid,'FINAL_FILL']=(t,last,opt)
        t=last
    if t>limits['due']:raise ValueError('turnover deadline')
    water,shifts,rentals,cost=ledger(events,work,pumps,limits)
    for route,key in [('HAUL','haul'),('SEWER','discharge')]:
        cost[key]=sum(x['waste'] for x in work.values() if x['route']==route)*limits[key]/1000
    return events,work,water,cost,candidates
