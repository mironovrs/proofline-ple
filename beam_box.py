"""Static loads on a single span with bounded common load factors.

An entry [a,b,c] represents a+b*z1+c*z2. Each |z| <= 1 and sum |z| <=
gamma across the whole span. Lengths and forces must use consistent units.
The span can be simply supported or clamped at exactly one end. No applied
couples, continuity into other spans, deflection or stability calculation.

On a load-free cut interval the moment has three quadratic Bernstein controls.
Each control is affine in the same factors. Apply the absolute support
function to each control. Nonnegative Bernstein weights give a scalar
quadratic upper bound all along the interval. Its peak is rational. Evaluate
the true support there for a lower bound with one coherent load case. Bisect
only intervals whose bound can still change the result. For shear the two
one-sided endpoints suffice by convexity. See test_beam_box for a separate
exhaustive check on small examples.
"""
from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction as F
import heapq
import itertools


def number(x):
    if (type(x) not in (int,float) or not abs(x)<=1.e12 or
            (x!=0 and abs(x)<1.e-12)):raise ValueError('invalid beam number')
    return F(str(x))


def add(a,b,scale=1):
    return tuple(x+scale*y for x,y in zip(a,b,strict=True))


def times(a,k):
    return tuple(x*k for x in a)


def at(v,z):
    return v[0]+sum(c*w for c,w in zip(v[1:],z,strict=True))


def adverse(v,gamma):
    """Support value and one attaining choice of shared load factors."""
    sign=-1 if v[0]<0 else 1
    z=[F(0)]*(len(v)-1)
    for j in sorted(range(1,len(v)),key=lambda i:-abs(v[i])):
        if not gamma or not v[j]:break
        take=min(gamma,F(1))
        z[j-1]=take*sign*(1 if v[j]>0 else -1)
        gamma-=take
    return abs(at(v,z)),tuple(z)


@dataclass(frozen=True)
class Hit:
    position:F
    side:str
    action:tuple
    gamma:F

    def peak(self):
        value,z=adverse(self.action,self.gamma)
        return value,z,at(self.action,z)


def scalar_peak(a,b,c):
    """Maximum of a(1-t)^2+2b(1-t)t+c*t^2 on [0,1]."""
    if b>max(a,c):
        t=(b-a)/((b-a)+(b-c))
        return a+t*(b-a),t
    return (a,F(0)) if a>=c else (c,F(1))


def span(doc):
    if (not isinstance(doc,dict) or doc.get('system')!='beam' or
        set(doc)-{'system','fixed','stations','line','points','factors','gamma','limits'}):
        raise ValueError('unknown beam fields')
    fixed=doc.get('fixed','simple')
    if fixed not in ('simple','left','right'):raise ValueError('use simple, left or right')
    names=doc.get('factors',[])
    if (not isinstance(names,list) or len(names)>16 or
            not all(isinstance(s,str) and s.strip() and len(s)<=40 for s in names)
            or len(set(names))!=len(names)):raise ValueError('factor IDs')
    gamma=number(doc.get('gamma',len(names)))
    if not 0<=gamma<=len(names):raise ValueError('invalid common uncertainty budget')
    zero=(F(0),)*(len(names)+1)
    def vector(v):
        if type(v) in (float,int):return (number(v),*zero[1:])
        if not isinstance(v,list) or len(v)!=len(zero):raise ValueError('load vector length')
        return tuple(map(number,v))
    limits=doc.get('limits',{})
    if not isinstance(limits,dict) or set(limits)-{'left','right','moment','shear'}:
        raise ValueError('unknown beam limits')
    limits={k:number(v) for k,v in limits.items()}
    if any(v<0 for v in limits.values()):raise ValueError('absolute limits must be nonnegative')
    s=doc.get('stations')
    if not isinstance(s,list) or not 2<=len(s)<=181:raise ValueError('supply 2 to 181 stations')
    s=tuple(map(number,s))
    if any(y<=x for x,y in zip(s,s[1:])):raise ValueError('non-increasing stations')
    q=doc.get('line',[0]*(len(s)-1))
    if not isinstance(q,list) or len(q)!=len(s)-1:raise ValueError('one intensity per interval')
    q=list(map(vector,q))
    impulses=doc.get('points',[])
    if not isinstance(impulses,list) or len(impulses)>160:raise ValueError('point loads')
    pts={}
    for pair in impulses:
        if not isinstance(pair,list) or len(pair)!=2:raise ValueError('use [coordinate,force]')
        x=number(pair[0])
        if not s[0]<=x<=s[-1]:raise ValueError('force outside the span')
        pts[x]=add(pts.get(x,zero),vector(pair[1]))
    # First moments give support reactions without a discretization.
    total,first,last=zero,zero,zero
    for x,w in itertools.chain(pts.items(),(((a+b)/2,times(v,b-a)) for a,b,v in zip(s,s[1:],q))):
        total=add(total,w)
        first=add(first,w,x-s[0])
        last=add(last,w,s[-1]-x)
    length=s[-1]-s[0]
    if fixed=='simple':
        a,b,left,right=times(last,1/length),times(first,1/length),zero,zero
    elif fixed=='left':a,b,left,right=total,zero,times(first,-1),zero
    else:a,b,left,right=zero,total,zero,times(last,-1)
    if add(a,b)!=total:raise ArithmeticError('resultant')
    common=sorted(set(s)|set(pts))
    intervals=[]
    shear=[]
    v,m=a,left
    for x,y in zip(common,common[1:]):
        v=add(v,pts.get(x,zero),-1)
        shear.append(Hit(x,'right',v,gamma))
        step=y-x
        h=step/2
        w=q[bisect_right(s,x)-1]
        control=add(m,v,h)
        v=add(v,w,-step)
        end=add(control,v,h)
        shear.append(Hit(y,'left',v,gamma))
        intervals.append((x,y,m,control,end))
        m=end
    if m!=right or add(v,b)!=pts.get(s[-1],zero):raise ArithmeticError('boundary conditions')
    return dict(names=names,gamma=gamma,limits=limits,s=s,q=q,pts=pts,fixed=fixed,
                start=left,a=a,b=b,shear=shear,intervals=intervals)


def maximum(intervals,gamma,budget):
    queue=[]
    best=None
    low=F(-1)
    counter=itertools.count()
    def consider(x,y,u,v,w):
        nonlocal best,low
        h=[adverse(t,gamma)[0] for t in (u,v,w)]
        upper,t=scalar_peak(*h)
        if upper<=low:return
        m=add(add(times(u,(1-t)**2),v,2*t*(1-t)),w,t*t)
        item=Hit(x+t*(y-x),'continuous',m,gamma)
        test=item.peak()[0]
        if test>upper:raise ArithmeticError('invalid convex bound')
        if test>low:best,low=item,test
        if test<upper:
            heapq.heappush(queue,(-upper,next(counter),x,y,u,v,w))
    for part in intervals:consider(*part)
    used=0
    while queue and -queue[0][0]>low and used<budget:
        _,_,x,y,u,v,w=heapq.heappop(queue)
        middle=(x+y)/2
        l=times(add(u,v),F(1,2))
        r=times(add(v,w),F(1,2))
        mid=times(add(l,r),F(1,2))
        consider(x,middle,u,l,mid)
        consider(middle,y,mid,r,w)
        used+=1
    upper=max(low,-queue[0][0]) if queue else low
    return best,upper,used


def verify(p,kind,item):
    """Check the attaining case directly by cutting the left fragment."""
    value,z,actual=item.peak()
    if any(abs(q)>1 for q in z) or sum(map(abs,z))>p['gamma']:
        raise ArithmeticError('outside factor set')
    s=p['s']
    x=item.position
    a,b=at(p['a'],z),at(p['b'],z)
    m=at(p['start'],z)+(x-s[0])*a
    v=a
    for lo,hi,density in zip(s,s[1:],p['q']):
        length=max(F(0),min(x,hi)-lo)
        line=length*at(density,z)
        v-=line
        m-=(x-lo-length/2)*line
    for where,pulse in p['pts'].items():
        if where<x or (where==x and item.side=='right'):
            w=at(pulse,z)
            m-=(x-where)*w
            v-=w
    test={'moment':m,'shear':v,'left':a,'right':b}[kind]
    if test!=actual or value!=abs(actual):raise ArithmeticError('witness could not be reproduced')
    return value,z,actual


def solve(doc,*,splits=256):
    p=span(doc)
    gamma=p['gamma']
    if type(splits)!=int or not 0<=splits<=2048:raise ValueError('split budget')
    m,high,count=maximum(p['intervals'],gamma,splits)
    actions={'moment':m,'shear':max(p['shear'],key=lambda t:t.peak()[0]),
             'left':Hit(p['s'][0],'support',p['a'],gamma),
             'right':Hit(p['s'][-1],'support',p['b'],gamma)}
    limits=p['limits']
    rows={}
    status='no_limits' if not limits else 'within'
    first=witness=None
    for name,item in actions.items():
        low,z,signed=verify(p,name,item)
        top=high if name=='moment' else low
        case=dict(zip(p['names'],map(float,z)))
        row=dict(absolute=float(low),upper=float(top),exact=top==low,
                 coordinate=float(item.position),side=item.side,signed=float(signed),factors=case,
                 rational=dict(lower=str(low),upper=str(top),coordinate=str(item.position),
                               factors=list(map(str,z))))
        if name in limits:
            cap=limits[name]
            row['limit']=float(cap)
            row['decision']='violation' if low>cap else 'within' if top<=cap else 'review'
            if low>cap and not witness:
                status,first='violation',name
                witness=dict(action=name,position=float(item.position),side=item.side,
                             value=float(signed),limit=float(cap),factors=case)
            elif low<=cap<top and status=='within':
                status,first='review',name
        rows[name]=row
    return dict(system='beam',units='One consistent length and force unit. Line intensity is force/length.',
                scope='One static span. Positive loads down, sagging moment positive. Limits on absolute '
                      'actions only. Marginal extrema can require different load cases. No stress, stability '
                      'or deflection checks. Decimals are rounded. Rational bounds govern the decision.',
                limits=len(limits),assessment=dict(status=status,first=first,witness=witness),
                subdivisions=count,actions=rows)
