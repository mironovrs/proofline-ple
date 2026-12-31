"""Trace only the first call made by engineering.route, stopping before any work.

No model calls, environments, benchmark scoring or writing of task materials.
Use your own authorized copy of the development briefs with the release source.
Aggregate diagnostics only. A changed selector can be an appropriate abstention.
"""
from pathlib import Path
import argparse
import asyncio
from collections import Counter
import csv
from contextlib import ExitStack
from types import SimpleNamespace
import re
from unittest.mock import patch

import engineering
import briefing

PROCEDURES=('plan_foundations','plan_revision','plan_distribution','plan_masters',
            'plan_cables','plan_services','plan_roof','plan_wind','plan_seismic',
            'plan_cooling','plan_takeoff','plan_loops','plan_frame')
NAMES=re.compile(r'(?<![\w.-])([\w][\w.-]*?)\.(csv|docx|dxf|ifc|xlsx|py|zip|json|md|pdf|eml)\b',re.I)
CATEGORIES=('narrow','office','general')


def views(s):
    yield 'original',s
    yield 'whitespace',' '.join(s.split())
    yield 'upper_suffix',NAMES.sub(lambda g:g[1]+'.'+g[2].upper(),s)
    yield 'revision',NAMES.sub(lambda g:g[1]+'_R2.'+g[2],s)
    yield 'mask',NAMES.sub('FILE',s)


def stop(label):
    async def called(_agent):
        return label
    return called


class FirstRequest(Exception):
    pass


async def requested(_name):
    raise FirstRequest


async def decision(text):
    session=SimpleNamespace(instruction=text,read_file=requested)
    agent=SimpleNamespace(session=session,path=lambda p:p)
    try:out=await engineering.route(agent)
    except FirstRequest:
        # In this source snapshot only site_plan makes a read before our stubs.
        return 'site'
    if out is None:return 'general'
    assert out in (*PROCEDURES,'street_review','office_job')
    return out


def category(arm):
    return {'office_job':'office','general':'general'}.get(arm,'narrow')


async def measure(tasks):
    with (Path(__file__).parent/'tables'/'runs.csv').open(encoding='utf-8-sig',newline='') as f:
        roster=sorted({r['task'] for r in csv.DictReader(f)})
    assert len(roster)==29
    counts=Counter()
    with ExitStack() as context:
        for name in PROCEDURES:
            context.enter_context(patch.object(engineering,name,stop(name)))
        for name in ('office_job','street_review'):
            context.enter_context(patch.object(briefing,name,stop(name)))
        for task in roster:
            s=(tasks/task/'instruction.md').read_text(encoding='utf-8-sig')
            if s.startswith('version https://git-lfs'):raise ValueError('task content is missing')
            before=await decision(s)
            for mode,test in views(s):
                after=await decision(test)
                counts[mode,category(before),category(after),int(before==after),int(s!=test)]+=1
    assert sum(counts.values())==145
    return [dict(intervention=v,original=a,selected=b,same_procedure=same,
                 text_changed=c,tasks=n) for (v,a,b,same,c),n in sorted(counts.items())]


if __name__=='__main__':
    app=argparse.ArgumentParser(description=__doc__)
    app.add_argument('tasks',type=Path)
    app.add_argument('--out',type=Path,required=True)
    opt=app.parse_args()
    rows=asyncio.run(measure(opt.tasks))
    with opt.out.open('w',encoding='utf-8',newline='') as f:
        dest=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        dest.writeheader()
        dest.writerows(rows)
    print(opt.out.read_text(encoding='utf-8'))
