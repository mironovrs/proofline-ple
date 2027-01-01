"""Small mixed-integer design models with an explicit budget for uncertain coefficients.

In each row, any subset of coefficients can move adversarially within their
listed radii, with total absolute fractional movement at most gamma. Variables
are nonnegative. The LP dual of the continuous knapsack yields a linear
counterpart. The postsolve check sorts the products directly without reusing
the counterpart. Optional named drivers move an affine combination of
coefficients together. Signs within a driver are retained before taking
absolute values. No expressions are executed.
"""
import math
import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_array
import proof_bound


def finite(x):
    if type(x) not in (int,float) or not math.isfinite(x) or abs(x)>1e13:
        raise ValueError('coefficients and finite bounds must be numbers with magnitude <= 1e13')
    return float(x)


def penalty(products,gamma):
    ordered=sorted(products,reverse=True)
    if not 0<=gamma<=len(ordered) or any(t<0 for t in ordered):
        raise ValueError('invalid uncertainty set')
    whole=math.floor(gamma)
    tail=0. if whole==len(ordered) else (gamma-whole)*ordered[whole]
    return math.fsum(ordered[:whole])+tail


def threshold(products,allowance):
    """Largest budget for which this design survives. Report the first fractional shock.

    The adversary spends on the largest products first, then at most one
    partial coefficient. Stop when the cumulative contribution would exceed
    the available margin. A full box and a nominal violation are distinct.
    """
    ranked=sorted(products.items(),key=lambda kv:(-kv[1],kv[0]))
    if not math.isfinite(allowance) or any(t<0 or not math.isfinite(t) for _,t in ranked):
        raise ValueError('finite allowance and nonnegative shocks required')
    if allowance<0:return {'max_gamma':None,'box_safe':False,'reason':'nominal violation'}
    if math.fsum(products.values())<=allowance:
        return {'max_gamma':len(ranked),'box_safe':True}
    lo,hi=0,len(ranked)
    while hi-lo>1:
        j=(lo+hi)//2
        if math.fsum(q for _,q in ranked[:j])<=allowance:lo=j
        else:hi=j
    key,driver=ranked[lo]
    portion=(allowance-math.fsum(q for _,q in ranked[:lo]))/driver
    return {'max_gamma':lo+min(1.,max(0.,portion)),'box_safe':False,
            'next_coefficient':key,'full_shocks':lo}


def parse(data):
    vs=data['variables']
    if not isinstance(vs,dict) or not 1<=len(vs)<=1800:raise ValueError('1 to 1800 variables')
    variables={}
    for k,item in vs.items():
        if not isinstance(k,str) or not 1<=len(k)<=80:raise ValueError('variable name')
        lo=finite(item.get('min',0))
        hi=finite(item['max'])
        if lo<0 or lo>hi:raise ValueError('require 0 <= min <= max for '+k)
        if type(item.get('integer',True)) is not bool:raise ValueError('integer is a boolean')
        variables[k]=(lo,hi,finite(item.get('cost',0)),int(item.get('integer',True)))
    rows=[]
    for i,r in enumerate(data['rows']):
        def vals(d):
            if not isinstance(d,dict) or not set(d)<=vs.keys():raise ValueError(f'unknown variable in row {i}')
            return {k:finite(x) for k,x in d.items()}
        a=vals(r['a'])
        if 'drivers' in r:
            rad={k:({v:float(d) for v,d in col.items()},float(offset))
                 for k,(col,offset) in proof_bound.responses(r,vs)}
        else:
            radius=vals(r.get('radius',{}))
            if min(radius.values(),default=0)<0:raise ValueError('negative radius')
            rad={k:({k:v},0.) for k,v in radius.items()}
        gamma=finite(r.get('gamma',len(rad)))
        if not 0<=gamma<=len(rad):raise ValueError('radius or gamma')
        low=finite(r['min']) if 'min' in r else -math.inf
        high=finite(r['max']) if 'max' in r else math.inf
        if not a or low>high or not set(r)&{'min','max'}:raise ValueError(f'invalid row {i}')
        rows.append((str(r.get('id',i))[:96],a,low,high,rad,gamma,str(r.get('unit',''))[:24]))
    if (not 1<=len(rows)<=4200 or sum(len(a)+sum(len(col)+1 for col,c in d.values())
                                       for _,a,_,_,d,_,_ in rows)>85000 or
            sum(len(d) for _,_,_,_,d,_,_ in rows)>5000):raise ValueError('model size')
    return variables,rows


def verify(variables,rows,x):
    if set(x)!=set(variables):raise ValueError('decision vector')
    for k,(lo,hi,c,integer) in variables.items():
        if not math.isfinite(x[k]) or x[k]<lo-1e-7 or x[k]>hi+1e-7 or (integer and x[k]!=round(x[k])):
            raise ValueError('postsolve variable '+k)
    out=[]
    headroom=[]
    for name,a,lo,hi,rad,gamma,unit in rows:
        lhs=math.fsum(w*x[k] for k,w in a.items())
        damage={k:abs(math.fsum([b]+[d*x[v] for v,d in col.items()])) for k,(col,b) in rad.items()}
        stress=penalty(damage.values(),gamma)
        allowance=min(lhs-lo,hi-lhs)
        margin=allowance-stress
        limit=lo if lhs-lo<hi-lhs else hi
        scale=max(1.,abs(lhs),abs(limit),stress)
        if margin<-(1e-7+1e-9*scale):raise ValueError('postsolve residual '+name)
        out.append(dict(id=name,nominal=lhs,stress=stress,slack=margin,unit=unit,scaled_slack=margin/scale))
        if damage:
            edge=threshold(damage,allowance)
            if not edge['box_safe']:
                additional=None if edge['max_gamma'] is None else edge['max_gamma']-gamma
                headroom.append(dict(id=name,side='lower' if limit==lo else 'upper',gamma=gamma,
                                additional_gamma=additional,**edge))
    result=dict(cost=math.fsum(variables[k][2]*t for k,t in x.items()),values=x,
                rows=len(out),tight=sorted(out,key=lambda v:v['scaled_slack'])[:12])
    n=sum(bool(d) for _,_,_,_,d,_,_ in rows)
    if n:
        result['uncertain_rows']=n
        result['full_box_rows']=n-len(headroom)
        result['least_reserve']=sorted(headroom,key=lambda q: q['additional_gamma']
                                      if q['additional_gamma'] is not None else -math.inf)[:6]
    return result


def solve(data):
    variables,rows=parse(data)
    cols=list(variables.values())
    ind={k:i for i,k in enumerate(variables)}
    I,J,V,b=[],[],[],[]
    def upper(line,limit):
        for j,v in line:
            if v:
                I.append(len(b))
                J.append(j)
                V.append(v)
        b.append(limit)
    def aux():
        cols.append((0.,np.inf,0.,0))
        return len(cols)-1
    for name,a,lo,hi,rad,gamma,unit in rows:
        extra=[]
        if gamma>0:
            t=aux() if gamma<len(rad) else None
            if t is not None:extra=[(t,gamma)]
            for col,offset in rad.values():
                u=aux()
                tail=[(u,-1)]+([] if t is None else [(t,-1)])
                for sign in (-1,1):
                    upper([(ind[k],sign*d) for k,d in col.items()]+tail,-sign*offset)
                extra.append((u,1))
        if hi<math.inf:upper([(ind[k],v) for k,v in a.items()]+extra,hi)
        if lo>-math.inf:upper([(ind[k],-v) for k,v in a.items()]+extra,-lo)
    A=coo_array((np.array(V,float),(np.array(I,int),np.array(J,int))),shape=(len(b),len(cols))).tocsc()
    low,high,c,integral=np.array(cols,float).T
    r=milp(c,integrality=integral,bounds=Bounds(low,high),constraints=LinearConstraint(A,-np.inf,b),
           options={'time_limit':10.,'mip_rel_gap':1e-7,'node_limit':20000})
    if r.x is None:return {'status':'infeasible' if r.status==2 else 'no verified candidate','detail':str(r.message)[:250]}
    x={}
    for name,i in ind.items():
        value=float(r.x[i])
        x[name]=round(value) if integral[i] else max(0.,value)
    result=verify(variables,rows,x)
    result['status']='optimal within solver tolerances' if r.status==0 else 'feasible incumbent'
    bound=getattr(r,'mip_dual_bound',None)
    if bound is not None and math.isfinite(bound):result['lower_bound']=float(bound)
    if (len(variables)<=220 and len(rows)<=700 and
        sum(len(a)+sum(len(col)+1 for col,c in d.values()) for _,a,_,_,d,_,_ in rows)<=6000):
        proof=proof_bound.certify(data,x)
        result['certificate']=proof
        if not proof['feasible']:
            result['status']='decimal replay failed, review boundary before use'
        elif proof['optimal']:
            result['status']='optimal for the encoded decimal model'
    return result
