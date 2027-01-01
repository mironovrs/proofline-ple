"""Independent design checks from the issued criteria, letter, vendor and survey."""
from dataclasses import dataclass
import math
import re
from recordset import plain


def one(text, pattern):
    hits = set(re.findall(pattern, plain(text), re.I))
    if len(hits) != 1:
        raise ValueError('missing or conflicting requirement for ' + pattern[:62])
    return hits.pop()


@dataclass(frozen=True)
class Method:
    shear: float
    drift: float
    line: str
    case: str
    change: float
    points: tuple
    deviation: float
    floors: tuple

    def within(self, observed, reference, unit):
        floor = dict(zip(('plf','kip','in'), self.floors))[unit]
        return (math.isfinite(reference) and math.isfinite(observed) and
                abs(observed-reference) <= max(abs(reference)*self.deviation/100, floor))


def method(text):
    shear = float(one(text, r'Ec I\) \+ ([\d.]+) h / \(G A\)'))
    drift = float(one(text, r'Pier drift must not exceed h / (\d+)'))
    coarse, fine, line, case, cap = one(text,
        r'relative change between (\w+) and (\w+) in the reaction of wall line (\w+) '
        r'under scenario (\w+), which must not exceed ([\d.]+) %')
    issue = one(text, r'Level (\w+) is the level at which the submitted quantities')
    if (coarse,fine,issue) != ('L2','L3','L2'):
        raise ValueError('a different reporting convention needs an explicit method')
    locations = one(text, r'station fractions ([0-9., ]+) of the line')
    points = tuple(float(x) for x in locations.split(','))
    if len(points)<2 or any(a >= b for a,b in zip((0,)+points,points+(1,))):
        raise ValueError('station order or location')
    pct, shear_abs, force, movement = one(text,
        r'agree within ([\d.]+) % or ([\d.]+) plf / ([\d.]+) kips? / ([\d.]+) in')
    floors = tuple(map(float, (shear_abs,force,movement)))
    if not (0 < float(cap) < 100 and 0 < float(pct) < 100 and
            all(math.isfinite(x) and x > 0 for x in (shear,drift,*floors))):
        raise ValueError('invalid reporting limit')
    return Method(shear,drift,line,case,float(cap),points,float(pct),floors)


def scan(p):
    """Compare every panel against the full measured range, including both ends."""
    low,high,top = map(float, one(p.scan,
        r'between x = ([\d.]+) ft and x = ([\d.]+) ft on the north elevation '
        r'the top of panel is ([\d.]+) ft'))
    typical = float(one(p.scan, r'typical parapet The top of panel is ([\d.]+) ft'))
    intervals = []
    for wall in p.panels.values():
        raised = wall.side.startswith('N') and min(wall.b,high)>max(wall.a,low)+1e-6
        expected = top if raised else typical
        if abs(wall.top-expected)>1e-5:
            raise ValueError('wall elevation inconsistent with survey')
        if raised:
            intervals.append((wall.a,wall.b))
    cursor = low
    for start,end in sorted(intervals):
        if abs(cursor-start)>1e-5 or end<=start:
            raise ValueError('gap or overlap in screen extent')
        cursor = end
    if not intervals or abs(cursor-high)>1e-5 or top<=typical:
        raise ValueError('screen extent inconsistent with survey')
    return typical


def minimum(text):
    value = one(text, r'with a minimum of (\w+) per panel')
    if value.isdigit():
        count = int(value)
    else:
        count = 'zero one two three four five six seven eight nine ten'.split().index(value.lower())
    if not count:
        raise ValueError('zero connection minimum')
    return count


def bind(p, chord):
    letter = plain(p.ahj).split('This letter supersedes')[0]
    for key, pattern in [('risk',r'Risk Category ([IV]+)\b'),
                         ('exposure',r'Exposure Category ([A-D])\b'),
                         ('standard',r'ASCE/SEI (7-\d+)\b')]:
        code = one(letter,pattern)
        if one(p.spec,pattern)!=code:
            raise ValueError('different wind '+key+' in design criteria and authority letter')
        setattr(p,key,code)
    if p.exposure!='C' or one(p.spec,r'Enclosure classification: (\w+)').lower()!='enclosed':
        raise ValueError('review wind model and internal pressure assumptions')
    p.edition = one(letter,r'under (\d{4}) International Building Code')
    kd = float(one(letter,r'Wind directionality Kd ([\d.]+)'))
    owner = float(one(p.owner,r'deflection relative to its supports of ([\d.]+) in'))
    if not math.isclose(kd,p.kd) or not math.isclose(owner,p.maxtravel):
        raise ValueError('wind multiplier or movement limit disputed')
    if p.method.line not in p.lines or p.method.case not in p.cases:
        raise ValueError('cannot identify convergence monitor')
    p.typical = scan(p)
    p.minimum = minimum(p.conn)
    p.inspect = float(one(p.conn,r'([\d.]+) % of E1 welds are inspected'))
    p.bracing = float(one(chord,r'braced by the deck at ([\d.]+) ft 0 in'))
    if not 0<p.inspect<=100 or p.bracing<max(p.joist_pitch,p.bay_pitch):
        raise ValueError('review weld sampling or compression restraint')


def compare_register(rows, expected):
    def canonical(row):
        if len(row)!=6 or any(x is None or not str(x).strip() for x in row):
            raise ValueError('missing requirement field')
        return tuple(str(x).strip() for x in row)
    keys = ('document','clause','requirement','value','units','items')
    if (not rows or tuple(plain(k).lower() for k in rows[0])!=keys or
        tuple(map(canonical,rows[1:]))!=tuple(map(canonical,expected))):
        raise ValueError('issued requirement register differs from the calculation')


def station_audit(p, result):
    """Independently recover every station, then price the ambiguity of an equal-distance tie."""
    import numpy as np
    mesh = result.model
    count = sensitive = 0
    worst = (0.,'')
    for tag, line in p.lines.items():
        axis = line.axis
        lo,hi = sorted([line.start[axis], line.end[axis]])
        along,across = mesh.centres[:,axis],mesh.centres[:,1-axis]
        boundary = ((along > lo) & (along < hi) &
                    (abs(abs(across-line.cross)-mesh.h/2) < 1.e-7))
        for fraction in p.method.points:
            x = lo+fraction*(hi-lo)
            d = abs(along-x)
            tied = sorted(np.flatnonzero(boundary & (abs(d-d[boundary].min())<1.e-8)),
                          key=along.__getitem__)
            if mesh.stations[tag,fraction] != tied[0]:
                raise ValueError('station sample differs from tie convention')
            if len(tied)==1:
                continue
            if len(tied)!=2 or not math.isclose(along[tied[1]]-along[tied[0]],mesh.h):
                raise ValueError('ambiguous wall boundary')
            for j,case in enumerate(p.cases):
                low,high = sorted(abs(result.stress[tied,j])*1000)
                count += 1
                if not p.method.within(high,low,'plf'):
                    sensitive += 1
                if high-low > worst[0]:
                    worst = high-low, f'{case} on {tag} at {fraction:g}'
    return count, sensitive, worst


def station_note(p, result):
    count,sensitive,(delta,where) = station_audit(p,result)
    return (f'{count} case and station pairs have two equally near elements. For {sensitive}, '
            'switching elements would exceed the stated agreement band evaluated against the smaller '
            'magnitude. '+(f'Largest difference {delta:.2f} plf at {where}. ' if where else '')+
            'Keep the lower coordinate consistently for schedules and drawings. '
            'Use all cell centres in the design envelope.')
