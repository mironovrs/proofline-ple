"""Extrema of moving integrals of overlapping, piecewise affine rates.

For a fixed interval length w, let F(t) = integral from t to t+w of the
total rate r. Between knots of r(t) and r(t+w), F'(t)=r(t+w)-r(t)
is affine. The endpoints and its possible zero suffice. On a regular
billing grid only the neighboring admissible starts need consideration.
No time stepping, decimal rounding or assumption that the largest value
occurs when an activity begins.
"""
from bisect import bisect_right
from collections import defaultdict
from fractions import Fraction as Q
import math


def exact(v):
    if isinstance(v,bool):
        raise ValueError('numeric input required')
    if isinstance(v,Q):
        return v
    from balance import number
    return number(v)


def bounded(v):
    if v.denominator.bit_length()>12000 or v.numerator.bit_length()>18000:
        raise ValueError('too much rational precision for this check')
    return v


def envelope(periods, domain, width, step=None):
    """Report exact total, extrema, earliest times and a direct witness check.

    periods contains (begin, end, rate_at_start, rate_just_before_end).
    Intervals are additive on [begin, end). Gaps carry zero. The first
    grid start, if any, is the beginning of domain. Only full windows count.
    """
    left,right=map(exact,domain)
    width=exact(width)
    if not 0<width<=right-left:
        raise ValueError('window must fit inside the horizon')
    last=right-width
    if step is not None:
        step=exact(step)
        if step<=0:
            raise ValueError('invalid start spacing')
        final=(last-left)//step

    changes=defaultdict(lambda:[Q(),Q()])
    changes[left]
    changes[right]
    original=[]
    for r in periods:
        a,b,v,w=map(exact,r)
        if not left<=a<b<=right:
            raise ValueError('event outside horizon or empty')
        if len(original)>=7200:
            raise ValueError('split the study into smaller groups')
        slope=(w-v)/(b-a)
        changes[a][0]+=v
        changes[a][1]=bounded(changes[a][1]+slope)
        changes[b][0]-=w
        changes[b][1]=bounded(changes[b][1]-slope)
        original.append((a,b,v,w))
    if not original:
        raise ValueError('provide at least one segment')

    knots=sorted(changes)
    value=slope=area=Q()
    state={}
    previous=left
    for t in knots:
        dt=t-previous
        area=bounded(area+dt*(value+slope*dt/2))
        value=bounded(value+slope*dt+changes[t][0])
        slope=bounded(slope+changes[t][1])
        state[t]=(area,value,slope)
        previous=t
    if value or slope:
        raise ArithmeticError('rate events did not close')

    def at(t):
        k=knots[bisect_right(knots,t)-1]
        a,v,m=state[k]
        dt=t-k
        return a+dt*(v+m*dt/2),v+m*dt,m

    events={left,last}
    events.update(t for t in knots if left<t<last)
    events.update(t-width for t in knots if left<t-width<last)
    ordered=sorted(events)
    for a,b in zip(ordered,ordered[1:]):
        _,v0,m0=at(a)
        _,v1,m1=at(a+width)
        if m1!=m0:
            t=bounded(a+(v0-v1)/(m1-m0))
            if a<t<b:
                events.add(t)
    if step is not None:
        aligned={left,left+final*step}
        for t in events:
            j=(t-left)//step
            aligned.add(left+j*step)
            if j<final:
                aligned.add(left+(j+1)*step)
        events=aligned

    lo=hi=None
    for t in sorted(events):
        y=bounded(at(t+width)[0]-at(t)[0])
        if lo is None or y<lo[0]:
            lo=(y,t)
        if hi is None or y>hi[0]:
            hi=(y,t)

    def verify(length,t,length_area):
        # Integrate each clipped original segment separately as a trapezoid.
        v=Q()
        for start,end,p,q in original:
            a=max(start,t)
            b=min(end,t+length)
            if a<b:
                v=bounded(v+(b-a)*((end-a+end-b)*p+(a-start+b-start)*q)/(2*(end-start)))
        if v!=length_area:
            raise ArithmeticError('independent interval integral differs')

    verify(right-left,left,area)
    for amount,t in {lo,hi}:
        verify(width,t,amount)
    return dict(total=area,minimum=lo,maximum=hi,events=len(knots),tested=len(events))


def query(plan, files):
    """One capacity row per resource. Each activity row contributes a rate."""
    from balance import scale,table,number
    required={'mode','left','right','horizon','width','time','sense','measure'}
    if set(plan)-required-{'step','tolerance'} or not required<=plan.keys():
        raise ValueError('incomplete or unexpected rolling parameters')
    a,b=plan['left'],plan['right']
    both={'file','sheet','member','rows','by','unit'}
    if (set(a)-both-{'start','finish','rate','end_rate','id'} or set(b)-both-{'limit'} or
            not all(isinstance(s.get('by'),list) and len(s['by'])<=6 for s in (a,b)) or
            len(a['by'])!=len(b['by'])):
        raise ValueError('invalid rolling table selectors')
    if (plan['mode']!='window' or plan['sense'] not in ('<=','>=') or
        plan['measure'] not in ('average','amount') or not isinstance(plan['horizon'],list)
        or len(plan['horizon'])!=2):
        raise ValueError('expected average or amount, upper or lower limit, and two horizon times')
    for s,base in [(a,['id','start','finish','rate']+(['end_rate'] if 'end_rate' in a else [])),(b,['limit'])]:
        labels=s['by']+[s[k] for k in base]
        if len(set(labels))!=len(labels) or not all(isinstance(c,str) and c.strip() for c in labels):
            raise ValueError('need distinct column names')
    def key(row,names):
        fields=tuple(row[k] for k in names)
        if any(type(x) not in (str,int) or not str(x).strip() or str(x).startswith('=') for x in fields):
            raise ValueError('unreadable group or activity')
        return tuple(map(str,fields))
    def report_number(v):
        x=float(v)
        if not math.isfinite(x) or (x==0 and v!=0):
            raise ValueError('report scale')
        return x
    time=plan['time']
    if time not in ('s','min','h','day'):
        raise ValueError('explicit time units required')
    amount=plan['measure']=='amount'
    factor,units=scale([a['unit'],time] if amount else [a['unit']])
    target,expected=scale([b['unit']])
    if units!=expected:
        raise ValueError('time integration and limit units differ')
    width=number(plan['width'])
    if width<=0 or ('step' in plan and number(plan['step'])<=0):
        raise ValueError('positive duration and start step required')
    factor/=target*(1 if amount else width)
    tol=number(plan.get('tolerance',0))
    if tol<0:
        raise ValueError('negative tolerance')
    capacity={}
    events=defaultdict(dict)
    for row in table(b,files):
        k=key(row,b['by'])
        if k in capacity:
            raise ValueError('capacity must be unique')
        capacity[k]=number(row[b['limit']])
    for row in table(a,files):
        k=key(row,a['by'])
        ident=key(row,[a['id']])[0]
        if ident in events[k]:
            raise ValueError('duplicate activity within a resource')
        events[k][ident]=tuple(number(row[c]) for c in
                            [a['start'],a['finish'],a['rate'],a.get('end_rate',a['rate'])])
    if not capacity or events.keys()!=capacity.keys():
        raise ValueError('different activity and capacity group sets')
    low=plan['sense']=='>='
    worst=None
    tested=bad=0
    for k in sorted(events):
        result=envelope(events[k].values(),plan['horizon'],width,plan.get('step'))
        y,t=result['minimum' if low else 'maximum']
        reading=y*factor
        margin=(reading-capacity[k] if low else capacity[k]-reading)+tol
        bad+=int(margin<0)
        tested+=result['tested']
        if worst is None or margin<worst:
            worst=margin
            active=[tag for tag,(x,z,_,_) in events[k].items() if x<t+width and z>t]
            witness=dict(key=k,start=report_number(t),finish=report_number(t+width),
                         observed=report_number(reading),limit=report_number(capacity[k]),
                         margin=report_number(margin),overlaps=len(active),sample=sorted(active)[:4])
    return dict(ok=bad==0,outside_tolerance=bad,matched=len(events),unit=b['unit'],time=time,
                sense=plan['sense'],tolerance=report_number(tol),measure=plan['measure'],
                checked_extrema=tested,starts='aligned' if 'step' in plan else 'continuous',
                assumptions='Add simultaneous linear rates, zero in gaps. Only complete windows within horizon.',
                **witness)


HELP=('Mode window. Example {"mode":"window","left":{"file":"events.csv","by":["bus"],'
      '"id":"tag","start":"a","finish":"b","rate":"kw","unit":"kW"},'
      '"right":{"file":"caps.csv","by":["bus"],"limit":"max","unit":"kWh"},'
      '"time":"min","width":15,"horizon":[0,60],"sense":"<=","measure":"amount"}. '
      'Use time s, min, h or day. Each row contributes a constant rate or a linear ramp with optional '
      'end_rate column. Sum overlaps, assume zero in gaps. Use amount or average. All full windows or '
      'an optional positive start step aligned to horizon start. One limit per group. Optional tolerance '
      'in the right unit. Use an inclusive upper or lower limit.')
