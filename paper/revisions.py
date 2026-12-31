"""Edit an already checked issue. Which evidence should trigger a new review?

Synthetic, matched within seed. No model calls, task data or remote execution.
The model's normal decision about which files to check is fixed by the experiment.
The real table reader and the general controller's audit run against a file fixture.
"""
import argparse
import asyncio
import copy
import csv
import io
import json
from pathlib import Path
import tempfile
import zipfile
from collections import Counter
from decimal import Decimal

from harness import Proofline, differences
from probe import inspect
from studies.transfers import VALID, DEFECT, generate


class LocalFiles:
    instruction='Check the schedule first and recheck it before issue.'
    workdir='/sim'
    mcp_servers=[]
    limits={}
    final_message=''
    def __init__(self):
        self.data={}
    async def read_file(self,path):
        return self.data[path]
    def time_left(self):
        return 1800
    async def log(self,*args):
        pass
    async def exec(self,*args):
        raise AssertionError('No shell call in this experiment')


class Reader(Proofline):
    def __init__(self,source,tmp):
        super().__init__(source)
        self.tmp=tmp
    async def snapshot(self,paths):
        # Replace just the WebSocket and shell transport of the file probe.
        # The real probe reads and parses actual saved ZIP bytes.
        data={}
        for p in paths:
            assert p=='/sim/files.zip'
            f=self.tmp/'files.zip'
            f.write_bytes(self.session.data[p])
            data[p]=inspect(f)
            assert data[p]['ok']
        return data


def original_csv(archive):
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        return z.read('source.csv')


def illustration():
    """One single-interval meter from the first seeded fixture."""
    data={'seed':0,'zone':'Z006'}
    for mode in ('original','shared_scale'):
        domain,plan,archive=generate(data['seed'],mode)
        assert domain=='Wh'
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            reading,=[v for v in csv.DictReader(io.StringIO(z.read('source.csv').decode('utf-8-sig')))
                      if v['asset']==data['zone']]
            billed,=[v for v in json.loads(z.read('issued.json')) if v['zone']==data['zone']]
        watts=int(reading['value'])
        mins=int(reading['weight'])
        calculated=Decimal(watts*mins)/60000
        assert calculated.quantize(Decimal('.01'))==Decimal(billed['total'])
        data[mode]=dict(watts=watts,minutes=mins,kWh=billed['total'])
    return data


async def run_one(seed,tmp):
    _,plan,first=generate(seed,'original')
    old=original_csv(first)
    authority=copy.deepcopy(plan)
    authority['left']['file']='authority.csv'
    del authority['left']['member']
    fs=LocalFiles()
    fs.data={'/sim/files.zip':first,'/sim/authority.csv':old}
    relative=Reader(fs,tmp)
    anchored=Reader(fs,tmp)
    for a,p in ((relative,plan),(anchored,authority)):
        answer=await a.balance('issue',json.dumps(p))
        if not answer.startswith('{'):
            raise RuntimeError(answer)
        assert json.loads(answer)['ok']
    files=await relative.snapshot(['/sim/files.zip'])
    # Reuse the identical baseline for each independent intervention.
    baseline=copy.deepcopy(relative.balances),copy.deepcopy(anchored.balances)
    rows=[]
    for mode in VALID+DEFECT+('source_revision',):
        current=first if mode in ('original','source_revision') else generate(seed,mode)[2]
        current_ref=original_csv(generate(seed,'shared_scale')[2]) if mode=='source_revision' else old
        fs.data.update({'/sim/files.zip':current,'/sim/authority.csv':current_ref})
        relative.balances,anchored.balances=copy.deepcopy(baseline)
        relative.files={}
        anchored.files={}
        relative.reviews=anchored.reviews=0
        # A common edit can preserve a relation inside a package.
        intra=bool(await relative.replay_balances())
        outside=bool(await anchored.replay_balances())
        new=await relative.snapshot(list(files))
        stale=bool(differences(files,new))
        # Restore the baseline, offer a normal review budget and no model
        # critique, then call the same final audit used by the general loop.
        relative.balances,anchored.balances=copy.deepcopy(baseline)
        relative.files=anchored.files=files
        flagged=bool(await relative.audit())
        protected=bool(await anchored.audit())
        assert flagged==(stale or intra) and protected==(stale or outside)
        assert stale==(first!=current)
        rows.append((mode,[int(v) for v in (stale,intra,outside,flagged,protected)]))
    return rows


async def measure(n):
    columns=['changed_file','internal_relation','current_source_relation',
             'audit_with_internal','audit_with_source']
    total={s:Counter() for s in VALID+DEFECT+('source_revision',)}
    with tempfile.TemporaryDirectory() as d:
        for i in range(n):
            for mode,v in await run_one(i,Path(d)):
                total[mode].update(dict(zip(columns,v)))
    return [dict(intervention=k,fixtures=n,should_revisit=int(k not in VALID),**v)
            for k,v in total.items()]


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--n',type=int,default=160)
    args=parser.parse_args()
    rows=asyncio.run(measure(args.n))
    with args.out.open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    args.out.with_suffix('.json').write_text(json.dumps(illustration(),indent=2)+'\n',encoding='utf-8')
    print(args.out.read_text(encoding='utf-8'))
