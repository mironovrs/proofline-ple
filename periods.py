"""Serial calendar search with non-additive meter, shift and rental costs."""
import math
from circuits import ledger,occupancies


def schedule_options(g,c,limits):
    """For each fleet composition use its quickest duty with the operating reserve."""
    fast={}
    for o in g['options']:
        if o['required']>.99*o['available']:continue
        u=o['units']
        if u not in fast or o['flow']>fast[u]['flow']:fast[u]=o
    for o in fast.values():
        d=occupancies(g,o['flow'],c)
        yield o,{k:math.ceil(v*1e5)/1e5 for k,v in d.items()}


def refine(groups,c,l,pumps,initial,width=12,lock_finish=False):
    """Search shift-aligned starts and continuous occupancy windows.

    Slots never overlap except for independent, unattended holds. Each partial
    sequence is priced over the union of occupied periods. Keep several prefixes
    to allow a locally dearer choice to share the next rental day or shift.
    """
    base,work,water,first_cost,trials=initial
    fixed={k:v for k,v in base.items() if k[1]=='HYDRO'}
    start=max((v[1] for v in fixed.values()),default=0.)
    order=sorted(groups,key=lambda k:base[k,'INITIAL_FLUSH'][0])
    active=('INITIAL_FLUSH','CHEM_CLEAN','DRAIN_RINSE','PASSIVATE')
    deadline=min(l['due'],max(v[1] for v in base.values())) if lock_finish else l['due']
    all_opts={k:list(schedule_options(g,c,l)) for k,g in groups.items()}
    needed={k:min(sum(d[stage] for stage in active) for opt,d in opts) for k,opts in all_opts.items()}
    trailing=sum(min(d['FINAL_FILL'] for opt,d in opts) for opts in all_opts.values())
    horizon=l['clean_due']
    counts=0
    beam=[(fixed,start)]
    for i,k in enumerate(order):
        g=groups[k]
        retained={}
        draw=work[k,'DRAIN_RINSE']['draw']
        opts=all_opts[k]
        # A lower bound ignores water restrictions and assumes the fastest equipment
        # for every remaining job. All treatment holds must end before final fills.
        latest=deadline-trailing-max(groups[b]['hold']+sum(needed[r] for r in order[i+1:j+1])
                                     for j,b in enumerate(order) if j>=i)
        for events,t in beam:
            for duty,d in opts:
                earliest=max(t,duty['earliest'])
                shift=math.ceil(earliest/12)
                starts={earliest}
                starts.update(12*j for j in range(shift,min(shift+(22 if i==0 else 3),int(horizon//12)+1)))
                hours={d['DRAIN_RINSE']}
                if draw>l['meter']:
                    lo=draw/(l['meter']+l['supplemental'])
                    hi=draw/l['meter']
                    # Also allow a partial first and last day on either side of midnight.
                    for idx in range(max(1,math.floor(4*(lo-1))),math.ceil(4*hi)+1):
                        hours.add(max(6*idx,d['DRAIN_RINSE']))
                else:hours.add(max(4.,d['DRAIN_RINSE']))
                for a in sorted(starts):
                    for h in sorted(hours):
                        proposed=events.copy()
                        finish=a
                        for stage in active:
                            stop=round(finish+(h if stage=='DRAIN_RINSE' else d[stage]),5)
                            proposed[k,stage]=(finish,stop,duty)
                            finish=stop
                        end=finish+g['hold']
                        if proposed[k,'CHEM_CLEAN'][1]>horizon or end>l['hold_due'] or finish>latest+1e-6:continue
                        counts+=1
                        try:
                            day,shifts,rentals,price=ledger(proposed,work,pumps,l)
                        except ValueError:continue
                        proposed[k,'HOLD']=(finish,end,None)
                        # Last-day footprint and fleet mix distinguish prefixes with different
                        # extension costs. Pruning by partial price is heuristic.
                        z=math.floor(finish/24)
                        state=(int(finish//6),round(day.get(z,0)/1000),
                               tuple(sorted(u for u,r in rentals if r==z)),
                               tuple(sorted({u for u,r in rentals})))
                        cost=sum(price.values())
                        key=(cost,finish,duty['power'])
                        if state not in retained or key<retained[state][0]:
                            retained[state]=(key,proposed,finish)
        ranked=sorted(retained.values(),key=lambda x:x[0])
        if not ranked:return initial
        # Reserve a portion of the beam for early finishes.
        early=sorted(retained.values(),key=lambda x:(x[2],x[0]))[:width//4]
        kept=ranked[:width-len(early)]+early
        beam=[(proposal,t) for key,proposal,t in {id(row[1]):row for row in kept}.values()]

    best=sum(first_cost.values())
    chosen=base,work,water,first_cost
    for prefix,t in beam:
        first=max(v[1] for v in prefix.values())
        for begin in sorted({first,12*math.ceil(first/12),24*math.ceil(first/24)}):
            proposal=prefix.copy()
            curr=begin
            for k in sorted(order,key=lambda k:prefix[k,'PASSIVATE'][2]['units']):
                opt=prefix[k,'PASSIVATE'][2]
                duration=occupancies(groups[k],opt['flow'],c)['FINAL_FILL']
                last=round(curr+math.ceil(duration*1e5)/1e5,5)
                proposal[k,'FINAL_FILL']=(curr,last,opt)
                curr=last
            if curr>deadline:continue
            counts+=1
            try:day,shifts,rentals,price=ledger(proposal,work,pumps,l)
            except ValueError:continue
            price.update(haul=first_cost['haul'],discharge=first_cost['discharge'])
            if sum(price.values())<best-1.e-6:
                best=sum(price.values())
                chosen=proposal,work,day,price
    for k in groups:
        groups[k]['duty']=chosen[0][k,'PASSIVATE'][2]
        groups[k]['initial_cost']=sum(first_cost.values())
    return *chosen,trials+counts



def optimize(groups,c,l,pumps,initial):
    """Keep the original plan and the cheapest search result without delaying it, for comparison."""
    from copy import copy
    first=max(v[1] for v in initial[0].values())
    proposals=[initial]
    # Run independent search prefixes under the initial deadline, a four-day extension
    # and the full contract window. The changing bound also changes heuristic pruning.
    count=initial[-1]
    for cap in sorted({first,min(l['due'],first+4*24),l['due']}):
        limits=copy(l)
        limits['due']=cap
        result=refine(groups,c,limits,pumps,initial)
        proposals.append(result)
        count+=result[-1]-initial[-1]
    def rank(p):return sum(p[3].values()),max(row[1] for row in p[0].values())
    no_later=min((v for v in proposals if rank(v)[1]<=first),key=rank)
    from reservations import improve,batches,excess
    before=min(proposals,key=rank)
    def screen(p):
        return (round(excess(p[0],groups),6),*rank(p))
    # A shorter passive wait can require an extra attended shift. Compare
    # elapsed time at film concentration first, then bill the full plan.
    def make(priced):
        events,water,cost,stats=priced
        cost.update(haul=before[3]['haul'],discharge=before[3]['discharge'])
        return events,before[1],water,cost
    moved=improve(before[0],before[1],pumps,l)
    choices=[*proposals,make(moved)]
    plans,attempts,changes=moved[-1]
    fills=0
    for candidate in (before,choices[-1]):
        trial=batches(candidate[0],groups,candidate[1],pumps,l)
        choices.append(make(trial))
        fills+=trial[-1]
        if moved[0] is before[0]:break
    best=min(choices,key=screen)
    count+=attempts+fills
    for k,g in groups.items():
        g['duty']=best[0][k,'PASSIVATE'][2]
        g['comparisons']=[rank(x) for x in (initial,no_later,before,best)]
        g['wait_over']=[screen(x)[0] for x in (initial,no_later,before,best)]
        g['translation']=plans,attempts,changes,fills
    return *best[:4],count
