"""Exact interval checks for rounded engineering records.

All arithmetic before display uses rational numbers. The enclosure is sharp
for a multilinear product of separately bounded observations on a box. For
correlated errors the interval may be wider than the attainable range. A
bound that straddles a limit is reported as unresolved.
"""
from fractions import Fraction
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Range:
    low:Fraction
    value:Fraction
    high:Fraction

    def __post_init__(self):
        if not self.low<=self.value<=self.high:raise ValueError('inverted interval')

    def __add__(self,other):
        return Range(self.low+other.low,self.value+other.value,self.high+other.high)

    def __sub__(self,other):
        return Range(self.low-other.high,self.value-other.value,self.high-other.low)

    def __mul__(self,other):
        corners=(self.low*other.low,self.low*other.high,self.high*other.low,self.high*other.high)
        return Range(min(corners),self.value*other.value,max(corners))

    @classmethod
    def reading(cls,value,radius=0):
        if radius<0:raise ValueError('negative uncertainty')
        return cls(value-radius,value,value+radius)

    def margin(self,comparison,tolerance):
        if comparison=='<=':return Range(tolerance-self.high,tolerance-self.value,tolerance-self.low)
        if comparison=='>=':return Range(tolerance+self.low,tolerance+self.value,tolerance+self.high)
        if comparison=='==':
            near=0 if self.low<=0<=self.high else min(abs(self.low),abs(self.high))
            return Range(tolerance-max(abs(self.low),abs(self.high)),tolerance-abs(self.value),tolerance-near)
        raise ValueError('expected <=, >= or ==')

    def display(self):
        points=[float(v) for v in (self.low,self.value,self.high)]
        if not all(map(math.isfinite,points)):raise ValueError('too large for display')
        return points


def widths(product,spec):
    import balance
    rad=spec.get('radius',{})
    increment=spec.get('resolution',{})
    if not isinstance(rad,dict) or not isinstance(increment,dict) or set(rad)&set(increment):
        raise ValueError('use one source of uncertainty per column')
    if not (set(rad)|set(increment))<=product.keys():raise ValueError('unknown bounded column')
    values={}
    for k in product:
        if k in rad:values[k]=balance.number(rad[k])
        elif k in increment:values[k]=balance.number(increment[k])/2
        else:values[k]=Fraction(0)
        if values[k]<0:raise ValueError('negative radius or resolution')
    return values


def compare(plan,files):
    import balance
    if set(plan)-{'mode','unit','tolerance','left','right','sense'}:raise ValueError('unsupported check option')
    unit=plan['unit']
    ratio,dim=balance.scale([unit])
    comparison=plan.get('sense','==')
    tolerance=balance.number(plan['tolerance'])
    if tolerance<0 or comparison not in ('<=','>=','=='):raise ValueError('invalid relation')
    left,right=plan['left'],plan['right']
    def selection(s):
        return {k:v for k,v in s.items() if k not in ('radius','resolution','sum')}
    if selection(left)==selection(right) or len(left['by'])!=len(right['by']):
        raise ValueError('distinct selectors with matching keys required')
    a,na=balance.totals(left,files,dim,intervals=True)
    b,nb=balance.totals(right,files,dim,intervals=True)
    missing=a.keys()-b.keys()
    extra=b.keys()-a.keys()
    counts=dict(certified=0,unresolved=0,violated=0)
    nominal=0
    worst=None
    conversion=Range.reading(1/ratio)
    for k in sorted(a.keys()&b.keys()):
        delta=(a[k]-b[k])*conversion
        margin=delta.margin(comparison,tolerance)
        state='certified' if margin.low>=0 else 'violated' if margin.high<0 else 'unresolved'
        nominal+=int(margin.value<0)
        counts[state]+=1
        if worst is None or margin.low<worst[0]:worst=margin.low,k,margin,state
    output=dict(ok=not (missing or extra or counts['violated'] or counts['unresolved']),
                unit=unit,sense=comparison,tolerance=float(tolerance),rows=[na,nb],
                only_left=len(missing),only_right=len(extra),nominal_outside=nominal,**counts)
    if missing:output['unmatched_left']=min(missing)
    if extra:output['unmatched_right']=min(extra)
    if worst is not None:
        _,k,margin,state=worst
        output.update(key=k,worst_state=state,margin=float(margin.low),margin_bounds=margin.display(),
                      left_bounds=(a[k]*conversion).display(),right_bounds=(b[k]*conversion).display(),
                      order='lower, nominal, upper')
    return output
