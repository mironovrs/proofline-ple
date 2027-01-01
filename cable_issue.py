"""Radial network issue package. Rebuild a circuit audit from the serialized selections."""
import io
import json
import math
import re
from collections import Counter
import openpyxl
import numpy as np
from cables import COPPER, egc, fitting, heat, limit, sizes, tray, voltage,thermal_headroom
from exports import canvas, caption, drawing, outline, schedule
from issue import bundle, reopen
from recordset import dxf, sheets, plain
import drawing_guard

WIRE=('circuit description from to install_class length_ft sets size material egc_size '
      'raceway_trade_in duct_ids design_current_a corrected_ampacity_a vd_load_a vd_pct '
      'cumulative_vd_pct ambient_c ccc governing_constraint ocpd_a system_voltage_v phases '
      'power_factor r_ohm_per_kft x_ohm_per_kft drop_v').split()
FRONT='parameter value unit source_document clause'.split()
LEDGER='line quantity unit material_usd labor_usd amount_usd'.split()
REGISTER='req_id document clause requirement value unit kind applies_to resolution'.split()


def workbook(data):
    doc=openpyxl.Workbook()
    doc.remove(doc.active)
    for k,(header,records) in data.items():doc.create_sheet(k).append(header)
    f=io.BytesIO()
    doc.save(f)
    return schedule(f.getvalue(),{s:r[1] for s,r in data.items()})


def criterion(p,sol,o):
    c=o.line
    reasons=[]
    if c.mode=='pump':reasons.append('fire pump start and run')
    if c.kind.lower().startswith('service'):reasons.append('service bus ampacity')
    if o.phase.area>o.smallest.area:
        reasons.append('voltage drop and stock choice')
    else:
        reasons.append(f'{c.cap} C termination ampacity' if o.thermal>=limit(c,o.phase)
                       else 'corrected thermal ampacity')
    if c.bank:reasons.append('duct mutual heating')
    if tray(c):reasons.append('sun and tray grouping')
    if o.phase.area==c.largest:reasons.append('lug maximum')
    if o.sets==c.sets and o.sets>1:reasons.append('terminal count')
    if sol.cumulative[c.id]>0.94*(p.feeder if c.mode=='feeder' else p.total):
        reasons.append('cumulative voltage drop')
    return ', '.join(reasons)


def wires(p,sol):
    rows=[]
    for k,c in p.lines.items():
        o=sol.plan[k]
        w=o.phase
        values=[k,c.label,c.start,c.end,c.install,c.length,o.sets,w.size,w.metal,o.ground.size,
                o.race or '',' '.join(o.slots),c.current,o.amp,c.vd,o.pct,sol.cumulative[k],c.ambient,
                o.ntray or c.ccc,criterion(p,sol,o),c.ocpd,c.volts,c.phases,c.pf,w.r,o.x,o.v]
        rows.append(dict(zip(WIRE,[round(float(v),7) if isinstance(v,float) else v for v in values],strict=True)))
    return rows


def layout(p,rows):
    doc,m=canvas(4,{'E-SCHD':7,'E-HEAD':4,'E-GRID':8,'E-SOURCE':3})
    headers=('ID Load From To Route ft Sets Phase Mat EGC RGS-in Ducts A-design A/set A-drop %VD %cum '
             'C CCC Governing A-trip V Ph PF R75 X Vdrop').split()
    widths=[9,26,10,10,10,7,6,13,6,13,8,24,10,10,9,8,8,7,5,21,9,7,4,6,8,8,8]
    starts=np.cumsum([0]+widths)*3.05
    top=18+len(rows)*8
    right=starts[-1]
    outline(m,'E-HEAD',0,-44,right,top+42)
    outline(m,'E-GRID',0,10,right,top)
    caption(m,'E-HEAD',f'{p.project}    /    E-621     LOW-VOLTAGE WIRE SCHEDULE',7,top+21,9)
    caption(m,'E-HEAD',p.edition+'    |    WIRE, BONDING AND RACEWAY',right-278,top+21,5)
    for x,label in zip(starts,headers):
        caption(m,'E-HEAD',label,x+2,top-5.8,2.95)
        m.add_line((x,10),(x,top),dxfattribs={'layer':'E-GRID'})
    for i,r in enumerate(rows):
        c=p.lines[r['circuit']]
        y=top-8*(i+2)
        m.add_line((0,y+8),(right,y+8),dxfattribs={'layer':'E-GRID'})
        row=list(r.values())
        row[1]=row[1][:23]
        row[4]=c.bank or ('TRAY' if tray(c) else 'RGS')
        row[19]=('VD+stock' if 'stock' in row[19] else 'Lug' if 'termination' in row[19]
                 else 'Thermal')
        for j,(x,v) in enumerate(zip(starts,row)):
            if isinstance(v,float):v=f'{v:.4f}'.rstrip('0').rstrip('.')
            if v!='':
                caption(m,'E-SOURCE' if j in (0,7) else 'E-SCHD',v,x+2,y+2.7,2.67)
    svc=next(c for c in p.lines.values() if c.kind.lower().startswith('service'))
    notes=[
        'XHHW-2, sunlight resistant, 90 C wet/dry, 600 V. Each set includes one green CU THHN/THWN-2 EGC. Parallel sets identical throughout. Sizes in AWG unless labelled kcmil.',
        'RGS = rigid steel. DB = concrete-encased nonmetallic duct. TRAY = single layer, roof. CU and AL = copper and aluminium. EGC = equipment grounding conductor.',
        'CCC = current carrying count per raceway or shared tray total. A/set includes termination cap. R75 and X in ohm/kft. VD = voltage drop. cum = from '+p.origin+'.',
        f'{svc.id} service drop at main device rating {svc.vd:g} A. Service conductor duty {svc.current:g} A at bus. No transformer reset. Load descriptions abbreviated. Refer to design basis and register.',
        'Lug = terminal cap. Thermal = corrected heat balance. VD+stock = voltage path and stock mix. No reduced termination tails assumed. Use connectors listed for the selected material and count.']
    for i,text in enumerate(notes):caption(m,'E-HEAD' if i==0 else 'E-SCHD',text,6,-6-8*i,3.55)
    return drawing(doc)


def accounts(p,sol):
    items=list(sol.plan.values())
    def ledger(label,qty,unit,cost):
        a,b=[round(x,6) for x in cost]
        return [label,qty,unit,a,b,round(a+b,6)]
    def total(prop):
        return [sum(getattr(o,prop)[j] for o in items) for j in (0,1)]
    feet=sum(o.length for o in items)
    gross=total('cables')
    charges=[ledger('Conductors including EGC',feet,'ft',gross),
             ledger('Terminations',2*sum(o.sets for o in items),'set ends',total('lugs')),
             ledger('Raceway',sum(o.line.length*o.sets for o in items if o.race),'ft',total('conduit'))]
    credit=[-sol.discount*x for x in gross]
    if sol.discount:charges.append(ledger('Campus quantity adjustment',100*sol.discount,'%',credit))
    by_type=['conductor_usd','termination_usd','raceway_usd']
    costs={k:r[-1] for k,r in zip(by_type,charges)}
    costs['conductor_usd']=round(costs['conductor_usd']+sum(credit),6)
    charges.append(ledger('Total',1,'package',[sum(r[j] for r in charges) for j in (3,4)]))
    costs.update(zip(('material_usd','labor_usd','total_usd'),charges[-1][3:]))
    if abs(costs['total_usd']-sol.cost)>.0001:raise ValueError('cost objective mismatch')
    return charges,costs


def parameters(rec,p,sol,costs):
    source=lambda pat:rec.one(pat).name
    climate=source('NOAA_')
    geo=source('GEO-')
    standard=p.standard_key
    ufc=source('UFC_3-501-01')
    data=[]
    def f(k,v,unit,document,clause):data.append([k,v,unit,document,clause])
    f('outdoor_design_dry_bulb_c',p.dry,'C',climate,'DLY-TMAX-NORMAL, EDS 5.4')
    f('roof_ambient_c',p.roof,'C',standard,'5.4')
    f('earth_ambient_c',p.earth,'C',climate,'DLY-TAVG-NORMAL, EDS 5.3.2')
    f('soil_thermal_resistivity_k_m_w',p.rho,'K m/W',geo,'2.2')
    f('native_soil_rejected',p.native,'K m/W',geo,'2.1, not at interface')
    f('encasement_thermal_resistivity_k_m_w',p.enc,'K m/W',geo,'2.3')
    f('solar_irradiance_w_m2',p.sun,'W/m2',standard,'5.4')
    f('load_factor',p.lf,'p.u.',ufc,'3-2.3.3')
    f('termination_allowance_ft',p.allow,'ft/end',standard,'4.2.4')
    f('vd_start_point',p.origin,'location',source('WRPU'),'Point of government ownership')
    for key in ('feeder','branch','total'):
        f('vd_limit_'+key+'_pct',getattr(p,key),'%',ufc,'3-2.7')
    peak=max(o.rise for o in sol.plan.values())
    f('mutual_heating_rise_k',peak,'K',standard,'5.3.4, worst occupied duct')
    for k,o in sol.plan.items():
        if o.slots:f('peak_mutual_'+k,o.rise,'K',source('E-619'),o.line.bank+' / '+','.join(o.slots))
    f('tray_sum_od_in',sum(o.width for o in sol.plan.values()),'in',standard,'6.3.2')
    f('tray_current_carrying',sol.ntray,'CCC',standard,'5.4')
    large=sorted({o.phase.size for o in sol.plan.values() if o.phase.area>p.catalog['CU','1'].area})
    f('distinct_large_sizes',len(large),'sizes',standard,'3.4.2')
    f('large_size_inventory',', '.join(large),'AWG or kcmil',standard,'3.4.2')
    f('ampacity_basis','Calculated under engineering supervision per NFPA 70 Article 310. '
      'Vendor heat balance and Neher-McGrath for underground circuits.','method',standard,'5.1')
    f('conductor_length_ft',sum(o.length for o in sol.plan.values()),'ft',source('wire_price'),'Campus break')
    f('total_usd',costs['total_usd'],'USD',source('unit_price'),'Unit prices and wire price list')
    ducts=[[k,i,d] for k in p.lines for i,d in enumerate(sol.plan[k].slots,1)]
    return data,ducts


def register(rec,p,sol):
    data=[]
    def use(document,clause,check,val,unit,scope,applied,kind='HARD'):
        data.append([f'EL-{len(data)+1:03d}',document,clause,check,val,unit,kind,scope,applied])
    def name(pat):return rec.one(pat).name
    u='UFC 3-501-01'
    i='UFC 3-520-01'
    e=p.edition
    gl=name('G-001')
    use(gl,'G-001 note 1','Adopting instrument',p.codes['adopted_by'],'document','all','Read code editions at design start')
    use(gl,'Order of precedence','Conflict resolution','most restrictive','rule','all','Apply the tighter admissible limit')
    use(gl,'G-001 note 7','Local design standard',p.edition,'edition','all','Use the revision in the current record')
    use(gl,'G-001 note C','Keep retired sheets out of the design','','','all','Use the issued drawing set')
    for key,label,clause in [('nfpa70_edition','NFPA 70 National Electrical Code','G-001 note 3'),
                             ('ibc_edition','International Building Code','G-001 note 2')]:
        use(gl,clause,label,p.codes[key],'edition','all',p.codes['adopted_by'])
    use(e,'1.1','Resolve competing criteria','most restrictive','rule','all','Check owner and federal limits together')
    use(e,'1.2','Current owner standard',e,'revision','all','Older revisions do not govern')
    use('UFC 1-200-01','DoD building code','Apply electrical code through UFC 3-501-01','NFPA 70','code',
        'electrical','Apply federal supplements')
    service=next(c for c in p.lines.values() if c.kind.lower().startswith('service'))
    use(name('E-601'),'E-601','Main bus rating',service.current,'A',service.id,'Required capacity before selecting runs')
    use(name('E-601'),'E-601','Main protective device',service.ocpd,'A',service.id,'Use for service voltage and EGC')
    use(name('WRPU'),'Point of government ownership','Start voltage accounting',p.origin,'location','all',
        'Confirm against the issued one-line')
    use(e,'2.2','Service conductor sizing quantity',service.current,'A',service.id,'Apply bus rating at main equipment')
    use(e,'2.4','Service demand growth allowance',p.spare,'%','distribution','Check service and panel capacity')
    use(u,'3-2.3.3','Size service conductors to main bus ampacity',service.current,'A',service.id,
        f'{sol.plan[service.id].sets} sets. Main trip is not an ampacity limit.')
    use(u,'3-2.3.3','Underground service thermal analysis','Neher-McGrath','method',service.id,
        'Enumerate duct coordinates and superpose image terms')
    use(u,'3-2.3.3','Underground continuous load factor',100*p.lf,'%',service.bank,'Apply to heat contributions')
    use(u,'3-2.3.3','Fire pump demand factor',0,'%','demand only','Retain full running and locked-rotor voltage checks')
    use(u,'3-2.3.3','Spare capacity in demand calculation',p.spare,'%','main and distribution','Apply after pump exclusion')
    use(i,'3-2.1','Spare ampacity',p.spare,'%','panels','Screen against fixed bus')
    use(i,'3-2.1','Empty space',p.spare,'%','panels','Verify with released switchgear submittal before construction')
    use(e,'2.1','Continuous feeder current multiplier',p.factor*100,'%','general feeders','Compare to protective rating')
    use(e,'2.1','Minimum duty at protective device rating',100,'%','ordinary feeders and branches',
        'Apply to feeders, lighting, receptacles and hard-wired appliances')
    use(e,'2.1.1','Inrush equipment conductor multiplier',100*p.factor,'%','motor, HVAC, drive, elevator, pump, transformer',
        'Use equipment current without OCPD floor')
    use(e,'2.3','Service drop current selection',service.vd,'A',service.id,'Use service device capacity')
    use(e,'3.1','Insulation rating',90,'C','phase','XHHW-2, wet and dry, sunlight resistant')
    use(e,'3.1','Grounding conductor insulation','THHN/THWN-2','type','EGC','Green copper in each set')
    use(i,'3-6.3.1','Minimum phase conductor',12,'AWG','all','Screen vendor catalog')
    use(i,'3-6.3.1','Copper only through #6',6,'AWG','small sizes','Disallow smaller aluminium')
    use(i,'3-6.3.1','Aluminium permitted from #4',int(p.min_al),'AWG','large sizes','AL/CU lugs and equivalent duty')
    use(e,'3.2','Equipment grounding material','CU','type','all','No aluminium EGC')
    use(e,'3.3','Maximum termination size','listed size','AWG/kcmil','all','Min of source and destination, no tails')
    use(e,'3.3','Number of terminals','listed count','per phase','all','Compare each end with installed sets')
    use(e,'3.4.2','Distinct phase sizes above #1',p.max_size,'sizes','project','One binary activation per shared size')
    use(e,'3.4.4','Minimum conductor in parallel','1/0','AWG','parallel','Exclude smaller conductors')
    use(e,'3.4.4','Maximum parallel sets',p.max_sets,'sets','all','Equipment terminal count may bind first')
    use(name('26_24_16'),'2.2','Match lug listing to conductor','both ends','rule','all','Constrain each option at the source and load')
    use(name('26_24_16'),'2.6','Equipment procurement is fixed','','','all','Reject options requiring replacement terminals')
    use(name('26_05_19'),'1.3','Authorized conductor data',name('wire_engineering'),'source','all',
        'Do not mix ampacities or impedance data from other products')
    use(name('26_05_19'),'2.2','Terminal listing','one per conductor','connection','all','Respect quantity per phase')
    use(name('26_05_19'),'2.1','Cable insulation voltage',600,'V','phase','Use listed single-core cable')
    use(name('26_05_19'),'3.1','Identical parallel runs','equal','set','parallel','Same length, insulation, metal and termination')
    use(e,'4.2.4','Termination slack at each end',p.allow,'ft','all','Add twice to measured length')
    use(e,'4.2.4','Include each vertical segment','total rise and drop','ft','all','Join by circuit to riser')
    use(e,'4.2.4','Round route length upward',1,'ft','all','Ceiling after summing')
    use(e,'4.2.4','Measure routed horizontal distance','as drawn','ft','all','Sum actual plan polyline segments')
    use(name('E-618'),'E-618','Length along vertical route','scheduled rise','ft','all','Add once before final rounding')
    for sheet in sorted({c.sheet for c in p.lines.values()}):
        used=', '.join(c.id for c in p.lines.values() if c.sheet==sheet)
        use(name(re.escape(sheet)),sheet,'Plan length on route layer','centreline','ft',used,'Scale from drawing units')
    for bank,b in p.banks.items():
        assigned=', '.join(c.id for c in p.lines.values() if c.bank==bank)
        use(name('E-619'),'E-619','Bank centre depth',b.L,'in',assigned,'Derive from cover and envelope height')
        use(name('E-619'),'E-619','Duct bore',b.inside,'in',assigned,'Use the dimension text for fill and thermal wall ratio')
        use(name('E-619'),'E-619','Available positions',len(b.slots),'ducts',assigned,'Respect labels in the section')
    use(name('connected_load'),'Connected loads','Circuit load classification','scheduled class','class','all',
        'Select equipment, branch and feeder rules before calculating current')
    use(name('connected_load'),'Connected loads','Power factor','scheduled power factor','ratio','all','Apply lagging quadrature term')
    for c in p.lines.values():
        if c.lra:
            use(name('motor_schedule'),'Motors and packaged equipment','Starting duty',c.lra,'A',c.id,'Recheck the path at locked rotor')
    for desc,val,scope in [('Starting',p.starter,'locked rotor'),('Running',p.running,'full load')]:
        use(e,'4.6.3',desc+' fire pump line voltage drop',val,'%','fire pump',scope+' from ownership point')
    use(e,'5.1','Engineering supervision under NFPA 70 Article 310','calculated','method','all',
        'Balance heat with vendor cable data, then limit by terminals')
    use(name('wire_engineering'),'4.1','Conductor resistance at temperature',90,'C','thermal calculations',
        'Convert the 75 C AC column to the insulation rating and convert kft to m')
    for sec,metal in [('4.2','CU'),('4.3','AL')]:
        scope=', '.join(k for k,o in sol.plan.items() if o.phase.metal==metal)
        if scope:
            use(name('wire_engineering'),sec,'Phase dimensions for '+metal,'OD','in',scope,'Match the diameter to the selected trade size')
            use(name('wire_engineering'),sec,'Uncorrected termination ampacity for '+metal,'table','A',scope,
                'Cap at the applicable temperature column before multiplying by sets')
    use(name('wire_engineering'),'4.4','Minimum conduit trade size','catalogue size','in','interior','Allow only increases for fit')
    use(name('wire_engineering'),'4.6.1','Usable bore of steel conduit','inside diameter','in','interior','Calculate area from inside diameter')
    use(e,'5.2','Raceway reference temperature',30,'C','interior','Square-root ambient correction')
    use(e,'5.2','Grouping reference',3,'CCC','raceway','No bonus below three')
    use(e,'5.2','Line-to-line two-wire CCC',2,'CCC','single phase','No 120 V circuits identified')
    use(i,'3-6.3.2','Minimum route temperature',25,'C','raceway','Apply maximum segment temperature')
    use(i,'3-6.3.2','Document ambient','design maximum','C','schedule','Report at each row')
    use(i,'3-6.3.2','Document current-carrying conductor count','count','CCC','schedule','Report the thermal group count')
    for label,v,zone in [('Ceiling cavity',p.plenum,'plenum'),('Mechanical and fire pump rooms',p.hot,'hot routes')]:
        use(name('M-501'),'Temperature coordination',label+' design maximum',v,'C',zone,'Route maximum including entering feeders')
    for clause,title,v in [('2.2','Thermal backfill resistivity',p.rho),('2.3','Concrete resistivity',p.enc)]:
        use(name('GEO-'),clause,title,v,'K m/W','duct banks','Apply in image and envelope heat balance')
    use(e,'5.3.1','Insulation resistivity',p.rhoi,'K m/W','duct banks','Log diameter ratio for insulation')
    use(e,'5.3.1','PVC resistivity',p.rhop,'K m/W','duct banks','Log duct wall term')
    use(e,'5.3.1','Air space resistance',p.air,'K m/W','duct banks','Add to duct wall')
    use(e,'5.3.2','Earth temperature allowance',3,'K','duct banks','Add to mean of daily TAVG normals')
    use(e,'5.3.3','Envelope equivalent diameter','equal area','in','duct banks','Use exterior concrete width and depth')
    use(e,'5.3.4','Mutual heating current basis','connected load','A','occupied ducts','Divide by sets before I squared R')
    use(name('NOAA_'),'DLY-TAVG-NORMAL','Earth design ambient',p.earth,'C','duct bank','Annual mean with site allowance')
    use(name('NOAA_'),'DLY-TMAX-NORMAL','Outdoor design dry bulb',p.dry,'C','outside','Ceiling of maximum after F to C')
    use(name('GEO-'),'2.4','Short temperature series unsuitable for design','annual record','method','duct banks',
        'Use the station record instead of spot readings')
    use(e,'5.4','Reference outdoor design temperature',p.dry,'C','rooftop','Add the roof increment after taking the ceiling')
    use(e,'5.4','Resulting roof temperature',p.roof,'C','tray','Match mechanical coordination memorandum')
    for title,v,unit,how in [('Roof increment',p.roof-p.dry,'K','Add to outdoor design'),
              ('Absorptivity',p.alpha,'ratio','Compute solar temperature rise'),
              ('Solar flux',p.sun,'W/m2','Apply to exposed cables'),
              ('Film coefficient',p.film,'W/m2 K','Convection and radiation'),
              ('Tray grouping slope',p.kt,'per CCC',f'Shared count {sol.ntray}')]:
        use(e,'5.4',title,v,unit,'tray',how)
    for temp,scope in [(60,'OCPD up to and including 100 A'),(75,'OCPD over 100 A')]:
        use(e,'5.5','Termination temperature ceiling',temp,'C',scope,'Lesser of listed lugs and circuit category')
    use(e,'5.6','Resistance temperature for voltage drop',75,'C','all','Use vendor AC data with power factor')
    use(e,'5.6','Reactance by enclosure','steel or PVC','type','all','Steel in building. Non-metallic for tray and duct.')
    use(u,'3-2.7.4.1','Initial voltage','nominal','V','all','No tap credit')
    use(u,'3-2.7.4.2','Point of government ownership',p.origin,'location','all','Start at service transformer')
    use(u,'3-2.7','Voltage drop reset threshold',1000,'V','LV paths','Do not reset at LV transformers')
    for scope,val in [('feeder and service chain',p.feeder),('individual branch',p.branch),('total at load',p.total)]:
        use(u,'3-2.7.1','Maximum voltage drop',val,'%',scope,'Check in network inequalities')
    use(u,'3-2.7.4.3.1','Device capacity',100,'%','service and general feeder','Use installed rating')
    use(u,'3-2.7.4.3.2(a)','Transformer primary loss increment',p.loss*100,'%','primary','In addition to full load')
    use(u,'3-2.7.4.3.2(a)','Transformer secondary load',100,'%','secondary','Nominal full output')
    for sub,scope,basis in [('b','motor','FLA'),('c','air conditioning','rated input'),('d','drive','maximum input'),
                            ('e','elevator','total FLA')]:
        use(u,'3-2.7.4.3.2('+sub+')','Treat as branch for voltage drop',basis,'A',scope,'Use connected equipment rating')
    use(u,'3-2.7.4.3.3(a)','Lighting drop load',100,'%','lighting','Connected load at circuit end')
    use(u,'3-2.7.4.3.3(b)','Receptacle drop load',p.receptacle*100,'%','receptacles','Fraction of OCPD')
    use(u,'3-2.7.4.3.3(d)','Appliance drop load',100,'%','hard wired','Total connected')
    use(e,'5.7','Base EGC selection','Table 250.122','NEC','all','Include service main in per-set sizing')
    use(e,'5.7','EGC upsizing ratio','phase circular mils','cmil/cmil','voltage upsizing','Round up from ampacity-only size')
    use(e,'6.1','Minimum raceway size','vendor reference','in','interior','Retain published thermal basis')
    use(e,'6.1','Maximum area fill',p.fill*100,'%','raceway and duct','Include EGC')
    use(e,'6.1','Jam ratio exclusion','2.8 to 3.2','ID/OD','three wires','Increase trade size where needed')
    use(e,'6.2','Minimum concrete over ducts',3,'in','duct banks','Existing section only')
    use(e,'6.2','Minimum cover to encasement',24,'in','duct banks','Check issued dimensions')
    use(e,'6.2','Maximum sets per duct',1,'set','underground','Exclusive position assignment')
    use(name('26_05_33'),'2.1','Interior raceway','rigid steel','type','interior','Use steel reactance and book unit cost')
    use(name('26_05_33'),'2.4','Underground raceway','EPC-40','type','duct banks','Use nonmagnetic reactance and section bore')
    use(name('26_05_33'),'3.5','Tray installation',1,'layer','roof','Sum phase and ground outside diameters')
    use(name('26_05_33'),'2.3','Usable tray width',p.tray,'in','roof','Single layer')
    use(name('26_05_33'),'3.2','Reserved duct occupancy',0,'sets','underground','Only positions marked available')
    use(e,'6.3.2','Maximum occupied tray width',p.use*100,'%','tray','Sum phase and EGC outside diameters')
    use(name('wire_price'),'Campus quantity break','Threshold including EGC',p.break_ft,'ft','wire','Sum all sets')
    use(name('wire_price'),'Campus quantity break','Deduction on installed conductor',p.discount*100,'%','wire',
        'Apply to both material and pulling labour only when eligible')
    use(name('unit_price'),'Basis','Interior raceways per set',1,'run','interior','Use the same rounded run length as wire')
    use(name('unit_price'),'Basis','Existing tray and duct infrastructure',0,'USD','exterior','Exclude sunk infrastructure cost')
    use(e,'8','Installed-cost accounting','material and labour','USD','ledger','Reconcile components to total')
    use(e,'7.1','Contract drawing schedule','E-621','sheet','all','Reopen the text entities after issue','SOFT')
    use(e,'7.2','Calculation record','front sheet','record','all','List thermal and electrical assumptions with provenance','SOFT')
    use(e,'7.3','Identify governing requirement','per circuit','rule','schedule','Indicate the active sizing driver','SOFT')
    for label,value,unit,scope,action in [
            ('Adopting document',p.codes['adopted_by'],'code','design basis','Declare both controlling editions'),
            ('Environmental provenance','source by variable','reference','design basis','Join front-sheet records to calculation inputs'),
            ('Voltage budget allocation',p.feeder,'%','feeder paths','Report actual expenditure at each feeder endpoint'),
            ('Duct assignments',sum(o.sets for o in sol.plan.values() if o.slots),'sets','duct banks','Reconcile ordered labels against workbook'),
            ('Peak mutual heating',max(o.rise for o in sol.plan.values()),'K','duct banks','Recompute from occupied coordinates'),
            ('Installed total',round(sol.cost,2),'USD','ledger','Cross-check the schedule and workbook')]:
        use(e,'7.4',label,value,unit,scope,action)
    use(e,'7.5','Explain shared network decisions','sensitivity','analysis','narrative','Hold other assumptions fixed in each comparison','SOFT')
    return data


def narrative(rec,p,sol,front,costs,check=None):
    f={r[0]:r[1] for r in front}
    env={k:f[k] for k in ('outdoor_design_dry_bulb_c','roof_ambient_c','earth_ambient_c',
         'soil_thermal_resistivity_k_m_w','encasement_thermal_resistivity_k_m_w','solar_irradiance_w_m2')}
    feeder={k:v for k,v in sol.cumulative.items() if p.lines[k].mode=='feeder'}
    ducts={k:list(o.slots) for k,o in sol.plan.items() if o.slots}
    summary={'codes_of_record':p.codes,'environment':env,
        'sources':{r[0]:f'{r[3]} / {r[4]}' for r in front},
        'voltage_drop':{'start_point':p.origin,'transformer_reset':False,'feeder_chain_pct':feeder,
                        'branch_limit_pct':p.branch,'total_limit_pct':p.total},
        'cost':costs,'duct_assignment':ducts,'mutual_heating_rise_k':f['mutual_heating_rise_k']}
    svc=next(c for c in p.lines.values() if c.kind.lower().startswith('service'))
    service=sol.plan[svc.id]
    pump=next(c for c in p.lines.values() if c.mode=='pump')
    pump_start=sol.cumulative[pump.id]+sol.plan[pump.id].pct*(pump.lra/pump.vd-1)
    weakest=max((k for k in p.lines if p.lines[k].mode=='branch'),key=sol.cumulative.get)
    sources=Counter(c.start for c in p.lines.values() if c.mode=='branch')
    books=p.codes
    text=[
        chr(96)*3+'json\n'+json.dumps(summary,indent=2,allow_nan=False)+'\n'+chr(96)*3,
        '# '+p.project+'   /   Low-voltage distribution',
        f'The load with least cumulative margin is {weakest} at {sol.cumulative[weakest]:.4f}% '
        f'of {p.total:g}% allowed. The longest electrical path is counted through the transformer. '
        f'The package contains {f["conductor_length_ft"]:,} ft of conductor including grounds, '
        f'for USD {sol.cost:,.2f} installed.',
        '## Authority and fixed equipment',
        f'G-001 fixes IBC {books["ibc_edition"]} and NFPA 70 (NEC) {books["nfpa70_edition"]}. '
        f'{books["adopted_by"]} adopts the building code and applies NFPA 70 via UFC 3-501-01, '
        f'supplemented by UFC 3-520-01 and {p.edition}. {books["precedence"]} '
        'UFC 1-200-02 references ASHRAE 90.1. The UFC makes the voltage limits mandatory. '
        'Use the current construction one-line and owner standard. Superseded drawings and earlier '
        'criteria have no design authority. Section 26 05 19 selects the published cable engineering '
        'data. The alternate cable sheet is excluded.',
        f'E-601 and the released equipment schedule set {svc.end} at {svc.current:g} A bus, '
        f'{svc.ocpd:g} A main. UFC 3-501-01 §3-2.3.3 and EDS §2.2 require the bus duty. '
        f'The {service.sets} {service.phase.metal} {service.phase.size} sets provide '
        f'{service.sets*service.amp:.2f} A at the least favorable position. Use {svc.vd:g} A for '
        f'voltage drop under the device-capacity interpretation of §2.3. Each loaded duct contributes '
        f'heat at {svc.actual:g}/{service.sets} A on the service run.',
        '## Demand screen',
        f'Apply {p.spare:g}% future capacity to demand under UFC 3-501-01 §3-2.3.3 and reserve '
        'equipment space under UFC 3-520-01 §3-2.1. The conservative screen uses the scheduled '
        'connected feed for each panel before diversity. At the service, take the fire pump at '
        'zero demand. The deduction assumes its load is included in the service total. Confirm '
        'simultaneity, existing trip margin and empty spaces with the supplier. Keep the procured ratings.',
        '| Destination | Basis, A | Including spare, A | Bus, A | Difference, A |\n|---|---:|---:|---:|---:|']
    for k,c in p.lines.items():
        eq=p.equipment[c.end]
        if eq[2] and (k==svc.id or 'panel' in eq[1].lower()):
            basis=c.actual-(pump.actual if k==svc.id else 0)
            future=basis*(1+p.spare/100)
            text[-1]+=f'\n| {c.end} | {basis:.2f} | {future:.2f} | {eq[2]} | {eq[2]-future:.2f} |'
    text.extend([
        '## Temperature and underground interaction',
        f'{rec.one("NOAA_").name} supplies daily Fahrenheit normals. Convert by (F − 32)/1.8. '
        f'Ceil the highest TMAX to {p.dry} °C, giving {p.roof:g} °C on the roof. Mean TAVG plus '
        f'the specified depth allowance gives {p.earth:.4f} °C in earth. The short probe series '
        'does not cover the summer peak. M-501-C requires the maximum ambient on the whole route, '
        f'{p.plenum:g} °C above ceilings or {p.hot:g} °C on mechanical and pump routes.',
        f'GEO §2.2 and E-619 put {p.rho:g} K m/W thermal backfill around the concrete '
        f'({p.enc:g} K m/W). Using native soil ({p.native:g} K m/W) here would place the wrong '
        'material at the interface. Use the same backfill in the image term for adjacent ducts.',
        f'{f["ampacity_basis"]} This is a calculation basis under EDS §5.1, subject to engineering '
        'review. Refer R75 to 90 °C with vendor §4.1 and convert ohm/kft to ohm/m. For each bank '
        'use centre depth, a circular envelope of equal exterior area and bare diameter equal to '
        'the square root of cmil in mils. Sum the logarithm of image distance over actual separation '
        'times duct losses and soil resistivity divided by 2π. Exclude self and reserved ducts. '
        'Apply the smaller of installation ampacity and the uncorrected terminal-column value.',
        '| Circuit | Bank | Available | Assigned | Highest mutual rise, K | Thermal A/set | After lugs, A/set |\n'
        '|---|---|---:|---|---:|---:|---:|'])
    for k,slots in ducts.items():
        o=sol.plan[k]
        b=p.banks[o.line.bank]
        text[-1]+=f'\n| {k} | {b.name} | {len(b.slots)} | {", ".join(slots)} | {o.rise:.4f} | {o.thermal:.3f} | {o.amp:.3f} |'
    text.append(f'{svc.bank} provides {len(p.banks[svc.bank].slots)} available ducts before use. '
                'Every occupied position heats all the others. The intercircuit component can be '
                'isolated by setting the service losses to zero and holding positions fixed.')
    for k in ducts:
        o=sol.plan[k]
        if k==svc.id or svc.bank!=o.line.bank:continue
        bank=p.banks[svc.bank]
        ids=[bank.slots.index(d) for d in o.slots]
        alone=p.lf*o.line.ccc*(o.line.actual/o.sets)**2*o.phase.hot
        solo=bank.influence[np.ix_(ids,ids)].sum(axis=1).max()*alone
        text.append(f'{k} would see at most {solo:.3f} K alone versus {o.rise:.3f} K with service. '
                    f'The difference in maxima is {o.rise-solo:.3f} K. Preserve the position assignment.')
    text.extend([
        '## Voltage paths and protective conductors',
        f'WRPU and E-601 put government ownership at {p.origin}. Use nominal voltage with no tap '
        'credit. Neither the transformer nor an integral secondary section crosses the 1 kV '
        f'threshold of §3-2.7. Each local percentage is added to its ancestors. Limit service plus '
        f'feeders to {p.feeder:g}%, each branch to {p.branch:g}% and the whole path to {p.total:g}%. '
        'Voltage uses R75 and steel X inside, nonmetallic X elsewhere. Use √3 three-phase, '
        '2 single-phase, power factor and lagging sine, with routed kft divided by parallel sets. '
        f'Every drawn run gains the riser total plus {p.allow:g} ft at each end before rounding upward.',
        f'Count {sum(sources.values())} branches for drop. Transformer primary includes '
        f'{100*p.loss:g}% losses. Secondary uses nominal output. Dedicated motor, cooling, drive '
        'and elevator conductors inherit upstream drop as branches at equipment current. Lighting '
        f'and hard-wired loads use connected current, receptacles {100*p.receptacle:g}% of device '
        f'rating. Fire pump {pump.id} is separate under Article 695. '
        f'At {pump.lra:g} A start, line loss is {pump_start:.4f}% against {p.starter:g}%. '
        f'At {pump.vd:g} A running, it is {sol.cumulative[pump.id]:.4f}% against {p.running:g}%.',
        '| Path | Destination | Spent, % | Branches inheriting | Total budget left, % |\n|---|---|---:|---:|---:|'])
    for k,v in feeder.items():
        bus=p.lines[k].end
        text[-1]+=f'\n| {" → ".join(p.paths[k])} | {bus} | {v:.4f} | {sources[bus]} | {p.total-v:.4f} |'
    text.extend([
        '## Installation and cost',
        f'{sum(o.phase.metal=="AL" for o in sol.plan.values())} circuits use aluminium where permitted '
        f'at # {p.min_al} AWG or larger with AL/CU terminations, others copper. Use XHHW-2 '
        'phase conductors. No 120 V circuits are scheduled. Each two-wire line-to-line or '
        'three-phase set includes a green copper THHN/THWN-2 EGC sized by Table 250.122 on the '
        'installed device, including service. For enlargement, compare area with the smallest '
        'admissible ampacity-only size of that material at that set count, multiply the base EGC '
        'area by this ratio and round up. No reduced termination tails. '
        f'The {f["distinct_large_sizes"]} large phase sizes are {f["large_size_inventory"]}.',
        f'Tray grouping includes {sol.ntray} current-carrying conductors with {p.sun:g} W/m² '
        f'insolation. The single-layer sum including EGC is {f["tray_sum_od_in"]:.3f} in, allowed '
        f'{p.tray*p.use:.3f} in. For raceways, start at the vendor reference size and check area '
        'including EGC, plus jam ratio for three conductors. Keep identical parallel sets.',
        'The integer program selects a group option per duct bank and an option per remaining '
        'circuit. Separate tray counts and both sides of the conductor price break are enumerated. '
        'Each bound below concerns this discretization, material policy and eligible catalog only. '
        'Existing tray and duct infrastructure are excluded from new costs. Charge two set ends '
        'per set. Interior steel raceways are priced on the same length as the conductors.',
        '| Tray CCC | Discount | Installed USD | Lower bound USD |\n|---:|---:|---:|---:|'+''.join(
            f'\n| {n} | {d:.0%} | {cost:,.2f} | {bound:,.2f} |' for n,d,cost,bound,status in sol.scenarios),
        f'The order break is {p.break_ft:,.0f} ft. Apply {sol.discount:.0%} only to wire material '
        f'and pulling labour. Wire USD {costs["conductor_usd"]:,.2f}, make-up '
        f'{costs["termination_usd"]:,.2f}, raceway {costs["raceway_usd"]:,.2f}. '
        f'Material {costs["material_usd"]:,.2f} plus labour {costs["labor_usd"]:,.2f} '
        f'equals USD {costs["total_usd"]:,.2f} before display rounding.'])
    margins=[(thermal_headroom(p,o),k) for k,o in sol.plan.items() if o.rise>0]
    if margins:
        scale,k=min(margins)
        o=sol.plan[k]
        self_k=(90-o.line.ambient-o.rise)*(o.line.current/o.sets/o.thermal)**2
        text.extend(['## How much mutual heating can this assignment absorb?',
            f'{k} is first to run out of thermal allowance. At its design current the self-heating term '
            f'is {self_k:.4f} K. Neighbours contribute {o.rise:.4f} K in the hottest position. '
            f'The available rise is {90-o.line.ambient:.4f} K. Multiplying every neighbouring operating '
            f'current by a factor a multiplies the second term by a². The positive heat kernels put the '
            f'worst case at the upper endpoints of the current intervals. Solving this inequality gives '
            f'a = {scale:.5f}, or {(scale-1)*100:.3f}% headroom. This local stress holds the required duty, '
            'soil properties and voltage calculation fixed. It does not authorize an increase in demand.',
            '| Circuit | Mutual rise K | Neighbour current factor at limit |\n|---|---:|---:|\n'+'\n'.join(
                f'| {key} | {sol.plan[key].rise:.4f} | {cap:.5f} |' for cap,key in sorted(margins))])
    if hasattr(sol,'extra'):
        fraction,tight,alt=sol.extra
        head,k=min((o.amp*o.sets-o.line.current,key) for key,o in sol.plan.items())
        o=sol.plan[k]
        text.extend(['## Cost of a capacity margin',
            f'The smallest current allowance occurs at {k}. The corrected rating of '
            f'{o.amp:.5f} A times {o.sets} set(s) leaves {head:.5f} A above the design current '
            f'of {o.line.current:.5f} A. A zero allowance meets an inclusive threshold exactly. '
            f'For sensitivity only, require {100*fraction:g}% additional ampacity on every circuit. '
            'Keep operating loads, voltage calculations and minimum grounding basis fixed. '
            'Any actual load increase needs a new thermal and voltage study. '
            'The constraint changes eligibility for '+', '.join(sorted(tight))+'.'])
        if alt is None:
            text.append('No complete alternate purchase was found at this margin.')
        else:
            revised=[k for k,o in sol.plan.items() if (o.phase,o.sets)!=(alt.plan[k].phase,alt.plan[k].sets)]
            difference=alt.cost-sol.cost
            text.append(f'The alternate purchase costs USD {alt.cost:,.2f} '
                        f'({difference:+,.2f} USD relative to the issued order). '
                        'Phase selection or set count changes at '+', '.join(sorted(revised))+'.')
    if check:text.extend(['## Sensitivity check',check])
    return '\n\n'.join(text)+'\n'


def issue(rec,p,sol,check=''):
    rows=wires(p,sol)
    ledger,costs=accounts(p,sol)
    front,ducts=parameters(rec,p,sol,costs)
    return bundle({'wire_schedule.csv':rows,'E-621_wire_schedule.dxf':layout(p,rows),
       'design_basis.md':narrative(rec,p,sol,front,costs,check),
       'calc_book.xlsx':workbook({'front_sheet':(FRONT,front),'duct_assignment':(['circuit','set','duct'],ducts),
                                  'cost_ledger':(LEDGER,ledger)}),
       'constraint_register.xlsx':workbook({'Register':(REGISTER,register(rec,p,sol))})})


def check_layout(raw,rows,project):
    doc=dxf(raw)
    if doc.units!=4:raise ValueError('schedule drawing units')
    marks=list(drawing_guard.text_anchors(doc,{'E-HEAD','E-SCHD','E-SOURCE'}))
    if not any(project in t and 'E-621' in t for _,_,t in marks):raise ValueError('title block')
    labels={'ID':'circuit','From':'from','To':'to','Phase':'size','Mat':'material',
            'EGC':'egc_size','Ducts':'duct_ids'}
    numbers={'ft':'length_ft','Sets':'sets','A-design':'design_current_a','A/set':'corrected_ampacity_a',
             'A-drop':'vd_load_a','%VD':'vd_pct','%cum':'cumulative_vd_pct','C':'ambient_c','CCC':'ccc',
             'A-trip':'ocpd_a','V':'system_voltage_v','Ph':'phases','PF':'power_factor',
             'R75':'r_ohm_per_kft','X':'x_ohm_per_kft','Vdrop':'drop_v'}
    return drawing_guard.schedule(marks,rows,'ID',labels,numbers)


def replay(data,p):
    from balance import reconcile
    columns=dict(n=['sets','1'],rating=['corrected_ampacity_a','A','5e-8'],
                 demand=['design_current_a','A','5e-8'])
    spec=dict(file='issued.zip',member='wire_schedule.csv',by=['circuit'],columns=columns)
    test=dict(mode='equation',inputs=[spec],left='rating*n',right='demand',unit='A',sense='>=',tolerance=0)
    margin=reconcile(test,{'issued.zip':data})
    if margin['violated']:raise ValueError('printed schedule falls short of its demand')
    files=reopen(data)
    doc=json.JSONDecoder().raw_decode(files['design_basis.md'].decode().split('\n',1)[1])[0]
    calc=sheets(files['calc_book.xlsx'])
    register=sheets(files['constraint_register.xlsx'])['Register']
    if register[0]!=REGISTER or not register[1:] or len(register)>401:raise ValueError('criteria')
    front={r[0]:r[1] for r in calc['front_sheet'][1:]}
    duties={(k,int(j)):s for k,j,s in calc['duct_assignment'][1:]}
    if len(front)!=len(calc['front_sheet'])-1 or len(duties)!=len(calc['duct_assignment'])-1:
        raise ValueError('duplicate front sheet or duct key')
    if doc['codes_of_record']!=p.codes or doc['voltage_drop']['transformer_reset'] is not False:
        raise ValueError('voltage or adoption policy mismatch')
    for k,value in doc['environment'].items():
        # The schedule writer stores seven decimals.
        if not math.isclose(value,front[k],rel_tol=0,abs_tol=5.01e-8):raise ValueError('environment mismatch')
    rows=files['wire_schedule.csv']
    if len(rows)!=len(p.lines) or set(r['circuit'] for r in rows)!=set(p.lines):
        raise ValueError('circuit census')
    check_layout(files['E-621_wire_schedule.dxf'],rows,p.project)
    tray_n=0
    tray_od=0
    large=set()
    price=np.zeros(2)
    cable=np.zeros(2)
    feet=0
    power={}
    parsed={}
    for row in rows:
        k=row['circuit']
        c=p.lines[k]
        n=int(row['sets'])
        w=p.catalog[row['material'],row['size']]
        g=p.catalog['CU',row['egc_size']]
        if list(row)!=WIRE or not 1<=n<=c.sets or w.area>c.largest or row['from']!=c.start or row['to']!=c.end:
            raise ValueError('route or lugs')
        if w.area>p.catalog['CU','1'].area:large.add(w.size)
        race=float(row['raceway_trade_in'] or 0)
        if race!=fitting(p,c,w,g):raise ValueError('raceway')
        x,v,pct=voltage(c,w,n)
        length=n*c.length
        feet+=length*(c.ccc+1)
        if tray(c):
            tray_n+=n*c.ccc
            tray_od+=n*(w.od*c.ccc+g.od)
        cable+=length*(np.array(w.costs)*c.ccc+g.costs)
        price+=length*np.array(p.conduit.get(race,(0,0)))+2*n*np.array(w.termination)
        slots=row['duct_ids'].split()
        if c.bank:
            if len(slots)!=n or slots!=doc['duct_assignment'][k]:raise ValueError('duct census')
            for j,s in enumerate(slots,1):
                if (c.bank,s) in power or s!=duties[k,j]:raise ValueError('duplicate or inconsistent duct')
                power[c.bank,s]=p.lf*c.ccc*(c.actual/n)**2*w.hot
        parsed[k]=(c,row,n,w,g,slots,pct)
        for key,val in zip(('length_ft','design_current_a','vd_load_a','power_factor','ambient_c','r_ohm_per_kft',
                            'x_ohm_per_kft','vd_pct','drop_v','ocpd_a','system_voltage_v','phases'),
                           (c.length,c.current,c.vd,c.pf,c.ambient,w.r,x,pct,v,c.ocpd,c.volts,c.phases)):
            if abs(float(row[key])-val)>1e-5:raise ValueError(key)
    if tray_od>p.tray*p.use or len(large)>p.max_size or len(power)!=len(duties):raise ValueError('global resources')
    if not math.isclose(tray_od,front['tray_sum_od_in']) or len(large)!=front['distinct_large_sizes']:
        raise ValueError('shared resources mismatch')
    if set(doc['duct_assignment'])!={c.id for c in p.lines.values() if c.bank}:raise ValueError('bank coverage')
    price+=cable*(1-p.discount if feet>=p.break_ft else 1)
    ledger=calc['cost_ledger']
    if any(abs(price.sum()-z)>.001 for z in (ledger[-1][-1],doc['cost']['total_usd'],front['total_usd'],
                                             sum(r[-1] for r in ledger[1:-1]))):raise ValueError('order reconciliation')
    if not np.allclose(price,ledger[-1][3:5],atol=1.e-4,rtol=0):raise ValueError('material/labour split')
    rise_max=0
    vd_slack=[]
    thermal_slack=[]
    for k,(c,row,n,w,g,slots,pct) in parsed.items():
        rise=0.
        if c.bank:
            bank=p.banks[c.bank]
            for s in slots:
                xi,yi=bank.xy[bank.slots.index(s)]
                mutual=0.
                for (b,d),watts in power.items():
                    if b!=c.bank or d==s:continue
                    xj,yj=bank.xy[bank.slots.index(d)]
                    mutual+=watts*p.rho/math.tau*math.log(math.hypot(xi-xj,yi+yj)/math.hypot(xi-xj,yi-yj))
                rise=max(rise,mutual)
            rise_max=max(rise_max,rise)
        candidates=sizes(p,c,w.metal,n,tray_n,rise)
        if w not in candidates or g!=egc(p,c,w,candidates[0]):raise ValueError('thermal or EGC')
        amp=min(heat(p,c,w,tray_n,rise),limit(c,w))
        if abs(amp-float(row['corrected_ampacity_a']))>1e-5:raise ValueError('ampacity drift')
        if int(row['ccc'])!=(tray_n if tray(c) else c.ccc):raise ValueError('CCC drift')
        thermal_slack.append((amp*n/c.current-1,k))
        end=sum(parsed[s][-1] for s in p.paths[k])
        if abs(float(row['cumulative_vd_pct'])-end)>1.e-5:raise ValueError('drop path')
        if c.mode=='feeder' and abs(doc['voltage_drop']['feeder_chain_pct'][k]-end)>1e-5:
            raise ValueError('voltage narrative mismatch')
        if c.mode=='pump':
            slack=min(p.running-end,p.starter-end-pct*(c.lra/c.vd-1))
        elif c.mode=='branch':slack=min(p.branch-pct,p.total-end)
        else:slack=p.feeder-end
        if slack<-1e-6:raise ValueError('voltage budget')
        vd_slack.append((slack,k))
    if max(abs(rise_max-copy['mutual_heating_rise_k']) for copy in (front,doc))>1e-5:
        raise ValueError('mutual heat')
    return dict(lines=len(rows),cost=round(float(price.sum()),2),feet=feet,peak=float(rise_max),
                voltage=min(vd_slack),ampacity=min(thermal_slack),register=len(register)-1,
                rounding_screen=dict(robust=margin['certified'],review=margin['unresolved'],
                                     worst=margin['key'],allowance_A=margin['margin_bounds']))


def sensitivity(p,sol,choice):
    """Vary a single planning constraint. Keep the actual issued selection unchanged."""
    from copy import copy
    from cables import solve
    other=copy(p)
    reserve=0.
    if choice=='stock':
        other.max_size-=1
        question='Reduce the large phase inventory by one size'
    elif choice=='discount':
        other.break_ft=math.inf
        question='Remove the campus break'
    else:
        reserve=.10
        question='Reserve another 0.10 percentage point on every voltage path'
    try:alt=solve(other,reserve)
    except ValueError:
        return question+'. No portfolio was found under this extra restriction. Retain the specified basis.'
    changed=sum((o.phase,o.sets)!=(alt.plan[k].phase,alt.plan[k].sets) for k,o in sol.plan.items())
    return (question+f'. Re-optimization gives USD {alt.cost:,.2f} ({alt.cost-sol.cost:+,.2f} against base), '
            f'with {changed} circuit{"s" if changed!=1 else ""} changing phase selection or set count. This comparison varies '
            'only the stated planning assumption. It leaves the filed network unchanged.')
