"""Evaluate a two-parameter reset law from one-dimensional operating traces.

For the schedule max(f, w + o), sorted weather bins split at w = f - o.
A floor-only kernel supplies the prefix and an offset-only kernel supplies
the suffix. Additive quantities and peaks can therefore be tabulated for a
whole Cartesian product using only one physical profile per axis value.

Requires independent bins, identical hardware, load, flow and chemistry,
an identical tie convention and no history-dependent state. The equipment
model itself can be discontinuous, including staging and minimum-speed cycling.
"""
from dataclasses import dataclass
import numpy as np


def axis(x):
    v=np.asarray(x,dtype=float)
    if v.ndim!=1 or not v.size or not np.isfinite(v).all():raise ValueError('finite nonempty axis required')
    return v


class Cuts:
    """Merge 2-D banks of responses. Rows are settings, columns are common bins."""
    def __init__(self,weather,floors,offsets):
        w,f,o=map(axis,(weather,floors,offsets))
        if min(o)<0:raise ValueError('negative reset offset')
        if (len(f)+len(o))*len(w)>5_000_000 or len(f)*len(o)>2_000_000:
            raise ValueError('split this operating grid into blocks')
        self.f,self.o=f,o
        self.order=w.argsort(kind='stable')
        sorted_w=w[self.order]
        # Use the same addition as the physical controller on tie boundaries.
        self.k=np.column_stack([np.searchsorted(sorted_w+delta,f,side='right') for delta in o])
        self.i=np.arange(f.size)[:,None]
        self.j=np.arange(o.size)[None,:]

    def values(self,bank):
        a=np.asarray(bank,dtype=float)
        if a.shape!=(len(self.f)+len(self.o),len(self.order)) or not np.isfinite(a).all():
            raise ValueError('one finite value per profile and bin')
        return a[:len(self.f),self.order],a[len(self.f):,self.order]

    def combine(self,bank,maximum=False):
        a,b=self.values(bank)
        op=np.maximum if maximum else np.add
        neutral=-np.inf if maximum else 0.
        def scan(x):
            start=np.full((x.shape[0],1),neutral)
            return np.concatenate([start,op.accumulate(x,axis=1)],axis=1)
        prefix=scan(a)
        suffix=scan(b[:,::-1])[:,::-1]
        answer=op(prefix[self.i,self.k],suffix[self.j,self.k])
        if not np.isfinite(answer).all():raise ValueError('nonfinite aggregate')
        return answer

    def event(self,temperature,bank):
        state=axis(bank)
        if len(state)!=len(self.f)+len(self.o) or not np.isfinite(float(temperature)):
            raise ValueError('one event per profile')
        return np.where(self.f[:,None]>=float(temperature)+self.o[None,:],
                        state[:len(self.f),None],state[None,len(self.f):])

    def settings(self,minimum):
        if not np.isfinite(minimum) or min(self.f)<minimum:raise ValueError('floor below machine limit')
        return (np.r_[self.f,np.full(len(self.o),minimum)],np.r_[np.zeros(len(self.f)),self.o])


@dataclass
class Trade:
    cuts:Cuts
    cost:np.ndarray
    utilization:np.ndarray
    metered:np.ndarray

    def select(self,reserve,cap=4):
        """Keep the original ranking. Within the reserve, minimize discounted cost."""
        if not 0<=reserve<1 or type(cap)!=int or cap<=0:raise ValueError('ranking parameters')
        shape=self.cuts.k.shape
        def flat(v):
            if v.shape!=shape or not np.isfinite(v).all():raise ValueError('grid dimensions or values')
            return v.ravel()
        penalty=np.maximum(0.,flat(self.utilization)-1.-1.e-9)
        shortfall=np.maximum(0.,flat(self.metered)-1.+reserve)
        order=np.lexsort((flat(self.cost),shortfall,penalty))
        return np.unravel_index(order[:cap],shape)
