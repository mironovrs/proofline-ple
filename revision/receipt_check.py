"""Can a summary agree with its own seven rows and still be wrong?

Exploratory analysis of the invented commissions only. The internal screen
knows the displayed fields and required precision. It has no reference values.
The external comparison then uses the existing independent exercise results.
"""
import argparse
import csv
from collections import Counter
from decimal import Decimal, InvalidOperation
from fractions import Fraction as F
import io
import json
from pathlib import Path
import zipfile

from commissions import TASKS,commission
from commissions_check import checked_json,close,expected
from controller_report import audit


TOLERANCE=F(1,1000)
COLUMNS=('actor','controller','family','format')
FORMS={'earlier':'r','candidate':'p'}
FIELDS=('values','summary_total','row','min_radius_in_tolerances','consistent')


def require(value,why):
    if not value:raise ValueError(why)


def radius(values,ranks,chosen,total,shared):
    """Minimum common radius in the printed units. Ties are allowed."""
    n=len(values)
    require(n==len(ranks) and 0<=chosen<n,'shape or rank')
    require(not shared or values==ranks,'different readings for a shared field')
    gap=max(ranks)-ranks[chosen]
    observed=sum(values)
    lift=gap if shared else 0
    cut=sum(max(0,z-ranks[chosen]) for z in ranks) if shared else 0
    return max(gap/2,(observed+lift-total)/(n+1),(total-observed+cut)/(n+1))


def feasible(values,ranks,chosen,total,shared,eps):
    """Independent interval check using the largest admissible winning value."""
    require(eps>=0,'negative tolerance')
    if not shared:
        ceiling=ranks[chosen]+eps
        return (all(z-eps<=ceiling for z in ranks) and
                sum(z-eps for z in values)<=total+eps and
                sum(z+eps for z in values)>=total-eps)
    others=[x for i,x in enumerate(values) if i!=chosen]
    ceiling=min(values[chosen]+eps,total+eps-sum(x-eps for x in others))
    if any(x-eps>ceiling for x in values):return False
    return ceiling+sum(min(z+eps,ceiling) for z in others)>=total-eps


def number(raw):
    if isinstance(raw,bool) or len(str(raw))>100:raise ValueError('invalid decimal')
    d=Decimal(str(raw))
    if not d.is_finite() or abs(d.as_tuple().exponent)>250:raise ValueError('not finite')
    return str(d)


def parse(job,record):
    rows=json.loads(record['values'],object_pairs_hook=checked_json)
    require(isinstance(rows,dict) and len(rows)==7,'need seven readings')
    ids=sorted(rows)
    require(all(isinstance(row,dict) and job.total in row and job.binding in row for row in rows.values()),
            'column names')
    x=[F(number(rows[k][job.total])) for k in ids]
    y=[F(number(rows[k][job.binding])) for k in ids]
    g=ids.index(record['row'])
    s=F(number(record['summary_total']))
    shared=job.total==job.binding
    r=radius(x,y,g,s,shared)
    require(feasible(x,y,g,s,shared,r),'infeasible minimum')
    if r:require(not feasible(x,y,g,s,shared,r*F(999999,1000000)),'minimum is too high')
    require(feasible(x,y,g,s,shared,TOLERANCE)==(r<=TOLERANCE),'independent check disagrees')
    return dict(min_radius_in_tolerances=format(float(r/TOLERANCE),'.10g'),
                consistent=str(int(r<=TOLERANCE)))


def extract(job,obs,payload):
    # The outer archive reader already checked CRC, exact contents, keys and IDs.
    blank={k:'' for k in FIELDS}
    if not obs['ids']:return dict(status='table',**blank)
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        records=list(csv.DictReader(io.StringIO(z.read(job.detail).decode('utf-8-sig'),newline=''),strict=True))
        raw=z.read(job.receipt)
    try:
        table={r['equipment_id']:{k:number(v) for k,v in r.items() if k!='equipment_id'} for r in records}
    except (InvalidOperation,ValueError,TypeError):
        return dict(status='numeric',**blank)
    try:
        reported=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=checked_json,
                            parse_int=Decimal,parse_float=Decimal)
        if (type(reported)!=dict or set(reported)!={'governing','total'} or
                type(reported['total'])!=Decimal or reported['governing'] not in table):
            raise ValueError('summary')
        data=dict(values=json.dumps(table,sort_keys=True,separators=(',',':')),
                  summary_total=number(reported['total']),row=reported['governing'])
    except (ValueError,TypeError,InvalidOperation,UnicodeError,RecursionError):
        return dict(status='summary',**blank)
    return dict(status='ready',**data,**parse(job,data))


def roster():
    return {(name,str(v)):commission(i,v) for i,(_,name,*_) in enumerate(TASKS) for v in (0,1)}


def collect(folder):
    output=[]
    for actor in 'M':
        for controller,stamp in FORMS.items():
            root=Path(folder)/(stamp+actor)
            obs=audit(root,actor,True)
            for (name,version),job in sorted(roster().items()):
                path=root/'delivered'/(job.name+'.zip')
                data=extract(job,obs[name,int(version)],path.read_bytes() if path.exists() else None)
                output.append(dict(actor=actor,controller=controller,family=name,format=version,**data))
    return output


def key(r):
    return tuple(r[c] for c in COLUMNS)


def inspect(samples,values):
    known=roster()
    keys={(a,b,c,d) for a in 'M' for b in FORMS for c,d in known}
    base={key(r):r for r in samples}
    checks={key(r):r for r in values}
    require(len(keys)==len(values)==len(samples)==32 and set(checks)==set(base)==keys,'paired roster')
    result=Counter()
    for k,item in checks.items():
        trial=base[k]
        outcome=item['status']
        if outcome!='ready':
            require(outcome in ('table','summary','numeric') and all(not item[n] for n in FIELDS),
                    'invalid unavailable record')
            require((trial['ids']=='0')==(outcome=='table') and trial['pass']=='0',
                    'invalid exclusion')
            result[outcome]+=1
            continue
        require(trial['ids']=='1','missing issued identifiers')
        job=known[k[2:]]
        support=parse(job,item)
        require(all(item[c]==v for c,v in support.items()),'stale screen')
        # Only here compare with the separately constructed exercise answers.
        rows=json.loads(item['values'],object_pairs_hook=checked_json)
        ref={r['equipment_id']:r for r in job.reference}
        require(set(rows)==set(ref),'different identifier roster')
        matched=0
        for ident,row in rows.items():
            require(set(row)==set(ref[ident])-{'equipment_id'},'different columns')
            matched+=sum(close(number(v),ref[ident][field]) for field,v in row.items())
        require(matched==int(trial['matched_cells']),'cell count differs')
        truth=expected(job)
        summary=(close(item['summary_total'],truth['total']) and item['row']==truth['governing'])
        correct=matched==int(trial['cells']) and summary
        require(int(summary)==int(trial['summary']) and int(correct)==int(trial['pass']),'truth check')
        if correct:require(item['consistent']=='1','check rejected a correct export')
        group='consistent' if item['consistent']=='1' else 'conflict'
        result[group]+=1
        result[group+'_correct']+=int(correct)
        result[group+'_bad_cells']+=int(matched<int(trial['cells']))
        result[k[0]+'_'+k[1]+'_'+group]+=1
    return dict(sorted(result.items()))


def read(path):
    with path.open(encoding='utf-8',newline='') as fp:return list(csv.DictReader(fp))


def separate(records):
    """Keep the seven-row synthetic tables in tidy numeric form."""
    overview=[]
    cells=[]
    for r in records:
        overview.append({k:v for k,v in r.items() if k!='values'})
        if not r['values']:continue
        prefix={k:r[k] for k in COLUMNS}
        for key_id,row in json.loads(r['values'],object_pairs_hook=checked_json).items():
            for name,value in row.items():
                cells.append(dict(**prefix,equipment_id=key_id,field=name,value=number(value)))
    return overview,cells


def join(overview,cells):
    picked={key(r):{} for r in overview if r['status']=='ready'}
    for item in cells:
        group=picked[key(item)]
        row=group.setdefault(item['equipment_id'],{})
        name=item['field']
        require(name not in row,'duplicate reported cell')
        row[name]=number(item['value'])
    return [dict(r,values=(json.dumps(picked[key(r)],sort_keys=True,separators=(',',':'))
                           if key(r) in picked else '')) for r in overview]


def load(folder):
    return join(read(folder/'receipts.csv'),read(folder/'receipt_values.csv'))


def verify(folder):
    return inspect(read(folder/'transfer_sample.csv'),load(folder))


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--tables',type=Path,default=Path(__file__).resolve().parent/'tables')
    ap.add_argument('--archives',type=Path)
    opt=ap.parse_args()
    if opt.archives:
        data=collect(opt.archives)
        inspect(read(opt.tables/'transfer_sample.csv'),data)
        overview,cells=separate(data)
        require(join(overview,cells)==data,'numeric file round trip')
        for name,rows in [('receipts.csv',overview),('receipt_values.csv',cells)]:
            with (opt.tables/name).open('w',encoding='utf-8',newline='') as file:
                dest=csv.DictWriter(file,fieldnames=rows[0],lineterminator='\n')
                dest.writeheader()
                dest.writerows(rows)
    print(verify(opt.tables))
