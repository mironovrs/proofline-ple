"""Construct, reopen and reconcile a closed water commissioning archive."""
from collections import defaultdict
import math
import re
from circuits import (trace,standard,treat,allocation,plan,ledger,occupancies,supply,split_time)
from recordset import plain,numeric,lookup
from issue import bundle,reopen
from reservations import retained
from cost_shares import apportioned, table as allocation_table
from water_audit import peak_note


def rounded(value):
    return round(value,6) if isinstance(value,float) else value


def matrix(cid,g,c,l):
    rows=[]
    def add(gate,key,method,op,limit,unit,basis,doc=c['doc']):
        rows.append(dict(circuit_id=cid,gate=gate,parameter=key,method=method,
            sample_point_tag=l['manhole'] if gate=='DISCHARGE' else g['drain'],
            threshold_op=op,threshold_value=rounded(limit),units=unit,basis_doc=doc,basis_clause=basis))
    rinse='5-7.3.2.2'
    add('RINSE','conductivity','calibrated meter at reference temperature','<=',c['cond_max'],'microS/cm',rinse)
    for op,ph in zip(('>=','<='),c['ph_window']):
        add('RINSE','pH','two-point calibrated electrode',op,ph,'pH',rinse)
    add('PASSIVATION','inhibitor residual as SiO2','silicate photometry','>=',c['silica_film'][0],
        'ppm','Table 5-15')
    for op,ph in zip(('>=','<='),l['ph_range']):
        add('DISCHARGE','pH','held batch test',op,ph,'pH','Local limits','SW-03')
    add('DISCHARGE','temperature','immersed thermometer','<=',l['temp'],'degF','Local limits','SW-03')
    add('DISCHARGE','total suspended solids','laboratory gravimetric result on held batch','<=',
        l['solids'],'mg/L','Local limits','SW-03')
    for k,v in l['metals'].items():
        add('DISCHARGE',k+' total','accredited laboratory metals panel','<=',v,'mg/L','Local limits','SW-03')
    add('TURNOVER','inhibitor residual as SiO2','silicate photometry','>=',c['silica'][0],'ppm','6-2.2.5')
    add('TURNOVER','total aerobic bacteria','certified count, exclusive bound, reject equality','upper limit',
        c['bacteria'],'CFU/mL','Table 6-3')
    if g['copper']:
        add('TURNOVER','tolyltriazole','azole test','>=',c['azole'],'ppm','6-2.2.5')
    return rows


def register(rec,groups,c,l,pumps,products):
    items=[]
    all_circuits=','.join(groups)
    def rule(doc,clause,name,value='',scope=all_circuits):
        items.append(dict(id=f'R{len(items)+1:03d}',document=doc,clause=clause,
                          requirement=name,value=rounded(value),items_bound=scope))
    spec=c['spec'].replace('SECTION ','')
    pipe=lookup(r'SECTION ([\d ]+\d)',plain(rec.text('^23_21_')))
    admin=lookup(r'SECTION ([\d ]+\d)',plain(rec.text('^01_91_')))
    h=next(iter(groups.values()))
    spec_text=plain(rec.text('^23_25_'))
    hose=plain(rec.text('^VD-.*Hose'))
    opening=numeric(r'nominal ([\d.]+) micron opening',hose)
    loss=numeric(r'Pressure drop, clean ([\d.]+) ft',hose)
    ref=numeric(r'rated flow of ([\d.]+) gpm',hose)
    for section,topic,value in [
      ('1.2','Hydraulic method authority','DOE-HDBK-1012/3-92'),
      ('1.2','Public treatment works restrictions','40 CFR 403'),
      ('1.2','Chemical hazard communication','29 CFR 1910.1200'),
      ('1.5','Rinse conductivity and pH tests','RINSE'),('1.5','Film inhibitor residual test','PASSIVATION'),
      ('1.5','Outlet temperature, pH and local acceptance tests','DISCHARGE'),
      ('1.5','End point checks at return to service','TURNOVER'),
      ('3.2','Fluid density lbm/ft3',numeric(r'density ([\d.]+) lbm/ft3',spec_text)),
      ('3.2 a','Distribute total flow equally among parallel legs','equal'),
      ('3.2 b','Laminar Reynolds cutoff',numeric(r'Below Re (\d+)',spec_text)),
      ('3.2 b','Use implicit turbulent friction relation','Colebrook-White'),
      ('3.2 c','Fittings enter Darcy length with straight runs','length equivalent'),
      ('3.2 d','Trace the controlling circulation path','main path'),
      ('3.2 e','Parallel units see equal flow shares','parallel'),
      ('3.2 f','Restrict pump interpolations to published flows','no extrapolation'),
      ('3.4','Dose on circuit inventory including isolated equipment','system volume'),
      ('3.4','Cleaning contact hours',c['contact']),
      ('3.4','Inspect and clean strainers at drain','each drain'),
      ('3.5','Programme selection authority for metallurgy','paragraph text'),
      ('3.5','Active copper protection where wetted',c['azole']),
      ('3.6','Integer volume displacements per circuit','exponential'),
      ('3.6','Donor must pass rinse before transfer','finish to start'),
      ('3.7','Remove noncompliant effluent by tanker','HAUL'),
      ('3.8','Minimum circulation after final charge in minutes',60*c['circulate']),
      ('3.8','Inventory retained at turnover','incremental dose'),
      ('3.9','Maximum number of outgoing cascade links',1),
      ('3.9','Donor and receiver book the same transfer','receiver flush volume'),
      ('3.10 a','Rental period in hours',24),('3.10 b','Crew engagement period in hours',12),
      ('3.10 c','Allocate water cost at the programme average','pooled'),
      ('3.10 d','Effluent charge by disposal route','meter or haul'),
      ('3.10 e','Round packaging per dose','ceiling'),
      ('3.10 a','Share a rental charge by time held within each day','unit hours'),
      ('3.10 b','Share a shift by attended time spread over each reservation','attendance hours'),
      ('3.10 f','Hydro pump and transfer tanks in mobilisation','included')]:
        rule(spec,section,topic,value)
    rule('M-601','Note 2','Flow and developed length use a single leg','per leg')
    rule('M-601','Note 3','Fittings multiplier','sum L/D')
    rule('M-601','Note 4','Pipe bore source','scheduled diameter')
    rule('M-601','Note 5','Only use the current distribution revision','Rev C')
    for i,desc in enumerate(('Scale equipment pressure drop with flow squared','Enforce allowable drop',
            'Respect equipment pressure ceiling','Remove bypassable devices from the flush volume',
            'Keep full-bore zero loss','Distinguish rated drop from maximum drop'),1):
        rule('M-602','Note '+str(i),desc,2 if i==1 else 'equipment schedule')
    rule('M-603','Note 1','Close line membership at drawing boundaries','tie-in pair')
    rule('M-603','Note 2','Locate temporary connections','tie-in valves')
    rule('SW-01','Crew limit','Maximum commissioning crews',numeric(r'No more than (\d+) crews',plain(rec.text('^SW-.*Construction_Water'))))
    for doc,clause,topic,value in [
            ('SW-01','1','Metered price per thousand gal',l['rates'][0]),
            ('SW-01','2','Delivered price per thousand gal',l['rates'][1]),
            ('SW-01','2','Apportion draws across midnight','occupied hours'),
            ('SW-02','Results','Supply temperature F',c['temperature']),
            ('SW-03 Rev '+l['valid'],'2','Charge per thousand gal',l['discharge']),
            ('SW-03 Rev '+l['valid'],'3','Authorized test point',l['manhole']),
            ('SW-03','Local limits','Maximum pH at outlet',l['ph_range'][1]),
            ('SW-03','Local limits','Suspended solids limit mg/L',l['solids']),
            ('SW-03','General conditions 3','Record volume, pH and temperature','every discharge'),
            ('SW-03','General conditions 4','Sample held batch before discharge','before release'),
            ('VD-05','Temporary basket strainer','Mesh opening in microns',opening),
            ('VD-05','Temporary basket strainer','Clean head loss in ft',loss),
            ('VD-05','Temporary basket strainer','Clean loss reference flow in gpm',ref),
            ('VD-05','Temporary basket strainer','Remove before contractual handover','TM-4'),
            ('VD-05','Note 2','Basket inspection and cleaning','each drain'),
            ('VD-07','Section 2','Check hazard classification and warning','SDS'),
            ('VD-07','Section 4','Confirm first aid provisions','SDS')]:
        rule(doc,clause,topic,value)
    for key,value in l['metals'].items():
        rule('SW-03','Local limits','Total '+key+' in mg/L',value)
    for clause,topic,value in [
            ('5-7.3.2.2','Conductivity deviation percent',round(100*(c['cond_max']/c['conduct']-1),6)),
            ('5-7.3.2.2','Rinse lower pH',c['ph_window'][0]),
            ('5-7.3.2.2','Rinse upper pH',c['ph_window'][1]),
            ('6-2.2.5','Maximum silicate maintenance ppm',c['silica'][1]),
            ('6-2.2.5','Minimum service pH',c['service'][0]),
            ('6-2.2.5','Maximum service pH',c['service'][1])]:
        rule(c['doc'],clause,topic,value)
    for clause,key,material in [('Table 5-15','silica_film','silicate'),('Table 5-14','azole_film','azole')]:
        for label,value in zip(('Min ppm','Max ppm','Min pH','Max pH','Min days','Max days'),c[key],strict=True):
            rule(c['doc'],clause,label+' for '+material,value)
    for code,product in products.items():
        scope=','.join(k for k,g in groups.items() if any(d['product_id']==code for d in g['chem']))
        if not scope:continue
        for key,what in [('pack','whole package quantity'),('price','package cost USD'),('lead','lead time days'),
                         ('fraction','active percent'),('density','density lb/gal'),('application','application basis')]:
            value=product.get(key)
            if key=='application' and value:
                # Record only the numerical application ratio used in the design.
                value=' / '.join(re.findall(r'[\d,.]+\s*gal\b',str(value))) if product['role']=='cleaner' else ''
            if value not in (None,''):rule('VD-06','Quotation Rev B',code+' '+what,value,scope)
    for section,topic,value in [
      ('1.1','Closed-loop design boundary','closed'),('1.2','Current treatment authority',c['doc']),
      ('1.5','Per-circuit test and acceptance log','CX-03'),('1.6','Identify least relative headroom','fraction'),
      ('3.2','Calculation viscosity in square feet per second',numeric(r'kinematic viscosity ([\d.e+-]+)',spec_text)),
      ('3.2','Mass basis in pounds per gallon',c['density']),
      ('3.2','Equal flow in parallel units and no curve extrapolation','parallel'),
      ('3.3','Minimum initial displacements',1),('3.4','Isolate vulnerable equipment','bypass'),
      ('3.5','Metal-compatible passivation and closed-loop maintenance','polysilicate'),
      ('3.6','Maximum number of incoming cascade links',1),('3.7','Authorized release or permitted haul',l['cap']),
      ('3.8','Retain standing water when target increases','RETAIN_AND_TOP_UP'),
      ('3.9','Reconcile draw with waste and retained volume','system volume'),
      ('3.10','Commit individual rental days and crew shifts','calendar periods')]:
        rule(spec,section,topic,value)
    for clause,name,value in [
      ('2.1','Respect specified pipe material','schedule'),
      ('2.4','Apply weakest assembled pressure rating',min(e['rating'] for g in groups.values() for e in g['equipment'])),
      ('3.3','Required test pressure in psig',h['psi']),('3.3','Test hold in minutes',h['hydro']*60)]:
        rule(pipe,clause,name,value)
    for q in sorted({p.roughness for g in groups.values() for p in g['pipes']}|{p.hose.roughness for p in pumps.values()}):
        rule(pipe,'2.2','Material absolute roughness in feet',q)
    repeat=[k for k,g in groups.items() if not g['accepted']]
    rule(admin,'1.3','Require the cited test record',
         f'{len(groups)-len(repeat)} accepted, {len(repeat)} require witnessed tests')
    rule(admin,'1.7','Coordinate utility capacity',
         f"{l['meter']:g} gal/day before exceptions plus up to {l['supplemental']:g} gal/day delivered")
    rule(admin,'1.9','Clear deficiencies before release',
         'Block turnover until all test results and corrective actions are signed off')
    for section,name,value in [
      ('5-3.6','Minimum velocity ft/s for foulant suspension',
       numeric(r'sufficient water velocity \(([\d.]+) feet per second',plain(rec.text('^UFC_3-230-')))),
      ('5-3.6','Active polymer ppm',c['polymer']),('5-7.3.2.2','Cleaning circulation hours',c['contact']),
      ('5-7.3.2.2','Circulation minutes before sampling',c['circulate']*60),
      ('5-7.3.2.2','Conductivity upper limit microS/cm',c['cond_max']),
      ('5-7.3.2.2','Rinse pH tolerance',c['ph_tolerance']),
      ('5-7.3.2.4','Start film protection','residual'),
      ('Table 5-14','Azole residual ppm',c['azole_film'][0]),
      ('Table 5-15','Silicate passivation ppm',c['silica_film'][0]),
      ('Table 5-15','Minimum film formation days',c['silica_film'][4]),
      ('Table 6-1','Closed-loop makeup hardness limit before softening',c['soft']),
      ('6-2.2','Screen by water temperature, metallurgy and cost','Polysilicate-Azole'),
      ('Table 6-2','Check the system class before the project metallurgy override','closed loop'),
      ('6-2.2.2','Exclude nitrite above combined chloride and sulfate in mg/L',c['nitrite_limit']),
      ('6-2.2.4','Check chloride plus sulfate for combined inhibitor suitability',c['chloride']+c['sulfate']),
      ('Table 6-3','Exclusive aerobic count limit per mL',c['bacteria']),
      ('6-2.2.5','Provide softening above hardness ppm',c['soft']),
      ('6-2.2.5','Silicate maintenance ppm',c['silica'][0]),('6-2.2.5','Azole ppm when copper wetted',c['azole'])]:
        rule(c['doc'],section,name,value)
    for doc,clause,name,value in [
      ('SW-01','1','Daily allowance gal',l['meter']),('SW-01','2','Daily supplemental maximum gal',l['supplemental']),
      ('SW-01','3','Rented equipment inventory',len(pumps)),('SW-01','3','Attended shift price USD',l['shift_price']),
      ('SW-02','Results','Supply conductivity microS/cm',c['conduct']),
      ('SW-02','Results','Supply hardness mg/L',c['hardness']),
      ('SW-02','Results','Supply chloride mg/L',c['chloride']),
      ('SW-02','Results','Supply sulfate mg/L',c['sulfate']),
      ('SW-02','Results','Supply pH',c['ph']),
      ('SW-03 Rev '+l['valid'],'2','Amended authorized volume gal',l['cap']),
      ('SW-03 Rev '+l['valid'],'3','Carry forward instantaneous limits',l['temp']),
      ('SW-03','Local limits','Minimum pH at outlet',l['ph_range'][0]),
      ('SW-03','Local limits','Maximum discharge temperature F',l['temp']),
      ('SW-03','General conditions','Sample held batch before release','record'),
      ('RFI-031','Response','Tanker rate per thousand gal',l['haul']),
      ('SI-04','3','Supplemental water unaffected',l['supplemental']),
      ('VD-05','Temporary basket strainer','Screen mesh',numeric(r'Screen (\d+) mesh',rec.text('^VD-.*Hose'))),
      ('VD-05','Temporary lay-flat hose','Supply plus return ft',next(iter(pumps.values())).hose.length),
      ('VD-05','Note 1','Lowest temporary pressure rating',numeric(r'Maximum working pressure ([\d.]+) psig',rec.text('^VD-.*Hose'))),
      ('VD-06','Note 1','Round each dose to packages','ceiling'),
      ('VD-06','Note 2','Allow supplier lead before mobilization','order register'),
      ('VD-06','Note 3','Apply spent solution data by metallurgy','batch test'),
      ('VD-06','Note 4a','Separate volume and residual bases','dose sheet'),
      ('VD-07','Section 8','Exposure protection','SDS'),
      ('40 CFR 403','403.5(b)(2)','Minimum pH subject to stricter permit',5),
      ('40 CFR 403','403.5(b)(5)','Thermal limit at works in Celsius',40),
      ('29 CFR 1910.1200','(e)','Document the hazard communication program','written'),
      ('29 CFR 1910.1200','(f)','Maintain compatible container labels','labels'),
      ('29 CFR 1910.1200','(g)','Provide accessible safety data sheets','SDS'),
      ('29 CFR 1910.1200','(h)','Provide information and training before exposure','training')]:
        rule(doc,clause,name,value)
    for day,val in l['exceptions'].items():rule('SI-04','1' if val else '2',f'Metered gal on day {day}',val)
    for pump in pumps.values():
        if pump.available:rule('SI-05','1','First available hour for '+pump.unit,pump.available)
    for f in rec.matches(r'^VD-.*FlushSkid.*pdf$'):
        model=lookup(r'\b(FS-\d+)\b',rec.text(f))
        pump=next(x for x in pumps.values() if x.unit.startswith(model+'-'))
        code=f.name.split('_')[0]
        rule(code,'Performance','Last curve flow gpm',pump.curve[-1][0])
        rule(code,'Electrical and mechanical','Connected load kW',pump.kw)
        rule(code,'Electrical and mechanical','Temporary hose internal diameter in',pump.hose.inches)
        rule(code,'Note 2','Use skid head before external losses','hose and basket')
        rule(code,'Commercial','Daily rate USD',pump.rent)
    for t in next(iter(rec.book('^CX-.*Milestones').values()))[1:]:
        rule('CX-01',t[0],'Programme day',t[2])
    for k,g in groups.items():
        rule('M-601','Pipe Schedule','Inside diameter of controlling run',g['duty']['diameter'],k)
        rule('M-602','Equipment Schedule','Check component bypasses',','.join(g['bypass']) or 'none',k)
        rule('M-603','Valve and Tie-In Schedule','Use indicated limits','/'.join(g['ties']),k)
        rule(g['sheet'],'Tie-in limits','Coverage of line tags',len(g['lines']),k)
        rule(g['iso'],'High point','Static lift ft',g['lift'],k)
        rule(g['iso'],'Low point drain','Sampling point in the circulating path',g['drain'],k)
        rule('CX-02',g['chart'] or 'Test record','Hydro evidence status','accepted' if g['accepted'] else 'test due',k)
        if g['accepted']:rule(g['chart'],'Hold','Confirmed hold minutes',g['hydro']*60,k)
        for eq in g['equipment']:
            if eq['id'] not in g['bypass']:
                for param,info in [('limit','Maximum differential ft'),('particle','Maximum particle microns'),
                                   ('temp','Maximum temperature F'),('rating','Pressure rating psig')]:
                    rule('M-602','Equipment Schedule',eq['id']+' '+info,eq[param],k)
        rule('VD-06','Note 3','Spent conductivity microS/cm',g['spent'],k)
        rule('VD-06','Note 3','Spent pH',g['spentph'],k)
        for metal,qty in g['metals'].items():rule('VD-06','Note 3','Spent '+metal+' mg/L',qty,k)
        rule('SW-04','Temporary Power','Location capacity kW',g['kw'],k)
        rule('E-701',g['loc'],'Check connected load against panel rating',g['kw'],k)
        rule(spec,'3.3','Required velocity every leg ft/s',g['speed'],k)
        rule(spec,'3.6','Mixing efficiency',g['eta'],k)
        if g['zinc']:rule('RFI-022','Response','Confirm wetted surface','galvanized',k)
        if g['aluminium']:
            rule('VD-04','Note 1','Aluminium service pH upper limit',c['service_limit'],k)
            rule('VD-04','Note 2','Isolate vulnerable cold plates','temporary bypass',k)
        if 'coil bank' in g['bank']:rule('VD-04','Note 4','Dry fins are outside wetted path','copper',k)
        if 'heat exchanger' in g['bank']:
            rule('VD-03','Note 2','Isolate during temporary cleaning','bypass spool',k)
            rule('VD-03','Note 5','Distinguish rated and limiting pressure drops','schedule',k)
    return items



def report(groups,c,l,pumps,events,water,work,cost,mesh,review):
    costs=sum(cost.values())
    waste=sum(x['waste'] for x in work.values() if x['route']=='SEWER')
    wet=sum(x['draw'] for x in work.values())
    cascade=sum(g['donated'] for g in groups.values())
    missing=', '.join(g['chart']+' ('+k+')' for k,g in groups.items() if not g['accepted'])
    combined=c['chloride']+c['sulfate']
    exclusion=('rules out the nitrite option' if combined>c['nitrite_limit']
               else 'does not by itself exclude the nitrite option')
    accepted_charts=', '.join(g['chart'] for g in groups.values() if g['accepted'])
    pieces=[f"""# Commissioning sequence and design basis

This is a simulated design for qualified review. Do not release equipment for service from this calculation alone.

## Decisions before mobilization

Use {c['doc']} for the closed treatment program. Set aside the cancelled 2005 document. Apply the cleaning procedure and passivation tables only to the duties expressly invoked by the project. Exclude superseded P&IDs from the takeoff. Follow the active tie-in pairs, including the issued branch revisions. The galvanized fill service confirmed by the RFI is intentional. A dry fin does not create a wetted aluminium surface. The pressure drop developed at rated flow is distinct from the allowable drop in the mechanical schedule.

SW-03 revision {l['valid']} changes the authorized total from {l['old_cap']:,.0f} to {l['cap']:,.0f} gal. This supersedes the older volume in the RFI. Keep the local limits, the tanker quotation and the sampling conditions. Use the site instructions for meter restrictions and delayed pump delivery. The water allocation is a tariff boundary. Daily draw cannot exceed that day's meter allowance plus {l['supplemental']:,.0f} gal.

The partial test log is insufficient on its own. Accept the corroborated charts {accepted_charts}. Missing or unconfirmed evidence for {missing} triggers a test before cleaning. Keep isolation boundaries locked, install the dedicated hydrostatic test pump, vent high points, provide rated relief and obtain a witnessed pressure and leakage record. Do not use the flush skids for proof testing. Stop on any unverified rating.

## Circulation and end points

The supply certificate gives chloride of {c['chloride']:g} and sulfate of {c['sulfate']:g} mg/L. Their sum of {combined:g} mg/L {exclusion} at the {c['nitrite_limit']:g} mg/L threshold in 6-2.2.2. Under section 3.5 the treatment paragraph governs where Table 6-2 is silent on metallurgy. Section 6-2.2.5 admits the selected silicate program and specifically addresses wetted aluminium. Verify the laboratory lot and softened-water conductivity before release. Obtain written confirmation of the proposed film chemistry before dosing because the supplemental silicate table and the primary phosphate table serve different roles and phosphate is absent from the quotation.

Use the fitted tie-in bypasses and the {mesh:g} mesh temporary strainer. Keep debris out of the protected devices. Verify positive isolation and provide fine filtration to each more restrictive particle rating. Bound the temperature and differential pressure by each equipment schedule limit. Clean baskets at every drain and remove temporary strainers and bypasses before turnover. Return each component to service under its own flow limit. The declared skid duty applies to the temporary circulation path.

I divided flow between parallel legs, solved the Colebrook equation and added equivalent fitting lengths, straight main losses, unreplaced component losses, lift and branch accessories. Each parallel skid sees an equal share of flow and its own hose and strainer. I reserve 1% of available head on every branch and report the pair of heads at the smallest remaining margin. Check balancing and the field pump curves before operation. Maintain the selected velocity through every displacement. Occupied time includes scheduled pauses under reservation. Keep cleaning circulation continuous for at least {c['contact']:g} h. Do not count unoccupied gaps toward contact.

Use the chemical schedule for each circuit. Base active additions on the full system volume, including bypassed equipment. The cleaning product uses a volumetric rate. The supply hardness of {c['hardness']:g} mg/L exceeds the {c['soft']:g} mg/L trigger. Provide softening and confirm the treated supply before use. Verify the laboratory ions before selecting any alternate program. Use polysilicate-azole under the closed-system paragraph, including for aluminium. Avoid alkaline cleaning of zinc and aluminium surfaces. Use the intersection of pH limits for copper and silicate. Treat the printed duration units in the azole dosage column as a dimensional conflict and confirm the active residual with the supplier before dosing.

Repeat rinses until clarity and suspended solids match makeup, conductivity is at most {c['cond_max']:.2f} microS/cm and pH lies in {c['rinse_ph'][0]:.2f} to {c['rinse_ph'][1]:.2f}. Transfer only a tested clean displacement via a portable holding tank after the donor has passed. No donor supplies two receivers. Reserve {cascade:,.1f} gal in total transfers. The model assumes full displacement volume even with partial bypass. Retain the last fill, charge for passivation and circulate for at least {60*c['circulate']:g} minutes beyond the displacement. Release the skid during the film hold. Restore the full inventory with treated makeup and the incremental maintenance addition. Sample while circulating after the specified recirculation. Apply the strict count limit below {c['bacteria']} CFU/mL.

## Water, effluent and safety

Total draw is {wet:,.2f} gal. Sewer volume is {waste:,.2f} gal at {l['manhole']}. The remaining flows are retained or go by vacuum tanker to a permitted facility. Segregate metal-bearing cleaning streams. Hold each proposed discharge batch for measured pH, temperature, solids and metals checks before opening the meter. Reject any failing batch to haulage and recalculate cost. Do not dilute to circumvent a limit. No discharge to stormwater or a surface water body is authorized. Record every release and collect the checklist and test reports before sign-off.

Maintain a written hazard communication program with a chemical inventory, the safety data sheets (SDS) available to every shift, container labels including secondary vessels, product identifiers, signal words, pictograms and hazard and precautionary statements. Coordinate with other employers. Train staff before initial use, nonroutine work or new exposure. Confirm each SDS, compatibility, containment, eyewash, emergency shower and response plan. Use the indicated chemical-resistant gloves, splash goggles, face shield and protective clothing. Isolate spills, prevent entry to drains and follow the product-specific emergency and first aid instructions. Stop for competent review of changes.

## Cost and governing margins

The plan costs USD {costs:,.2f} on the stated tariff. Rental accrues once per unit-day and attendance once per occupied crew-shift. Order whole packs separately per dose before summing. The five relative margins below use skid head, rinse conductivity, authorized volume, peak daily draw and panel capacity. The shared meter and discharge constraints use site-wide totals.
"""]
    if 'comparisons' in next(iter(groups.values())):
        study=next(iter(groups.values()))
        results=study['comparisons']
        blocks,trials,changes,fills=study['translation']
        labels=('Greedy','No later than greedy','Before retiming','Issued')
        pieces.append('### Calendar trade-off\n\nKeep the same transfer order, treatment and disposal plan. '
                      'Search shift starts and continuous occupancy windows with a bounded set of partial schedules. '
                      'Charge each distinct unit-day and engaged shift once. '
                      f'Tested {trials} shifts of {blocks} work blocks and {fills} final fill arrangements. '
                      'The dwell screen counts all hours between passivation and top-up, including idle hours. '
                      'Minimize total time beyond the treatment window before comparing cost. '
                      'This is a bounded search.\n\n'
                      '| Sequencing policy | End hour | Excess dwell h | Cost USD |\n|---|---:|---:|---:|\n'+'\n'.join(
                          f'| {label} | {finish:.3f} | {over:.3f} | {price+cost["chemicals"]:,.2f} |'
                          for label,(price,finish),over in zip(labels,results,study['wait_over'])))
        if study['wait_over'][-1]>0:
            pieces.append('**Review before issue.** Confirm the extended film period or retime the final fills.')
    pieces.append('### Release evidence\n\nConfirm suspended solids at or below '
                  f'{l["solids"]:g} mg/L by held-batch testing. A modelled concentration does not release a batch. '
                  'Use the authorized off-site route if any applicable condition fails. '
                  'At each drain check and clean the basket. Remove the temporary strainer by TM-4.')
    for k,g in groups.items():
        d=g['duty']
        margins={'skid head':d.get('min_fraction',1-d['required']/d['available']),
                 'rinse':1-g['endpoint']/c['cond_max'],
                 'discharge':1-waste/l['cap'],
                 'daily water':min(1-v/(supply(l,day)+l['supplemental']) for day,v in water.items()),
                 'power':1-d['power']/g['kw']}
        active=min(margins,key=margins.get)
        g['margins']=margins
        pieces.append(f"""### Circuit {k}

GOVERNING CONSTRAINT {k}: {active} (margin {margins[active]:.7f})

{g['sheet']} and {g['iso']} give {len(g['lines'])} lines and {g['lift']:.1f} ft of lift. The limiting segment is {d['segment']}. The planned {d['flow']:.2f} gpm requires {d['required']:.3f} ft against {d['available']:.3f} ft available. The exponential displacement estimate after {g['n']} passes is {g['endpoint']:.3f} microS/cm at mixing efficiency {g['eta']:.2f}. Reserve {g['hold']/24:g} days for film formation. Use {'transfer from '+g['inlet'] if g['inlet'] else 'fresh makeup for every rinse'}.
""")
        if 'next_stop' in d:
            low,high=d['interval']
            pieces.append(f"With {len(d['units'])} parallel unit(s) at equal flow and 1% of each unit's head "
                          f"held in reserve, the planning interval is {low:.5f} to {high:.5f} US gpm. "
                          f"The next higher flow on that grid fails on {d['next_stop']}. The smallest "
                          f"reserved head surplus occurs on {d['branch']}. Use the minimum fractional "
                          "head margin across all active units when comparing different checks. The "
                          "grid is a calculation convention. Confirm field control and metering resolution.")
        pieces.append(f"Draw the recirculated sample at {g['drain']} after purging the sampling leg. "
                      f"Test the held discharge at {l['manhole']} before release. "
                      f"Elapsed before top-up is {retained(events,k):.3f} hours. "
                      f"The applicable film window is {g['hold']:g} to {g['hold_max']:g} hours.")
        pieces.append('Relative margins • '+', '.join(f'{key} {v:.6f}' for key,v in margins.items())+'.')
        for item in g['equipment']:
            if item['id'] in g['bypass']:continue
            dp=item['dp']*(d['flow']/item['flow'])**2
            if dp>item['limit'] or c['temperature']>item['temp']:raise ValueError('in-line component limit')
            pieces.append(f"{item['id']} remains in line at {dp:.3f} ft versus {item['limit']:g} ft permitted. "
                          f"Check water at {c['temperature']:g} F against {item['temp']:g} F maximum. "
                          f"Confirm particle size at most {item['particle']:g} microns at the component inlet.")
    if review:pieces.append('## Independent pre-issue questions\n\n'+review)
    return '\n'.join(pieces)


def calculate(rec):
    from periods import optimize
    groups,pumps=trace(rec)
    c=standard(rec)
    products=treat(rec,groups,c)
    l=allocation(rec)
    initial=plan(groups,c,l,pumps)
    events,work,water,cost,n=optimize(groups,c,l,pumps,initial)
    return groups,pumps,c,products,l,events,work,water,cost,n


def issue(rec,calculation,review=''):
    groups,pumps,c,products,l,events,work,water,cost,n=calculation
    mesh=numeric(r'Screen (\d+) mesh',rec.text('^VD-.*Hose'))
    costs=cost.copy()
    chemistry=[]
    acceptance=[]
    orders={}
    flush=[]
    schedule=[]
    discharges=[]
    power=[]
    for cid,g in groups.items():
        acceptance.extend(matrix(cid,g,c,l))
        for dose in g['chem']:
            chemistry.append(dose)
            code=dose['product_id']
            product=products[code]
            lead=product['lead']
            order=orders.setdefault(code,dict(product_id=code,packages=0,lead_days=lead,order_by_day=-lead))
            order['packages']+=dose['packages']
    costs['chemicals']=sum(v['packages']*products[k]['price'] for k,v in orders.items())
    amounts={k:round(v,2) for k,v in costs.items()}
    amounts['total_usd']=round(sum(costs.values()),2)
    last={}
    for (cid,stage),(start,stop,opt) in sorted(events.items(),key=lambda kv:(kv[1][0],kv[0])):
        g=groups[cid]
        row=work[cid,stage]
        ident=cid+'-'+stage
        pred=[last[cid]] if cid in last else []
        if stage=='DRAIN_RINSE' and g['inlet']:pred.append(g['inlet']+'-DRAIN_RINSE')
        last[cid]=ident
        duty=opt or {}
        skid='+'.join(duty.get('units',()))
        protection=''
        if opt:
            protection=(f'{mesh:g} mesh strainer, polish to component limit, bypass '+
                        (', '.join(g['bypass']) or 'none'))
            if stage=='FINAL_FILL':
                protection+=' on temporary leg, remove at turnover and restore protected devices'
        flush.append({k:rounded(v) for k,v in dict(circuit_id=cid,stage=stage,skid_id=skid,
            skids_parallel=len(opt['units']) if opt else '',flow_gpm=duty.get('flow',''),
            governing_segment=duty.get('segment',''),governing_id_in=duty.get('diameter',''),
            velocity_fps=duty.get('velocity',''),reynolds=duty.get('reynolds',''),
            required_head_ft=duty.get('required',''),skid_head_avail_ft=duty.get('available',''),
            duration_h=stop-start,circuit_volume_gal=g['volume'],system_volume_gal=g['system'],
            passes={'INITIAL_FLUSH':1,'DRAIN_RINSE':g['n']}.get(stage,''),
            water_source=('CASCADE_FROM:'+g['inlet'] if stage=='DRAIN_RINSE' and g['inlet'] else 'MAKEUP'),
            water_volume_gal=row['draw'],discharge_route=row['route'],discharge_volume_gal=row['waste'],
            discharge_ph=row['ph'] if row['waste'] else '',discharge_temp_f=c['temperature'] if row['waste'] else '',
            test_pressure_psig=g['psi'] if stage=='HYDRO' else '',protection=protection,
            turnover_method='RETAIN_AND_TOP_UP').items()})
        schedule.append(dict(activity_id=ident,circuit_id=cid,stage=stage,predecessor_ids=','.join(pred),
            start_h=round(start,6),finish_h=round(stop,6),skid_id=skid,crew_id='' if stage=='HOLD' else 'CREW-1',
            water_draw_gal=round(row['draw'],6)))
        if row['waste']:
            discharges.append(dict(activity_id=ident,route=row['route'],volume_gal=round(row['waste'],5)))
        if opt:
            power.append(dict(activity_id=ident,location=g['loc'],connected_kw=opt['power'],available_kw=g['kw']))
    profile=[dict(day=d,draw_gal=round(v,5),metered_gal=round(min(v,supply(l,d)),5),
                  trucked_gal=round(max(0,v-supply(l,d)),5)) for d,v in sorted(water.items())]
    resources=dict(skid_assignment={k:list(g['duty']['units']) for k,g in groups.items()},
                   water_profile=profile,discharge_profile=discharges,power_check=power,
                   chemical_orders=list(orders.values()),cost=amounts)
    note=report(groups,c,l,pumps,events,water,work,costs,mesh,review)
    note+='\n\n## Supply planning\n\n'+peak_note(schedule,water)
    parts=apportioned(schedule,{(r['circuit_id'],r['stage']):r for r in flush},chemistry,
                      groups,pumps,products,c,l,costs)
    note+=('\n\n## Allocation in USD\n\n'
           'Allocate each unit-day by hours reserved and each crew-shift by attended hours. '
           'Spread attendance over occupied time. Apply one blended water price to total draw. '
           'Each disposal batch and rounded order stays with its circuit. '
           'Shares and totals round separately for display.\n\n'+allocation_table(parts)+'\n')
    data=bundle({'flush_plan.csv':flush,'chemistry_plan.csv':chemistry,'schedule.csv':schedule,
                 'acceptance_matrix.csv':acceptance,'resources.json':resources,
                 'constraint_register.csv':register(rec,groups,c,l,pumps,products),'MOP.md':note})
    return data,check(data,calculation)



def check(data,calculation):
    """Reconstruct periods and transferred volumes from the exported rows."""
    from balance import reconcile
    from hydraulics import confirm
    identity=['circuit_id','stage']
    plan=dict(left=dict(file='bundle.zip',member='flush_plan.csv',by=identity,
                        product={'water_volume_gal':'US_gal'}),
              right=dict(file='bundle.zip',member='schedule.csv',by=identity,
                         product={'water_draw_gal':'US_gal'}),unit='US_gal',tolerance=0)
    if not reconcile(plan,{'bundle.zip':data})['ok']:
        raise ValueError('water ledger differs from the issued schedule')
    elapsed=dict(mode='equation',inputs=[
        dict(file='bundle.zip',member='schedule.csv',by=identity,columns={'a':['start_h','h'],'b':['finish_h','h']}),
        dict(file='bundle.zip',member='flush_plan.csv',by=identity,columns={'t':['duration_h','h']})],
        left='b-a',right='t',unit='h',sense='==',tolerance='0.0000015')
    # Three independently rounded fields at six decimals.
    if not reconcile(elapsed,{'bundle.zip':data})['ok']:raise ValueError('inconsistent duration in printed ledgers')
    doc=reopen(data)
    groups,pumps,c,products,l,events,work,water,cost,n=calculation
    from water_audit import check_points,check_additions
    check_points(doc['acceptance_matrix.csv'],groups,c,l)
    check_additions(doc['chemistry_plan.csv'],groups,products,c)
    def rows(name):return {(r['circuit_id'],r['stage']):r for r in doc[name]}
    jobs=rows('schedule.csv')
    plans=rows('flush_plan.csv')
    if set(jobs)!=set(plans) or set(jobs)!=set(events) or len(jobs)!=len(doc['schedule.csv']):
        raise ValueError('stage reconciliation')
    days=defaultdict(float)
    release={}
    input_gal=0
    waste=defaultdict(float)
    tank=defaultdict(float)
    peak_kw=0
    previous=-1
    held=set()
    attended=set()
    donors=set()
    margins=[]
    prev_by_circuit={}
    for (cid,stage),job in sorted(jobs.items(),key=lambda kv:float(kv[1]['start_h'])):
        g=groups[cid]
        p=plans[cid,stage]
        a=float(job['start_h'])
        b=float(job['finish_h'])
        deadline={'HYDRO':l['test_due'],'CHEM_CLEAN':l['clean_due'],'HOLD':l['hold_due']}.get(stage,l['due'])
        if b>deadline+1e-6:raise ValueError('missed milestone')
        if abs(a-events[cid,stage][0])>1.e-6 or abs(b-events[cid,stage][1])>1.e-6:
            raise ValueError('issued time differs from the reserved period')
        predecessors=[prev_by_circuit[cid]] if cid in prev_by_circuit else []
        if stage=='DRAIN_RINSE' and g['inlet']:predecessors.append(g['inlet']+'-DRAIN_RINSE')
        if (job['activity_id']!=cid+'-'+stage or job['activity_id'] in release
            or sorted(filter(None,job['predecessor_ids'].split(',')))!=sorted(predecessors)):
            raise ValueError('incorrect dependency links')
        prev_by_circuit[cid]=job['activity_id']
        if not (0<=a<b<=l['due']) or any(release.get(pre,math.inf)>a for pre in predecessors):
            raise ValueError('predecessor or date conflict')
        release[job['activity_id']]=b
        if stage!='HOLD':
            if a<previous-1e-6:raise ValueError('simultaneous work on a single workface')
            previous=b
            if not job['crew_id']:raise ValueError('unassigned crew')
            attended.update((job['crew_id'],s) for s in range(math.floor(a/12),math.ceil(b/12)))
        duty=p['skid_id']
        if duty!=job['skid_id']:raise ValueError('unit mismatch')
        if stage not in ('HYDRO','HOLD'):
            units=[pumps[unit] for unit in duty.split('+')]
            if len(set(duty.split('+')))!=len(units) or int(p['skids_parallel'])!=len(units):
                raise ValueError('skid availability')
            held.update((u.unit,day) for day in range(math.floor(a/24),math.ceil(b/24)) for u in units)
            power=sum(u.kw for u in units)
            peak_kw=max(peak_kw,power)
            if power>g['kw'] or max(u.available for u in units)>a:raise ValueError('power or delivery')
            q=float(p['flow_gpm'])
            if not math.isclose(q,g['duty']['flow'],abs_tol=1.e-5):raise ValueError('flow basis')
            margins.append(confirm(p,g,units,.99))
        min_time=occupancies(g,g['duty']['flow'],c)[stage]
        if b-a+1e-6<min_time or abs(b-a-float(p['duration_h']))>1e-5:
            raise ValueError('occupied time')
        quantity=float(job['water_draw_gal'])
        if abs(quantity-float(p['water_volume_gal']))>1e-4:raise ValueError('water ledger')
        input_gal+=quantity
        w=float(p['discharge_volume_gal'])
        batch=work[cid,stage]
        if (not 0<=quantity<math.inf or not 0<=w<math.inf or p['discharge_route']!=batch['route']
            or abs(batch['waste']-w)>1e-5 or abs(batch['draw']-quantity)>1e-5):
            raise ValueError('invalid water source or discharge')
        waste[p['discharge_route']]+=w
        tank[cid]+=quantity-w
        if stage=='DRAIN_RINSE' and g['inlet']:
            supplier=g['inlet']
            if (p['water_source']!='CASCADE_FROM:'+supplier or supplier in donors
                or g['volume']>groups[supplier]['volume'] or groups[supplier]['n']<2
                or release[supplier+'-DRAIN_RINSE']>a):raise ValueError('cascade')
            donors.add(supplier)
            tank[supplier]-=g['volume']
            tank[cid]+=g['volume']
        elif p['water_source']!='MAKEUP':
            raise ValueError('unexpected transfer')
        if stage!='HOLD':
            for d in range(int(a//24),math.ceil(b/24)):
                days[d]+=quantity*(min(b,24*(d+1))-max(a,24*d))/(b-a)
    if any(v>supply(l,d)+l['supplemental']+.001 for d,v in days.items()) or waste['SEWER']>l['cap']+.001:
        raise ValueError('utility ceiling')
    err=max(abs(tank[k]-g['system']) for k,g in groups.items())
    if err>.01:raise ValueError('mass balance')
    orders=defaultdict(int)
    for row in doc['chemistry_plan.csv']:
        code=row['product_id']
        qty=math.ceil(float(row['product_quantity'])/products[code]['pack']-1e-10)
        if qty!=int(row['packages']):raise ValueError('package rounding')
        orders[code]+=qty
    resources=doc['resources.json']
    if {r['product_id'] for r in resources['chemical_orders']}!=set(orders) or len(resources['chemical_orders'])!=len(orders):
        raise ValueError('order coverage')
    for order in resources['chemical_orders']:
        if order['packages']!=orders[order['product_id']] or order['order_by_day']>-order['lead_days']:
            raise ValueError('procurement mismatch')
    expected=dict(skid_rental=sum(pumps[unit].rent for unit,idx in held),
                  attended_shifts=len(attended)*l['shift_price'],
                  water=sum(min(supply(l,d),v)*l['rates'][0]+max(0.,v-supply(l,d))*l['rates'][1]
                            for d,v in days.items())/1000,
                  haul=waste['HAUL']*l['haul']/1000,discharge=waste['SEWER']*l['discharge']/1000,
                  chemicals=sum(products[k]['price']*q for k,q in orders.items()))
    expected['total_usd']=math.fsum(expected.values())
    parts=apportioned(doc['schedule.csv'],plans,doc['chemistry_plan.csv'],groups,pumps,products,c,l,cost|{'chemicals':expected['chemicals']})
    narrative=doc['MOP.md'].decode('utf-8')
    if peak_note(doc['schedule.csv'],days) not in narrative:
        raise ValueError('water planning peak changed')
    if allocation_table(parts) not in narrative:
        raise ValueError('inconsistent printed circuit allocations')
    if any(not math.isclose(resources['cost'][name],value,abs_tol=.0051,rel_tol=0) for name,value in expected.items()):
        raise ValueError('reconstructed tariff mismatch')
    if len(days)!=len(resources['water_profile']) or {r['day'] for r in resources['water_profile']}!=set(days):
        raise ValueError('day coverage')
    for row in resources['water_profile']:
        d,v=row['day'],row['draw_gal']
        if (abs(row['metered_gal']+row['trucked_gal']-v)>.0001 or abs(v-days[d])>.0001
            or abs(row['metered_gal']-min(days[d],supply(l,d)))>.0001):
            raise ValueError('daily water profile mismatch')
    return dict(circuits=len(groups),stages=len(plans),evaluated=n,cost_usd=resources['cost']['total_usd'],
                closure_gal=round(err,7),volume_gal=round(input_gal,2),sewer_gal=round(waste['SEWER'],2),
                capacity_gal=l['cap'],max_day_gal=round(max(days.values()),3),max_kw=peak_kw,
                end_h=round(previous,4),deadline_h=l['due'],min_reserved_head_ft=round(min(margins),5))
