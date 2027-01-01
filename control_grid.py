"""Joint metering sensitivity for a fixed plant and actual staged controls.

There are three levels along each axis. A pair of flow and reset errors can
cross a staging threshold even if the endpoints look harmless. Evaluate each
pair explicitly. Only concentration is eliminated in the search, then all
27 points are checked afresh for a retained alternative.
"""
import math
from dataclasses import dataclass
from itertools import product
import numpy as np


FLOW=(-.005,0.,.005)
RESET=(-.5,0.,.5)
SALT=(-.02,0.,.02)
CUBE=tuple(product(FLOW,RESET,SALT))
CENTRE=CUBE.index((0.,0.,0.))
TOL=1.e-8


@dataclass(frozen=True)
class Screen:
    passed: int
    limiting: str
    ratio: float
    delta: tuple
    water: float
    power: float
    psi: float
    joint_only: int
    one_at_time: int


def screen(run,water,power,psi):
    """No load-case mixing. The minimum reserves can occur at different points."""
    names=tuple(run.exceed)
    ratios=np.asarray([run.exceed[key] for key in names],float)
    if ratios.shape!=(len(names),len(CUBE)) or not np.isfinite(ratios).all():
        raise ValueError('incomplete or nonfinite sensitivity')
    worst=ratios.max(axis=0)
    if not np.allclose(worst,run.worst,rtol=1.e-11,atol=1.e-12):
        raise ValueError('unreconciled limits')
    i,j=np.unravel_index(ratios.argmax(),ratios.shape)
    triggers={v for v,r in zip(CUBE,worst) if r>1+TOL}
    singles={v for v in triggers if np.count_nonzero(v)==1}
    hidden=sum(np.count_nonzero(v)>1 and not any(
        tuple(s if k==a else 0. for k,s in enumerate(v)) in singles
        for a in range(3)) for v in triggers)
    return Screen(len(CUBE)-len(triggers),names[i],float(worst[j]),CUBE[j],
                  float(water-np.max(run.annual[:,3])),float(power-np.max(run.demand)),
                  float(np.min(run.index)-psi),hidden,len(singles))


def perturbed(q,offset,co):
    shifts=np.asarray(CUBE)
    return q*(1+shifts[:,0]),offset+shifts[:,1],co+shifts[:,2]


def settings(q,floor,offset,lo,hi,max_offset):
    """An issueable set of nominal controls. Keep the same minimum temperature."""
    if not 0<lo<=hi or max_offset<0:raise ValueError('control limits')
    first=math.ceil(100*lo/(1+min(FLOW)))/100
    last=math.floor(100*hi/(1+max(FLOW)))/100
    if first>last:return np.empty((0,3))
    flows=np.r_[q*(1+np.array([-.02,-.01,-.005,0,.005,.01,.02])),first,last]
    x=np.unique(np.clip(np.round(flows,2),first,last))
    y=np.unique(np.round(np.clip(offset+np.array([-2.,-1.,-.5,0.,.5,1.,2.,4.]),
                                 0.,math.floor(max_offset*100)/100),2))
    return np.array(list(product(x,[floor],y)),float)


def salt_targets(flows,cap,buffer=.0008):
    """The upper endpoint must respect silica and PSI in every flow state."""
    f,inv=np.unique(flows,return_inverse=True)
    tested=f[:,None]*(1+np.asarray(FLOW))
    bounds=np.asarray(cap(tested.ravel()),float).reshape(tested.shape)
    if not np.isfinite(bounds).all() or not math.isfinite(buffer) or buffer<0:
        raise ValueError('chemical bounds')
    high=bounds.min(1)-buffer-max(SALT)
    return (np.floor(high*1000.)/1000.)[inv.ravel()]


def reduced(rows,cycles,evaluate,chunk=11):
    """Screen nine flow/reset states at the adverse low salt endpoint.

    Makeup is evaporation plus max(drift, evaporation/(COC-1)).
    With the equipment fixed it is nonincreasing in COC. The high endpoint
    has already been bounded by salt_targets(). For the three salt levels
    this leaves the largest water, blowdown, and load ratios to check.
    """
    pairs=np.asarray(list(product(FLOW,RESET)))
    if len(cycles)!=len(rows):raise ValueError('missing cycles')
    valid=[]
    for i in range(0,len(rows),chunk):
        block=rows[i:i+chunk]
        Q,F,O=block.T
        co=cycles[i:i+chunk]
        if (co+min(SALT)<=1).any():raise ValueError('concentration domain')
        z=evaluate((Q[:,None]*(1+pairs[:,0])).ravel(),np.repeat(F,len(pairs)),
                   (O[:,None]+pairs[:,1]).ravel(),np.repeat(co+min(SALT),len(pairs)))
        worst=np.asarray(z.worst,float).reshape(len(Q),len(pairs))
        valid.extend(np.isfinite(worst).all(1)&(worst.max(1)<=1+TOL))
    return np.asarray(valid,dtype=bool)

def breakpoints(count,cells,minimum,lo,hi):
    """Cover both sides of each attainable stage switch under the three meter errors.

    With i chillers and k active cells, the switch in nominal project flow
    is at k * minimum * count / (i * multiplier). Quantize *outward* so an
    exact decimal transition is checked on both its lower and upper sides.
    """
    if not (1<=count<=32 and 2<=cells<=128 and 0<minimum and 0<lo<=hi):
        raise ValueError('invalid staging input')
    first=math.ceil(100*lo/(1+min(FLOW)))
    last=math.floor(100*hi/(1+max(FLOW)))
    if first>last:return np.array([])
    ticks={first,last}
    for i,k,delta in product(range(1,count+1),range(2,cells+1),FLOW):
        exact=round(100*k*minimum*count/(i*(1+delta)),8)
        if exact<first-1 or exact>last+1:continue
        ticks.update([math.ceil(exact)-1,math.ceil(exact),math.floor(exact)+1])
    return np.array(sorted(q for q in ticks if first<=q<=last))/100.


def secondary(primary,Q,F,O,count,cells,low,lo,hi,min_t,max_t,warmest):
    """Search additional staging borders and temperature options on the same roof."""
    flow=breakpoints(count,cells,low,lo,hi)
    if not len(flow):return np.empty((0,3))
    if len(flow)>17:
        # Keep the bounds, broad coverage and the closest discontinuities.
        ix=np.unique(np.r_[np.linspace(0,len(flow)-1,7,dtype=int),np.argsort(abs(flow-Q))[:10]])
        flow=flow[ix]
    offsets=np.unique(np.round(np.clip([0.,O-3,O,O+2.,O+6,max_t-warmest],
                        0.,math.floor((max_t-warmest)*100)/100),2))
    temp=np.unique(np.round(np.clip([min_t,F,F+4,F+8],min_t,max_t-3),2))
    old={tuple(v) for v in primary}
    fresh=[v for v in product(flow,temp,offsets) if v not in old]
    return np.asarray(fresh,float).reshape((-1,3))
