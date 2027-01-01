"""Two-capacity bin packing with an exact reserve for a later signing pass.

For a file holding n sheets of total size s, adding d units to each sheet is
safe precisely when d <= (capacity-s)/n. No distribution is assumed. The
uniform amount is a bound on the growth of EACH sheet, not a forecast.
"""
from fractions import Fraction
from math import lcm


def quantity(value):
    return Fraction(str(value))


def reserve(files, cap):
    c=quantity(cap)
    return min((c-sum(quantity(page.size) for page in group))/len(group) for group in files)


def pack(sheets, cap, pages):
    """Minimize file count, maximize minimum extra size per sheet, then per file.

    Keep discipline groups together. Symmetry is between bins with identical
    size and page count. No two merely close floating point states are merged.
    """
    cap=quantity(cap)
    pages=quantity(pages)
    values=[quantity(x.size) for x in sheets]
    if cap<=0 or pages<1 or pages.denominator!=1 or any(v<0 for v in values):
        raise ValueError('invalid packing limits or sheet size')
    if not values:return []
    limit=int(pages)
    unit=lcm(cap.denominator, *(v.denominator for v in values))
    cap=int(cap*unit)
    groups={}
    for i,(sh,value) in enumerate(zip(sheets,values)):
        amount,indices=groups.setdefault(sh.prefix,(0,[]))
        indices.append(i)
        groups[sh.prefix]=amount+int(value*unit),indices
    order=sorted(groups.values(),key=lambda g:(-g[0],-len(g[1]),g[1][0]))
    if any(size>cap or len(ids)>limit for size,ids in order):return None
    count=len(sheets)
    total=sum(amount for amount,_ in order)
    low=max((total+cap-1)//cap,(count+limit-1)//limit)
    for k in range(low,len(order)+1):
        state=[(cap,0)]*k
        bins=[[] for _ in range(k)]
        seen=set()
        optimum=None
        allocation=None
        ceiling=min([Fraction(k*cap-total,count)]+
                    [Fraction(cap-size,len(ids)) for size,ids in order])
        ceiling2=min((k*cap-total)//k,cap-order[0][0])

        def place(i):
            nonlocal allocation,optimum
            if optimum==(ceiling,ceiling2):
                return
            if sum(n==0 for _,n in state)>len(order)-i:
                return
            if optimum is not None:
                d,size=optimum
                # Both reserves decrease as more sheets enter a bin.
                gap=min(rest*d.denominator-n*d.numerator for rest,n in state if n)
                if gap<0 or (gap==0 and min(rest for rest,n in state)<=size):
                    return
            signature=i,tuple(sorted(state))
            if signature in seen:return
            seen.add(signature)
            if i==len(order):
                score=min(Fraction(rest,n) for rest,n in state),min(rest for rest,n in state)
                if optimum is None or score>optimum:
                    optimum=score
                    allocation=[sorted(indices) for indices in bins]
                return
            size,indices=order[i]
            tried=set()
            for j in sorted(range(k),key=lambda j:(-state[j][0],state[j][1])):
                rest,n=state[j]
                if (rest,n) in tried or rest<size or n+len(indices)>limit:continue
                tried.add((rest,n))
                bins[j].extend(indices)
                state[j]=rest-size,n+len(indices)
                place(i+1)
                state[j]=rest,n
                del bins[j][-len(indices):]
        place(0)
        if allocation is not None:
            return [[sheets[i] for i in ids] for ids in sorted(allocation)]
    return None
