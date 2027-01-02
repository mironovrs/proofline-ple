"""Audit the recorded data without a finite-element package or numerical libraries.

The generator uses SVD. This script uses row orthogonalization and formulas
for symmetric two- and three-dimensional matrices. Run with Python 3.11+.
"""

from collections import Counter
import csv
from itertools import combinations
import json
from math import acos, cos, fsum, hypot, pi, sqrt
from pathlib import Path
from statistics import median
import sys


NODES = 'ABCDEFG'
PAIR = tuple(''.join(j) for j in combinations(NODES, 2))
THREE = tuple(''.join(j) for j in combinations(NODES, 3))
GROUPS = {'lower': 360, 'upper': 240}
PRECISIONS = (0.001, 0.01, 0.1)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def table(folder, name):
    with (folder / (name + '.csv')).open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def keyed(rows):
    by_id = {(r['group'], int(r['case'])): r for r in rows}
    keys = {(g, i) for g, n in GROUPS.items() for i in range(n)}
    require(len(by_id) == len(rows) and set(by_id) == keys, 'missing or duplicated model')
    return by_id


def strip(row):
    pos = [float(row['x_'+n]) for n in NODES]
    require(all(a < b for a,b in zip(pos, pos[1:])), 'unordered edge')
    return [[float(row[f'u{k}_'+n]) for n in NODES] for k in range(1,5)]


def dot(a,b):
    return fsum(x*y for x,y in zip(a,b,strict=True))


def project(u):
    """I minus the row-space projector, after two orthogonalization passes."""
    rows = []
    for row in [[1.0]*7, *u]:
        scale = hypot(*row)
        if scale == 0:
            continue
        v = [x/scale for x in row]
        for _ in range(2):
            for e in rows:
                t = dot(v,e)
                v = [a-t*b for a,b in zip(v,e,strict=True)]
        length = hypot(*v)
        if length > 1e-10:
            rows.append([x/length for x in v])
    p = [[float(i==j) - fsum(r[i]*r[j] for r in rows)
          for j in range(7)] for i in range(7)]
    require(max(abs(dot(x,r)) for x in p for r in rows) < 1e-11, 'projection')
    return len(rows), p


def small_two(a,b,c):
    """Smaller eigenvalue of [[a,b],[b,c]]."""
    return (a+c-hypot(a-c,2*b))/2


def small_three(a,b,c,d,e,f):
    """Smallest eigenvalue of [[a,b,c],[b,d,e],[c,e,f]]."""
    avg = (a+d+f)/3
    a,d,f = a-avg,d-avg,f-avg
    t = sqrt((a*a+d*d+f*f+2*(b*b+c*c+e*e))/6)
    if t < 1e-14:
        return avg
    det = a*d*f+2*b*c*e-f*b*b-d*c*c-a*e*e
    angle = acos(min(1., max(-1., det/(2*t**3))))/3
    return avg + 2*t*cos(angle+2*pi/3)


def gains(p, names=PAIR):
    """Evaluate every square restriction of the implicit null basis."""
    vals = {}
    for pair in names:
        j = [NODES.index(n) for n in pair]
        a = [p[x][y] for k,x in enumerate(j) for y in j[k:]]
        val = small_two(*a) if len(pair)==2 else small_three(*a)
        require(-1e-11 < val <= 1+1e-11, 'not a projection')
        vals[pair] = sqrt(max(0., val))
    return vals


def work_check(folder):
    observed = table(folder, 'work')
    keys = {(int(r['case']),r['load']) for r in observed}
    expected = {'intact':(1,1,1), 'one_node':(0,0,0),
                'opposed':(1,0,0), 'orthogonal':(1,1,0)}
    require(len(keys) == len(observed) == 1440 and
            keys == {(i,n) for i in range(360) for n in expected}, 'fault panel')
    for r in observed:
        flags = tuple(int(r[q]) for q in ('resultant','work','nodal'))
        require(flags == expected[r['load']], 'unexpected pass or rejection')
    intact = [r for r in observed if r['load']=='intact']
    return {'models':len(intact),
            'components':sum(int(r['dofs'])*int(r['cases']) for r in intact),
            'max_clean':max(float(r['imbalance']) for r in intact),
            'bad':len(observed)-len(intact),
            'pass_balance':sum(int(r['resultant']) for r in observed if r['load']!='intact'),
            'pass_both':sum(int(r['resultant'])*int(r['work']) for r in observed if r['load']!='intact'),
            'pass_local':sum(int(r['nodal']) for r in observed if r['load']!='intact')}


def stats(v):
    if not v:
        return {'n':0}
    return {'n':len(v), 'min':min(v), 'median':median(v), 'max':max(v)}


def summarize(folder):
    raw = keyed(table(folder, 'strips'))
    observed = keyed(table(folder, 'pairs'))
    lookup = {}
    out = {'global':work_check(folder)}
    differences, noise, residuals = [], [], []
    triple_min = []
    for key, row in observed.items():
        rank, p = project(strip(raw[key]))
        require(rank == int(row['rank']) == 5, 'four distinct fields plus resultant required')
        vals = gains(p)
        lookup[key] = vals
        require(max(vals.values()) >= 1/sqrt(21)-1e-12, 'volume bound')
        require(row['ends_points']=='AG', 'endpoints')
        for label in ('ends', 'chosen'):
            name = row[label+'_points']
            measured = float(row[label+'_read'])
            recorded = float(row[label+'_bound'])
            best = vals['AG'] if label=='ends' else max(vals.values())
            require(abs(vals[name]-best) < 1e-8, 'selection')
            differences.append(abs(best-recorded))
            noise.append(float(row[label+'_clean']))
            residuals.append(abs(measured-recorded))
            require(abs(residuals[-1]-float(row[label+'_error'])) < 1e-14, 'readback')
            require([row[label+'_'+c] for c in ('statics','work','full_nodal')]
                    == ['1','1','0'], 'force check')
        if key[0]=='upper':
            u = strip(raw[key])
            rank3, p3 = project(u[:3] + [u[0]])
            require(rank3 == int(row['repeated_rank']) == 4 and float(row['pair'])==0, 'repeat')
            triples = gains(p3, THREE)
            t = max(triples.values())
            require(abs(t-triples[row['three']]) < 1e-8, 'triple selection')
            differences.append(abs(t-float(row['triple'])))
            triple_min.append(t)
    require(max(differences + noise + residuals) < 1e-8, 'tolerance exceeded')
    out['max_discrepancy'] = max(differences)
    out['max_clean_pair'] = max(noise)
    out['max_read_error'] = max(residuals)
    out['repeat_three'] = stats(triple_min)
    fixed = max(PAIR, key=lambda a:median(v[a] for (g,i),v in lookup.items() if g=='lower'))
    out['fixed_pair'] = fixed
    for group,n in GROUPS.items():
        batch = [lookup[group,i] for i in range(n)]
        where = [max(v,key=v.get) for v in batch]
        e = [r['AG'] for r in batch]
        y = [max(r.values()) for r in batch]
        delta = [b-a for a,b in zip(e,y)]
        report = dict(ends=stats(e),chosen=stats(y),fixed=stats([r[fixed] for r in batch]),
                      difference=stats(delta), improved=sum(d>1e-10 for d in delta),
                      tied=sum(abs(d)<=1e-10 for d in delta), frequency=dict(sorted(Counter(where).items())))
        if group=='upper':
            report['rounding'] = {}
            for step in PRECISIONS:
                visible = []
                for i, exact in enumerate(batch):
                    u = strip(raw[group,i])
                    rank, p = project([[round(x*12/step) for x in r] for r in u])
                    if rank != 5:
                        continue
                    v = gains(p)
                    visible.append(exact[max(v,key=v.get)])
                report['rounding'][str(step)] = dict(stats(visible), skipped=n-len(visible))
        out[group] = report
    return out, lookup


if __name__ == '__main__':
    root = Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent
    print(json.dumps(summarize(root)[0], indent=2, allow_nan=False))
