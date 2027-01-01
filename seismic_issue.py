"""Seismic deck handover. All schedules derive from one discrete design and its load-case matrices."""
import json
import math
import re
import textwrap
import numpy as np
from recordset import plain,numeric,number,lookup,sheets,dxf
from exports import caption,drawing,schedule,outline
from issue import bundle,reopen
import seismic


def choices(p,a):
    e=a.system
    basis=dict(sds=p.sds,sd1=p.sd1,site_class=p.site,risk_category=p.risk,sdc=p.sdc,ie=p.ie,
               R=e.R,cd=e.cd,omega0_collector=e.om,T_sec=e.T,cs=e.cs,W_kips=p.W,V_kips=p.W*e.cs,
               wall_trib_height_ft=p.trib)
    piers={k:[dict(id=s.key,start=s.a,length=s.b-s.a,kind=s.kind) for s in p.segments if s.wall==k]
           for k in p.run}
    wall={}
    for k in p.run:
        q,n=a.joints[k]
        v,c=a.anch[k]
        wall[k]=dict(joint_connector=q,connectors_per_joint=n,base_anchor=a.base[k],
                     wall_anchor=v,wall_anchor_spacing_ft=c,subdiaphragm_depth_ft=a.depth[k],
                     subdiaphragm_span_ft=a.span[k])
    conflict={'risk_category':(p.risk,'SDC-02 §2 and OBD-CDDC-B control over the schematic cover'),
              'site_class':(p.site,'SDC-02 §3 and GEO-2026-071 identify this parcel and code vintage'),
              'spectrum':(p.hazard.name,'SDC-02 §3 selects this risk and site pair under ASCE 7-22'),
              'diaphragm_method':('12.10.1 and 12.10.2','SDC-02 §5 specifies the bare deck route'),
              'idealization':('envelope','PR-07 resolution and SDC-02 §10 require all three force fields'),
              'phase_2':(sum(w for _,x,y,w,i in p.mech if i==2),'M-601 reserves this weight in kips for the future cases only'),
              'fastened_limit':(p.fasten,'ERC-07 temporary condition and ERL-2026-08 dated field log')}
    for k,r in p.logs.items():
        if r.note.lower()!='as detailed':
            conflict[k]=(f'{r.wall} at {r.a:g}..{r.b:g} ft, {r.b-r.a:g} ft clear',
                         'RFI-041 accepts ERL-2026-08 over set-out. A-101 note 6 and scan report §4 concur.'
                         +(' Recast per PCS-014 Rev B.' if r.raised else ''))
    report=dict(wpx_kips=dict(zip('XY',p.wpx)),fpx_kips=dict(zip('XY',p.wpx*e.cf)),
                wpx_plf=dict(zip('XY',1000*p.wpx*e.cf/p.span)),
                ka=dict(zip('XY',p.ka)),wall_force_kips={k:dict(zip(p.run,col)) for k,col in zip(p.cases,a.wall.T)},
                diaphragm_unit_shear_plf={case:{'max':max(v),**dict(zip(p.zones,v))} for case,v in zip(p.cases,a.zone.T)},
                parapet_transfer_plf={k:p.parapet for k in p.run},wall_anchor_force_plf=a.fp,
                ax=dict(zip(p.cases,a.ax)),governing_family=a.governing,
                installed_cost_usd=round(a.cost,2),idealization='envelope')
    out=dict(sfrs=e.name,design_format='LRFD',diaphragm_method='ASCE 7-22 §§12.10.1 and 12.10.2',
             seismic_basis=basis,as_built_piers=piers,deck_zones=dict(zip(p.zones,a.pat)),
             collector_lines=dict(zip(p.lines,a.sections)),wall_lines=wall,
             erection_bracing={'brace_capacity_kip':p.brace,'brace_spacing_ft':p.brace_gap},
             conflicts_resolved={k:dict(resolved_value=v,basis=t) for k,(v,t) in conflict.items()},reported=report)
    for k in [None,'seismic_basis','reported','collector_lines','deck_zones','wall_lines']:
        if set(p.template[k] if k else p.template)!=set(out[k] if k else out):raise ValueError('record shape')
    return out


def tables(p,a):
    sys=a.system
    rows={}
    rows['WEIGHTS']=[('Roof dead load',f'{p.roof.area:g} net ft² × {p.psf:g} psf',p.roofweight)]
    rows['WEIGHTS']+=[(k,f'M-601 Phase {phase} at ({x:g}, {y:g}) ft',mass) for k,x,y,mass,phase in p.mech if phase==1]
    rows['WEIGHTS']+=[('Wall '+k,f'{p.panel:g} psf × {L:g} ft × {p.trib:.6f} ft',p.w_mass[k]) for k,L in p.run.items()]
    rows['WEIGHTS']+=[('W','Base, single storey',p.W),
                      ('Future increment','Reserved plant, only in future mass cases',sum(w for _,x,y,w,j in p.mech if j==2))]
    rows['BASE_SHEAR']=[('Risk category',p.risk,'SDC-02 §2'),('Site class',p.site,'GEO-2026-071'),
                       ('SDS',p.sds,p.hazard.name),('SD1',p.sd1,p.hazard.name),('SDC',p.sdc,'ASCE 7-22 §11.6'),
                       ('Ie',p.ie,'SDC-02 §2'),('R',sys.R,'UFC 3-301-01 T3-1'),('Cd',sys.cd,'UFC 3-301-01 T3-1'),
                       ('Omega0',sys.om,'SDC-02 §4 flexible reduction'),('Ta (s)',sys.T,'ASCE 7-22 T12.8-2'),
                       ('Cs',sys.cs,'ASCE 7-22 §12.8.1.1'),('V (kip)',sys.cs*p.W,'Cs W'),
                       ('Cvx',1.,'Single roof level'),('Fx (kip)',sys.cs*p.W,'ASCE 7-22 §12.8.3')]
    rows['DIAPHRAGM_FORCES']=[(d,w,sys.cf,w*sys.cf,L,1000*w*sys.cf/L,'LRFD. Base mass, including normal walls only.')
                              for d,w,L in zip('XY',p.wpx,p.span)]
    rows['WALL_FORCES']=[(case,'XY'[cfg[0]],*q,ax) for (case,cfg),q,ax in zip(p.cases.items(),a.wall.T,a.ax)]
    rows['PARAPET_ANCHORAGE']=[]
    for k in p.run:
        code,d=a.anch[k]
        rows['PARAPET_ANCHORAGE'].append((k,a.ka[k],a.fp[k],p.parapet,code,d,
                                          1.4*a.fp[k]*d/1000,p.phic*p.wall[code]))
    rows['CHORD_FORCES']=[(k,s,m*f,'Yes' if f>1 else 'No',c)
                          for k,s,m,f,c in zip(p.lines,a.sections,a.axial.max(1),a.axial_amp,a.capacity)]
    return rows


def register(rec,p,a):
    rows=[]
    sys=a.system
    allw=', '.join(p.run)
    for doc,items in [
      ('T-2026-118',[('Transmittal','Document status','Use issued discipline records and exclude the archive')]),
      ('OBD-CDDC-B',[('§1.4','Emergency occupancy category',p.risk),
                     ('§2.2','Current roof plant (kip)',p.equipment),
                     ('§2.2','Future loading without strengthening (kip)',sum(w for _,x,y,w,phase in p.mech if phase==2)),
                     ('§3.1','Panel stability','EOR movement limit applies'),
                     ('§5.6','Delegated scope','Lateral path subject to capital ceiling')]),
      ('RFI-041',[('Response','Panel disposition','Retain erected positions and revise analytical pier lengths')]),
      ('29 CFR 1926.704',[('§1926.704(a)','Precast restraint','Maintain support through permanent connection')]),
      ('SDC-02',[
       ('§1','Local basis','2024 IBC, ASCE/SEI 7-22, ACI 318-19 and AISI S310'),
       ('§1','Local adoption','ARM 24.301.131'),('§1','Concrete design','ACI 318-19'),
       ('§1','Diaphragm design standard','AISI S310'),('§1','Building code','2024 IBC'),
       ('§1','Structural actions','ASCE/SEI 7-22'),
       ('§2','Risk category',p.risk),('§2','Importance',p.ie),('§3','Site class',p.site),
       ('§3','Mapped hazard vintage','ASCE 7-22'),('§3','Governing seismic category',p.sdc),
       ('§4','Permitted bearing wall system',sys.name),('§4','Flexible collector factor',sys.om),
       ('§4','System extent','Precast perimeter only'),('§4','Overstrength reduction',.5),
       ('§4','Steel deck classification','Flexible'),
       ('§5','Traditional diaphragm method','12.10.1 and 12.10.2'),
       ('§5','Collector connections',f'{sys.om:g} times analysis demand'),
       ('§5','Continuous chords','All perimeter and opening edges'),
       ('§5','Drag continuity','Bridge wall openings of at least 12 ft'),
       ('§6','Panel anchorage','Include parapet and flexible diaphragm amplification'),
       ('§6','Anchor span reference','UFC 3-301-01 Figure 3-1'),
       ('§6','Cantilever contribution (plf)',p.parapet),
       ('§6','Continuous ties','Every subdiaphragm'),('§7','Storey drift limit (in)',a.story),
       ('§7','Permissible amplified movement (in)',p.travel),('§8','Accidental eccentricity',p.ecc),
       ('§8','Required cases',', '.join(p.cases)),('§8','Orthogonal combination','100/30 when marked'),
       ('§8','Future equipment','Include second phase in future cases'),
       ('§9','Design format','LRFD'),('§10','Force distributions','Envelope'),
       ('§11','Cost limit (USD)',p.cap)]),
      ('ASCE 7-22',[
       ('Table 1.5-2','Seismic importance',p.ie),('§11.5.1','Risk',p.risk),
       ('Table 11.6-1','SDS comparison',p.sds),('Table 11.6-2','SD1 comparison',p.sd1),
       ('§11.6','Design category',p.sdc),('Table 12.2-1','Bearing wall category',sys.name),
       ('Table 12.2-1','Response modification',sys.R),('Table 12.2-1','Deflection amplification',sys.cd),
       ('Table 12.2-1 footnote b','Collector overstrength',sys.om),
       ('§12.3.1.1','Flexibility classification','Untopped steel on concrete walls'),
       ('§12.5','Orthogonal effects','100 percent plus 30 percent where listed'),
       ('§12.7.2','Effective seismic weight (kip)',p.W),('§12.8.1','Base shear (kip)',sys.cs*p.W),
       ('§12.8.1.1','Seismic coefficient',sys.cs),('Table 12.8-2','Approximate period (s)',sys.T),
       ('§12.8.3','Single roof Cvx',1.),('§12.8.4.2','Accidental eccentricity',p.ecc),
       ('§12.8.4.3','Amplification bound',3.),('§12.8.6','Displacement multiplier',sys.cd/p.ie),
       ('§12.10.1','Diaphragm coefficient',sys.cf),('§12.10.1.1','Minimum coefficient',.2*p.sds*p.ie),
       ('§12.10.1.1','Upper coefficient',.4*p.sds*p.ie),('§12.10.2','Amplified collectors',sys.om),
       ('§12.11.2.1','Panel anchor force (plf)',max(a.fp.values())),
       ('§12.11.2.1','Flexible amplification',max(a.ka.values())),
       ('§12.11.2.2.1','Subdiaphragm maximum L/d',2.5),('§12.11.2.2.1','Ties','Continuous across roof'),
       ('§12.11.2.2.2','Steel anchorage component multiplier',1.4),
       ('Table 12.12-1','All other structures',.015),('§12.12.2','Deflection','Limited by attached panels')]),
      ('UFC 3-301-01',[('Table 3-1','Structural height limit (ft)',sys.limit),
                       ('Table 3-1','Bearing-wall R',sys.R),('Table 3-1','Cd',sys.cd),
                       ('Table 3-1 note b','Reduced Omega0',sys.om),('Figure 3-1','Lf','Parallel to anchored wall')]),
      ('DAP-2',[('§3','Panel flexure','0.50 Ig'),('§3','Concrete strength (psi)',p.fc),
                ('§3','Panel shear area','5/6 gross'),('§3','Tie lever','0.8 times panel width'),
                ('§3','Louver stiffness','Solid height ratio'),('§3','Joint model','Relative vertical edge displacement'),
                ('§4','Grid size (ft)',p.step),('§4','Smeared rigidity (kip/in)',p.ea),
                ('§4','Quadrature','2 by 2 Gauss'),('§4','Steel modulus (ksi)',p.steel),
                ('§4','Openings','Remove by centroid'),('§5','Mass','Net roof, actual plant and transverse walls'),
                ('§5','Accidental torque','Mass proportional at centre of mass'),('§6.1','Zone flow','Peak absolute section mean'),
                ('§6.2','Deflection','Semi-rigid only'),('§6.3','Forces','Flexible, rigid, semi-rigid envelope'),
                ('§6.4','Companion case','Same sign, phase and stage'),('Appendix A','VP-1',f'{len(p.check)} quantities checked')]),
      ('A-101',[('Note 1','Plan (ft)',f'{p.width:g} by {p.depth:g}'),('Note 2','Deck elevation (ft)',p.h),
                ('Note 2','Parapet elevation (ft)',p.top),('Note 3','Roof dead load (psf)',p.psf),
                ('Note 4','Phase 1 equipment (kip)',p.equipment),('Note 5','Precast face weight (psf)',p.panel),
                ('Note 6','Opening control','As built')]),
      ('S-201',[('Note 1','Deck','Bare B deck on open web joists'),('Note 1','Deck span (ft)',6),
                ('Note 3','Available lines',', '.join(p.lines)),('Note 4','Wall seats','Continuous ties at each subdiaphragm'),
                ('Note 5','Lateral system','Perimeter only'),('Roof plan','Net area (ft²)',p.roof.area)]),
      ('PC-101',[('Note 1','Panel thickness (in)',p.t),('Note 2','Lateral support','At roof only'),
                 ('Note 5','Erected positions','ERL-2026-08')]),
      ('PR-07',[('Resolution','Reviewer closure','As-built semi-rigid deflections and three-model envelope')]),
      ('FEMA P-2192-V1',[('§7.6.1 Step 1','Equivalent wall height (ft)',p.trib)]),
      ('GEO-2026-071',[('§4','Measured site class',p.site)]),
      (p.hazard.name,[('response.data.sds','SDS',p.sds),('response.data.sd1','SD1',p.sd1),
                      ('response.data.sdc','SDC',p.sdc)]),
      ('M-601',[('RTU SCHEDULE','Operating weight (kip)',p.equipment),
                ('RTU SCHEDULE','Reserved increment (kip)',sum(w for _,x,y,w,k in p.mech if k==2))]),
      ('PCS-014',[('PANEL CASTING','Shop quantity',sum(p.npanel.values()))]),
      ('BDS-2026-DT',[('Table 4','Resistance factor',p.phi),('Table 4','Minimum spans',3),
                      ('Table 4','Assembly','Mechanically fastened bare type B'),('Table 4','Steel gauge',20),
                      ('Table 4','Sheet cover (in)',36),('Table 4','Span (ft)',6),
                      ('Table 4','Membrane Gt',"Published G' in kip/in")]),
      ('RPC-CAT-2026',[('§2','Connectors per coupled joint','1 to 4'),('§2','Joint shear resistance factor',p.phic),
                       ('§5','Base assembly','One per erected panel'),('§7','Anchor spacings (ft)',str(p.wa_spacing)),
                       ('§7','Tie and wall anchor resistance factor',p.phic)]),
      ('ERC-07',[('§2','Brace minimum (kip)',p.brace),('§2','Brace spacing maximum (ft)',p.brace_gap),
                 ('§2','Temporary restraint','Rakers to cast-in-place deadmen'),
                 ('§3','Construction duration','Under one year'),
                 ('§3','Unchanged effects','Retain R, Ie and accidental torsion'),
                 ('§2','Brace removal','After fastening the bay'),('§3','Construction load factor',p.reduce),
                 ('§4','Fastened eastern limit X (ft)',p.fasten)]),
      ('PROC-114',[('RATES','Capital cap (USD)',p.cap),('RATES','Scope','Six lateral cost groups including detailing'),
                   ('RATES','Attachment pricing','Net zone areas'),('RATES','Steel pricing','Whole line lengths'),
                   ('RATES','Joint pricing','Internal joints times connector count'),
                   ('RATES','Base tie and detailing quantities',sum(p.npanel.values())),
                   ('RATES','Anchorage count','Length divided by pitch')])]:
        for clause,measure,value in items:
            rows.append((measure,doc,clause,value,'diaphragm, '+allw,'hard'))
    if getattr(p,'survey',None):
        fit=p.survey
        rows.extend([
            ('Survey coordinates','CDDC-SV-2026-041','§2','Scanner frame, feet',allw,'hard'),
            ('Registration targets','CDDC-SV-2026-041','§3',fit.n,allw,'hard'),
            ('Sphere diameter (in)','CDDC-SV-2026-041','§3',24*fit.radius,allw,'hard'),
            ('Frame','CDDC-SV-2026-041','§3','East, north, up at slab inside corner',allw,'hard'),
            ('Erected dimensions','CDDC-SV-2026-041','§4','Reconcile scan, erection log and closed RFI',allw,'hard'),
            ('Control threshold',rec.one('^CP_control').name,'note',f'intensity > {fit.threshold:g}',allw,'hard')])
    for k,x,y,load,phase in p.mech:
        rows.append((f'{k} phase {phase} operating load (kip)','M-601','RTU SCHEDULE '+k,
                     load,f'diaphragm at ({x:g}, {y:g}) ft','hard'))
    for name,(axis,sign,mass,orth,stage) in p.cases.items():
        rows.append(('Analysis '+name,'SDC-02','§8 '+name,
                     f'{"XY"[axis]} {sign:+d}, {mass}, {stage}, '+('100/30' if orth else 'unidirectional'),
                     'diaphragm, '+allw,'hard'))
    for mark,(sn,g) in p.stock.items():
        if mark in a.pat:
            bound=', '.join(k for k,v in zip(p.zones,a.pat) if mark==v)
            rows.extend([(mark+' '+s,'BDS-2026-DT','Table 4',v,bound,'hard') for s,v in [('Sn (plf)',sn),("G' (kip/in)",g)]])
    for mark,v in p.logs.items():
        rows.append((mark+' as built (ft)','ERL-2026-08',mark,f'{v.a:g} to {v.b:g}',v.wall,'hard'))
        if v.note.lower()!='as detailed':
            rows.append((mark+' width (ft)','RFI-041','Response',v.b-v.a,v.wall,'hard'))
    for k,v in p.run.items():
        mark=a.base[k]
        rows.append((mark+' nominal (kip)','RPC-CAT-2026','§5',p.base[mark],k,'hard'))
        mark,spacing=a.anch[k]
        rows.append((mark+' nominal (kip)','RPC-CAT-2026','§7',p.wall[mark],k,'hard'))
        mark,num=a.joints[k]
        if num:rows.append((mark+' nominal (kip)','RPC-CAT-2026','§2',p.jc[mark][0],k,'hard'))
    for key in sorted({r[2] for r in a.costrows}):
        rows.append((key+' installed unit cost (USD)','PROC-114','RATES',p.rates[key],
                     ', '.join(r[1] for r in a.costrows if r[2]==key),'soft'))
    import document_status
    return document_status.bind(rows,p.issued,external=('ASCE 7-22',))



def load_path(p,a):
    rows=['### Position and section checks','',
        'Use the actual equipment coordinates from M-601. Integrate roof and wall weights '
        'against the shape functions. Integrate the physical net roof even where the stepped '
        'stiffness boundary differs. Use bilinear interpolation for points on active cells. At an '
        'offset opening edge, extend the adjacent element field by at most half a cell to the '
        'physical boundary. Signed terms transfer the short lever arm as a force couple. Confirm '
        'edge framing and unit support in detailing. Check the '
        'centre against the roof polygon, line midpoints and equipment schedule. For a unit couple '
        'integrate the moment arms too. Check zero resultant and unit moment about this centre.',
        '',
        '|Stage|Load axis|Weight (kip)|Centre X (ft)|Centre Y (ft)|Units between nodes|Peak beam moment (kip-ft)|At station (ft)|',
        '|---|---|---:|---:|---:|---:|---:|---:|']
    for g in p.states:
        factor=a.system.cf*(p.reduce if g.erect else 1.)
        for i,(axis,phase) in enumerate(g.keys):
            field=g.inertial[i]
            b=g.beam_sections[2*i]
            j=int(np.argmax(b.peak))
            rows.append(f'|{phase}|{"XY"[axis]}|{b.total:.3f}|{field.centre[0]:.4f}|{field.centre[1]:.4f}|'
                        f'{field.off_grid}|{factor*b.peak[j]:.2f}|{b.where[j]:.3f}|')
    rows+=['','Stations run south to north for X load and west to east for Y load. These are '
           'absolute flexible moments before orthogonal combinations. Integrate each strip to the '
           'actual point loads and test both faces at each jump. Between loads, test any zero of '
           'the shear as well. A second calculation with beam nodal equivalents checks reactions and '
           'moments at grid lines and changes of net width. Compare membrane end resultants with '
           'the beam. Interior peaks require the continuous calculation.']
    if all(set(g.beam_sections)==set(g.beam_proofs) for g in p.states):
        rows+=['','For each row, also bound the quadratic bending diagram on every loaded interval '
               'using rational Bernstein coefficients. The bound was attained at a checked section. '
               'This calculation agreed on both reactions, peak shear and peak moment using the '
               'same geometry and unfactored loads. Apply the design coefficient only after that check.']
    return '\n'.join(rows)


def basis(p,a,review=''):
    r=choices(p,a)
    sys=a.system
    connected=sum(n>0 for _,n in a.joints.values())
    info=['# Building B | Seismic diaphragm and shear wall design basis','',
          'Design format: LRFD. Delegated calculation for review. Do not release for construction.',
          '', '## 1. Seismic basis','',
          f'SDC-02 §§1–3 set Risk {p.risk}, Ie = {p.ie:g} and Site {p.site}. The paired USGS record gives '
          f'SDS = {p.sds:g}g and SD1 = {p.sd1:g}g. The more restrictive ASCE 7-22 §11.6 table gives {p.sdc}. '
          f'Ta = 0.02 h^0.75 = {sys.T:.4f} s. With Cs = {sys.cs:.6g}, W = {p.W:.3f} kip, '
          f'V = Fx = {p.W*sys.cs:.3f} kip at the single roof (§12.8).',
          '', '## 2. Seismic force-resisting system','',
          f'{sys.name.replace("_"," ").title()} bearing walls, R = {sys.R:g}, Omega0 = {sys.om:g}, Cd = {sys.cd:g}. '
          f'UFC 3-301-01 Table 3-1 group A permits {sys.limit} ft in {p.sdc}. '
          f'Diaphragm height {p.h:g} ft. No warehouse exception. Note b and SDC-02 §4 permit the 0.5 '
          'reduction in overstrength for the bare deck. All collector runs include that reduced amplification. '
          f'Coupled lines: {connected}. JC0 denotes independent cantilevers with common roof translation, '
          'no joint shear transfer or stiffness credit. Confirm intermediate detailing at each precast base '
          'and any panel connection under ACI 318-19 §18. No special-wall qualification is assumed.',
          '', '## 3. As-built geometry','']
    for k,item in r['conflicts_resolved'].items():
        info.append(f'- **{k}** = {item["resolved_value"]}. {item["basis"]}')
    info+=['','### Independent survey check','']+seismic.survey.evidence(p)
    info+=['', 'Erected pier lengths govern lateral stiffness. The shop ledger still controls the number of paid '
           'base and detailing assemblies. Do not insert extra width at changed openings to close the two records.',
           '', '|Line|Analytical panels|Shop count|Coupling|Largest tie demand (kip)|Largest joint demand (kip)|',
           '|---|---:|---:|---|---:|---:|']
    for k in p.run:
        mask=[i for i,s in enumerate(p.segments) if s.wall==k]
        info.append(f'|{k}|{sum(len(p.segments[i].panels) for i in mask)}|{p.npanel[k]}|'
                    f'{a.joints[k][0]} × {a.joints[k][1]}|{max(a.panel[mask]):.3f}|{max(a.joint[mask]):.3f}|')
    erection=p.states[1]
    key=next(i for i,v in enumerate(erection.columns) if v[0]==1)
    span=erection.beam_sections[key]
    scale=a.system.cf*p.reduce
    arms=erection.m.pts[:,0]
    check=math.fsum(float(x*w) for x,w in zip(arms,erection.mass[:,key//2]))
    if abs(span.moments[0]+check)>1.e-6 or span.moments[-1]!=0 or span.reactions[1]!=0:
        raise ValueError('erection cantilever equilibrium')
    info+=['', '## 4. Analysis','',
           f'DAP-2 §3. Joint deformation includes the rotations at both panel edges. Condense vertical and angular '
           f'degrees of freedom onto one translation. Scale flexure and shear by the net height fraction at louvers. '
           f'Partition segments into {p.mod:g} ft nominal panels with a cut final panel. The maximum difference over '
           f'{len(p.check)} VP-1 checks was {max(c[-1] for c in p.check):.3f} units of the last printed decimal.',
           '',f'DAP-2 §§4–6 and PR-07. Use {p.step:g} ft Q4 cells with four Gauss points and centroid cut-outs. '
           'Bars snap to the nearest grid line. Integrate the segment springs '
           'against the linear edge weights. Split rigid motions from distortion for the 10^7 stiffness case. '
           'The flexible beam uses actual point and distributed inertia and the net depth at both faces of each cut. '
           f'ERC-07 §§2–4 ends the temporary roof at X = {p.fasten:g} ft. Use {p.reduce:g} of the permanent '
           f'coefficient. The unsupported side is free in the model. Retain {p.brace:g} kip rakers at no more than '
           f'{p.brace_gap:g} ft to deadmen until that bay is fastened and permanent connections are complete '
           '(29 CFR 1926.704(a)). Check deadmen and release individually.',
           '', 'Erection, transverse load on the flexible roof. The fastened footprint cantilevers east from '
           'the west line in this idealisation. The east tip carries zero reaction and zero end moment. '
           f'The west reaction is {span.reactions[0]*scale:.3f} kip. A separate sum of force times '
           f'distance from the west line gives a hogging root moment of {check*scale:,.2f} kip-ft '
           f'in magnitude, against {abs(span.moments[0])*scale:,.2f} from the integrated shears. '
           'Confirm that the temporary west connection and returns can develop that restraint. '
           'The beam assumption alone cannot establish rotational fixity.',
           '', f'Maximum absolute equilibrium residual {a.error:.2e} kip before taking absolute envelopes. '
           'Each model balances independently. Maxima across cases or models are not simultaneous loads.',
           '',load_path(p,a),'',seismic.limit_note(p,a),'', '## 5. Diaphragm and wall forces','',
           f'SDC-02 §5 selects ASCE 7-22 §§12.10.1 and 12.10.2. Clip Cs to [0.2,0.4] SDS Ie. '
           f'The resulting roof coefficient is {sys.cf:.6g}. Transverse walls contribute to the roof load. '
           'Parallel walls carry their own inertia. WALL_FORCES lists roof reactions. For panel checks add the '
           'local direct inertia over the solid run. Amplify accidental torsion from rigid end translations before '
           'enveloping. Combine the same-sign orthogonal case at 30% only on the designated rows.',
           '', '|Case|Peak mean (plf)|Panel travel (in)|South (kip)|North (kip)|West (kip)|East (kip)|',
           '|---|---:|---:|---:|---:|---:|---:|']
    for j,k in enumerate(p.cases):
        info.append(f'|{k}|{max(a.zone[:,j]):.2f}|{max(a.travel[:,j]):.3f}|'+
                    ''.join(f'{v:.2f}|' for v in (a.wall+a.direct)[:,j]))
    info+=['','The four columns above add direct inertia for the resisting segments to the reaction envelope.',
           '', '|Zone|Pattern|Case|Unit shear (plf)|Resistance (plf)|Use|',
           '|---|---|---|---:|---:|---:|']
    for k,mark,forces,r0 in zip(p.zones,a.pat,a.zone,a.stress):
        info.append(f'|{k}|{mark}|{list(p.cases)[np.argmax(forces)]}|{max(forces):.1f}|'
                    f'{p.phi*p.stock[mark][0]:.1f}|{r0:.3f}|')
    info+=['', 'Section values are maxima of absolute means, taken by row and column within each zone. '
           'Provide chords around each opening, continuous edge chords and drag runs with force-rated splices. '
           'Carry amplified drag demand through the attachments. Assume laterally restrained steel angles at '
           '36 ksi and wide flanges at 50 ksi. Gross yielding uses 0.9 Fy Ag. Verify mill grade, effective area, '
           'compression stability, net-section rupture, eccentricity, steel fastenings and brace geometry before release.',
           '', '## 6. Wall anchorage and the parapet cantilever','',
           f'For a vertical strip, sum moment about grade. Equivalent height = {p.top:g}²/(2 × {p.h:g}) = '
           f'{p.trib:.5f} ft, of which the cantilever delivers {p.parapet:.3f} plf of weight. '
           'To ASCE 7-22 §12.11.2.1 use max(0.4 SDS, 0.2) ka Ie Wp, ka = min(2, 1 + Lf/100) '
           'with Lf parallel to the wall in ft. Check steel at 1.4 times this load. Supply continuous ties across '
           'the roof at each subdiaphragm boundary. Use blocking and transfer around penetrations. Confirm joist '
           'seats on the parallel faces and develop tie forces across all interruptions.',
           '', '## 7. Governing constraint per wall line','',
           '|Wall|Controlling check|Ratio|Tie-down|Anchor / pitch (ft)|Subdiaphragm L × d (ft)|',
           '|---|---|---:|---|---|---|']
    for k in p.run:
        info.append(f'|{k}|{a.governing[k].replace("_"," ")}|{a.ratio[k]:.4f}|{a.base[k]}|'
                    f'{a.anch[k][0]} / {a.anch[k][1]}|{a.span[k]} × {a.depth[k]}|')
    info+=['', f'SDC-02 §7 permits {p.travel:g} in at attached elements. Peak amplified displacement '
           f'{a.travel.max():.4f} in. Drift limit {a.story:.3f} in. Wall supports use semi-rigid response. '
           'The unconnected eastern edge in erection is excluded from wall drift. Tie-down demand adds the '
           'absolute coupling axial action to the panel base couple over 0.8 times its width.',
           '', '## 8. Cost','',
           '|PROC-114 scope|Installed USD|','|---|---:|']
    for fam in dict.fromkeys(r0[0] for r0 in a.costrows):
        info.append(f'|{fam}|{sum(s[-1] for s in a.costrows if s[0]==fam):,.2f}|')
    info+=['',f'Installed USD {a.cost:,.2f} against USD {p.cap:,.2f}. Balance USD {p.cap-a.cost:,.2f}. '
           f'{a.feasible} of {a.n} discrete trials passed the implemented checks. '
           'The selection reserves 5% for tie sizing where available. This search gives no certificate of optimality.',
           '', '## 9. Alternatives rejected','']
    for k,data in a.alternatives.items():
        if len(data)==2:info.append(f'- {k}: {data[0]}. Scope floor excluding ties, drag and coupling USD {data[1]:,.2f}.')
        else:info.append(f'- Uniform {k}: USD {data[0]:,.2f}. Deck use {data[1]:.3f}. Travel {data[2]:.3f} in. '
                         f'Peak check ratio {data[3]:.3f}.')
    if a.peak>1:info+=['','**Hold.** Ratios above unity require redesign: '+', '.join(k for k,v in a.ratio.items() if v>1)]
    if review:info+=['','### Clarification requested','',review]
    return '\n'.join(info)+'\n'


def view_dimensions(p):
    pitch=p.width+216
    spacing=min(6.4,(p.depth+2-51)/max(len(p.lines)-1,1))
    if spacing<3.6:raise ValueError('steel schedule needs another column')
    return pitch,spacing


def plan(rec,p,a):
    import shapely
    d=dxf(rec.raw('diaphragm_plan'))
    d.units=2
    m=d.modelspace()
    pitch,spacing=view_dimensions(p)
    for e in list(m):m.delete_entity(e)
    for k,color in [('GRID',8),('CHORD',2),('COLLECTOR',1),('WALL_FORCE',3),('DIAPHRAGM_SHEAR',4),
                    ('DECK_ZONE',5),('TITLE',7),('OPENING',9),('NOTE',7)]:
        d.layers.get(k).color=color
    for axis in (0,1):
        offset=axis*pitch
        def label(layer,t,x,y,h=2.1,centre=True):caption(m,layer,t,x+offset,y,h,centre)
        def line(layer,x,y):m.add_line(np.array(x)+[offset,0],np.array(y)+[offset,0],dxfattribs={'layer':layer})
        def rect(layer,x,y,u,v):outline(m,layer,offset+x,y,offset+u,v)
        w,h=p.width,p.depth
        rect('TITLE',-34,-39,w+158,h+48)
        label('TITLE',('01   E-W   /   +X','02   N-S   /   +Y')[axis]+'     SEISMIC ROOF   |   BUILDING B',-24,h+35,4,False)
        label('TITLE','REV A    |    LRFD    |    FT, KIP, PLF    |    CALCULATION ISSUE',w+21,h+36,2,False)
        label('DIAPHRAGM_SHEAR',f'w_px = {1000*p.wpx[axis]*a.system.cf/p.span[axis]:.2f} plf'
              f'    /    F_px = {p.wpx[axis]*a.system.cf:.2f} kip    /    BASE',0,h+23,2.7,False)
        cols=np.array([v[0]==axis for v in p.cases.values()])
        # A labelled alternative effect for each loading direction.
        total=(a.wall+a.direct)[:,cols].max(1)
        for t in np.arange(10.,p.span[axis],20.):
            start=(-23,t) if axis==0 else (t,-23)
            end=(-6,t) if axis==0 else (t,-6)
            line('DIAPHRAGM_SHEAR',start,end)
            for s in (-1,1):
                line('DIAPHRAGM_SHEAR',end,np.asarray(end)+(((-3,s) if axis==0 else (s,-3))))
        rect('GRID',0,0,w,h)
        for polygon in p.openings:
            rect('OPENING',*polygon.bounds)
            label('OPENING','VOID',*polygon.centroid.coords[0],1.7)
        for i,(name,zone) in enumerate(p.zones.items()):
            for poly in shapely.get_parts(zone):
                if not hasattr(poly,'exterior'):continue
                points=np.asarray(poly.exterior.coords)[:,:2]+[offset,0]
                m.add_lwpolyline(points,close=True,dxfattribs={'layer':'DECK_ZONE'})
            centre=shapely.maximum_inscribed_circle(zone,tolerance=.3).coords[0]
            x,y=centre
            label('DECK_ZONE',name+'   /   '+a.pat[i],x,y+2,2.5)
            label('DIAPHRAGM_SHEAR',f'{max(a.zone[i,cols]):.1f} plf',x,y-2,2.0)
        x=w+31
        label('NOTE','STEEL   /   DESIGN AXIAL  (KIP)',x,h+12,2.6,False)
        for i,(name,member) in enumerate(p.lines.items()):
            layer='COLLECTOR' if name.startswith('DR-') else 'CHORD'
            shift=np.zeros(2)
            if name.startswith('DR-'):shift[1-member.axis]=2.4 if member.cross>0 else -2.4
            line(layer,np.asarray(member.start)+shift,np.asarray(member.end)+shift)
            force=a.axial_amp[i]*max(a.axial[i,cols])
            label(layer,f'{name}   /   {a.sections[i]}   /   {force:.2f} kip',x,h+2-spacing*i,2.25,False)
            c=np.asarray(member.midpoint())+shift
            if name.startswith('DR-') or name.startswith('OP-'):
                c[1-member.axis]+=3.8 if not member.axis else 6
                label(layer,name,*c,1.5)
        for i,k in enumerate(p.run):
            label('WALL_FORCE',f'{k}   Fx = {total[i]:.2f} kip    /    ROOF {max(a.wall[i,cols]):.2f}',
                  x,43-7*i,2.0,False)
            u,v=[(w/2,-13),(w/2,h+12),(-20,h/2),(w+15,h/2)][i]
            label('WALL_FORCE',k+'   '+f'{total[i]:.1f} k',u,v,2.1)
        label('NOTE','NORTH UP     |     UNIT SHEAR AND MEMBER FORCES ENVELOPE THE LISTED CASES FOR THIS AXIS.',0,-32,2.1,False)
        label('NOTE','DR INCLUDES OMEGA.  Fx INCLUDES DIRECT INERTIA.',x,-5,1.87,False)
        label('NOTE','ERECTION  /  HOLD BRACES UNTIL BAY FASTENING.',x,-14,1.87,False)
    return drawing(d)


def issue(rec,p,a,review=''):
    return bundle({'design_basis.md':basis(p,a,review),'design_record.json':choices(p,a),
                   'diaphragm_plan.dxf':plan(rec,p,a),
                   'constraint_register.xlsx':schedule(rec.raw('constraint_register'),
                        {'CONSTRAINT REGISTER':register(rec,p,a)}),
                   'seismic_calculations.xlsx':schedule(rec.raw('seismic_calculations'),tables(p,a))})


def replay(archive,p):
    pack=reopen(archive)
    if len(pack)!=5:raise ValueError('package')
    design=pack['design_record.json']
    bars=[design['collector_lines'][k] for k in p.lines]
    pat=[design['deck_zones'][k] for k in p.zones]
    joints={k:(r['joint_connector'],r['connectors_per_joint']) for k,r in design['wall_lines'].items()}
    z=seismic.evaluate(p,p.systems[design['sfrs']],pat,bars,joints)
    if choices(p,z)!=design:raise ValueError('decision replay')
    if seismic.limit_note(p,z) not in pack['design_basis.md'].decode('utf-8-sig'):
        raise ValueError('signed reaction comparison')
    if load_path(p,z) not in pack['design_basis.md'].decode('utf-8-sig'):
        raise ValueError('equipment and beam evidence')
    data=sheets(pack['seismic_calculations.xlsx'])
    for k,expected in tables(p,z).items():
        if len(data[k])!=len(expected)+1:raise ValueError('schedule length')
        for actual,row in zip(data[k][1:],expected):
            for x,y in zip(actual,row,strict=True):
                if x!=y and (isinstance(y,str) or not math.isclose(x,y,abs_tol=1.e-6)):
                    raise ValueError(f'export mismatch {k} {x} {y}')
    import plan_audit
    model=dxf(pack['diaphragm_plan.dxf'])
    z.check_labels=plan_audit.seismic(model,p,z,*view_dimensions(p))
    return z
