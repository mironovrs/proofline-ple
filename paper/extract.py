"""Convert locally authorized kit reports to the paired table format.

Use only results.json, your own emitted packages and your own agent logs.
The task list and grading types come from the public experiment roster. Any
missing outcome leads to an error. Artifact-only scoring has no generation cost.
"""
from pathlib import Path
import argparse
import csv
import json
import re

import screen


def roster():
    path=Path(__file__).resolve().parent/'tables'/'runs.csv'
    with path.open(encoding='utf-8-sig',newline='') as f:
        rows={r['task']:(r['grading'],r['shareable']) for r in csv.DictReader(f)}
    if len(rows)!=29:raise ValueError('need the 29-task roster')
    return rows


def gather(dirs):
    results={}
    for path in dirs:
        data=json.loads((path/'results.json').read_text(encoding='utf-8-sig'))
        for item in data['tasks']:
            t=item['id']
            if t in results or not item['measured'] or not 0<=item['score']<=1:
                raise ValueError(f'check repeated, missing or invalid outcome for {t}')
            results[t]=item
    return results


def availability(reviews,spec):
    """Keep only IDs and output-status labels from kit artifact checks."""
    found={}
    for path in reviews:
        rows={}
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            match=re.match(r'^\s*(ok|empty|missing)\s+(\S+)(?:\s|$)',line)
            if not match:continue
            status,task=match.groups()
            if task not in spec:continue
            if task in rows:raise ValueError(f'duplicate artifact row for {task}')
            rows[task]=status
        if set(rows)!=set(spec):raise ValueError('need a kit artifact review of the entire roster for each batch')
        for task,status in rows.items():
            if status=='missing':continue
            if task in found:raise ValueError(f'multiple exports for {task}')
            found[task]=status
    if set(found)!=set(spec):raise ValueError('no export status for at least one task')
    return found


def paired(actor,method,runs,other,tasks,reviews):
    spec=roster()
    files=availability(reviews,spec)
    agent=gather(runs)
    second=gather(other)
    if set(agent)!=set(spec):raise ValueError('need every dev outcome, exactly once')
    require={k for k,(g,_) in spec.items() if g!='checks'}
    if set(second)!=require:raise ValueError('need one replay per mixed or rubric task')
    audit={}
    for path in runs:audit.update(screen.measure(path,tasks))
    for k,(g,shared) in spec.items():
        r=agent[k]
        own=r['score']
        other_score=second[k]['score'] if k in require else own
        if k in require:
            empty=second[k]['status'].startswith('artifacts empty:')
            if empty!=(files[k]=='empty') or (empty and other_score!=0):
                raise ValueError(f'inconsistent empty status for {k}')
            if not empty and second[k]['status']!='ok':
                raise ValueError(f'check replay status for {k}')
        m,q=(own,other_score) if actor=='M' else (other_score,own)
        t=r['tokens'] or {}
        v=audit[k]
        trace=v['trace']
        total=int(t.get('input') or 0)+int(t.get('output') or 0)
        yield dict(task=k,grading=g,shareable=shared,actor=actor,method=method,grade_M=m,grade_Q=q,
                   status=r['status'],agent_seconds=r['seconds'],input_tokens=int(t.get('input') or 0),
                   cached_input=int(t.get('cache') or 0),output_tokens=int(t.get('output') or 0),
                   reported_tokens=total,kit_export=files[k],screen=v['structure'],direct_reads=trace.get('read_events',0),
                   direct_writes=trace.get('write_events',0),postwrite_reads=trace.get('postwrite_reads',0),
                   distinct_readback_paths=trace.get('readback_paths',0))


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--actor',choices='MQ',required=True)
    ap.add_argument('--method',choices=['general','full'],required=True)
    ap.add_argument('--runs',nargs='+',type=Path,required=True)
    ap.add_argument('--other',nargs='+',type=Path,required=True)
    ap.add_argument('--reviews',nargs='+',type=Path,required=True,
                    help='standard output of kit artifact review for each batch')
    ap.add_argument('--tasks',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True)
    args=ap.parse_args()
    rows=list(paired(args.actor,args.method,args.runs,args.other,args.tasks,args.reviews))
    with args.out.open('x',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
