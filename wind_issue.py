"""Export and independently re-read a wind design, including its mesh and verification example."""
import math
import re
import numpy as np
from recordset import plain,numeric,number,lookup,sheets,dxf,pages
from exports import canvas,outline,caption,drawing,schedule
from calcbook import Pages,NAVY,GREEN,GOLD,SLATE,PALE
from issue import bundle,reopen
import wind
import wall_criteria

COLLECT=[r'^task.md$',r'^(?:EOR-|SJ-|SR-|ALTA-|WT-|TS-|Spec_|OBD-|T-\d+|CDS-B|KRS-|S-201_|'
         r'PC-S0[12]|.*AHJ_Letter|.*Federated_Model|.*template\.).*']


def references(rec):
    """Keep the issuer's number for joins and a unique issued file for the reviewer."""
    titles={k:rec.one(q).name for k,q in {
        'criteria':'^EOR-.*criteria','scope':'T-.*Transmittal','ahj':'AHJ_Letter','survey':'^ALTA-',
        'study':'Boundary.Layer.Wind','deck':'^CDS-B','chord':'^KRS-CH','hardware':'^KRS-CN',
        'topo':'Topographic.Wind','scan':'^SR-.*Scan','owner':'Owners.Basis','spec':'^Spec_',
        'framing':'^SJ-201','plan':'S-201_.*dxf','model':'federated.*ifc'}.items()}
    names={k:t.split('_')[0] if k!='spec' else ' '.join(t.split('_')[:4])
           for k,t in titles.items()}
    # Use a stable document number for joins. Bind the release separately
    # against the issued transmittal, not a local transport filename alone.
    active={v.name for v in rec.items if v.path in rec.files}
    if active and not set(titles.values())<=active:raise ValueError('cited wind record not available')
    return names,titles


def register(rec,p):
    book,titles=references(rec)
    addresses=titles
    result=[]
    def add(source,clause,rule,value,units='basis',items='All cases'):
        result.append((addresses[source],clause,rule,str(value),units,items))
    def revision(k,pattern):
        release=lookup(r'_Rev([A-Z0-9]+)\.',rec.one(pattern).name)
        if not re.search(re.escape(book[k])+r'[^\n]*? '+re.escape(release)+r' \d{4}-\d\d-\d\d issued',p.trans):
            raise ValueError('release not confirmed by transmittal')
        return 'Rev '+release
    add('scope','Note 1','Use current criteria',revision('criteria','^EOR-.*criteria'),'revision','Analysis')
    add('scope','Note 2','Active wind study','Final','revision','Pressure field')
    add('scope','Note 3','Wind source table','Final coefficient data','revision','Pressure field')
    add('scope','Note 4','Site study','Final topographic study','revision','Kzt')
    add('scope','Note 5','Use federated model for as-built dimensions','IFC','record','Piers')
    add('scope','Note 6','Confirm panel elevations against survey','Roof line scan','record','Loads')
    add('scope','Note 9','Use current roof framing drawing',revision('plan','S-201_.*dxf'),'revision','Geometry')
    add('ahj','1','Building code','IBC '+p.edition,'code','Design basis')
    add('ahj','2','Basic wind speed',p.speed,'mph')
    add('ahj','2','Exposure and risk class',p.exposure+' and '+p.risk)
    add('ahj','2','Wind directionality',p.kd,'factor')
    add('ahj','2','Ground effects','Site-specific study','method','Kzt')
    add('ahj','3','Include plan irregularity','Semi-rigid')
    add('survey','1','Benchmark elevation '+p.bm,p.elevation,'ft','Ke')
    add('topo','4','Topographic multiplier',p.kzt,'factor','Kzt')
    add('scan','3','Deck elevation',p.h,'ft','Piers and pressures')
    add('scan','4','Typical top of panel',p.typical,'ft','Parapets')
    add('scan','5.2','Screen elevation',p.screen,'ft','North screen')
    add('scan','5.3','Gross screen exposure','Solid')
    add('scan','5.1','Mechanical screen','Integral precast','material','North')
    add('plan','Note 1','Wide rib deck placed between joists','East-west','orientation','DeckZones')
    add('plan','Note 2','Joist spacing',p.joist_pitch,'ft','Typical')
    add('plan','Note 3','Girder spacing',p.girder_pitch,'ft','Framing')
    add('plan','Note 4','One type in each drawn zone','Uniform per zone','rule','DeckZones')
    add('plan','Note 5','Perimeter chords','All boundary segments','line','Chords')
    add('plan','Note 6','Generator yard re-entrant collectors','Both directions','line','Chords')
    add('plan','Note 7','Well opening collectors','Closed path','line','Chords')
    add('plan','Note 8','Handle notch in take-off','Net area','sf','DeckZones')
    for s,t,v in [('3','Use mean height reference','q_h'),('4','Wind from','Clockwise from north'),
                  ('5','Bands apply over full panel length','Panel patches'),('6.1','Inward positive pressure','Cp'),
                  ('6.2','Notch amplification included','No further amplification'),
                  ('6.3','Net coefficient with velocity pressure at top','GCpn'),
                  ('6.4','No internal addition','External wind'),('7','Use all azimuths','Coefficient file'),
                  ('9','Applicability','As-built massing only')]:
        add('study',s,t,v)
    bands=[(v[0],v[1]) for (name,k),v in p.patch.items() if name==next(iter(p.panels)) and k!='P']
    add('study','5','Wall band edges',', '.join(f'{v:g}' for v in sorted(set(sum(bands,())))),'ft','Wall Cp')
    add('study','8','Repeatability of mean coefficients',
        numeric(r'repeatability of the reported means is \+/- ([\d.]+) in Cp',p.wind),'Cp','Sensitivity')
    exponent=lookup(r'\^\(([\d.]+/[\d.]+)\)',p.spec)
    add('criteria','4.2','Power law exponent',exponent,'ratio','Kz')
    add('criteria','4.4','Exponential coefficient in elevation correction',f'{-p.altitude_factor:.7f}','1/ft','Ke')
    if p.shop:
        addresses['elevations']=rec.one('^PC-S02.*dxf').name
        add('scope','11','Shop elevation issue',p.shop.revision,'revision','Piers')
        add('elevations','Note 4','Fabrication limits','Check field cuts in the coordinated model','basis','Piers')
    add('criteria','6.6','Dimensions across wind',f'{p.width:g}, {p.depth:g}','ft','Torsion')
    add('criteria','6.6','Apply couple about area centroid','Nodal area and radius','weight','Torsion')
    add('criteria','9.6','Reported wall reaction','Signed sum of pier actions','kip','ShearWalls')
    add('criteria','9.6','Governing member force','Peak absolute axial action','kip','Chords')
    add('criteria','12','Use coordinated model for openings',book['model'],'IFC','Piers')
    add('framing','Framing','Equivalent axial area for joists',p.joist_area,'in2','EAy')
    add('framing','Framing','Equivalent axial area for girders',p.girder_area,'in2','EAx')
    add('deck','Table 3','Strength, stiffness and rate','Match all on the same product code','per deck type','DeckZones')
    add('chord','Table 1','Weight and both allowables','Use the same section throughout each line','per section','Chords')
    add('criteria','5.5','Height for stiffness','Deck elevation excluding parapet','datum','Piers')
    add('criteria','6.4','Roof line intensity','Sum the patch reactions then divide by full wall length','plf','Wall loads')
    add('hardware','2.2','Field-welded angle','Install above the deck following placement','sequence','Embeds')
    add('owner','4.1','Lateral support','Precast shear walls','system','Piers')
    add('owner','4.3','Integral screen','Part of panel','scope','Parapets')
    add('owner','4.5','Deck finish','Primed','finish','DeckZones')
    for s,t,v,u in [
        ('2','Wind standard','ASCE/SEI '+p.standard,'code'),('3.1','Base load level','Strength','basis'),
        ('3.2','Lateral package','Wind only','scope'),('3.3','Report ASD',p.asd,'W'),
        ('4.1','Enclosure and exposure','Enclosed, C','site'),('4.1','Internal pressure','Cancels in lateral resultant','basis'),
        ('4.2','Directionality factor',p.kd,'factor'),('4.2','Velocity constant',p.mult,'psf per mph squared'),
        ('4.2','Minimum evaluation height',p.zmin,'ft'),('4.2','Exposure constant',p.kz,'factor'),
        ('4.2','Gradient height',p.zg,'ft'),('4.3','Use site topography',book['topo'],'source'),
        ('4.5','Wind directions, torsion and line origins','All cases on '+', '.join(p.lines),'scenarios'),
        ('5.1','Panel-to-panel shear transfer','None','assumption'),
        ('5.2','Concrete elastic modulus',p.ec,'ksi'),('5.2','Shear modulus divided by elastic modulus',p.ratio,'ratio'),
        ('5.2','Concrete strength',numeric(r"Panel concrete f' *c = (\d+) psi",p.spec),'psi'),
        ('5.2','Concrete unit weight',p.concrete,'pcf'),('5.3','Current geometry prevails','Federated model and scan','basis'),
        ('5.4','Minimum full-height pier width',p.minleg,'ft'),('5.5','Series flexure and shear compliance','Cantilever','k'),
        ('5.5','Cantilever shear deformation coefficient',p.method.shear,'factor'),
        ('5.6','Panel shear','Sum of its pier forces','kip'),('5.7','Base shear','Check capacity per gross length','kip/ft'),
        ('5.8','Self-weight on gross panel',p.anchor_factor,'D'),('5.8','Tie-down lever','Full length','ft'),
        ('6.1','Pressure reference','Roof for wall, top for parapet','psf'),
        ('6.2','Patch dimensions','IFC length and study bands','ft'),
        ('6.3','Area includes framed openings','Gross','sf'),('6.4','Parapet lever arm','Resultant times z/h','kip'),
        ('6.5','Force orientation','Inward normal','direction'),
        ('6.6','Torsional reduction on wind-axis resultant',p.torsion,'factor'),
        ('6.6','Signed eccentricity',max(e for az,e in p.cases.values()),'B'),
        ('7.1','Deck selection','Uniform within zone','zone'),
        ('7.2','Local shear demand','Peak anywhere','plf'),('7.3','Span adjustment','Stiffness only','factor'),
        ('8.1','Acceptance checks','ASD','basis'),('8.2','Movement from stiffness-weighted support mean',p.maxtravel,'in'),
        ('8.3','Pier drift limit',f'h/{p.method.drift:g}','in'),('9.1','Mesh sizes',', '.join(map(str,p.level.values())),'ft'),
        ('9.2','Bilinear plane stress, full quadrature','2 x 2','Gauss'),
        ('9.2','Smeared framing EA per spacing, no deck axial credit',p.steel,'ksi'),
        ('9.2','Convert shear stiffness to kip per foot',12,'in/ft'),
        ('9.3','Chord and collector axial bars',p.steel,'ksi'),
        ('9.4','Pier spring location','Nearest node to midpoint','node'),
        ('9.5','Consistent loading','Linear hats','distribution'),
        ('9.6','Station shear','Nearest edge cell centre','plf'),
        ('9.7',f'Reaction convergence {p.method.line} under {p.method.case}',p.method.change,'percent'),('9.7','Reporting mesh','L2','level'),
        ('9.8','Run verification example','VE-1','check'),
        ('10.1','One section per line','Full length','member'),
        ('10.2','Axial envelope','Tension and compression','kip'),
        ('10.3','Collectors at notch and well','Include both','member'),
        ('11.1','Calculation sheets','Letter portrait','format'),
        ('11.2','Show both principal directions','Plans','drawing'),
        ('11.2.1','Report station fractions',', '.join(f'{v:g}' for v in p.method.points),'fraction'),
        ('11.3','Relative reporting tolerance',p.method.deviation,'percent'),
        ('11.3','Absolute floors for shear, force and displacement',', '.join(f'{v:g}' for v in p.method.floors),'plf, kip, in')]:
        add('criteria',s,t,v,u)
    for src,s,t,v,u,item in [
        ('owner','4.4','Travel limit',p.maxtravel,'in','Diaphragm'),
        ('owner','4.6','Deck type maximum',p.types,'types','DeckZones'),
        ('owner','4.7','Total installed ceiling',p.cap,'USD','Cost'),
        ('framing','Note 1','Typical joist spacing',p.joist_pitch,'ft','EAy'),
        ('framing','Note 2','Mechanical bay adjustment',p.bay_pitch,'ft',p.special),
        ('framing','Note 3','Girder spacing',p.girder_pitch,'ft','EAx'),
        ('framing','Note 4','Use schedule for equivalent chord areas','Listed areas','in2','Framing'),
        ('framing','Note 5','Existing joists and girders','Retain','scope','Framing'),
        ('deck','Note 1','Mechanically fastened rib deck','Wide rib','system','DeckZones'),
        ('deck','Note 3','Joist to rib orientation','Perpendicular','requirement','DeckZones'),
        ('deck','Note 2','Divide nominal shear strength by omega_d',p.omega,'factor','DeckZones'),
        ('deck','Note 4','Shorter span stiffness multiplier',p.spanfactor,'factor',p.special),
        ('deck','Note 5','Use erected rates including fasteners','Installed','USD/sf','Cost'),
        ('chord','Note 1','Continuous plate','Full-strength splice','detail','Chords'),
        ('chord','Note 2','Compare axial load to table','ASD','basis','Chords'),
        ('chord','Note 3','Compression restraint spacing',p.bracing,'ft','Chords'),
        ('chord','Note 4','Installed steel',p.barprice,'USD/lb','Cost'),
        ('hardware','2.1','Embed capacity',p.weld,'kip','E1'),
        ('hardware','2.3','Maximum embed spacing',p.embed_spacing,'ft','E1'),
        ('hardware','2.3','Minimum embeds',p.minimum,'per panel','E1'),
        ('hardware','2.4','Embed rate',p.weldprice,'USD','E1'),
        ('hardware','3.1','Base shear capacity',p.base,'kip/ft','B1'),
        ('hardware','3.2','Fixed base connection','No field change','detail','B1'),
        ('hardware','4.1','Hold-down trigger','Insufficient self weight','moment','T1'),
        ('hardware','4.2','Tie-down capacity',p.tie,'kip','T1'),
        ('hardware','4.3','Tie-down rate',p.tieprice,'USD/panel','T1'),
        ('hardware','5','Magnetic particle sampling',p.inspect,'percent','E1')]:
        add(src,s,t,v,u,item)
    for i,desc in enumerate(['Forces in kips and distributed loads in plf','Grid origin southwest, east and north positive',
                            'Single archive','Complete schedule rows','Calculation and basis tables',
                            'Layered plan views','Requirement traceability'],2):
        add('spec','1.'+str(i),desc,'Applied','issue rule','Package')
    for r in result:
        if not all(str(cell).strip() for cell in r):raise ValueError('incomplete requirement')
    if len(result)>150:raise ValueError('consolidate related register entries')
    return result


def tables(p,z):
    result={name:[] for name in ['DeckZones','ChordSchedule','Piers','ShearWalls','Diaphragm','Chords','Drift','Cost']}
    cost=result['Cost']
    for i,k in enumerate(p.zones):
        j=z.deck[i]
        amount=p.rate[j]*p.area[i]
        result['DeckZones'].append((k,p.stock[j][0],z.stiffness[i],p.strength[j],p.area[i],amount))
        cost.append((k+' deck',p.area[i],p.rate[j],amount))
    for i,k in enumerate(p.bars):
        j=z.rods[i]
        amount=p.length[i]*p.ratebar[j]
        result['ChordSchedule'].append((k,p.plates[j][0],p.length[i],amount))
        cost.append((k+' steel',p.length[i]*p.plates[j][2],p.barprice,amount))
    for title,counts,rate in [('E1 embeds',z.embeds,p.weldprice),('T1 assemblies',z.tied,p.tieprice)]:
        cost.append((title,int(np.sum(counts)),rate,int(np.sum(counts))*rate))
    for x in p.piers:
        w=x.panel
        i=list(p.panels).index(w.name)
        result['Piers'].append((x.name,w.name,w.side,x.a,x.b,x.b-x.a,w.thickness,w.top,x.k,
                                int(z.embeds[i]),'yes' if z.tied[i] else 'no'))
    for i,case in enumerate(p.cases):
        for j,k in enumerate(p.lines):
            result['ShearWalls'].append((case,k,abs(p.loads[k][i])*1000,abs(z.rx[j,i])))
        for (k,t),v in z.stations.items():result['Diaphragm'].append((case,k,t,v[i]))
        for j,k in enumerate(p.bars):result['Chords'].append((case,k,z.bars[j,i]))
        for j,axis in enumerate('XY'):result['Drift'].append((case,axis,z.drift[j,i]))
    result['Convergence']=list(z.levels.values())
    return result


def peak_note(p,field):
    return (f'The auxiliary {field.step:g} ft grid has {field.count:,} active cells. '
            f'The largest centre demand divided by capacity is {field.raw:.4f} '
            f'in {list(p.zones)[field.zone]} at ({field.x:g}, {field.y:g}) ft, '
            f'case {list(p.cases)[field.case]}. '
            f'{field.overloads} cells exceed unity in at least one case. '
            f'On the original L2 footprints, averaging signed shear within each case '
            f'before taking magnitudes gives a maximum ratio of {field.fixed:.4f}.')


def corner_work(p,z):
    """Reconstruct cell properties from the selected rows of the source catalogues."""
    import virtual_work
    mesh=z.model
    special=list(p.zones).index(p.special)
    ey=p.steel*p.joist_area/np.where(mesh.zone==special,p.bay_pitch,p.joist_pitch)
    ex=p.steel*p.girder_area/p.girder_pitch
    shear=[12*p.stock[code][-2]*(p.spanfactor if i==special else 1.) for i,code in enumerate(z.deck)]
    area=[p.plates[code][1]*p.steel for code in z.rods]
    certificate=virtual_work.verify(mesh,z,mesh.force,ex,ey,shear,area,[s.k for s in p.piers])
    return virtual_work.note([certificate])


def basis(p,z,note=''):
    q=lambda pattern:lookup(pattern,p.spec)
    rev=lookup(r'^(.*?Criteria Rev \d+)',p.spec)
    items=[('Kzt',p.kzt,'Topographic study section 4'),('Ke',f'{p.ke:.7f}',p.bm+' and criteria 4.4'),
           ('q_h_psf',f'{p.q:.5f}','AHJ 2 and criteria 4.2'),
           ('screen_wall_top_ft',p.screen,'Roof scan 5.2 and IFC'),
           ('asbuilt_opening_panel',', '.join(p.added) or 'None','IFC opening relationships vs fabrication list'),
           ('asd_combination',f'{p.asd:g}W','Criteria 3.3'),('omega_d',p.omega,'Deck Note 2'),
           ('analysis_method','DIAPH-MT 1.0','Criteria 9'),('mesh_level',z.level,'Criteria 9.7')]
    out=['# Wind load path | ASD','',rev,'','| item | value | source |','|---|---|---|']
    out+=[f'| {key} | {value} | {src} |' for key,value,src in items]
    out+=['','| line | governing scenario |','|---|---|']
    for i,k in enumerate(p.lines):
        out.append(f'| {k} | {list(p.cases)[np.argmax(abs(z.rx[i]))]} |')
    out+=['','Scenarios above govern by absolute in-plane wall reaction. Pressures and station envelopes '
        'are separately recoverable from the schedule.','',
        '## Conflicts and dispositions','',
        p.shop.summary() if p.shop else 'No independent shop elevation comparison was available.','',
        f'Reconstructed {len(p.panels)} wall profiles and all related openings from the IFC sweeps. '
        f'{p.nchecks} comparisons against property sets give maximum absolute difference '
        f'{p.geometry_error:.2g} ft after unit conversion and rounding. Each wall line covers the '
        'prescribed interval with no gaps or overlaps. This checks internal geometry, not field conditions.','',
        f'The current transmittal and AHJ govern. Use Risk Category {p.risk}, Exposure {p.exposure}, V = {p.speed:g} mph '
        f'and the site study Kzt = {p.kzt:g} in place of the earlier speed and unit topographic multiplier. '
        f'Use NAVD 88 benchmark {p.bm} at {p.elevation:,.2f} ft for Ke. Retire the preliminary roof, '
        'panel and criteria issues. Exclude the other building study. Use the notched plan and the well, '
        'with full lateral continuity along the drawn collectors.','',
        f'The issued model adds a field opening in {", ".join(p.added)} relative to the old shop list. '
        f'Top elevations change on {", ".join(p.changed)}. The scan confirms the solid screen at '
        f'{p.screen:g} ft. Subtract openings for pier stiffness only, retaining gross area for wind and weight. '
        'Where a remaining leg is too narrow, assign zero lateral spring.','',
        f'The framing note quotes a reference deck span different from the joist spacing. '
        f'For axial stiffness use the drawn {p.joist_pitch:g} ft typical spacing, with '
        f'{p.bay_pitch:g} ft in {p.special}. The only explicit catalogue '
        f'correction is the {p.spanfactor:g} multiplier on G prime in {p.special}. Retain nominal strength '
        f'divided by {p.omega:g} there. An extra check redistributes patch reactions on their own spans and '
        'uses uniform smeared axial stiffness. Reserve the higher hardware counts.','',
        'Use line-average roof reactions with consistent endpoint weights and an area-based pure torsion couple. '
        'A parapet reaction can exceed its own force at the roof. Internal pressure cancels. '
        'Use nearest boundary-cell centres at the requested stations, with the smaller coordinate first for exact ties. '
        'Use stiffness-weighted support means for relative travel and full spring displacement for pier drift.','',
        f'As a sensitivity study, allow every wall Cp to vary independently within {z.box.cp:g} of its '
        'mean. Hold the net parapet coefficients fixed. This is a conservative box around the '
        'measured coefficients. It carries no probability interpretation. '
        'All reported demands and reactions use the stated mean loads. Include additional hardware '
        f'for this box and the distribution check at a premium of USD {z.cost-z.nominal[2]:,.2f}.','',
        f'Installed cost USD {z.cost:,.2f}. Search evaluated {len(p.trace)} distinct designs. '
        'This is a checked discrete selection without a global optimality claim.']
    if hasattr(z,'refined'):
        start,amount,screened,tried=z.refined
        out+=['','## Local stress sensitivity','',peak_note(p,z.field),'',
              f'The first order had a fine-grid peak ratio of {start.raw:.4f} at USD {amount:,.2f}. '
              f'Screened {screened} catalogue moves and ran {tried} additional fine solves. '
              'The reporting mesh and prescribed convergence test remain unchanged. '
              'Convergence of a support force cannot establish convergence of a local maximum. '
              'Confirm the physical transfer width and corner detailing before construction.']
        if hasattr(z,'repricing'):
            base,bound,steps,fine=z.repricing
            out+=['',f'With chord sizes fixed, the least expensive deck and minimum embed count give a '
                   f'lower cost bound of USD {bound:,.2f}. This omits ties and extra embeds. '
                   f'From the verified order at USD {base:,.2f}, a cost search tested {steps} alternatives, '
                   f'including {fine} additional fine stress solves. The resulting reduction is '
                   f'USD {base-z.cost:,.2f}. The bound need not be feasible.']
        if z.field.raw>1:
            out+=['','Hold the affected detail for review. A low average can hide a local exceedance.']
        if not z.additional_checks:
            fails=[f'{name} / {key} {v:.4f}' for name,ratios in (
                ('design',z.ratios),('alternate',z.alt),('pressure',z.box.ratios),('L3',z.mesh_ratios['L3']))
                for key,v in ratios.items() if not 0<=v<=1]
            out+=['','Further engineering review required for '+', '.join(fails)+'.']
        if hasattr(z,'adjoint_warning'):out+=['',z.adjoint_warning]
    elif hasattr(z,'audit_error'):out+=['',z.audit_error]
    if max(z.ratios.values())>1:out+=['','Hold for revision of '+', '.join(k for k,v in z.ratios.items() if v>1)+'.']
    out+=['','## Sampling at station ties','',wall_criteria.station_note(p,z)]
    out+=['','## Independent nodal equilibrium','',corner_work(p,z)]
    if note:out+=['','## Coordination question','',note]
    return '\n'.join(out)+'\n'



def plot(b,p,z,x0,y0,height,axis):
    """Section-average sign is shown with a diverging scale shared between the two load cases."""
    from reportlab.lib.colors import HexColor
    m=z.model
    sc=height/p.depth
    values=z.stress[:,axis]*1000
    limit=math.ceil(np.max(abs(z.stress))*10)*100
    c=b.c
    c.saveState()
    for (x,y),v in zip(m.centres,values):
        f=min(1.,math.sqrt(abs(v)/limit))
        rgb=[int(round((1-f)*245+f*t)) for t in ((165,65,21) if v<0 else (0,89,116))]
        b.rect(x0+(x-m.h/2)*sc,y0+(y-m.h/2)*sc,m.h*sc+.05,m.h*sc+.05,'#%02x%02x%02x'%tuple(rgb))
    c.setLineWidth(.9)
    for k,l in p.bars.items():
        c.setStrokeColor(HexColor(NAVY))
        a,d=np.array(l.start)*sc+[x0,y0],np.array(l.end)*sc+[x0,y0]
        c.line(*a,*d)
    c.restoreState()
    b.text(x0,y0+height+8,list(p.cases)[axis]+'   /   '+('N-S' if axis==0 else 'E-W'),10,NAVY,True)
    b.text(x0,y0-14,f'Signed cell range {min(values):+.0f} to {max(values):+.0f} plf',9,SLATE)


def report(p,z):
    b=Pages('Semi-rigid roof diaphragm','WIND   /   LATERAL SYSTEM','ASD   /   '+z.level+'   /   0.6W')
    b.page_start('Wind pressures and roof reactions','Design basis   /   Sites, patches and the cantilever above the roof')
    b.sub('01   Site pressure')
    b.note(f'AHJ wind {p.speed:g} mph, exposure {p.exposure}, enclosed. Basic velocity pressure equals '
           f'{p.mult:g} Kz Kzt Kd Ke V squared. Kd = {p.kd:g}, Kzt = {p.kzt:g}. '
           f'Benchmark {p.bm} at {p.elevation:,.2f} ft gives Ke = {p.ke:.5f}. Gross patch areas include openings. '
           'Do not add internal pressure to the lateral resultant.')
    heights=sorted({p.h,*[w.top for w in p.panels.values()]})
    b.table(['Datum','Height, ft','Kz','Strength q, psf','ASD q, psf'],
          [('Roof' if h==p.h else 'Top of panel',f'{h:g}',f'{p.kz*(h/p.zg)**p.exponent:.5f}',
            f'{wind.velocity(h,p):.3f}',f'{p.asd*wind.velocity(h,p):.3f}') for h in heights],[1.3,1,.85,1.3,1.2])
    sample=max(p.panels.values(),key=lambda w:w.top)
    b.sub('02   Wall patch to roof deck')
    b.note(f'Example for {sample.name}, {sample.length:g} ft wide, first full-load case. '
           'Wall uses roof q times Cp. Parapet uses top q times net GCpn. '
           'For each gross patch, take its force times the centroid height divided by deck elevation. '
           'The foundation balances the remainder. Signed values, positive inward.')
    r=[]
    for (key,band),(lo,hi,force,trans) in p.patch.items():
        if key!=sample.name:continue
        r.append((band,f'{lo:g} - {hi:g}',f'{.5*(lo+hi)/p.h:.4f}',f'{force[0]:+.3f}',f'{trans[0]:+.3f}',
                  f'{force[0]-trans[0]:+.3f}'))
    b.table(['Band','Limits, ft','z / h','Patch, kip','Roof, kip','Base, kip'],r)
    b.sub('03   Scenario construction')
    b.note('Sum panel reactions by wall and divide by length. Use consistent linear edge weights. '
           f'The eccentric cases reduce direct loads by {p.torsion:g} and add a pure couple e B |F| about '
           'the area centroid, using the force in the wind direction. Tangential nodal forces are proportional '
           'to tributary area and radius. Force balance and global moment balance were checked separately.')
    b.note(f'Explicit conventions and document conflicts are in design_basis.md. Installed package '
           f'USD {z.cost:,.2f} versus USD {p.cap:,.0f} cap.')
    b.page_start('Diaphragm reactions and wall loads','Each line carries a normal roof load and returns an in-plane reaction. The two directions are orthogonal.')
    b.sub('04   Roof-level line loads   /   plf, magnitude')
    b.table(['Case','From',*p.lines],
            [(k,f'{az:g} deg',*[f'{abs(p.loads[s][i])*1000:.1f}' for s in p.lines])
             for i,(k,(az,e)) in enumerate(p.cases.items())],h=16)
    b.sub('05   Shear wall loads   /   kip, magnitude')
    b.table(['Case','Couple*',*p.lines],
            [(k,f'{z.model.couple[i]:+.0f}',*[f'{q:.2f}' for q in abs(z.rx[:,i])]) for i,k in enumerate(p.cases)],h=16)
    b.note('* Additional torsional couple in kip-ft. Reactions are magnitudes after summing signed spring '
           'forces along each wall. Roof in-plane shear divides among individual full-height legs.')
    b.page_start('Diaphragm shears','Signed element shear flow   /   Blue positive, rust negative, white near zero. Shared square-root scale.')
    plot(b,p,z,40,451,160,0)
    az=np.array([v[0] for v in p.cases.values()])
    plot(b,p,z,328,451,160,int(np.flatnonzero(az==90)[0]))
    b.y=408
    b.sub('06   Design envelope by zone   /   all directions and torsion')
    b.table(['Zone','Pattern','ft2','G prime*','Peak, plf','ASD, plf','D/C'],
       [(k,p.stock[q][0],f'{p.area[i]:,.0f}',f'{z.stiffness[i]:.2f}',f'{z.maxshear[i]:.1f}',
         f'{p.strength[q]:.1f}',f'{z.maxshear[i]/p.strength[q]:.3f}')
        for i,(k,q) in enumerate(zip(p.zones,z.deck))],[.75,1.53,.76,1,1,1,.7],range(2,7),17)
    b.note(f'* kip/in. The {p.special} stiffness multiplier is {p.spanfactor:g}. '
           f'Capacity equals nominal divided by {p.omega:g}. Demand is the maximum absolute cell result '
           'in the zone. Reported stations are samples, not the strength envelope.')
    b.page_start('Chord forces and panel design','Installed line sections   /   All bar intervals and all load directions')
    b.sub('07   Chords and collectors   /   axial envelope')
    b.table(['Line','Section','Length, ft','Demand, kip','Capacity*, kip','D/C'],
        [(k,p.plates[j][0],f'{p.length[i]:g}',f'{z.lines[i]:.2f}',f'{p.allow[j]:.2f}',f'{z.lines[i]/p.allow[j]:.3f}')
         for i,(k,j) in enumerate(zip(p.bars,z.rods))],[.78,1.35,1,1.16,1.24,.75],range(2,6),17)
    b.note('* Lesser of tension and compression allowables. Keep deck brace spacing per the plate schedule, '
           'welded angle connections and full-strength splices. Well collectors close the opening force path.')
    b.sub('08   Panel restraint')
    critical=int(np.argmax([v/(p.base*w.length) for v,w in zip(z.peak,p.panels.values())]))
    w=list(p.panels.values())[critical]
    b.note(f'{len(p.piers)} full-height piers on {len(p.panels)} independent panels. Drop legs under {p.minleg:g} ft. '
        f'Use h = {p.h:g} ft to deck, Ec = {p.ec:g} ksi and G = {p.ratio:g} Ec. Add flexural compliance '
        f'h^3/(3 Ec I) and shear compliance {p.method.shear:g}h/(GA) in inches before inversion. Sum leg forces by panel.')
    b.note(f'Controlling base {w.name}. Demand {z.peak[critical]:.2f} kip versus {p.base*w.length:.2f} kip. '
        f'Moment {p.h*z.peak[critical]:.2f} kip-ft. Gross weight {z.own[critical]:.2f} kip, '
        f'stabilizing moment {p.anchor_factor*z.own[critical]*w.length*.5:.2f} kip-ft. '
        f'Use a {p.tie:g} kip pair assembly at the full lever arm wherever needed.')
    b.note(f'Provide {z.embeds.sum()} embeds at {p.weld:g} kip each, spacing no greater than '
           f'{p.embed_spacing:g} ft and {p.minimum} minimum per panel. Provide {z.tied.sum()} tie-down pairs. '
           'Counts repeated per leg are totals for that panel.')
    b.page_start('Mesh audit and acceptance','DIAPH-MT   /   Four-node bilinear elements, full quadrature, no artificial constraints')
    b.sub('09   Method check   /   independent strength-level example')
    b.table(['Verification example','Analysis','Issued'],
            [(k,f'{actual:.5f}',f'{ref:g}') for k,(actual,ref) in p.bench.items()],[2,1,1],h=16)
    b.sub('10   Refinement at the selected design')
    b.table(['Level','Edge, ft','Cells','Peak, plf','Key support, kip'],
            [(k,f'{s:g}',n,f'{a:.2f}',f'{r:.3f}') for k,s,n,a,r in z.levels.values()],h=18)
    b.note(f'Reaction change from middle to fine is {100*z.gap:.3f}% of the fine reaction. '
           f'The corner maximum is mesh-dependent. Report at {z.level}. EAx = {p.ex:,.0f} kip/ft, '
           f'EAy = {p.ey:,.0f} kip/ft typical, {p.ey*p.bay_factor:,.0f} in {p.special}.')
    b.sub('11   Acceptance ratios   /   demand divided by limit')
    keys=list(z.ratios)
    b.table(['Check','D/C','Check','D/C'],
        [(k,f'{z.ratios[k]:.4f}',keys[i+5] if i+5<len(keys) else 'Maximum',
          f'{z.ratios[keys[i+5]] if i+5<len(keys) else max(z.ratios.values()):.4f}')
         for i,k in enumerate(keys[:5])],[1.9,.8,1.9,.8],(1,3),17)
    b.note(f'Largest support-relative displacement {z.drift.max():.4f} in. Peak pier movement '
        f'{max(z.pierdrift):.4f} in. Nodal residual {z.error:.2e} kip. '
        f'Alternative load and spacing check reaches {max(z.alt.values()):.3f} demand / limit.')
    box=z.box
    b.page_start('Coefficient sensitivity','Additional service check   /   Uniform line pressures, full structural model')
    b.sub('12   From pressure taps to independent line forces')
    b.note(f'Interpret the wind study section 8 repeatability +/- {box.cp:g} in wall Cp as a '
        'sensitivity range. No change to GCpn, geometry, material or dead load. The wall patches '
        'on one line contribute with positive area and moment arm. Their scalar extremes therefore '
        'coincide when every Cp on the line moves together. Line uncertainties are disjoint.')
    b.note('Solve once per unit line force and once for a pure unit couple. Retain the change in '
        'eccentric torque with wind resultant. Check that the resultant cannot change sign within '
        'a torsional case. Replay nominal nodal displacements from those unit solutions.')
    b.sub('13   Independent upper limits on scalar responses')
    b.table(['Response','Nominal D/C','Box D/C','Margin to limit'],
        [(k,f'{z.ratios[k]:.4f}',f'{v:.4f}',f'{1-v:+.4f}') for k,v in box.ratios.items()],
        [1.8,1,1,1.3],(1,2,3),19)
    b.note('For one signed response the exact worst absolute value equals its nominal magnitude '
        'plus the sum of absolute contributions from unit uncertainties. Take maxima after '
        'evaluating this expression at each cell, member, support and load case. The largest '
        'values in the table need not occur at the same pressure realization.')
    b.sub('14   Replay of the critical base reaction')
    b.note(f'Panel {list(p.panels)[box.row]}, case {list(p.cases)[box.case]}. The following signed '
        f'changes maximize that individual support demand. Predicted {box.predicted:.5f} kip. '
        f'A fresh equilibrium solve gives {box.observed:.5f} kip.')
    b.table(list(p.lines),[[f'{box.cp*s:+.3f}' for s in box.vertex]],h=19)
    b.note(f'Nominal hardware requires {z.nominal[0]} embeds and {z.nominal[1]} tie-down pairs. '
        f'After allowing for the pressure box and the separate panel distribution, provide '
        f'{z.embeds.sum()} embeds and {z.tied.sum()} pairs. Combined allowance above the '
        f'nominal selection is USD {z.cost-z.nominal[2]:,.2f}.')
    return b.close()



def plan(p,z):
    import plan_audit
    d,m=canvas(2,{'S-DIAP-SHEAR':4,'S-DIAP-ZONE':9,'S-WALL-REAC':3,'S-CHRD':2,
                  'S-COLL':6,'S-ANNO-TEXT':7,'S-GRID':8})
    def mark(s,x,y,size=2.2,center=True):
        caption(m,'S-ANNO-TEXT',s,x,y,size,center)
    def line(layer,a,b,color=None):
        attrs={'layer':layer}
        if color:attrs['color']=color
        m.add_line(a,b,dxfattribs=attrs)
    for offset,az,direction in [(0,0,'TRANSVERSE'),(p.width+90,90,'LONGITUDINAL')]:
        case=next(i for i,row in enumerate(p.cases.values()) if row==(az,0))
        key=list(p.cases)[case]
        move=np.array([offset,0])
        mark(f'{direction}   /   {key}   /   ASD',offset,p.depth+44,5,False)
        mark('PLAN FT    /    EDGE SHEAR PLF    /    IN-PLANE WALL ACTION KIP',offset,p.depth+35,2.4,False)
        for l in p.grids:
            line('S-GRID',np.asarray(l.start)+move,np.asarray(l.end)+move)
        for i,(tag,g) in enumerate(p.zones.items()):
            g=g.buffer(0)
            for vertices in plan_audit.loops(g):
                m.add_lwpolyline([np.asarray(xy)+move for xy in vertices],
                                 close=True,dxfattribs={'layer':'S-DIAP-ZONE'})
            lab=g.representative_point()
            mark(tag+'   '+str(p.stock[z.deck[i]][0]),offset+lab.x,lab.y+2,1.9)
            idx=z.model.zone==i
            mark(f'{np.max(abs(z.stress[idx,case]))*1000:.0f} plf max',offset+lab.x,lab.y-2,1.8)
        for k,l in p.bars.items():
            line('S-CHRD' if k.startswith('C-') else 'S-COLL',np.array(l.start)+move,np.array(l.end)+move)
            mid=l.midpoint()+move
            mark(k,mid[0]+(3 if l.axis else 0),mid[1]+(0 if l.axis else 3),1.75)
        for i,(name,l) in enumerate(p.lines.items()):
            axis=l.axis
            tang=np.eye(2)[axis]
            out=np.eye(2)[1-axis]*(-1 if name[0] in 'SW' else 1)
            mid=l.midpoint()+move
            r=float(z.rx[i,case])
            action=mid+out*15.5
            for a,b in plan_audit.arrow(action,axis,r,max(abs(z.rx[:,case]))):
                line('S-WALL-REAC',a,b)
            mark(f'{name}   {abs(r):.2f} kip',*(mid+out*(30 if axis else 21.5)),size=2.2)
            for s in p.method.points:
                u=z.stations[name,s][case]
                pos=np.array(l.start,dtype=float)+move
                pos[axis]=min(l.start[axis],l.end[axis])+move[axis]+s*l.length
                line('S-DIAP-SHEAR',pos,pos+out*(2+5.5*u/np.max(z.maxshear)))
                mark(f'{u:.0f}',*(pos+out*9.5),size=1.8)
        mark(f'ASD   /   {p.asd:g}W     |     DECK PLF ARE LOCAL MAXIMA. EDGE TAGS SAMPLE THE SPECIFIED STATIONS.',
             offset,-37,2.15,False)
        mark('ARROWS FOLLOW DIAPHRAGM FORCE ON WALL. CROSS DENOTES ROUNDING TO ZERO. USE LABELS FOR VALUES.',
             offset,-44,2.15,False)
    return drawing(d)


def issue(rec,p,z,note=''):
    p.source_rows=tuple(register(rec,p))
    return bundle({'lateral_schedule.xlsx':schedule(rec.raw('lateral_schedule_template'),tables(p,z)),
        'constraint_register.xlsx':schedule(rec.raw('constraint_register_template'),{'Register':p.source_rows}),
        'design_basis.md':basis(p,z,note),'calculations.pdf':report(p,z),'diaphragm_plan.dxf':plan(p,z)})


def replay(archive,p):
    """Reconstruct discrete choices from the actual workbook. Also check drawing and PDF evidence."""
    pack=reopen(archive)
    if len(pack)!=5:raise ValueError('package boundary')
    wall_criteria.compare_register(sheets(pack['constraint_register.xlsx'])['Register'],p.source_rows)
    rows=sheets(pack['lateral_schedule.xlsx'])
    decks={r[0]:i for i,r in enumerate(p.stock)}
    bars={r[0]:i for i,r in enumerate(p.plates)}
    a=np.array([decks[r[1]] for r in rows['DeckZones'][1:]])
    b=np.array([bars[r[1]] for r in rows['ChordSchedule'][1:]])
    mesh=wind.model(p)
    z=wind.finish(p,mesh,wind.evaluate(p,mesh,a,b,True))
    summary=pack['design_basis.md'].decode('utf-8')
    if p.shop and p.shop.summary() not in summary:raise ValueError('elevation comparison')
    if corner_work(p,z) not in summary:raise ValueError('nodal balance evidence')
    if wall_criteria.station_note(p,z) not in summary:raise ValueError('station audit evidence')
    if '## Local stress sensitivity' in summary:
        grid=wind.extra_grid(p)
        if grid is None:raise ValueError('missing fine solve')
        z.field=wind.resolve_field(p,grid,z)
        if peak_note(p,z.field) not in summary:raise ValueError('fine mesh evidence')
    for k,data in tables(p,z).items():
        if len(rows[k])!=len(data)+1:raise ValueError('missing rows in '+k)
        for x,y in zip(rows[k][1:],data):
            if len(x)!=len(y):raise ValueError('columns in '+k)
            for i,j in zip(x,y):
                if str(i)==str(j):continue
                if isinstance(i,str) or isinstance(j,str) or abs(i-j)>1e-5:
                    raise ValueError(f'export replay {k}: {i} vs {j}')
    if abs(sum(r[3] for r in rows['Cost'][1:])-z.cost)>.02:raise ValueError('cost total')
    import wall_balance
    z.closure=wall_balance.verify(p,z,rows['ShearWalls'][1:])
    import plan_audit
    plan_audit.wind(dxf(pack['diaphragm_plan.dxf']),p,z)
    text=pages(pack['calculations.pdf'])
    if not text or not all('ASD' in page for page in text):raise ValueError('basis missing')
    return z
