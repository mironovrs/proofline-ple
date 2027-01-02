"""What reached a ZIP with domain dispatch bypassed?

This independent screen checks the same filenames and basic readability as
the first study. The scored denominator includes even an empty delivery.
This is not a test of engineering correctness. Never execute an output.
"""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import kit_delta as grades
from read_outputs import audit


def group(folders,actor,method):
    controls=grades.collect([p/'results.json' for p in folders],actor,actor,grades.NINE)
    rows=[]
    for root in folders:
        root=root.resolve()
        metadata=json.loads((root/'results.json').read_bytes())
        exported=(root/'artifacts').is_dir()
        for row in metadata['tasks']:
            if not row['measured']:continue
            k=row['id']
            if k not in grades.NINE or k not in controls:raise ValueError('roster mismatch')
            if exported:
                path=root/'artifacts'/k/'files'
                source='export'
                if not path.parent.is_dir():raise ValueError('incomplete export')
            else:
                # One interrupted batch completed a trial before the run folder
                # was packed. Its official per-trial delivery was already intact.
                cap=root/row['trial']/'deliverables'
                if root not in cap.resolve().parents:raise ValueError('outside batch')
                info=json.loads((cap/'capture.json').read_bytes())
                if info.get('error') or not isinstance(info.get('files'),dict):
                    raise ValueError('missing delivery record')
                path=cap/'files'
                source='capture'
            if root not in path.resolve().parents or path.is_symlink():raise ValueError('outside run')
            # Every one of these nine tasks has a named ZIP.
            count,_=audit(path,None,k)
            rows.append(dict(task=k,actor=actor,method=method,source=source,**count))
    if len(rows)!=9 or {r['task'] for r in rows}!=grades.NINE:raise ValueError('incomplete group')
    return sorted(rows,key=lambda r:r['task'])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    for actor in grades.MODELS:
        for method in ('earlier','candidate'):
            parser.add_argument('--'+method+'-'+actor.lower(),type=Path,nargs='+')
    options=parser.parse_args()
    rows=[]
    for actor in grades.MODELS:
        for method in ('earlier','candidate'):
            folders=getattr(options,method+'_'+actor.lower())
            if folders:rows.extend(group(folders,actor,method))
    if not rows:raise ValueError('specify at least one group')
    with options.out.open('w',encoding='utf-8',newline='') as target:
        writer=csv.DictWriter(target,fieldnames=rows[0],lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print(Counter((r['actor'],r['method'],r['screen']) for r in rows))


if __name__=='__main__':main()
