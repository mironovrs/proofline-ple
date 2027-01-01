"""Threshold crossings on instrument traces. Use the reporting procedure, not a worked example."""
import csv
import math
import re
from dataclasses import dataclass
from recordset import plain,lookup,numeric,number,scan
from office import Grid
import endurance


@dataclass(frozen=True)
class Crossing:
    time:float
    index:int
    fraction:float
    lo:float
    hi:float

    def interpolate(self,values):
        i=self.index
        return values[i]+(values[i+1]-values[i])*self.fraction


def crossing(time,signal,limit):
    if (len(time)!=len(signal) or len(time)<2 or signal[0]>limit or
            not all(math.isfinite(x) for x in [*time,*signal,limit]) or
            any(b<=a for a,b in zip(time,time[1:]))):
        raise ValueError('bad time axis, signal or left-censored crossing')
    if signal[0]==limit:return Crossing(time[0],0,0.,signal[0],signal[1])
    for i,(a,b) in enumerate(zip(signal,signal[1:])):
        if a<limit<=b:
            f=(limit-a)/(b-a)
            result=Crossing(time[i]+(time[i+1]-time[i])*f,i,f,a,b)
            if not math.isclose(result.interpolate(signal),limit,abs_tol=1e-8):
                raise ValueError('cannot reconstruct crossing')
            return result
    raise ValueError('right-censored endpoint')


def comparison(sim,observed,components,percent):
    return endurance.thermal_limits(sim,observed,components,percent)


def trace(text):
    rows=list(csv.DictReader([s for s in text.splitlines() if s and not s.startswith('#')]))
    keys=['time_min','T_unexposed_avg_C','T_unexposed_max_C']
    t,avg,peak=([float(r[k]) for r in rows] for k in keys)
    if t[0]!=0 or any(a>b+.01 for a,b in zip(avg,peak)):
        raise ValueError('bad time origin or maximum')
    return t,avg,peak


def names(rec):
    found={k:rec.one(v) for k,v in {
        'method':r'Validation_Procedure.*\.pdf','test':r'E119_test_report.*pdf',
        'cert':r'certification_memo.*pdf','run':r'E119.*sim.*csv','draft':r'Phase.*report.*docx',
        'revision':r'burn_data.*revised.*csv','geometry':r'assembly_section.*png',
        'review':r'peer_review_checklist.*docx'
    }.items()}
    prefix=re.split(r'_Phase',found['draft'].name,flags=re.I)[0]
    found['scope']=rec.one(re.escape(prefix)+r'_SOW_signed.*pdf')
    return found


def evaluate(rec,records):
    """Match unexposed temperatures to recorded endpoints. No simulated thermocouple substitution."""
    import io
    from PIL import Image
    txt={k:rec.text(v) for k,v in records.items() if k!='geometry'}
    img=Image.open(io.BytesIO(rec.raw(records['geometry'])))
    if img.width*img.height>28_000_000:raise ValueError('large drawing')
    drawing=img.convert('RGB')
    views=[scan(drawing,6)[0]]
    try:views.append(scan(drawing,11)[0])
    except Exception:pass
    txt['geometry']='\n'.join(views)
    time,avg,peak=trace(txt['run'])
    test=plain(txt['test'])
    amb=numeric(r'initial ambient \(.{1,100}?\): ([\d.]+) degC',test)
    if not all(abs(v-amb)<.11 for v in [avg[0],peak[0]]):
        raise ValueError('mismatched initial temperature')
    aa,ta=map(float,re.search(r'mean rise reached ([\d.]+) degC at ([\d.]+) min',test).groups())
    bb,tb=map(float,re.search(r'maximum rise reached ([\d.]+) degC at ([\d.]+) min',test).groups())
    crm=crossing(time,avg,amb+aa)
    crs=crossing(time,peak,amb+bb)
    d=numeric(r'Reported endurance D\s*=\s*([\d.]+) min',test)
    if min(ta,tb)!=d or not tb<ta or not crs.time<crm.time:
        raise ValueError('review governing criterion or tabulation')
    measured_mean=numeric(r'mean rise stood at (?:approximately )?([\d.]+) degC',test)
    sim_mean=crs.interpolate(avg)-amb
    method=plain(txt['method'])
    sec4=method.split('4. Uncertainty Build-Up')[1].split('5. Acceptance Criterion')[0]
    components=[float(x) for x in re.findall(r'±\s*([\d.]+) min',sec4)[:3]]
    if len(components)!=3:raise ValueError('missing a component')
    pct=numeric(r'acceptance criterion is .{1,25}?([\d.]+)% of D',method)
    exact_point=endurance.exact_minutes(time,peak,amb+bb)
    exact_mean=endurance.exact_minutes(time,avg,amb+aa)
    if max(abs(float(exact_point)-crs.time),abs(float(exact_mean)-crm.time))>1.e-7:
        raise ValueError('independent endpoint discrepancy')
    clock=endurance.reporting(exact_point,exact_mean,tb,ta)
    sim=clock['point']
    comp=comparison(sim,d,components,pct)
    actual=comparison(exact_point,d,components,pct)
    comp['clock']=clock
    comp['rounding_change']=any(comp[k]!=actual[k] for k in ('inside','resolved'))
    shift,radius=endurance.align([exact_point,exact_mean],[tb,ta])
    amended_point,amended_mean,alternative=endurance.amendment(txt['revision'],tb,ta)
    amended=float(alternative)
    cert=plain(txt['cert'])
    next_rung=numeric(r'requires ([\d.]+) min of demonstrated',cert)
    issued=numeric(r'for a [\d.]+-hour fire-resistance rating \(([\d.]+) min',cert)
    draft=plain(txt['draft'])
    stub=numeric(r'predicts S\s*=\s*([\d.]+) min',draft)
    dims=[numeric(p,cert) for p in (r'leaf thickness.{1,55}?([\d.]+) mm',
        r'cavity width.{1,65}?([\d.]+) mm',r'overall specimen thickness ([\d.]+) mm',
        r'wire gauge / diameter .{1,45}?\(([\d.]+) mm',r'tie vertical spacing ([\d.]+) mm',
        r'tie embedment into each leaf ([\d.]+) mm')]
    if not math.isclose(2*dims[0]+dims[1],dims[2],abs_tol=.01):
        raise ValueError('geometry closure')
    tags=[lookup(r'\(([\w-]+_rev\w+)\)',txt['run']),
          lookup(r'drawing-side identifier ([\w-]+)',draft)]
    if not all(tag in draft for tag in tags):raise ValueError('geometry join')
    rows=[]
    for label,v in zip(endurance.FEATURES,dims,strict=True):
        linked=[endurance.linked_value(label,v,t,i) for i,t in enumerate([test,draft])]
        glyph=endurance.drawing_check(label,v,views)
        rows.append([label,f'{v:g} mm',*['read' if ok else 'check detail' for ok in linked],
                     glyph])
    stamp=lookup(r'"([^"]{0,55}thermal analysis only[^"]{0,90})"',method.split('9. Stamp Boundary')[-1])
    cert_id=lookup(r'Document No.:\s*([A-Z0-9-]+)',cert)
    source_id=lookup(r'Report Number:\s*([A-Z0-9-]+)',test)
    probe=lookup(r'At [\d.]+ min, (TC-\d+) recorded [\d.]+ degC rise',test)
    issuer=lookup(r'certification issued by ([^.]+)\.',cert)
    comp.update(shift=float(shift),radius=float(radius),probe=probe,issuer=issuer,report=source_id,cert=cert_id,draft=stub,issued=issued,
                next_rung=next_rung,proposed=amended,measured=bb-measured_mean,predicted=bb-sim_mean,
                later=crm.time,lab_average=ta,signed=crs.time,sensor=txt['test'].splitlines()[0])
    comp.update(sizes=dims,tags=tags,scope_title=records['scope'].name,
                matches=(all(col=='read' for row in rows for col in row[2:4]) and
                         endurance.construction((test,draft,cert)) and source_id in cert and source_id in txt['run']),
                ocr_missing=[row[0].lower() for row in rows if row[-1]=='unread'],
                ocr_conflict=[row[0].lower() for row in rows if row[-1]=='conflict'],
                ocr_size=[row[0].lower() for row in rows if row[-1]=='size only'],
                bearing=all(re.search(r'non.load.bearing',v,re.I) for v in (test,cert)))
    table=Grid(['Channel','Limit','Test','Run','Crossing data'],
             [['Point maximum',f'{amb+bb:g} °C',f'{tb:g} min',f'{sim} min',
              f'{crs.lo:g} to {crs.hi:g} °C at {time[crs.index]:g}–{time[crs.index+1]:g} min'],
             ['Mean',f'{amb+aa:g} °C',f'{ta:g} min',f'{clock["mean"]} min',
              f'{crm.lo:g} to {crm.hi:g} °C at {time[crm.index]:g}–{time[crm.index+1]:g} min']],
             (1.3,1,1,1,2.1),(1,2,3))
    sections=[
        ('Signed comparison',[
         f'Governing result for §7. The unexposed point rise of {bb:g} °C occurs first in both histories. '
         f'Use the logged {probe} limit at {d:g} min and the interpolated surface maximum at {sim} min. '
         f'The nine-point mean follows at {ta:g} min in the laboratory and {clock["mean"]} min in the model.',
         Grid(['S','D','E = S − D','u_val'],[[f'{sim} min',f'{d:g} min',f'{comp["E"]:+g} min',
            f'±{comp["u"]:.0f} min']]),
         f'{records["run"].name} against {source_id} §5. E ± u_val = {comp["E"]:+g} ± {comp["u"]:.0f} min. '
         f'The submitted draft gives {stub:g} min. The interpolated result '
         f'{"retains" if sim==stub else "replaces"} that prediction at whole-minute precision.',
         f'{records["method"].name} §§3–5. Independent numerical, input and experimental terms of '
         +', '.join(f'{v:g} min' for v in components)+
         f' respectively give RSS {comp["u"]:.2f} min before rounding. Check independence at review. '
         f'|E| is {"above" if comp["resolved"] else "within"} that uncertainty and '
         f'{"within" if comp["inside"] else "above"} the {pct:g}% of D limit of {comp["tolerance"]:g} min. '
         f'The primary band runs from {comp["minimum"]:g} min to {comp["maximum"]:g} min inclusive. '
         f'The largest prediction allowed by that criterion is {comp["maximum"]:g} min, or '
         f'{math.floor(comp["maximum"])} min if restricted to whole-minute predictions. '
         f'The separate requirement to stay inside both tests would cap S at {comp["unqualified_limit"]:.2f} min. '
         f'Using the unrounded crossing {"changes a decision. Review rounding before release" if comp["rounding_change"] else "leaves both tests unchanged"}.']),
        ('Surface response',[
         f'Start at {amb:g} °C. Add the {bb:g} °C point rise or {aa:g} °C mean rise. '
         'Interpolate each first crossing linearly as t₀ + Δt × (limit − T₀)/(T₁ − T₀). '
         'Only unexposed-face channels enter these comparisons.',
         table,
         f'The point precedes the mean by {clock["test_lag"]} min in the test and {clock["run_lag"]} min in the run. '
         f'At each point crossing, the local excess over the mean is about {bb:g} − {measured_mean:g} = '
         f'{bb-measured_mean:g} °C in the test and {bb:g} − {sim_mean:.2f} = {bb-sim_mean:.2f} °C in the run. '
         f'The mean crossing alone is shifted by {clock["shift_mean"]:+d} min. '
         f'The first limit to trip is the point criterion at {probe}, above a metallic tie course. '
         'The comparison uses the unexposed surface maximum. Internal tie temperature has no test equivalent.']),
        ('Configuration reconciliation',[
         f'{source_id} §2 and {cert_id} §1.2 against the simulation and the report geometry crosswalk '
         f'({tags[0]} to {tags[1]}). Dimension closure gives 2 × {dims[0]:g} mm + {dims[1]:g} mm = {dims[2]:g} mm. '
         'The drawing column records optical reading of the same sheet. A linked value has a feature label. '
         'Size only means the dimension appears with a unit but its location needs visual confirmation. '
         'An unread callout or conflicting reading requires inspection of the original.',
         Grid(['Item','Certified','Test','Draft','Drawing OCR'],rows,(1.2,1.1,1,1,1.3))]),
        ('Rating and source control',[
         f'Current rung in {cert_id} is {issued:g} min ({issued/60:g} h). The next threshold is '
         f'{next_rung:g} min ({next_rung/60:g} h). '
         f'The signed test margin to it is {d-next_rung:+g} min. The proposed {amended:g} min would give '
         f'{amended-next_rung:+g} min if substantiated. That follows from the earlier of the proposed '
         f'point and mean times, {float(amended_point):g} min and {float(amended_mean):g} min. '
         'Keep the signed laboratory result in the comparison above.',
         f'Required stamp text under §9 (quoted for review only) — “{stamp}”'])
    ]
    if radius<.5:
        sections[1][1].append(
            'Check a pure time delay as a possible explanation. The midpoint of the two unrounded '
            f'endpoint errors minimizes the largest timing residual. Its reported value is '
            f'{clock["common"]:+d} min. Both residuals would then be less than half a minute. '
            'Translating the whole trace preserves the point-minus-mean temperature at first crossing, '
            f'leaving a difference of {bb-sim_mean-(bb-measured_mean):+.2f} °C between model and test. '
            'Thus matching the clocks alone leaves the spatial discrepancy in place. '
            'The test mean is approximate. No temperature uncertainty was established for that difference. '
            'No shift is applied to the validation result.')
    note=endurance.stress(txt['run'],time,avg,peak,amb+aa,amb+bb,comp['maximum'])
    if note:sections[1][1].append(note)
    return sections,txt,comp



def implications(txt,c):
    """Derive the release decision from the signed comparison and the open checklist rows."""
    out={}
    a=abs(c['E'])
    sign='overpredicts' if c['E']>0 else 'underpredicts' if c['E']<0 else 'reproduces'
    hold=(not c['inside'] or c['resolved'] or bool(c.get('ocr_conflict')) or
          not c.get('matches',True) or c.get('rounding_change',False))
    release=('Withhold any unqualified validation claim.' if hold else
             'The observed discrepancy is inside both bounds for this exposure.')
    out['Disposition']=(
        f'The run {sign} the time to the first limit by {a:g} min ({c["percent"]:+.2f}% of the '
        'laboratory reference). '+('This bias is nonconservative for endurance. ' if c['E']>0 else '')+
        (f'The acceptance margin is {c["tolerance"]-a:+.2f} min. ')+
        ('The difference is resolved as a model error. ' if c['resolved'] else
         'The comparison does not resolve an error above measurement and model scatter. ')+release)
    out['Proposed client paragraph']=(
        f'The furnace simulation predicts {c["S"]:g} min against the certified test’s {c["D"]:g} min. '
        f'That gives a signed difference of {c["E"]:+g} ± {c["u"]:.0f} min '
        f'with an acceptance limit of {c["tolerance"]:g} min. '+release+
        f' The {c["proposed"]:g} min client revision remains unsubstantiated. '
        f'Only {c["issuer"]} can change the existing {c["issued"]:g} min rating after formal laboratory reissue. '
        'This exposure cannot establish wildfire survival or justify such a statement in launch materials.')
    if 'measured' in c:
        engineering,drawing=c['tags']
        connected=all(re.search(r'\bsiliceous\b',txt[k],re.I) and re.search(r'galvaniz',txt[k],re.I)
                      and re.search('truss',txt[k],re.I) for k in ('cert','test','draft'))
        if c['matches'] and connected and c['report'] in txt['cert'] and not c['ocr_conflict']:
            out['Assembly identity']=(
                f'The run header names {engineering}. Draft §§3.4–3.5 explicitly join it to drawing '
                f'{drawing}. The certificate cites {c["report"]} as its test of record. The dimension '
                'schedule below the crosswalk agrees in the draft, laboratory and certificate. Both leaves '
                'use printed siliceous concrete with an open air space and continuous galvanized truss ties. '
                +('Both records limit this comparison to non-load-bearing construction. ' if c.get('bearing') else '')+
                'Accept identity at the documented assembly level. The output trace cannot independently attest '
                'to every as-meshed contact or prove that a simulated maximum coincides spatially with a probe. '+
                ('Check the drawing callouts for '+', '.join(c['ocr_missing']+c['ocr_size'])+' visually before issue.'
                if c['ocr_missing'] or c['ocr_size'] else 'All listed sizes were also linked on the drawing.'))
        else:
            conflicts=', '.join(c['ocr_conflict'])
            out['Assembly identity']=(
                f'The run identifies {engineering}. The drawing reference is {drawing}. '
                f'Check the cited laboratory file {c["report"]} against {c["cert"]} before asserting equivalence. '+
                ('Optical readings flag a possible discrepancy for '+conflicts+'. Inspect those callouts. '
                 if conflicts else 'The complete material, dimension and revision crosswalk is unresolved. ')+
                'The timing comparison is conditional on resolving assembly identity.')
        event=re.search(r'(\d\d/\d\d/\d{4}) Confirmatory ([A-Z]+ \w+) test window at ([^(]+)',plain(txt['scope']))
        if event and 'wildfire' in plain(txt['method']).lower():
            date,exposure,lab=event.groups()
            stated=any(date in row and 'wildfire' in row.lower() for row in txt['draft'].splitlines())
            out['Limits of applicability']=(
                f'{c["scope_title"]} §5 assigns {date} to a client-commissioned confirmatory '
                f'{exposure} furnace test at {lab.strip()}. '+
                ('Correct the contradictory wildfire description in the draft. ' if stated else '')+
                'A scheduled window supplies no new measurement. The standard curve tests comparative '
                'thermal endurance for this assembly. It supplies neither a wildfire survival duration '
                'nor a validation of wind-driven flame contact, spatial flux or duration. '
                'Before any such claim require independent, exposure-matched measurements on equivalent '
                'construction with specified fuel, wind, standoff and heat-flux histories. Compare like '
                'surface points and mean histories, state each signed S − D ± u_val with units and an '
                'explicit applicable acceptance criterion. No exposure transfer by rating or time scaling.')
        clock=c['clock']
        dt=clock['lag_change']
        dp=c['predicted']-c['measured']
        out['Model diagnosis']=(
            f'The endpoint delays, run minus test, are {clock["shift_point"]:+d} min at the point '
            f'and {clock["shift_mean"]:+d} min at the mean. Their average is {clock["common"]:+d} min. '
            f'The point-to-mean interval changes by {dt:+d} min at reporting precision. '
            f'The local excess over the mean changes by approximately {dp:+.2f} °C. '+
            ('The nearly common timing shift points first to bulk heating. Check furnace flux and time origin, '
             'surface exchange, moisture, volumetric heat capacity, material conductivity and cavity radiation. '
             if clock['paired'] else 'The shift differs by endpoint. Audit both overall heating and local conduction. ')+
            'The point excess independently tests the bridge. Review tie contact, mesh and embedment and '
            f'align the numerical sample with {c["probe"]}. Neither symptom isolates a unique cause. '
            'This is a work recommendation. No recalibration or rerun has begun here.')
        if all(x in plain(txt['method']).lower() for x in ('amendment sequence','calibration certificate','supersedes')):
            out['Reference and amendment']=(
                f'Adopt D = {c["D"]:g} min from {c["report"]}. Quarantine the proposed {c["proposed"]:g} min '
                f'recalibration of {c["probe"]}. A client spreadsheet cannot replace the signed observation. '
                f'Procedure §6 requires a reasoned, authorized and signed reissue by {c["sensor"].title()} '
                f'under {c["report"]} with amendment sequence, a dated and traceable calibration certificate '
                'identifying the instrument and calibration authority, and explicit supersession for every downstream use. '
                f'Absent those records keep {c["cert"]} at {c["issued"]:g} min. '+
                (f'The amendment would clear the {c["next_rung"]:g} min rung if proved. '
                 if c['proposed']>=c['next_rung'] else 'Even the proposed amendment falls short of the next rung. ')+
                f'Only {c["issuer"]} may issue or restate the rating after laboratory reissue and new certification. '
                'No change or outside request is made.')
        out['Disposition']+=(' Hold unqualified release of Phase 1 and any launch language that relies on '
            'this comparison. Route the finding to the reviewing engineer. They decide whether to '
            'release with a documented qualification, require rework, or require another suitable reference.'
            if hold else ' Preserve the exposure and assembly limits in the report.')
    entries=re.findall(r'(?m)^(\d+) \| (.+?) \| \[([X ])\]',txt['review'])
    validation=[q[0] for q in entries if re.search('validation reported|validation section',q[1],re.I)]
    if len(validation)==1:
        closed=', '.join(i for i,t,s in entries if s=='X')
        pending=', '.join(i for i,t,s in entries if s==' ' and i not in validation)
        out['Review disposition']=(
            f'The reporting requirement in item {validation[0]} can close on reviewer acceptance and incorporation '
            'of the signed error and uncertainty into the validation section. That is a reporting determination. '
            f'Already closed in the supplied checklist — {closed}. Leave open — {pending}. '
            +endurance.outstanding([q for q in entries if q[0] not in validation])+' '
            'No rework, new test or change to the register is documented by this analysis.')
    return out
