"""A sufficient condition for two independently written bid checks to coincide.

Use exact rational coefficients in canonical column order. An inequality is
a signed pass margin. Multiplication by a positive constant is harmless when
the tolerance scales too. An equality is a pair of inequalities. Matching
does not establish that either interpretation of the brief was right.
"""
import balance
from relations import Source,polynomial


def normalize(rule):
    if set(rule)!={'columns','left','right','sense','unit','tolerance'}:raise ValueError('incomplete independent rule')
    if not isinstance(rule['columns'],dict) or not 1<=len(rule['columns'])<=8:raise ValueError('invalid column count')
    sources=sorted([Source.create(k,x) for k,x in rule['columns'].items()],key=lambda s:s.column)
    if len(set(s.column for s in sources))!=len(sources):raise ValueError('duplicate field')
    body=polynomial(sources,rule['left'],rule['right'],rule['unit'])
    if any(not any(v[i] for v in body) for i in range(len(sources))):
        raise ValueError('input cancelled out of the comparison')
    inputs=tuple((s.column,s.scale,s.offset,tuple(sorted(s.dims.items())),s.absolute,s.radius) for s in sources)
    tolerance=balance.number(rule['tolerance'])
    directions={'>=':[1],'<=':[-1],'==':[-1,1]}.get(rule['sense'])
    if not directions or tolerance<0:raise ValueError('bad inequality')
    zero=(0,)*len(inputs)
    scale=abs(body[min(v for v in body if v!=zero)])
    def side(sign):
        signed={v:sign*x for v,x in body.items()}
        signed[zero]=signed.get(zero,0)+tolerance
        return tuple(sorted((v,x/scale) for v,x in signed.items() if x))
    return inputs,tuple(sorted(side(d) for d in directions))


def agree(first,second):
    return normalize(first)==normalize(second)
