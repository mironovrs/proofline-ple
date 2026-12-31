"""A paired synthetic audit of keyed balances. No benchmark material is used.

Each fixture is issued once correctly, once with an innocuous change, and
with each of seven defects. A common-mode error intentionally defeats all
three checks. Inputs have independently generated scales and integer units.
"""
from collections import Counter
import copy
from decimal import Decimal
import io
import json
from pathlib import Path
import random
import sys
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import balance
from issue import bundle
import probe


# Independent definitions. No use of the checker's conversion factors or arithmetic.
CASES=[
    ('Wh', 'W', 'min', 'kWh', 1,60000),
    ('volume','L/s','min','m3',60,1000),
    ('pressure','kPa','m2','N',1000,1),
    ('trench','ft','USD/ft','USD',1,1),
    ('expense','ea','USD/ea','USD',1,1),
    ('energy','kW','h','MJ',36,10),
    ('dc','mA','V','W',1,1000),
    ('mass','kg/m3','L','kg',1,1000),
]
VALID=('original','reorder')
DEFECT=('lost_key','swap_values','decimal_shift','split_duplicate',
        'compensating_error','round_early','shared_scale')


def sample(seed):
    rng=random.Random(31003+seed)
    category,u,v,unit,a,b=CASES[seed%len(CASES)]
    ids=[f'Z{i:03}' for i in range(1,rng.randint(7,25))]
    readings=[]
    totals=[]
    for i,k in enumerate(ids):
        numerator=0
        for period in range(rng.randint(1,6)):
            val=rng.randint(50,485)*(i+1)
            t=rng.randint(1,600)
            readings.append(dict(asset=k,interval=period,value=val,weight=t))
            numerator+=val*t*a
        totals.append(dict(zone=k,total=Decimal(numerator)/Decimal(b)))
    rng.shuffle(readings)
    rng.shuffle(totals)
    if totals[0]['total']==totals[1]['total']:raise AssertionError('degenerate swap')
    unit_minor=Decimal('0.01')
    plan=dict(left=dict(file='files.zip',member='source.csv',by=['asset'],sum=True,
                        product={'value':u,'weight':v}),
              right=dict(file='files.zip',member='issued.json',by=['zone'],product={'total':unit}),
              unit=unit,tolerance='0.005')
    return category,plan,readings,totals,unit_minor


def generate(seed,error):
    domain,plan,source,issued,tick=sample(seed)
    if error=='reorder':
        source.reverse()
        issued.reverse()
    elif error=='lost_key':issued.pop()
    elif error=='swap_values':
        issued[0]['total'],issued[1]['total']=issued[1]['total'],issued[0]['total']
    elif error=='decimal_shift':issued[0]['total']*=10
    elif error=='split_duplicate':
        issued[0]['total']-=tick
        issued.append(dict(zone=issued[0]['zone'],total=tick))
    elif error=='compensating_error':
        issued[0]['total']+=tick
        issued[1]['total']-=tick
    elif error=='round_early':
        # Interchange precision is 0.01. Keep only the leading significant digit.
        def rounded(v):return v.quantize(Decimal(1).scaleb(v.adjusted()))
        r=next((x for x in issued if abs(x['total']-rounded(x['total']))>tick),None)
        if r is None:raise AssertionError('rounding fixture has no observable change')
        r['total']=rounded(r['total'])
    elif error=='shared_scale':
        # Both exports inherit one wrong source multiplier. Equality survives.
        for r in issued:r['total']*=10
        for r in source:r['value']*=10
    elif error!='original':
        raise ValueError(error)
    for row in issued:row['total']=str(row['total'].quantize(tick))
    return domain,plan,bundle({'source.csv':source,'issued.json':issued})


def accepted(plan,archive):
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        probe.package(z,4)
    weak=copy.deepcopy(plan)
    for item in ('left','right'):
        weak[item].update(by=[],sum=True)
    # A sum of n individually rounded subtotals has a worst-case error of n * 0.005.
    # An unkeyed check cannot see grouping, so take n from the submitted rows.
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        n=len(json.loads(z.read('issued.json')))
    weak['tolerance']=str(Decimal('0.005')*n)
    data={'files.zip':archive}
    total=balance.reconcile(weak,data)['ok']
    try:linked=balance.reconcile(plan,data)['ok']
    except ValueError as exc:
        if 'duplicate key' not in str(exc):raise
        linked=False
    return True,total,linked


def run(n=160):
    rows={}
    for mode in VALID+DEFECT:
        counts=Counter()
        for seed in range(n):
            _,plan,archive=generate(seed,mode)
            ok=accepted(plan,archive)
            for name,flag in zip(('parsed','pooled','keyed'),ok):
                counts[name]+=int(flag)
        rows[mode]=dict(counts)
    return dict(n_per_condition=n,independent_fixtures=n,units=[t[0] for t in CASES],
                measures='archives accepted',valid=VALID,defect=DEFECT,counts=rows)


if __name__=='__main__':print(json.dumps(run(),indent=2))
