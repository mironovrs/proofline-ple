"""Replay a finite design lower bound without the numerical optimization library.

Each row contains either independent coefficient radii or named signed load
factors. A shared shock can move several coefficients and a constant together.
For a fixed decision, the absolute responses in decreasing order solve the
continuous knapsack. Freeze a maximizing scenario at that decision. The
corresponding row remains necessary at every feasible alternative.

Nonnegative multiples of any such rows yield a weak-duality lower bound
after minimizing over the box. A cost lattice can tighten this bound. A
nonzero gap does not imply that the incumbent is suboptimal. This certificate
concerns the encoded model, never the source of the engineering assumptions.
"""
from dataclasses import dataclass
from fractions import Fraction
import math
import re


def number(x):
    if type(x) not in (int,float) or not abs(x)<=10**13:raise ValueError('finite model number')
    return Fraction(str(x))


def multiplier(value):
    if type(value)!=str or not re.fullmatch(r'\d{1,72}(?:/[1-9]\d{0,71})?',value):
        raise ValueError('nonnegative rational multiplier')
    return Fraction(value)


def dot(a,x):
    return sum((c*x[i] for i,c in a.items()),Fraction())


def domains(data):
    v=data['variables']
    if not isinstance(v,dict) or not 1<=len(v)<=1800:raise ValueError('design size')
    if not isinstance(data['rows'],list) or not 1<=len(data['rows'])<=4200:raise ValueError('constraint count')
    result={}
    for k,item in v.items():
        low=number(item.get('min',0))
        high=number(item['max'])
        integer=item.get('integer',True)
        if type(integer)!=bool or low<0:raise ValueError('variable type or sign')
        if integer:low,high=Fraction(math.ceil(low)),Fraction(math.floor(high))
        if low>high:raise ValueError('empty variable domain')
        result[k]=low,high,number(item.get('cost',0)),integer
    return result


def responses(row,variables):
    if 'drivers' in row and 'radius' in row:raise ValueError('choose one uncertainty representation')
    if 'drivers' in row:
        drivers=row['drivers']
        if not isinstance(drivers,dict) or not drivers:raise ValueError('empty drivers')
        for k,r in drivers.items():
            if (not isinstance(k,str) or not k or len(k)>80 or not isinstance(r,dict)
                 or set(r)-{'a','offset'} or not r or not isinstance(r.get('a',{}),dict)):
                raise ValueError('driver needs signed coefficients or a signed offset')
            a=r.get('a',{})
            if not set(a)<=set(variables) or not (a or 'offset' in r):raise ValueError('driver fields')
            yield k,({key:number(c) for key,c in a.items()},number(r.get('offset',0)))
    else:
        for k,w in row.get('radius',{}).items():
            if k not in variables or number(w)<0:raise ValueError('unknown radius or negative magnitude')
            yield k,({k:number(w)},Fraction())


def extreme(shocks,x,gamma):
    """Positive adverse direction. Negating the vector realizes the lower extreme."""
    values={k:dot(col,x)+offset for k,(col,offset) in shocks.items()}
    if not 0<=gamma<=len(values):raise ValueError('uncertainty budget')
    left=gamma
    weights={}
    for k,v in sorted(values.items(),key=lambda z:(-abs(z[1]),z[0])):
        if not left or not v:break
        take=min(left,Fraction(1))
        weights[k]=take if v>0 else -take
        left-=take
    return weights,dot(weights,values)


@dataclass
class Cuts:
    bounds:dict
    objective:Fraction
    planes:list
    issues:list
    active:dict
    exact_rows:int


def generate(data,values):
    box=domains(data)
    if set(values)!=set(box):raise ValueError('unmatched variables')
    x={k:number(v) for k,v in values.items()}
    issues=[]
    for k,(a,b,_,integral) in box.items():
        if not a<=x[k]<=b or integral and x[k].denominator!=1:
            issues.append({'variable':k,'reason':'domain'})
    planes=[]
    closest=None
    witness={}
    seen=0
    for i,r in enumerate(data['rows']):
        a={k:number(c) for k,c in r['a'].items()}
        if not a or not set(a)<=set(box) or not set(r)&{'max','min'}:raise ValueError('incomplete constraint')
        axis=dict(responses(r,box))
        seen+=len(a)+sum(len(col)+1 for col,b in axis.values())
        if seen>110000:raise ValueError('large bound')
        gamma=number(r.get('gamma',len(axis)))
        z,d=extreme(axis,x,gamma)
        movement={}
        intercept=Fraction()
        for k,w in z.items():
            col,b=axis[k]
            intercept+=w*b
            for key,a_k in col.items():movement[key]=movement.get(key,Fraction())+w*a_k
        lhs=dot(a,x)
        for limit,sign in [('max',1),('min',-1)]:
            if limit not in r:continue
            end=number(r[limit])
            # All cuts are Ax <= b. A shock changes the constant as well
            # as the coefficients. Keep both extremes to strengthen a lower bound.
            plane={k:sign*v for k,v in a.items()}
            planes.append((plane,sign*end))
            if z:
                adverse=plane.copy()
                for key,val in movement.items():adverse[key]=adverse.get(key,Fraction())+val
                planes.append((adverse,sign*end-intercept))
                if dot(adverse,x)-(sign*end-intercept)!=sign*(lhs-end)+d:
                    raise ValueError('shock reconstruction')
            gap=sign*(end-lhs)-d
            if gap<0:issues.append(dict(row=i,side=limit,shortfall=str(-gap)))
            score=gap/max(1,abs(end),abs(lhs),d)
            if axis and (closest is None or score<closest):
                closest=score
                witness=dict(row=i,side=limit,gamma=str(gamma),nominal=str(lhs),
                             shock={k:str(sign*v) for k,v in z.items()},worst=str(lhs+sign*d),margin=str(gap))
    cost=sum((u[2]*x[k] for k,u in box.items()),Fraction())
    return Cuts(box,cost,planes,issues,witness,len(data['rows']))


def lattice(bounds,value):
    """Round toward the next attainable cost grid. Never use a float here."""
    offset=Fraction()
    terms=[]
    for low,high,c,integral in bounds.values():
        if low==high:offset+=low*c
        elif c:
            if not integral:return value,None
            terms.append(abs(c))
    if not terms:return offset,None
    den=math.lcm(*(v.denominator for v in terms))
    step=Fraction(math.gcd(*(int(v*den) for v in terms)),den)
    return offset+math.ceil((value-offset)/step)*step,step


def round_rows(cuts):
    """If the left side belongs to offset + g*Z, round the upper bound down.

    Add the cut only for a strict improvement, leaving the original planes
    available as well. A moving continuous variable disables the operation.
    """
    strengthened=[]
    for a,b in cuts.planes:
        fixed=Fraction()
        units=[]
        for k,c in a.items():
            lo,hi,_,integer=cuts.bounds[k]
            if lo==hi:fixed+=c*lo
            elif c:
                if not integer:break
                units.append(abs(c))
        else:
            if not units:continue
            den=math.lcm(*(x.denominator for x in units))
            step=Fraction(math.gcd(*(int(x*den) for x in units)),den)
            cap=fixed+math.floor((b-fixed)/step)*step
            if cap<b:strengthened.append((a,cap))
    return Cuts(cuts.bounds,cuts.objective,cuts.planes+strengthened,cuts.issues,cuts.active,cuts.exact_rows)


def evaluate(cuts,weights):
    if not isinstance(weights,list) or len(weights)>len(cuts.planes):raise ValueError('multiplier count')
    # For feasible x and lambda >= 0, c.x + lambda.(A.x-b) <= c.x.
    grad={k:v[2] for k,v in cuts.bounds.items()}
    fixed=Fraction()
    used=set()
    for i,raw in weights:
        if type(i)!=int or not 0<=i<len(cuts.planes) or i in used:raise ValueError('cut index')
        used.add(i)
        lam=multiplier(raw)
        a,b=cuts.planes[i]
        fixed-=lam*b
        for k,v in a.items():grad[k]+=lam*v
    base=fixed+sum(min(u[0]*grad[k],u[1]*grad[k]) for k,u in cuts.bounds.items())
    lower,mesh=lattice(cuts.bounds,base)
    if not cuts.issues and lower>cuts.objective:raise ValueError('inconsistent lower bound')
    return dict(cost=str(cuts.objective),before_rounding=str(base),lower=str(lower),
                step=None if mesh is None else str(mesh),feasible=not cuts.issues,
                optimal=not cuts.issues and lower==cuts.objective,
                gap=None if cuts.issues else str(cuts.objective-lower),
                adverse=cuts.active,failures=cuts.issues[:4],rows=cuts.exact_rows,
                scope='Exact for decimal readings of this model and decision. Row numbers start at zero.')


def replay(data,values,report):
    """Rebuild the supporting halfspaces. Treat every supplied claim as untrusted."""
    checked=evaluate(round_rows(generate(data,values)),report['weights'])
    if report!={**checked,'weights':report['weights']}:raise ValueError('the bound does not replay')
    return checked


def propose(cuts):
    """Use a continuous relaxation for hints only. Weak duality needs no solver status."""
    from scipy.optimize import linprog
    from scipy.sparse import coo_array
    import numpy as np
    keys=list(cuts.bounds)
    index={k:i for i,k in enumerate(keys)}
    nz=[(r,index[k],float(q)) for r,(a,_) in enumerate(cuts.planes) for k,q in a.items() if q]
    if not nz:return []
    ii,jj,vv=zip(*nz)
    shape=(len(cuts.planes),len(index))
    a=coo_array((np.array(vv),(np.array(ii,dtype=np.int32),np.array(jj,dtype=np.int32))),shape=shape).tocsc()
    out=linprog(c=[float(cuts.bounds[k][2]) for k in keys],A_ub=a,b_ub=[float(b) for _,b in cuts.planes],
                bounds=[(float(cuts.bounds[k][0]),float(cuts.bounds[k][1])) for k in keys],
                method='highs',options={'time_limit':1.5})
    if not out.success:return []
    best=[]
    bound=Fraction(evaluate(cuts,best)['before_rounding'])
    pairs=[(i,Fraction(str(float(-v)))) for i,v in enumerate(out.ineqlin.marginals)
           if math.isfinite(v) and -1.e20<=v<-1.e-28]
    # Rational reconstructions and the original parsed decimals are all
    # candidates. Retain the strongest independently valid certificate.
    for den in [10**5,10**9,None]:
        test=[[i,str(v.limit_denominator(den) if den else v)] for i,v in pairs]
        score=Fraction(evaluate(cuts,test)['before_rounding'])
        if score>bound:bound,best=score,test
    return best


def certify(data,values):
    cuts=round_rows(generate(data,values))
    weights=propose(cuts) if not cuts.issues else []
    report={**evaluate(cuts,weights),'weights':weights}
    replay(data,values,report)
    return report
