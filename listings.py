"""Location eligibility precedes pricing. Carry unlisted parts as explicit holds."""
from collections import Counter
import re


LABELS={
    'wet_box':'listed cast outlet box for wet service',
    'hood':'gasketed, hinged and lockable extra-duty while-in-use hood',
    'plate':'gasketed plate listed for wet locations',
    'junction':'listed 4 inch junction box for damp service',
    'blank':'listed flat blank cover for damp service',
    'pull':'listed pull enclosure for damp service',
    'alarm':'listed 4 inch alarm box for damp service',
}


def exposure(description,condition):
    return condition in ('DAMP','WET') or 'WEATHER-RESISTANT' in description


def requirements(description,condition):
    if not exposure(description,condition):return {}
    if 'RECEPTACLE' in description:
        count=2 if 'QUADRAPLEX' in description else 1
        return dict(wet_box=count,hood=count,plate=count)
    if 'BOX, JUNCTION' in description:return dict(junction=1,blank=1)
    if 'BOX, PULL' in description:return dict(pull=1)
    if 'APPLIANCE' in description or 'STATION' in description:return dict(alarm=1)
    return {}


def permits(p,role):
    text=(p.name+' '+' '.join(sorted(p.features))).upper()
    if not p.features.intersection({'WET','DAMP'}):return False
    wet='WET' in p.features
    word=lambda pattern:bool(re.search(r'\b(?:'+pattern+r')\b',text))
    # A word embedded in PRECAST or quoted after a negation is no listing.
    if word(r'(?:NOT(?: RATED FOR)?|NO|NON|WITHOUT|LESS)[- ]*(?:WET|DAMP|CAST|GASKET(?:S|ED)?|HINGE[D]?|LOCK(?:ING|ABLE)|EXTRA[- ]DUTY|WEATHER[- ]RESISTANT|WHILE[- ]IN[- ]USE)'):
        return False
    if role=='wet_box':
        return (p.kind=='BOX' and wet and word('CAST') and word('OUTLET') and
                not word('PULL|FLOOR|PRE[- ]?CAST'))
    if role=='hood':
        return (p.kind in ('COVER','HOOD') and wet and
                all(word(k) for k in ('GASKET(?:ED)?','WHILE[- ]IN[- ]USE','EXTRA[- ]DUTY',
                                      'HINGED','LOCKABLE','WEATHER[- ]RESISTANT')))
    if role=='plate':return p.kind in ('PLATE','COVER') and wet and word('PLATE') and word('GASKET(?:ED)?')
    if role=='pull':return p.kind=='BOX' and word('PULL') and word('12 *X *12 *X *6')
    if role=='blank':return p.kind=='COVER' and word('FLAT BLANK')
    if role in ('junction','alarm'):
        return (p.kind=='BOX' and word(r'4 IN(?:CH)?|100 MM') and
                word('OUTLET|JUNCTION|APPLIANCE') and (role!='junction' or word('SQUARE')))
    raise ValueError('unknown listing requirement')


def rows(gaps):
    return [f"|{m}|{c}|{LABELS[role]}|{n}|" for ((m,c),role),n in sorted(gaps.items())]


def check(marks,quantities,catalogue,parts,gaps,note):
    """Do the exported items and disclosed holds partition the required scope?"""
    for line in rows(gaps):
        if line not in note:raise ValueError('missing unpriced requirement')
    remaining=Counter(gaps)
    for (m,c),n in quantities.items():
        desc=marks[m]['DESCRIPTION']
        roles=requirements(desc,c)
        if not roles:continue
        accounted=Counter()
        for (pair,code),q in parts.items():
            if pair!=(m,c):continue
            p=catalogue[code]
            if p.kind=='DEVICE':
                if not {'WET','GFCI','WEATHER-RESISTANT'}<=p.features:raise ValueError('wet receptacle')
                accounted['device']+=q
            if p.kind in ('BOX','COVER','RING','HOOD','PLATE'):
                options=[r for r in roles if permits(p,r)]
                if len(options)!=1:raise ValueError('incompatible enclosure in exported bill')
                accounted[options[0]]+=q
        if 'wet_box' in roles and accounted['device']!=n*roles['wet_box']:raise ValueError('wet device count')
        for role,per in roles.items():
            held=remaining.pop(((m,c),role),0)
            if held and any(permits(p,role) for p in catalogue.values()):
                raise ValueError('eligible line omitted')
            if accounted[role]+held!=per*n:raise ValueError('wet component count or hold')
    if remaining:raise ValueError('hold outside equipment scope')
