"""Catalogue sizing on a forest with mutually exclusive independent standby feeds.

The input for each segment is a sequence of (additive loss, additive cost).
At a transfer station its normal and backup feeders both cost money. A load
downstream sees the larger of the two source drops, never their sum. Each
backup must start at an independent ideal source. Losses are nonnegative
and do not change with the selected path. Branch losses beyond the given
network are outside the calculation.
"""
from collections import defaultdict
from fractions import Fraction


def _value(x):
    v = Fraction(str(x))
    if v<0:
        raise ValueError('negative increments unsupported')
    return v


def levels(parents):
    """Return source-first order, independent of how the register is sorted."""
    rest = set(parents)
    order = []
    while rest:
        ready = sorted(k for k in rest if parents[k] is None or parents[k] in order)
        if not ready:
            raise ValueError('unknown upstream branch or cyclic feed')
        order.extend(ready)
        rest.difference_update(ready)
    return order


def _frontier(rows, cap):
    # For equal cost prefer smaller maximum drop and then stable identifiers.
    choice = {}
    for q,c,design in rows:
        if q<=cap and (q not in choice or (c,design)<choice[q]):
            choice[q] = c,design
    front = []
    for q in sorted(choice):
        c,design = choice[q]
        if not front or c<front[-1][1]:
            front.append((q,c,design))
    if not front:
        raise ValueError('no sizing within the path limit')
    return front


def _join(a,b,cap):
    """Parallel combination in O(len(a)+len(b)) breakpoints before sorting.

    At each distinct allowance each sibling can take its cheapest affordable
    design. One index always increases. Both begin below their first option.
    """
    def rows():
        i = j = -1
        while i+1<len(a) or j+1<len(b):
            if j+1==len(b) or (i+1<len(a) and a[i+1][0]<b[j+1][0]):
                i+=1
            elif i+1==len(a) or b[j+1][0]<a[i+1][0]:
                j+=1
            else:
                i+=1
                j+=1
            if min(i,j)<0:
                continue
            yield max(a[i][0],b[j][0]),a[i][1]+b[j][1],a[i][2]+b[j][2]
    return _frontier(rows(),cap)


def select(parents, alternatives, options, max_drop):
    """Return the chosen option index for each physically installed feeder.

    parents[k] is another primary key or None at a root. alternatives[k] is
    an optional backup key feeding the same station. Only nonnested transfer
    stations are admitted. Exact comparison is on the given decimal losses.
    """
    cap = _value(max_drop)
    backup = set(alternatives.values())
    if (not parents or not set(alternatives)<=set(parents) or len(backup)!=len(alternatives)
            or backup&set(parents) or set(parents)|backup!=set(options)):
        raise ValueError('inconsistent feeder identifiers')
    order = levels(parents)
    children = defaultdict(list)
    transferred = set()
    for k in order:
        top = parents[k]
        children[top].append(k)
        if top in transferred:
            if k in alternatives:
                raise ValueError('nested transfer feeds unsupported')
            transferred.add(k)
        if k in alternatives:
            transferred.add(k)
    single = {k:_frontier(((_value(q),_value(c),((k,i),))
                           for i,(q,c) in enumerate(choices)),cap)
              for k,choices in options.items()}
    dp = {}
    def downstream(k):
        merged = [(Fraction(),Fraction(),())]
        for branch in children[k]:
            merged = _join(merged,dp[branch],cap)
        return merged

    # A backup starts at its own source. Its constraint never includes the
    # normal upstream drop. Separate the backup check while the common tail
    # is still visible. Only normal losses propagate farther upstream.
    for k in reversed(order):
        tail = downstream(k)
        if k in alternatives:
            other = single[alternatives[k]]
            def composite():
                j = len(other)-1
                for q,c,path in tail:
                    while j>=0 and q+other[j][0]>cap:
                        j -= 1
                    if j<0:
                        break
                    yield q,c+other[j][1],path+other[j][2]
            tail = _frontier(composite(),cap)
        if len(single[k])*len(tail)>1_500_000:
            raise ValueError('too many catalogue pairs')
        dp[k] = _frontier(((q+r,c+d,s+t) for q,c,s in single[k] for r,d,t in tail),cap)
    loss,cost,design = downstream(None)[-1]
    result = dict(design)
    if set(result)!=set(options) or len(result)!=len(design):
        raise ArithmeticError('incomplete catalogue assignment')
    return result
