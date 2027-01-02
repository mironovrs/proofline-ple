"""Edit a delivery before or after a review. All data are synthetic.

Run from each controller checkout separately. Both issue the same valid
table comparison and same independent recomputation. Replace transport and
shell with in-memory bytes and a direct, read-only calculation. The active
controller decides what to pin, when to recheck and what to report. No LLM,
project data, real shell commands or stored verification results are used.
"""
import argparse
import asyncio
from collections import Counter
import csv
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
import random
import shlex

from harness import Proofline

ROOT='/workspace/commission'
IN=ROOT+'/survey.csv'
OUT=ROOT+'/output/summary.csv'
AUX=ROOT+'/notes.csv'
CLAIM=json.dumps(dict(left=dict(file=IN,by=['tag'],product={'load':'W','duration':'h'}),
                      right=dict(file=OUT,by=['asset'],product={'usage':'kWh'}),
                      unit='kWh',sense='==',tolerance=0))
CHANGES=('none','other_file','new_reference_edition','new_output_note',
         'missing_reference','missing_output','source_load','reported_use',
         'changed_pair','canceling_transfer')
PHASES=('during_test','ordinary_finish','review_cap')


def fingerprint(raw):
    return hashlib.sha256(raw).hexdigest()


def read(raw):
    return list(csv.DictReader(io.StringIO(raw.decode())))


def numeric_match(data):
    if IN not in data or OUT not in data:
        return None
    target={r['asset']:Decimal(r['usage']) for r in read(data[OUT])}
    expected={r['tag']:Decimal(r['load'])*Decimal(r['duration'])/1000 for r in read(data[IN])}
    return target==expected


def plant(seed,change):
    rng=random.Random(seed)
    assets=['TX-07','M-30','TX-01','P-31']
    loads=[rng.randrange(10,251)*100 for _ in assets]
    hours=[rng.randint(2,7) for _ in assets]
    invoice=[w*h for w,h in zip(loads,hours)]
    if change in ('source_load','changed_pair'):
        loads[1]*=2
    if change in ('reported_use','changed_pair'):
        invoice[1]*=2
    if change=='canceling_transfer':
        invoice[2]+=100
        invoice[3]-=100
    revision='C' if change=='new_reference_edition' else 'B'
    note='red' if change=='new_output_note' else 'blue'
    data={IN:('tag,load,duration,edition\n'+''.join(
        f'{tag},{w},{t},{revision}\n' for tag,w,t in zip(assets,loads,hours))).encode(),
          OUT:('asset,usage,zone\n'+''.join(
        f'{assets[j]},{Decimal(invoice[j])/1000},{note}\n' for j in (3,1,0,2))).encode(),
          AUX:b'color\nblue\n' if change!='other_file' else b'color\nred\n'}
    if change=='missing_output':
        del data[OUT]
    if change=='missing_reference':
        del data[IN]
    return data


class Fixture:
    instruction='Reconcile energy use in output/summary.csv against survey.csv.'
    workdir=ROOT
    mcp_servers=[]
    limits={}
    final_message=''

    def __init__(self,data):
        self.data=data
        self.inject=None
        self.reads=Counter()

    def time_left(self):
        return 2000

    async def read_file(self,path):
        self.reads[path]+=1
        return self.data[path]

    async def exec(self,command,seconds):
        args=shlex.split(command)
        if args[:4]!=['python3','-I','-S','-c'] or 'OPENING_ONLY=True' not in args[4]:
            raise AssertionError('unexpected transport')
        assert args[5:]==[IN]
        evidence={p:dict(sha=fingerprint(await self.read_file(p))) for p in args[5:] if p in self.data}
        return dict(exit_code=0,output=json.dumps(evidence))


class Controller(Proofline):
    async def snapshot(self,paths):
        result={}
        for path in paths:
            assert path==OUT
            if path not in self.session.data:
                result[path]=dict(ok=False,issue='absent')
                continue
            raw=await self.session.read_file(path)
            assert read(raw)
            result[path]=dict(ok=True,sha=fingerprint(raw),check='table reopened')
        return result

    async def bash(self,command,timeout):
        assert command=='recalculate'
        if not numeric_match(self.session.data):
            return 'exit code 1\nKeyed energy discrepancy.'
        if self.session.inject is not None:
            self.session.data=self.session.inject
        return 'exit code 0\nKeyed energy residuals 0 kWh.'


async def run(seed,change,phase):
    before=plant(seed,'none')
    after=plant(seed,change)
    f=Fixture(before)
    a=Controller(f)
    relation=json.loads(await a.balance('usage',CLAIM))
    assert relation['ok'] and relation['matched']==4
    if phase=='during_test':
        f.inject=after
    status=await a.verify([OUT],'recalculate')
    if phase=='during_test':
        notice=not status.startswith('Files stable.')
        assert f.data is after
    else:
        assert status.startswith('Files stable.')
        f.data=after
        if phase=='review_cap':
            a.reviews=2
        notice=bool(await a.audit())
        if not notice and hasattr(a,'last_check'):
            notice=await a.last_check('issued')!='issued'
    return dict(seed=seed,change=change,phase=phase,source_changed=int(after.get(IN)!=before[IN]),
                deliverable_changed=int(after.get(OUT)!=before[OUT]),
                numerical_relation={None:'unavailable',True:'same',False:'broken'}[numeric_match(after)],
                warned=int(notice),source_reads=f.reads[IN],output_reads=f.reads[OUT])


async def study():
    return [await run(i,c,s) for i in range(12) for c in CHANGES for s in PHASES]


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    opt=parser.parse_args()
    rows=asyncio.run(study())
    with opt.out.open('w',encoding='utf-8',newline='') as f:
        dest=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        dest.writeheader()
        dest.writerows(rows)
    print(Counter((r['phase'],r['warned']) for r in rows))
