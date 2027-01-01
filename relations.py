"""Small dimensional polynomials over measured quantities.

Expressions are parsed, never executed. A symbol names one measured field,
including every repeated occurrence. Absolute temperatures can be compared,
shifted by a temperature difference or subtracted to obtain a difference.
"""
import ast
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
import keyword
import re

import balance


@dataclass
class Source:
    name:str
    column:str
    unit:str
    radius:Fraction
    scale:Fraction
    offset:Fraction
    dims:Counter
    absolute:bool

    @classmethod
    def create(cls,name,entry):
        if not (type(name)==str and re.fullmatch('[a-zA-Z][a-zA-Z0-9_]{0,20}',name) and
                not keyword.iskeyword(name) and isinstance(entry,list) and len(entry) in (2,3)):
            raise ValueError('each variable requires a column, unit and optional absolute radius')
        field,unit=entry[:2]
        if not isinstance(field,str) or not field.strip():raise ValueError('empty field name')
        width=balance.number(entry[2] if len(entry)==3 else 0)
        if width<0:raise ValueError('negative uncertainty')
        at={'K':(Fraction(1),Fraction(0)),'degC':(Fraction(1),Fraction('273.15')),
            'degF':(Fraction(5,9),Fraction('459.67')*Fraction(5,9))}
        if unit in at:
            factor,offset=at[unit]
            dims=Counter(H=1)
        else:
            factor,dims=balance.scale([unit])
            offset=Fraction(0)
        return cls(name,field,unit,width,factor,offset,dims,unit in at)

    def convert(self,v):
        x=v*self.scale+self.offset
        if self.absolute and x<0:raise ValueError('temperature below absolute zero')
        return x


@dataclass
class Quantity:
    poly:dict
    dims:Counter
    absolute:bool=False

    def __post_init__(self):
        if (len(self.poly)>96 or any(max(v.numerator.bit_length(),v.denominator.bit_length())>1536
                                     for v in self.poly.values()) or sum(map(abs,self.dims.values()))>64):
            raise ValueError('oversized polynomial')

    def add(self,other,sign):
        if self.dims!=other.dims:raise ValueError('incompatible additive dimensions')
        degree=int(self.absolute)+sign*int(other.absolute)
        if degree not in (0,1):raise ValueError('invalid absolute temperature operation')
        q=self.poly.copy()
        for p,v in other.poly.items():q[p]=q.get(p,0)+sign*v
        return Quantity({p:v for p,v in q.items() if v},self.dims,bool(degree))

    def product(self,other):
        if self.absolute or other.absolute:raise ValueError('take a difference between absolute temperatures first')
        dims=self.dims.copy()
        dims.update(other.dims)
        q={}
        if len(self.poly)*len(other.poly)>512:raise ValueError('split the equation')
        for a,x in self.poly.items():
            for b,y in other.poly.items():
                p=tuple(i+j for i,j in zip(a,b))
                if sum(p)>6:raise ValueError('degree exceeds six')
                q[p]=q.get(p,0)+x*y
        return Quantity({p:v for p,v in q.items() if v},dims)


def polynomial(inputs,left,right,unit):
    zero=(0,)*len(inputs)
    seen=set()
    env={}
    for i,src in enumerate(inputs):
        e=zero[:i]+(1,)+zero[i+1:]
        if src.name in env:raise ValueError('duplicate symbol')
        env[src.name]=Quantity({e:Fraction(1)},src.dims,src.absolute)
    def constant(x):return Quantity({zero:x},Counter())
    def compile_side(text):
        if not (type(text)==str and 1<=len(text)<=240 and text.isascii()):
            raise ValueError('use a short algebraic expression')
        raw=text.strip().replace('^','**')
        try:root=ast.parse(raw,mode='eval').body
        except SyntaxError as e:raise ValueError('invalid expression') from e
        if sum(1 for _ in ast.walk(root))>80:raise ValueError('expression too complex')
        def walk(t):
            if type(t)==ast.Name and t.id in env:
                seen.add(t.id)
                return env[t.id]
            if type(t)==ast.Constant and type(t.value) in (float,int):
                return constant(balance.number(ast.get_source_segment(raw,t)))
            if isinstance(t,ast.UnaryOp):
                z=walk(t.operand)
                if isinstance(t.op,ast.UAdd):return z
                if isinstance(t.op,ast.USub):return constant(-1).product(z)
            if isinstance(t,ast.BinOp):
                a=walk(t.left)
                if isinstance(t.op,ast.Pow):
                    if (not isinstance(t.right,ast.Constant) or type(t.right.value)!=int or
                            t.right.value not in (1,2,3,4)):
                        raise ValueError('integer exponent from 1 through 4 required')
                    q=a
                    for _ in range(t.right.value-1):q=q.product(a)
                    return q
                b=walk(t.right)
                if isinstance(t.op,ast.Add):return a.add(b,1)
                if isinstance(t.op,ast.Sub):return a.add(b,-1)
                if isinstance(t.op,ast.Mult):return a.product(b)
                if isinstance(t.op,ast.Div):
                    if b.absolute or not (b.poly.keys()=={zero} and b.poly[zero] and b.dims==Counter()):
                        raise ValueError('only divide by a nonzero dimensionless constant')
                    return a.product(constant(Fraction(1)/b.poly[zero]))
            raise ValueError('unsupported symbol or operator')
        return walk(root)
    a=compile_side(left)
    b=compile_side(right)
    delta=a.add(b,-1)
    if delta.absolute:raise ValueError('compare temperatures of the same kind')
    if seen!=set(env):raise ValueError('unused variable')
    factor,dims=balance.scale([unit])
    if dims!=delta.dims:raise ValueError('wrong residual unit')
    if not delta.poly or not any(sum(p) for p in delta.poly):
        raise ValueError('constant identity cannot check an observation')
    return {p:v/factor for p,v in delta.poly.items()}
