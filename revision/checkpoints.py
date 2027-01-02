"""Select force checks from a solved field, then try the least visible edit.

All models are synthetic. Units are feet and kip. The caller supplies the
unmodified membrane module from the competition commit on PYTHONPATH.
"""

import argparse
import csv
from itertools import combinations
from pathlib import Path
import platform

import numpy as np
import scipy

import virtual_work
import work_trial


DESIGNS = (("lower", 6372201, 360), ("upper", 2027010101, 240))
LETTERS = "ABCDEFG"
TOL = 1e-8


def null_space(u):
    conditions = np.vstack([np.ones(7), u.T])
    lengths = np.linalg.norm(conditions, axis=1)
    if not np.all(np.isfinite(lengths)) or np.any(lengths == 0):
        raise ValueError("unusable displacement data")
    conditions /= lengths[:, None]
    _, s, vh = np.linalg.svd(conditions, full_matrices=True)
    rank = int(np.sum(s > 1e-11 * s[0]))
    basis = vh[rank:].T
    return basis, rank, s[rank-1] / s[0]


def worst(z, indices):
    """Minimum observable fraction and an edit achieving it, in 2-norm."""
    restricted = z[list(indices)]
    _, s, vh = np.linalg.svd(restricted, full_matrices=True)
    # A short, wide matrix has extra zero gains absent from the returned s.
    g = 0. if len(indices) < z.shape[1] else float(s[-1])
    q = z @ vh[-1]
    if q[np.argmax(abs(q))] < 0:
        q = -q
    if abs(np.linalg.norm(q) - 1) > 1e-10 or abs(np.linalg.norm(q[list(indices)]) - g) > 1e-10:
        raise ArithmeticError("least gain check")
    return g, q


def choose(z, count):
    """Break exact ties in reading order. Never use observed errors here."""
    scores = [(worst(z, pair)[0], pair) for pair in combinations(range(7), count)]
    return max(scores, key=lambda x: x[0])


def recover_x(m, u, params, node):
    """One horizontal component from incident cells, bars and springs."""
    ex, ey, shear, axial, spring = params
    cells, corners = np.where(m.conn == node)
    total = 0.
    for e, corner in zip(cells, corners, strict=True):
        dof = 2 * m.conn[e]
        fx = virtual_work.local(ex[e], ey[e], shear[m.zone[e]], u[dof], u[dof+1])[3]
        total += tuple(fx)[corner][0]
    target = 2 * node
    for i in np.flatnonzero((m.first == target) | (m.second == target)):
        neighbor = m.second[i] if m.first[i] == target else m.first[i]
        length = np.linalg.norm(m.pts[node] - m.pts[neighbor // 2])
        total += axial[m.group[i]] * (u[target] - u[neighbor]) / length
    for i in np.flatnonzero(m.sd == target):
        total += 12. * spring[i] * u[target]
    return float(total)


def locations(m, group):
    y = 0. if group == "lower" else np.max(m.pts[:, 1])
    edge = np.flatnonzero(m.pts[:, 1] == y)
    edge = edge[np.argsort(m.pts[edge, 0])]
    ids = edge[:7] if group == "lower" else edge[np.rint(np.linspace(0, len(edge)-1, 7)).astype(int)]
    if len(set(ids)) != 7:
        raise ValueError("edge is too short")
    return ids


def encode(indices):
    return "".join(LETTERS[i] for i in indices)


def measure(m, solution, f, params, nodes, basis, indices):
    dofs = 2 * nodes
    predicted, edit = worst(basis, indices)
    rhs = f.copy()
    rhs[dofs, 0] += edit
    tests = work_trial.test(m, solution, f, rhs, params)
    recovered = np.array([recover_x(m, solution.u[:, 0], params, nodes[j]) for j in indices])
    sample = dofs[list(indices)]
    clean = np.linalg.norm(recovered - f[sample, 0])
    edited = np.linalg.norm(recovered - rhs[sample, 0])
    return dict(points=encode(indices), bound=predicted, read=float(edited), clean=float(clean),
                error=float(abs(predicted-edited)), statics=tests['resultant'],
                work=tests['work'], full_nodal=tests['nodal'])


def experiment():
    for group, seed, count in DESIGNS:
        rng = np.random.default_rng(seed)
        for i in range(count):
            m, solution, f, params = work_trial.generate(rng, i)
            nodes = locations(m, group)
            u = solution.u[2 * nodes]
            z, rank, ratio = null_space(u)
            _, chosen = choose(z, 2)
            result = dict(group=group, case=i, elements=len(m.zone), rank=rank, sv_ratio=ratio)
            for label, indices in [('ends', (0, 6)), ('chosen', chosen)]:
                one = measure(m, solution, f, params, nodes, z, indices)
                result.update({label + '_' + k: v for k, v in one.items()})
            if group == "upper":
                duplicate = u.copy()
                duplicate[:, 3] = duplicate[:, 0]
                z3, rank3, _ = null_space(duplicate)
                pair, _ = choose(z3, 2)
                triple, sensors = choose(z3, 3)
                result.update(repeated_rank=rank3, pair=pair, triple=triple, three=encode(sensors))
            else:
                result.update(repeated_rank='', pair='', triple='', three='')
            raw = dict(group=group, case=i)
            for j, letter in enumerate(LETTERS):
                raw['x_' + letter] = float(m.pts[nodes[j], 0])
                for k, d in enumerate(u[j]):
                    raw[f'u{k+1}_{letter}'] = float(d)
            yield result, raw


def save(path, rows):
    with path.open('w', newline='', encoding='utf-8') as fp:
        writer = csv.DictWriter(fp, fieldnames=rows[0], lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def run(directory):
    directory.mkdir(parents=True, exist_ok=True)
    rows, inputs = zip(*experiment(), strict=True)
    save(directory / 'pairs.csv', rows)
    save(directory / 'strips.csv', inputs)
    print("python", platform.python_version(), "numpy", np.__version__, "scipy", scipy.__version__)
    for group, _, n in DESIGNS:
        block = [r for r in rows if r['group'] == group]
        print(group, len(block), 'rank != 5', sum(r['rank'] != 5 for r in block))
        if n != len(block):
            raise ValueError('incomplete observations')
        for s in ('ends', 'chosen'):
            def values(k):
                return np.array([r[s + '_' + k] for r in block])
            print(s, "minimum", values("bound").min(), "median", np.median(values("bound")),
                  "largest discrepancy", values('error').max(), "clean", values("clean").max(),
                  "fails", int(sum((values("error") > TOL) | (values("clean") > TOL))),
                  "global passes", int(sum(values('statics') * values('work'))),
                  "nodal passes", int(sum(values('full_nodal'))))
        print("improved", sum(r['chosen_bound'] > r['ends_bound'] + 1e-10 for r in block))
        if group == 'upper':
            print("duplicate case", max(r['pair'] for r in block), min(r['triple'] for r in block))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    run(parser.parse_args().output)
