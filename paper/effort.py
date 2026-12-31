"""Separate a numerical attempt budget from token cost on one campus project.

Two measurements. Read a kit generation report and the matching final message
from each run. Or recompute the internal search over twenty seeds with the
source parser fixed, calling no model or evaluator. Only aggregates are saved.
"""
import argparse
import csv
import json
from pathlib import Path
import re

SITE = 'data-center-site-model'
ADDED = (16, 8, 24, 64, 12, 28, 20)
INITIAL = (4, 32, 256, 3000, 12000)
LEVELS = sorted(ADDED + INITIAL)


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write(path, data):
    with path.open('w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]), lineterminator='\n')
        w.writeheader()
        w.writerows(data)


def studied(dirs, paired):
    assert len(dirs) == len(LEVELS)
    rest = [r for r in rows(paired) if r['actor'] == 'M' and r['method'] == 'full' and r['task'] != SITE]
    assert len({r['task'] for r in rest}) == len(rest) == 28
    other = sum(float(r['grade_M']) for r in rest)
    charge = sum(int(r['reported_tokens']) for r in rest)
    seconds = sum(int(r['agent_seconds']) for r in rest)
    for n, folder in zip(LEVELS, dirs, strict=True):
        report = json.loads((folder / 'results.json').read_text(encoding='utf-8-sig'))
        r, = (x for x in report['tasks'] if x['id'] == SITE)
        assert r['measured'] and r['status'] == 'ok' and 0 <= r['score'] <= 1
        assert report['model'].split('/')[-1] == 'ministral-8b'
        # Read only our own agent's final message, recording counts.
        message = (folder / 'artifacts' / SITE / 'final_message.md').read_text(encoding='utf-8')
        match = re.search(r'Sampled (\d+) strip layouts, retained (\d+) geometric candidates', message)
        if not match:
            raise RuntimeError(f'No attempt count at limit {n}. Inspect the run before analysis.')
        attempts, retained = map(int, match.groups())
        assert attempts == n and 0 < retained <= n
        t = r['tokens']
        tok = t['input'] + t['output']
        yield dict(attempts=n, added=int(n in ADDED), retained=retained,
                   internal_clean=int('Screening flags: none in implemented checks.' in message),
                   site_score=r['score'], agent_seconds=r['seconds'], input_tokens=t['input'],
                   cached_input=t.get('cache') or 0, output_tokens=t['output'], reported_tokens=tok,
                   standardized_mean=round((other + r['score']) / 29, 9),
                   standardized_tokens=charge + tok, standardized_seconds=seconds + r['seconds'])


def sensitivity(root):
    from campus import design
    from engineering import verify_exchange
    data = json.loads(next(root.rglob('agent_view.json')).read_text(encoding='utf-8'))
    # Identical generator and seed at each effort, no optional actor suggestion.
    for seed in range(710, 730):
        prev = 0
        for n in LEVELS:
            if n > 64:
                break
            try:
                raw, log = design(data, n, seed)
                verify_exchange(raw, data)
                status = 'flagged' if log['flags'] else 'clean'
                attempts, count = log['attempts'], log['candidates']
            except ValueError as exc:
                if 'no layout found in parametric family' not in str(exc):
                    raise
                attempts, count, status = n, 0, 'no_layout'
            assert attempts == n and prev <= count <= n
            prev = count
            yield dict(seed=seed, attempts=n, retained=count, status=status)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--runs', nargs=len(LEVELS), type=Path, help='Run directories in order of increasing attempts')
    mode.add_argument('--site', type=Path, help='Root of authorized site records')
    parser.add_argument('--paired', type=Path, default=Path(__file__).parent / 'tables' / 'runs.csv')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    values = list(sensitivity(args.site) if args.site else studied(args.runs, args.paired))
    write(args.out, values)
    print(len(values), 'observations')
