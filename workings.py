"""A bounded interpreter for scalar working notes. No dynamic code execution."""
import ast
import math
import operator
import re
from evidence import codes,numbers
from office import Grid


FUNCTIONS={k:getattr(math,k) for k in ('sqrt','log','log10','exp','sin','cos','tan','asin','acos','atan',
                                     'atan2','hypot','ceil','floor','degrees','radians')}
FUNCTIONS.update(abs=abs,min=min,max=max)
OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv,
     ast.Pow:operator.pow,ast.Mod:operator.mod}


def finite(v):
    if type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1e36:raise ValueError('invalid magnitude')
    return float(v)


def value(expr,env=None):
    if type(expr)!=str or len(expr)>230:raise ValueError('use a short scalar expression')
    if env is None:env={}
    tree=ast.parse(expr.strip().replace('^','**'),mode='eval').body
    if sum(1 for _ in ast.walk(tree))>85:raise ValueError('too complex')
    def walk(t):
        if isinstance(t,ast.Name):
            if t.id=='pi':return math.pi
            return finite(env[t.id])
        if isinstance(t,ast.Constant):return finite(t.value)
        if isinstance(t,ast.BinOp) and type(t.op) in OPS:
            x,y=walk(t.left),walk(t.right)
            if isinstance(t.op,ast.Pow) and abs(y)>16:raise ValueError('exponent outside working limits')
            return finite(OPS[type(t.op)](x,y))
        if isinstance(t,ast.UnaryOp):
            if isinstance(t.op,ast.UAdd):return walk(t.operand)
            if isinstance(t.op,ast.USub):return -walk(t.operand)
        if isinstance(t,ast.Call) and isinstance(t.func,ast.Name) and t.func.id in FUNCTIONS and not t.keywords and len(t.args)<=12:
            return finite(FUNCTIONS[t.func.id](*(walk(x) for x in t.args)))
        raise ValueError('unsupported arithmetic')
    return walk(tree)


def calculate(steps,corpus,refs):
    rows=[]
    bad=[]
    env={}
    # Constants found in expressions may represent conversions, units, or method parameters.
    constants={0,1,2,3,4,5,6,7,8,9,10,12,16,24,30,32,36,60,90,100,180,360,365,1000,3600,
               10000,1e6,.5,.75,.25,.3048,25.4,9.81,9.80665,273.15,101325}
    available=numbers(corpus)|constants
    allowed=set(refs)
    for step in (steps or [])[:50]:
        if not isinstance(step,dict):continue
        try:
            k=step['id']
            if not isinstance(k,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,20}',k) or k in env:continue
            u,source,expr=map(str,(step['unit'],step['source'],step['expr']))
            if not codes(source) or codes(source)-allowed:raise ValueError('source tag')
            computed=value(expr,env)
            if len(u)>36 or len(source)>135:raise ValueError('long label')
            literals={float(n.value) for n in ast.walk(ast.parse(expr.replace('^','**'),mode='eval'))
                      if isinstance(n,ast.Constant)}
            missing=literals-available
            if missing:
                raise ValueError('untraced constants '+str(sorted(missing))[:90])
            env[k]=computed
            rows.append([k,expr,f'{computed:.7g} {u}',source])
        except (ValueError,TypeError,SyntaxError,KeyError,ArithmeticError,RecursionError) as e:
            bad.append(str(step)[:200]+' / '+str(e)[:100])
    return rows,bad


def ledger(rows):
    return Grid(['Symbol','Working','Result','Basis'],rows,(1.2,2.4,1.3,1.7))
