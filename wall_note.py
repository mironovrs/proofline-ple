"""Trace surviving checks in a revised support-of-excavation package."""
import math
import re
from office import Grid
import retaining
import wall_letter


def scope(m,v,tag,old):
    # Compare indexed subjects with the titles in the actual sealed set.
    headings={}
    for line in old.splitlines():
        p=re.match(r'^\s*(?:SECTION\s+)?(\d+(?:\.\d+)?)\s+(?:[—–-]\s+)?([A-Z][A-Za-z& /—–-]{3,76}?)(?:\s+\d+)?\s*$',line)
        if p:headings.setdefault(p[1],p[2].strip().lower())
    names=[]
    for section in re.split(r',\s*',v.omit+', '+v.stay):
        title=headings.get(section)
        if title and re.search(r'pressure|stability|sliding|toe |tieback|deflection|sequence|section check|driveability|wale',title):
            names.append('§'+section+' '+title)
    m.add('Which checks survive the revision',
        f'{tag} lists §§{v.omit} as superseded and §§{v.stay} as retained. Check by physical subject. '
        'Cross-references alone cannot transfer the old results.'+
        (' The index in [R1] reads '+', '.join(names)+'.' if names else ''),
        'Carry the common datum, plan, surveyed values and documented material properties subject to '
        'stratum, revision and unit. Reuse an unchanged surcharge as an input. Rebuild its effects. '
        'The new layered model displaces the prior blended simplification where inconsistent. '
        'The groundwater change alters the retained sliding and overturning checks. Redo both with a '
        'common set of stage reactions, including anchor inclination and vertical equilibrium. '
        'Reconcile the cited steel, anchor and movement sections against actual subjects in the sealed set. '
        'Require a corrected crosswalk and coordinated sealed schedules before reliance.')


def water_cases(m,v,tag,init,gamma,minimum,factor,area,high):
    t=v.ref
    hs=[('Initial',v.grade,init),('Hold gate',v.stage,init),
        ('Controlled',v.grade,v.level),('Stop threshold',v.grade,v.trigger)]
    if not math.isclose(high,init):hs.append(('High reading',v.grade,high))
    grid=[]
    for name,e,h in hs:
        p,fs,lim,g=retaining.heave(e,v.floor,v.clay,gamma,h,factor,minimum)
        grid.append([name,f'{e:g}',f'{h:g}',f'{p:.1f}',f'{fs:.3f}',f'{lim:.2f}'])
    p0,_,lim,g=retaining.heave(v.grade,v.floor,v.clay,gamma,init,factor,minimum)
    gap=(minimum*p0/factor-(v.grade-v.floor)*v.clay)
    pu,fs,_,_=retaining.heave(v.grade,v.floor,v.clay,gamma,v.level,factor,minimum)
    opening=retaining.heave(v.stage,v.floor,v.clay,gamma,init,factor,minimum)
    label='The proposal needs amendment.' if v.trigger>=lim or opening[1]<minimum else 'Verify lead time and tolerance.'
    m.add('Drawdown, hold and loss of power',
        f'{tag} {t.pump}, {t.heave}, {t.stop}. The new pressure boundary is active pumping, with '
        f'{len(v.pumps)} outside wells (screen El. {v.screen:g} to {v.end:g} ft), {len(v.gauges)} '
        f'inside gauges at El. {v.sensor:g} ft and a {v.hours:g} h continuous proof before passing '
        f'El. {v.stage:g} ft. Drawdown from design head is {init-v.level:.2f} ft. At target, '
        f'{factor:g}W / u = {factor*(v.grade-v.floor)*v.clay:.1f} / {pu:.1f} = {fs:.3f} '
        f'({"meets" if fs>=minimum else "misses"} {minimum:g} at the stated head). This calculation '
        'does not establish the sustainable rate, influence between wells or response during an outage.',
        Grid(['Case','Grade, ft','Head, ft','u, psf',f'FS, {factor:g}W/u','Limit, ft'],grid,numeric=(1,2,3,4,5)),
        f'{label} At initial head, required clay-equivalent thickness is {g-v.floor:.2f} ft. '
        f'The weight-only boundary is grade El. {g:.2f} ft. '
        +('Waiting for the stated hold elevation without prior drawdown loses margin. '
          if opening[1]<minimum else '')+
        f'At final cut, maintained head margin to the limit is {lim-v.level:+.3f} ft. '
        f'The trigger is {v.trigger-lim:+.3f} ft relative to that limit. '
        'Prove drawdown before entering the critical stage. Require action on loss of the specified '
        'operating head and a lower warning level allowing for rise rate, gauge error and response time. '
        'Do not wait for a stricter numerical limit to be exceeded.',
        f'The stated annular seal spans El. {v.upper:g} to {v.bottom:g} ft. '
        +(f'It stops {v.bottom-v.floor:.2f} ft above the base of clay. Detail the missing interval '
          'and screen transition. ' if v.bottom>v.floor else '')+
        'Prove no bypass along wells, interlocks, pile or anchor penetrations. Check pumping effects '
        'on nearby foundations. '+('Casting alone cannot authorize shutdown. ' if v.slab else '')+
        f'For full head recovery the additional unfactored dead weight, if it alone closes the gap, '
        f'is {max(0,gap):,.1f} psf or {area*max(0,gap)/1000:,.0f} kip. Require cured weight, connections, '
        'uplift load path, independent seepage check and monitored recovery accepted in writing.')


def loads(m,v,z,tag):
    t=v.ref
    b=z.cases['Stated','full']
    c=z.cases['Stated','clay']
    short=v.embed-c['depth']
    lever=v.tie-v.grade+c['depth']+short/2
    table=[]
    for (mode,extent),q in z.cases.items():
        table.append([mode+' / '+extent,f'{q["depth"]:.2f}',f'{q["arm"]:.2f}',
                      f'{q["resisting"]/1000:.2f}',f'{q["ratio"]:.3f}',f'{q["axial"]:.2f}'])
    m.add('Rebuild the lateral diagram before taking reactions',
        f'{tag} {t.load} and [R1]. Use active K = {v.ka:g} then {v.kb:g}, surcharge {v.surcharge:g} psf. '
        f'Break the diagram at water El. {v.table:g} ft and layer change El. {v.change:g} ft. '
        f'Under dry-inside, drained, zero-cohesion assumptions integrate K(σv − u) + u. '
        f'Effective soil plus surcharge and water separately give {z.sf:,.1f} + {z.wf:,.1f} = '
        f'{z.sf+z.wf:,.1f} lb/ft. About the tie, {z.sm:,.1f} + {z.wm:,.1f} = {z.sm+z.wm:,.1f} '
        f'ft-lb/ft. Differences from the revised table are {z.sf+z.wf-v.force:+.1f} lb/ft and '
        f'{z.sm+z.wm-v.md:+.1f} ft-lb/ft. Preserve this arithmetic within rounding only if the '
        'assumptions hold. Confined relief does not automatically remove the shallow water triangle.',
        f'{tag} {t.toe}. Reproduce uniform net clay pressure 4 × {v.su:,.0f} − {z.total:,.0f} = '
        f'{z.net:,.0f} psf. Moment resistance is net pressure times effective depth times arm to '
        f'El. {v.tie:g} ft. Full applies it to the whole toe. Clay terminates it at the clay base '
        f'and gives no credit below. Both use a uniform mobilized distribution for estimating tie load.',
        Grid(['Load / toe','D, ft','Arm, ft','MR, kip-ft/ft','MR/MD','Axial, kip'],table,numeric=(1,2,3,4,5)),
        (f'Tip at El. {v.tip:g} ft enters the aquifer by {short:.2f} ft. The clay law ends at '
         f'El. {v.floor:g} ft. The omitted strip would need mean net resistance of '
         f'{max(0,c["unsupported"])/(short*lever):,.0f} psf at a {lever:.2f} ft arm to recover '
         f'{v.reserve:g} on the stated loads. ' if short>0 else '')+
        'Demonstrate the actual drained lower reaction, effective stresses, seepage and compatibility '
        'of a drained top with an undrained toe. Verify movement for mobilization and long-term loss. '
        'Penetration alone establishes neither a hydraulic cutoff nor passive capacity.',
        f'One free body, using the stated loading and full embedment. Dividing the passive capacity '
        f'by {v.reserve:g} gives {b["allowable"]:,.1f} lb/ft and leaves a signed moment surplus of '
        f'{b["residual"]/1000:+.2f} kip-ft/ft about the tie. Equilibrium needs '
        f'{v.md:,.0f}/{b["arm"]:.2f} = {b["needed"]:,.1f} lb/ft at that arm, leaving '
        f'{b["tie"]:,.1f} lb/ft at the tie. A reduced capacity is an upper bound on a reaction. '
        'Provide the actual distribution and centroid, satisfying force and moment together.')


def anchors(m,v,z,tag):
    t=v.ref
    b=z.cases['Stated','full']
    q=z.cases['Integrated','clay']
    circumference=math.pi*v.diam*v.grout*12
    need=1000*b['axial']/circumference
    l=v.height*12/v.limit
    m.add('Reactions carried into the anchor and sheet',
        f'{tag} {t.tie}. At {v.step:g} ft spacing and {v.slope:g}°, divide the tributary horizontal '
        f'load by cos θ. Stated axial {v.claim:g} kip versus {b["axial"]:.2f} kip on the preceding '
        f'equilibrium check. The latter implies {b["axial"]*math.sin(math.radians(v.slope)):.2f} kip '
        f'down per anchor. Steel nominal design strength {v.steel:g} kip. Proof and lock-off at the '
        f'proposed factors change from {v.proof*v.claim:.1f} and {v.lock*v.claim:.1f} to '
        f'{v.proof*b["axial"]:.1f} and {v.lock*b["axial"]:.1f} kip in that sensitivity. '
        'Retain the steel property conditionally. Recheck connections, tendon, wale, driving plant at '
        'the deeper toe, test schedule, creep and service deformations on the accepted reaction.',
        f'Bond extends from El. {z.z1:.2f} to {z.z2:.2f} ft. At {v.free:g} + {v.grout:g} ft, '
        f'{z.bond:.2f} ft is in the material below El. {v.floor:g} ft. First intersection at '
        f'{z.cross:.2f} ft down-axis. Applying [R1] dense gravel stress of {v.stress:g} psi to '
        f'the entire cylindrical surface gives π d L τ = {z.grip:.1f} kip '
        f'({z.grip/v.claim:.2f} times stated demand). This is arithmetic only. Even average working '
        f'shear at {b["axial"]:.2f} kip would be {need:.2f} psi before reserve. Establish design '
        'bond in the actual ground, beyond the wedge. Proof testing cannot establish a missing '
        'stratum, long-term bond factor or group resistance.',
        f'{tag} {t.flex}. Allowable stress times modulus gives {z.allow:.2f} kip-ft/ft. At the stated '
        f'zero-shear level El. {v.zero:g} ft with submitted anchor load, integrated shear is '
        f'{z.shear:+.3f} kip/ft and moment {z.moment:.2f} kip-ft/ft versus {v.peak:g} reported. '
        f'For the clay-only equilibrium sensitivity, axial {q["axial"]:.2f} kip gives an exposed-span '
        f'peak {z.peak:.2f} kip-ft/ft at El. {z.zero:.2f} ft. Check embedded bending and shear too.',
        f'{tag} {t.stop}. The comparison {v.displacement:g} in versus H/{v.limit:g} = {l:.2f} in '
        f'leaves {l-v.displacement:+.2f} in. Require a reproducible staged stiffness calculation '
        'with the revised reactions, soil springs, anchor stiffness, installation movements and '
        'adjacent-work limits. Proof of the displacement is outstanding.')


def add(m,letter,original,tag,grade,base,soil,gamma,head,high,minimum,factor,area):
    v=wall_letter.extract(letter,original)
    if any(abs(x-y)>.01 for x,y in [(v.grade,grade),(v.floor,base),(v.clay,soil),(v.water,gamma)]):
        raise ValueError('reconcile revised and original plug geometry or weights')
    z=wall_letter.analyse(v,gamma)
    if min(v.claim,z.net,v.stage-v.floor,v.level-v.floor)<=0:raise ValueError('unsupported case')
    scope(m,v,tag,original)
    water_cases(m,v,tag,head,gamma,minimum,factor,area,high)
    loads(m,v,z,tag)
    anchors(m,v,z,tag)
    _,ratio,limit,_=retaining.heave(grade,base,soil,gamma,v.level,factor,minimum)
    return (f'Controlled-head FS {ratio:.3f} at El. {v.level:g} ft. Weight-only ceiling El. {limit:.2f} ft. '
            f'Clay-only toe ratio {z.cases["Stated","clay"]["ratio"]:.3f} against {v.reserve:g}. '
            f'Demonstrate staged water control, common wall reactions, stratum-specific bond and permanent-work compatibility.')
