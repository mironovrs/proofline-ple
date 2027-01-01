"""Minimum-stage generator pickup under a specified algebraic voltage-dip model.

Each transfer is irreversible. State S is the set of connected loads at
steady operation. A nonempty next block B has dip 100*start(B) divided by
(source + run(S) + start(B)). Recovery time is affine in dip. This is a
specified screening model, not an electromechanical transient simulation.
"""
from fractions import Fraction
from functools import lru_cache
import math


def number(x):
    v = Fraction(str(x))
    if max(v.numerator.bit_length(),v.denominator.bit_length()) > 180:
        raise ValueError('unsupported precision')
    return v


def plan(loads, required, *, source, kva, dip, intercept, slope, seconds):
    """Return one exact minimum-count, then minimum-peak plan under fixed caps.

    Each entry in loads maps an identifier to (running kVA, starting kVA).
    The required set is a subset of the first block. The set may be empty.
    The second tie-break minimizes the sum of squared dips below the optimal
    global peak. Doing that within each local (count, peak) choice would be
    incorrect when a larger, earlier peak already determines the maximum.
    """
    if not 1<=len(loads)<=15 or not set(required)<=loads.keys():
        raise ValueError('unsupported or unknown load set')
    tags = sorted(loads)
    if any(not isinstance(k,str) or not k.strip() for k in tags):
        raise ValueError('load identifier')
    source,kva,dip,intercept,slope,seconds = map(number,(source,kva,dip,intercept,slope,seconds))
    if min(source,kva,dip,seconds)<=0 or min(intercept,slope)<0:
        raise ValueError('invalid generator or transient data')
    if intercept>seconds:
        raise ValueError('recovery cannot be met')
    if slope:
        dip = min(dip,(seconds-intercept)/slope)
    run = [number(loads[k][0]) for k in tags]
    start = [number(loads[k][1]) for k in tags]
    if min(run+start)<=0 or sum(run)>kva:
        raise ValueError('invalid load or steady overload')
    scale = math.lcm(*(x.denominator for x in run+start+[source]))
    if scale.bit_length()>232:
        raise ValueError('incompatible load precision')
    count = 1<<len(tags)
    fixed = sum(1<<j for j,k in enumerate(tags) if k in required)
    full = count-1
    base = int(source*scale)
    def sums(values):
        totals = [0]
        for x in values:
            extra = int(x*scale)
            totals.extend([a+extra for a in totals])
        return totals
    runs,starts = sums(run),sums(start)

    def options(mask,cap):
        free = full ^ mask
        must = fixed if not mask else 0
        opt = free ^ must
        a = opt
        budget = cap.numerator*(base+runs[mask])
        factor = 100*cap.denominator-cap.numerator
        while True:
            add = a|must
            if add and starts[add]*factor<=budget:
                yield add
            if not a:
                return
            a = (a-1)&opt

    @lru_cache(None)
    def solve(mask):
        if mask == full:
            return 0,0,1
        best,n,d = count+1,0,1
        for add in options(mask,dip):
            m = mask|add
            n0 = 100*starts[add]
            d0 = base+runs[mask]+starts[add]
            if m==full:
                return 1,n0,d0
            k,u,v = solve(m)
            if k>=best:
                continue
            if n0*v<u*d0:
                n0,d0 = u,v
            if k+1<best or (k+1==best and n0*d<n*d0):
                best,n,d = k+1,n0,d0
        return best,n,d

    length,n,d = solve(0)
    if length>len(tags):
        raise ValueError('no admissible pickup sequence')
    peak = Fraction(n,d)

    @lru_cache(None)
    def smooth(mask):
        if mask==full:
            return Fraction(), ()
        k = solve(mask)[0]
        best = None
        for add in options(mask,peak):
            m = mask|add
            if (k==1)!=(m==full) or solve(m)[0]!=k-1:
                continue
            if m!=full:
                _,u,v = solve(m)
                if u*peak.denominator>v*peak.numerator:
                    continue
            cost,path = smooth(m)
            delta = Fraction(100*starts[add],base+runs[mask]+starts[add])
            candidate = cost+delta*delta,(add,)+path
            if best is None or candidate<best:
                best = candidate
            if k==1:
                break
        if best is None:
            raise ArithmeticError('loss of reachable state')
        return best

    sequence = smooth(0)[1]
    result = []
    mask = 0
    for add in sequence:
        ids = tuple(k for j,k in enumerate(tags) if add>>j&1)
        loss = Fraction(100*starts[add],base+runs[mask]+starts[add])
        result.append((ids,Fraction(starts[add],scale),Fraction(runs[mask],scale),
                       loss,intercept+slope*loss))
        mask |= add
    return result


def solve(doc):
    """Typed request for the same model outside a particular workbook."""
    fields = {'system','loads','first','rating_kva','xd_pu','dip_pct','intercept_s','s_per_pct','max_s'}
    if set(doc)!=fields or doc['system']!='pickup':
        raise ValueError('supply the generator screening model and all limits')
    loads,required = doc['loads'],doc['first']
    if (not isinstance(required,list) or not all(isinstance(s,str) for s in required)
            or not isinstance(loads,dict) or not 1<=len(loads)<=12 or
            any(not isinstance(k,str) or len(k)>48 or not isinstance(pair,list) or len(pair)!=2
                for k,pair in loads.items())):
        raise ValueError('one to twelve labeled pairs and a list of first-step tags')
    vals = [doc[k] for k in fields-{'system','loads','first'}]+[v for pair in loads.values() for v in pair]
    if any(type(x) not in (int,float) or not -1e15<x<1e15 for x in vals) or doc['xd_pu']<=0:
        raise ValueError('finite machine inputs and positive reactance required')
    rating = number(doc['rating_kva'])
    sequence = plan(loads,required,source=rating/number(doc['xd_pu']),kva=rating,
                    dip=doc['dip_pct'],intercept=doc['intercept_s'],slope=doc['s_per_pct'],
                    seconds=doc['max_s'])
    steps = [dict(tags=list(ids),starting=float(x),prior=float(q),dip=float(v),recovery=float(t))
             for ids,x,q,v,t in sequence]
    return dict(system='pickup',units=dict(starting='kVA',prior='kVA',dip='%',recovery='s'),
                assessment=dict(status='within',first=None,witness=None),
                limits={k:doc[k] for k in sorted(fields-{'system','loads'})},
                scope='Discrete step count, then worst dip, then sum of squared dips. '
                      'Steady recovery between steps, fixed running demands and a common power factor. '
                      'No frequency, inrush waveform, protection or safety conclusion.',
                steps=steps,count=len(steps),maximum_dip=max(s['dip'] for s in steps),
                running_kva=float(sum(number(v[0]) for v in loads.values())))
