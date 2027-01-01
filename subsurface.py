"""Connect station-tagged base reactions to boring contacts and dated design criteria."""
import csv
import io
import re
from types import SimpleNamespace as Record
from collections import defaultdict
import numpy as np
from recordset import plain, lookup, numeric, number


def climate(rec):
    letter=plain(rec.text('AHJ_amendment'))
    ident=lookup(r'station (USC\d+)',letter)
    period=lookup(r'over the (\d{4}-\d{4}) normals',letter)
    old=lookup(r'(\d{4}-\d{4}) return-period tables are the superseded',letter)
    if period not in rec.one('AFI_.*rtp_').name:raise ValueError('climate edition')
    station=lookup('(?m)^'+ident+r'\s+([^\n]+)',rec.text('AFI_station'))
    place=lookup(r'\b[A-Z]{2} ([A-Z][A-Z ]+?)\s*(?:HCN|CRN|$)',plain(station))
    if place not in letter:raise ValueError('station identity')
    now=lookup('(?m)^'+ident+r'[ \t]+([^\n]+)',rec.text('AFI_.*rtp_'))
    previous=lookup(r'(?m)^'+re.escape(place)+r'\s+0*'+ident[-6:]+r'\s+([^\n]+)',rec.text('Air_Freezing_Index_return'))
    indices=[int(x) for x in re.findall(r'(\d+)[RSTa-zA-Z]?\b',now)]
    historic=[int(x) for x in previous.split()[-len(indices):]]
    if len(indices)!=11 or indices!=sorted(indices) or historic!=sorted(historic):raise ValueError('return periods')
    low=numeric(r'not exceeding \d+ degree F-days .+?surface (\d+) in',letter)
    high=numeric(r'grade exceeding \d+ degree F-days .+?surface (\d+) in',letter)
    limit=numeric(r'not exceeding (\d+) degree F-days',letter)
    info=dict(afi_100yr_F_days=indices[-1],afi_product_period=period,
        frost_depth_in=int(high if indices[-1]>limit else low),
        superseded_product_period=old,superseded_afi_100yr_F_days=historic[-1])
    return info,ident,limit


def limits(p):
    rec=p.rec
    p.bod=bod=plain(rec.text('Basis_of_Design.*docx'))
    criteria=plain(rec.text('UFC_3-220-01_'))
    structural=plain(rec.text('UFC_3-301'))
    p.concrete=plain(rec.text('UFGS_03'))
    p.manual=rec.text('^UFC_3-220-20')
    p.geo=criteria
    report=plain(rec.text('Geotechnical_Data_Report'))
    p.report=report
    plan=plain(rec.text('grading_and'))
    p.ground=plan
    swing=re.search(r'Seasonal variation of plus or minus ([\d.]+) ft',plan,re.I)
    p.fluctuation=float(swing[1]) if swing else 0.
    proposal=plain(rec.text('budget_proposal'))
    p.proposal=proposal
    p.rfis={row[0]:row[4] for row in next(iter(rec.book('RFI_log').values()))[1:] if row[-1]=='CLOSED'}
    instructions=' '.join(p.rfis.values())
    if not re.search(r'2 vertical to 1 horizontal',instructions,re.I):raise ValueError('stress distribution')
    p.dz=numeric(r'UNIFORM LAYERS ([\d.]+) ft THICK',instructions)
    p.integration=numeric(r'no case less than (\d+) ft',instructions)
    p.load=plain(rec.text('load_combination_memo'))
    if not re.search('one half of the available passive',p.load):raise ValueError('resistance convention')
    p.gi=plain(rec.text('FHWA_GEC13'))
    p.ns=numeric(r'under rigid footings a somewhat higher stress ratio \((\d+)\)',p.gi)
    p.minratio=numeric(r'minimum replacement ratio of ([\d.]+)',p.gi)
    p.dia=int(numeric(r'Pier diameter .*? (\d+) in',proposal))
    p.gap=numeric(r'Minimum clear spacing between adjacent piers ([\d.]+) ft',proposal)
    p.minpier=int(numeric(r'Minimum treatment depth below footing soffit (\d+) ft',proposal))
    p.maxpier=int(numeric(r'Maximum treatment depth below footing soffit (\d+) ft',proposal))
    p.maxstress=numeric(r'Maximum design top-of-pier stress ([\d,]+) psf',proposal)
    p.rig=numeric(r'Mobilisation, per rig \$ ([\d,]+)',proposal)
    p.slots=int(numeric(r'AT MOST (\d+) building pads',proposal))
    p.perft=numeric(r'per vertical foot \$ ([\d.]+)',proposal)
    p.working=numeric(r'Working platform geosynthetic \$ ([\d.]+)',proposal)
    p.modtest=numeric(r'Production modulus test, each \$ ([\d,]+)',proposal)
    p.rho=numeric(r'ratio for shrinkage and temperature in a footing is ([\d.]+)',bod)
    p.fy=numeric(r'fy = ([\d,]+) psi',bod)
    p.cover=numeric(r'effective depth as the thickness less (\d+) in',bod)
    p.rc=numeric(r'unit weight of reinforced concrete as (\d+) pcf',bod)
    p.steel=numeric(r'weight of reinforcing steel as (\d+) pcf',bod)
    p.thin=int(numeric(r'thinner than (\d+) in',bod))
    p.step=int(numeric(r'dimensioned to the nearest (\d+) in',bod))
    p.deep=int(numeric(r'shall not exceed (\d+) ft',bod))*12
    p.slope=numeric(r'Maximum open-cut side slope [ .]+([\d.]+) horizontal',plan)
    p.cut=numeric(r'Open-cut side slope required below [ .]+([\d.]+) ft',plan)
    p.pump=numeric(r'Dewatering duration allowance [ .]+([\d.]+) days',plan)
    p.water=numeric(r'total unit weight less ([\d.]+) pcf',report)
    p.move=numeric(r'whichever is less.{0,95}excess of 1/(\d+)',criteria)
    p.total=numeric(r'25\.4 mm \((\d+) in\.\), whichever is less',criteria)
    p.iso=int(numeric(r'individual column or pier foundations shall be \d+ mm \((\d+) inches',criteria))
    p.strip=int(numeric(r'continuous footings shall be \d+ mm \((\d+) inches',criteria))
    p.extra=int(numeric(r'(\d+) inches\) wider than the supported wall',criteria))
    p.slide=numeric(r'sliding.{0,280}shall be not less than ([\d.]+)\. In rock',criteria)
    p.thick=numeric(r'over three feet.{0,165}each direction must be ([\d.]+),',structural)
    p.maxbar=int(numeric(r'bar size no smaller than.{1,55}maximum spacing of (\d+) inches',structural))
    p.frost,p.station,p.trigger=climate(rec)
    p.minD=p.frost['frost_depth_in']
    # Preserve the three separate families of c, q and gamma factors.
    t=re.split(r'Table 5-2\s+Bearing Capacity Factors',p.manual)[-1]
    t=re.split(r'Figure 5-5\s+Bearing Capacity Factors',t)[0]
    p.tz={}
    for line in t.splitlines():
        toks=line.strip().split()
        if len(toks)==8 and all(re.fullmatch(r'[\d.]+',x) for x in toks):
            if int(toks[0])<=55:
                p.tz.setdefault(int(toks[0]),tuple(float(toks[k]) for k in (1,3,5)))
    p.exposures={}
    for k,w,fc in re.findall(r'\b([WSFC]\d) (N/A|0\.\d+) \d+ (\d{4})\b',p.concrete):
        p.exposures[k]=(float(w) if w!='N/A' else 1.,int(fc))
    t=plain(rec.text('^EM_1110-2-2000'))
    p.moderate,p.severe=map(float,re.search(r'Moderate 150 - 1,500 ppm (0\.\d+) - (0\.\d+)',t).groups())
    prices=rec.book('bid_schedule')['unit_prices'][1:]
    p.mix={int(re.search(r'= (\d+) psi',desc)[1]):rate for _,desc,unit,rate in prices if 'concrete' in desc.lower()}
    def price(name):return next(rate for _,desc,unit,rate in prices if name in desc.lower())
    p.excav=price('excavation')
    p.backfill=price('backfill')
    p.rebar=price('reinforcing')
    p.dewater=price('dewatering')


def materials(p,pad,lab):
    pad.sulfate=max(row[9] for row in lab if row[0]==pad.tag and isinstance(row[9],(int,float)))
    pad.sclass='S2' if pad.sulfate>p.severe else ('S1' if pad.sulfate>=p.moderate else 'S0')
    pad.classes.insert(1,pad.sclass)
    pad.wcm=min(p.exposures[key][0] for key in pad.classes)
    target=max(p.exposures[key][1] for key in pad.classes)
    pad.fc=min(strength for strength in p.mix if strength>=target)
    pad.fs=numeric(re.escape(pad.occupancy)+r' ([\d.]+)',p.geo)
    pad.gwt=numeric(re.escape(pad.tag)+r' PZ-\d+ ([\d.]+)',p.ground)
    pad.kg=numeric(re.escape(pad.tag)+r' (\d+) MT-',p.proposal)


def inputs(rec):
    p=Record(rec=rec,pads=[])
    limits(p)
    materials_table=rec.book('laboratory_test_summary')['lab_results'][1:]
    lines=rec.text('base_reactions').splitlines()
    rows=csv.DictReader(lines[next(i for i,s in enumerate(lines) if s.startswith('pad,')):])
    forces=defaultdict(dict)
    for row in rows:
        key=row['pad'],row['foundation_tag']
        forces[key][row['load_case']]=tuple(number(row[k]) for k in ('P_kips','Hx_kips','My_kipft'))
    registry=defaultdict(list)
    for line in rec.text('column_grid').splitlines():
        m=re.fullmatch(r'(.+?)-(\w+) STA ([\d.]+) (?:COL (\d+)x(\d+) IN|SHEAR WALL L=([\d.]+) FT WALL t=(\d+) IN)',plain(line))
        if not m:continue
        key=m[1],m[2]
        f=forces[key]
        a=Record(tag=m[2],station=float(m[3]),wall=bool(m[6]),support=int(m[7] or m[4]),
            length=int(float(m[6])*12) if m[6] else 0,service=f['SERVICE_D_PLUS_L'][0],strength=f['STRENGTH_1.2D_1.6L'][0])
        if m[6]:
            a.dead=f['DEAD_ONLY'][0]
            a.vertical,a.wind,_=f['0.6D_PLUS_W']
            a.axial,_,a.moment=f['SERVICE_D_PLUS_L_PLUS_W']
            a.uplift=abs(f['UPLIFT_W'][0])
        elif m[4]!=m[5]:raise ValueError('rectangular column')
        registry[key[0]].append(a)
    for line in rec.text('Basis_of_Design.*docx').splitlines():
        fields=[s.strip() for s in line.split('|')]
        if len(fields)!=6 or fields[0] not in registry:continue
        tag,title,occ,*exposure=fields
        pad=Record(tag=tag,title=title,occupancy=occ,classes=exposure,units=sorted(registry[tag],key=lambda x:x.station))
        pad.pos=len(p.pads)
        p.pads.append(pad)
        materials(p,pad,materials_table)
        holes=re.findall(re.escape(tag)+r' (B-\w+) ([\d.]+) ([\d.]+) ([\d.]+)',p.report)
        if len(holes)!=2:raise ValueError('boring coverage')
        x=[];y=[]
        for bore,sta,i,ii in holes:
            log=plain(rec.text(r'^BORING_LOG_'+re.escape(bore)+r'\.pdf$'))
            if tag not in log or f'0.0 ft {i} ft' not in log:raise ValueError('boring contact')
            x.append(float(sta));y.append(float(i))
        pad.contact=x,y
        for a in pad.units:
            a.first=round(float(np.interp(a.station,x,y)),1)
            a.second=a.first+float(holes[0][-1])
    if not p.pads or len(forces)!=sum(len(g.units) for g in p.pads):raise ValueError('load grid mismatch')
    p.layers=[]
    for line in rec.text('Geotechnical_Data_Report').splitlines():
        data=line.split()
        if len(data)==4+len(p.pads) and data[0] in ('I','II','III'):
            tag,wt,phi,coh,*es=data
            p.layers.append(Record(tag=tag,wt=number(wt),phi=number(phi),coh=number(coh),moduli=list(map(number,es))))
    if len(p.layers)!=3 or any(s.phi not in p.tz for s in p.layers):raise ValueError('bearing factor coverage')
    # The method choice requires positive documentary support. The vertical
    # service case is distinct from the separate wall stability combinations.
    p.drained_model=bool(
        re.search(r'drained values from consolidated.drained direct shear',p.report,re.I)
        and re.search(r'exercise engineering judg(?:e)?ment',p.rfis.get('RFI-021',''),re.I)
        and re.search(r'Table 5-3\s+Suitability of Terzaghi',p.manual,re.I)
        and all(10<x.phi<46 for x in p.layers)
        and all(abs(f['SERVICE_D_PLUS_L'][1])+abs(f['SERVICE_D_PLUS_L'][2])<1e-8 for f in forces.values()))
    return p
