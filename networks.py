"""Steady, strictly passive networks with a common potential datum.

Positive demand leaves a node. Positive flow follows the stated link. Use
constant source potentials, withdrawals and lifts. Excludes AC phasors,
constant-power devices, valve state changes, temperature-dependent losses
and unknown pump curves. Results are numerical screens at supplied inputs.
"""
from types import SimpleNamespace as NS
import math
import numpy as np


UNITS={'dc':('V','A'),'heat':('degC','W'),'water':('m total head','L/s'),'air':('Pa','m3/s')}


def scalar(x):
    if type(x) not in (int,float) or not math.isfinite(x) or abs(x)>1e12:
        raise ValueError('finite scalar required in the system units')
    return float(x)


def label(x):
    if not isinstance(x,str) or not x.strip() or len(x)>96 or x!=x.strip():
        raise ValueError('short, nonempty string label expected')
    return x


def bounds(item):
    lo,hi=item.get('min'),item.get('max')
    if 'limit' in item:
        if lo is not None or hi is not None:raise ValueError('use limit or min/max')
        hi=scalar(item['limit'])
        lo=-hi
    if lo is not None:lo=scalar(lo)
    if hi is not None:hi=scalar(hi)
    if lo is not None and hi is not None and lo>hi:raise ValueError('empty limits')
    return lo,hi


def norm(v):
    return float(np.max(np.abs(v),initial=0.))


def inverse(drop,r,k):
    """Stable inversion of r x + k |x| x for nonnegative r and k."""
    denom=r+np.sqrt(r*r+4*k*abs(drop))
    return np.divide(2*drop,denom,out=np.zeros_like(denom,dtype=float),where=denom>0)


class Network:
    def __init__(self,doc):
        if not isinstance(doc,dict) or set(doc)-{'system','nodes','links','splits'}:
            raise ValueError('expected system, nodes, links and optional splits')
        self.system=doc['system']
        if self.system not in UNITS:raise ValueError('unsupported system')
        self.splits=doc.get('splits',2)
        if type(self.splits)!=int or not 0<=self.splits<=10:raise ValueError('splits 0 to 10')
        nodes,links=doc['nodes'],doc['links']
        if not isinstance(nodes,dict) or not 2<=len(nodes)<=160:raise ValueError('2 to 160 nodes')
        if not isinstance(links,list) or not 1<=len(links)<=260:raise ValueError('1 to 260 links')
        self.names=list(nodes)
        self.index={label(s):i for i,s in enumerate(self.names)}
        n,m=len(nodes),len(links)
        self.D=np.zeros((n,m))
        self.start,self.end=np.empty(m,int),np.empty(m,int)
        self.r,self.k,self.lift=np.zeros((3,m))
        self.nodes=[]
        self.edges=[]
        self.ids=[]
        self.fixed=np.zeros(n)
        mask=np.zeros(n,bool)
        draw,radius=[],[]
        for i,v in enumerate(nodes.values()):
            if not isinstance(v,dict) or set(v)-{'fixed','demand','radius','min','max'}:
                raise ValueError('invalid node')
            if 'fixed' in v:
                if set(v)&{'demand','radius'}:raise ValueError('fixed boundary cannot also be a withdrawal')
                mask[i]=True
                self.fixed[i]=scalar(v['fixed'])
            else:
                draw.append(scalar(v.get('demand',0)))
                radius.append(scalar(v.get('radius',0)))
                if radius[-1]<0:raise ValueError('negative uncertainty')
            self.nodes.append(bounds(v))
        if not any(mask):raise ValueError('provide at least one potential reference')
        for j,e in enumerate(links):
            if not isinstance(e,dict) or set(e)-{'id','from','to','r','k','lift','limit','min','max'}:
                raise ValueError('invalid link')
            name=label(e['id'])
            if name in self.ids:raise ValueError('duplicate link')
            self.ids.append(name)
            a,b=[self.index[label(e[s])] for s in ('from','to')]
            if a==b:raise ValueError('loop at one node')
            self.start[j],self.end[j]=a,b
            self.D[a,j],self.D[b,j]=1.,-1.
            self.r[j],self.k[j],self.lift[j]=[scalar(e.get(x,0)) for x in ('r','k','lift')]
            if min(self.r[j],self.k[j])<0 or max(self.r[j],self.k[j])<=0:
                raise ValueError('require increasing dissipation law')
            if self.k[j] and self.system in ('dc','heat'):
                raise ValueError('dc and heat require linear resistance')
            self.edges.append(bounds(e))
        self.free=np.flatnonzero(~mask)
        self.d,self.radius=np.array(draw,float),np.array(radius,float)
        self.A=self.D[self.free]
        self.base=float(np.mean(self.fixed[mask]))
        self.drive=self.D[mask].T@(self.fixed[mask]-self.base)+self.lift
        u,s,vt=np.linalg.svd(self.A,full_matrices=True)
        if len(s)!=len(self.d) or np.any(s<1.e-10):
            raise ValueError('each connected component needs a fixed boundary')
        self.right=(vt[:len(s)].T/s)@u.T
        self.cycles=vt[len(s):].T
        self.linear=not self.k.any()
        if self.linear:
            self.transfer=-np.linalg.solve((self.A/self.r)@self.A.T,np.eye(len(self.d)))
        self.incident=[(np.flatnonzero(row),row[row!=0]) for row in self.A]
        self.calls=0

    def operating(self,d):
        """Conserve at every iterate. Minimize convex dissipation on the affine flow space."""
        self.calls+=1
        d=np.asarray(d,float)
        if d.shape!=self.d.shape or not np.isfinite(d).all():raise ValueError('demand vector')
        h=self.fixed.copy()
        loops=0
        if self.linear:
            y=self.transfer@(d+self.A@(self.drive/self.r))
            q=(self.A.T@y+self.drive)/self.r
        else:
            from scipy.optimize import brentq
            q=-self.right@d
            Z=self.cycles
            scale=max(1.,norm(q),norm(inverse(self.drive,self.r,self.k)))
            for loops in range(90):
                losses=(self.r+self.k*abs(q))*q
                residual=Z.T@(losses-self.drive)
                if norm(residual)<=1.e-10*max(1.,norm(self.drive),norm(losses)):break
                slope=self.r+2*self.k*abs(q)
                floor=max(1.e-18,norm(slope)*1.e-11,norm(residual)/scale*1.e-5)
                tangent=(Z.T*np.maximum(slope,floor))@Z
                step=-Z@np.linalg.solve(tangent,residual)
                step/=max(1.,norm(step)/(50*scale))
                def derivative(t):
                    x=q+t*step
                    return float(step@((self.r+self.k*abs(x))*x-self.drive))
                if derivative(0)>=0:raise ValueError('lost descent')
                fraction=1. if derivative(1)<=0 else brentq(derivative,0,1,xtol=1.e-15)
                q=q+step*fraction
            else:raise ValueError('nonlinear iteration did not converge')
            y=self.right.T@((self.r+self.k*abs(q))*q-self.drive)
        h[self.free]=self.base+y
        drop=(self.r+self.k*abs(q))*q
        source=self.D@q
        # These checks use the complete incidence matrix and recovered
        # potentials, independently of the reduced optimization equations.
        balance=norm(source[self.free]+d)
        mismatch=norm(self.D.T@h+self.lift-drop)
        dissipated=float(drop@q)
        transfer=float((h-self.base)@source+self.lift@q)
        error=abs(transfer-dissipated)
        if (not np.isfinite(q).all() or not np.isfinite(h).all()
                or balance>1.e-8*max(1.,norm(d),norm(q))
                or mismatch>1.e-8*max(1.,norm(drop),norm(self.lift))
                or error>1.e-7*max(1.,abs(dissipated))):
            raise ValueError('network balance or constitutive residual')
        return NS(h=h,q=q,source=source,d=d,iterations=loops,dissipated=dissipated,
                  residual=dict(balance=balance,constitutive=mismatch,power_identity=error))

    def enclose(self,low,high,get):
        """Monotonicity orders the potentials, but generally not the flows."""
        a,b=get(low),get(high)
        if np.any(a.h<b.h-1.e-7):raise ValueError('potential order')
        lower,upper=np.minimum(b.h,a.h),np.maximum(b.h,a.h)
        x,y=self.start,self.end
        l=inverse(lower[x]+self.lift-upper[y],self.r,self.k)
        u=inverse(upper[x]+self.lift-lower[y],self.r,self.k)
        # Intersect pressure bounds with node-wise conservation. In a tree
        # the leaf equations often determine a link much more tightly.
        for _ in range(min(32,len(low))):
            changed=False
            for i,(ix,sign) in enumerate(self.incident):
                left=np.where(sign>0,l[ix],-u[ix])
                right=np.where(sign>0,u[ix],-l[ix])
                lo=-high[i]-(right.sum()-right)
                hi=-low[i]-(left.sum()-left)
                lo,hi=np.where(sign>0,lo,-hi),np.where(sign>0,hi,-lo)
                if np.any(lo>l[ix]+1.e-11) or np.any(hi<u[ix]-1.e-11):changed=True
                l[ix]=np.maximum(l[ix],lo)
                u[ix]=np.minimum(u[ix],hi)
            if not changed:break
        if np.any(l>u+1.e-7):raise ValueError('inconsistent interval')
        return np.minimum.reduce([l,a.q,b.q]),np.maximum.reduce([u,a.q,b.q])


def classify(center,interval,sampled,limits,tight):
    rows=[]
    for i,(lo,hi) in enumerate(limits):
        def margin(v,w):
            tested=[]
            if lo is not None:tested.append(v-lo)
            if hi is not None:tested.append(hi-w)
            return float(min(tested)) if tested else None
        a,b=map(float,interval[:,i])
        c,e=map(float,sampled[:,i])
        tol=1.e-8*max(1.,abs(a),abs(b))
        bound=margin(a,b)
        reached=margin(c,e)
        if bound is None:state='unlimited'
        elif (bound if tight else reached)<-tol:state='violation'
        elif bound>tol:state='within'
        else:state='review'
        rows.append(dict(value=float(center[i]),range=[a,b],sampled=[c,e],status=state,allowed=[lo,hi],
                         nominal_margin=margin(center[i],center[i]),margin_bound=bound))
    return rows


def assess(p,nodes,edges,states,point,response):
    """Reduce only declared inequalities. A negative outer bound is not a witness.

    Compare like units within an inequality. Prioritize witnessed violations
    and present the first one in input order. Re-solve a linear adverse case
    or use an actual sampled state, never assert simultaneous link extremes.
    """
    status='no_limits'
    units=UNITS[p.system]
    witness=None
    first=None
    priority={'no_limits':0,'within':1,'review':2,'violation':3}
    for kind,keys,items,unit in [('node',p.names,nodes,units[0]),('link',p.ids,edges,units[1])]:
        for i,(name,r) in enumerate(zip(keys,items)):
            test=r['status']
            if test=='unlimited' or priority[test]<=priority[status]:continue
            status=test
            first=dict(kind=kind,id=name,unit=unit,allowed=r['allowed'],enclosure=r['range'],
                       nominal=r['value'],margin_bound=r['margin_bound'])
            if test!='violation':continue
            tight=kind=='node' or p.linear
            a,b=r['range' if tight else 'sampled']
            lo,hi=r['allowed']
            sign=-1 if lo is not None and (hi is None or a-lo<hi-b) else 1
            if kind=='node':
                z=point(p.d-sign*p.radius)
                value=float(z.h[i])
            elif p.linear:
                z=point(p.d+sign*p.radius*np.sign(response[i]))
                value=float(z.q[i])
            else:
                z=max(states,key=lambda s:sign*s.q[i])
                value=float(z.q[i])
            limit=hi if sign==1 else lo
            margin=sign*(limit-value)
            if not margin<0:raise ValueError('could not reproduce the violation')
            witness=dict(value=value,limit=limit,side='max' if sign==1 else 'min',margin=margin,
                         demands={p.names[j]:float(u) for j,u in zip(p.free,z.d)})
            break
        if witness:break
    return dict(status=status,first=first,witness=witness)


def solve(doc):
    if isinstance(doc,dict) and doc.get('system')=='beam':
        import beam_box
        return beam_box.solve(doc)
    if isinstance(doc,dict) and doc.get('system')=='pump':
        import pump_train
        return pump_train.solve(doc)
    if isinstance(doc,dict) and doc.get('system')=='rigid':
        import rigid_limit
        return rigid_limit.solve(doc)
    if isinstance(doc,dict) and doc.get('system')=='pickup':
        import pickup
        return pickup.solve(doc)
    if isinstance(doc,dict) and doc.get('system')=='radial3':
        import feeder
        return feeder.solve(doc)
    p=Network(doc)
    samples={}
    def point(d):
        key=tuple(d)
        if key not in samples:samples[key]=p.operating(d)
        return samples[key]
    base=point(p.d)
    low,high=p.d-p.radius,p.d+p.radius
    # The inverse of a grounded positive-conductance Laplacian is
    # entrywise nonnegative. Monotonicity also holds for strictly increasing
    # nonlinear branches by the comparison principle on node potentials.
    a,b=point(low),point(high)
    hspan=np.array([np.minimum(a.h,b.h),np.maximum(a.h,b.h)])
    witness=None
    response=None
    boxes=1
    if p.linear:
        response=(p.A.T@p.transfer)/p.r[:,None]
        delta=abs(response)@p.radius
        qspan=np.array([base.q-delta,base.q+delta])
        # Each line has its own adverse vertex. Demonstrate the narrowest
        # specified margin by solving its actual nodal demands.
        candidates=[]
        for i,(l,u) in enumerate(p.edges):
            if l is not None:candidates.append((qspan[0,i]-l,i,-1))
            if u is not None:candidates.append((u-qspan[1,i],i,1))
        if candidates:
            margin,i,sign=min(candidates)
            corner=p.d+sign*p.radius*np.sign(response[i])
            vertex=point(corner)
            if not np.isclose(vertex.q[i],qspan[int(sign>0),i],rtol=1.e-8,atol=1.e-8):
                raise ValueError('failed adverse vertex replay')
            witness=dict(link=p.ids[i],flow=float(vertex.q[i]),margin=float(margin),
                         demands={p.names[k]:float(v) for k,v in zip(p.free,corner)})
    elif p.radius.any():
        ranges=[(low,high,*p.enclose(low,high,point))]
        for _ in range(p.splits):
            # A split covers both halves, including their common boundary.
            # Concentrate evaluations on links whose classification is open.
            flows=np.stack([z.q for z in samples.values()])
            qmin,qmax=flows.min(axis=0),flows.max(axis=0)
            choices=[]
            for n,(lo,hi,qlo,qhi) in enumerate(ranges):
                for i,(l,u) in enumerate(p.edges):
                    if (l is not None and qmin[i]<l) or (u is not None and qmax[i]>u):continue
                    if (l is not None and qlo[i]<l) or (u is not None and qhi[i]>u):
                        choices.append((qhi[i]-qlo[i],n,i))
            if not choices:break
            _,n,i=max(choices)
            lo,hi,_,_=ranges.pop(n)
            mid=(lo+hi)*.5
            v=point(mid)
            # Derivatives prioritize subdivisions only. Bounds still use
            # two nonlinear solves, monotonicity and continuity at each split.
            slope=p.r+2*p.k*abs(v.q)
            g=1./np.maximum(slope,max(1.e-12,norm(slope)*1.e-7))
            w=np.linalg.solve((p.A*g)@p.A.T,p.A[:,i]*g[i])
            impact=abs(w)*(hi-lo)
            k=int(np.argmax(impact if impact.any() else hi-lo))
            left,right=hi.copy(),lo.copy()
            left[k]=right[k]=mid[k]
            ranges.append((lo,left,*p.enclose(lo,left,point)))
            ranges.append((right,hi,*p.enclose(right,hi,point)))
        boxes=len(ranges)
        qspan=np.stack([np.min([v[2] for v in ranges],0),np.max([v[3] for v in ranges],0)])
    else:qspan=np.stack([base.q,base.q])
    states=list(samples.values())
    flows=np.stack([z.q for z in states])
    seen=np.stack([flows.min(0),flows.max(0)])
    if (qspan[0]>seen[0]+1.e-7).any() or (qspan[1]<seen[1]-1.e-7).any():
        raise ValueError('sample outside estimated range')
    qspan[0]=np.minimum(qspan[0],seen[0])
    qspan[1]=np.maximum(qspan[1],seen[1])
    nodes=classify(base.h,hspan,hspan,p.nodes,True)
    edges=classify(base.q,qspan,seen,p.edges,p.linear)
    if not p.linear:
        for i,z in enumerate(edges):
            if z['status']!='violation':continue
            lo,hi=p.edges[i]
            k=int(np.argmin(flows[:,i]) if lo is not None and seen[0,i]<lo else np.argmax(flows[:,i]))
            witness=dict(link=p.ids[i],flow=float(states[k].q[i]),
                         demands={p.names[j]:float(u) for j,u in zip(p.free,states[k].d)})
            break
    for i,rec in enumerate(nodes):rec['net_outflow']=float(base.source[i])
    for i,rec in enumerate(edges):rec['loss']=float((p.r[i]+p.k[i]*abs(base.q[i]))*base.q[i])
    counts={s:sum(r['status']==s for r in nodes+edges) for s in ('within','review','violation','unlimited')}
    residuals={key:max(state.residual[key] for state in states) for key in base.residual}
    hunit,qunit=UNITS[p.system]
    decision=assess(p,nodes,edges,states,point,response)
    result=dict(system=p.system,assessment=decision,units={'potential':hunit,'flow':qunit},limits=counts,
                fixed_demand_dissipation=base.dissipated,branch_product_units=hunit+' * '+qunit,
                boxes=boxes,solves=p.calls,largest_residual=residuals,link_witness=witness,
                method='linear signed box' if p.linear else 'monotone nodal endpoints and conservative link bounds',
                scope='Steady operation with fixed lifts, independent demand ranges and constant coefficients. '
                      'Positive demand is withdrawal. Positive flow follows the declared link orientation. '
                      'Numerical check only. Review indicates an unresolved limit or near equality.',
                nodes=dict(zip(p.names,nodes)),links=dict(zip(p.ids,edges)))
    return result
