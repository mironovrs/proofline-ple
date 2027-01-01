"""Rebuild schedules, structural plan and provenance from the selected roof design."""
from collections import Counter
import math
import numpy as np
from recordset import sheets,dxf
from exports import canvas,outline,caption,drawing,schedule
from issue import bundle,reopen
import deck


def brief(p,f):
    return {'PG_PSF':p.pg,'CE':p.Ce,'CT':p.Ct,'IS':p.Is,'PF_PSF':p.pf,'GAMMA_PCF':p.density,
            'LR_PSF':p.live,'QH_PSF':p.qh,'A_ZONE_FT':p.a,'SDS':p.SDS,'IE':p.Ie,'R':p.R,
            'W_SEISMIC_PSF':p.mass,'FPX_KIP':p.fpx,'WIND_X_KIP':p.wind[0],
            'WIND_Y_KIP':p.wind[1],'DIAPHRAGM_CLASS':f}


def register(p,res):
    """Include validity limits of the selected products, not just load equations."""
    t=p.tables
    rows=[]
    def note(s,k,v,target):rows.append((s,k,str(v),target))
    def req(k,v,t):note(p.eor+' '+p.revision,k,v,t)
    def lat(k,v,t):note(p.lat,k,v,t)
    def cat(k,v,t):note(p.manual_title,k,v,t)
    for code,rev in p.issued:
        note(p.transmittal,'1','Rev '+rev,'Current issue of '+code)
    note(p.transmittal,'3.1','Use the roof structure model','Openings, roof outline and obstacles')
    note(p.transmittal,'3.2','Use the revised screen position','Drift footprint')
    note(p.transmittal,'3.3','Use the reissued criteria throughout','Live and seismic loading')
    note(p.standard,'Table E-1',p.live_reading[1]+' psf','Ordinary flat roof, no occupancy')
    note(p.standard,'3-4.1','Consider local snow buildup','Obstructions on the roof')
    note('29 CFR 1926.754','(e)(3)','Twice the imposed weight, secure and mark','Temporary covers only')
    req('1.1','Locally amended IBC','Code of record')
    req('1.2','UFC overlay','Governing structural requirements')
    req('1.3','UFC roof live-load table governs','Live load precedence')
    req('1.4','Cold formed sheet and profiled diaphragm provisions','Deck')
    req('1.5','Thermal effects excluded','Loading basis')
    req('2.1','Risk Category III','Facility class')
    req('2.1',f'Is = {p.Is:g}, Ie = {p.Ie:g}','Snow and earthquake importance')
    req('2.2','Apply importance to the site study once','Ground snow basis')
    req('3',f'{p.dead:g} psf excluding deck self weight','Collateral gravity load')
    req('3',f'{p.roof:g} psf','Roofing credited against uplift')
    req('3.1','Loads carried by curb framing','Equipment reactions excluded from deck')
    req('3.2','Use separate seismic dead weight','Inertia loads')
    req('4.1',f'{p.live:g} psf','Unreduced load')
    req('4.2',f'{p.live:g} psf','Roof live load without area reduction')
    req('4.3','No framing reduction on a deck panel','Tributary area')
    req('4.4','Separate snow and roof live','Gravity combinations')
    note(p.study,'Table 6-1',f'{p.pg:g} psf','Site ground snow load')
    req('5.1',f'{p.pg:g} psf','Site specific ground snow')
    req('5.1',f'Ce {p.Ce:g}, Ct {p.Ct:g}','Snow exposure and thermal factors')
    req('5.1',f'pf = {p.pf:.2f} psf','Balanced roof snow')
    req('5.2',f'{p.density:.2f} pcf','Snow drift density')
    req('5.3',f'{p.pf/p.density:.3f} ft','Balanced snow depth')
    req('5.4.1','20 ft minimum fetch','Obstruction drifts')
    req('5.4.2','Triangular, limited by available clear height','Snow surcharge shape')
    req('5.4.3','0.75 of drift height','Windward peak')
    req('5.4.4','Along-wind length of the obstruction','Sheltered fetch')
    req('5.4.5','Envelope across directions','Directional superposition excluded')
    req('5.4.6','Apply windward rule over full roof fetch','Parapet loading')
    req('5.4.7','Maximum over zone','Local gravity envelope')
    req('5.5','2 ft clearance trigger','Obstruction screen')
    req('5.5.1','Current equipment plan and roof model','Enclosure, screen and curb locations')
    req('6.1',f'{p.V:g} mph','Basic wind speed')
    req('6.1',f'{p.h:g} ft, Exposure C','Mean roof height and terrain')
    req('6.1',', '.join(f'{v:g}' for v in p.factors),'Kz, Kzt, Kd and Ke respectively')
    req('6.1',f'+/- {p.internal:g}','Internal pressure coefficient')
    req('6.1',f'qh = {p.qh:.2f} psf','Mean roof pressure')
    req('6.2.1',f'{p.a:g} ft','Edge band')
    req('6.2.2','Corner squares, perimeter and two internal fields','Coefficient zones')
    req('Table 6-2',', '.join(f'{v:g}' for v in p.external),'External pressure coefficients from corner to field')
    req('Table 6-2',', '.join(f'{-v:g}' for v in p.uplift),'Net pressure coefficients from corner to field')
    req('6.2.3','0.9 dead load, no suspended load','Uplift resistance')
    req('6.2.4','Most severe suction in zone','Attachment selection')
    req('7.1',f'SDS {p.SDS:g}, Ie {p.Ie:g}, R {p.R:g}','Earthquake design parameters')
    req('7.1',f'{p.omega:g}','Overstrength factor')
    req('7.2',f'{p.sw:g} psf','Seismic roof dead weight')
    req('7.2',f'{p.snowshare*100:g} percent above {p.threshold:g} psf','Balanced snow participation')
    req('7.3',f'{p.secc:g}','Plan eccentricity in both senses')
    req('7.2.1','Uniform snow, exclude drift','Seismic inertia')
    req('7.4',f'{p.omega:g}','Collector overstrength')
    req('8.1','ASD gravity and LRFD lateral and uplift','Capacity basis')
    req('8.2','Separate gravity cases','Snow versus live load')
    req('9.1',f'L/{p.deflection:g}','Deck service deflection')
    req('9.2',f'{p.motion:g} in','Relative diaphragm movement')
    req('9.3',f'{p.flextest:g} times mean drift','Classification threshold')
    req('10.1',f'{p.phi:g}','Diaphragm shear resistance factor')
    req('10.1',f'{p.phit:g}','Fastener resistance factor')
    req('10.1',f'{t.factor:g}','Allowable bending factor')
    req('10.1','Recompute manufacturer rows from equations','Strength and stiffness')
    req('10.2',f'{p.maxgages} gages, {p.maxpatterns} patterns, {p.maxzones} zones, {p.maxrec} rectangles','Construction limits')
    req('10.2',f'{p.dx:g} ft by {p.module:g} ft','Set-out modules')
    req('10.3',f'{p.spacing:g} in','Sidelap spacing limit')
    req('10.4',f'36/{p.bound} minimum and {p.lap} sidelaps per span','Boundary and opening minimum')
    req('10.5','Omit deck at openings','Deck limits')
    req('10.6',f'{p.minseat:g} in','Minimum deck bearing')
    req('10.6','Continuous over at least three spans where possible','Sheet lengths')
    lat('2.1','Exterior braced frames','Lateral resistance')
    lat('2.2','Frame stiffness acts at roof level','Springs')
    lat('2.3','Share between end columns','Support discretisation')
    lat('2.4','Include adjacent bays','Collector extent')
    lat('Table 3-1',', '.join(f'{v:g}' for v in sorted(set(f.k for f,_ in p.grid.frames)))+' kip/in','Individual frame spring stiffnesses')
    lat('Table 4-1',f'{p.wind[0]:g} and {p.wind[1]:g} kip','Roof wind loads along the axes')
    lat('3.1','Distribute via compatibility, not tributary width','Inherent torsion')
    lat('4.1','Strength-level resultant','Wind')
    lat('4.2','Half per loaded wall','Wind force entry')
    lat('4.3',f'{p.wfrac*100:g} percent, {p.wecc:g} eccentricity','Wind torsion case')
    lat('5.1','0.2 and 0.4','Lower and upper coefficients for seismic force')
    lat('5.2','Include applicable snow contribution','Seismic weight')
    lat('5.3','Tributary area','Inertia force distribution')
    lat('6.1','Continuous edge angle','Perimeter chord')
    lat('6.2','Drag members through braced bays','Collector')
    lat('6.2.1',f'{p.chord:g} kip chord, {p.collector:g} kip collector','Governing splice capacities')
    lat('Table 6-1',f'{p.chord:g} kip','Chord splice resistance')
    lat('Table 6-1',f'{p.collector:g} kip','Collector splice resistance')
    lat('Table 6-2',', '.join(f'{v:g}' for v in p.axial)+' kip','Girder, joist and perimeter axial rigidity')
    lat('6.3','Axial bars','Framing')
    lat('6.4','Derive from actual attachment pattern','Deck shear stiffness')
    lat('7.1','In-plane model with discrete springs','Force path')
    lat('7.2','Zero shear transfer through voids','Opening treatment')
    lat('7.3','No roof membrane or out-of-plane stiffness','Model omissions')
    lat('7.4','Linear elastic','Analysis order')
    lat('8.1','Envelope lateral actions including torsion','Reporting')
    lat('8.2','Peak chord axial force','Chords')
    lat('8.2.1','Peak perimeter action near resisting frame','Collectors')
    lat('8.3','Report effective weight, force and classification','Seismic basis')
    lat('8.4','Revisit selection if displacement exceeds limit','Serviceability')
    note(p.owner,'5',f'{p.delivery:g} weeks','Release through site delivery')
    note(p.owner,'3.4',f'{p.dx:g} ft and {p.dy:g} ft','Joist spacing and span')
    note(p.joist_title,'Joists',f'{p.dx:g} ft and {p.dy:g} ft','Support geometry')
    note(p.joist_title,'Joists',f'{p.leg:g} in, {p.seat:g} in','Leg thickness and available bearing')
    note(p.pricelist,'Notes 2–4','Net area, panel lines and connectors per span','Quantity method')
    note(p.pricelist,'Note 5','Count each distinct setup','Installed cost')
    note(p.pricelist,'Rates',f'{p.rates["support"]:g} USD each','Installed support fastener')
    for kind in sorted(set(p.choices[i].kind for i in labels(res))):
        note(p.pricelist,'Rates',f'{p.rates[kind]:g} USD each',kind+' installed sidelap')
    for g in sorted(set(p.choices[i].gage for i,*_ in res['rect'])):
        note(p.stock_title,'Availability',f'{p.lead[g]} weeks',f'Scheduled deck gage {g}')
        note(p.pricelist,'Rates',f'{p.rates[g]:g} USD/sf',f'Material gage {g}')
        thickness,weight,inertia,section=t.weight[g]
        cat('Table 2-1',f'{thickness:g} in, {weight:g} psf, {inertia:g} in⁴/ft, {section:g} in³/ft',
            f'Thickness, weight, inertia and negative modulus of gage {g}')
        cat('Table 3-1',f'{t.uniform[g]:g} psf',f'Allowable total at {p.dx:g} ft span, gage {g}')
        cat('Table 4-1',f'{t.bearing[g]:g} plf',f'End bearing of gage {g}')
        cat('Table 5-0',f'{t.buckling[g]:g} plf',f'Buckling limit of gage {g}')
        cat('Table 6-1',f'{t.pull[g]:g} lb',f'Pull-over of gage {g}')
    for name,value in p.setups.items():
        note(p.pricelist,'Indirects',f'{value:g} USD',name+' charge')
    cat('1.1',f'{p.cover*12:g} in, {t.fy:g} ksi, {t.fu:g} ksi, {t.modulus:g} ksi','Cover, yield, tensile and elastic modulus')
    cat('1.2','Triple span basis','Deck tables')
    cat('3.1',f'{t.factor:g}','Allowable bending factor')
    cat('3.2','Include sheet weight','Total gravity')
    cat('Table 3-1','Use actual span and continuous condition','Allowable total load')
    cat('3.3',f'{t.delta:g}','Continuous span deflection factor')
    cat('4.1',f'{p.minseat:g} in','Bearing for published reaction')
    cat('5.1','Read strength and stiffness from the same catalogue entry','Shear check')
    cat('5.2',f'{t.shear[0]:g} plf and {t.rigidity[0]:g} kip/in','Reference diaphragm')
    cat('5.3','Apply buckling cap','Nominal shear')
    cat('5.8',f'{t.bp} gage and thinner','Button-punch applicability')
    cat('6.1',f'{t.head:g} in','Support fastener head diameter')
    cat('6.2',f'{t.coef:g} and {t.fu:g} ksi','Pull-over coefficient and tensile strength')
    cat('6.3',f'{p.cover*12:g} in','Panel width for fastener tributary area')
    cat('6.4',f'{t.bp} gage and thinner','Button-punch restriction')
    for name,force in t.qs.items():cat('Table 6-2',f'{force:g} lb','Sidelap resistance of '+name)
    cat('7.1','Count at each support','Fastener pitch')
    cat('7.2','Count only connections within the span','Sidelap quantity')
    cat('7.4',f'{p.minleg:g} in','Minimum steel support thickness')
    for i,zone in labels(res).items():
        c=p.choices[i]
        cat(t.diaphragm[c.gage],f'Sn {c.shear/p.phi:g} plf, G prime {c.G:g} kip/in',
            f'{zone} at 36/{c.nails}, {c.kind}, {c.ns} per span')
    if len(rows)>150:raise ValueError('consolidate requirement register')
    return rows


def labels(res):
    return {i:f'Z{j:02d}' for j,i in enumerate(sorted(set(a[0] for a in res['rect'])),1)}


def quantities(p,res):
    bill=Counter()
    for i,x,y,u,v in res['rect']:
        item=p.choices[i]
        area=(u-x)*(v-y)*p.dx*p.module
        lines=area/(p.cover*p.dx)
        bill[f'deck area {item.gage} gage']+=area
        bill['support fasteners']+=lines*item.nails
        bill['sidelap connectors']+=lines*item.ns
    return bill


def results(rec,p,res):
    key=labels(res)
    fields=res['indices']
    rows=res['rows']
    source=rec.raw('^deck_design_TEMPLATE')
    template=sheets(source)
    p.requested_drifts=tuple(tuple(row[:2]) for row in template['Drifts'][1:])
    design=[(key[i],x*p.dx,y*p.module,u*p.dx,v*p.module,c.gage,f'36/{c.nails}',c.kind,c.ns)
            for i,x,y,u,v in res['rect'] for c in [p.choices[i]]]
    cls='FLEXIBLE' if any(r['class']=='FLEXIBLE' for r in rows) else 'SEMI-RIGID'
    basis=brief(p,cls)
    drifts=[]
    for name,face,*_ in template['Drifts'][1:]:
        peak,_,start,end=p.drifts[name,face]
        drifts.append((name,face,peak,start,end))
    summary=[]
    for i,z in key.items():
        spec=p.choices[i]
        inside=fields==i
        shear={r['case']:float(r['q'][inside].max()) for r in rows}
        gravity={f'S0{a+1}':float(load[inside].max()+p.dead+spec.weight) for a,load in enumerate(p.livecases)}
        uplift=float(p.vacuum[inside].max()-.9*(p.roof+spec.weight))
        ratios={s:w/spec.strength for s,w in gravity.items()}
        ratios.update({s:v/spec.shear for s,v in shear.items()})
        ratios['S09']=uplift/spec.pressure
        summary.append((z,max(ratios,key=ratios.get),max(shear.values()),spec.shear,max(gravity.values()),
                        spec.strength,uplift,spec.pressure))
    output={'Zones':design,'DesignBasis':[(r[0],basis[r[0]]) for r in template['DesignBasis'][1:]],
            'Drifts':drifts,'CalcSummary':summary,
            'Diaphragm':[(r['case'],r['axis'],r['q'].max(),r['displacement'],r['chord'],r['collector'],r['class']) for r in rows],
            'BOM':[(k,round(v,5),'sf' if 'area' in k else 'ea') for k,v in sorted(quantities(p,res).items())]}
    return schedule(source,output)


def plan(p,res):
    names=labels(res)
    d,m=canvas(2,{'S-FRAMING':8,'S-OPENING':1,'S-DECK-ZONE':4,'S-DECK-TEXT':7,
                  'S-LEGEND':3,'S-BRACE':5})
    for x in np.linspace(0,p.width,p.grid.nx+1):m.add_line((x,0),(x,p.depth),dxfattribs={'layer':'S-FRAMING'})
    for y in np.linspace(0,p.depth,p.grid.ny+1):m.add_line((0,y),(p.width,y),dxfattribs={'layer':'S-FRAMING'})
    for f,_ in p.grid.frames:
        def xy(a):return (a,f.wall) if f.axis==0 else (f.wall,a)
        m.add_line(xy(f.start),xy(f.end),dxfattribs={'layer':'S-BRACE','lineweight':100})
        x,y=xy((f.start+f.end)/2)
        caption(m,'S-LEGEND',f.name,x+(0 if not f.axis else (6 if x else -6)),y+(0 if f.axis else (5 if y else -5)),1.4,True)
    for h in p.openings:
        outline(m,'S-OPENING',h.left,h.bottom,h.right,h.top)
        m.add_line((h.left,h.bottom),(h.right,h.top),dxfattribs={'layer':'S-OPENING'})
        m.add_line((h.left,h.top),(h.right,h.bottom),dxfattribs={'layer':'S-OPENING'})
    for i,x,y,u,v in res['rect']:
        clr=(4,2,6,3,5,7)[list(names).index(i)%6]
        outline(m,'S-DECK-ZONE',x*p.dx,y*p.module,u*p.dx,v*p.module,clr)
        caption(m,'S-DECK-TEXT',names[i],(x+u)/2*p.dx,(y+v)/2*p.module,min(2.5,(u-x)*p.dx/4),True)
    caption(m,'S-LEGEND','ROOF DECK   /   PLAN IN FEET   /   NORTH UP',0,p.depth+19,3.8)
    caption(m,'S-LEGEND','Gravity and wind attachment schedule     |     Simulation for review',0,p.depth+11,2.)
    for j,(i,z) in enumerate(names.items()):
        c=p.choices[i]
        caption(m,'S-LEGEND',f'{z}    {c.gage} GA    36/{c.nails}    {c.kind} x {c.ns} / SPAN',0,-15-5*j,2.1)
    return drawing(d)


def basis(p,res,review):
    import deck_check
    import deck_sources
    peak=max(res['limits'].values())
    rows=res['rows']
    stations=len(p.grid.frames)
    g=sum(p.active.flat)
    opening=p.active.size-g
    table=['|Zone|Gage|Support|Sidelaps per span|Net sf|G′ (kip/in)|','|---|---:|---|---|---:|---:|']
    for i,z in labels(res).items():
        c=p.choices[i]
        area=int(np.sum(res['indices']==i))*p.dx*p.module
        table.append(f'|{z}|{c.gage}|36/{c.nails}|{c.ns} {c.kind}|{area:g}|{c.G:g}|')
    issues=[k for k,v in res['limits'].items() if v>1.00001]
    witness=', '.join(f'({x+1}, {y+1})' for x,y in res['packing'])
    disposition='Hold for redesign. Preliminary violations in '+', '.join(issues) if issues else 'Candidate for independent review.'
    valid=p.tables
    return f"""# Roof deck | Calculation note

{disposition} Simulated issue only. The project transmittal establishes {p.eor} as the design basis. The current model {p.mdl} controls the relocated screen and openings. Geometry is transformed from its IFC project units to feet. The old plan and the prior design criteria are excluded.

{deck_sources.trace(p)}

## Local design

The {p.width:g} × {p.depth:g} ft plan uses {p.dx:g} × {p.module:g} ft check cells. Omit all {opening} cells with positive intersection area at framed openings. Net coverage equals {g*p.dx*p.module:g} sf. Apply the stronger boundary fastening along the exposed edges. Require at least {p.minseat:g} in of bearing over steel of adequate thickness. Confirm continuity at trims and check erection loading separately before release.

Use the {p.study} site study at {p.pg:g} psf. The flat snow load is 0.7 × {p.Ce:g} × {p.Ct:g} × {p.Is:g} × {p.pg:g} = {p.pf:.3f} psf. Density {p.density:.3f} pcf implies balanced depth {p.pf/p.density:.3f} ft. Test windward fetch from each edge and sheltered fetch over each obstruction. Clip the triangular surcharge at the available height and broaden it subject to the criteria limit. Check individual cell maxima. The resulting maximum snow demand is {float(p.gravity[p.active].max()):.2f} psf. Keep {p.live:g} psf unreduced live separate. Gravity uses total ASD bending, end reaction and imposed-load deflection. Frame-supported unit weights stay off the deck.

For LRFD uplift the velocity pressure is {p.qh:.3f} psf. The corner square has side {p.a:g} ft. Use the most severe coefficient touched by each cell and deduct only 0.9 times the roof assembly and deck weight. Apply the fastener tension factor to the tabulated pull-over resistance divided by tributary area.

## Coupled lateral model

Per {p.lat}, roof mass intensity is {p.sw:g} + {p.snowshare:g} × {p.pf:.3f} = {p.mass:.4f} psf. The bounded single-storey coefficient is {p.fpx*1000/(p.mass*p.width*p.depth):.6f}. Fpx is {p.fpx:.3f} kip distributed by plan area. Envelope both signs of eccentricity. Split wall pressures across the two loaded elevations and also check reduced wind with a plan couple.

Use axial bars and constant-shear panels. Assemble the perimeter axial rigidity in parallel. Split each of the {stations} frame springs between bay ends. The harmonic mean represents strips in series. A cut through a panel removes its shear path while its axial framing remains. A second run discounts the remaining strips by their net height fraction. The larger utilization governs acceptance. The load fraction at stabilizers is at most {max(r['stability'] for r in rows):.3g}.

Report diaphragm movement relative to the line between the two displaced frame lines. Compare it to {p.flextest:g} times mean frame drift. The peak relative displacement is {max(r['displacement'] for r in rows):.4f} in, the largest absolute roof translation is {max(r['travel'] for r in rows):.4f} in. Confirm this distinction under §9.2 before approval. For each direction use axial forces on the chord lines and within one bay of the resisting frames. Amplify the collector by {p.omega:g} in the designated case. Splices limit the chord to {p.chord:g} kip and the collector to {p.collector:g} kip.

## Procurement and zones

{chr(10).join(table)}

{deck_check.report(p,res['indices'],rows,labels(res))}

## Catalogue and procurement checks

{deck_sources.cost_note(p,res,quantities(p,res))}

{p.manual_title} §5.2 supplies separate power laws for strength and rigidity. Reconstructed {valid.rows} eligible combinations from sheet thickness, pattern, sidelap count and connector strength, including the §5.3 buckling cap. The largest differences from print were {valid.max_q:.4f} plf and {valid.max_g:.5f} kip/in before rounding. Minimum joist leg thickness {p.leg:g} in versus {p.minleg:g} in required. Available bearing {p.seat:g} in versus {p.minseat:g} in required. Verify as erected, particularly at openings and splices.

Filter the stock list to the {p.delivery:g} week allowance. For each available section pair its stiffness with the resistance of that exact attachment. Starting with uniform options, test lower stiffness strips between braced bays wherever the collector derivative supports it. Re-solve the whole system after each change. Evaluate rectangular savings allowing for setup charges. Each operating zone has a single fastener schedule. Keep the deck and connection changes visible at every rectangle.

Reviewed {len(res['trials'])} configurations. Installed cost USD {res['cost']:,.2f}. Largest modeled utilization {peak:.4f}, including detailing minima. Classify each loading against its own mean support drift before enveloping the cases.

The following cells need separate rectangles. Columns and rows start at 1 at the lower left. For each pair, the smallest enclosing rectangle either hits an opening or admits no single specification under the local checks. Check the pairs before using this bound.

{witness}

Even a relaxed design pays at least for {len(res['packing'])} rectangles, one zone, one gage and one attachment pattern. Add the cheapest locally permissible stock in each active cell to obtain a lower bound of USD {res['bound']:,.2f}. This relaxes zone continuity and lateral constraints. The cost gap is not evidence that a specific saving can be achieved.

{review}
"""


def issue(rec,p,res,review=''):
    return bundle({'deck_design.xlsx':results(rec,p,res),'roof_deck_plan.dxf':plan(p,res),
                   'constraint_register.xlsx':schedule(rec.raw('^constraint_register_TEMPLATE'),
                                                      {'Register':register(p,res)}),
                   'design_basis.md':basis(p,res,review)})


def replay(payload,p):
    from drawing_guard import rectangle
    ar=reopen(payload)
    model=dxf(ar['roof_deck_plan.dxf'])
    if model.header['$INSUNITS']!=2:raise ValueError('coordinate units')
    book=sheets(ar['deck_design.xlsx'])
    opts={(c.gage,f'36/{c.nails}',c.kind,c.ns):i for i,c in enumerate(p.choices)}
    zmap={}
    cells=np.full(p.active.shape,-1,int)
    shapes=Counter()
    expected=Counter()
    rect=[]
    for z,x,y,u,v,g,pattern,kind,n in book['Zones'][1:]:
        idx=opts[g,pattern,kind,n]
        if z in zmap and zmap[z]!=idx:raise ValueError('inconsistent zone')
        zmap[z]=idx
        shapes[x,y,u,v]+=1
        expected[z,round((x+u)/2,6),round((y+v)/2,6)]+=1
        coords=(x/p.dx,y/p.module,u/p.dx,v/p.module)
        l,b,r,t=map(round,coords)
        if max(abs(x-round(x)) for x in coords)>1.e-6 or not (0<=l<r<=cells.shape[1] and 0<=b<t<=cells.shape[0]):
            raise ValueError('off-grid zone')
        if np.any(cells[b:t,l:r]!=-1):raise ValueError('double coverage')
        cells[b:t,l:r]=idx
        rect.append((idx,l,b,r,t))
    if not np.array_equal(cells>=0,p.active):raise ValueError('opening mismatch')
    drawings=Counter()
    labels=Counter()
    for e in model.modelspace():
        if e.dxf.layer=='S-DECK-ZONE':
            if (e.dxftype()!='LWPOLYLINE' or not e.closed or e.dxf.elevation!=0
                or tuple(e.dxf.extrusion)!=(0.,0.,1.)):raise ValueError('open or displaced rectangle')
            drawings[rectangle(e.get_points('xyb'))]+=1
        if e.dxf.layer=='S-DECK-TEXT':
            if e.dxftype()!='TEXT':raise ValueError('unexpected zone label')
            pt=e.dxf.align_point if e.dxf.hasattr('align_point') else e.dxf.insert
            labels[e.dxf.text,round(pt.x,6),round(pt.y,6)]+=1
    if shapes!=drawings or labels!=expected:raise ValueError('plan is stale')
    total=Counter({item:q for item,q,_ in book['BOM'][1:]})
    if len(total)!=len(book['BOM'])-1 or any(
            unit!=('sf' if 'area' in item else 'ea') for item,_,unit in book['BOM'][1:]):
        raise ValueError('duplicate or mislabeled bill')
    if total!=quantities(p,{'rect':rect}):raise ValueError('bill mismatch')
    import deck_sources,recordguard
    terms=sheets(ar['constraint_register.xlsx'])['Register']
    recordguard.original_table('Register',p.reg_header,register(p,{'rect':rect}),terms)
    note=ar['design_basis.md'].decode('utf-8')
    if deck_sources.trace(p) not in note or deck_sources.cost_note(p,{'rect':rect},total) not in note:
        raise ValueError('issue history or count method missing from calculation note')
    reread,limits=deck.robust(p,cells)
    import deck_check
    names={v:k for k,v in zmap.items()}
    cls='FLEXIBLE' if any(r['class']=='FLEXIBLE' for r in reread) else 'SEMI-RIGID'
    controls=deck_check.verify(p,book,cells,reread,names,brief(p,cls),note)
    costs=deck.pricing(p,cells,rect)
    if not math.isfinite(costs):raise ValueError('constructability')
    for line,row in zip(book['Diaphragm'][1:],reread,strict=True):
        expected=(row['q'].max(),row['displacement'],row['chord'],row['collector'])
        if (line[:2]!=[row['case'],row['axis']] or line[6]!=row['class']
            or not np.allclose(line[2:6],expected,rtol=0,atol=1.e-5)):raise ValueError('stale forces')
    return dict(cells=int(p.active.sum()),zones=len(zmap),rectangles=len(rect),cost=round(costs,2),controls=controls,
                peak={k:round(v,5) for k,v in limits.items()},reaction_error=max(r['imbalance'] for r in reread))
