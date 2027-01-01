"""Read the revision, material assumptions and prior check references of a tied cut.

Activate only for a complete replacement set of hydraulic and structural
claims. Section numbers used in the calculations belong to the supplied
letter. Revision references and physical validity are evaluated separately.
"""
import math
import re
from types import SimpleNamespace
import retaining as r


def chapters(text):
    """Repeated page headings can continue a check but cannot silently replace one."""
    text=re.sub(r'(?im)^[^\n]{1,280}\|\s*Page \d+ of \d+\s*$', '', text)
    matches=list(re.finditer(r'(?im)^\s*(R\d+\.\d+)\s+[—–-]\s+([^\n]+)',text))
    out={}
    for i,m in enumerate(matches):
        name=m[1].upper()
        part=text[m.start():matches[i+1].start() if i+1<len(matches) else len(text)]
        if name in out and 'continu' not in m[2].lower():raise ValueError('conflicting revision')
        out[name]=(out.get(name,'')+' '+' '.join(part.split())).strip()
    if len({k.split('.')[0] for k in out})>1:raise ValueError('mixed revisions')
    return out


def identify(text):
    sections=chapters(text)
    tags={'pump':'relief wells?', 'heave':'base heave', 'load':'lateral loading',
          'toe':'toe embedment', 'tie':r'tieback (?:ground )?anchor', 'flex':'bending',
          'stop':r'deflection.*?trigger'}
    found={}
    for key,pattern in tags.items():
        names=[ref for ref,line in sections.items() if re.search(pattern,line.split('(')[0],re.I)]
        if len(names)!=1:raise ValueError('incomplete chapters '+key)
        found[key]=names[0]
    if len(set(found.values()))!=len(tags):raise ValueError('overlapping chapters')
    return {k:sections[v] for k,v in found.items()},SimpleNamespace(**found)


def extract(letter,original):
    t,ref=identify(letter)
    t['old']=' '.join(original.split())
    t['scope']=' '.join(letter.split())

    def pull(part,pattern):
        m=re.search(pattern,t[part],re.I)
        if not m:raise ValueError('unread '+part+' '+pattern[:34])
        return m.groups()
    def n(part,pattern):
        values=pull(part,pattern.replace('~',r'([0-9][0-9,]*(?:\.\d+)?)'))
        values=tuple(float(v.replace(',','')) for v in values)
        return values[0] if len(values)==1 else values
    v=SimpleNamespace(ref=ref)
    v.omit,=pull('scope',r'supersedes [^;]{1,90}?Sections? ([\d., ]+?)\.\s+[A-Za-z]')
    v.stay,=pull('scope',r'Sections? ([\d., to]+?) remain in force')
    v.level=n('pump',r'hold the .{1,35}?head at or below El\. ~')
    v.trigger=n('stop',r'trigger if .{1,50}?above El\. ?~')
    v.hours=n('pump',r'mandatory ~[- ]hour')
    v.stage=n('pump',r'excavating below El\. ~')
    v.screen,v.end=n('pump',r'screened from El\. ~ to (?:El\. )?~')
    v.bottom,v.upper=n('pump',r'grout seal from El\. ~ to (?:El\. )?~')
    v.sensor=n('pump',r'tips installed at El\. ~')
    v.pumps=sorted(set(re.findall(r'\bRW[- ]?[A-Z]*\d+\b',t['pump'])))
    v.gauges=sorted(set(re.findall(r'\bVW[- ]?[A-Z]*\d+\b',t['pump'])))
    v.slab=bool(re.search(r'until [^.]{0,40}slab is cast',t['pump'],re.I))
    v.water=n('heave',r'= ~ pcf\): u\s*=')
    v.height,v.surface,v.grade=n('load',r'H\s*=\s*~ ft, from ground surface El\. ~ to final subgrade El\. ~')
    v.table=n('load',r'design water table at El\. ~')
    v.fill,v.change=n('load',r'~ pcf for the [^;]{1,58}? from El\. [\d.]+ to El\. ~')
    v.clay,v.floor=n('load',r'~ pcf for the [^;]*?clay [^;]*? to El\. ~')
    v.surcharge=n('load',r'uniform surface surcharge of ~ psf')
    v.ka=n('old',r'Ka[_ ]fill\s*=\s*~')
    v.kb=n('old',r'Ka[_ ]clay\s*=\s*~')
    v.force,v.md=n('load',r'Total horizontal [^;]{0,80}?subgrade ~ lb/ft [—–-] ~ ft[-·]lb/ft')
    v.embed,v.tip=n('toe',r'D = ~ ft below final [^.]{1,55}El\. [\d.]+\) to a [^;]{1,35}elevation of El\. ~')
    v.su=n('toe',r'undrained shear strength .{1,16}?= ~ psf')
    v.reserve=n('toe',r'≥ ~ required')
    v.tie,v.slope,v.step=n('tie',r'waler elevation El\. ~ at an inclination of ~° below horizontal and spaced horizontally at ~ ft')
    v.free,v.grout=n('tie',r'~ ft free length and an? ~ ft bond length')
    v.diam=n('tie',r'~[- ]in nominal diameter')
    v.stress=n('tie',r'design bond stress of ~ psi')
    v.claim=n('tie',r'load of ~ kips at')
    v.steel=n('tie',r'design strength ~ kips')
    v.proof=n('tie',r'proof tested to ~')
    v.lock=n('tie',r'locked off at ~')
    v.stiffness=n('flex',r'section modulus S\s*x\s*= ~ in')
    v.stress_allow=n('flex',r'= ~ ksi per AISC')
    v.zero,v.peak=n('flex',r'zero shear occurs at El\. ~, producing .{1,55}?of ~ kip-ft/ft')
    v.displacement=n('stop',r'maximum lateral wall deflection of ~ in')
    v.limit=n('stop',r'criterion [^;]{1,82}?H/\s*~')
    if not (v.surface>v.tie>v.grade>v.tip and v.surface>v.change>v.grade>v.floor
            and min(v.proof,v.lock,v.limit,v.reserve,v.diam,v.stress,v.steel,v.free,v.grout)>0
            and 0<v.slope<90 and v.screen>v.end and v.upper>v.bottom
            and abs(v.surface-v.height-v.grade)<.01 and abs(v.tip+v.embed-v.grade)<.01):
        raise ValueError('inconsistent datum')
    return v


def analyse(v,water):
    a=v.surface-v.tie
    s,w,total=r.layers([(v.surface-v.change,v.fill,v.ka),(v.height,v.clay,v.kb)],
                       v.surface-v.table,water,v.surcharge)
    sf,sm=r.resultant(s,a)
    wf,wm=r.resultant(w,a)
    net=4*v.su-total
    clay_depth=min(v.embed,v.grade-v.floor)
    cases={}
    for source,f,m in [('Stated',v.force,v.md),('Integrated',sf+wf,sm+wm)]:
        for name,d in [('full',v.embed),('clay',clay_depth)]:
            b=r.balance(f,m,a,v.height,d,net,v.reserve)
            b.update(axial=b['tie']*v.step/math.cos(math.radians(v.slope))/1000,
                     depth=d,load=f,moment=m)
            cases[source,name]=b
    q=cases['Integrated','clay']
    # The free-body solution is meaningful only if the reaction signs make sense.
    zero,peak=r.bending(s+w,a,q['tie'])
    design=v.claim*1000*math.cos(math.radians(v.slope))/v.step
    shear,moment=r.section(s+w,a,design,v.surface-v.zero)
    z1,z2,in_bearing,cross=r.seat(v.tie,v.slope,v.free,v.grout,v.floor)
    return SimpleNamespace(sf=sf,sm=sm,wf=wf,wm=wm,total=total,net=net,cases=cases,
                           z1=z1,z2=z2,bond=in_bearing,cross=cross,zero=v.surface-zero,
                           peak=abs(peak)/1000,shear=shear/1000,moment=abs(moment)/1000,
                           grip=math.pi*v.diam*12*v.grout*v.stress/1000,
                           allow=v.stress_allow*v.stiffness/12)
