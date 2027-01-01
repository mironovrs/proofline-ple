"""Exact rational inclusion bounds for a single residual on a measurement box.

For a polynomial that is affine in each input separately, all extrema occur
at vertices. With powers, tensor Bernstein coefficients bound the range.
Subdivide ambiguous boxes only. A negative margin at an evaluated point is
a counterexample. An outer bound by itself is never labelled a witness.
"""
from fractions import Fraction
from itertools import product
from math import comb,prod,isfinite
from metrology import Range
from relations import Source,polynomial
import balance


def point(poly,x):
    return sum(c*prod(z**i for z,i in zip(x,p) if i) for p,c in poly.items())


def coefficients(power,degree,a,b):
    """Bernstein coefficients of x**power on [a,b], elevated to degree."""
    if a==b:return [a**power]*(degree+1)
    if not power:return [Fraction(1)]*(degree+1)
    scale=comb(degree,power)
    return [sum(comb(j,k)*comb(degree-j,power-k)*a**(power-k)*b**k
                for k in range(max(0,power+j-degree),min(power,j)+1))/scale
            for j in range(degree+1)]


def bounds(poly,dimensions,sources,raw):
    """Outer residual range and actual extreme vertices, in the chosen unit."""
    low,high=raw
    factors=[]
    for i,(src,n,l,h) in enumerate(zip(sources,dimensions,low,high)):
        a,b=src.convert(l),src.convert(h)
        factors.append({p:coefficients(p,n,a,b) for p in {t[i] for t in poly}})
    left=right=None
    small=large=None
    for indices in product(*(range(d+1) for d in dimensions)):
        v=sum(c*prod(f[k][j] for f,k,j in zip(factors,p,indices) if k) for p,c in poly.items())
        if left is None or v<left:left=v
        if right is None or v>right:right=v
        if all(j in (0,d) for j,d in zip(indices,dimensions)):
            x=tuple(l if j==0 else h for j,l,h in zip(indices,low,high))
            if small is None or v<small[0]:small=v,x
            if large is None or v>large[0]:large=v,x
    return left,right,small,large


def check(poly,sources,readings,sense,tolerance,degree,branches=12,analytic=True):
    centre=point(poly,[s.convert(x) for s,x in zip(sources,readings)])
    initial=(tuple(x-s.radius for x,s in zip(readings,sources)),
             tuple(x+s.radius for x,s in zip(readings,sources)))
    def margin(v):return Range.reading(v).margin(sense,tolerance).value
    lowest=highest=(margin(centre),centre,readings)
    def assess(box):
        nonlocal lowest,highest
        l,h,a,b=bounds(poly,degree,sources,box)
        for v,x in (a,b):
            sample=(margin(v),v,x)
            lowest=min(lowest,sample)
            highest=max(highest,sample)
        return l,h,box
    cells=[assess(initial)]
    cuts=0
    stationary=False
    axes=[i for i,n in enumerate(degree) if n>=2]
    while True:
        result=Range(min(v[0] for v in cells),centre,max(v[1] for v in cells))
        m=result.margin(sense,tolerance)
        status='certified' if m.low>=0 else 'violated' if m.high<0 else 'unresolved'
        if (status!='unresolved' or cuts>=branches or not axes or lowest[0]<0<=highest[0]):break
        if not cuts and analytic:
            from quadratic_box import exact
            limits=exact(poly,degree,sources,readings,point)
            if limits is not None:
                stationary=True
                (a,x),(b,y)=limits
                if not result.low<=a<=centre<=b<=result.high:raise ValueError('inconsistent critical point')
                for v,raw in ((a,x),(b,y)):
                    sample=(margin(v),v,raw)
                    lowest=min(lowest,sample)
                    highest=max(highest,sample)
                cells=[(a,b,initial)]
                axes=[]
                continue
        # If both outcomes have already been witnessed, refinement is futile.
        def score(cell):
            lo,hi,_=cell
            r=Range(lo,lo,hi).margin(sense,tolerance)
            return -r.low if lowest[0]>=0 else r.high
        target=max(range(len(cells)),key=lambda i:score(cells[i]))
        l,h,(low,high)=cells.pop(target)
        dim=max(axes,key=lambda i:(high[i]-low[i])/sources[i].radius)
        middle=(low[dim]+high[dim])/2
        cells.append(assess((low,high[:dim]+(middle,)+high[dim+1:])))
        cells.append(assess((low[:dim]+(middle,)+low[dim+1:],high)))
        cuts+=1
    if not (m.low<=lowest[0]<=highest[0]<=m.high):raise ValueError('inconclusive enclosure')
    return status,result,m,lowest,highest,cuts,stationary


def define(plan):
    if set(plan)!={'mode','inputs','left','right','unit','sense','tolerance'}:
        raise ValueError('equation fields must be explicit')
    groups=plan['inputs']
    if not isinstance(groups,list) or not 1<=len(groups)<=5:raise ValueError('expected one to five tables')
    sources=[]
    seen=set()
    used=set()
    count=None
    for spec in groups:
        if set(spec)-{'file','member','sheet','rows','by','columns'}:raise ValueError('unexpected selector')
        cols=spec['columns']
        by=spec['by']
        if not isinstance(by,list) or len(by)>6 or len(set(by))!=len(by) or not all(type(k)==str and k for k in by):
            raise ValueError('expected distinct literal join columns')
        if count is not None and count!=len(by):raise ValueError('join widths differ')
        count=len(by)
        if not isinstance(cols,dict) or not 1<=len(cols)<=8:raise ValueError('empty or oversized column set')
        key=tuple(spec.get(k) for k in ('file','member','sheet','rows'))
        if key in seen:raise ValueError('declare each source table once')
        seen.add(key)
        for name,field in cols.items():
            src=Source.create(name,field)
            if (key,src.column) in used:raise ValueError('reuse a single name for a repeated field')
            if src.column in by:raise ValueError('identifier used as a quantity')
            used.add((key,src.column))
            sources.append(src)
    if len(sources)>8:raise ValueError('use at most eight symbols')
    return sources


def load(groups,files):
    tables=[]
    for spec in groups:
        by=spec['by']
        records={}
        for row in balance.table({k:v for k,v in spec.items() if k not in ('columns','by')},files):
            if not all(type(row[c]) in (str,int) and str(row[c]).strip() and
                       not str(row[c]).startswith('=') for c in by):
                raise ValueError('literal keys required')
            key=tuple(str(row[c]) for c in by)
            if key in records or len(records)>=1200:raise ValueError('duplicate key or over 1200 rows')
            records[key]=tuple(balance.number(row[a[0]]) for a in spec['columns'].values())
        if not records:raise ValueError('empty table')
        if tables and records.keys()!=tables[0].keys():
            bad=min(records.keys()^tables[0].keys())
            raise ValueError('unmatched key '+str(bad)[:95])
        tables.append(records)
    return tables


def compare(plan,files,rows=None):
    sources=define(plan)
    unit=plan['unit']
    poly=polynomial(sources,plan['left'],plan['right'],unit)
    tolerance=balance.number(plan['tolerance'])
    sense=plan['sense']
    if sense not in ('<=','>=','==') or tolerance<0:raise ValueError('invalid comparison')
    degree=[max(p[i] for p in poly) if s.radius else 0 for i,s in enumerate(sources)]
    tables=load(plan['inputs'],files)
    expense=prod(n+1 for n in degree)*len(poly)
    size=expense*len(tables[0])
    if size>180000:raise ValueError('split the table or simplify the equation')
    budget=(300000-size)//(expense*2)
    counts=dict(certified=0,unresolved=0,violated=0)
    worst=None
    violation=None
    splits=critical=0
    for key in sorted(tables[0]):
        readings=tuple(z for table in tables for z in table[key])
        status,result,m,low,high,n,stationary=check(poly,sources,readings,sense,tolerance,degree,min(budget,12))
        critical+=int(stationary)
        budget-=n+int(stationary)
        splits+=n
        counts[status]+=1
        if rows is not None:rows[key]=(status,m.display())
        if worst is None or m.low<worst[0]:
            worst=m.low,dict(key=key,worst_state=status,margin_bounds=m.display(),residual_bounds=result.display())
        if low[0]<0 and (violation is None or low[0]<violation[0]):violation=low[0],key,readings,low
    report=dict(ok=counts['certified']==len(tables[0]),unit=unit,sense=sense,tolerance=float(tolerance),
                matched=len(tables[0]),subdivisions=splits,quadratic_checks=critical,**counts,**worst[1],
                order='lower, nominal, upper',scope='declared units, polynomial and input intervals only')
    if violation:
        _,key,readings,(margin,v,x)=violation
        if any(abs(a-b)>s.radius for a,b,s in zip(readings,x,sources)):raise ValueError('witness domain')
        if point(poly,[s.convert(a) for a,s in zip(x,sources)])!=v or not isfinite(float(v)):
            raise ValueError('witness arithmetic')
        report['counterexample']=dict(key=key,residual=str(v),margin=str(margin),
             values={s.name:[str(a),s.unit] for a,s in zip(x,sources)})
    return report
