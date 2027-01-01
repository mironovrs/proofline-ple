"""Live cost estimate with an independent worksheet and geometry replay."""
from types import SimpleNamespace
import re,math,io
import xlsxwriter
from shapely.geometry import LineString
from recordset import workbook,sheets
from issue import bundle,reopen
import distribution as dv
import corridor
import tariffs
import cable_pull


REF='conveyance_study'
BOOK=REF+'.xlsx'
REPORT=REF+'_report.md'


def truth(b):
    return 'Y' if b else 'N'


def fresh(rec):
    return {key:[vals[0]] for key,vals in rec.book('^'+REF+'_TEMPLATE').items()}


def build(table):
    buf=io.BytesIO()
    w=xlsxwriter.Workbook(buf,{'in_memory':True,'strings_to_formulas':False,'strings_to_urls':False})
    header=w.add_format(dict(bold=True,bg_color='#133955',font_color='white',valign='vcenter'))
    fmts={}
    def fmt(idx,kind):
        if (idx,kind) not in fmts:
            f=dict(bg_color=('#F1F6F7' if idx else '#FFFFFF'),valign='vcenter')
            if kind=='number':f.update(num_format='#,##0.0000',font_color='#1B497C')
            if kind=='calc':f.update(num_format='#,##0.0000',font_color='#006C61')
            if kind=='wrap':f.update(text_wrap=True)
            fmts[idx,kind]=w.add_format(f)
        return fmts[idx,kind]
    for tab,rs in table.items():
        ws=w.add_worksheet(tab)
        ws.freeze_panes(1,1)
        ws.set_row(0,27)
        ws.write_row(0,0,rs[0],header)
        ws.set_landscape()
        ws.fit_to_pages(1,0)
        ws.repeat_rows(0)
        cols=[]
        for j,key in enumerate(rs[0]):
            width=min(58,max([len(str(key))+5,15]+[len(v[j])+1 for v in rs[1:] if isinstance(v[j],str)]))
            cols.append(width)
            ws.set_column(j,j,width)
        for i,row in enumerate(rs[1:],1):
            if len(row)!=len(rs[0]):raise ValueError((tab,len(row),len(rs[0])))
            lines=1
            for j,value in enumerate(row):
                if isinstance(value,tuple):
                    calc,num=value
                    ws.write_formula(i,j,calc,fmt(i%2,'calc'),float(num))
                elif isinstance(value,(int,float)):
                    ws.write_number(i,j,float(value),fmt(i%2,'number'))
                else:
                    value='' if value is None else str(value)
                    lines=max(lines,math.ceil(len(value)/max(10,cols[j]-6)))
                    ws.write_string(i,j,value,fmt(i%2,'wrap'))
            ws.set_row(i,15*lines+7)
        if len(rs)>1:ws.autofilter(0,0,len(rs)-1,len(rs[0])-1)
    w.close()
    return buf.getvalue()


def items(rec):
    return [SimpleNamespace(id=k,src=src,dst=dst,building=src.startswith('MSG-')) for k,src,dst in
            re.findall(r'(?m)^(C\d\d) ([\w-]+) ([\w-]+) ',rec.text('^RFP'))]


def formulae(r,ledger,length):
    v=[f'=SUM(G{r}:J{r})*Markups!$B$9',f'=K{r}*Markups!$B$2/100',
       f'=SUM(K{r}:L{r})*Markups!$B$3/100',f'=SUM(K{r}:M{r})*Markups!$B$4/100',
       f'=SUM(K{r}:N{r})*Markups!$B$5/100',f'=SUM(K{r}:O{r})*(Markups!$B$6-1)',
       f'=SUM(K{r}:P{r})',f'=Q{r}*Markups!$B$7/100',f'=SUM(Q{r}:R{r})*Markups!$B$8/100',
       f'=SUM(Q{r}:S{r})',f'=T{r}/E{r}']
    return list(zip(v,[*ledger,ledger[-1]/length]))


def provisional(table,job):
    types=dv.alternatives(job)
    table['Items'].append([job.id,types[0],None,0,None,0,0,1,0,0])
    for i,typ in enumerate(types):
        r=len(table['Alternatives'])+1
        table['Alternatives'].append([job.id,typ,truth(i==0),'Preliminary only, under review',1,
            *[0]*5,*formulae(r,[0]*10,1),truth(i==0)])
    return [f'## {job.id} • {job.src} to {job.dst}','',
        'Preliminary routing allowance only. Quantities held open. The unit length avoids division by zero.','',
        '| Type | MH | USD | USD/ft |','|---|---:|---:|---:|',
        *[f'| {t} | TBD | TBD | TBD |' for t in types],'']


def stage(rec):
    table=fresh(rec)
    table['Markups'].extend([[x,1 if x in ('escalation_factor','area_cost_factor_applied') else 0]
        for x in ('jooh_pct','hooh_pct','profit_pct','bond_rate_pct','escalation_factor','contingency_pct',
                    'sioh_pct','area_cost_factor_applied','wage_determination')])
    report=['# Distribution study • preliminary index','','Pricing and constructability review outstanding.','']
    for j in items(rec):report.extend(provisional(table,j))
    return bundle({BOOK:build(table),REPORT:'\n'.join(report)})


def build_project(rec):
    p=tariffs.estimate(rec)
    corridor.import_project(p)
    return cable_pull.tables(p)


def crew_formula(p,code,row):
    crew=p.units[code][-1]
    buckets=[[],[]]
    for k,size,role,key,_,__,qty in p.crews:
        if k!=crew:continue
        if role=='Labor':
            buckets[0].append('LaborRates!$G$'+str(list(p.labor).index(key)+2)+f'*{qty:g}')
        else:
            buckets[1].append('EquipmentRates!$D$'+str(list(p.eq).index(key)+2)+f'*{qty:g}')
    if code=='TBOX':buckets[1].append('EquipmentRates!$D$'+str(list(p.eq).index('RQ-TBX')+2))
    return [f'=F{row}*('+'+'.join(terms)+f')/{p.crew_size[crew]:g}' if terms else None for terms in buckets]


def takeoff(table,p,d):
    for code,(qty,unit,h,l,e,m,sub) in d.lines.items():
        r=len(table['Takeoff'])+1
        if code in p.units:
            left,right=crew_formula(p,code,r)
            h=(f'=D{r}*{h/qty:.13g}',h)
            if left:l=(left,l)
            if right:e=(right,e)
        if code in p.material:m=(f'=D{r}*{p.material[code][1]:.13g}',m)
        table['Takeoff'].append([d.job.id,d.kind,code,qty,unit,h,l,e,m,sub])


def detail(table,d,r):
    id=d.job.id
    table['Items'].append([id,d.kind,d.w.name,d.n,d.acsr,d.job.load,d.amps,
           (f'=Alternatives!E{r}',d.length),(f'=Alternatives!T{r}',d.ledger[-1]),
           (f'=Alternatives!U{r}',d.ledger[-1]/d.length)])
    for i,s in enumerate(d.segments,1):
        poly='; '.join(f'{x:.6f},{y:.6f}' for x,y in s.path.coords)
        table['Segments'].append([id,i,s.tag,poly,s.cover,s.rows,s.cols,s.diameter,s.spares,None,
                                    truth(s.reinforce),s.soil,s.protect,0,truth(s.wet)])
    for node in d.nodes:
        table['Structures'].append([id,node.name,node.kind,float(node.x),float(node.y),node.height,
                                node.guys,truth(node.dead),node.protect,0])
    for i,z in enumerate(d.pulls,1):
        table['Pulls'].append([id,f'{id}-L{i}',*z.ids,z.length,z.tension,z.side,z.jam,z.fill])


def register(p,results=()):
    """A stable address for each decision. Never collapse a chain of clauses into one row."""
    import bisect
    def title(pattern):return p.rec.one(pattern).name.rsplit('.',1)[0].replace('_',' ')
    rfp=title('^RFP')
    guide=title('^PCSFA-IEDS')
    std='UFC 3-550-01 Change 3'
    rating=title('^TD-.*xlsx')
    data=title('^TD-.*pdf')
    approved=title('^SUB-33')
    labor=title('Labor_Unit')
    rows=[]
    def add(source,clause,subject,value,scope='All'):
        rows.append((source,clause,subject,str(value),scope))
    def rule(clause,subject,value,scope='Site'):add(guide,clause,subject,value,scope)
    def cost(clause,subject,value,scope='Pricing'):add(rfp,clause,subject,value,scope)
    add(rfp,'1.1','Study and bid dates',f'{p.study.date()}, {p.bid.date()}')
    add(rfp,'1.3','Terminals','Use surveyed stubs and designated service entries')
    add(rfp,'1.4','Alternative screening','Price all methods including exclusions')
    add(rfp,'1.5','Selection','Lowest admissible project cost found')
    add(rfp,'1.6','Reporting','Show hours, rates and total USD per route foot')
    rule('1.3','Discrepancies','Resolve through current design, survey and product records','All')
    rule('2.1','Cable construction','Single-core Al XLPE shielded MV-105 at 133%, minimum 1/0 AWG','All')
    rule('2.1','Duct occupancy','One three-phase set per occupied duct','All')
    rule('2.2','Minimum continuous current','Relay phase pickup at source','All')
    rule('2.3','Load factor','By feeder duty, see item entries below','All')
    rule('2.4','Fault current basis','Each set takes the full source fault at backup duration','All')
    rule('4.1','Aerial limits','Outside industrial and crane areas only, buried equipment leads','OH')
    rule('4.2','Primary underground runs','Concrete encasement, exclude direct burial and unencased PVC')
    rule('4.3','Restricted pavement and water','No open cuts on protected drives, roads or channel')
    rule('4.3','Pavement reinstatement',f'Reinforce concrete and extend {p.site.pave_ext:g} ft beyond paving')
    rule('4.3','Directional bore extent',f'Local crossings only, limit extra length to {p.site.bore_ext:g} ft per side','HDD')
    rule('4.4','Separate opposing bus routes',f'{p.site.separate:g} ft minimum subject to {p.site.exception:g} ft fence and wall exceptions')
    rule('4.4','Separate structures','No shared bank or access structure across opposite buses')
    rule('4.5','Rail method',f'Jack rigid steel through {p.site.jack_length:g} ft, use sleeve for longer crossing','Rail')
    rule('4.5','Rail extent',f'Measure crossing up to {p.site.rail_margin:g} ft beyond each outer rail','Rail')
    rule('4.5','Rail vertical datum',f'Minimum {p.site.rail_cover:g} in to rail top, rail top {p.site.rail_height:g} in above grade','Rail')
    rule('4.6','Soil selection','Nearest boring along each run, lowest ampacity governs')
    rule('4.6','Bank grouping','Count occupied ducts only')
    rule('4.6','Ground ambient',f'{p.ambient:g} C')
    rule('4.6','Air ambient',f'{p.outside:g} C','OH and interior')
    rule('4.6','Trenchless exclusion',f'At most {p.site.omit_pct:g}% of underground length in total')
    rule('4.7','SDR 11 cover',f'{p.site.pave_cover:g} in under paving, {p.site.other_cover:g} in elsewhere subject to {p.site.bore_end:g} ft end exception','HDD')
    rule('4.8','Duct and envelope',f'EB-20 at least {p.site.duct_min:g} in, duct spacing {p.site.duct_gap:g} in, encasement cover {p.site.duct_veil:g} in','CEDB')
    rule('4.8','Ground path','One bare 4/0 Cu along each bank','CEDB')
    for size,span in p.spans.items():
        rule('4.9','Maximum span for '+size+' ACSR',f'{span} ft','OH')
    rule('4.9','Pole offsets',f'{p.site.pole_build:g} ft from buildings, {p.site.pole_setback:g} ft from pavement, no rail or channel buffer','OH')
    rule('4.9','Pole heights',f'{p.site.pole:g} ft ordinary, {p.site.pole_road:g} ft both sides of a road','OH')
    rule('4.9','Guys','Risers are guyed dead ends, straight spans between risers','OH')
    rule('4.10','Directional changes',f'{p.site.sweep:g} ft field sweep and tangent allowance','Underground')
    rule('4.10','Access locations','Keep clear of paving and meet service setbacks','Underground')
    rule('4.11','Pull ends',f'Check both directions, {p.site.vertical:g} in equipment and riser elbows','Pulls')
    rule('4.11','Product limits','Use approved data for tension and sidewall pressure','Pulls')
    rule('4.12','Soil class','Least stable layer to excavation bottom, submerged and granular classified C')
    rule('4.12','Excavation protection',f'Shield from {p.site.protect_at:g} ft including {p.site.pit:g} ft manhole excavations')
    rule('4.12','Groundwater','Dewater below measured water surface')
    rule('4.13','Utility clearance',f'{p.site.along:g} ft parallel clearance and {p.site.across:g} in vertically at crossings')
    rule('4.14','Retained root radius',f'{p.site.root:g} ft per inch DBH. Exclude open excavation.')
    rule('5.1','Overhead space',f'Tray needs {p.site.tray_clear:g} in, rigid conduit {p.site.rigid_clear:g} in','Interior')
    rule('5.1','Restricted room',f'{p.site.secure:g} ft exclusion from secure room walls','Interior')
    rule('5.1','Equipment transitions',f'{p.site.rise:g} ft rise at each terminal','Interior')
    rule('5.2','Penetrations','Firestop rigid conduits at all rated walls','Interior')
    rule('5.3','Support spacing',f'{p.site.tray_support:g} ft tray, {p.site.rigid_support:g} ft rigid','Interior')
    rule('5.3','Brace spacing',f'Transverse {p.site.lateral:g} ft, longitudinal {p.site.longitudinal:g} ft','Interior')
    rule('5.3','Pull limit',f'{p.site.turn_total:g} degrees between pull points','Interior')
    add(std,'3-11.2.1','Concrete protection','Provide encasement at primary voltage','CEDB')
    add(std,'3-11.2.2','Spare allowance','At least one duct, at least one third empty','CEDB')
    add(std,'3-11.5.5','Structure setbacks','Use service-specific clearances','Underground')
    add(std,'3-11.6','Maximum pull with calculation','600 ft on run, 200 ft to pad or riser','Underground')
    add(std,'Appendix B','HDPE fill ceiling','30%','HDD')
    add('UFGS 33 71 02','3.7.1','Bank ground','4/0 bare Cu','CEDB')
    add('UFGS 33 71 02','3.7.8.1','Reinforce paving crossings','5 ft beyond edge','CEDB')
    add('UFGS 33 71 02','3.7.9','Concrete bank minimum cover','18 in generally, 24 in in paving','CEDB')
    add('UFGS 33 71 01','3.1.3.1','Wood pole setting in soil','6.5 ft for 45 ft, 7 ft for 50 ft','OH')
    add('UFGS 26 20 00','3.1.6.7','Medium voltage raceway','Rigid or intermediate metal','Interior')
    add('UFC 3-520-01','Table 3-1','Enclosure','Exclude uncovered ladder tray','Interior')
    add('29 CFR 1926 Subpart P','Appendix A','Soil classification','Check each encountered layer','Trench')
    add('29 CFR 1926 Subpart P','1926.652','Protective system','Trench shield selected where required','Trench')
    add(approved,'1','Maximum bend pressure',f'{p.side:g} lb/ft','Pulls')
    add(approved,'2','Eye cap',f'{p.eyelimit:g} lb','Pulls')
    add(approved,'2','Eye stress',f'{p.factor:g} lb/cmil on two conductors','Pulls')
    for material,mu in p.drag.items():add(data,'4.3','Friction coefficient',f'{mu:g}',material)
    for k,what,value in [
        ('4.4','Three-cable configuration','Triangular below diameter ratio 2.8, else cradled'),
        ('4.5','Excluded jam ratio interval','2.8 to 3.2'),('4.6','Ordinary conduit fill','40%'),
        ('4.7','Pull direction','Lower leaving tension over both directions'),
        ('4.7','Feed tension',f'{p.feed:g} lb'),('4.8','Sidewall pressure','Use bend exit tension'),
        ('4.9','Reel length',f'{p.reel:g} ft'),('4.10','Fault table','Next longer tabulated duration')]:
        add(data,k,what,value,'Cable')
    add(rating,'Notes 5','Ampacity bins','Next larger entry for each unlisted condition')
    add(rating,'Notes 6','Ductbank correction','Multiply depth and ambient factors')
    add(rating,'Notes 7','Single conduit','Use actual depth bin')
    add(rating,'Notes 8','Interior rating','Select air table by installation')
    add(rating,'Notes 9','Aerial rating','Use ACSR table','OH')
    cost('2.1','Governing wage determination',p.wage_doc,'Rates')
    cost('2.2','Military premium','Not applicable','Rates')
    cost('3.1','Area adjustment',f"{p.mark['area_cost_factor_applied']:.2f} on local rates")
    cost('3.2','Crew rates','Average by head count, fringes outside base wage burden')
    cost('3.3','Equipment','Hours divided by crew size, multiplied by unit count')
    cost('3.4','Quoted material','Waste on price, indexed lines adjusted before tax')
    cost('3.4','Sales tax',f'{p.tax:g}%')
    cost('3.5','Specialist quotes','No further waste, index or tax')
    for key,label in [('jooh','Job overhead'),('hooh','Office overhead'),('profit','Weighted profit'),
                      ('bond_rate','Common effective surety rate'),('contingency','Contingency'),('sioh','SIOH')]:
        cost('3.6',label,f'{p.mark[key+"_pct"]:.7f}%')
    cost('3.7','Route basis','Measure along polyline, separate cable feet from circuit feet')
    cost('3.7','Trench width','Add 6 in working space each side of envelope')
    cost('3.7','Excavation volume','Bank measure, subtract occupied envelope for backfill')
    cost('3.7','Manhole shield','20 LF for shielded structure')
    cost('3.7','Manhole dewatering','25 LF per affected structure')
    cost('3.8','Paired materials and labor','Use estimate code pairs, no second waste quantity')
    add('UFC 3-740-05 Change 1','11-2.2','Profit calculation','Apply weighted factors to direct plus both overheads','Pricing')
    add('UFS 3-701-01','Table 4-2','Daily interpolation',
        f'{p.study.date()} to {p.mid.date()} gives factor {p.mark["escalation_factor"]:.8f}','Pricing')
    add(title('Surety'),'Contract time','Performance surcharge multiplier',f'{p.surcharge:.6f}','Pricing')
    for i,desc,value in [(1,'P-405 conversion',p.production),(2,'Mechanical puller',p.puller),
                         (3,'Bucket truck',p.bucket),(4,'Large aerial conductor MH/ft',p.large)]:
        add(labor,'Notes '+str(i),desc,f'{value:g}','Labor')
    for job in p.jobs.values():
        sheet=title('Protective_Device')
        add(sheet,'Settings '+job.relay,'Source phase pickup',f'{job.load:g} A',job.id)
        add(sheet,'Settings '+job.relay,'Backup duty',f'{job.fault:g} kA for {job.clear:g} s',job.id)
        rule('2.3','Selected load factor',f'{job.lf}% LF',job.id)
    for group in results:
        d=next(x for x in group if x.chosen)
        j=bisect.bisect_left(p.times,d.job.clear)
        add(data,'4.10','Selected cable short circuit withstand',
            f'{d.w.fault[j]:g} kA for {p.times[j]:g} s',d.job.id)
        for s in d.segments:
            if s.tag not in ('CE','UE','HDD','JB','JS'):continue
            for b in corridor.nearby(p,s.path):
                source=title('Thermal_Resistivity')
                line=(source,b.name,'Thermal resistivity',f'{b.rho:g} C-cm/W',d.job.id)
                if line not in rows:rows.append(line)
    return [[f'R{i:03}',*row] for i,row in enumerate(rows,1)]


def chapter(p,group):
    import bisect
    d=next(x for x in group if x.chosen)
    j=d.job
    cap=d.w.fault[bisect.bisect_left(p.times,j.clear)]
    hot=max(d.pulls,key=lambda t:t.side)
    line=' → '.join(f'{s.tag} ({s.path.length:.1f} ft)' for s in d.segments)
    msg=[f'## {j.id} • {j.src} to {j.dst}','',
      f'**Select {d.kind}, USD {d.ledger[-1]:,.2f}.** {d.length:,.1f} ft over the survey centerline. '
      f'The search retained {d.count} trial cable and alignment combinations for the base method. '
      f'Use {d.n} set(s) of three {d.w.name} Al conductors. '
      f'{d.amps:.1f} A per set, {d.n*d.amps:.1f} A total against {j.relay} pickup {j.load:g} A. '
      f'Each set withstands {cap:g} kA versus {j.fault:g} kA at {j.clear:g} s.','',line,'',
      f'{len(d.pulls)} pull(s). Governing sidewall pressure {hot.side:.1f} lb/ft from {hot.ids[0]} '
      f'to {hot.ids[1]} versus {p.side:g}. Peak tension {max(x.tension for x in d.pulls):.0f} lb '
      f'versus {cable_pull.cable_limit(p,d.w):.0f} lb. See Pulls for the selected direction and limiting bore.','']
    if d.acsr:
        amps,strength=p.acsr[d.acsr]
        msg.extend([f'Use {d.acsr} ACSR, {amps:g} A, rated strength {strength:,} lb, initial design '
                    f'tension {min(.30*strength,4750):,.0f} lb. Check final sag and clearances at the next stage.',''])
    if j.building:
        msg.extend(['Lay out rigid runs with 7 ft end rises and 36 in elbows. Support every 10 ft. '
                    'Use rated firestop at the higher of the abutting enclosure ratings. Check clear space '
                    'at duct crossings against the mechanical model before construction.',''])
    msg.extend(['| Type | Allowed | Route ft | MH | Labor USD/MH | Equipment USD/MH | Direct USD | Total USD | USD/ft | Basis |',
        '|---|:---:|---:|---:|---:|---:|---:|---:|---:|---|'])
    for z in group:
        h,l,e,m,s=z.money
        msg.append(f'| {z.kind} | {truth(z.ok)} | {z.length:,.2f} | {h:,.2f} | {l/h:.3f} | {e/h:.3f} | '
                   f'{z.direct:,.2f} | {z.ledger[-1]:,.2f} | {z.ledger[-1]/z.length:.2f} | {z.clause} |')
    msg.extend(['','Rates above are blended by hours. The following lines use the individual unit rates.','',
       '| Type | Code | Qty | Unit | MH | Labor USD/unit | Equip USD/unit | Material USD/unit | Sub USD |',
       '|---|---|---:|---|---:|---:|---:|---:|---:|'])
    for z in group:
        for code,(q,u,h,l,e,m,s) in z.lines.items():
            msg.append(f'| {z.kind} | {code} | {q:,.3f} | {u} | {h:.3f} | {l/q:.4f} | {e/q:.4f} | {m/q:.4f} | {s:.2f} |')
    return msg+['']


def packet(p,results,check=''):
    table=fresh(p.rec)
    principal=dv.book_costs(p,results)
    table['Markups'].extend(list(p.mark.items()))
    for r,row in enumerate(p.labor.values(),2):
        table['LaborRates'].append([*row[:-1],(f'=D{r}*(1+F{r}/100)+E{r}',row[-1])])
    table['EquipmentRates'].extend(p.eq.values())
    table['Register'].extend(register(p,results))
    table['Findings'].extend([[f'F{i:02}',*row] for i,row in enumerate(p.findings,1)])
    total=sum(x.ledger[-1] for group in results for x in group if x.chosen)
    issued={rr[0].job.id:rr for rr in results}
    lines=['# Primary distribution • conveyance study','',
      f'**Design development • {len(results)} of {len(p.jobs)} circuits priced • USD {total:,.2f}.** '
      'Use this estimate for method selection. Final utility exposures, protection coordination, '
      'sag checks and construction approvals remain open.','',
      'A route is eligible only inside its mapped corridor. The recommendation minimizes the cost of the '
      'eligible designs found in a bounded search. Additional stationing, joint trenching, a revised '
      'bus layout or new borings could change it. Work is allocated once, with independent banks in this estimate.','',
      '## Cost bridge','',
      f'The pre-bond base is USD {principal:,.2f}. Graduated surety charges, including multiplier '
      f'{p.surcharge:.4f}, give one effective rate of {p.mark["bond_rate_pct"]:.6f}% for every comparison. '
      f'Using {p.wage_doc}, add burden to base wages and pay fringes separately. Indexed quote multiplier '
      f'{p.index:.5f} precedes waste and sales tax of {p.tax:g}%. Subcontract quotes include their own overhead. '
      'Labor rates and hourly equipment in the workbook feed the unit rates below. The Takeoff rows '
      'drive each alternative. Recompute the bond rate after changing the selected scope.','',
      '| Profit factor | Rate | Weight | Contribution, pp |','|---|---:|---:|---:|',
      *[f'| {key} | {r:g} | {w:.6f} | {r*w:.5f} |' for key,r,w in p.profit],'',
      '## Route and pulling basis','',
      'Station along the plan polyline. Duct counts include spares. Protect deep excavations by shield. '
      'Use nearest field resistivity and the highest resistivity sampled within each segment. '
      'Screen pickup and backup clearing before pulling. Resolve feed direction separately for each pull, '
      'using additive straight drag, exponential bend amplification and terminal riser sweeps. '
      'A structure breaks a pull. A change of material alone does not.','',
      'Excluded methods are priced as scope comparisons. Unencased and direct runs follow the base route with '
      'its crossings. Full-length drilling is a single hypothetical bore. An excluded overhead line uses '
      'a direct chord with short end runs and is a budget proxy only. These estimates do not authorize a waiver.','',
      '## Coordination before issue','',
      *[f'- **{loc}** ({doc}). {defect} {fix}' for doc,loc,defect,fix in p.findings],'',check,'']
    for job in p.jobs.values():
        group=issued.get(job.id)
        if not group:
            lines+=provisional(table,job)
            continue
        lines+=chapter(p,group)
        for d in group:
            index=len(table['Alternatives'])+1
            if d.chosen:detail(table,d,index)
            start=len(table['Takeoff'])+1
            takeoff(table,p,d)
            end=len(table['Takeoff'])
            components=[(f'=SUM(Takeoff!{letter}{start}:{letter}{end})',value) for letter,value in zip('FGHIJ',d.money)]
            table['Alternatives'].append([job.id,d.kind,truth(d.ok),d.clause,d.length,
                                       *components,*formulae(index,d.ledger,d.length),truth(d.chosen)])
    if len(issued)==len(p.jobs):
        import pull_audit
        lines.extend(pull_note(pull_audit.recheck(p,table)))
    return bundle({BOOK:build(table),REPORT:'\n'.join(lines)})


def tolerance_note(receipts):
    a=receipts[0].get('allowance')
    if not a:
        return ['A common manufacturing allowance for diameter and weight could not be confirmed. '
                'Check the actual reel data before setting the pulling direction.','']
    rows=[]
    for r in receipts:
        q=r['allowance']
        numbers='—|—' if q['tension'] is None else f'{q["tension"]:.2f}|{q["side"]:.2f}'
        fill=f'{q["fill"]:.2f}%' if q['fill'] else '—'
        jam=f' at OD ×{q["jam_at"]:.5f}' if q['jam_at'] is not None else ''
        rows.append(f'|{r["id"]}|{fill}|{numbers}|{q["status"]}{jam}|{q["direction"]}|')
    return ['### Reel tolerance check','',
        f'The data sheet allows ±{a["od_tol"]:.3%} on nominal outside diameter and '
        f'±{a["weight_tol"]:.3%} on nominal weight. Apply a common diameter to all three conductors '
        'and vary their total weight independently. Hold the selected route, radii, feed and friction fixed.',
        '', '|Pull|Max duct fill|Max lb|Max lb/ft|Capacity and geometry|Lower tension direction|',
        '|---|---:|---:|---:|---|---|',*rows,'',
        'Screen every diameter ratio in the interval for jamming. Withhold forces where any ratio '
        'can jam or exceed fill. On each admissible branch the correction and bearing factors increase '
        'with diameter, so both peak loads occur at the largest diameter and weight for the scheduled pull. '
        'The direction check cancels the common feed term and compares opposing bounds on the remaining '
        'drag over successively smaller diameter intervals. Recheck unresolved or reversing directions '
        'and all flagged limits using actual reel measurements before pulling. A mixed lot of different '
        'diameters requires a separate study.','']


def pull_note(receipts):
    q=min(receipts,key=lambda r:r['friction_safe'])
    first=q['friction_safe']
    floor=math.floor(10000*(first-1))/100
    bracket=(f'First exceedance for {q["id"]} lies between +{floor:.2f}% and '
             f'+{math.ceil(10000*(q["friction_hi"]-1))/100:.2f}%.' if q['friction_hi'] is not None
             else f'No exceedance up to +{floor:.2f}% in the tested range.')
    return ['', '## Pulling reserve', '',
            'Repeat the calculation from the issued segment coordinates, pull breaks and radii. '
            'Sum each straight drag and reel force after multiplying by all subsequent bend factors. '
            'Check bearing pressure at the exit of each bend. The opposite tension uses the same path reversed.',
            '', '|Pull|Selected lb|Opposite lb|Max lb/ft|Peak use|Friction multiplier¹|',
            '|---|---:|---:|---:|---:|---:|',
            *[f'|{r["id"]}|{r["tension_lb"]:.2f}|{r["other_lb"]:.2f}|{r["side_lb_ft"]:.2f}|'
              f'{r["use"]:.2%}|≥ {math.floor(r["friction_safe"]*10000)/10000:.4f}|' for r in receipts],
            '', '¹ Scale every dynamic friction coefficient together while holding the selected direction, '
            'reel tension, weights and geometry fixed. Bisection stops at twice the specified coefficients. '
            'Peak use is the larger of the pulling-eye and bearing-pressure ratios under nominal friction. '
            +bracket+' Confirm lubrication, bend details and feed conditions with the installer before release. '
            'The sensitivity describes the stated horizontal pull model only.','',*tolerance_note(receipts)]


def replay(data,rec,p=None):
    from cell_check import estimate_replay
    docs=reopen(data)
    tables=sheets(docs[BOOK])
    expected=fresh(rec)
    if set(tables)!=set(expected) or any(tables[k][0]!=expected[k][0] for k in expected):
        raise ValueError('schedule schema')
    raw=workbook(docs[BOOK],formulas=True)
    try:
        for name,a,b in [('Alternatives',10,21),('LaborRates',6,7)]:
            for row in raw[name].iter_rows(min_row=2):
                if not all(c.data_type=='f' for c in row[a:b]):raise ValueError('hard-coded rollup or rate')
    finally:raw.close()
    ledger=tables['Alternatives'][1:]
    mark=dict(tables['Markups'][1:])
    for row in tables['LaborRates'][1:]:
        if abs(row[-1]-(row[3]*(1+row[5]/100)+row[4]))>1.e-5:raise ValueError('loaded wage check')
    for row in ledger:
        lines=[r for r in tables['Takeoff'][1:] if r[:2]==row[:2]]
        sums=[math.fsum(r[i] for r in lines) for i in range(5,10)]
        if not lines or max(abs(x-y) for x,y in zip(sums,row[5:10]))>.001:raise ValueError('unit rate reconciliation')
        multiplier=mark['escalation_factor']*mark['area_cost_factor_applied']
        for k in ['jooh','hooh','profit','bond_rate','contingency','sioh']:
            multiplier*=1+mark[k+'_pct']/100
        cost=math.fsum(sums[1:])*multiplier
        if abs(cost-row[19])>.01 or abs(cost-row[20]*row[4])>.01:raise ValueError('rollup reconciliation')
    total=0.
    jobs=items(rec)
    if len(jobs)!=len(tables['Items'])-1:raise ValueError('item count')
    for j in jobs:
        ref=next(r for r in tables['Items'][1:] if r[0]==j.id)
        choices=[v for v in ledger if v[0]==j.id]
        recs=[v for v in choices if v[-1]=='Y']
        if len(recs)!=1 or {v[1] for v in choices}!=set(dv.alternatives(j)):raise ValueError('selection')
        chosen=recs[0]
        if chosen[2]!='Y' or abs(ref[8]-min(v[19] for v in choices if v[2]=='Y'))>.001:
            raise ValueError('least cost')
        if chosen[1]!=ref[1] or ref[6]*ref[3]<ref[5]-.00001:raise ValueError('ampacity')
        total+=ref[8]
        route=[(r[2],LineString([list(map(float,x.split(','))) for x in r[3].split(';')]))
               for r in tables['Segments'][1:] if r[0]==j.id]
        if not route or abs(sum(x.length for _,x in route)-ref[7])>.001:raise ValueError('length')
        if any(math.dist(a.coords[-1],b.coords[0])>.001 for (_,a),(_,b) in zip(route,route[1:])):
            raise ValueError('geometry gap')
        pulling=sum(v[4] for v in tables['Pulls'][1:] if v[0]==j.id)
        if abs(pulling-sum(x.length for k,x in route if k!='OH'))>.001:raise ValueError('pull length')
        if j.id.encode() not in docs[REPORT]:raise ValueError('missing report section')
    count=estimate_replay(docs[BOOK],tables)
    if p is not None:
        import pull_audit
        notes='\n'.join(pull_note(pull_audit.recheck(p,tables)))
        if notes not in docs[REPORT].decode('utf-8-sig'):raise ValueError('pull summary changed')
    return dict(items=len(jobs),methods=len(ledger),lines=len(tables['Takeoff'])-1,formulas=count,
                total=round(total,2),findings=len(tables['Findings'])-1)


def challenge(p,groups,branch):
    """Finite perturbation, holding alignment fixed. Reconstruct the rate change by code."""
    selected=[d for group in groups for d in group if d.chosen]
    codes={'material':5,'labor':3,'subcontract':6}
    if branch not in codes:branch='material'
    extra=[(.10*sum(row[codes[branch]] for row in d.lines.values()),d.job.id) for d in selected]
    new=sum(d.direct for d in selected)+sum(v for v,k in extra)
    mark=p.mark.copy()
    mark['bond_rate_pct']=tariffs.bond(p,sum(tariffs.roll(mark,new)[:4]))
    delta=tariffs.roll(mark,new)[-1]-sum(d.ledger[-1] for d in selected)
    return (f'**Price exposure.** Reprice {branch} at +10% with the routes held fixed. '
            f'After rerating the bond, portfolio cost increases by USD {delta:,.2f}. '
            f'{max(extra)[1]} has the largest direct impact at USD {max(extra)[0]:,.2f}.')
