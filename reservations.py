"""Half-open shift, equipment rental and water billing periods."""
from collections import defaultdict
import math


def split_time(a,b,period):
    """Yield the exact occupied fraction of each touched period."""
    if b<=a:raise ValueError('nonpositive occupancy')
    for day in range(math.floor(a/period),math.ceil(b/period)):
        share=min(b,(day+1)*period)-max(a,day*period)
        if share>1e-8:yield day,share/(b-a)


def supply(limits,day):
    return limits['exceptions'].get(day,limits['meter'])


def ledger(events,work,pumps,limits):
    water=defaultdict(float)
    shifts=defaultdict(float)
    rentals=defaultdict(float)
    occupied=sorted((a,b) for (_,stage),(a,b,_) in events.items() if stage!='HOLD')
    if any(not (0<=a<b<math.inf) for a,b in occupied) or any(
            b>c+1e-7 for (_,b),(c,_) in zip(occupied,occupied[1:])):
        raise ValueError('single workface overlap or invalid period')
    for (cid,stage),(a,b,duty) in events.items():
        if stage=='HOLD':continue
        for day,frac in split_time(a,b,24):
            water[day]+=work[cid,stage]['draw']*frac
            if duty:
                for unit in duty['units']:rentals[unit,day]+=frac*(b-a)
        for shift,frac in split_time(a,b,12):shifts[shift]+=frac*(b-a)
    trucked=sum(max(0,x-supply(limits,d)) for d,x in water.items())
    if (any(x>supply(limits,d)+limits['supplemental']+.00001 for d,x in water.items()) or
           max(shifts.values(),default=0)>12.00001 or max(rentals.values(),default=0)>24.00001):
        raise ValueError('utility, crew or plant limit')
    total=sum(water.values())
    cost=dict(skid_rental=sum(pumps[k].rent for k,d in rentals),
              attended_shifts=len(shifts)*limits['shift_price'],
              water=((total-trucked)*limits['rates'][0]+trucked*limits['rates'][1])/1000)
    return water,shifts,rentals,cost



def shifted(events,moving,offset):
    out=events.copy()
    if offset:
        for key in moving:
            a,b,duty=events[key]
            out[key]=(round(a+offset,6),round(b+offset,6),duty)
    return out


def bounds(events,moving,limits):
    """Translations of a contiguous block. Keep all existing precedence.

    A circuit's clean, rinse, passivation and hold translate together. The
    fill block follows every hold and cannot move later in this search.
    """
    if not moving or not moving<=events.keys():raise ValueError('unknown block')
    filling=all(stage=='FINAL_FILL' for _,stage in moving)
    first=min(events[k][0] for k in moving)
    last=max(events[k][1] for k in moving if k[1]!='HOLD')
    lo=-first
    hi=0. if filling else limits['due']-last
    for (cid,stage),(a,b,duty) in events.items():
        if (cid,stage) in moving:
            if stage=='HYDRO' or (not filling and stage=='FINAL_FILL'):raise ValueError('mixed block')
            if duty:lo=max(lo,duty['earliest']-a)
            if stage=='CHEM_CLEAN':hi=min(hi,limits['clean_due']-b)
            if stage=='HOLD':
                hi=min(hi,limits['hold_due']-b,
                       min(t[0] for k,t in events.items() if k[1]=='FINAL_FILL')-b)
        elif filling:
            lo=max(lo,b-first)
        elif stage!='HOLD':
            if b<=first:lo=max(lo,b-first)
            elif a>=last:hi=min(hi,a-last)
            else:raise ValueError('work block not contiguous')
    return lo,hi


def offsets(events,moving,work,limits,lo,hi,ticks=1_000_000):
    """Breakpoints of cost and feasibility for a common time translation.

    Between consecutive shift boundaries for all starts and finishes,
    occupancy charges are fixed and day volumes are affine. Intersections
    with regular and total supply limits give the remaining breakpoints.
    Sample both adjacent ticks and each boundary itself to catch a shift
    or a rental day that is billed on only one side.
    """
    if lo>hi or not all(map(math.isfinite,(lo,hi))) or hi-lo>24*45:raise ValueError('translation window')
    left,right=math.ceil(lo*ticks-1e-6),math.floor(hi*ticks+1e-6)
    points={lo,hi}
    for key in moving:
        if key[1]=='HOLD':continue
        for t in events[key][:2]:
            for n in range(math.ceil((t+lo)/12),math.floor((t+hi)/12)+1):
                change=n*12-t
                if lo<change<hi:points.add(change)
    def profile(offset):
        water=defaultdict(float)
        for key,(a,b,_) in events.items():
            if key[1]=='HOLD' or not work[key]['draw']:continue
            move=offset if key in moving else 0
            for day,frac in split_time(a+move,b+move,24):
                water[day]+=work[key]['draw']*frac
        return water
    def ticks_near(x):
        j=math.floor(x*ticks)
        return (i for i in (j-1,j,j+1,j+2) if left<=i<=right)
    candidates=set()
    last=None
    for x in sorted(points):
        candidates.update(ticks_near(x))
        current=profile(x)
        if last is not None:
            for d in last.keys()|current.keys():
                v0,v1=last.get(d,0.),current.get(d,0.)
                m=supply(limits,d)
                for cap in (m,m+limits['supplemental']):
                    if min(v0,v1)<cap<max(v0,v1):
                        z=previous+(x-previous)*(cap-v0)/(v1-v0)
                        candidates.update(ticks_near(z))
        previous,last=x,current
    return [t/ticks for t in sorted(candidates)]


def improve(events,work,pumps,limits,max_trials=5200):
    """Reduce cost without extending the end time, at fixed order and duration.

    Test a bounded sequence of overlapping blocks. This is coordinate descent.
    No global claim follows from finding the best start of one block.
    """
    best=events
    water,_,_,cost=ledger(best,work,pumps,limits)
    def objective(t,price):
        return round(sum(price.values()),7),max(row[1] for row in t.values())
    start=objective(best,cost)
    current=start
    plans=attempts=changes=0
    order=sorted((cid for cid,stage in events if stage=='INITIAL_FLUSH'),
                 key=lambda cid:events[cid,'INITIAL_FLUSH'][0])
    if not order or len(order)>30:return events,water,cost,(0,0,0)
    blocks=[]
    blocks.append({k for k in events if k[1]=='FINAL_FILL'})
    def group(keys):
        return {k for k in events if k[0] in keys and k[1] not in ('HYDRO','FINAL_FILL')}
    for n in dict.fromkeys([len(order),1,2,3]):
        blocks+=[group(order[i:i+n]) for i in range(len(order)-n+1)]
    for j in range(2,len(order)-1):
        blocks.extend([group(order[:j]),group(order[j:])])
    for moving in blocks:
        if not moving or attempts>=max_trials:break
        lo,hi=bounds(best,moving,limits)
        if lo>1.e-7 or hi< -1.e-7:raise ValueError('input sequence outside bounds')
        if hi-lo<1.e-6:continue
        reference=best
        options=offsets(reference,moving,work,limits,max(lo,-192.),min(hi,192.))
        plans+=1
        for x in sorted(options,key=lambda t:(abs(t),t)):
            if attempts>=max_trials:break
            if not x:continue
            attempts+=1
            candidate=shifted(reference,moving,x)
            try:w,_,_,c=ledger(candidate,work,pumps,limits)
            except ValueError:continue
            objective_value=objective(candidate,c)
            if objective_value<current:
                best,water,cost,current=candidate,w,c,objective_value
        changes+=int(best is not reference)
    if current[1]>start[1]+1e-6:raise ValueError('later turnover')
    return best,water,cost,(plans,attempts,changes)



def retained(events,key):
    """Elapsed hours with passivation charge, including idle time before refill."""
    return events[key,'FINAL_FILL'][0]-events[key,'PASSIVATE'][1]


def excess(events,groups):
    return sum(max(0.,retained(events,k)-g.get('hold_max',math.inf)) for k,g in groups.items())


def batches(events,groups,work,pumps,limits):
    """Keep earlier fills available when the last circuit is still developing film.

    Split by release order into one or two contiguous batches. Use the same
    crew and duties. Prefer compliance with the conservative dwell screen
    before comparing cost. No shift or day is billed twice.
    """
    base={k:v for k,v in events.items() if k[1]!='FINAL_FILL'}
    order=sorted(groups,key=lambda k:(base[k,'HOLD'][1],k))
    start=max(b for (_,stage),(_,b,_) in base.items() if stage!='HOLD')
    end=max(v[1] for v in events.values())
    def price(t,c):
        return (round(excess(t,groups),6),round(sum(c.values()),7),max(v[1] for v in t.values()))
    best=events
    water,_,_,cost=ledger(best,work,pumps,limits)
    rank=price(best,cost)
    def possibilities(batch,floor):
        if not batch:
            yield {},floor
            return
        seq=[]
        t=0.
        lower=floor
        upper=end
        for cid in batch:
            a,b,duty=events[cid,'FINAL_FILL']
            length=round(b-a,6)
            lower=max(lower,base[cid,'HOLD'][1]-t,duty['earliest']-t)
            upper=min(upper,base[cid,'PASSIVATE'][1]+groups[cid].get('hold_max',math.inf)-t)
            stop=round(t+length,6)
            seq.append(((cid,'FINAL_FILL'),t,stop,duty))
            t=stop
        upper=min(upper,end-t)
        if lower>upper+1e-7:return
        options={lower,upper}
        for period in (12,24):
            options.update([math.ceil(lower/period)*period,math.floor((upper+t)/period)*period-t])
        for begin in sorted(set(round(z,6) for z in options if lower-1e-7<=z<=upper+1e-7)):
            tasks={k:(round(a+begin,6),round(b+begin,6),d) for k,a,b,d in seq}
            if all(tasks[cid,'FINAL_FILL'][0]>=base[cid,'HOLD'][1] for cid in batch):
                yield tasks,round(begin+t,6)
    count=0
    for j in range(len(order)):
        for early,last in possibilities(order[:j],start):
            for late,final in possibilities(order[j:],last):
                joined={**base,**early,**late}
                if final>end+1.e-7:continue
                count+=1
                try:w,_,_,c=ledger(joined,work,pumps,limits)
                except ValueError:continue
                offer=price(joined,c)
                if offer<rank:
                    best,water,cost,rank=joined,w,c,offer
    return best,water,cost,count
