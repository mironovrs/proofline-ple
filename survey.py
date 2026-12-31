"""Independent, fixed-scale registration and conservative wall opening checks (feet)."""
import csv
from itertools import permutations
import re
from types import SimpleNamespace
import numpy as np
from scipy.spatial import cKDTree


def ply(raw):
    end = re.search(rb'\r?\nend_header\r?\n', raw[:8192])
    if not end:
        raise ValueError('incomplete survey header')
    lines = [s for s in raw[:end.start()].decode('ascii').splitlines() if not s.startswith('comment')]
    if (lines[:2] != ['ply', 'format binary_little_endian 1.0']
        or lines[3:] != ['property float ' + k for k in ('x', 'y', 'z', 'intensity')]
        or not re.fullmatch('element vertex [0-9]+', lines[2])):
        raise ValueError('unrecognised vertex layout')
    n = int(lines[2].split()[-1])
    points = np.frombuffer(raw, '<f4', offset=end.end())
    if points.size != 4*n or not np.isfinite(points).all():
        raise ValueError('bad survey body')
    return points.reshape(n, 4).astype(float)


def sphere(x):
    # The local origin limits cancellation for large eastings.
    q = x-x.mean(0)
    ans, _, rank, _ = np.linalg.lstsq(np.c_[2*q, np.ones(len(x))], np.sum(q*q, axis=1), rcond=None)
    if rank != 4:
        raise ValueError('coplanar target')
    center = ans[:3]+x.mean(0)
    d = np.linalg.norm(x-center, axis=1)
    return center, float(d.mean()), float(d.std())


def rigid(x, y):
    u, s, v = np.linalg.svd((x-x.mean(0)).T @ (y-y.mean(0)))
    if s[1] < 1.e-7 * max(s[0], 1):
        raise ValueError('collinear survey control')
    u[:, -1] *= np.sign(np.linalg.det(u @ v))
    rotation = u @ v
    translation = y.mean(0)-x.mean(0) @ rotation
    errors = np.linalg.norm(x @ rotation+translation-y, axis=1)
    return float(np.mean(errors**2)**.5), rotation, translation


def register(tags, targets, radius):
    """Match unlabelled reflectors. No yaw, scale or control sequence assumed."""
    size = len(targets)
    if not 4 <= size <= 6 or not 1 <= len(tags) <= 100000 or not 0 < radius < 10:
        raise ValueError('unsupported control survey')
    # A true target fits in a ball of twice its radius about any of its points.
    tree = cKDTree(tags)
    alive = np.ones(len(tags), dtype=bool)
    fitted = []
    for _ in range(size+16):
        if not alive.any():
            break
        indices = tree.query_ball_point(tags[np.argmax(alive)], 2.4*radius)
        active = tags[indices][alive[indices]]
        alive[indices] = False
        if len(active) >= 16:
            center, rad, scatter = sphere(active)
            if abs(rad-radius) < radius*.08 and scatter < radius*.06:
                fitted.append(center)
    if len(fitted) != size or alive.any():
        raise ValueError('unreliable control identification')
    fits = sorted((rigid(np.array(order), targets)[0], j, np.array(order))
                  for j, order in enumerate(permutations(fitted)))
    rms, _, ordered = fits[0]
    _, r, t = rigid(ordered, targets)
    held = []
    for j in range(size):
        keep = np.arange(size) != j
        _, rr, tt = rigid(ordered[keep], targets[keep])
        held.append(np.linalg.norm(ordered[j] @ rr+tt-targets[j]))
    if fits[1][0] <= max(4*rms, .02) or rms > .03 or max(held) > .10:
        raise ValueError('ambiguous or inconsistent survey control')
    return SimpleNamespace(r=r, t=t, rms=rms, second=fits[1][0], withheld=max(held))


def voids(along, z, top):
    """Look for repeated gaps in horizontal slices, then measure their vertical extent."""
    bands = []
    for level in np.arange(1., top-.5, 1.):
        x = np.sort(along[np.abs(z-level) < .7])
        for i in np.flatnonzero(np.diff(x) > 2.5):
            lo, hi = x[i:i+2]
            hit = next((b for b in bands if abs(lo-b[-1][0]) < .8
                        and abs(hi-b[-1][1]) < .8 and level-b[-1][2] <= 1.5), None)
            if hit is None:
                bands.append([])
                hit = bands[-1]
            hit.append((lo, hi, level))
    result = []
    for band in bands:
        if len(band) < 3:
            continue
        lo, hi, mid = np.median(band, axis=0)
        core = np.sort(z[(along > lo+.45) & (along < hi-.45)])
        if not len(core):
            continue
        below, above = core[core < mid], core[core > mid]
        sill = max(below, default=0.)
        head = min(above, default=top)
        if head-sill >= 2.5:
            result.append((lo, hi, sill, head))
    return sorted(result)


def compare(coords, p):
    x, y, z = coords.T
    results = {}
    extras = []
    for side, normal, along in [('S', y, x), ('N', y-p.depth, x),
                                ('W', x, y), ('E', x-p.width, y)]:
        mask = (np.abs(normal) < .08) & (z > 0) & (z <= p.top+.1)
        gaps = voids(along[mask], z[mask], p.top)
        for log in sorted((v for v in p.logs.values() if v.wall == side), key=lambda v: v.a):
            hits = [g for g in gaps if max(abs(g[0]-log.a), abs(g[1]-log.b)) <= .45 and
                    (g[2] > .75) == log.raised and abs(g[3]-g[2]-log.height) <= 1.1]
            if len(hits) == 1:
                results[log.key] = hits[0]
                gaps.remove(hits[0])
        extras.extend((side, gap) for gap in gaps)
    return results, extras


def inspect(rec, p):
    cloud = ply(rec.raw(r'\.ply$'))
    control = list(csv.DictReader(rec.text('^CP_control').splitlines()))
    targets = np.array([[float(r[k+'_ft']) for k in 'xyz'] for r in control])
    radius = float(re.search(r'([\d.]+)\s*in', control[0]['type'])[1])/24
    threshold = float(re.search(r'intensity\s*>\s*([\d.]+)', control[0]['note'])[1])
    sel = cloud[:, 3] > threshold
    fit = register(cloud[sel, :3], targets, radius)
    fit.gaps, fit.extras = compare(cloud[~sel, :3] @ fit.r+fit.t, p)
    fit.n = len(targets)
    fit.points = len(cloud)
    fit.threshold = threshold
    fit.radius = radius
    return fit


def evidence(p):
    fit = getattr(p, 'survey', None)
    if fit is None:
        return ['Survey unavailable or ambiguous. Hold dimensional release pending survey control.']
    text = [
        f'CDDC-SV §§2–4. Fit {fit.n} reflective spheres to the {fit.points:,} point scan. '
        f'A unit-scale proper rotation fitted to the control CSV gives {fit.rms:.5f} ft RMS centre error. '
        f'The next control assignment gives {fit.second:.3f} ft. Withhold each control once and the largest '
        f'prediction error is {fit.withheld:.5f} ft.',
        '',
        'I searched 1 ft slices near each inside face for repeated voids before matching the erection log. '
        'The table lists the last and first returns around a gap. Sampling widens a void. These are checks on '
        'the logged dimensions, with a 0.45 ft jamb screen and 1.1 ft height screen, not fabrication tolerances. '
        'An absent return can also indicate occlusion. Carry the accepted log dimensions through the analysis.',
        '', '|Mark|Wall|Logged station (ft)|Observed gap (ft)|Observed vertical gap (ft)|',
        '|---|---|---:|---:|---:|']
    for k, v in p.logs.items():
        cell = 'unresolved|hold'
        if k in fit.gaps:
            lo, hi, sill, head = fit.gaps[k]
            cell = f'{lo:.2f}–{hi:.2f}|{sill:.2f}–{head:.2f}'
        text.append(f'|{k}|{v.wall}|{v.a:g}–{v.b:g}|{cell}|')
    if fit.extras or len(fit.gaps) != len(p.logs):
        text += ['', f'**Hold** for survey reconciliation. {len(fit.extras)} additional voids and '
                     f'{len(p.logs)-len(fit.gaps)} unresolved log entries.']
    return text
