"""Serial schedule generation for rigid blocks of renewable resource requests.

Each reservation uses a half-open [first, stop) interval. Precedence applies
to the occupied portion of a block; a residual stock reservation can last longer.
"""
from collections import defaultdict
from dataclasses import dataclass
import heapq
import math
import random


@dataclass(frozen=True)
class Use:
    resource:str
    first:int
    stop:int
    amount:float


@dataclass
class Block:
    key:str
    duration:int
    after:set
    uses:list


def compile_profiles(blocks,capacities):
    profiles={}
    for b in blocks:
        if b.key in profiles or b.duration<1:
            raise ValueError('repeated or empty block')
        daily=defaultdict(float)
        for u in b.uses:
            if u.first<0 or u.stop<u.first or u.amount<0 or not math.isfinite(u.amount):
                raise ValueError('invalid reservation')
            for d in range(u.first,u.stop):
                daily[(u.resource,d)]+=u.amount
        order=[]
        for (resource,d),val in daily.items():
            cap=capacities[resource]
            if cap<val-1e-8:
                raise ValueError('demand exceeds capacity for '+resource+' at '+b.key)
            if val>0:
                order.append((resource,d,val,cap-val+1e-9))
        # Test heavy renewable draws first. For a conflict find the first
        # day at which the identical draw can fit, skipping impossible days.
        order.sort(key=lambda t:(-t[2]/capacities[t[0]], t[1]))
        profiles[b.key]=order
    return profiles


def replay(blocks,capacities,starts):
    """Second pass using event sweeps, independent of the search's dense arrays."""
    events=defaultdict(lambda:defaultdict(float))
    finish={b.key:starts[b.key]+b.duration for b in blocks}
    if set(starts)!=set(finish):
        raise ValueError('schedule coverage')
    for b in blocks:
        start=starts[b.key]
        if start<0 or type(start)!=int or any(finish[k]>start for k in b.after):
            raise ValueError('time or precedence violation')
        for u in b.uses:
            events[u.resource][start+u.first]+=u.amount
            events[u.resource][start+u.stop]-=u.amount
    peaks={}
    for resource,changes in events.items():
        total=peak=0
        for d,delta in sorted(changes.items()):
            total+=delta
            if total>capacities[resource]+1e-6 or total<-.00001:
                raise ValueError('resource overload: '+resource)
            peak=max(peak,total)
        peaks[resource]=round(peak,5)
    return dict(makespan=max(finish.values()),sum_completion=sum(finish.values()),peaks=peaks)


def priority_decoder(blocks,capacities,deadline):
    profiles=compile_profiles(blocks,capacities)
    ids=[b.key for b in blocks]
    successors={k:[] for k in ids}
    for b in blocks:
        for pred in sorted(b.after):
            successors[pred].append(b.key)
    durations={b.key:b.duration for b in blocks}
    releases={b.key:max([b.duration]+[u.stop for u in b.uses]) for b in blocks}
    indegree={b.key:len(b.after) for b in blocks}
    span=sum(max([b.duration]+[u.stop for u in b.uses]) for b in blocks)+1
    if span>50000 or len(ids)>2000 or not ids:
        raise ValueError('unsupported search size')
    tail={}
    def path(k,visiting):
        if k in visiting:
            raise ValueError('cyclic dependence')
        if k not in tail:
            tail[k]=durations[k]+max((path(j,visiting|{k}) for j in successors[k]),default=0)
        return tail[k]
    for k in ids:
        path(k,set())
    def decode(rank):
        pending=indegree.copy()
        ready=[(rank[k],k) for k in ids if not pending[k]]
        heapq.heapify(ready)
        starts=dict.fromkeys(ids,0)
        use={r:[0.]*span for r in capacities}
        while ready:
            _,k=heapq.heappop(ready)
            s=starts[k]
            conditions=profiles[k]
            while True:
                for r,d,val,limit in conditions:
                    series=use[r]
                    if series[s+d]>limit:
                        while series[s+d]>limit:
                            s+=1
                        break
                else:
                    break
            starts[k]=s
            for r,d,val,limit in conditions:
                use[r][s+d]+=val
            for j in successors[k]:
                starts[j]=max(starts[j],s+durations[k])
                pending[j]-=1
                if not pending[j]:
                    heapq.heappush(ready,(rank[j],j))
        ends=[starts[k]+durations[k] for k in ids]
        released=max(starts[k]+releases[k] for k in ids)
        obj=(max(0,released-deadline),sum(ends),max(ends))
        return obj,starts,released
    utilization={k:sum(v/capacities[r] for r,d,v,c in prof) for k,prof in profiles.items()}
    def draw(n,rng):
        # Priority perturbations explore exchanges among simultaneously ready lifts.
        if n==0:
            rank={k:i for i,k in enumerate(ids)}
        elif n==1:
            rank={k:durations[k] for k in ids}
        else:
            t=rng.uniform(-.25,1.25)
            work=rng.uniform(-.45,.8)
            amp=rng.choice([2.,6.,14.,36.])
            rank={k:-tail[k]*t+work*utilization[k]+amp*rng.random() for k in ids}
        return rank
    return ids,decode,draw,max(tail.values())


def optimize(blocks,capacities,deadline,trials=96,seed=13,method='local'):
    """A bounded population of distinct schedules with rank exchange and reinsertion."""
    if trials<1 or method not in ('local','restart'):
        raise ValueError('bad search configuration')
    ids,decode,draw,lower=priority_decoder(blocks,capacities,deadline)
    rng=random.Random(seed)
    best=None
    frontier=[]
    pool=[]
    for n in range(trials):
        if method=='restart' or n<32 or n%11==0:
            rank=draw(n,rng)
        else:
            ordering=list(pool[int(rng.random()**2*len(pool))][1])
            for _ in range(rng.choice((1,1,2,3,6))):
                i=rng.randrange(len(ids))
                j=rng.randrange(len(ids))
                if rng.random()<.5:
                    ordering[i],ordering[j]=ordering[j],ordering[i]
                else:
                    ordering.insert(j,ordering.pop(i))
            rank={k:i for i,k in enumerate(ordering)}
        obj,starts,released=decode(rank)
        frontier.append([n+1,obj[2],obj[1],released])
        if best is None or obj<best[0]:
            best=obj,starts,released
        if method=='local' and (len(pool)<16 or obj<pool[-1][0]):
            signature=tuple(starts.values())
            if all(p[2]!=signature for p in pool):
                pool.append((obj,tuple(sorted(ids,key=lambda k:(rank[k],k))),signature))
                pool.sort()
                del pool[16:]
    stats=replay(blocks,capacities,best[1])
    stats['last_release']=best[2]
    stats.update(critical_path=lower,samples=frontier,seed=seed,method=method)
    return best[1],stats
