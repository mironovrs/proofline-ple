"""Balanced three-phase, single-source radial load flow with constant complex power.

Use U = sqrt(3) times the phase-neutral voltage phasor and J = sqrt(3)
times the actual phase current. Then J = conj(S/U), with S the total load
over three phases. A sweep up the tree sums J. A sweep down subtracts ZJ.
Positive kW and kvar are consumption. All impedances are per phase.

For a nominal solution c, bound the distance to the true fixed point for
any supplied box of loads by a product of complex voltage disks. No sign
assumption about reactive load or exported real power. This numerical
screen uses slack for floating point, without directed rounding. No fault,
inrush, protection, shunt, tap, unbalanced or dynamic model.
"""
from dataclasses import dataclass
import itertools
import math


ROOT=math.sqrt(3.)


def value(x,lo=-1.e9,hi=1.e9):
    if type(x) not in (int,float) or not lo<=x<=hi or not math.isfinite(x):
        raise ValueError('invalid radial parameter')
    return float(x)


def label(x):
    if type(x)!=str or not x.strip() or len(x)>90 or x!=x.strip():
        raise ValueError('check feeder labels')
    return x


def allowed(x,fields):
    if not isinstance(x,dict) or set(x)-set(fields.split()):
        raise ValueError('unrecognized field in radial3 data')


@dataclass(frozen=True)
class State:
    u:list
    j:list
    s:list
    loss:complex
    source:complex
    error:float
    voltage_error:float
    steps:int


class Feeder:
    def __init__(self,doc):
        allowed(doc,'system nodes links')
        nodes=doc.get('nodes')
        lines=doc.get('links')
        if (doc.get('system')!='radial3' or not isinstance(nodes,dict) or not 2<=len(nodes)<=500
                or not isinstance(lines,list) or len(lines)!=len(nodes)-1):
            raise ValueError('one rooted tree required')
        roots=[]
        for name,x in nodes.items():
            label(name)
            if not isinstance(x,dict):raise ValueError('feeder node')
            if 'fixed' in x:
                allowed(x,'fixed radius min max')
                roots.append(name)
            else:allowed(x,'kw kvar dkw dkvar min max')
        if len(roots)!=1:raise ValueError('one balanced slack required')
        root=roots[0]
        self.v=value(nodes[root]['fixed'],1.,1.e6)
        self.dv=value(nodes[root].get('radius',0),0)
        if self.dv>=self.v:raise ValueError('source crosses zero')
        order=[root]
        children={n:[] for n in nodes}
        inbound={}
        ids=set()
        for e in lines:
            allowed(e,'from to r x id limit')
            f,t=label(e.get('from')),label(e.get('to'))
            name=label(e.get('id'))
            if name in ids or t in inbound or f not in children or t not in children or t==root or f==t:
                raise ValueError('radial links must point from parent to child')
            inbound[t]=e
            ids.add(name)
            children[f].append(t)
        for n in order:order.extend(children[n])
        if len(order)!=len(nodes):raise ValueError('disconnected radial grid')
        self.names=order
        self.n=len(order)
        ix={name:i for i,name in enumerate(order)}
        self.parent,self.z,self.edges=[-1],[0j],[None]
        self.limits=[(None,None)]
        self.volt,self.s,self.ds=[],[],[]
        for n in order:
            b=nodes[n]
            lo=value(b['min'],0.) if 'min' in b else None
            hi=value(b['max'],0.) if 'max' in b else None
            if lo is not None and hi is not None and lo>hi:raise ValueError('voltage limits')
            self.volt.append((lo,hi))
            self.s.append(1000*complex(value(b.get('kw',0)),value(b.get('kvar',0))))
            self.ds.append(1000*complex(value(b.get('dkw',0),0),value(b.get('dkvar',0),0)))
            if n==root:continue
            e=inbound[n]
            self.parent.append(ix[e['from']])
            self.z.append(complex(value(e.get('r'),0.,1.e5),value(e.get('x'),-1.e5,1.e5)))
            self.edges.append(e['id'])
            self.limits.append((None,value(e['limit'],0.) if 'limit' in e else None))

    def gather(self,loads):
        result=list(loads)
        for i in range(self.n-1,0,-1):result[self.parent[i]]+=result[i]
        return result

    def send(self,j,v):
        out=[complex(v)]
        for i in range(1,self.n):
            out.append(out[self.parent[i]]-self.z[i]*j[i])
        return out

    def operate(self,v,s,initial=None):
        u=list(initial) if initial is not None else [complex(v)]*self.n
        u[0]=complex(v)
        for k in range(1,151):
            if any(not .01*v<abs(x)<10*v for x in u):break
            j=self.gather((a/b).conjugate() for a,b in zip(s,u))
            y=self.send(j,v)
            err=max(abs(a-b) for a,b in zip(u,y))
            if err<=2.e-12*v:
                loss=sum(z*abs(t)**2 for z,t in zip(self.z,j))
                source=v*j[0].conjugate()
                r=abs(source-sum(s)-loss)
                if r>2.e-9*max(1.,sum(map(abs,s)),abs(source)):
                    raise ValueError('real/reactive power imbalance')
                return State(u,j,s,loss,source,r,err,k)
            u=y
            if k==149 and self.n==2:
                # Close to the nose of a two-bus curve the fixed-point
                # iteration can be slow. Resolve rectangular coordinates
                # from |u|^2 + Z conj(S) = v conj(u), take the high root,
                # then use the same flow and balance tests as above.
                a=self.z[1]*s[1].conjugate()
                imag=-a.imag/v
                discr=v*v-4*(a.real+imag*imag)
                if discr>1.e-10*v*v:
                    u=[complex(v),complex((v+math.sqrt(discr))/2,imag)]
        raise ValueError('radial3 fixed point unresolved. Check units, loading and voltage stability')

    def bound(self,c):
        """Bound all nodes and all branches in two tree sweeps per iteration.

        For |u-c| <= d and |s-s0| <= t, the load-current error is at most
        (t + |s0| d/|c|) / (|c|-d). The Lipschitz bound is (|s0|+t) /
        (|c|-d)^2. Sum each through the path matrix, using |Z|. Require
        strict inclusion and contraction in the common infinity norm.
        """
        guard=1.e-10*self.v
        d=[self.dv+guard]*self.n
        t=list(map(abs,self.ds))
        z=list(map(abs,self.z))
        w=list(map(abs,c.u))
        p=list(map(abs,c.s))
        for _ in range(108):
            m=[a-b for a,b in zip(w,d)]
            if min(m)<=guard:return None
            diff=self.gather((t[i]+p[i]*d[i]/w[i])/m[i] for i in range(self.n))
            slope=self.gather((p[i]+t[i])/(m[i]*m[i]) for i in range(self.n))
            radius=[self.dv]
            norm=[0.]
            for i in range(1,self.n):
                k=self.parent[i]
                radius.append(radius[k]+diff[i]*z[i])
                norm.append(norm[k]+slope[i]*z[i])
            if max(norm)>=1.-1.e-9:return None
            if all(a+c.voltage_error+guard*.1<b for a,b in zip(radius,d)):
                return d,diff,max(norm)
            d=[max(a,b*1.005+guard+c.voltage_error) for a,b in zip(d,radius)]
        return None

    def scenarios(self):
        # A few explicit vertices. They can prove a breach but cannot certify a box.
        axes=[(-1,1) if r else (0,) for r in
              [self.dv,any(q.real for q in self.ds),any(q.imag for q in self.ds)]]
        for a,b,c in itertools.product(*axes):
            if a or b or c:
                s=[x+complex(b*y.real,c*y.imag) for x,y in zip(self.s,self.ds)]
                yield self.v+a*self.dv,s


def judge(values,delta,rule):
    lo,hi=rule
    x=values[0]
    idx=None
    worst=math.inf
    if not all(math.isfinite(a) for a in values):raise ValueError('nonfinite state')
    low,high=min(values),max(values)
    bounds=None if delta is None else [max(0.,x-delta),x+delta]
    if bounds and (low<bounds[0]-1.e-7*max(1.,x) or high>bounds[1]+1.e-7*max(1.,x)):
        raise ValueError('feeder sample outside enclosure')
    if bounds:bounds=[min(bounds[0],low),max(bounds[1],high)]
    available=[]
    if lo is not None:
        worst=low-lo
        idx=(values.index(low),'min',lo)
        if bounds:available.append(bounds[0]-lo)
    if hi is not None:
        if hi-high<worst:
            worst=hi-high
            idx=(values.index(high),'max',hi)
        if bounds:available.append(hi-bounds[1])
    margin=min(available) if available else None
    tol=1.e-8*max(1.,high,hi or 0,lo or 0)
    status='unlimited' if idx is None else ('violation' if worst<-tol else
             'within' if margin is not None and margin>tol else 'review')
    return dict(status=status,value=x,allowed=rule,sampled=[low,high],range=bounds,
                margin_bound=margin),idx


def solve(doc):
    p=Feeder(doc)
    try:base=p.operate(p.v,p.s)
    except ValueError as exc:
        # A failed load-flow iteration is not proof of voltage collapse.
        return dict(units=['V line-line','A line'],limits={},scope=str(exc),
                    assessment=dict(status='review',first={'kind':'unresolved load flow'},witness=None))
    cert=p.bound(base)
    states=[base]
    failed=0
    for v,s in p.scenarios():
        try:state=p.operate(v,s,base.u)
        except ValueError:
            failed+=1
            continue
        states.append(state)
    if failed:cert=None
    counts={}
    first=witness=None
    order={'unlimited':0,'within':1,'review':2,'violation':3}
    status='unlimited'
    nodes={}
    links={}
    for i,name in enumerate(p.names):
        for kind,key,rule,target,unit in [('node',name,p.volt[i],nodes,'V line-line'),
                                     ('link',p.edges[i],p.limits[i],links,'A line')]:
            if key is None:continue
            volt=kind=='node'
            data=[abs(z.u[i]) if volt else abs(z.j[i])/ROOT for z in states]
            delta=None if cert is None else (cert[0][i] if volt else cert[1][i]/ROOT+1.e-10*max(1.,data[0]))
            row,idx=judge(data,delta,rule)
            if volt:row['angle_deg']=math.degrees(math.atan2(base.u[i].imag,base.u[i].real))
            else:row['loss_kw']=p.z[i].real*abs(base.j[i])**2/1000.
            target[key]=row
            s=row['status']
            counts[s]=counts.get(s,0)+1
            if order[s]<=order[status]:continue
            status=s
            first=dict(kind=kind,id=key,unit=unit,allowed=rule,enclosure=row['range'],
                       nominal=row['value'],margin_bound=row['margin_bound'])
            if s=='violation':
                j,side,limit=idx
                z=states[j]
                witness=dict(value=data[j],side=side,limit=limit,source_v=abs(z.u[0]),
                    demands={label:dict(kw=u.real/1000,kvar=u.imag/1000) for label,u in zip(p.names,z.s)})
    return dict(system='radial3',units=['V line-line','A line'],limits=counts,
                assessment=dict(status=status if status!='unlimited' else 'no_limits',first=first,witness=witness),
                nodes=nodes,links=links,source_kw=base.source.real/1000,source_kvar=base.source.imag/1000,
                loss_kw=base.loss.real/1000,loss_kvar=base.loss.imag/1000,power_residual_va=base.error,
                kvl_residual_v=base.voltage_error,states=len(states),failed_vertices=failed,
                contraction=cert[2] if cert else None,
                scope='Balanced steady radial circuit, total three-phase constant PQ, per-phase series impedance. '
                      'Numerical disk enclosure only for the local high-voltage solution when contraction is reported. '
                      'Witnesses use solved inputs. No proof of other operating points, starting or fault response.')
