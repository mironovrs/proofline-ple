"""Allocate period charges over reserved or attended time, using exact decimal inputs."""
from collections import defaultdict
from fractions import Fraction
from math import ceil, floor, fsum, isclose


def _number(x):
    return Fraction(str(x))


def bills(uses, rate, window, *, reserved=False):
    """Split half-open uses of a single asset into billing windows starting at zero.

    Rows are (account, begin, end, hours). For a reservation, use hours=None
    and merge duplicate or overlapping reservations from the same account.
    For attendance, spread hours uniformly over the stated time. Distinct
    accounts cannot occupy one resource at the same time.
    """
    window,rate = _number(window),_number(rate)
    if rate<0 or window<=0:
        raise ValueError('invalid rate or period')
    slots = []
    for key, start, stop, effort in uses:
        start,stop = _number(start),_number(stop)
        if not 0<=start<stop or stop/window>100000:
            raise ValueError('invalid service dates')
        if reserved != (effort is None):
            raise ValueError('specify hours for attendance only')
        load = 1 if reserved else _number(effort)/(stop-start)
        if not 0<=load<=1:
            raise ValueError('service exceeds booked time')
        if load:
            slots.append((start,stop,key,load))

    merged = []
    for start,stop,key,load in sorted(slots,key=lambda x:x[:2]):
        if merged and merged[-1][1]>start:
            if not reserved or merged[-1][2]!=key:
                raise ValueError('concurrent use of one resource')
            old,left,_,_ = merged[-1]
            merged[-1] = old,max(stop,left),key,load
        else:
            merged.append((start,stop,key,load))
    usage = defaultdict(lambda:defaultdict(Fraction))
    for start,stop,key,load in merged:
        for i in range(floor(start/window),ceil(stop/window)):
            inside = min(stop,(i+1)*window)-max(start,i*window)
            usage[i][key] += inside*load
    amounts = defaultdict(Fraction)
    for by_key in usage.values():
        whole = sum(by_key.values())
        if not 0<whole<=window:
            raise ValueError('period overbooked')
        for key,h in by_key.items():
            amounts[key] += h*rate/whole
    if sum(amounts.values()) != len(usage)*rate:
        raise ArithmeticError('period charges do not close')
    return dict(amounts)


def apportioned(schedule, plan, doses, groups, pumps, products, terms, rules, costs):
    """One or more activities per stage. Returns unrounded USD per circuit.

    Pumped volumes, cleaner contacts and metered charges use the submitted
    ledger. For proportional shares only, tiny upward duration rounding in a
    printed occupancy cannot generate extra billed labor.
    """
    def activity(r):
        return r['circuit_id'],r['stage']
    durations = defaultdict(Fraction)
    draws = defaultdict(Fraction)
    orders = defaultdict(Fraction)
    held = defaultdict(list)
    attended = defaultdict(list)
    for r in schedule:
        k = r['circuit_id']
        a,b = _number(r['start_h']),_number(r['finish_h'])
        durations[activity(r)] += b-a
        draws[k] += _number(r['water_draw_gal'])
        if r['skid_id']:
            for u in r['skid_id'].split('+'):
                held[u].append((k,a,b,None))
    for d in doses:
        orders[d['circuit_id']] += int(d['packages'])*_number(products[d['product_id']]['price'])
    if set(durations)!=set(plan) or set(draws)!=set(groups):
        raise ValueError('missing scope for allocations')
    for r in schedule:
        k,stage = activity(r)
        if stage=='HOLD':
            continue
        a,b = _number(r['start_h']),_number(r['finish_h'])
        line = plan[k,stage]
        if stage=='HYDRO':
            hours = _number(groups[k]['hydro'])
        else:
            q = 60*_number(line['flow_gpm'])
            v,s = _number(line['circuit_volume_gal']),_number(line['system_volume_gal'])
            if stage in ('INITIAL_FLUSH','DRAIN_RINSE'):
                hours = int(line['passes'])*v/q
            elif stage=='CHEM_CLEAN':
                hours = max(v/q,_number(terms['contact']))
            elif stage in ('PASSIVATE','FINAL_FILL'):
                if stage=='FINAL_FILL' and line['turnover_method']!='RETAIN_AND_TOP_UP':
                    raise ValueError('unrecognized filling basis')
                hours = (v if stage=='PASSIVATE' else s-v)/q+_number(terms['circulate'])
            else:
                raise ValueError('unknown work')
        full = durations[k,stage]
        if hours>full+Fraction(1,1_000_000) or hours<0:
            raise ValueError('insufficient occupied time')
        attended[r['crew_id']].append((k,a,b,min(hours,full)*(b-a)/full))
    parts = {k:dict.fromkeys(('skid_rental','attended_shifts','water','discharge','haul','chemicals'),0)
             for k in groups}
    for unit, uses in held.items():
        for k,fee in bills(uses,pumps[unit].rent,24,reserved=True).items():
            parts[k]['skid_rental'] += fee
    for crew, uses in attended.items():
        for k,fee in bills(uses,rules['shift_price'],12).items():
            parts[k]['attended_shifts'] += fee
    for (k,_), r in plan.items():
        route = {'SEWER':'discharge','HAUL':'haul','NONE':None}[r['discharge_route']]
        if route:
            parts[k][route] += _number(r['discharge_volume_gal'])*_number(rules[route])/1000
    total = sum(draws.values())
    if total<=0:
        raise ValueError('empty water account')
    for k,item in parts.items():
        item['chemicals'] = orders[k]
        item['water'] = _number(costs['water'])*draws[k]/total
    for col in next(iter(parts.values())):
        if not isclose(fsum(row[col] for row in parts.values()),costs[col],abs_tol=.0051,rel_tol=0):
            raise ValueError('unbalanced circuit shares for '+col)
    return parts


def table(parts):
    labels = ['Circuit','Skids','Crew','Water','Sewer','Haul','Chemicals','Total']
    lines = ['| '+' | '.join(labels)+' |','|'+'---|'*len(labels)]
    for k, row in sorted(parts.items()):
        v = list(row.values())
        lines.append('| '+k+' | '+' | '.join(f'{float(value):,.2f}' for value in v+[sum(v)])+' |')
    return '\n'.join(lines)
