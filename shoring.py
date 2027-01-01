"""Independent water, load-path and geometric screens for tied excavations."""
import math
import re
from office import Grid,Memo
from recordset import plain,numeric,number,lookup
from ground import document_dates,register


def plug(formation,base,piezo,soil,water,area,minimum,factor=1):
    if min(formation-base,soil,area,water,minimum,factor)<=0:raise ValueError('plug geometry')
    weight=(formation-base)*soil
    pressure=water*max(0,piezo-base)
    return dict(p=pressure,w=weight,fs=factor*weight/pressure if pressure else math.inf,
                gap=(minimum*pressure-factor*weight)*area/1000,
                max_head=base+factor*weight/(minimum*water),t=(formation-base))


def head_diagram(head,level,toe):
    """Resultant and arm above toe for a unit-gradient triangle, no hidden pressure offset."""
    if toe>level:raise ValueError('toe')
    h=max(0,head-level)
    return .5*h*h,level-toe+h/3


def coordinate(row,angle,run):
    return row-run*math.sin(math.radians(angle))


def evaluate(rec,request):
    m=Memo('Tied wall and excavation release')
    def take(name):
        q=rec.one(name)
        m.cite(q.name)
        return rec.text(q)
    wall=take('31.SH.*Shoring.*Rev1')
    gw=take('Boring.Logs')
    dewater=take('31.DW.*Dewatering')
    basis=take('Design.Basis.*(?:pdf|docx)')
    report=take('Geotechnical.Investigation')
    obs=take('Field.Observation.*Groundwater')
    plan=take('S.101.*Found')
    join=take('S.201.*Found')
    driven=take('Pile.Installation')
    track=register(rec,m,'plant.room shoring')
    if not track:raise ValueError('no register identity')
    m.subject=track['item']+'   /   Plant-room shoring, current revision'
    from_name=lookup(r'under my name, ([^,]+),',request)
    to=lookup(r'addressed to ([^,]+),',request)
    m.meta=[('To',to),('From',from_name),('Date',track['date'])]
    v=plain(wall)
    case=lookup(r'Block ([A-Z]) .{0,2}lant.Room',v)
    key=lookup(r'letter ([\w-]+)',request)
    letter=[k for k in rec.items if re.search(re.escape(key)+r'|SH.*Shoring.*Rev.?2|shor.*supple|supple.*shor',k.name,re.I)]
    if not letter:
        letter=[q for q in rec.items if q.path.count('/')==2 and re.search(r'\.(pdf|docx)$',q.name,re.I)
                and not re.search('template|blank',q.name,re.I)]
    excerpt=''
    ref=''
    for f in letter:
        if f.path not in rec.files:continue
        txt=rec.text(f)
        if re.search('shoring|'+re.escape(key),txt,re.I):
            label=m.cite(f.name)
            if key.lower() in (f.name+' '+txt).lower():
                excerpt+=txt+'\n'
                ref=label
    scope=plain(report)
    formation=numeric(r'Subgrade elevation: El\. ([\d.]+)\.',plain(plan))
    toe=numeric(r'Elev_toe El\. ([\d.]+) ft',v)
    anchor=numeric(r'Elev_tb El\. ([\d.]+) ft',v)
    h=numeric(r'Retained height H = ([\d.]+) ft',v)
    length,width=map(float,re.search(r'plan dimensions [–—-] ([\d.]+) ft × ([\d.]+) ft',v,re.I).groups())
    area=width*length
    per=2*(width+length)
    clay=numeric(r'Clay aquitard .{1,68}?γ = ([\d.]+) pcf',basis)
    water=numeric(r'unit weight of water = ([\d.]+) pcf',basis)
    base=numeric(r'Confined aquifer .{1,16}?Below El\. ([\d.]+),',basis)
    head=numeric(r'confined head at El\. (\d+\.\d+)',basis)
    shallow=numeric(r'design water table El\. (\d+\.\d+)',basis)
    minimum=numeric(r'minimum ([\d.]+) for sliding and base heave',basis)
    factor=numeric(r'flotation is taken at ([\d.]+)D',basis)
    prep=lookup(r'Delegated Designer: (.+?) [—–]',v)
    dates=re.findall(r'(?m)^(\d+) +(\d\d/\d\d/\d{4}) +((?:\d+\.\d+ +){4}\d+\.\d+)',gw)
    levels=[list(map(float,row.split())) for i,t,row in dates]
    if not levels:raise ValueError('missing water series')
    shallowrows=[v for r in levels for v in r[:3]]
    deep=[v for r in levels for v in r[-2:]]
    instruments=re.findall(r'(?m)^(P-\d+) \(deep\) (B-\d+)',gw)
    deepnames=', '.join(f'{a} at {b}' for a,b in instruments)
    m.purpose=f'{track["item"]} [R10]. Verify the current support scheme, including {key}, against groundwater, construction stage and existing works before ground is broken.'
    m.authority=(f'Apply [R4] sliding and base-heave minimum {minimum:g} and its {factor:g}D stabilizing '
                 'load provision. [R5] §8.2 requires the whole plug, perimeter, toe and differential head '
                 'to be checked. Apply that check at each excavation and drawdown stage.')
    start=lookup(r'Excavation scheduled start: ([\d/]+)',plain(plan))
    m.add('Revision boundary',
          f'[R1] is the sealed basis by {prep}. Read it with {key}. '+
          (f'The supplement is listed in the records below. Check each claimed change against the independent '
           'balances here. Values labelled prior design are from the underlying sheets only.' if excerpt else
           'I could not reconcile the supplement with the sealed sheets. Treat this as a conditional hold. '
           'Require a coordinated signed replacement before reliance.'),
          f'[R1] §§1–3 and [R7] give a {length:g} ft × {width:g} ft pit ({area:,.0f} ft², perimeter '
          f'{per:g} ft), cut {h:g} ft from El. {formation+h:g} ft to {formation:g} ft. Prior toe '
          f'{toe:g} ft gives {formation-toe:g} ft embedment but stops {toe-base:g} ft above the aquifer.')
    current=''
    if excerpt and ref:
        import wall_note
        # A partial revision is insufficient for the coupled calculation.
        # Collect in a separate memo so half a check never appears complete.
        trial=Memo(m.title)
        try:
            current=wall_note.add(trial,excerpt,wall,ref,formation,base,clay,water,head,
                                  max(deep),minimum,factor,area)
        except (ValueError,ArithmeticError):
            pass
        else:
            m.sections.extend(trial.sections)
            m.fixed_review=True
    if excerpt and not current:
        m.review_questions.append(('Supplement review',excerpt[:19000],
            'Read the supplemental letter as the current design. State the revised values and trace the '
            'new water assumptions, calculations, retained checks, omissions, limits of certification and '
            'reactions versus the original. Distinguish each proposed correction from a demonstrated check.'))
        m.review_questions.append(('Items carried forward',excerpt[:19000],
            'Itemize what remains valid after this revision. Identify each item by section, revision, '
            'specific demand or resistance where stated. Explain what cannot carry and why.'))
    m.add('Two hydraulic systems',
          f'[R2] {len(levels)} rounds, {dates[0][1]} through {dates[-1][1]}. Shallow instruments span '
          f'{min(shallowrows):.1f}–{max(shallowrows):.1f} ft. Deep {deepnames} span '
          f'{min(deep):.1f}–{max(deep):.1f} ft. Last pair {levels[-1][-2]:.1f} and '
          f'{levels[-1][-1]:.1f} ft. Adopt [R4] heads of {shallow:g} and {head:g} ft respectively. '
          'Confined pressure at the aquifer roof persists under the clay even in an apparently dry cut.',
          f'[R3] is limited to the other, shallower excavation. [R6] records that well-point work there '
          f'did not depress the confined system. Block {case} fill replaces the natural upper sand locally. '
          'Establish any perched or external pressure separately. A keyed perimeter and seepage collection '
          'do not dissipate basal artesian pressure. No dry-wall credit from that plan.')
    p=plug(formation,base,head,clay,water,area,minimum)
    f=plug(formation,base,head,clay,water,area,minimum,factor)
    results=[]
    for level in sorted(set([min(deep),head,max(deep)])):
        x=plug(formation,base,level,clay,water,area,minimum)
        results.append([f'{level:.1f}',f'{x["p"]:.1f}',f'{x["p"]*area/1000:,.1f}',
                        f'{x["fs"]:.3f}',f'{factor*x["fs"]:.3f}',f'{x["gap"]:,.1f}'])
    m.add('Confined uplift at the base of the plug',
        f'[R4–R5] At El. {base:g} ft the water column is {head-base:g} ft. Pressure = '
        f'{water:g} pcf × {head-base:g} ft = {p["p"]:,.1f} psf. The {p["t"]:g} ft residual clay '
        f'weighs {clay:g} pcf × {p["t"]:g} ft = {p["w"]:,.0f} psf or {area*p["w"]/1000:,.1f} kip. '
        f'Unfactored net upward {p["p"]-p["w"]:+,.1f} psf ({(p["p"]-p["w"])*area/1000:+,.1f} kip). '
        f'Compare downward total weight with basal pressure. Submerging the weight as well counts water twice.',
        Grid(['Head, ft','Base, psf','Uplift, kip','FS, W/U',f'FS, {factor:g}W/U','Gap, kip'],results,numeric=tuple(range(6))),
        f'Gap = {minimum:g}U − W with no side or toe credit. At design head missing resistance '
        f'for that target is {p["gap"]:,.1f} kip, or {p["gap"]/per:.2f} kip/ft around the perimeter, '
        f'equivalent to {1000*p["gap"]/per/p["t"]:.1f} psf over the full plug side. With {factor:g}W '
        f'the gap is {f["gap"]:,.1f} kip. Require a compatible mechanism, reduced interface strength, '
        'embedded perimeter area and toe load path. Do not count the same shear path twice or assume '
        'simultaneous full wall passive resistance and plug adhesion.',
        f'Weight-only limit from W/(γw A) at FS {minimum:g} gives maximum head El. {p["max_head"]:.2f} ft '
        f'({head-p["max_head"]:.2f} ft reduction). With {factor:g}W, El. {f["max_head"]:.2f} ft '
        f'({head-f["max_head"]:.2f} ft reduction). These screen relief demands only. Verify effective '
        'stress, seepage gradients, piping, drawdown settlement and loss of power independently.')
    if not current:
        pressure(m,v,water,formation,toe,anchor,base,head,shallow)
    existing(m,plain(plan),plain(join),driven,formation,area)
    m.decision=(f'OPEN  /  RETURN FOR REVISION. Do not release excavation for {start}. '
        +(current+' ' if current else '')+
        f'Obtain coordinated sealed corrections from {prep}, a separate contractor groundwater plan '
        'and written acceptance of the permanent-works sequence by the structural engineer of record. '
        'Defer the start until written verification and all pre-excavation checks are complete.')
    m.add('Register response for review',
        f'{track["item"]}   /   {from_name}   /   {track["date"]}   /   {key}. '+m.decision,
        'The delegated designer must resolve wall, anchor, base and cutoff load paths together. The '
        'contractor and their groundwater designer must provide screened well and seal details, pumping '
        'test, drawdown contours, redundancy, trigger heads, independent deep and shallow gauges inside '
        'and outside, standby power and shutdown or safe reflood plan. Demonstrate control before each cut. '
        'Obtain geotechnical review and approval of monitoring and stop limits. Preserve a safe head until '
        'the permanent counterweight and groundwater transfer have been verified.')
    document_dates(rec,m)
    return m



def pressure(m,v,water,formation,toe,anchor,base,head,shallow):
    provision=numeric(r'load per lineal foot of wall .{1,40}?T = ([\d,]+) lb/ft',v)/1000
    spacing=numeric(r'Horizontal spacing: ([\d.]+) ft',v)
    angle=numeric(r'Anchor inclination: ([\d.]+)°',v)
    free=numeric(r'Free \(unbonded\) length: ([\d.]+) ft',v)
    bond=numeric(r'Bond length is increased to ([\d.]+) ft',v)
    assumed=numeric(r'Bond \(grouted\) length: ([\d.]+) ft',v)
    demand=numeric(r'M_net = .{1,90}?= ([\d,]+) ft-lb/ft',v)/1000
    moment=numeric(r'M_allow = [^=]+=[^=]+=[^=]+= ([\d.]+) kip.ft/ft',v)
    check=numeric(r'M_max . ([\d.]+) kip.ft',v)
    low=coordinate(anchor,angle,free+bond)
    top=coordinate(anchor,angle,free)
    dist=(anchor-base)/math.sin(math.radians(angle))
    rows=[]
    for level in [head,shallow]:
        force,arm=head_diagram(level,formation,toe)
        q=water*force/1000
        rows.append([f'{level:g}',f'{(level-formation)*water:g}',f'{q:.2f}',f'{arm:.2f}',f'{q*arm:.2f}'])
    m.add('Lateral load envelope  /  prior design [R1] §§4–9',
        'Illustrative external hydrostatic triangles down to subgrade against a dry inside. The two water '
        'levels are alternatives to bound sensitivity, not additive heads. The confined piezometer is '
        'a basal boundary. Confirm the retained-side distribution in the fill and clay.',
        Grid(['Head, ft','At cut, psf','Force, kip/ft','Arm to toe, ft','Moment,\nkip-ft/ft'],rows,numeric=tuple(range(5))),
        'Rebuild effective soil stress plus net water through the embedded length, with seepage and '
        'drained and undrained stages. Simply adding either triangle to total-weight Rankine pressure '
        'double-counts part of the load. Recheck global stability, anchor and passive equilibrium, sliding, '
        'overturning, fixity and toe loss under upward gradients.',
        f'The original §7.4 leaves {demand:.3f} kip-ft/ft about the tie. A force at that pivot contributes '
        'zero moment about it. More pretension alone cannot balance the free body. Require a compliant '
        'toe reaction and compatible deflected shape. Section strength is a separate check. '
        f'Prior §11 demand {check:g} kip-ft/ft and allowable {moment:g} kip-ft/ft do not resolve that residual.')
    m.add('Anchor profile  /  sheet geometry [R1] §§9–12',
        f'The earlier horizontal line load {provision:g} kip/ft at {spacing:g} ft spacing gives '
        f'{provision*spacing/math.cos(math.radians(angle)):.1f} kip axial at {angle:g}°. '
        f'From El. {anchor:g} ft a {free:g} ft free length reaches El. {top:.2f} ft. With '
        f'{assumed:g} ft grout the end is El. {coordinate(anchor,angle,free+assumed):.2f} ft. '
        f'With {bond:g} ft grout the end is El. {low:.2f} ft. The claimed deep stratum begins below '
        f'El. {base:g} ft, {dist:.2f} ft down-axis from the row. '+
        ('Neither length even reaches it. ' if low>base else 'Verify the actual seated length. ')+
        'Re-establish bond in the encountered stratum and beyond the failure wedge. Check property rights, '
        'seals through the aquitard, clearances to existing piles, proof and creep limits.',
        'Carry documented section properties, strand grade, capacity arithmetic and testing specifications only '
        'where details remain unchanged. Redo demand-sensitive strand, grout, proof and lock-off checks, wale, '
        'sheet bending and shear, movement, adjacent settlement, trigger levels and construction sequencing. '
        'An earlier capacity ratio is not a transferable acceptance.')


def existing(m,plan,joint,driven,formation,area):
    under=numeric(r'Underside of mat: El\. ([\d.]+)\. Thickness',plan)
    thick=numeric(r'Thickness: ([\d.]+) ft\. Top of mat',plan)
    date=lookup(r'Mat pour dated ([\d/]+)',plan)
    grid=lookup(r'between grids (.{1,24}?) for information',plan)
    count=int(numeric(r'Pile count: (\d+)',plan))
    logs=set(re.findall(r'(?m)^P-\d+\|',driven))
    label=lookup(r'DETAIL 4/S-\d+ [—-] (.{1,65}?) SCALE',joint)
    m.add('Clash with completed permanent works',
        f'[R7] places the future cut at {grid} under the continuous mat poured {date}, '
        f'El. {under:.2f}–{under+thick:.2f} ft. A top-down excavation must penetrate {thick:g} ft of '
        f'reinforced mat and remove bearing soil for another {under-formation:.2f} ft. A full opening '
        f'would remove about {area*thick/27:,.1f} yd³ of mat. This is a clash envelope, not a demolition '
        'instruction. An undercut also interrupts support and risks settlement and differential head.',
        f'[R7] lists {count} piles. [R9] records {len(logs)} distinct driving identifiers. '
        'Survey actual pile, cap and column coordinates, reinforcement, waterstops, membranes, cutoffs '
        'and utility routes against the opening, sheet drive and anchorage. The logs do not determine '
        'a precise strike count. Confirm downdrag, unsupported lengths and load redistribution.',
        f'[R7] points to a boundary detail on [R8], but its referenced detail is {label}. Require '
        'engineer-approved replacement and transfer design including temporary propping, uplift, '
        'punching, shear and flexural capacity, underpinning, staged excavation, continuity of drainage '
        'and waterproofing, reinstatement and surveyed movement limits before disturbing the mat.')
