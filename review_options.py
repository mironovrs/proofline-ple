"""Exact compression for coincident technical corrections and discrete reissue costs.

A state is (union of sheets committed so far, number of optional edits).
For one such state the price of every future plan is nondecreasing in
accepted extent. Keep its cheapest predecessor and count all histories.
This does not assume that optional costs add independently. Bundles,
overflow, integer days, escalating delay and the dissent ledger are still
evaluated for the joint plan. Worst-case state count remains exponential.
"""
from decimal import Decimal
from dataclasses import dataclass


@dataclass(frozen=True)
class Decision:
    accepted:frozenset
    changed:frozenset
    extent:Decimal
    count:int


def union_options(index,changes,limit=120000):
    """Changes carry (identifier, required, footprint, area). Reject invalid inventories."""
    sheets={index}
    positions={}
    fixed=set()
    area=Decimal(0)
    optional=[]
    def mask(names):
        out=0
        for name in sorted(names):
            out|=1<<positions.setdefault(name,len(positions))
        return out
    seen=set()
    for name,must,items,value in changes:
        amount=Decimal(str(value))
        scope=frozenset(items)
        if not amount.is_finite() or amount<0 or name in seen or not scope:
            raise ValueError('inconsistent review quantities')
        seen.add(name)
        if must:
            fixed.add(name)
            area+=amount
            sheets.update(scope)
        else:
            optional.append((name,mask(scope),amount))
    if len(optional)>400:raise ValueError('large review inventory')
    active={(mask(sheets),0):(area,0,1)}
    for j,(_,new,extra) in enumerate(optional):
        later=active.copy()
        flag=1<<(len(optional)-1-j)
        for (used,k),(amount,bits,n) in active.items():
            state=used|new,k+1
            candidate=amount+extra,bits|flag
            prev=later.get(state)
            if prev is None:later[state]=(*candidate,n)
            else:
                prior,tag,m=prev
                if candidate[0]<prior or (candidate[0]==prior and candidate[1]>tag):
                    later[state]=(*candidate,m+n)
                else:later[state]=(prior,tag,m+n)
            if len(later)>limit:raise ValueError('review union state limit')
        active=later
    if sum(n for amount,tag,n in active.values())!=1<<len(optional):
        raise ValueError('lost review histories')
    for (used,k),(amount,bits,n) in active.items():
        labels={name for j,(name,_,_) in enumerate(optional)
                if bits & (1<<(len(optional)-1-j))}
        if len(labels)!=k:raise ValueError('inconsistent edit count')
        yield Decision(frozenset(fixed|labels),
                       frozenset(name for name,i in positions.items() if used&(1<<i)),amount,n)
