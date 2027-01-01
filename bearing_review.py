"""Scalar readback from issued sizes and log contacts. Units are ft, pcf, ksf."""
from math import atan, cos, exp, isclose, pi, radians, sin, sqrt, tan, isfinite


def use_depth_terms(p):
    """The conditions are limited to the drained, vertical design case."""
    return getattr(p,'drained_model',False)


def selection(p,pressures):
    """The bearing table limits use of Terzaghi. Always report the full comparison."""
    relevant=pressures[1:] if use_depth_terms(p) else pressures
    return relevant.min(axis=0)


def pressure(p,pad,unit,b,l,d,groundwater):
    """Recreate three pressures with interval integration and scalar trigonometry."""
    if not (0<b<=l and d>0 and groundwater>=0 and 0<unit.first<unit.second and pad.fs>1):
        raise ValueError('bearing geometry')
    def layer(z):return p.layers[int(z>=unit.first)+int(z>=unit.second)]
    def integrate(lo,hi):
        breaks=sorted({lo,hi}|{z for z in [unit.first,unit.second,groundwater] if lo<z<hi})
        value=0.
        for bottom,top in zip(breaks,breaks[1:]):
            middle=(top+bottom)*.5
            field=layer(middle).wt-p.water*(middle>=groundwater)
            if field<=0:raise ValueError('effective weight')
            value+=(top-bottom)*field
        return value/1000
    q=integrate(0,d)
    soil=layer(d)
    if not 10<soil.phi<46:raise ValueError('friction range')
    gam=integrate(d,d+b)/b
    reference=(soil.wt-p.water*max(0.,d+b-max(d,groundwater))/b)/1000
    gamma=min(gam,reference)
    angle=radians(soil.phi)
    s,c=sin(angle),cos(angle)
    r=b/l
    m=d/b if d<b else atan(d/b)
    kp=(1+s)/(1-s)
    nq=kp*exp(pi*s/c)
    nc=(nq-1)*c/s
    cohesion=soil.coh
    # Pressure contributions before the gross-to-net conversion.
    t=p.tz[soil.phi]
    T=t[0]*(1+.30*r)*cohesion+t[1]*q+t[2]*gamma*b*(.5-.10*r)
    D=m*sqrt(kp)
    Sh=kp*r
    M=nc*cohesion*(1+D/5)*(1+Sh/5)
    M+=(q*nq+.5*gamma*b*(nq-1)*tan(1.4*angle))*(1+D/10)*(1+Sh/10)
    K=(1-s)*(1-s)*m
    H=cohesion*(nc+r*nq*c)*(1+K*nq/nc)
    H+=q*nq*(1+s*r)*(1+2*K*s/c)
    H+=gamma*b*(.75-.3*r)*(nq-1)*s/c
    return tuple(value/pad.fs-q for value in (T,M,H))


def verify(p,pad,unit,entry,depth):
    b,l,d=entry['B_in']/12,entry['L_in']/12,depth/12
    a=pressure(p,pad,unit,b,l,d,pad.gwt)
    raised=max(0,pad.gwt-getattr(p,'season',0.))
    z=pressure(p,pad,unit,b,l,d,raised)
    methods=[min(n,w) for n,w in zip(a,z)]
    limit=min(methods[1:] if use_depth_terms(p) else methods)
    if not isclose(limit,entry['q_allow_net_ksf'],abs_tol=1.e-7,rel_tol=0) or unit.service>b*l*limit+1.e-7:
        raise ValueError('net bearing allowance from issued sizes')
    size=entry['bar_size']
    pitch=entry['bar_spacing_in']
    h=entry['thickness_in']
    table={4:.20,5:.31,6:.44,7:.60,8:.79}
    if size not in table or not 3<=pitch<=p.maxbar or h<=0:
        raise ValueError('bar series')
    rho=table[size]*(1+int(h>36))/(pitch*h)
    if not isclose(rho,entry['reinforcement_ratio'],abs_tol=1.1e-10,rel_tol=0) or rho+1.e-11<max(p.rho,p.thick if h>36 else 0):
        raise ValueError('steel ratio and specified bars')
    return tuple(methods)


def fleet(costs,slots,fee):
    """Min-plus product. Coefficient m gives the cheapest way to improve m sites."""
    if type(slots) is not int or slots<1 or not isfinite(fee) or fee<0:raise ValueError('fleet terms')
    values=[0.]
    for dry,wet in costs:
        if not (0<=dry and 0<=wet and isfinite(dry) and isfinite(wet)):
            raise ValueError('site price')
        nxt=[float('inf')]*(len(values)+1)
        for i,v in enumerate(values):
            nxt[i]=min(nxt[i],v+dry)
            nxt[i+1]=min(nxt[i+1],v+wet)
        values=nxt
    return [v+fee*((k+slots-1)//slots) for k,v in enumerate(values)]


def price_check(p):
    """Compare every deployment, not just the selected minimum."""
    costs=[(plain.cost,mixed.cost) for plain,mixed in p.alts]
    low=[(plain.lower,mixed.lower) for plain,mixed in p.alts]
    totals=fleet(costs,p.slots,p.rig)
    relaxed=fleet(low,p.slots,p.rig)
    if len(p.frontier)!=len(totals) or any(t>a+1.e-5 for t,a in zip(relaxed,totals)):
        raise ValueError('fleet lower envelope')
    for count,(value,candidate) in enumerate(zip(totals,p.frontier)):
        if len(candidate.pads)!=count or not isclose(value,candidate.cost,abs_tol=1.e-5,rel_tol=0):
            raise ValueError('fleet price discrepancy')
    if not isclose(p.winner.cost,min(totals),abs_tol=1.e-5,rel_tol=0):
        raise ValueError('fleet choice')
    return min(relaxed)
