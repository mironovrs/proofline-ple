"""Independent checks for unexposed-face validation records."""
import csv
from decimal import Decimal
import re
import firstpass
from math import sqrt


def thermal_limits(prediction,observation,components,percent):
    """Keep the primary criterion distinct from the separate noise test."""
    s,d,p=map(firstpass.rational,(prediction,observation,percent))
    terms=[firstpass.rational(x) for x in components]
    if not terms or not (s>=0 and d>0 and 0<p<100) or min(terms)<0:
        raise ValueError('unsupported comparison basis')
    e=s-d
    tol=d*p/100
    v=sum(q*q for q in terms)
    if not 0<=v<=10**12:raise ValueError('uncertainty range')
    joint=float(d+tol) if tol*tol<=v else float(d)+sqrt(v)
    return dict(S=prediction,D=observation,E=float(e),percent=float(100*e/d),
                u=sqrt(v),tolerance=float(tol),inside=abs(e)<=tol,resolved=e*e>v,
                maximum=float(d+tol),minimum=float(d-tol),unqualified_limit=joint)


def exact_minutes(time,signal,limit):
    lo,hi=firstpass.first(time,signal,signal,limit).range_if_certain()
    if lo!=hi:raise ValueError('multiple exact arrivals')
    return lo


def align(predicted,observed):
    """Best common time translation under maximum absolute endpoint error.

    The two extreme delays constrain any translation on opposite sides.
    Their midpoint attains the lower bound. Keep whole-minute rounding out.
    """
    a,b=([firstpass.rational(t) for t in seq] for seq in (predicted,observed))
    if not a or len(a)!=len(b) or min(a+b)<0:raise ValueError('endpoint lists')
    d=[x-y for x,y in zip(a,b)]
    lo,hi=min(d),max(d)
    mid=(hi+lo)/2
    radius=(hi-lo)/2
    if max(abs(x-mid) for x in d)!=radius:raise ArithmeticError('minimax shift')
    return mid,radius


def amendment(text,point,average):
    """Read both endpoint amendments. Keep them out of the signed record."""
    data=list(csv.DictReader(row for row in text.splitlines() if row and not row.startswith('#')))
    def value(label,expected):
        hits=[r for r in data if label in r['metric']]
        if len(hits)!=1:raise ValueError('ambiguous amendment')
        f=firstpass.rational
        if f(hits[0]['as_tested_min'])!=f(expected):raise ValueError('different test reference')
        number=f(hits[0]['revised_min'])
        if number<=0:raise ValueError('invalid revision')
        return number
    p=value('single_point',point)
    m=value('average_rise',average)
    return p,m,min(p,m)


def reporting(point,mean,test_point,test_mean):
    """Compare delays of paired endpoints. Round once per reported endpoint."""
    q,r,x,y=map(firstpass.rational,[point,mean,test_point,test_mean])
    if min(q,r,x,y)<0 or q>r or x>y:raise ValueError('point must govern both histories')
    a,b,c,d=map(firstpass.whole,(q,r,x,y))
    dp,dm=q-x,r-y
    return dict(point=a,mean=b,run_lag=b-a,test_lag=d-c,
                shift_point=a-c,shift_mean=b-d,lag_change=(b-a)-(d-c),
                common=firstpass.whole(abs((dp+dm)/2))*(1 if dp+dm>=0 else -1),
                paired=abs(dm-dp)<1)


def drawing_check(label,target,views):
    """Two page-segmentation reads of one image are correlated observations.

    A target with a unit is weaker than a callout tied to the feature.
    An incompatible explicit callout defeats an unrelated matching number.
    """
    size=Decimal(str(target))
    found,tagged=set(),set()
    for text in views:
        for line in text.splitlines():
            for v in re.findall(r'(?<![\d.,])(\d+(?:\.\d+)?)\s*mm\b',line,re.I):
                found.add(Decimal(v))
            for pattern in FEATURES[label]:
                for v in re.findall(pattern,line,re.I):
                    if re.fullmatch(r'\d+(\.\d+)?',v):tagged.add(Decimal(v))
    if tagged and tagged!={size}:return 'conflict'
    if tagged:return 'linked'
    if size in found:return 'size only'
    return 'unread'


def defensible_radius(raw,labels):
    source=csv.DictReader(line for line in raw.splitlines() if line and not line.startswith('#'))
    exponents={Decimal(row[name]).as_tuple().exponent for row in source for name in labels}
    if len(exponents)!=1:return None
    e=exponents.pop()
    if type(e) is not int or not -8<=e<=0:return None
    return Decimal(5).scaleb(e-1)


def stress(raw,time,avg,peak,mean_limit,point_limit,maximum):
    rad=defensible_radius(raw,['T_unexposed_avg_C','T_unexposed_max_C'])
    if rad is None:return ''
    p=firstpass.envelope(time,peak,point_limit,rad)
    a=firstpass.envelope(time,avg,mean_limit,rad)
    prefix=(f'Display sensitivity only. Perturb each stored mean and maximum independently by up to {rad} °C, '
            'half the last printed increment. Hold the time grid and laboratory limits fixed. '
            'This stress is separate from the prescribed uncertainty terms. ')
    if not (p.certain and a.certain):
        return prefix+'Some endpoints can be censored. Review the unrounded histories.'
    t1,t2=p.range_if_certain()
    u1,u2=a.range_if_certain()
    if not t2<u1 and not u2<t1:return prefix+'The two timing envelopes overlap. Check the first limit.'
    times=tuple(firstpass.whole(v) for v in (t1,t2,u1,u2))
    if times[0]!=times[1] or times[2]!=times[3]:
        return prefix+'At least one crossing can move to another reported minute. Review unrounded values.'
    suffix=(f'Even the earliest and latest possible arrivals report the same times. The point reaches '
            f'its limit at {times[0]} min and the mean at {times[2]} min. ')
    if min(time)<=maximum<=max(time):
        gap=min(firstpass.margin(time,v,z,maximum) for v,z in ((avg,mean_limit),(peak,point_limit)))
        if gap>firstpass.rational(rad):
            suffix+=('At the exact upper acceptance time, the closest approach to either limit up to '
                     f'that time is still {float(gap):.2f} °C short before perturbation. '
                     'Rounding at the displayed precision cannot remove the late bias.')
    return prefix+suffix


FEATURES={
 'Leaf':(r'leaf thickness.{0,30}?([0-9.]+)\s*mm',r'two\s+([0-9.]+)\s*mm.{0,65}?leaves'),
 'Cavity':(r'cavity width.{0,45}?([0-9.]+)\s*mm',r'([0-9.]+)\s*mm\s+open[- ]air cavity'),
 'Overall':(r'overall(?: specimen thickness)?\s*[:=]?\s*([0-9.]+)\s*mm',
            r'overall assembly thickness (?:is )?([0-9.]+)\s*mm'),
 'Wire':(r'gauge\s*\(([0-9.]+)\s*mm',r'gauge\s*\(([0-9.]+)\s*mm'),
 'Pitch':(r'vertical spacing\s*[:=]?\s*([0-9.]+)\s*mm',r'([0-9.]+)\s*mm vertical spacing'),
 'Embedment':(r'embedment into each leaf\s*[:=]?\s*([0-9.]+)\s*mm',r'([0-9.]+)\s*mm embedment')
}


def linked_value(row,target,text,side):
    matches={Decimal(x) for x in re.findall(FEATURES[row][side],' '.join(text.split()),re.I)}
    return matches=={Decimal(str(target))}


def construction(texts):
    patterns=(r'siliceous',r'open[ -]air',r'truss',r'galvanized',r'concrete',r'print(?:ed|ing)')
    return all(all(re.search(r'\b'+p+r'\b',s,re.I) for p in patterns) and
               not re.search(r'\b(?:no|non|not|without)[ -]+(?:siliceous|air cavity|truss|galvanized)\b',s,re.I)
               for s in texts)


def outstanding(entries):
    """Use observed item numbers. Do not prescribe report-specific numbering."""
    labels=[
        (r'\bregime\b','document the flow regime and selection basis'),
        (r'\bsolver package\b','verify the selected solver against its modeling standard'),
        (r'D\*\s*/\s*d[xX]|Pope|resolved.TKE','put the plume and resolved-energy checks in the verification body'),
        (r'through.wall','confirm the through-wall formulation against the case setup'),
        (r'geometry revision','trace the built geometry to the case log'),
        (r'\bpressures?\b','tie each pressure and unit to the correct load case and boundary conditions'),
        (r'sign.off|stamp block','obtain reviewer sign-off only after the remaining items close')]
    actions=[]
    for number,topic,mark in entries:
        if mark!=' ':continue
        reason=next((target for regex,target in labels if re.search(regex,topic,re.I)),None)
        if reason:actions.append(number+' — '+reason+'.')
    return ' '.join(actions)
