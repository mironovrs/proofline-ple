"""Read design criteria in their stated units. Reject ambiguous alternatives.

A project may override its baseline installation handbook. Resolve and select the
applicable document before calling read(). Only the selected document contributes
numbers here. The finite grammar deliberately refuses new measurement systems.
"""
from types import SimpleNamespace
import re
import math


# One named capture per quantity. The anchor must not straddle another number.
def quantity(text,before,unit,after='',key='quantity'):
    u={'%':r'(?:%|percent\b)'}.get(unit,re.escape(unit)+r'\b')
    pattern=r'(?<!\w)(?:'+before+r')\s*(\d+(?:\.\d+)?)\s*'+u+r'\s*(?:'+after+r')'
    hits=list(re.finditer(pattern,text,re.I))
    if len(hits)!=1:
        raise ValueError(f'{key} in {unit}, {len(hits)} matching statements')
    n=float(hits[0][1])
    if not math.isfinite(n) or not n>0 or unit=='%' and n>100:
        raise ValueError('invalid magnitude for '+key)
    return int(n) if n.is_integer() else n


def duty(text):
    s=re.findall(r'\bMission feeders ([\w,\s-]+?) from [\w-]+\s*:\s*'
                 r'(\d+(?:\.\d+)?)\s*(?:%|percent\b)',text,re.I)
    if len(s)!=1:raise ValueError('ambiguous feeder group')
    group,v=s[0]
    keys={x for x in re.findall(r'[\w-]+',group) if x.lower() not in ('and','or')}
    if not keys or not 0<float(v)<=100:raise ValueError('invalid feeder duty')
    base=quantity(text,'All other feeders:','%',key='general duty')
    return keys,float(v),base


FIELDS={
    'pave_ext':('extend at least','ft','beyond the edges of the paving'),
    'bore_ext':('a bore shall not extend more than','ft','beyond the pavement'),
    'separate':('shall be at least','ft',r'apart \(centerline'),
    'exception':('except within','ft',r'of the [\w-]+ fence'),
    'jack_length':('where the crossing length is','ft','or less'),
    'rail_margin':('length of conduit within','ft','of the outer rails'),
    'rail_cover':('Top of conduit not less than','in','below top of rail'),
    'rail_height':('top of rail is','in','above finished grade'),
    'omit_pct':('total length is not more than','%','of the underground run'),
    'pave_cover':('cover under pavement','in'),
    'other_cover':('and elsewhere','in'),
    'bore_end':('except within','ft','of either end of the bore'),
    'duct_min':('PVC in concrete encasement,','in','minimum duct'),
    'duct_gap':('minimum duct,','in','spacing'),
    'duct_veil':('spacing and','in','cover'),
    'pole':(r'Poles: wood, Class \d+,','ft'),
    'pole_road':('both poles of a span crossing a road:','ft'),
    'pole_build':('Poles not less than','ft','from buildings'),
    'pole_setback':('from buildings and','ft','from road edges'),
    'sweep':('field long-sweep bends of','ft','radius'),
    'vertical_angle':('riser poles:','degrees'),
    'vertical':(r'riser poles: \d+ degrees,','in','radius'),
    'rigid':('building raceway elbows:','in','radius'),
    'tray':('cable tray fittings:','in','radius'),
    'protect_at':('excavations','ft','or deeper'),
    'pit':('manhole excavations are','ft','deep'),
    'along':('horizontal separation','ft','edge to edge'),
    'across':('vertical separation','in','at crossings'),
    'root':('zone of radius','ft','per inch'),
    'tray_depth':('required vertical space: cable tray','in','plus'),
    'tray_access':('in plus','in','access headroom'),
    'rigid_clear':('access headroom; rigid conduit','in'),
    'secure':('no conveyance within','ft','of the'),
    'rise':(r'rises at [\w-]+ and [\w-]+:','ft','each'),
    'tray_support':('supports: tray every','ft'),
    'rigid_support':('rigid conduit every','ft'),
    'lateral':('transverse braces every','ft'),
    'longitudinal':('longitudinal braces every','ft'),
    'turn_total':('between pull points do not exceed','degrees')
}


def read(text):
    text=' '.join(text.split())
    values={k:quantity(text,*pat,key=k) for k,pat in FIELDS.items()}
    site=SimpleNamespace(**values)
    site.group,site.mission,site.base=duty(text)
    site.tray_clear=site.tray_depth+site.tray_access
    if site.vertical_angle!=90 or site.rail_height>=site.rail_cover:
        raise ValueError('unsupported riser or rail datum')
    return site
