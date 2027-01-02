"""Run a single controller against original unseen engineering commissions.

Use the corresponding entry checkout on PYTHONPATH. Set MODEL_NAME and
MODEL_BASE_URL to an already running local model. Use the same Docker image,
budget, cache and actor settings in both conditions. Run once per revision.
Only command names and aggregate measurements leave the scoring process.
"""
import argparse
import asyncio
import base64
from collections import Counter
import csv
from hashlib import sha256
import os
from pathlib import Path
import random
import time
from urllib.parse import urlparse

from commissions import TASKS,commission
from commissions_check import assess
import isolated


class Session:
    limits={'exec_timeout_sec':180}
    mcp_servers=[]

    def __init__(self,channel,job):
        self.channel=channel
        self.workdir=job.root
        self.instruction=job.instruction
        self.final_message=''
        self.counts=Counter()
        self.start=time.monotonic()
        self.available=True

    async def usage(self,name,prompt,output,cached=0):
        self.counts.update(calls=1,prompt=prompt,output=output,cached=cached or 0)

    async def log(self,*args):pass

    def time_left(self):
        return max(0.,600.-time.monotonic()+self.start)

    async def request(self,op,**kwargs):
        import taskbridge
        try:
            return await asyncio.to_thread(self.channel.send,op,**kwargs)
        except ConnectionError:
            self.available=False
            raise
        except OSError as error:
            raise taskbridge.TaskError(str(error)[:150]) from error

    async def exec(self,command,timeout):
        self.counts['exec']+=1
        return await self.request('exec',command=command,timeout=timeout)

    async def read_file(self,path):
        self.counts['reads']+=1
        raw=await self.request('read',path=path)
        return base64.b64decode(raw,validate=True)

    async def write_file(self,path,content,append=False):
        self.counts['writes']+=1
        raw=content.encode('utf-8') if isinstance(content,str) else content
        return await self.request('write',path=path,data=base64.b64encode(raw).decode(),append=append)


def design():
    jobs=[(i,r) for i in range(len(TASKS)) for r in range(2)]
    random.Random(3702821).shuffle(jobs)
    return jobs


async def run_one(channel,job,keep=None):
    import harness,taskbridge
    channel.open(job)
    session=Session(channel,job)
    counts=Counter()
    class Counted(harness.Proofline):
        async def run_tool(self,name,args):
            counts[name]+=1
            return await super().run_tool(name,args)
    agent=Counted(session)
    error=''
    try:
        # The task controller budgets from time_left. Allow only a short grace
        # period for the already started final call and saved-file readback.
        await asyncio.wait_for(agent.run(),660)
    except Exception as failure:
        error=type(failure).__name__
    elapsed=time.monotonic()-session.start
    before=session.counts.copy()
    if not session.available:raise ConnectionError('container became unavailable')
    try:
        payload=await session.read_file(job.destination)
    except taskbridge.TaskError:
        payload=None
    measured=assess(job,payload)
    if payload and keep:
        keep.mkdir(parents=True,exist_ok=True)
        with (keep/(job.name+'.zip')).open('xb') as f:f.write(payload)
    return dict(job=job.name,**measured,seconds=round(elapsed,4),tokens=agent.spent,turns=agent.turns,
                prompt=before['prompt'],cached=before['cached'],output=before['output'],calls=before['calls'],
                task_exec=before['exec'],reads=before['reads'],writes=before['writes'],
                attempted_check=counts['verify_delivery'],build_calls=counts['build_package'],
                exception=error,digest=sha256(payload).hexdigest() if payload else '')


def parameters():
    host=urlparse(os.environ.get('MODEL_BASE_URL',''))
    if host.hostname not in ('127.0.0.1','localhost','::1') or host.scheme not in ('http','https'):
        raise ValueError('local endpoint required')
    model=os.environ['MODEL_NAME']
    if not model:raise ValueError('choose the local actor')
    os.environ.update(PROOF_BUDGET='90000',MAX_OUTPUT_TOKENS='6500',
                      COMPACT_AT_TOKENS='34500',PROOF_LIBRARY='on')
    os.environ.pop('REASONING_EFFORT',None)
    return model


async def experiment(image,out,subset=None,channel_type=isolated.Channel,keep=None):
    actor=parameters()
    jobs=design()
    wanted={TASKS[i][1]+str(v) for i,v in jobs}
    if subset is not None:
        if not subset or not set(subset)<=wanted:raise ValueError('unknown group')
        wanted=set(subset)
    out=Path(out)
    out.parent.mkdir(parents=True,exist_ok=True)
    prior=[]
    if out.exists():
        with out.open(encoding='utf-8',newline='') as f:
            for r in csv.DictReader(f):
                if r['actor']!=actor or r['image']!=image or r['job'] in prior or r['digest'] is None:
                    raise ValueError('incompatible prior results')
                prior.append(r['job'])
    for i,revision in jobs:
        job=commission(i,revision)
        if job.name in prior or job.name not in wanted:continue
        channel=channel_type(image)
        try:
            score=await run_one(channel,job,keep)
        finally:
            channel.close()
        if score['turns']==0:raise ConnectionError('no model call recorded, check local service')
        row=dict(actor=actor,image=image,family=TASKS[i][1],split_files=revision,**score)
        header=not out.exists()
        with out.open('a',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=row.keys(),lineterminator='\n')
            if header:w.writeheader()
            w.writerow(row)
        print(job.name,score['pass'],score['matched_cells'],score['tokens'],score['seconds'],score['exception'],flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image')
    parser.add_argument('out')
    parser.add_argument('--keep',type=Path)
    opt=parser.parse_args()
    asyncio.run(experiment(opt.image,opt.out,keep=opt.keep))
