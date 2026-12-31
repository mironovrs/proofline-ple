"""Independent checks for laboratory and field records. SI and customary inputs never mixed silently."""
from dataclasses import dataclass
import math
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from office import Grid,Memo
from recordset import plain,numeric,number,lookup


def oedometer(depth_ft,e0,cc,cr,sigma0,pre,dq):
    # Both indices use base-10 logarithms. Cut the stress path at the yield pressure.
    if not (depth_ft>0 and e0>0 and cc>=cr>=0 and min(pre,sigma0)>0 and dq>=0):
        raise ValueError('check stress path')
    final=sigma0+dq
    h=12*depth_ft/(1+e0)
    cut=max(sigma0,min(pre,final))
    rebound=h*cr*math.log10(cut/sigma0)
    loading=h*cc*math.log10(final/cut)
    return dict(final=final,ocr=pre/sigma0,virgin=h*cc*math.log10(final/sigma0),
                reload=rebound,new=loading,split=rebound+loading)


def line(table,pat):
    return next(row for row in table if row[0] and re.search(pat,str(row[0]),re.I))


def source(m,rec,pat):
    return m.cite(rec.one(pat).name)


def clean_row(r):
    return ' '.join(map(str,[x for x in r if x is not None]))


def register(rec,m,match):
    """Take ownership, due date and follow-up milestone from the current register."""
    reg=r'Verification_Register.*xlsx'
    data=rec.text(reg)
    m.cite(rec.one(reg).name)
    refs=[r.split('|') for r in data.splitlines() if re.match(r'^\d{3}\|',r) and re.search(match,r,re.I)]
    refs=[row for row in refs if any('assigned to ' in str(x).lower() for x in row)]
    if len(refs)!=1:return {}
    row=refs[0]
    key='Item '+row[0]
    owner=lookup(r'Assigned to ([^.|]+)\.', '|'.join(row)).replace(' — ',', ')
    date=lookup(r'Required by ([\d/]+)', '|'.join(row))
    milestone=lookup(r'Next contractual hold.point\|([^\n|]+)',data)
    recipient=re.search(r'Register owner\|([^\n|]+)',data,re.I)
    to=recipient[1].split(' (')[0].replace(' — ',', ') if recipient else ''
    return dict(item=key,owner=owner,date=date,hold=milestone,to=to)


def document_dates(rec,m):
    """Index labelled issue dates only. Blank is safer than an unrelated date in the body."""
    for k in m.sources:
        if k in m.dates:continue
        f=next((f for f in rec.items if f.name==k),None)
        if not f:continue
        try:txt=plain(rec.text(f)[:2400])
        except Exception:continue
        if k.lower().endswith('.eml'):
            try:
                date=re.search(r'^Date:\s*([^\n]+)',rec.text(f),re.M|re.I)
                m.dates[k]=parsedate_to_datetime(date[1]).strftime('%m/%d/%Y')
            except (TypeError,ValueError,AttributeError):pass
            continue
        # A gauge calibration or a date of sampling is not a report date.
        for prefix in (r'last updated|date of issue|report date|issue date|date issued|date of report',r'(?<!\w)date'):
            stamp=re.search(r'(?:'+prefix+r')[: |]+(\d\d?/\d\d?/\d{4})',txt,re.I)
            if stamp:
                m.dates[k]=stamp[1]
                break


def notice(m,rec,track):
    if not track:return
    for r in rec.matches(r'Directive.*eml'):
        if r.path not in rec.files:continue
        text=plain(rec.text(r))
        directive=re.search(r'no permanent work on (.+?) proceeds until ([\w -]+) has issued a written verification',text,re.I)
        if not directive:continue
        issuer=re.search(r'\bFrom:\s*([^<>]+?)\s*<',text)
        if issuer and not any(k=='Cc' for k,v in m.meta):
            m.meta.append(('Cc',issuer[1]))
        m.add('Contractual hold point',
              f'{m.cite(r.name)} requires {directive[2]} to issue written verification before any permanent '
              f'work on {directive[1]}. Send the status of {track["item"]} to the register owner and the owner '
              f'by end of day {track["date"]}. If unresolved, defer {track["hold"]}. '
              'Do not infer a release from the programme date, a test summary or a contractor request.')


def movement_rates(records,index):
    """Signed changes per elapsed day. Dates can be irregular or stored as Excel datetimes."""
    def day(t):
        if isinstance(t,datetime):return t
        return datetime.strptime(str(t)[:10],'%m/%d/%Y')
    series=[(day(q[1]),float(q[index])) for q in records if q[index] is not None]
    dates=[(t2-t1).days for (t1,u1),(t2,u2) in zip(series,series[1:])]
    if not dates or min(dates)<=0:raise ValueError('chronology')
    rates=[(b[1]-a[1])/d for a,b,d in zip(series,series[1:],dates)]
    return dates,rates


def plan_check(rec,m,load,imm,cr,gr,mr,loc):
    """Compare the governing calculation, typical detail and surveyed foundation IDs."""
    if not all(rec.matches(k) and rec.one(k).path in rec.files for k in ('^S-101','^S-201')):return
    plan=rec.text('^S-101')
    detail=rec.text('^S-201')
    level=re.search(r'Underside of footing [ .]+ El\. ([\d.]+)',detail,re.I)
    if not level or 'SPREAD FOOTINGS' not in plan:return
    design=numeric(r'El\. ([\d.]+) ft',clean_row(line(load,'Underside of footing')))
    crown=numeric(r'El\. ([\d.]+) ft',clean_row(line(load,'Top of Stratum 2')))
    top=number(level[1])
    m.add('Calculation and drawing coordination',
          f'{source(m,rec,"^S-101")} indicates variable base elevations. Typical detail 3 on '
          f'{source(m,rec,"^S-201")} shows El. {top:g} ft. Sheet 2 of {cr} uses El. {design:g} ft, '
          f'{design-crown:g} ft above the clay surface at El. {crown:g}. '
          f'The difference between typical and calculation levels is {top-design:+g} ft. '
          f'Use the actual base and footprint for each stress bulb per {gr} §9.1. Confirm the bearing '
          'description on the cover against the sand stratum used on Sheet 2. A typical cut cannot '
          'replace a signed as-built schedule.')
    result=re.search(r'Maximum S. \(([^)]+)\)',str(imm))
    pairs=[tuple(v for v in x if v is not None) for x in imm if re.match(r'^F-\w+ [–-] F-\w+',str(x[0]))]
    if result and pairs:
        rows=[[str(r[0]).split(' (')[0],f'{number(r[1]):g}',f'{number(r[2]):.2f}',
               '1 / '+f'{12*number(r[1])/number(r[2]):,.0f}' if number(r[2]) else 'Level'] for r in pairs]
        m.add('Differential reconstruction',
            f'The maximum immediate prediction is at {result[1]} in {cr}. The maximum observed to date '
            f'is at {loc} in {mr}. This comparison requires matching the survey pins to the schedule. '
            'The table redivides each reported immediate difference by the actual span. No uniform '
            'consolidation amount can establish the final differential. Require two signed predictions '
            'on each relevant baseline, with construction phasing and measured elevations.',
            Grid(['Pair','Span ft','Δ immediate in','Ratio'],rows,(2,1,1.45,1.35),(1,2,3)))


def rectangle_stress(x,y,z,b,l,q):
    """Integrate the Boussinesq kernel over a uniformly loaded rectangle (USACE EM 1110-1-1904, App C)."""
    if not all(math.isfinite(v) for v in (x,y,z,b,l,q)) or min(z,b,l)<=0:raise ValueError('area or depth')
    def F(u,v):
        r=math.hypot(u,v,z)
        return (math.atan2(u*v,z*r)+u*v*z/r*(1/(u*u+z*z)+1/(v*v+z*z)))/(2*math.pi)
    return q*math.fsum(i*j*F(x+i*b/2,y+j*l/2) for i in (-1,1) for j in (-1,1))


def grid_check(m,rec,book,load,imm,pts,cr,mr,z,dq,smax,k,sigma):
    """Audit the documented 'four nearby foundations at grid centre' assumption without replacing it."""
    pos={}
    marks={}
    for row in book.get('Monitoring Points',[]):
        if not str(row[0]).startswith('MP-'):continue
        pin=re.search(r'grid ([A-Z])/(\d+).*?FTG-(\w+)\b',clean_row(row))
        if not pin:continue
        marks[str(row[0])]='F-'+pin[3]
        pos['F-'+pin[3]]=(ord(pin[1])-ord('A'),int(pin[2]))
    values={marks[label]:-value for value,label,_ in pts if label in marks}
    bases={}
    for row in load:
        if row[0] not in pos or len(row)<7:continue
        dim=re.fullmatch(r'([\d.]+)\s*[×x]\s*([\d.]+)',str(row[5]))
        if not dim:continue
        bases[row[0]]=(float(dim[1]),float(dim[2]),float(row[6]),float(row[4]))
    if set(pos)!=set(values) or set(bases)!=set(pos) or len(pos)<4:return
    steps=[set(),set()]
    rel=[]
    for row in imm:
        s=re.match(r'^(F-\w+) [–-] (F-\w+)',str(row[0]))
        if not s or s[1] not in pos or s[2] not in pos:continue
        d=tuple(abs(x-y) for x,y in zip(pos[s[1]],pos[s[2]]))
        length=number(next(v for v in row[1:] if v is not None))
        if sum(d)==1:steps[d.index(1)].add(length)
        rel.append((s[1],s[2],d,length))
    if not all(len(s)==1 for s in steps):return
    sx,sy=map(next,map(iter,steps))
    if min(sx,sy,z)<=0:return
    loc={v:k for k,v in pos.items()}
    if len(loc)!=len(pos):return
    targets=[]
    adj=[]
    for (x,y),a in loc.items():
        cell=((x,y),(x+1,y),(x,y+1),(x+1,y+1))
        if all(c in loc for c in cell):
            targets.append(sum(rectangle_stress(sx/2,sy/2,z,*bases[loc[c]][:3]) for c in cell))
        for dx,dy,d in ((1,0,sx),(0,1,sy)):
            b=loc.get((x+dx,y+dy))
            if b:
                delta=abs(values[a]-values[b])
                adj.append((delta/(12*d),a,b,d,delta))
    if not adj or not targets:return
    ratio,a,b,length,delta=max(adj)
    tag=max(values,key=values.get)
    heavy=max(bases,key=lambda t:bases[t][3])
    nominal=max(targets)
    spread=max(sum(rectangle_stress((x-u)*sx,(y-v)*sy,z,*bases[j][:3])
                         for j,(u,v) in pos.items()) for x,y in loc)
    off=[f'{a}/{b} ({math.hypot(sx*dx,sy*dy):.1f} vs {s:g} ft)'
         for a,b,(dx,dy),s in rel if abs(math.hypot(sx*dx,sy*dy)-s)>.5]
    m.add('Pin-to-footing check',
        f'Tie {mr} Monitoring Points to {cr} Sheet 2 by column and grid. The highest service '
        f'load is {heavy} at {bases[heavy][3]:g} kip. The largest reading maps to {tag} at '
        f'{bases[tag][3]:g} kip. Reconcile the survey’s load description before assigning a governing pair.',
        f'Assuming regular {sx:g} by {sy:g} ft bays from the axial spans in Sheet 3, the largest '
        f'current measured angular change across {len(adj)} adjacent pairs is {a} to {b}, '
        f'{delta:.2f} in over {length:g} ft'+(f' (1/{1/ratio:,.0f}). ' if ratio else '. ')+
        'This checks the occupied gauge lengths only. '+
        (f'Grid and calculation distances differ for {", ".join(off)}. Verify against the current survey.' if off else ''))
    m.add('Independent pressure check',
        f'{cr} Sheet 2 describes four adjacent footings at a grid centre. With a common base, '
        f'z = {z:g} ft to mid-clay, integrate 3qz³ / (2π(r² + z²)^(5/2)) over each net-loaded '
        f'rectangle and superpose. On the regular survey grid the {len(targets)} bay-centre '
        f'values range from {min(targets):.0f} to {nominal:.0f} psf. The highest footing-centre '
        f'value using all {len(pos)} loads is {spread:.0f} psf.',
        f'These homogeneous half-space checks depend on the assumed plan and embedment. '
        f'At {nominal:.0f} psf, virgin compression alone would be {k*math.log10(1+nominal/sigma):.2f} in '
        f'against {smax:g} in. Retain the supplied {dq:g} psf for the primary screen. '
        'Require the engineer’s coordinates, load increments, influence factors and superposition '
        'at each governing point. Neither a bay centre nor a pin is necessarily the design location.')


def immediate_check(m,imm,cr):
    rows=[row for row in imm if isinstance(row[0],int) and len(row)>6 and all(
        isinstance(row[i],(float,int)) for i in (2,4,5,6))]
    if not rows:return
    integral=math.fsum(float(r[2])*r[4]/r[5] for r in rows)
    def val(pat):
        return number(next(v for v in line(imm,pat)[1:] if v is not None))
    c1,c2=val(r'^C₁ \(input'),val(r'^C₂ \(input')
    q=val('Δq in tsf')
    total=12*c1*c2*q*integral
    m.add('Immediate calculation replay',
        f'{cr} Sheet 3, Schmertmann. Re-summing {len(rows)} sublayers gives Σ Iz Δz / Es '
        f'= {integral:.6f} ft/tsf. With the published corrections, '
        f'12 × {c1:g} × {c2:g} × {q:g} × {integral:.6f} = {total:.3f} in. '
        'This reproduces the short-term arithmetic assumed for screening. Verify the modulus '
        'boundary against actual strata and separate undrained response from primary consolidation.')


def settlement(rec):
    lab=r'^Consolidation_Test.*xlsx'
    calc=r'GEO-.*Settlement.*xlsx'
    geotech=r'^Geotechnical_Investigation.*pdf'
    reg=r'Verification_Register.*xlsx'
    spec=r'Spec_.*Earth_Moving.*pdf'
    mon=r'Settlement_Monitoring.*xlsx'
    m=Memo('Consolidation and field monitoring')
    sr,gr,lr,cr,rr,mr=[source(m,rec,k) for k in (spec,geotech,lab,calc,reg,mon)]
    params=next(t for k,t in rec.book(lab).items() if 'design param' in k.lower())
    data=rec.book(calc)
    load=next(t for name,t in data.items() if 'input' in name.lower() and any(
        'stress increase at mid-depth' in str(q[0]).lower() for q in t))
    immediate=next(t for k,t in data.items() if 'schmertmann' in k.lower())
    cons=next(t for k,t in data.items() if 'consolidation' in k.lower())
    labval=lambda k:number(line(params,k)[1])
    h=labval('layer thickness')
    sigma=labval('in-situ vertical effective')
    pre=labval('preconsolidation')
    cc=labval('^compression index')
    rc=labval('^recompression')
    e=labval('initial.*void ratio')
    dq=numeric(r'([\d,]+(?:\.\d+)?)\s*psf',clean_row(line(load,'net stress increase at mid-depth')))
    def column(label):
        return number(next(v for v in line(immediate,label)[1:] if v is not None))
    si=column('maximum total settlement')
    di=column('maximum differential settlement')
    criteria=plain(rec.text(spec))
    smax=numeric(r'total settlement ([\d.]+)\s*in maximum',criteria)
    dmax=numeric(r'differential settlement ([\d.]+)\s*in maximum',criteria)
    span=numeric(r'differential settlement [\d.]+\s*in maximum over ([\d.]+)\s*ft',criteria)
    entries=rec.book(mon)['Readings']
    header=line(entries,r'^round$')
    start=next(i for i,v in enumerate(header) if str(v).startswith('MP-'))
    readings=[q for q in entries if isinstance(q[0],(int,float)) and len(q)>start+2 and q[start]!=None]
    last,prev=readings[-1],readings[-2]
    pts=[(float(v),header[i],float(prev[i])) for i,v in enumerate(last) if i>=start and v is not None]
    u1,loc,u0=min(pts)
    high,remote,_=max(pts)
    p=oedometer(h,e,cc,rc,sigma,pre,dq)
    maximum=si+p['virgin']
    k=12*h*cc/(1+e)
    q_limit=sigma*math.expm1(math.log(10)*max(0,smax-si)/k)
    rules=plain(rec.text(geotech))
    if not re.search(r'virgin compression governs',rules,re.I):raise ValueError('check compression rule')
    if not re.search('not computed',str(cons),re.I):raise ValueError('check prior consolidation work')
    issued=plain(rec.text(reg))
    if not re.search(r'consolidat|long.term settlement',issued,re.I):raise ValueError('scope')
    m.add('Performance limits',
        f'{sr} §3.6 A–C applies to the complete foundation. Total {smax:g} in, differential '
        f'{dmax:g} in over {span:g} ft. Either predicted or measured exceedance triggers written notice '
        'to the structural engineer of record and a hold on added load pending a written disposition.',
        f'{cr} Sheet 3 reports immediate response only, maximum {si:g} in and differential {di:g} in. '
        f'Sheet 4 leaves the consolidation result uncomputed despite the inputs on Sheet 5. '
        f'That omission prevents closure under {gr} §§8.1 and 9.1 and the verification register {rr}.')
    m.add('Stress path and settlement',
        f'{lr} design summary and {gr} Table 5-1. H = {h:g} ft = {12*h:g} in, e₀ = {e:g}, '
        f'Cc = {cc:g}, Cr = {rc:g}, initial vertical effective stress {sigma:g} psf and preconsolidation '
        f'{pre:g} psf, OCR {p["ocr"]:.3f}. {cr} Sheet 2 supplies a mid-layer service increment of {dq:g} psf. '
        f'The final stress {p["final"]:g} psf {"exceeds" if p["final"]>pre else "does not exceed"} yield. '
        f'Compare the increment with the initial reserve of {pre-sigma:g} psf.',
        f'Use the investigation’s essentially normally consolidated treatment. '
        f'Sc = ({12*h:g} in × {cc:g}) / (1 + {e:g}) × log₁₀({p["final"]:g}/{sigma:g}) = '
        f'{p["virgin"]:.3f} in. Adding the maximum immediate value as a screening envelope gives '
        f'{maximum:.3f} in, or {maximum/smax:.2f} times the total limit. '
        f'Clay alone consumes {100*p["virgin"]/smax:.1f}% of that limit.',
        f'Cross-check by splitting the effective stress path at {pre:g} psf. The Cr and Cc branches contribute '
        f'{p["reload"]:.3f} in and {p["new"]:.3f} in. Their sum is {p["split"]:.3f} in, or '
        f'{si+p["split"]:.3f} in including the immediate envelope. The virgin-only inversion leaves room for '
        f'just {q_limit:.1f} psf at the same immediate allowance. That extrapolation below yield is a '
        'sensitivity check only. No footing is sized from it.')
    m.add('Recorded movement',
        f'{mr} Readings, {len(readings)} rounds from {readings[0][1]} through {last[1]}. Negative is downward. '
        f'The largest movement is {loc} at {u1:.2f} in, {abs(u1)/smax:.0%} of the total limit with '
        f'{smax-abs(u1):.2f} in to spare. It moved a further {u1-u0:+.2f} in since {prev[1]}. '
        f'The spread to {remote} at {high:.2f} in is {high-u1:.2f} in. The two extremes do not '
        f'establish the required {span:g} ft differential at full service load.',
        'The datum follows construction of the footings and loading is staged. Survey movement to date '
        'is neither ultimate settlement nor an independent increment to add to predicted settlement. '
        'Resolve the remaining time history and adjacent differentials at the actual spacing.',
        Grid(['Pin',str(prev[1]),str(last[1]),'Change'],
             [[tag,f'{a:.2f} in',f'{b:.2f} in',f'{b-a:+.2f} in'] for b,tag,a in pts],numeric=(1,2,3)))
    if maximum>smax:
        m.add('Required disposition',
            'Keep the verification open. Notify the structural engineer of record in writing and hold '
            'further loading, including the pending placement, until their written disposition. Require a '
            'revised signed calculation for each governing footing with actual load histories, interacting '
            'stress bulbs, drainage and time rate, immediate plus consolidation totals and differential '
            'movements over the specified gauge. Compare against the dated survey history.',
            'The structural engineer should coordinate mitigation with the geotechnical engineer and issue '
            'revised foundation documents for verification. Check stress reduction by enlargement, load '
            'redistribution with a mat, or transfer to a deeper bearing layer. The contractor should protect '
            'the hold point and continue transmitting dated readings, escalating further approach to either limit.')
    track=register(rec,m,'long.term settlement over|spread.footing foundations')
    if track:
        block=re.search(r'\bBlock [A-Z]\b',plain(rec.text(calc)))
        document_dates(rec,m)
        m.subject=f'{track["item"]}   /   '+(block[0]+' ' if block else '')+'spread footings and long-term clay settlement'
        m.meta=[('To',track['to']),('From',track['owner']),('Date',m.dates.get(rec.one(reg).name,track['date']))]
        m.purpose=f'{track["item"]} {rr}. Determine whether the spread-footing design shows acceptable ultimate and differential movement before further loading.'
    m.authority=m.sections[0][1][0]
    m.dates[rec.one(mon).name]=str(last[1])
    basis=plain(rec.text(calc))
    issuer=lookup(r'Prepared by\|([^|]+?) — Structural Engineer of Record',basis)
    if maximum>smax:
        m.decision=(f'OPEN. Cannot verify serviceability. Calculated clay compression alone is '
            f'{p["virgin"]:.2f} in against {smax:g} in total. Give written notice to {issuer}, structural '
            'engineer of record. Require their signed recalculation and corrective design with written '
            'load disposition before any added loading. Keep the owner’s verification hold in force.')
        if track:
            notice(m,rec,track)
    if rec.matches('^Geotech_Index') and rec.one('^Geotech_Index').path in rec.files:
        rows=rec.text('^Geotech_Index').splitlines()
        match=next((x.split('|') for x in rows if re.match(r'^B-\d+ U-?\d+',x) and 'D2435' in x),None)
        if match:
            m.add('Sample identification',
                  f'{source(m,rec,"^Geotech_Index")} identifies {match[0]}, El. {match[2]}, as '
                  f'{match[3]} submitted for D2435. Use the actual compression curve in {lr} '
                  f'and the design interpretation in {gr}, checked against the transcription in '
                  f'{cr} Sheet 5. Index classification alone cannot determine compressibility.')
    plan_check(rec,m,load,immediate,cr,gr,mr,loc)
    if re.search(r'four adjacent footings at grid centre',basis,re.I):
        z=numeric(r'El\. ([\d.]+) ft',clean_row(line(load,'Underside of footing')))-numeric(
            r'El\. ([\d.]+) ft',clean_row(line(load,'Top of Stratum 2')))+h/2
        grid_check(m,rec,rec.book(mon),load,immediate,pts,cr,mr,z,dq,smax,k,sigma)
    if 'Iz' in str(immediate) and 'Δq in tsf' in str(immediate):
        immediate_check(m,immediate,cr)
    durations,rates=movement_rates(readings,header.index(loc))
    if len(rates)>=4:
        start_rate=sum(rates[:3])/3
        end_rate=sum(rates[-3:])/3
        faster=abs(end_rate)>abs(start_rate)
        trend='increased in magnitude' if faster else 'did not increase in magnitude'
        m.add('Rate check',
              f'{mr} {loc} moved {u1-u0:+.2f} in over the last {durations[-1]} days '
              f'({rates[-1]:+.5f} in/day). The mean signed rate {trend} from {start_rate:+.5f} '
              f'over the first three intervals to {end_rate:+.5f} in/day over the last three. '
              f'The survey spans {sum(durations)} days. Obtain the subsequent rounds and current '
              'load log before the hold point. Transmit readings to the owner’s representative '
              'engineer at the prescribed interval and immediately flag approach to either limit. '
              'Do not project a date of exceedance from these staged loads.')
    params_sheet=next(t for name,t in data.items() if 'sheet 5' in name.lower())
    cvline=clean_row(line(params_sheet,'coefficient of consolidation'))
    drainage=clean_row(line(params_sheet,'drainage condition'))
    if 'double drainage' in drainage.lower() and 'ft²/day' in cvline:
        cv=numeric(r'([\d.]+) ft²/day',cvline)
        t90=.848*(h/2)**2/cv
        m.add('Time scale and load location',
            f'{cr} Sheet 5 gives cᵥ ≈ {cv:g} ft²/day and double drainage. An instantaneous uniform '
            f'step would give Hdr = {h/2:g} ft and t₉₀ ≈ 0.848 Hdr²/cᵥ = {t90:,.0f} days '
            f'({t90/365.25:.2f} years) in one-dimensional primary consolidation. '
            'Do not back-calculate degree of consolidation from a short staged record. '
            'Tie the heavy instrumented footing, governing immediate footing and mid-block pressure '
            'bulb to the current plan. Their maxima need not coincide. The shallow sand bearing check '
            'cannot demonstrate serviceability of the underlying clay.')
    status=plain(rec.text(mon))
    contractor=re.search(r'General Contractor\|([^|]+)',status)
    frequency=re.search(r'Reading Interval\|Nominally (\d+) days',status)
    if contractor and frequency:
        m.add('Closure record',
            f'{issuer} must replace {cr} Sheet 4 with a signed long-term calculation and issue '
            'the design disposition under §3.6 B. Include corrected drawings and verification '
            'against both service limits after any mitigation. Have the geotechnical engineer '
            'confirm the selected compressibility, stress history, water pressures and drainage.',
            f'{contractor[1]} should provide the dated load log, continued survey returns '
            f'({mr} records a nominal {frequency[1]}-day interval) and evidence of transmission '
            'under §3.6 C. A copy to file needs confirmation of receipt by the designated engineer. '
            'The owner’s reviewer should check the revised package, record the hold and release '
            'only on a complete written technical basis.')
    m.fixed_review=True
    document_dates(rec,m)
    return m


def density_check(gd,w,opt,reference,pct,minus,plus):
    if not (gd>0 and w>=0 and opt>=0 and reference>0 and 0<pct<=100 and minus<=0<=plus):
        raise ValueError('density inputs')
    minimum=reference*pct/100
    return dict(compaction=100*gd/reference,minimum=minimum,deficit=gd-minimum,deviation=w-opt,
                density=gd>=minimum-1e-10,moisture=opt+minus-1e-10<=w<=opt+plus+1e-10)


def lift_record(book,lift,source_name,report_no=None):
    """Resolve the actual row under a lift header, then inherit only labelled cover data."""
    project=[]
    refs=[]
    candidates=[]
    scope=[]
    for tab,table in book.items():
        head=None
        for i,row in enumerate(table):
            xs=[plain(str(v)) if v is not None else '' for v in row]
            if not any(xs):continue
            key=xs[0].strip(' :').casefold()
            val=' '.join(s for s in xs[1:] if s)
            if val and re.match(r'^(?:placed |approved )?(?:borrow|material|fill) source\b|^source of (?:borrow|fill)',key):
                if not re.search(r'description|identifie[rs]|^source of the',val,re.I):
                    project.append((tab,val))
            if val and 'proctor' in key:refs.append((tab,val))
            if val and re.match(r'^(?:area of work|work area|area covered|placement area)$',key):
                scope.append(val)
            if any(re.fullmatch(r'lift(?: id| #| no\.?| number)?',s,re.I) for s in xs):
                if sum(bool(s) for s in xs)>=3:
                    head=xs
                continue
            if head:
                data={k.lower():v for k,v in zip(head,xs) if k and v}
                if any(re.fullmatch(r'lift(?: id| #| no\.?| number)?',k,re.I)
                       and v.casefold() in (str(lift).lower(),'lift '+str(lift).lower()) for k,v in data.items()):
                    candidates.append((tab,i+1,data))
    data={}
    tab=idx=''
    if len(candidates)==1:tab,idx,data=candidates[0]
    def field(pat):
        return next((v for k,v in data.items() if re.search(pat,k)),None)
    local=field(r'\b(?:borrow|material|fill) source\b|^source$')
    names=[local] if local else [v for k,v in project]
    source_ok=bool(data and source_name and names and
                   all(source_name.casefold() in name.casefold() for name in names))
    ref=bool(report_no and any(report_no.casefold() in val.casefold() for _,val in refs))
    area=field(r'\barea\b|\bsq\.?\s*ft\b|\bsf\b')
    area=re.search(r'[\d,]+(?:\.\d+)?',area or '')
    return dict(tab=tab,row=idx,material=source_ok,reference=ref,scope=scope[:1],
        src_tab=tab if local else project[0][0] if project else '',multiple=len(candidates)>1,
        area=float(area[0].replace(',','')) if area else None,
        date=field(r'\bdate\b'),thickness=field('loose'),tests=field('tests|report|density'),
        elevation=field(r'working el|\belev|\belevation|top el'),notes=field('remark|notes'),
        passes=field('passes'),source=local)


def compaction(rec):
    lab=r'^Proctor_D1557.*pdf'
    alt=r'^Proctor_D698.*pdf'
    field=r'^Field_Density.*pdf'
    spec=r'Spec_.*Earth_Moving.*pdf'
    m=Memo('Compaction acceptance calculation')
    sr,lr,ar,fr=[source(m,rec,k) for k in (spec,lab,alt,field)]
    contract=plain(rec.text(spec)).replace('−','-')
    text=plain(rec.text(lab))
    report=rec.text(field)
    pct=numeric(r'([\d.]+)% of the maximum dry density determined by ASTM D1557',contract)
    minus,plus=map(float,re.search(r'within ([-\d.]+)% to \+([\d.]+)% of the optimum moisture',contract).groups())
    gdmax=numeric(r'Maximum dry density \(.{1,20}?\) ([\d.]+) pcf',text)
    opt=numeric(r'optimum moisture content \(.{1,20}?\) ([\d.]+) %',text)
    legacy=plain(rec.text(alt))
    altpeak=numeric(r'Maximum dry density \(.{1,20}?\) ([\d.]+) pcf',legacy)
    altopt=re.search(r'optimum moisture content \(.{1,20}?\) ([\d.]+)\s*%',legacy,re.I)
    rowpat=r'^(FD-\d+)\s+([\d.]+)\s+(.+?)\s+Lift\s+(\d+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+(\w+)'
    readings=re.findall(rowpat,report,re.M|re.I)
    if not readings:raise ValueError('no field tests')
    result=[]
    failed=[]
    individual=[]
    departures=[]
    for tag,el,site,lift,d,w,reported,printed in readings:
        gd,moist=float(d),float(w)
        v=density_check(gd,moist,opt,gdmax,pct,minus,plus)
        ok=v['density'] and v['moisture']
        if not ok:failed.append(tag)
        side='dry' if moist<opt+minus else 'wet' if moist>opt+plus else 'within'
        margin=(moist-opt-minus if side=='dry' else opt+plus-moist if side=='wet'
                else min(moist-opt-minus,opt+plus-moist))
        individual.append([tag,f'{float(reported):.1f}% {printed.lower()}',
            f'{v["deficit"]:+.2f} pcf, '+('pass' if v['density'] else 'fail'),
            ('Pass' if v['moisture'] else 'Fail')+f', {abs(margin):.1f} pp {side}'])
        if not v['moisture']:departures.append(f'{tag} is {abs(margin):.1f} pp too {side}')
        result.append([tag+' '+lookup(r'Grid ([\w-]+)',site),f'{gd:g} pcf',f'{v["compaction"]:.2f}%',
            f'{moist:g}%',f'{v["deviation"]:+.1f} pp','Accept' if ok else
            'Reject '+('density' if not v['density'] else '')+(' moisture' if not v['moisture'] else '')])
    rate=numeric(r'one ASTM D6938 test per ([\d,]+) sf per lift',contract)
    floor=lookup(r'not fewer than (\w+) tests per lift',contract)
    minimum={'one':1,'two':2,'three':3,'four':4,'five':5}.get(floor,int(floor) if floor.isdigit() else 0)
    hours=numeric(r'field density reports within (\d+) hours',contract)
    historical=all(abs(100*float(r[4])/altpeak-float(r[6]))<=.11 for r in readings)
    direct=all(abs(100*float(r[4])/gdmax-float(r[6]))<=.11 for r in readings)
    curve=re.search(r'Borrow Source ([\w -]+? (?:Pit|Quarry|Borrow))\b',text,re.I)
    past=re.search(r'Sample Source ([\w -]+? (?:Pit|Quarry|Borrow))\b',legacy,re.I)
    code=re.search(r'\bSample ID ([\w-]+)',text)
    reports=[re.search(r'\bReport No[.: ]+([\w-]+)',x) for x in (text,legacy,plain(report))]
    identity=curve[1] if curve else 'issued source'
    if code:identity+=' / sample '+code[1]
    revision=('The historical D698 Method A denominator reproduces the reported percentages within field precision. '
              if historical and not direct else 'The percentages support the current reference. ' if direct else
              'The percentages cannot be reproduced from either issued curve. Investigate the original worksheets. ')
    m.add('Reference and acceptance limits',
          f'{sr} §§1.4 C, 2.1 D and 3.4 B/D require both criteria at each location. For the structural fill documented in '
          f'{lr}, ASTM D1557 Method C gives {gdmax:g} pcf and {opt:g}% optimum. The minimum dry density '
          f'{pct:g}% × {gdmax:g} pcf is {pct*gdmax/100:.3f} pcf, displayed as {pct*gdmax/100:.1f} pcf. '
          f'Moisture must lie between {opt+minus:.1f}% and {opt+plus:.1f}% inclusive '
          f'({minus:g} to {plus:+g} percentage points relative to optimum). Retain precision for comparison.',
          f'{lr} {reports[0][1] if reports[0] else ""} covers {identity}. Compare {ar} '
          f'{reports[1][1] if reports[1] else ""} at {altpeak:g} pcf'+
          (f' and {altopt[1]}% optimum' if altopt else '')+' for '+
          f'{past[1] if past else "the alternative source"}. {fr} §3 and §5. '+revision+
          'D698 differs in compactive effort, and a curve for another source is not transferable. '
          'Recompute from the original readings '
          'using the specified effort and placed source. Neither a density-only mark nor averaging is valid.')
    m.add('Individual observations',
          f'{fr} §5, lift {readings[0][3]}, elevation {readings[0][1]} ft. '
          'RC = 100 × measured dry density / laboratory maximum. Δw is measured moisture less optimum.',
          Grid(['Test / grid','Dry','RC','Water','Δw','Local result'],result,(1.25,1.15,1,1,1,1.6),(1,2,3,4)))
    m.add('Reconciliation with the issued report',
        f'The first column of results reproduces {fr}. The next two show the density margin above '
        f'{pct*gdmax/100:.3f} pcf and distance to the nearest moisture limit in percentage points (pp).',
        Grid(['Test','Reported density','Density margin','Water vs band'],individual,(1,1.7,1.85,1.95)),
        ('. '.join(departures)+'. ' if departures else '')+
        'Test results are point observations. A passing point does not release the lift.')
    fields=rec.matches(r'Fill_Placement.*Slab.*xlsx')
    info='Obtain the lift area and proof of source continuity. '
    complete=source_confirmed=False
    if fields and fields[0].path in rec.files:
        src=m.cite(fields[0].name)
        key='lift '+readings[0][3]
        if len(set(q[3] for q in readings))!=1:raise ValueError('split the work by lift')
        place=lift_record(rec.book(r'Fill_Placement.*Slab.*xlsx'),readings[0][3],
                          curve[1] if curve else None,reports[0][1] if reports[0] else None)
        source_confirmed=place['material']
        if place['row']:
            detail=f'{src} {place["tab"]}, row {place["row"]} identifies {key}'
            if place['date']:detail+=f' on {place["date"]}'
            if place['elevation']:detail+=f', top El. {place["elevation"]} ft'
            if place['thickness']:detail+=f', {place["thickness"]} in loose'
            if place['passes']:detail+=f', recorded passes {place["passes"]}'
            detail+='.'
            if place['tests'] and reports[2] and reports[2][1] in place['tests']:
                detail+=f' The field record links directly to {reports[2][1]} {fr}.'
            if source_confirmed:
                detail+=f' The {place["src_tab"]} source entry is {curve[1]}, matching {lr}.'
            if place['reference']:
                detail+=f' The log cites the same laboratory report {reports[0][1]} as {lr}.'
            if place['notes']:
                same=re.search(r'(?:no|without) (?:change|variation)|unchanged|same source',place['notes'],re.I)
                if same:detail+=' The lift notes indicate continuity. Verify it against delivery tickets.'
            m.add('Placement trace',detail,
                (f'Use {lr} for this lift under {sr} §§1.4 C and 2.1 D. ' if source_confirmed
                 else 'Confirm the placed source before treating this calculation as binding. ')+
                'Check haul tickets and variation in visual classification and gradation. '
                'Any material change needs its own D1557 Method C maximum and optimum before further acceptance.')
        if place['area'] and place['area']>0:
            area=place['area']
            count=max(minimum,math.ceil(area/rate))
            n=len(set(r[0] for r in readings))
            complete=count<=n
            info=(f'{src} {key}, {area:,.0f} sf. {area:,.0f} / {rate:g} = {area/rate:.3f}. '
                  f'Require {count} tests after rounding up and applying the floor. {n} distinct tests in {fr}. '+
                  ('The count is sufficient for the lift. ' if complete else 'The count falls short. '))
    classify=re.search(r'USCS Classification.{0,35}?\b(SW-SM|SM|SP-SM)\b',text)
    sieve=re.search(r'No\. 200.{0,40}?Percent Passing \(%\) ((?:[\d.]+ ){2,}[\d.]+)',text)
    upper=re.search(r'no more than ([\d.]+)% passing the No\. 200',contract,re.I)
    if classify and sieve and upper:
        passing=float(sieve[1].split()[-1])
        np_found=bool(re.search(r'Atterberg Limits.{0,38}Non.plastic',text,re.I))
        m.add('Borrow qualification',
            f'{lr} §3 identifies {classify[1]} with {passing:g}% passing No. 200, '
            f'compared with the {upper[1]}% ceiling in {sr} §2.1. '+
            ('The laboratory records non-plastic fines against the plasticity limit. ' if np_found else '')+
            'These describe the submitted specimen. Check gradation, oversize and deleterious material '
            'at placement and retain the source submittals and compaction plan under §1.5.')
    m.authority=m.sections[0][1][0]
    fieldtxt=plain(report)
    if 'direct transmission' in fieldtxt.lower():
        gauge=re.search(r'Calibration Date ([\d/]+)',fieldtxt)
        tested=re.search(r'Date Tested: ([\d/]+)',fieldtxt)
        issued=re.search(r'Date Issued: ([\d/]+)',fieldtxt)
        probe=re.search(r'Probe Depth ([\d.]+ in)',fieldtxt)
        daily=re.search(r'Standard Count \(Density\) ([\d,]+) Standard Count \(Moisture\) ([\d,]+)',fieldtxt)
        serial=re.search(r'Serial No\.? ([\w-]+)',fieldtxt)
        equipment=(f' Instrument {serial[1]}.' if serial else '')
        if daily:equipment+=f' Standard counts, density {daily[1]} and moisture {daily[2]}.'
        if gauge and tested and 'annual factory calibration' in fieldtxt.lower():
            age=(datetime.strptime(tested[1],'%m/%d/%Y')-datetime.strptime(gauge[1],'%m/%d/%Y')).days
            equipment+=f' {age} days since calibration against a stated annual interval.'
        m.add('Field method and documentation',
              f'{fr} {reports[2][1] if reports[2] else ""} records D6938 direct transmission'+
              (f' at {probe[1]} probe depth' if probe else '')+
              (f', gauge calibration dated {gauge[1]}' if gauge else '')+
              (', and a pre-test standard count within tolerance' if 'within manufacturer tolerance' in fieldtxt else '')+
              '.'+equipment+
              ' Verify the certificate, daily check timing, current radiation training and documented '
              'D6938 operator competence per §1.4 B. A PE signature alone does not establish these. '
              'Method and equipment evidence do not cure a reference error.',
              (f'Tested {tested[1]}, issued {issued[1]}. ' if tested and issued else '')+
              f'{sr} §§1.5 B and 3.7 B require daily submittals and issuance within {hours:g} h. '
              'Dates alone do not prove the elapsed hours. Check the transmittal and test timestamps. '
              'Location, lift, elevation and both raw readings are usable. Require a superseding report '
              'showing the actual material’s D1557 Method C maximum and optimum, both readings, corrected '
              'percent compaction, missing signed moisture deviation and a joint disposition at each point. '+
              ('The laboratory reports a density-only disposition and omits the moisture verdict. '
               'Its mark cannot serve as dual acceptance.' if 'accepted for density' in fieldtxt.lower() else ''))
    if 'proof-rolled' in contract and 'test strip' in contract:
        m.add('Construction evidence',
              f'{sr} §§1.6, 3.3 and 3.4 A. Require the witnessed proof-roll and written subgrade '
              'acceptance, acceptance of each underlying lift and the production test-strip record '
              'witnessed by the laboratory and owner’s representative engineer. Verify that source, '
              'water conditioning, thickness, equipment and minimum overlapping passes match the strip. '
              'Check hand compaction and thinner lifts at obstructions. A field test count cannot prove these steps.')
    for r in rec.matches(r'Pour_Readiness.*eml'):
        if r.path not in rec.files:continue
        note=plain(rec.text(r))
        if reports[2] and reports[2][1] in note:
            m.add('Contractor notification',
                  f'{m.cite(r.name)} relies on {reports[2][1]}. Reconcile the contractor’s '
                  'percentage claim against the table above. Even a true density claim cannot close '
                  'the moisture requirement or the owner’s hold point.')
    m.add('Coverage and release',
        f'{info}{sr} §3.7 A calls for max({minimum}, ceiling(lift area / {rate:g} sf)). '
        f'{len(readings)} readings can cover at most {rate*len(readings):g} sf, subject to location, '
        'source and lift identity. Confirm the test strip, loose thickness, material continuity and '
        'one governing determination per source and change. Preserve the gauge checks and D6938 mode.',
        (f'{sr} §3.7 C also applies to the whole lift where the reported denominators belong to '
         'another material. Rework the lift before cover. Correcting arithmetic alone is insufficient. '
         if historical and not direct else '')+
        'Under §3.8 protect accepted work from traffic, water and freezing. Rework and retest disturbed areas.',
        (f'Withhold the lift. Local failures at {", ".join(failed)}. Under §§3.4 C and 3.7 C require '
         'contractor-funded scarification, moisture conditioning and recompaction or replacement, and '
         'laboratory retest of the affected areas. Reconcile the reference for the entire lift. Require '
         'both criteria at each retest and corrected, accepted evidence before the next lift or slab.'
         if failed else 'Accept the readings subject to traceability and verification of complete coverage.'))
    track=register(rec,m,'accept or reject.*compaction')
    if track:
        document_dates(rec,m)
        m.meta=[('To',track['to']),('From',track['owner']),('Date',m.dates.get(rec.one('Verification_Register.*xlsx').name,track['date']))]
        m.subject=f'{track["item"]}   /   Structural fill, lift {readings[0][3]}'
        notice(m,rec,track)
    m.purpose='Determine whether the slab-on-grade lift is ready for cover under the issued earth-moving specification.'
    m.decision=(f'REJECT AND HOLD LIFT {readings[0][3]}. '+', '.join(failed)+' do not meet the combined requirements. '
        'The contractor must rework and retest before cover. Obtain a corrected field report and '
        'written verification before release.' if failed else
        'All readings meet both numerical limits. '+('Recommend acceptance subject to the records checks.'
              if direct and complete and source_confirmed else 'Withhold release pending reference, record and coverage checks.'))
    m.fixed_review=True
    document_dates(rec,m)
    return m
