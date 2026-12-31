"""Price a thermal constraint on every permutation of the specified cable sets.

The order, electrical duties and all non-bank choices remain subject to the
same portfolio program as in the submitted solution. Only the diagnostic
search in this script filters the menu further. No kit outputs are touched.
"""
import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np

import cables
from installation import permutations
from recordset import LocalRecords


def adversary(kernel, counts, power, room):
    """Minimum kelvin left over all distinct layouts. All slots are fungible.

    Fix a circuit i and a receiving slot j. Other sets of i are neighbors too.
    Vacancies have zero power. When higher power meets a smaller coefficient,
    swapping it with a lower power cannot decrease total heat in j. Sorting
    therefore realizes the maximum at this receiver. There is no need to make
    two different receivers attain their maxima in the same layout.
    """
    k = np.asarray(kernel)
    n = len(k)
    assert k.shape == (n, n) and (k >= 0).all() and np.all(np.diag(k) == 0)
    assert all(c > 0 for c in counts) and sum(counts) <= n
    assert len(power) == len(counts) == len(room)
    assert all(w >= 0 for w in power)
    neighbors = [sorted(np.delete(row, j)) for j, row in enumerate(k)]
    margin = math.inf
    for i in range(len(counts)):
        heat = [0.] * (n - sum(counts))
        for t, (q, w) in enumerate(zip(counts, power)):
            heat.extend([w] * (q - int(t == i)))
        assert len(heat) == n - 1
        heat.sort()
        worst = max(math.fsum(a * b for a, b in zip(row, heat)) for row in neighbors)
        margin = min(margin, room[i] - worst)
    return margin


def layouts(n, counts):
    labels = [-1] * (n - sum(counts))
    for j, q in enumerate(counts):
        labels.extend([j] * q)
    return permutations(labels)


def fixtures(seed=4137, cases=120):
    """No PLE data. Include duplicate powers, repeated sets, vacant and full banks."""
    gen = np.random.default_rng(seed)
    peak, tested = 0., 0
    for t in range(cases):
        n = 3 + t % 5
        points = gen.uniform(0., 1., size=(n, 2))
        d = np.linalg.norm(points[:, None] - points[None, :], axis=2)
        kernel = np.exp(-3. * d)
        if t % 4 == 1:
            kernel = np.round(kernel, 1)
        np.fill_diagonal(kernel, 0)
        total = n - t % 3
        lines = int(gen.integers(1, total + 1))
        counts = [int(x) + 1 for x in gen.multinomial(total - lines, [1. / lines] * lines)]
        powers = list(map(float, gen.integers(1, 21, size=lines)))
        rooms = list(map(float, gen.uniform(1, 30, size=lines)))
        best = math.inf
        for perm in layouts(n, counts):
            tested += 1
            q = np.array([powers[i] if i >= 0 else 0. for i in perm])
            r = kernel @ q
            best = min(best, *(rooms[i] - r[j] for j, i in enumerate(perm) if i >= 0))
        got = adversary(kernel, counts, powers, rooms)
        peak = max(peak, abs(got - best))
        assert abs(got - best) <= 1.e-10
    return dict(seed=seed, cases=cases, placements=tested, max_error_K=peak)


def direct(p, b, orders):
    """Independent finite enumeration also tracks the range of grounding choices."""
    lengths = [x.sets for x in orders]
    loads, room = [], []
    for o in orders:
        c, w = o.line, o.phase
        r = (p.air + (p.rhoi * math.log(w.od * 1000 / math.sqrt(w.area)) +
             p.rhop * math.log(b.outside / b.inside) + p.rho * math.log(b.db / b.outside) +
             p.enc * math.log(4 * b.L / b.db)) / math.tau)
        loads.append(p.lf * c.ccc * w.hot * (c.actual / o.sets) ** 2)
        room.append(90. - c.ambient - r * c.ccc * w.hot * (c.current / o.sets) ** 2)
    certificate = adversary(b.influence, lengths, loads, room)
    lo, seen = math.inf, 0
    required = []
    for perm in layouts(len(b.slots), lengths):
        seen += 1
        other = np.zeros(len(lengths))
        for j, i in enumerate(perm):
            if i < 0:
                continue
            x, y = b.xy[j]
            contributions = []
            for k, t in enumerate(perm):
                if k == j or t < 0:
                    continue
                u, v = b.xy[k]
                gain = p.rho / math.tau * math.log(math.hypot(u-x, v+y) / math.hypot(u-x, v-y))
                contributions.append(loads[t] * gain)
            other[i] = max(other[i], math.fsum(contributions))
        residual = min(a - b_ for a, b_ in zip(room, other))
        lo = min(lo, residual)
        if certificate >= -1.e-7:
            # A larger phase than the minimum thermal size can change the
            # ground-size rule. Test nominal ambient for every layout.
            assert residual >= -1.e-7
            areas = []
            for o, rise in zip(orders, other):
                c, w = o.line, o.phase
                base = cables.sizes(p, c, w.metal, o.sets, rise=rise)
                assert w in base
                g = cables.egc(p, c, w, base[0])
                areas.append(math.inf if g is None else g.area)
            required.append(tuple(areas))
    ways = math.factorial(len(b.slots)) // math.factorial(len(b.slots) - sum(lengths))
    for n in lengths:
        ways //= math.factorial(n)
    assert seen == ways and abs(lo - certificate) <= 1.e-8
    return dict(margin=certificate, required=required, count=seen, error=abs(lo - certificate))


def order_key(col):
    return tuple((o.line.id, o.phase, o.sets) for o in col)


def mark(stats, col):
    ground = [o.ground.area for o in col]
    records = stats['required']
    larger = sum(any(a > b for a, b in zip(row, ground)) for row in records)
    changed = sum(any(a != b for a, b in zip(row, ground)) for row in records)
    return stats['margin'], larger, changed


def portfolio(p, choices):
    if any(not x for x in choices.values()):
        return None
    results = []
    for n, tray in cables.width_groups(p):
        for d in (0, p.discount):
            solution = cables.master(p, {**choices, **tray}, n, d)
            if solution:
                assert solution.status == 0
                results.append(solution)
    if not results:
        return None
    best = min(results, key=lambda x: x.cost)
    gap = abs(best.cost - min(x.bound for x in results)) / best.cost
    assert gap < 1.e-7
    return best, gap


def run(source, heat_path=None):
    p = cables.read(source)
    base = cables.solve(p)
    choices = cables.groups(p)
    banks = [name for name in p.banks if name in choices]
    audits = {}
    diagnostics = {}
    for key in banks:
        group = {}
        for col in choices[key]:
            k = order_key(col)
            if k not in group:
                group[k] = direct(p, p.banks[key], col)
        audits[key] = group
    all_orders = [x for g in audits.values() for x in g.values()]
    diagnostics.update(banks=len(banks), column_count=sum(len(choices[b]) for b in banks),
                       bank_orders=len(all_orders), placements=sum(x['count'] for x in all_orders),
                       max_error_K=max(x['error'] for x in all_orders))
    if heat_path is not None:
        with heat_path.open(encoding='utf-8-sig', newline='') as f:
            path = list(csv.DictReader(f))
        assert len(path) == 10
        errors = []
        for r in path:
            sol = cables.solve(p, neighbor_factor=1. + float(r['required_pct']) / 100.)
            assert abs(100. * sol.cost / base.cost - float(r['cost_index'])) < 1.e-6
            margins = []
            for key in banks:
                target = [sol.plan[x.line.id] for x in choices[key][0]]
                stats = audits[key][order_key(target)]
                margins.append(stats['margin'])
            errors.append(abs(min(margins) - float(r['all_worst_K'])))
        assert max(errors) < 1.e-7
        diagnostics.update(heat_path=len(path), max_table_error_K=max(errors))
    trials = [('issued', None)] + [(kind, degree) for degree in (0, 1, 2, 5)
                                  for kind in ('thermal', 'no_larger', 'exact')]
    rows = []
    for kind, degree in trials:
        constrained = choices.copy()
        for key in banks:
            valid = []
            for col in choices[key]:
                margin, larger, changed = mark(audits[key][order_key(col)], col)
                if kind != 'issued':
                    if margin < degree - 1.e-7:
                        continue
                    if kind == 'no_larger' and larger:
                        continue
                    if kind == 'exact' and changed:
                        continue
                valid.append(col)
            constrained[key] = valid
        result = portfolio(p, constrained)
        row = dict(condition=kind, requested_K=degree, empty_menus=sum(not x for x in constrained.values()),
                   found=int(result is not None), cost_index=None, gap=None, worst_K=None,
                   resized=None, ground_changes=None, larger_required=None, combinations=None)
        if result:
            solution, gap = result
            if kind == 'issued':
                assert abs(solution.cost - base.cost) < 1.e-4
            margins, totals, same, enough = [], [], [], []
            for key in banks:
                target = [solution.plan[x.line.id] for x in choices[key][0]]
                stats = audits[key][order_key(target)]
                m, larger, changed = mark(stats, target)
                if degree is not None:
                    assert m >= degree - 1.e-7
                    assert len(stats['required']) == stats['count']
                margins.append(m)
                totals.append(stats['count'])
                same.append(stats['count'] - changed)
                enough.append(stats['count'] - larger)
            row.update(cost_index=round(100 * solution.cost / base.cost, 7), gap=round(gap, 10),
                       worst_K=round(min(margins), 7), combinations=math.prod(totals),
                       resized=sum((o.phase, o.sets) != (base.plan[k].phase, base.plan[k].sets)
                                   for k, o in solution.plan.items()))
            if degree is not None:
                row.update(ground_changes=math.prod(totals) - math.prod(same),
                           larger_required=math.prod(totals) - math.prod(enough))
        rows.append(row)
    return diagnostics, rows


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('inputs', nargs='?', type=Path)
    args.add_argument('--out', type=Path)
    args.add_argument('--audit', type=Path)
    args.add_argument('--path', type=Path, help='Optional installation census for cross-checking.')
    opt = args.parse_args()
    audit = dict(synthetic=fixtures())
    if opt.inputs:
        assert opt.out and opt.audit
        audit['cable'], observations = run(LocalRecords.from_disk(opt.inputs), opt.path)
        with opt.out.open('w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=list(observations[0]), lineterminator='\n')
            writer.writeheader()
            writer.writerows(observations)
        opt.audit.write_text(json.dumps(audit, indent=2) + '\n', encoding='utf-8')
    print(audit)
