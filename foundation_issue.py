"""Coordinate the geometry, cost, improvement record and evidence for a foundation design."""
import io
import json
import math
import re
from collections import Counter
import openpyxl
from issue import bundle,reopen
from recordset import bounded_package
from exports import schedule
import bearing_review as br


def parameters(p):
    z=p.winner
    foundation=dict(project=dict(campus_total_cost_usd=round(z.cost,2),frost_depth_in=p.minD,
        afi_100yr_F_days=p.frost['afi_100yr_F_days']),pads={})
    improvement=dict(stress_concentration_ratio_ns=p.ns,pier_diameter_in=p.dia,
        rigs_mobilised=z.rigs,mobilisation_cost_usd=z.fee,pads_improved=z.pads,
        rig_assignments=z.assignment,modulus_tests={},pads={})
    basis=dict(frost=p.frost,pads={},campus=dict(rigs_mobilised=z.rigs,mobilisation_cost_usd=z.fee,
          total_cost_usd=round(z.cost,2),pads_improved=z.pads),
          rejected_criteria=['UFC 3-220-01N and UFC 3-220-10N, 2005, cancelled',
            'Floating recommendations in the adjacent parcel report and the retired geotechnical addendum',
            'Superseded structural basis and older AFI product',
            'Bridge-specific movement guidance in FHWA GEC 6',
            'Hydraulic load combinations and durability factors in EM 1110-2-2104'])
    for b,(spread,piers) in zip(z.chosen,p.alts):
        pad=b.pad
        rows=foundation['pads'][pad.tag]=dict(bearing_depth_in=b.d,fs_bearing=pad.fs,occupancy_class=pad.occupancy,
            improved=b.improved,sulfate_pct=pad.sulfate,sulfate_exposure_class=pad.sclass,
            exposure_classes=pad.classes,fc_psi=pad.fc,max_wcm=pad.wcm,dewatering_days=b.pump,
            governing_constraint=b.governs,foundations={})
        basis['pads'][pad.tag]=dict(governing_constraint=b.governs,foundation_decision='IMPROVED_SPREAD' if b.improved else 'SPREAD',
            spread_only_cost_usd=round(spread.cost,2),improved_cost_usd=round(piers.cost,2))
        if b.improved:
            improvement['pads'][pad.tag]=dict(stiffness_modulus_pci=pad.kg,
                treatment_depth_ft=max(r.depth for r in b.items),total_pier_lf=sum(r.pier*r.depth for r in b.items))
            improvement['modulus_tests'][pad.tag]=b.tests
        for r in b.items:
            g,k=r.grid,r.idx
            one=rows['foundations'][r.a.tag]=dict(foundation_type='IMPROVED_SPREAD' if r.pier else 'SPREAD',
                B_in=int(g.B[k]),L_in=int(g.L[k]),thickness_in=int(g.ht[k]),bearing_stratum=p.layers[g.layer[k]].tag,
                reinforcement_ratio=math.ceil(g.rho[k]*1e10-1e-8)/1e10,bar_size=int(g.bar[k]),bar_spacing_in=int(g.space[k]),
                q_net_ksf=round(float(g.q[k]),7),q_allow_net_ksf=round(float(g.bound[k]),7),
                settlement_in=round(r.settlement,8),pier_count=r.pier,pier_diameter_in=p.dia if r.pier else 0,
                pier_depth_ft=r.depth,area_replacement_ratio=round(r.ratio,9),top_of_pier_stress_psf=round(r.stress,4),
                governing_constraint=r.governs)
            if r.a.wall:
                one.update(sliding_fs=round(float(g.slide[k]),6),eccentricity_in=round(g.ecc,6),uplift_fs=round(float(g.lift[k]),6))
    return foundation,improvement,basis


def schedule_data(geometry,fields):
    rows=[]
    for tag,data in geometry['pads'].items():
        for key,unit in data['foundations'].items():
            valid=dict(data,**unit,pad=tag,foundation_tag=key)
            rows.append(tuple(valid[col] for col in fields))
    return rows


def register(p):
    docs=dict(geo='UFC_3-220-01_',struct='UFC_3-301',mix='UFGS_03',earth='UFGS_31',bend='EM_1110-2-2104',
        chem='EM_1110-2-2000',wall='EM_1110-2-2502',bearing='EM_1110-1-1905',fm='UFC_3-220-20',
        piers='FHWA_GEC13',climate='AFI_.*rtp_',station='AFI_station',old='Air_Freezing_Index_return',
        log='RFI_log',ahj='AHJ_amendment',ground='grading_and',bod='Basis_of_Design.*docx',
        report='Geotechnical_Data_Report',proposal='budget_proposal',lab='laboratory_test_summary',
        plan='column_grid',model='base_reactions',loads='load_combination_memo',price='bid_schedule',
        bim='BIM_parameter',form='schedule_TEMPLATE')
    titles={k:p.rec.one(v).name for k,v in docs.items()}
    keys=', '.join(b.pad.tag for b in p.winner.chosen)
    improved=', '.join(p.winner.pads) or 'Improvement alternatives'
    walls='Shear-wall strips on '+keys
    out=[]
    def add(source,clause,req,value='',unit='',applies=keys,answer='',kind='hard'):
        out.append((f'FD-{1+len(out):03}',titles[source],clause,req,value,unit,kind,applies,answer or req))
    add('geo','2-4.7.1','Check net capacity, total movement and relative settlement locally.',3,'methods',
        answer='Screen with three capacity methods. Apply the specified layered settlement calculation throughout.')
    add('geo','Table 2-3','Select the soil factor by occupancy.',', '.join(a.tag+' '+str(a.fs) for a in p.pads),'FS',
        answer='Buildings row by pad. No super-flat operation is specified.')
    add('geo','2-4.5.1','Apply soil safety factors when deriving the allowable pressure.')
    add('geo','2-4.7.1','Limit post-construction movement to the lesser project or code value.',p.total,'in')
    add('geo','2-4.7.1','Check each consecutive station pair for angular distortion.',1/p.move,'in/in')
    add('geo','2-4.7.1','Minimum width of individual footings.',p.iso,'in')
    add('geo','2-4.7.1','Minimum continuous width and margin over wall thickness.',f'max({p.strip}, t+{p.extra})','in',walls)
    add('geo','2-4.8.4','Use the municipal frost requirement.',p.minD,'in',answer='Permit amendment governs.')
    add('struct','2-6.2','Document the design frost line and verify the bearing elevation.',p.minD,'in')
    add('ahj','Amendment 3','Apply station-of-record threshold to current AFI.',p.trigger,'°F-days',
        answer=f"{p.station}, {p.frost['afi_product_period']}. Use {p.minD} in.")
    add('climate',p.station,'Read the 100-year annual air-freezing index.',p.frost['afi_100yr_F_days'],'°F-days')
    add('station',p.station,'Match the permit station by ID and location.',p.station,'ID')
    add('log','RFI-007','Reject the older climate series.',p.frost['afi_product_period'],'period',answer='Superseded product set aside.')
    add('ahj','Amendment 4','Require site-specific bearing and settlement analysis.')
    add('geo','2-4.6.4','Do not use the presumptive load-bearing value for final sizing.')
    add('geo','2-4.8.1','Flag adjacent influence for final detailing.',1.5,'widths',
        answer='Apply RFI-017 for the individual study units. Detail combined construction where needed.')
    add('log','RFI-017','Use individual units without overlapping influence reductions for this phase.')
    add('log','RFI-019','Sum elastic layer compression under a rectangular 2V:1H stress spread.',p.dz,'ft',
        answer=f'Midpoints to max(4B, {p.integration:g} ft). Replace the improved upper zone by its measured spring.')
    adopted=('Adopt the lower of Meyerhof and Brinch Hansen for drained vertical load. Record Terzaghi as a comparison.'
             if br.use_depth_terms(p) else 'Adopt the least net allowable from the three methods.')
    add('log','RFI-021','Report one defensible pressure after three analyses.',3,'methods',answer=adopted)
    add('geo','Appendix B','Use applicable analysis guidance for evaluated shallow foundations.')
    add('bearing','4-2','Check the ultimate capacity formulation for a shallow base.')
    add('fm','Equation 5-3','Use service structural reaction divided by footprint.','P/(BL)','ksf')
    add('fm','Equation 5-14','Convert each ultimate pressure to a net allowable.','qult/FS − surcharge','ksf')
    add('fm','Equation 5-15','Apply the effective stress general bearing-capacity equation.')
    add('fm','Table 5-2','Use friction-dependent capacity factors from matching methods.')
    add('fm','Table 5-3','Distinguish method applicability by drainage, geometry and load.',answer=adopted)
    add('fm','Table 5-5','Apply Terzaghi shape adjustments.')
    add('fm','Table 5-6','Use Meyerhof factors with their own shape and depth terms.')
    add('fm','Table 5-8','Use the drained Brinch Hansen factors.')
    add('fm','Figure 5-6','Correct surcharge and effective soil weight for water position.')
    add('report','2','Use drained strength, unit weight and station-specific layer moduli.',p.water,'pcf water')
    add('report','3','Match boring contacts to the foundation line.')
    add('report','4','Interpolate linearly inside each boring pair. Clamp at the endpoints.',.1,'ft')
    add('ground','2','Use stabilised groundwater depths.',', '.join(str(a.gwt) for a in p.pads),'ft in pad order')
    add('struct','2-4.3','Use project structural load combinations.')
    add('loads','2','Match service, strength and wind reactions by limit state.')
    add('model','load_case','Separate service D + L from strength and lateral combinations.')
    add('plan','FDN-TAG','Use station and support geometry on column line A.')
    add('geo','2-4.6.3','Check sliding with conservative soil resistance.',p.slide,'FS',walls)
    add('fm','4-5.1.3','Require the higher sliding margin when taking passive credit.',p.slide,'FS',walls)
    add('wall','3-12','Limit equilibrium at vertical smooth face on level ground.','tan²(45°+φ/2)','Kp',walls)
    add('wall','4-11','Evaluate resisting versus driving force.','R/H','FS',walls)
    add('loads','3','Use reduced friction angle and partial passive mobilisation.','2φ/3, 0.5 Pp','',walls)
    add('fm','Equation 5-5','Keep the resultant inside the middle third.','B/6','in',walls)
    add('fm','Figure 5-41','Transient uplift resistance factor.',1.5,'FS',walls,
        'Limit credit to gravity on the projection. No side shear or uplift cone.')
    add('loads','3','Use factored gravity including the footing, overlying soil and dead reaction.',.6,'factor',walls)
    add('bod','2','Select occupancy and F, W and C exposures by building.')
    add('lab','notes','Use the greater measured soluble sulfate concentration in the upper stratum.')
    add('chem','Table 2-2','Derive sulfate severity from the dry-soil concentration.',f'{p.moderate:g} to {p.severe:g}','% moderate')
    for ref,letter,name in [('2.5.2.2','F','Frost exposure'),('2.5.2.3','C','Corrosion'),('2.5.2.4','S','Sulfate'),('2.5.2.6','W','Water')]:
        for code in sorted({c for a in p.pads for c in a.classes if c.startswith(letter)}):
            water,fc=p.exposures[code]
            where=', '.join(a.tag for a in p.pads if code in a.classes)
            add('mix',ref,name+' class '+code,('—' if water==1 else f'{water:g}')+f', {fc}','w/cm, psi',where,
                'Select the strictest concurrent limits. Retain the applicable cement, air and chloride restrictions.')
    add('bod','3','Use the lowest priced available strength meeting structural and durability requirements.',p.fy,'psi yield')
    add('bod','3','Minimum gross ratio in both directions.',p.rho,'in²/in²')
    add('bod','3','Take effective depth as thickness less a cover allowance.',p.cover,'in')
    add('geo','2-4.7.7','Observe the deep-footing steel ratio and distribution.',p.thick,'in²/in²',
        answer='Owner minimum controls. Use identical mats on both faces over 36 in.')
    add('struct','2-6.1','Apply 1808.8.2.1 to thick members. Use No. 4 or larger.',p.maxbar,'in maximum spacing')
    add('bend','5.1','Evaluate reduced shear capacity.',.75,'φ',answer='Section mechanics only. Omit hydraulic load combinations.')
    add('bend','D.6','Use worked-example flexure and shear reductions.','0.90, 0.75','φ',answer='Project load cases govern.')
    add('bod','4','Share bearing depth, follow the dimension grid and use whole count and treatment length.',p.step,'in')
    add('bod','4','Minimum footing thickness.',p.thin,'in')
    add('bod','4','Maximum bearing depth.',p.deep/12,'ft')
    add('piers','4.2.1','Use the rigid-footing stress concentration ratio.',p.ns,'ratio',improved)
    add('log','RFI-011','Reject proprietary stress concentration ratios.',p.ns,'ratio',improved)
    add('piers','4.2.1','Provide sufficient replacement area.',p.minratio,'minimum fraction',improved)
    add('piers','Equation 5-12','Determine pier-head stress by load sharing.','q ns / [1 + (ns − 1) ar]','psf',improved)
    add('piers','Equation 5-13','Use pad-specific stiffness for reinforced-zone deformation.','qg/kg','in',improved)
    add('piers','Equation 5-14','Accumulate layer compression below treatment or the spread sole.','Δσ H/Es','ft')
    add('piers','5.2.2','Verify stiffness by production modulus testing.',1,'per improved pad',improved)
    add('proposal','2','Match installed pier diameter and clear spacing.',f'{p.dia:g} in, {p.gap:g} ft','',improved)
    add('proposal','2','Stay inside the treatment interval below the soffit.',f'{p.minpier}–{p.maxpier}','ft',improved)
    add('proposal','2','Cap pier-head stress.',p.maxstress,'psf',improved)
    add('proposal','3','Use the tested stiffness for each specific pad.',', '.join(str(a.kg) for a in p.pads),'pci in pad order')
    add('proposal','4','Limit assigned pads per rig. Charge full mobilisation.',p.slots,'pads/rig',improved,
        f'USD {p.rig:,.2f} per rig. Pay even for a partly filled final rig.')
    add('proposal','5','Install, prepare working platform and perform one production test per improved pad.',
        f'{p.perft:g}, {p.working:g}, {p.modtest:g}','USD/LF, /SY, /EA',improved)
    add('ground','3','Excavate with required working room and side slopes.',p.slope,'H:1V')
    add('ground','3','Round pumping days up by pad.',p.pump,'day/ft submerged')
    add('earth','3.1.2.2','Control groundwater during excavation.')
    add('earth','3.4.5','Keep the prepared structural bearing surface intact.')
    add('price','notes','Pay excavation with working room. Deduct concrete from backfill.')
    add('price','unit_prices','Apply the issued budget rates by measured unit.')
    add('bim','Rules the generator enforces','Coordinate both JSON objects with the schedule and wall checks.')
    add('form','instructions','Keep one row per tag with zero pier entries for conventional foundations.')
    if len(out)>96:raise ValueError('review citation scope')
    return schedule(p.rec.raw('constraint_register_template'),{'CONSTRAINT REGISTER':out},guide=[
        'Reading the issued register',
        f'Trace each of the {len(out)} entries to its source document and local clause.',
        'Use the scope field to find the affected tags. Read values with their units and individual limits.',
        'Refer unresolved scope or authority conflicts to the engineer before release.'])


def matrix(p):
    lines=['# Foundation option review',
        'Each alternative is a coordinated pad arrangement at one depth. Its unit costs include excavation, '
        'backfill, reinforced concrete and, where used, pier work and platform. Pad totals include dewatering '
        'and required testing. Rig deployment is priced once in the campus decision. '
        'Widths, lengths, depths, effective shear depths and movement are in inches. '
        'Allowables are Terzaghi / Meyerhof / Brinch Hansen, then the design value, in ksf. '+
        ('Use the lower of the last two under the drained vertical combination.'
         if br.use_depth_terms(p) else 'Use the lowest of the three.')]
    for chosen,pair in zip(p.winner.chosen,p.alts):
        pad=chosen.pad
        lines.append(f'## {pad.tag} | {pad.title}')
        lines.append(f'Use {"targeted improvement" if chosen.improved else "conventional spread"} at {chosen.d} in. '
            f'{chosen.governs.replace("_"," ").lower()} at {chosen.use:.2%} is the closest check. '
            f'Conventional USD {pair[0].cost:,.2f} at {pair[0].d} in. Improved USD {pair[1].cost:,.2f} at {pair[1].d} in. '
            f'Local saving before rigs USD {pair[0].cost-pair[1].cost:,.2f}. '
            f'Selected pricing includes {chosen.pump} pumping days at USD {p.dewater:,.2f} per pad-day.')
        head=['| Tag | D+L / factored kips | B × L × h | Net ksf | Three allowables → adopted | Movement | Worst adjacent Δs/L | Control | Support | Spread USD | Improved programme USD |',
              '|:--|--:|--:|--:|--:|--:|--:|:--|:--|--:|--:|']
        summary=[]
        for r,v,w in zip(chosen.items,pair[0].items,pair[1].items):
            g,k=r.grid,r.idx
            a=r.a
            checks=' / '.join(f'{x:.3f}' for x in g.methods[:,k])
            mode='spread' if not r.pier else f'{r.pier} piers × {r.depth} ft'
            head.append(f'| {a.tag} | {a.service:g} / {a.strength:g} | {g.B[k]} × {g.L[k]} × {int(g.ht[k])} | '
                f'{g.q[k]:.4f} | {checks} → {g.bound[k]:.4f} | {r.settlement:.5f} | {r.angular:.7f} | '
                f'{r.governs} | {mode} | {v.cost:,.2f} | {w.cost:,.2f} |')
            detail=(f'- {a.tag} • Station {a.station:g} ft. Contact at {a.first:.1f} ft. '
                    f'Soil {p.layers[g.layer[k]].tag}. One-way d ≥ {g.d1[k]:.2f}, two-way '
                    +('not applicable' if a.wall else f'd ≥ {g.d2[k]:.2f}')+
                    f', actual {g.ht[k]-p.cover:g}. No. {g.bar[k]} at {g.space[k]} in each direction'
                    +(' on each face' if g.ht[k]>36 else ' at tension face')+
                    f', ρ = {g.rho[k]:.6f}. Concrete {g.vol[k]:.2f} CY, steel {g.lbs[k]:,.0f} lb, excavation {g.cut[k]:.2f} CY.')
            if r.pier:
                detail+=(f' Replacement {r.ratio:.4f}, qg {r.stress:,.1f} psf. Settlement '
                         f'{r.stress/(144*pad.kg):.4f} upper + {g.comp[k,r.depth]:.4f} lower.')
            if a.wall:
                detail+=(f' Sliding FS {g.slide[k]:.3f} ≥ {p.slide:g} for {abs(a.wind):g} kip wind. '
                         f'e = {abs(a.moment):g} kip-ft / {a.axial:g} kip = {g.ecc:.3f} in ≤ B/6 = {g.B[k]/6:g} in. '
                         f'Uplift FS {g.lift[k]:.3f} ≥ 1.5 against {a.uplift:g} kip.')
            summary.append(detail)
        lines.append('\n'.join(head))
        lines.append('\n'.join(summary))
    return '\n\n'.join(lines)+'\n'


def narrative(p,basis,challenge):
    floor=br.price_check(p)
    if br.use_depth_terms(p):
        explanation=('The report gives consolidated-drained direct shear parameters. The D + L reactions are '
            'vertical and the base is level. Table 5-3 places Terzaghi in the shallow undrained case. '
            'Show it for comparison. Adopt the lower of Meyerhof and Brinch Hansen, both applicable to the '
            'drained case with depth correction, including embedment greater than one footing width.')
    else:
        explanation='Retain the lowest of the three methods because the narrower selection is unconfirmed.'
    f=basis['frost']
    marker=chr(96)*3
    lines=[marker+'json\n'+json.dumps(basis,indent=2,allow_nan=False)+'\n'+marker,
        '# Basis of foundation selection',
        '## Authority and site model',
        'Use the current permit, owner basis Rev. 3, closed clarifications, structural combinations, '
        'geotechnical report Rev. 2 and its project logs. UFC 3-220-01 Change 3 governs movement and soil safety factors. '
        'UFC 3-301-01 Change 4 governs structural provisions. Use UFC 3-220-20 (2025) for foundation mechanics. '
        'Set aside the cancelled 2005 01N and 10N manuals, the neighboring parcel (RFI-013), owner Rev. 1, '
        'the retired geotechnical addendum and the preliminary pressure in the data report. AHJ Amendment 4 '
        'and RFI-009 require site analysis. Deep systems are outside the current procurement under RFI-015. '
        'Regional soil maps are context only. Use measured borings, laboratory results and stabilized piezometers.',
        f'AHJ Amendment 3 and RFI-007 select {p.station}. The 100-year AFI for {f["afi_product_period"]} is '
        f'{f["afi_100yr_F_days"]} °F-days. The {f["superseded_product_period"]} value '
        f'{f["superseded_afi_100yr_F_days"]} is retired. Apply the permit threshold {p.trigger:g} °F-days '
        f'to the current series, giving at least {p.minD} in below finished grade. UFC 3-220-01 2-4.8.4 defers to the municipality. '
        'Require the geotechnical engineer to record this line in final documentation. '
        'Between the two logged stations interpolate the first contact to 0.1 ft, without extrapolation. '
        'Use the second thickness for that pad throughout. At a contact, check that the new stratum actually extends under the footprint.',
        '## Pressure, movement and the shear-wall resultant',
        'Use the service D + L reaction and individual rectangular plan area. Net q = P/(BL) under '
        'UFC 3-220-20 Eq. 5-3. Equal replacement weight is a net-pressure approximation. For the drained '
        'vertical combination use c′Nc sc dc + σ′v Nq sq dq + 0.5 γ′B Nγ sγ dγ. Integrate overburden to the sole and '
        'apply the measured water correction, transitioning from total to submerged weight over a width below the sole. '
        'Average the logged effective weight from D to D+B and cap it at the water-corrected value for '
        'an extension of the bearing stratum. Use level surfaces and no load inclination. For Terzaghi '
        'interpolate the continuous and square shapes. Pair Meyerhof and Brinch Hansen factors with their own shape and '
        'depth corrections. Convert each result by dividing by the occupancy factor and deducting '
        'effective surcharge (Eq. 5-14, RFI-021). '+explanation+' Take no composite bearing credit in the improved option. '
        'For final design confirm general shear applicability, actual backfill weight, load staging and construction water control.',
        f'No building-specific stricter movement limit was issued. Under 2-4.7.1 use {p.total:g} in total and '
        f'1/{p.move:g} relative movement between adjacent stations. Do not substitute tolerable bridge deformation from '
        'FHWA GEC 6 or the mat subgrade-reaction estimator. RFI-017 requires an individual-unit strategy study despite '
        'the influence-spacing rule. Flag encroaching footprints for combined details in final documents. '
        f'RFI-019 fixes the movement comparison. At z below the sole take Δσ = P/[(B+z)(L+z)] with 2V:1H spread. '
        f'Accumulate 12 Δσ H/Es at midpoints of {p.dz:g} ft layers to max(4B, {p.integration:g} ft), with Es by pad and '
        'stratum. Continue the deepest material within the integration range. Do not average the harmonic compression '
        'response over the site. This is the prescribed screening movement, with final consolidation and differential '
        'performance subject to site verification.',
        f'Use the wall 0.6D + W case for sliding with δ = 2φ′/3, base friction plus half of smooth-wall passive '
        f'resistance, no cohesion (EM 1110-2-2502 3-12). Use FS ≥ {p.slide:g} with passive credit per '
        'UFC 3-220-20 4-5.1.3. Adopt e = |M|/P for service D + L + W and e ≤ B/6 without stabilizing fill. '
        'For UPLIFT_W require FS ≥ 1.5 (Figure 5-41) from 0.6 times the sum of unfactored dead, footing weight '
        'and projected overburden. Subtract buoyancy where applicable and omit side shear.',
        '## Reinforcement and durability',
        f'For 1.2D + 1.6L screen one-way shear at d and column punching at d/2. With loads in lb and lengths in inches '
        f'use 0.75 × 2√fc b d and 0.75 × 4√fc b₀d, b₀ = 4(c+d). Take d = h − {p.cover:g} in. '
        f'Round up to a {p.step} in grid, minimum h = {p.thin} in. Design the cantilever strip at the support face '
        f'for qu a²/2 using 0.90 As fy (d − a_block/2), fy = {p.fy:,.0f} psi. The section reductions follow the '
        'worked reinforced-concrete examples in EM 1110-2-2104. Hydraulic combinations from its Table 3-1 do not '
        'replace the issued building reactions. This section screen does not replace final checks of anchorage, '
        'size effects, detailing at wall ends or overlapping foundations.',
        f'Use the larger of the owner ρ = {p.rho:g} and the thick-member ratio {p.thick:g}. '
        f'UFC 3-301-01 2-6.1 and UFC 3-220-01 2-4.7.7 require face distribution on thick members. '
        f'Above 36 in use two equal mats, bottom alone adequate for positive flexure. Use at least No. 4 at '
        f'{p.maxbar} in maximum. Match the greater upper-stratum sulfate measurement to EM 1110-2-2000 Table 2-2 '
        'and then UFGS 03 30 00 2.5.2. Take the least water limit and largest required strength across the four classes. '
        'Size sections with the lowest available complying mix. Require the specified air, cement and chloride controls.',
        '## Aggregate piers and construction',
        f'FHWA GEC 13 Vol. I 4.2.1, RFI-011 and the proposal govern. Use nₛ = {p.ns:g} for rigid footings, '
        'excluding higher vendor ratios and flexible-embankment assumptions. '
        f'Use {p.dia} in piers with at least {p.gap:g} ft clear. Fit complete circles in square or staggered layouts '
        f'with replacement ratio ≥ {p.minratio:g}. Check a whole-foot treatment from {p.minpier} to {p.maxpier} ft '
        f'below the sole. Equations 5-12 to 5-14 give qg = q nₛ/[1 + ar(nₛ − 1)] ≤ {p.maxstress:g} psf, '
        'upper movement = qg/(144 kg) in for kg in pci, plus the same layer sum below the treatment tip. '
        'Use measured kg by pad. Require the production modulus test on each improved pad, including verification '
        'at 150% of design load by the specialty contractor. Use sacrificial trials as inputs. Require separate production acceptance.',
        f'Pay one foot working room each side. Above the {p.cut:g} ft vertical allowance integrate the side-slope prism '
        f'with outward growth {p.slope:g}H:1V. Backfill excludes concrete. A cut into groundwater triggers '
        f'{p.pump:g} days/ft rounded up for the pad. Price steel at twice the gross ratio times volume times {p.steel:g} pcf. '
        'Unit prices apply only to this study.',
        '## How deployment changes the selection',
        'For each common depth, retain the least cost path to every feasible state of the current foundation '
        'and whether improvement has already been used. Consecutive movements must fit the angular window. '
        'Comparing depths with the independent-minimum lower bound saves searches. Whole-pier counts respect '
        'a finite centered lattice envelope. The search uses square isolated units and wall-length strips. '
        'No optimality claim extends to other aspect ratios, combined plans or arbitrary packing.',
        f'For each number of improved pads, take the largest local savings first. Any inversion could be swapped '
        f'without changing the number of rigs. Pay USD {p.rig:,.2f} per rig with {p.slots} pads maximum each. '
        'This enumerates the fixed deployment jumps. Separately, keep the least cost for every treated count '
        'while adding one pad at a time. Both calculations agree at each count.',
        f'Relaxing only the adjacent movement checks gives USD {floor:,.2f} on this grid. '
        f'Restoring them adds USD {p.winner.cost-floor:,.2f}. Both cases retain a shared elevation, individual '
        'settlement limits, one or more treated foundations on each improved pad, testing and whole rigs. '
        'This bound applies to the enumerated design family only.',
        '| Improved pads | Rigs | Mobilisation USD | Campus USD |\n|--:|--:|--:|--:|\n'+'\n'.join(
            f'| {len(z.pads)} | {z.rigs} | {z.fee:,.2f} | {z.cost:,.2f} |' for z in p.frontier),
        f'Lowest screened cost USD {p.winner.cost:,.2f}. Improve {", ".join(p.winner.pads) or "no pads"}. '
        f'Use {p.winner.rigs} rig(s). A smaller fleet cannot cover those assignments inside the milestone. '
        'An additional rig without a change of scope adds a full mobilisation without lowering construction cost.']
    for b in p.winner.chosen:
        pad=b.pad
        lines.append(f'- {pad.tag} • {pad.title}. UFC 3-220-01 Table 2-3, {pad.occupancy} → FS {pad.fs:g}. '
            'The owner did not identify a super-flat or extreme-movement requirement. '
            f'Upper sulfate {pad.sulfate:g}%, {"/".join(pad.classes)}. Use {pad.fc} psi, w/cm ≤ {pad.wcm:g}. '
            f'Pad kg = {pad.kg:g} pci for the improved alternative. '
            f'Use {b.d} in founding depth for {pad.tag}. '
            f'Controlling check {b.governs}, USD {b.cost:,.2f} before shared rig charges.')
    if hasattr(p,'audit'):
        lines.extend(['## Sensitivity of the selected dimensions',
            f'The stabilized water levels control bid quantities. Repeat bearing and wall stability checks '
            f'with water {p.season:g} ft higher, using the observed seasonal swing. Adopt the lesser '
            'capacity by method. Retain the bid dewatering allowance at the specified design level. '
            'Verify current water before excavation. Exclude soles within half an integration slice '
            f'({p.separation:g} ft) of a contact rather than relying on exact assignment at a boundary.',
            f'The movement reserve is an additional design choice. Perturb each computed settlement '
            f'independently by ±{p.motion:.1%}. For positive settlements u and v, the largest relative '
            f'movement is |u−v| + {p.motion:g}(u+v). Compare with the actual span divided by {p.move:g}. '
            'Both inequalities bound an interval on the preceding ordered movement list. Query the '
            'least accumulated cost in that interval for each mobilisation state. Apply the same '
            'upper error to the individual total. The schedule reports the nominal RFI calculation.',
            '| Selection | USD | Soles near contacts | High-water bearing D/C | Upper movement D/C | Adjacent D/C |\n'
            '|---|---:|---:|---:|---:|---:|\n'+'\n'.join(
                f'| {k} | {u.cost:,.2f} | {u.close:d} | {u.water:.4f} | {u.total:.4f} | {u.angular:.4f} |'
                for k,u in [('Nominal optimization',p.nominal),('Issued with reserves',p.audit)]),
            f'The additional allowance is USD {p.audit.cost-p.nominal.cost:,.2f}, '
            f'{p.audit.cost/p.nominal.cost-1:.2%} above the nominal minimum in the enumerated design set. '
            'Neither case bounds unmodelled soil variability. Confirm the contacts and soil response in the field.'])
    if challenge:lines.append('## Cost sensitivity\n\n'+challenge)
    return '\n\n'.join(lines)+'\n'


def packet(p,challenge=''):
    geo,gi,program=parameters(p)
    raw=p.rec.raw('schedule_TEMPLATE')
    title='FOUNDATION SCHEDULE'
    fields=p.rec.book('schedule_TEMPLATE')[title][0]
    records=schedule_data(geo,fields)
    table=schedule(raw,{title:records},guide=[
        'Reading the issued foundation schedule',
        f'Use the tag to join these {len(records)} foundations to the coordinated geometry.',
        'Read each dimension in the units shown in its column heading.',
        'A zero pier count denotes direct founding. Check improved tags against the improvement plan.',
        'Check the option matrix for movement and the basis for limits on interpolation.'])
    return bundle({'foundation_geometry.json':geo,'ground_improvement_plan.json':gi,
        'foundation_schedule.xlsx':table,'foundation_feasibility_matrix.md':matrix(p),
        'constraint_register.xlsx':register(p),'design_basis.md':narrative(p,program,challenge)})


def replay(raw,p):
    """Second implementation. Recover all geometry, then integrate stress and re-price the campus."""
    payload=reopen(raw)
    if len(payload)!=6:raise ValueError('incomplete issue')
    geometry=payload['foundation_geometry.json']
    plan=payload['ground_improvement_plan.json']
    register=openpyxl.load_workbook(bounded_package(payload['constraint_register.xlsx']),read_only=True)
    cited=[r for r in register['CONSTRAINT REGISTER'].values if r[0] and r[0]!='req_id']
    if not cited or len(cited)>96 or any(not r[2] for r in cited):raise ValueError('register scope')
    table=openpyxl.load_workbook(bounded_package(payload['foundation_schedule.xlsx']),read_only=True)
    rows=iter(table['FOUNDATION SCHEDULE'].values)
    canonical=schedule_data(geometry,next(rows))
    records=list(rows)
    def same(a,b):
        return math.isclose(a,b,abs_tol=1e-6) if isinstance(a,(int,float)) and isinstance(b,(int,float)) else a==b
    if len(canonical)!=len(records) or any(not same(x,y) for row,line in zip(canonical,records) for x,y in zip(row,line)):
        raise ValueError('parameter and schedule difference')
    deployments=list(plan['rig_assignments'].values())
    if any(len(group)>p.slots for group in deployments) or Counter(k for g in deployments for k in g)!=Counter(plan['pads_improved']):
        raise ValueError('rig assignment')
    total=p.rig*len(deployments)
    max_dist=0.;peak=0.;max_error=0.
    for pad in p.pads:
        row=geometry['pads'][pad.tag]
        depth=row['bearing_depth_in']
        if depth<p.minD or depth>p.deep:raise ValueError('common bearing depth')
        last=None
        footage=0
        for a in pad.units:
            entry=row['foundations'][a.tag]
            width,length,h=[entry[k] for k in ('B_in','L_in','thickness_in')]
            if any(x%p.step for x in (width,length,h,depth)):raise ValueError('dimension grid')
            b,l,d=width/12,length/12,depth/12
            if h>depth or h<p.thin:raise ValueError('constructible thickness')
            layer=int(d>=a.first)+int(d>=a.second)
            if entry['bearing_stratum']!=p.layers[layer].tag:raise ValueError('wrong contact')
            if getattr(p,'separation',0)>0 and min(abs(d-a.first),abs(d-a.second))<=p.separation:
                raise ValueError('uncertain contact')
            area=b*l
            count=entry['pier_count']
            pier_end=entry['pier_depth_ft']
            footage+=count*pier_end
            q=a.service/area
            if abs(entry['q_net_ksf']-q)>1e-5 or q>entry['q_allow_net_ksf']+1e-6:raise ValueError('service bearing')
            br.verify(p,pad,a,entry,depth)
            if a.wall and (entry['sliding_fs']<p.slide or entry['uplift_fs']<1.5 or entry['eccentricity_in']*6>width):
                raise ValueError('wall stability')
            move=0.
            if count:
                if not p.minpier<=pier_end<=p.maxpier:raise ValueError('treatment depth')
                ar=count*math.pi*p.dia**2/(4*width*length)
                stress=1000*q*p.ns/(1-ar+ar*p.ns)
                if stress>p.maxstress or ar<p.minratio or abs(entry['top_of_pier_stress_psf']-stress)>.001:
                    raise ValueError('load sharing')
                move+=stress/(144*pad.kg)
                total+=p.perft*count*pier_end+p.working*area/9
            for i in range(round(pier_end/p.dz),round(max(4*b,p.integration)/p.dz)):
                z=(i+.5)*p.dz
                layer=int(d+z>=a.first)+int(d+z>=a.second)
                move+=12*p.dz*a.service/((b+z)*(l+z)*p.layers[layer].moduli[pad.pos])
            diff=abs(entry['settlement_in']-move)
            max_error=max(max_error,diff)
            if diff>1e-7 or move>p.total+1e-8:raise ValueError('settlement discrepancy')
            radius=getattr(p,'motion',0.)
            if (1+radius)*move>p.total+1e-8:raise ValueError('insufficient movement reserve')
            peak=max(peak,move)
            if last:
                angle=abs(last[1]-move)/((a.station-last[0])*12)
                for left in (1-radius,1+radius):
                    for right in (1-radius,1+radius):
                        if abs(left*last[1]-right*move)*p.move>12*(a.station-last[0])+1.e-8:
                            raise ValueError('angular reserve')
                if angle*p.move>1+1e-9:raise ValueError('angular distortion')
                max_dist=max(max_dist,angle)
            last=(a.station,move)
            # Direct forces at each critical cut, independent of the quadratic sizing formula.
            eff=h-p.cover
            over=(width-a.support)/2
            factored=1000*a.strength
            if factored*max(0,over-eff)/width>1.5*math.sqrt(pad.fc)*length*eff+.01:
                raise ValueError('one-way shear')
            when=a.support+eff
            if not a.wall and factored*(1-when**2/width**2)>3*math.sqrt(pad.fc)*4*when*eff+.01:
                raise ValueError('two-way shear')
            area_steel=entry['reinforcement_ratio']*h/(2 if h>36 else 1)
            tension=area_steel*p.fy
            if .9*tension*(eff-tension/(1.7*pad.fc))<factored*over**2/(2*width*length)-.01:
                raise ValueError('flexure')
            # Simpson integration of the flared prism is exact for this quadratic.
            upper=max(0,d-p.cut)
            def plan_area(z):return (b+2+2*z*p.slope)*(l+2+2*z*p.slope)
            cut=((d-upper)*plan_area(0)+upper*(plan_area(0)+4*plan_area(upper/2)+plan_area(upper))/6)/27
            concrete=area*h/12
            total+=p.excav*cut+p.backfill*(cut-concrete/27)+p.mix[pad.fc]*concrete/27
            total+=p.rebar*2*p.steel*entry['reinforcement_ratio']*concrete
        total+=p.dewater*math.ceil(p.pump*max(0,depth/12-pad.gwt))
        if footage:
            total+=p.modtest
            if plan['pads'][pad.tag]['total_pier_lf']!=footage or plan['modulus_tests'][pad.tag]!=1:
                raise ValueError('pier quantities or testing')
    if abs(total-geometry['project']['campus_total_cost_usd'])>.15:raise ValueError('price difference')
    return dict(records=len(records),clauses=len(cited),price=round(total,2),peak=peak,
                peak_angle=max_dist,max_abs_error=max_error)


def sensitivity(p,case):
    from support import programme
    if case=='capacity':
        from copy import copy
        changed=copy(p)
        changed.slots=max(1,p.slots-1)
        trial,_=programme(changed,p.alts)
        label=f'Reducing rig capacity to {changed.slots} pad(s) each'
    else:
        new=p.rig*(.75 if case=='discount' else 1.5)
        trial,_=programme(p,p.alts,new)
        label=f'Repricing mobilisation at USD {new:,.2f} per rig'
    return (label+f' gives USD {trial.cost:,.2f} after reselecting sites, with {trial.rigs} rig(s) covering '
            +(', '.join(trial.pads) or 'no pads')+f'. Difference from the issued case USD {trial.cost-p.winner.cost:+,.2f}. '
            'All geometry and site-specific option costs were held fixed. This scenario uses assumed prices.')
