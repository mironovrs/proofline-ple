"""Trace reported deck zone envelopes to particular load cases and plan cells."""
from collections import defaultdict
import math


def rows_for(grid):
    groups=defaultdict(list)
    for y,row in enumerate(grid):
        for x,index in enumerate(row):
            if index>=0:groups[int(index)].append((y,x))
    return groups


def point(values,region):
    pairs=[(float(values[y][x]),(y,x)) for y,x in region]
    if not pairs or any(not math.isfinite(q) for q,_ in pairs):raise ValueError('empty or invalid envelope')
    return max(pairs,key=lambda q:q[0])


def zones(p,grid,lateral,ids):
    """Measure live deflection and end bearing independently of the three strength columns."""
    groups=rows_for(grid)
    if set(groups)!=set(ids) or len(set(ids.values()))!=len(ids):raise ValueError('zone lookup')
    # Rectangle order is a drawing choice. Tabulate by the stable zone identity.
    for i,tag in sorted(ids.items(),key=lambda z:z[1]):
        spec=p.choices[i]
        area=groups[i]
        grav=[]
        shears=[]
        for j,case in enumerate(p.livecases,1):
            live,where=point(case,area)
            grav.append((live+p.dead+spec.weight,where,f'S{j:02d}'))
        gravity,cell,gcase=max(grav,key=lambda q:q[0])
        for record in lateral:
            force,at=point(record['q'],area)
            shears.append((force,at,record['case']))
        flow,pos,scase=max(shears,key=lambda q:q[0])
        up,loc=point(p.vacuum,area)
        up-=.9*(p.roof+spec.weight)
        effects=[('gravity',gcase,cell,gravity,spec.strength,'psf'),
                 ('shear',scase,pos,flow,spec.shear,'plf'),
                 ('uplift','S09',loc,up,spec.pressure,'psf'),
                 ('end bearing',gcase,cell,.5*gravity*p.dx,spec.bearing,'plf'),
                 ('variable-load displacement',gcase,cell,(gravity-spec.weight-p.dead)*spec.flex,
                     p.dx*12/p.deflection,'in')]
        if any(not (0<q[4]<math.inf and math.isfinite(q[3])) for q in effects):
            raise ValueError('invalid demand or capacity')
        ratio=lambda q:q[3]/q[4]
        key=max(effects[:3],key=ratio)
        row=(key[1],flow,spec.shear,gravity,spec.strength,up,spec.pressure)
        yield tag,row,effects


def report(p,grid,lateral,ids):
    lines=['## Location of the limiting cells','',
        'Each row identifies one cell attaining a zone maximum. Grid coordinates in ft name its lower left corner. '
        'The schedule names the largest ratio among shear, bending and uplift. Bearing and displacement are shown separately. '
        'Repeated lateral peaks retain the first scenario in schedule order.','',
        '| Zone | Mechanism | Scenario | x, y (ft) | Demand | Capacity | Unit | Ratio |',
        '|---|---|---|---|---:|---:|---|---:|']
    for tag,_,checks in zones(p,grid,lateral,ids):
        for name,case,(y,x),d,c,unit in checks:
            lines.append(f'| {tag} | {name} | {case} | {x*p.dx:g}, {y*p.module:g} | '
                         f'{d:.4f} | {c:.4f} | {unit} | {d/c:.4f} |')
    return '\n'.join(lines)


def match(rows,wanted,name):
    used=set()
    for line in rows:
        key=line[0]
        if key in used or key not in wanted or len(line)!=1+len(wanted[key]):
            raise ValueError('entry count '+name)
        used.add(key)
        for a,b in zip(line[1:],wanted[key]):
            if isinstance(b,str):
                if a!=b:raise ValueError('unexpected label '+name+' '+str(key))
            elif (isinstance(a,(str,bool)) or a is None or not math.isclose(a,b,abs_tol=1.e-5,rel_tol=1.e-9)):
                raise ValueError('numerical discrepancy '+name+' '+str(key))
    if used!=set(wanted):raise ValueError('missing rows '+name)


def verify(p,book,grid,cases,names,keys,note):
    expected={tag:row for tag,row,_ in zones(p,grid,cases,names)}
    match(book['CalcSummary'][1:],expected,'zone summary')
    match(book['DesignBasis'][1:],{k:(v,) for k,v in keys.items()},'basis')
    for r in book['Drifts'][1:]:
        peak,width,start,end=p.drifts[tuple(r[:2])]
        if (len(r)!=5 or not math.isclose(abs(end-start),width,abs_tol=1e-6)
            or any(not math.isclose(x,y,abs_tol=1e-5) for x,y in zip(r[2:],(peak,start,end)))):
            raise ValueError('drift band location')
    pairs=[tuple(r[:2]) for r in book['Drifts'][1:]]
    if not pairs or len(pairs)!=len(set(pairs)) or set(pairs)!=set(getattr(p,'requested_drifts',pairs)):
        raise ValueError('drift keys')
    if report(p,grid,cases,names) not in note:raise ValueError('stale critical cell table')
    return sum(len(checks) for _,_,checks in zones(p,grid,cases,names))
