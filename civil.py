"""Measured storm-drain pay items and spillway consistency checks. Never alters the original estimate."""
from decimal import Decimal as D, ROUND_CEILING, ROUND_HALF_UP
from collections import defaultdict
from types import SimpleNamespace
import re
import math
from recordset import plain,lookup,pages,number
from office import Memo,Grid


def dec(v):return D(str(v).replace(',',''))
def value(pattern,s):return dec(lookup(pattern,plain(s)))
def cent(q):return q.quantize(D('1.'),rounding=ROUND_HALF_UP)
def up(q):return q.to_integral_value(rounding=ROUND_CEILING)
def usd(q):return f'({-q:,.2f})' if q<0 else f'{q:,.2f}'
def asqty(q):return f'{q:,.4f}'.rstrip('0').rstrip('.')


def sources(rec,ins):
    def take(name):
        q=rec.one(name)
        return rec.text(q)
    est=rec.book('Ph3_Engineers_Estimate')
    cover={q[1]:q[2] for q in est['Cover'] if q[1] and q[2]}
    project=cover['Project']+'  /  '+cover['Job Number']
    meta=[('Organization',cover['Prepared By']),('To',cover['Prepared For']),
          ('From',cover['Principal-in-Charge (Sealed By)']+'  •  for signature'),
          ('Date',lookup(r'dated (\d+/\d+/\d{4})',plain(ins)))]
    pageset=plain(take('Ph3_Improvement_Plans'))
    sheets={int(n):text for n,text in re.findall(r'SHEET C-(\d+) — (.*?)(?=SHEET C-\d+ — |$)',pageset)}
    hgl=rec.book('Ph3_StormDrain_HGL')
    return SimpleNamespace(estimate=est,project=project,meta=meta,sheets=sheets,hgl=hgl,cover=cover)


def measures(p):
    """Use structure type, diameter and rim-to-outlet differences, never a count of all scheduled nodes."""
    c=p.sheets[8]
    pat=(r'\b(S-\d+) (.{2,58}?) (\d+\+\d+\.\d+) ([\d,.]+) (?:—|[\d,.]+) ([\d,.]+) (\d+)″ RCP [ES]')
    rows=[]
    for node,kind,station,rim,inv,dia in re.findall(pat,c):
        rows.append(SimpleNamespace(node=node,kind=kind,station=dec(station.replace('+','')),
                                    rim=dec(rim),inv=dec(inv),depth=dec(rim)-dec(inv),diam=int(dia)))
    reaches=[r for r in p.hgl['Pipe Schedule'] if re.fullmatch(r'R\d+',str(r[0]))]
    if len(reaches)!=len(rows) or not rows:raise ValueError('station reconciliation')
    lengths=defaultdict(D)
    for i,(r,q) in enumerate(zip(reaches,rows)):
        if r[1]!=q.node or int(r[4])!=q.diam:raise ValueError('upstream structure mismatch')
        if i+1<len(rows):
            if rows[i+1].node!=r[2] or abs(rows[i+1].station-q.station-dec(r[3]))>D('.01'):
                raise ValueError('reach continuity')
        lengths[q.diam]+=dec(r[3])
    return rows,reaches,lengths


def rates(doc):
    records={}
    section=plain(doc).split('SECTION 2 — STORM DRAIN')[-1].split('SECTION 3 —')[0]
    for m in re.finditer(r'\b(2\.\d{2}) ([^$]{3,100}?) (EA|SY|LF|CY|LS|VF) (Actual[^$]*?)?\$([\d,.]+)',section):
        k,name,u,actual,price=m.groups()
        records[k]=SimpleNamespace(name=name,unit=u,price=dec(price.rstrip('.')),actual=bool(actual))
    return records


def bond(rec,ins):
    p=sources(rec,ins)
    m=Memo('Storm drain and detention',p.project+'  /  Section 2 bond reconciliation',p.meta)
    if p.cover.get('Client Contact'):
        m.meta=[(k,v+'   •   Attn. '+p.cover['Client Contact'] if k=='To' else v) for k,v in m.meta]
    cit=[m.cite(rec.one(x).name) for x in ('Ph3_Engineers_Estimate','Ph3_Improvement_Plans','Ph3_StormDrain_HGL','CC_Unit_Cost')]
    plan,hgl=p.sheets,p.hgl
    old={str(a):(desc,dec(num),u,dec(v),dec(cost)) for a,desc,num,u,v,cost in p.estimate['Estimate']
         if re.fullmatch(r'2\.\d{2}',str(a))}
    schedule=rec.text('CC_Unit_Cost')
    prices=rates(schedule)
    effective=lookup(r'Effective Date: ([\d/]+)',plain(schedule))
    qty={k:v[1] for k,v in old.items()}
    notes={k:'C-6 / C-9. No applicable takeoff dimension. Carry.' for k in old}
    unc={}
    for k in old:
        if k not in prices:
            unc[k]='No matching pay item. Retain the allowance and obtain a basis before release.'
            notes[k]='C-8. Existing stub tie and adjustments.'
        elif prices[k].actual:
            notes[k]=f'C-9. Actual. Existing extension retained against {usd(prices[k].price)} minimum.'
    structures,reaches,lens=measures(p)
    mh=[q for q in structures if 'manhole' in q.kind.lower()]
    inlet=[q for q in structures if 'curb inlet' in q.kind.lower()]
    idin=int(12*value(r'manholes are (\d+)-foot',plan[8]))
    code=next(k for k,r in prices.items() if re.search(r'manhole, '+str(idin)+r'-inch',r.name,re.I))
    lim=value(r'depth ≤ (\d+) ft',prices[code].name)
    extra=next(k for k,r in prices.items() if 'additional depth' in r.name)
    dif=sum(max(D(0),q.depth-lim) for q in mh)
    oldmh=next(k for k,v in old.items() if 'storm drain manhole' in v[0].lower())
    if oldmh!=code:
        qty[oldmh]=D(0)
        notes[oldmh]=f'C-8. Replace with {code}. Exclude inlet-only structures.'
    qty[code]=D(len(mh))
    notes[code]=f'C-8. {idin} in ID, including combination structures. Up to {lim} ft.'
    if dif:
        qty[extra]=dif
        notes[extra]=f'C-8. Net vertical feet deeper than {lim} ft. See depth sheet below.'
    it=lookup(r'Curb inlets are Type (\w+)',plan[8])
    ck=next(k for k,r in old.items() if r[0].lower().startswith('catch basin'))
    match=[k for k,r in prices.items() if 'Type '+it in r.name and 'basin' in r.name.lower()]
    if match:
        qty[ck]=D(0)
        qty[match[0]]=D(len(inlet))
        notes[match[0]]=f'C-8. Type {it}.'
    else:
        unc[ck]=f'{len(inlet)} Type {it} curb inlets shown on C-8. No exact scheduled inlet. Retain the original amount, not a substituted type.'
        notes[ck]=f'C-8. Type {it} scope unpriced. Preserve carry.'
    # Derive length from grade, separately from the incoming trunk.
    out=plan[9].split('Detail — Outlet Control Structure')[-1]
    pipe=int(value(r'(\d+)″ RCP downstream',out))
    invert=value(r'invert at headwall face ([\d,.]+)′',out)
    stub=value(r'invert at existing stub ([\d,.]+)′',plan[9])
    grade=value(r'sloped at ([\d.]+)% to shared',out)
    exit_length=(invert-stub)*100/grade
    if exit_length<=0:raise ValueError('outfall grade')
    lens[pipe]+=exit_length
    for diameter,length in lens.items():
        key=next(k for k,r in prices.items() if r.name.startswith(str(diameter)+'-inch RCP'))
        qty[key]=up(length)
        notes[key]=f'C-8 / HGL. {asqty(length)} LF net, rounded by size.'
        if diameter==reaches[-1][4]:
            notes[key]=f'C-8 + C-6 / HGL. Includes Line B, {reaches[-1][3]} LF. Total {asqty(length)} LF.'
        if diameter==pipe:notes[key]=f'C-9. ({invert} − {stub}) ft / {grade}% grade. New downstream run.'
    earth=next(k for k,r in old.items() if 'basin excavation' in r[0].lower())
    acft=value(r'Phase 3 detention allocation: ([\d.]+) acre-feet',plan[9])
    # Distinguish the hydraulic volume from the larger geometric excavation proxy.
    structural=re.search(r'([\d.]+)\s+\(structural volume\)',plan[9],re.I)
    if structural:
        prism=dec(structural[1])
        if prism<acft:raise ValueError('check stage-volume table')
        qty[earth]=prism*43560/27
        notes[earth]=f'C-9. Full berm prism {prism} ac-ft × 43,560 / 27. C-6 storage alone is {acft} ac-ft.'
    elif 'ac-ft allocation' in old[earth][0]:
        qty[earth]=acft*43560/27
        notes[earth]=f'C-6 / C-9. {acft} ac-ft × 43,560 / 27. Allocation proxy pending full section.'
    rip=next(k for k,r in old.items() if 'riprap' in r[0].lower())
    apron=re.search(r'Downstream apron: ([\d.]+)′ × ([\d.]+)′ grouted rip-rap, D50 = (\d+)″',plan[9])
    area=dec(apron[1])*dec(apron[2])/9
    ramp_w=value(r'Ramp width (\d+)′',plan[9])
    ramp_g=value(r'Ramp width .+?longitudinal grade ([\d.]+)%',plan[9])
    ht=value(r'Top of berm elevation: ([\d,.]+)′',plan[6])-value(r'Basin bottom elevation: ([\d,.]+)′',plan[6])
    notes[rip]='C-6 / C-9. Preserve riprap carry. Grouted apron has no exact match.'
    unc[rip]=(f'C-9 apron {apron[1]} × {apron[2]} ft = {area:.3f} SY. Grouted D50 {apron[3]} in differs from '
              'plain filter-fabric rock and from the larger scheduled grouted class. C-6 outfall blanket has no separate dimensions.')
    unc['Ramp']=(f'C-6 / C-9. {ramp_w} ft wide, {ht} ft fall, {ramp_g}% grade. Projected {ramp_w*ht*100/(9*ramp_g):.2f} SY. '
                 'Aggregate only. The scheduled access ramp includes asphalt. No new price.')
    unc['Surface']=(f'C-9. Articulated block over geotextile, {value(r"Weir length: (\d+)′",plan[9])} ft '
                    f'by {value(r"Weir width: (\d+)′",plan[9])} ft. Gate and maintenance path also lack matching '
                    'Section 2 units. No new allowance.')
    totals=[]
    for k in sorted(qty):
        desc,n,u,price,v=old.get(k,('',D(0),prices[k].unit if k in prices else '',D(0),D(0)))
        preserve=k in unc or prices[k].actual
        rate=price if preserve else prices[k].price
        extension=v if preserve else cent(qty[k]*rate)
        totals.append((k,u,n,qty[k],price,rate,v,extension,notes[k]))
    before=sum(r[6] for r in totals)
    corrected=sum(r[7] for r in totals)
    delta=corrected-before
    summary={r[1]:dec(r[2]) for r in p.estimate['Summary'] if isinstance(r[2],(int,float))}
    old_cons=summary['Construction Subtotal']
    if before!=summary['Storm Drain and Detention']:raise ValueError('baseline subtotal')
    extra9=sum(v for k,v in summary.items() if 'lump sum allowance' in k.lower())
    original=next(v for k,v in summary.items() if 'ESTIMATE' in k and 'TOTAL' in k)
    quantum=value(r'rounded up to the next \$([\d,]+)',p.cover['Rounding Convention'])
    cons=old_cons+delta
    bond=up((cons+extra9)/quantum)*quantum
    if up((old_cons+extra9)/quantum)*quantum!=original:raise ValueError('bond basis')
    m.decision=(f'Hold broker issue pending the unmatched scope below. Move Section 2 from \x24{usd(before)} to '
                f'\x24{usd(corrected)}, a change of \x24{usd(delta)}. The revised rounded performance bond is '
                f'\x24{bond:,.0f}. All other sections and the agreed allowances are unchanged. '
                'These figures keep each unmatched amount already carried.')
    if sum(t-v for k,u,n,q,pr,r,v,t,note in totals)!=delta:raise ValueError('item bridge')
    m.add('Pay-item reconciliation in USD',
          f'Estimate and Summary {cit[0]}. Sheet references are to {cit[1]}. Pipe Schedule {cit[2]}. '
          f'Unit prices effective {effective} {cit[3]}. Round each extended amount to the dollar, prices to cents. '
          'Parentheses denote deductions. A zero prior quantity identifies a new item. '
          'Extend unrounded quantities except whole-foot pipe and display quantities to four decimals.',
          Grid(['Sheet','Change','Pay item','Net USD'],
               [(note.split('.')[0],k,prices[k].name if k in prices else old[k][0],usd(t-s))
                for k,u,n,q,v,w,s,t,note in totals if n!=q or v!=w],(1,.7,3.8,1.3),(3,)),
          Grid(['Item','Unit','Old qty','New qty','Old rate','New rate','New USD','Δ USD'],
               [(k,u,asqty(n),asqty(q),usd(v),usd(w),usd(t),usd(t-s)) for k,u,n,q,v,w,s,t,_ in totals],
               (.61,.48,.84,.93,.97,.97,1.14,1.06),(2,3,4,5,6,7)),
          Grid(['Item','Prior USD','Sheet and measurement basis'],
               [(k,usd(v),note) for k,*_,v,e,note in totals],(.68,1.18,5.1),(1,)))
    m.add('Bond bridge',
          Grid(['Component','USD','Basis'],[
              ('Section 2 before',usd(before),'Estimate carry'),('Net correction',usd(delta),'Sum of line changes'),
              ('Revised Section 2',usd(corrected),'Refooted line extensions'),
              ('Other construction',usd(old_cons-before),'Sections 1 and 3–8 locked'),
              ('Revised construction',usd(cons),'Before allowances'),('Section 9',usd(extra9),'Agreed lump sums, Addendum 1'),
              ('Unrounded estimate',usd(cons+extra9),'Include existing cents once'),
              ('Rounded bond',usd(bond),f'§12.02, up to next USD {quantum:,}'),
              ('Change from posted basis',usd(bond-original),f'Original USD {original:,.0f}')],(2,1.55,3.3),(1,)))
    m.add('Station and depth check',
          f'Use the outgoing invert, not the incoming invert or hydraulic grade. The {len(mh)} manholes include '
          'the combined manhole and curb-inlet stations. Manhole prices already include frame, cover and base. '
          'Sum excess footage without per-structure upward rounding. The whole-foot instruction applies to pipe.',
          Grid(['C-8','Rim ft','Out ft','Depth ft','Extra VF','Facility'],
               [(r.node,f'{r.rim:.2f}',f'{r.inv:.2f}',f'{r.depth:.2f}',f'{max(r.depth-lim,D(0)):.2f}' if r in mh else '—',r.kind)
                for r in structures],(.62,.85,.85,.78,.78,2.4),(1,2,3,4)),
          'Pipe length follows the sum of scheduled reaches within each pay size, independently checked against '
          'station differences. The existing downstream stub itself is excluded.',
          Grid(['Diameter','HGL reaches','Length calculation','Bill LF'],
              [(f'{diameter} in',', '.join(r[0] for r in reaches if r[4]==diameter) or 'C-9 outlet',
                ' + '.join(asqty(dec(r[3])) for r in reaches if r[4]==diameter)+
                ((' + ' if any(r[4]==diameter for r in reaches) else '')+asqty(exit_length)
                 if diameter==pipe else '')+' = '+asqty(n),
                asqty(up(n))) for diameter,n in sorted(lens.items())],(1,1.75,3.75,.85),(3,)))
    if structural:
        m.add('Excavation measurement',
            f'C-9 gives {prism} ac-ft at the top of the berm. The {acft} ac-ft allocation in C-6 '
            f'ends at design water level and omits the upper {prism-acft} ac-ft. Use the complete '
            f'structural volume as the plan-based bonding quantity for {earth}, '
            f'{qty[earth]:,.4f} CY. The storage portion alone is {acft*43560/27:,.4f} CY. '
            'This is a gross basin volume. Obtain pregrade surfaces for a net construction cut. '
            'Do not separately add side slopes, freeboard storage or downstream trench excavation.')
    standalone=[s.node for s in inlet if s not in mh]
    paired=[s.node for s in inlet if s in mh]
    m.add('Counting boundaries',
          f'C-8 shows {len(inlet)} curb openings. Inlet only at {", ".join(standalone)}. '
          f'Inlet with junction manhole at {", ".join(paired)}. '
          'Count the manhole at the joint locations. A shared location does not establish a grated combination inlet. '
          'Do not apply another inlet type’s additional depth rate.',
          f'C-6 and C-9 show the same outlet structure. Keep the Actual amount once, including plate, '
          f'rack and outlet headwall. The {pipe} in discharge pipe is a distinct reach. '
          'The top-of-berm dimensions give no fence alignment. The ramp gate is a separate detail. '
          'No separate junction body volume or drop-inlet stationing is given.')
    m.add('No matching Section 2 rate',
          Grid(['Item','Disposition'],list(unc.items()),(.84,6.1)),
          'Apply §12.04 and the schedule preface to the unmatched items. Obtain three qualified '
          'subcontractor quotes or an executed prime contract dated within 90 days of submittal. '
          'Obtain prior Development Review acceptance and use the higher price where applicable. '
          'Retain the Addendum 1 §§11.05–11.07 statement on agreed lump sums and owner-carried item 11.02. '
          'Return the reconciled schedule for signature before any issue to the broker.',
          'Signature for release   __________________________    '+p.cover['Principal-in-Charge (Sealed By)'])
    m.anchors=[usd(corrected),usd(bond)]
    m.fixed_review=True
    return m



def routed_peak(text):
    rows=re.search(r'D-1\. Routed Results.*?Phase 3 ([\d.]+) ([\d.]+) ([\d.]+) Site Total ([\d.]+) ([\d.]+) ([\d.]+)',plain(text))
    if not rows:raise ValueError('routing summary')
    return tuple(map(dec,rows.groups()))


def head_sensitivity(head,loss):
    """Relative flow loss at a fixed coefficient and width, for a reduction in overtopping depth."""
    if not head>0 or not 0<=loss<=head:raise ValueError('invalid head interval')
    fraction=(head-loss)/head
    return 1-fraction*fraction.sqrt()


def spillway(rec,ins):
    p=sources(rec,ins)
    m=Memo('Emergency spillway review',p.project+'  /  G-4 and C-9 design disposition',p.meta)
    plans,qa,master,hyd,hgl,prior,accept,comments,prelim=[m.cite(rec.one(x).name) for x in
       ('Ph3_Improvement_Plans','Ph3_QAQC','Master_Drainage','Ph3_Hydrology','Ph3_StormDrain_HGL','Ph2_Comments_',
        'FCD_MDS','1stReview_Comments','Ph3_Detention_Calc')]
    c,n=p.sheets[6],p.sheets[9]
    letter=plain(rec.text('FCD_MDS'))
    study=plain(rec.text('Master_Drainage'))
    comments_text=plain(rec.text('1stReview_Comments'))
    stage=study.split('D-2. Phase 3 Basin')[-1]
    flow,out,req,full,cap,alloc=routed_peak(study)
    def stage_row(label):
        nums=re.search(r'([\d,]+\.\d+) ([\d.]+) ([\d.]+|—) '+label,stage)
        if not nums:raise ValueError('missing stage row')
        return [dec(x) if x!='—' else None for x in nums.groups()]
    wl,stored,released=stage_row('100-yr WSEL')
    crest,pond,rating=stage_row('Emergency spillway crest')
    berm,maximum,_=stage_row('Top of berm')
    if not (berm>crest>wl and released==out and stored==req):raise ValueError('rating check')
    minimum=value(r'Freeboard shall be a minimum of ([\d.]+) ft',rec.text('Ph2_Comments_'))
    expected=value(r'100-year water surface elevation: ([\d,.]+)′',c)
    if expected!=wl or crest!=value(r'weir crest elevation ([\d,.]+)′',c):raise ValueError('plan difference')
    net=berm-crest
    delta=crest-wl
    values=[(x[0],x[1]) for x in rec.book('Ph3_Hydrology')['Peak Flows'] if type(x[1]) in (int,float)]
    check=dec(next(x[1] for x in values if 'combined' in x[0].lower()))
    naive=dec(next(x[1] for x in values if 'arithmetic' in x[0].lower()))
    future=rec.book('Ph3_Detention_Calc')['Detention Sizing']
    area=next(str(x[1]).split(' ac')[0] for x in future if 'Composite tributary area' in str(x[0]))
    ultima=[r for r in p.hgl['Pipe Schedule'] if re.fullmatch(r'R\d+',str(r[0]))][-1]
    if flow!=check or check!=dec(ultima[7]):raise ValueError('peak flow conflict')
    width=value(r'Weir length: ([\d.]+)′',n)
    length=value(r'Weir width: ([\d.]+)′',n)
    toe=value(r'to natural grade beyond the berm at elevation ([\d,.]+)′',n)
    hglinput=plain(rec.text('Ph3_StormDrain_HGL'))
    tail=value(r'outfall invert at S-\d+ is ([\d,.]+) ft',hglinput)
    sensitivity=value(r'HGL rises <= ([\d.]+) ft',hglinput)
    row=next(r for r in p.hgl['HGL Summary'] if r[0]==ultima[1])
    split=plain(n.split('Detail — Emergency Spillway')[-1])
    conflicts=re.findall(r'([\d.]+)′ above (?:the )?100-year water surface',split)
    apron=re.search(r'Downstream apron: ([\d.]+)′ × ([\d.]+)′ grouted rip-rap, D50 = (\d+)″',n)
    side=lookup(r'Emergency spillway on (\w+) berm',c)
    route=lookup(r'flow spreads to (.{15,145}?gutter line)\.',split)
    note=lookup(r'G-4 (.{12,448}?) G-5',comments_text).casefold()
    required=[item for key,item in [('detail','a dimensioned section'),
               ('calculation','the hydraulic calculation'),('freeboard','the elevation margin'),
               ('erosion','an erosion control check')] if key in note]
    if not required:raise ValueError('review scope unresolved')
    exceed=lookup(r'Design overflow discharge \((.{8,105}?)\)',n)
    cap2=value(r'Q100 ≤ ([\d.]+) cfs',letter)
    if cap!=cap2:raise ValueError('outfall discrepancy')
    m.decision=(f'Do not close G-4 on the current C-9. The accepted event leaves {berm-wl:.2f} ft to the berm but '
                f'only {delta:.2f} ft to the crest. The section, emergency routing and downstream protection are '
                'not demonstrated. Return for a coordinated revision. No master amendment is triggered by correcting '
                'dimensions and documenting the existing accepted design alone. Hold any change to the routing '
                'basis for District review before it is adopted.')
    m.add('Closure test',
        f'To close G-4 in {comments}, link the detail to '+', '.join(required)+'. The cross-reference checklist '
        f'{qa}, items 27–28, records presence and consistency of Detail 4/C-9 and the basin section. It does '
        f'not establish discharge capacity or erosion resistance. In the previous review {prior}, G-3 required '
        f'a dimensioned minimum {minimum:.2f} ft above the design HGL. Prior closure by annotation is a drafting '
        'precedent. It supplies no emergency capacity check for this phase.',
        Grid(['Vertical control','Elevation, ft','Storage, ac-ft','Outlet, cfs','Source'],
             [('Routed design WSEL',f'{wl:.2f}',f'{stored:.2f}',f'{released:.1f}',master+' App. D-2'),
              ('Spillway crest',f'{crest:.2f}',f'{pond:.2f}',f'{rating:.1f}',master+' App. D-2'),
              ('Berm',f'{berm:.2f}',f'{maximum:.2f}','Unreported',master+' App. D-2')],
             (1.7,1.3,1.15,1,1.3),(1,2,3)),
        f'Dimension all three differences from the elevations on C-6 and C-9 {plans}. The two published crest '
        f'offsets ({", ".join(x+" ft" for x in conflicts)}) are inconsistent with subtraction. Use '
        f'{crest} − {wl} = {delta:.2f} ft. The crest-to-berm head is {berm} − {crest} = {net:.2f} ft. '
        f'The total {berm-wl:.2f} ft exceeds the design freeboard minimum by {berm-wl-minimum:.2f} ft. '
        f'The reserve to crest is {pond-stored:.2f} ac-ft and the further reserve to berm is '
        f'{maximum-pond:.2f} ac-ft. Neither counts toward required {req} ac-ft or constitutes a discharge rate.')
    # The ideal critical-flow coefficient bounds a rectangular broad crest with negligible approach head.
    g=D('32.174')
    ideal=(g*(D(2)/3)**3).sqrt()
    def capacity(coef,head):return coef*width*head*head.sqrt()
    def needed(q,coef):return ((q/(coef*width)).ln()*D(2)/3).exp()
    def opening(q,coef):return q/(coef*net*net.sqrt())
    seq=[]
    for coef in [D('2.6'),D('3.0'),ideal]:
        q=capacity(coef,net)
        seq.append((f'{coef:.4f}',f'{q:.3f}',f'{q/width:.3f}',f'{needed(flow,coef):.3f}',
                    f'{opening(flow,coef):.2f}',f'{needed(flow-rating,coef):.3f}'))
    m.add('Capacity bounds and missing routing',
       f'C-9 {plans} calls for a {width} ft crest across flow and a {length} ft crest in the flow direction. '
       'For a broad crest use Q = C L H^(3/2), in cfs, feet and seconds. Ignoring approach velocity, '
       'submergence and end contraction, ideal critical depth is 2H/3 and C = √[g(2/3)³], with '
       f'g = {g} ft/s². The other coefficients are sensitivity assumptions in ft^0.5/s, not adopted manual values. '
       f'With the {wl} ft design surface below the crest, spillway flow is zero. At the {crest} ft crest, '
       f'{rating} cfs in D-2 is the principal outlet rating, not emergency discharge. At the berm, H = {net:.2f} ft '
       'uses up all remaining freeboard. Results below retain precision through the final operation.',
       Grid(['C','Q at berm, cfs','q, cfs/ft','Blocked H, ft','Blocked L, ft','Residual H, ft'],
            seq,(.74,1.18,1,1.18,1.18,1.18),(0,1,2,3,4,5)),
       f'If 1 inch of this head is kept as freeboard instead, capacity falls by '
       f'{100*head_sensitivity(net,D(1)/12):.2f}% at fixed width and coefficient. '
       'The ratio is (remaining head / original head) raised to 3/2. This sensitivity case is '
       'illustrative only. The design check must use the required freeboard and routed stage.'
       if net>D(1)/12 else 'The remaining head is no greater than one inch.',
       f'With the principal outlet blocked, use {flow} cfs as a conservative comparative inflow only. '
       f'The ideal head would put the surface at {crest+needed(flow,ideal):.3f} ft, '
       f'{crest+needed(flow,ideal)-berm:.3f} ft above the berm. The last column credits {rating} cfs and '
       f'tests the residual {flow-rating} cfs. Even at ideal critical flow this proxy needs '
       f'{opening(flow-rating,ideal):.2f} ft of crest at zero residual freeboard. These are stress tests, '
       'not design widths. Inflow and outlet peaks are not coincident. The stage-outflow curve above the crest '
       'is missing and the blocked-flow case is an assumption.',
       f'{hyd} Peak Flows and {master} D-1 report {flow} cfs after timing, versus {naive} cfs arithmetic. '
       f'The 100-year, 6-hour peak checks conveyance. The 100-year, 24-hour event controls storage. '
       f'C-9 calls for a {exceed}. The preliminary worksheet {prelim} assumes {area} ac composite tributary '
       'area. Do not mix it into the accepted routing. Obtain the actual exceedance hyetograph and inflow hydrograph, '
       'adopt the applicable RFCD manual criteria and coefficient, test blockage and downstream submergence, '
       'and route dS/dt = I − Qout − Qspill through the combined stage curves. Report peak stage, residual '
       'freeboard, peak bypass, duration and mass closure. Show both full and blocked outlet behavior.')
    crown=tail+dec(ultima[4])/12
    m.add('Tailwater and receiving path',
       f'{hgl} Inputs and Pipe Schedule {ultima[0]} show {ultima[3]} ft of {ultima[4]} in pipe into '
       f'{ultima[2]} at {tail:.2f} ft invert. Crown {crown:.2f} ft is submerged by {wl-crown:.2f} ft at '
       f'design and {crest-crown:.2f} ft at crest. A free-outlet statement conflicts with the Inputs exit loss. '
       f'At {ultima[1]} the tabulated {dec(row[4]):.2f} ft HGL plus the reported rise of at most '
       f'{sensitivity} ft gives {dec(row[4])+sensitivity:.2f} ft, leaving at least '
       f'{dec(row[2])-dec(row[4])-sensitivity:.2f} ft to rim. This sensitivity ends at first spill, below any '
       'positive spillway head. Re-run the backwater and energy grade check to the routed extreme stage. '
       'The pipe worksheet clearance criterion does not govern basin freeboard.',
       f'Follow overflow from the {side} berm via the armored apron to the {route} (C-9 {plans}). '
       'This is a surface bypass of the west outlet and shared stub. Trace the receiving gutter to a legal '
       'downstream discharge. Confirm grades, swale and street spread, depth, velocity, erosion, right to '
       'discharge and exposure of lots and traffic. No downstream conveyance after the gutter is established '
       'by this detail. Show easement, access and HOA maintenance responsibilities.')
    m.add('Redline instructions and amendment boundary',
       f'Place the plan and longitudinal section through the crest on C-9, cross-referenced to C-6. Show '
       f'the {width} × {length} ft control, datum, transitions, flow arrows and all vertical checks above. '
       f'Detail the block mat, filter, anchorage, crest cutoff, embankment compaction, flank returns and toe key. '
       f'The C-9 callout is {apron[1]} × {apron[2]} ft grouted rock, D50 {apron[3]} in to '
       f'elevation {toe:.2f} ft. The drop is {crest-toe:.2f} ft. Bound impact velocity from elevation '
       f'alone at √(2gΔz) = {(2*g*(crest-toe)).sqrt():.2f} ft/s before losses. Reconcile orientation, '
       'slopes, rock thickness and gradation, geotextile, drainage, cutoff depths, scour and tailwater. '
       'Size the energy dissipation, side protection and runout from routed unit discharge and hydraulic jump '
       'or tractive stress. Tie to SD-402 and show a non-eroding transition to the swale. A plan rectangle '
       'and nominal stone size cannot establish apron adequacy.',
       f'Basin note per the accepted study {master} §§4–7, Appendix D and District acceptance {accept}. '
       f'Retain Phase 3 allocation {req} ac-ft within {alloc} ac-ft site storage. The {cap} cfs '
       '100-year cap applies once to the whole shared outfall. Do not reserve a phase share or treat that '
       f'cap as a spillway inflow. The routed {released} cfs is a result, not an entitlement. The present '
       'documentation correction leaves those conditions fixed. A changed storage-indication input, routing '
       'or hydrologic method, accepted allowance, allocation, tributary area, impervious cover, boundary, '
       'facility location or rerouted bypass requires District re-review and formal acceptance of an amendment '
       'before phase approval. Obtain written concurrence on any dimensional redesign before release.')
    m.anchors=[f'{delta:.2f} ft',f'{net:.2f} ft',f'{flow} cfs']
    m.review_questions=[('QA disposition',rec.text('Ph3_QAQC')[-3000:]+' '+comments_text[:3800],
         'Provide one concise action to close the review log and identify the checklist rows to reopen. '
         'Leave this issue open pending calculations and drawings.')]
    return m
