"""Conservative screening of quantities in optional review prose.

Match a supported number and unit as one item. Keep signs and use exact
conversion factors. A supported pair can still name the wrong component,
source revision or physical limit. A computed result belongs in the
calculation ledger before it is used as evidence in a review.
"""
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
import re
import balance


ALIASES={'mm²':'mm2','m²':'m2','m³':'m3','ft²':'ft2','ft³':'ft3','in²':'in2',
         'yd³':'yd3','kips':'kip','kipf':'kip','hours':'h','hour':'h','hr':'h','hrs':'h',
         'minutes':'min','minute':'min','seconds':'s','second':'s','days':'day',
         'ohms':'ohm','Ω':'ohm','amperes':'A','amps':'A','kWh':'kWh',
         'percent':'%','gpm':'US_gpm','gal':'US_gal','°C':'degC','°F':'degF',
         'Δ°C':'delta_degC','Δ°F':'delta_degF','ΔK':'delta_K'}
BASE={k for k in balance.BASE if k not in ('1','in')}|set(ALIASES)|{'degC','degF','K'}
ATOMS='(?:'+'|'.join(map(re.escape,sorted(BASE,key=lambda k:(-len(k),k))))+')'
VALUE=r'(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d{1,2})?'
READING=re.compile(r'(?<![\w.,/])(?P<v>[+\-−]?'+VALUE+r')\s*(?P<u>'+ATOMS+
                   r'(?:[ \t]*/[ \t]*'+ATOMS+r')?)(?![\w°]|/\w)')
ROLE={
    'day':r'\b(?:solar[ -]window|day(?:time|light)|midday|in.window)\b.{0,18}?\bmin(?:imum)?\b',
    'overall':r'\b(?:all[ -]hours|absolute|overnight|24[ -]hour|whole[ -]day)\b.{0,18}?\bmin(?:imum)?\b',
    'headroom':r'\b(?:headroom|spare capacity)\b',
    'rating':r'\b(?:nameplate|requested capacity|capacity requested)\b',
    'peak':r'\b(?:point maximum|maximum point|single[ -]point)\b',
    'average':r'\b(?:nine[ -]point mean|surface mean|mean rise)\b',
}
_BOUND=re.compile(r'(?:[;\n|]|\.(?:\s|$)|\b(?:versus|against|whereas)\b)',re.I)


@dataclass(frozen=True)
class Fact:
    value:Fraction
    dimensions:tuple
    label:str
    role:str=''

    @property
    def key(self):return self.value,self.dimensions


def quantity(value,unit):
    v=balance.number(str(value).replace(',','').replace('−','-'))
    u='/'.join(ALIASES.get(k.strip(),k.strip()) for k in unit.split('/'))
    if u in ('degC','degF','K'):
        if u=='degC':v+=Fraction('273.15')
        if u=='degF':v=(v+Fraction('459.67'))*Fraction(5,9)
        return v,(('absolute temperature',1),)
    scale,dims=balance.scale([u])
    return v*scale,tuple(sorted((k,n) for k,n in dims.items() if n))


def readings(text):
    for clause in _BOUND.split(text):
        # Only attribute a role for single-claim phrases. A multi-value
        # sentence cannot reliably be aligned by nearest-word distance.
        hits=list(READING.finditer(clause))
        if not hits:continue
        roles=[r for r,q in ROLE.items() if re.search(q,clause,re.I)] if len(hits)==1 else []
        role=roles[0] if len(roles)==1 else ''
        for h in hits:
            try:v,d=quantity(h['v'],h['u'])
            except (ValueError,TypeError):continue
            yield Fact(v,d,h[0],role)


class Register:
    def __init__(self,evidence,bindings=()):
        self.source=set()
        self.by_role=defaultdict(set)
        for q in readings(evidence):
            self.source.add(q.key)
            if q.role:self.by_role[q.role,q.dimensions].add(q.value)
        for role,value,unit in bindings:
            v,d=quantity(value,unit)
            self.source.add((v,d))
            self.by_role[role,d]={v}

    def compare(self,text):
        found=set()
        held=set()
        for q in readings(text):
            observed=self.by_role.get((q.role,q.dimensions))
            if q.key not in self.source or (observed and q.value not in observed):
                held.add((q.role+' '+q.label).strip())
            else:found.add(q.key)
        return found,held

    def replacement(self,old,new):
        before,first=self.compare(old)
        after,second=self.compare(new)
        return not (before-after or second-first)
