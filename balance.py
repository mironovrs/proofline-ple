"""Keyed material, energy, duration and cost checks on the delivered bytes.

Join by literal identifiers, never by row position. Both sides must cover the
same keys. Each row contributes a product of columns to its key's subtotal.
The default forbids duplicate keys. Aggregation requires an explicit opt-in.
A certificate covers this relation only, not the selection of design inputs.
"""
from collections import Counter
import csv
from decimal import Decimal
from fractions import Fraction
import hashlib
import io
import json
import re
import zipfile

from probe import directory, unambiguous


# Coherent length, mass, time, current, cost, piece count and temperature differences.
# Unlike angles or ratios, purchase quantities retain a count dimension.
BASE = {
    '1':('1',''), '%':('0.01',''), 'ea':('1','C'), 'USD':('1','D'),
    'mm':('.001','L'), 'm':('1','L'), 'km':('1000','L'),
    'ft':('.3048','L'), 'in':('.0254','L'), 'cm':('.01','L'),
    'm2':('1','LL'), 'ft2':('.09290304','LL'), 'm3':('1','LLL'),
    'L':('.001','LLL'), 'US_gal':('.003785411784','LLL'),
    's':('1','T'), 's2':('1','TT'), 'min':('60','T'), 'h':('3600','T'), 'day':('86400','T'),
    'kg':('1','M'), 'g':('.001','M'), 't':('1000','M'),
    'N':('1','ML/TT'), 'kN':('1000','ML/TT'), 'lbf':('4.4482216152605','ML/TT'),
    'Pa':('1','M/LTT'), 'kPa':('1000','M/LTT'), 'MPa':('1e6','M/LTT'),
    'J':('1','MLL/TT'), 'kJ':('1000','MLL/TT'), 'MJ':('1e6','MLL/TT'),
    'Wh':('3600','MLL/TT'), 'kWh':('3600000','MLL/TT'), 'MWh':('3.6e9','MLL/TT'),
    'W':('1','MLL/TTT'), 'kW':('1000','MLL/TTT'), 'MW':('1e6','MLL/TTT'),
    'V':('1','MLL/TTTI'), 'kV':('1000','MLL/TTTI'),
    'A':('1','I'), 'mA':('.001','I'),
}

def derived():
    ft=Fraction(BASE['ft'][0])
    inch=Fraction(BASE['in'][0])
    force=Fraction(BASE['lbf'][0])
    return {
        'lbm':('.45359237','M'), 'kip':(1000*force,'ML/TT'),
        'psi':(force/inch**2,'M/LTT'), 'ksi':(1000*force/inch**2,'M/LTT'),
        'psf':(force/ft**2,'M/LTT'), 'ksf':(1000*force/ft**2,'M/LTT'),
        'in2':(inch**2,'LL'), 'mm2':('1e-6','LL'), 'acre':(43560*ft**2,'LL'),
        'cm2':('1e-4','LL'), 'cm3':('1e-6','LLL'), 'mm3':('1e-9','LLL'),
        'cm4':('1e-8','LLLL'), 'in3':(inch**3,'LLL'), 'ft4':(ft**4,'LLLL'),
        'm4':(1,'LLLL'), 'mm4':('1e-12','LLLL'), 'in4':(inch**4,'LLLL'),
        'N_m':(1,'MLL/TT'), 'kN_m':(1000,'MLL/TT'), 'kip_ft':(1000*force*ft,'MLL/TT'),
        'lbf_in':(force*inch,'MLL/TT'), 'N_mm':('.001','MLL/TT'),
        'ft3':(ft**3,'LLL'), 'yd3':((3*ft)**3,'LLL'), 'acre_ft':(43560*ft**3,'LLL'),
        'mV':('.001','MLL/TTTI'), 'kA':('1000','I'),
        'ohm':('1','MLL/TTTII'), 'mohm':('.001','MLL/TTTII'),
        'kft':(1000*ft,'L'), 'bar':('100000','M/LTT'), 'mbar':('100','M/LTT'),
        'J_per_kgK':('1','LL/TTH'), 'kJ_per_kgK':('1000','LL/TTH'),
        'W_per_mK':('1','ML/TTTH'), 'BTU_IT':('1055.05585262','MLL/TT'),
        'RT':(Fraction('1055.05585262')*12000/3600,'MLL/TTT'),
        'US_gpm':(Fraction(BASE['US_gal'][0])/60,'LLL/T'),
        'cfm':(ft**3/60,'LLL/T'), 'cfs':(ft**3,'LLL/T'),
        'delta_K':('1','H'), 'delta_degC':('1','H'), 'delta_degF':(Fraction(5,9),'H'),
    }


BASE.update(derived())


def scale(units):
    factor=Fraction(1)
    dims=Counter()
    for unit in units:
        if not isinstance(unit,str) or unit.count('/')>1:raise ValueError('expected unit or unit/unit')
        for side,part in enumerate(unit.split('/')):
            if part not in BASE:raise ValueError('unsupported unit '+part[:40])
            c,d=BASE[part]
            num,_,den=d.partition('/')
            factor*=Fraction(c)**(1-2*side)
            dims.update(den if side else num)
            dims.subtract(num if side else den)
    return factor,dims


def number(raw):
    s=str(raw).strip()
    if len(s)>48 or not re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,3})?',s):
        raise ValueError('missing or ambiguous number')
    d=Decimal(s)
    if abs(d.adjusted())>48:raise ValueError('excessive magnitude')
    return Fraction(d)


def table(spec,files):
    name=spec['file']
    raw=files[name]
    if not raw or len(raw)>12*1024**2:raise ValueError('empty or oversized file')
    if 'member' in spec:
        name=spec['member']
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            directory(z,96*1024**2)
            if z.getinfo(name).file_size>24*1024**2:raise ValueError('large table')
            raw=z.read(name)
    if name.lower().endswith('.json'):
        if 'sheet' in spec:raise ValueError('no worksheet in JSON')
        root=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=unambiguous,parse_float=Decimal)
        if 'rows' in spec:root=root[spec['rows']]
        if not isinstance(root,list) or not 1<=len(root)<=80000:raise ValueError('expected a JSON array of records')
        for r in root:
            if not isinstance(r,dict):raise ValueError('record must be an object')
            yield r
        return
    if 'rows' in spec:raise ValueError('rows applies to JSON only')
    book=None
    if name.lower().endswith('.csv'):
        if 'sheet' in spec:raise ValueError('no worksheet in CSV')
        rows=csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline=''),strict=True)
    elif name.lower().endswith('.xlsx'):
        from openpyxl import load_workbook
        with zipfile.ZipFile(io.BytesIO(raw)) as z:directory(z,96*1024**2)
        book=load_workbook(io.BytesIO(raw),read_only=True,data_only=False,keep_links=False)
        sheet=book[spec['sheet']]
        if (sheet.max_column or 0)>512 or (sheet.max_row or 0)>80001:
            book.close()
            raise ValueError('oversized worksheet')
        rows=sheet.iter_rows(values_only=True)
    else:
        raise ValueError('need CSV, XLSX or JSON')
    try:
        cols=next(rows,None)
        if (not cols or len(cols)>512 or len(set(cols))!=len(cols) or
                not all(isinstance(s,str) and s.strip() for s in cols)):
            raise ValueError('missing or duplicate headers')
        for i,row in enumerate(rows):
            if len(row)!=len(cols) or i>=80000:raise ValueError('ragged or oversized table')
            if book is not None and all(x is None for x in row):continue
            yield dict(zip(cols,row))
    finally:
        if book is not None:book.close()


def totals(spec,files,dimensions,intervals=False):
    allowed={'file','sheet','member','rows','by','product','sum'}
    if intervals:allowed.update({'radius','resolution'})
    if set(spec)-allowed:raise ValueError('unexpected selector')
    keys=spec['by']
    product=spec['product']
    collect=spec.get('sum',False)
    if type(collect)!=bool or not isinstance(keys,list) or len(keys)>8 or len(set(keys))!=len(keys):
        raise ValueError('by needs 0 to 8 distinct key columns. sum needs a boolean.')
    if not isinstance(product,dict) or not 1<=len(product)<=5:raise ValueError('product needs 1 to 5 column units')
    factor,dims=scale(product.values())
    if dims!=dimensions:raise ValueError('incompatible physical dimensions')
    if intervals:
        from metrology import Range,widths
        radii=widths(product,spec)
        factor=Range.reading(factor)
    values={}
    count=0
    for row in table(spec,files):
        if not all(type(row[c]) in (str,int) and str(row[c]).strip()
                   and not str(row[c]).startswith('=') for c in keys):
            raise ValueError('need explicit text or integer identifiers')
        key=tuple(str(row[c]) for c in keys)
        if key in values and not collect:raise ValueError('duplicate key '+str(key)[:90])
        value=factor
        for c in product:
            try:
                v=number(row[c])
                value*=Range.reading(v,radii[c]) if intervals else v
            except ValueError as exc:raise ValueError(f'field {c} in row {count+1}: {exc}') from exc
        values[key]=values[key]+value if key in values else value
        count+=1
    if not count:raise ValueError('no records')
    return values,count


def paths(plan):
    if plan.get('mode')=='offers':
        import shortlist
        return shortlist.split(plan)[2]
    if plan.get('mode')=='equation':
        import enclosure
        enclosure.define(plan)
        return list(dict.fromkeys(s['file'] for s in plan['inputs']))
    return list(dict.fromkeys(plan[side]['file'] for side in ('left','right')))


def reconcile(plan,files):
    if plan.get('mode')=='window':
        import rolling
        return rolling.query(plan,files)
    if plan.get('mode')=='offers':
        import shortlist
        return shortlist.rank(plan,files)
    if plan.get('mode')=='equation':
        import enclosure
        return enclosure.compare(plan,files)
    if plan.get('mode')=='interval':
        import metrology
        return metrology.compare(plan,files)
    if plan.get('mode')=='labels':
        import recordguard
        if set(plan)!={'left','right','mode'}:raise ValueError('label comparison takes only left and right')
        left,right=plan['left'],plan['right']
        allowed={'file','sheet','member','rows','by','labels'}
        if any(set(s)-allowed for s in (left,right)):
            raise ValueError('unexpected selector in label comparison')
        if (len(left['by'])!=len(right['by']) or len(left['labels'])!=len(right['labels']) or left==right):
            raise ValueError('need two different selectors with matching key and label widths')
        def read(spec):
            return recordguard.labels(table(spec,files),spec['by'],spec['labels'])
        return recordguard.compare(read(left),read(right))
    if set(plan)-{'unit','tolerance','sense','left','right'}:raise ValueError('unexpected check field')
    unit=plan['unit']
    factor,dims=scale([unit])
    tolerance=number(plan['tolerance'])
    sense=plan.get('sense','==')
    if tolerance<0 or sense not in ('==','<=','>='):raise ValueError('invalid tolerance or relation')
    left,right=plan['left'],plan['right']
    if (len(left['by'])!=len(right['by']) or
        {k:v for k,v in left.items() if k!='sum'}=={k:v for k,v in right.items() if k!='sum'}):
        raise ValueError('require distinct selectors and equal key widths')
    a,na=totals(left,files,dims)
    b,nb=totals(right,files,dims)
    missing=a.keys()-b.keys()
    extra=b.keys()-a.keys()
    keys=a.keys()&b.keys()
    def excess(k):
        delta=(a[k]-b[k])/factor
        return abs(delta) if sense=='==' else delta if sense=='<=' else -delta
    worst=max(sorted(keys),key=excess,default=None)
    bad=sum(excess(k)>tolerance for k in keys)
    answer=dict(ok=not(missing or extra or bad),rows=[na,nb],matched=len(keys),outside_tolerance=bad,
                only_left=len(missing),only_right=len(extra),unit=unit,tolerance=float(tolerance),sense=sense)
    if missing:answer['unmatched_left']=min(missing)
    if extra:answer['unmatched_right']=min(extra)
    if worst is not None:
        answer.update(key=worst,left=float(a[worst]/factor),right=float(b[worst]/factor),
                      margin=float(tolerance-excess(worst)))
    return answer


def parse(raw):
    if type(raw)!=str or len(raw)>5500:raise ValueError('give a short JSON check')
    return json.loads(raw,object_pairs_hook=unambiguous,parse_float=Decimal)


EXAMPLE={
    'left':dict(file='readings.csv',by=['zone'],product={'load':'kW','time':'h'},sum=True),
    'right':dict(file='design.zip',member='report.xlsx',sheet='Summary',by=['area'],product={'energy':'kWh'}),
    'unit':'kWh','tolerance':0.005,'sense':'==',
}
HELP=('Provide one plan as JSON. Example: '+json.dumps(EXAMPLE)+
      '. For exact identity, use {"mode":"labels","left":{"file":"source.csv","by":["ID"],'
      '"labels":["class"]},"right":{"file":"report.csv","by":["id"],"labels":["system"]}}. '
      'Unique keys and nonempty literal labels (text or integers) on both sides, paired in order'+
      '. Use CSV, XLSX with sheet, or a JSON array with optional rows key. member selects an exact path in a ZIP. '
      'Use literal column names. Each row contributes its product of named numeric columns. '
      'by lists matching key columns in order. An empty list means the grand total. '
      'Set sum to true to group repeated keys. Both sides must cover identical key sets. '
      'Use ==, <= or >=. tolerance is absolute in the given unit. Avoid formulas and cached values. '
      'For rounded inputs add "mode":"interval". Within left or right specify "resolution":{"flow":0.1} '
      'for values rounded to nearest tenth (half step on each side), or "radius":{"mass":0.2} for a direct '
      'absolute bound. Use column units. No bounds are inferred. Output certified means the relation holds '
      'over the entire box, violated means impossible and unresolved means more precision or joint evidence needed. '
      'Absolute temperatures cannot be multiplied. Use delta_degC etc. only for differences. '
      'For repeated measurements and polynomial checks use mode "equation". Example '
      '{"mode":"equation","inputs":[{"file":"panel.csv","by":["tag"],"columns":{"i":["current","A",0.5],'
      '"r":["R","mohm",0.1],"p":["allowed","W"]}}],"left":"i^2*r","right":"p","unit":"W",'
      '"sense":"<=","tolerance":0}. Each name maps to a column, unit and optional absolute radius. '
      'Reuse that name everywhere the same reading occurs. Up to eight symbols across five tables. '
      'Each key appears once per table. Use + - * ^, integer powers 1 to 4, division by a constant and '
      'dimensionless coefficients. Scales are converted automatically. This mode also accepts K, degC, '
      'degF for comparisons and differences. The residual is left minus right. A counterexample is an '
      'evaluated input. A negative lower bound alone may be conservative. '
      'Allowed units or simple ratios such as USD/ea: '+', '.join(BASE))


async def perform(agent,raw):
    import asyncio
    plan=parse(raw)
    evidence={}
    headings={}
    if 'read_again' in plan:
        import choice_reading
        plan,evidence=await choice_reading.confirm(agent,plan,headings)
    files={}
    for name in paths(plan):
        if not isinstance(name,str) or not name.strip() or '\0' in name:raise ValueError('invalid path')
        files[name]=await agent.session.read_file(agent.path(name))
    result=await asyncio.to_thread(reconcile,plan,files)
    hashes={name:hashlib.sha256(data).hexdigest() for name,data in files.items()}
    for path,prior in evidence.items():
        if hashlib.sha256(await agent.session.read_file(path)).hexdigest()!=prior:
            raise ValueError('clause source changed during ranking')
        hashes[path]=prior
    if result.get('screen')=='offers' and 'confirm' in plan:
        result['reading']='isolated clause check' if 'read_again' in json.loads(raw) else 'caller-supplied comparison'
        if headings:
            result['orientation_by_headings']=headings
            result['reading']='Separate reading with explicit direction from the quoted clause. Verify heading matches.'
    return result,hashes
