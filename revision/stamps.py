"""Read the paired edit experiment without importing either controller."""
import csv
from itertools import product
from statistics import mean

# Whether each byte sequence changed, result of an independent comparison.
EDITS={
    'none':('No edits',0,0,'same'),
    'other_file':('Unrelated note',0,0,'same'),
    'new_reference_edition':('Change source revision',1,0,'same'),
    'new_output_note':('Change output note',0,1,'same'),
    'changed_pair':('Change both values',1,1,'same'),
    'source_load':('Change source load',1,0,'broken'),
    'reported_use':('Change billed energy',0,1,'broken'),
    'canceling_transfer':('Transfer between rows',0,1,'broken'),
    'missing_reference':('Remove source',1,0,'unavailable'),
    'missing_output':('Remove output',0,1,'unavailable')}
TIMES=('during_test','ordinary_finish','review_cap')
ARMS=('initial','candidate')


def read(table):
    with table.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))


def cells(rows):
    expected=set(product(range(12),EDITS,TIMES))
    data={}
    for r in rows:
        key=(int(r['seed']),r['change'],r['phase'])
        if key not in expected or key in data:raise ValueError('extra edit trial')
        if EDITS[key[1]][1:]!=(int(r['source_changed']),int(r['deliverable_changed']),r['numerical_relation']):
            raise ValueError('edit differs from protocol')
        data[key]=(int(r['warned']),int(r['source_reads']),int(r['output_reads']))
        if data[key][0] not in (0,1) or min(data[key][1:])<1:raise ValueError('invalid observation')
    if set(data)!=expected:raise ValueError('incomplete edit study')
    return data


def summarize(path):
    table={k:cells(read(path/('stamp_'+k+'.csv'))) for k in ARMS}
    counts={(c,p,k):sum(table[k][i,c,p][0] for i in range(12))
            for c,p,k in product(EDITS,TIMES,ARMS)}
    stats={}
    for k,data in table.items():
        summary={}
        for key in ('control','same','broken','unavailable','all_edits','all_source','all_output'):
            def keep(c):
                _,s,t,m=EDITS[c]
                if key=='control':return s==t==0
                if key=='all_edits':return s or t
                if key=='all_source':return s
                if key=='all_output':return t
                return (s or t) and m==key
            observed=[r[0] for (_,c,_),r in data.items() if keep(c)]
            summary[key]=sum(observed),len(observed)
        summary['reads']=tuple(mean(d[i] for d in data.values()) for i in (1,2))
        summary['quiet_reads']=tuple(mean(r[i] for (_,c,_),r in data.items() if c=='none') for i in (1,2))
        summary['phases']=[sum(v for (c,phase,arm),v in counts.items()
                               if arm==k and phase==p and any(EDITS[c][1:3])) for p in TIMES]
        if (sum(summary['phases'])!=summary['all_edits'][0] or
            summary['control'][1]!=72 or summary['all_edits'][1]!=288):
            raise ValueError('inconsistent denominators')
        stats[k]=summary
    return counts,stats


if __name__=='__main__':
    from pathlib import Path
    import sys,json
    print(json.dumps(summarize(Path(sys.argv[1]))[1],indent=2))
