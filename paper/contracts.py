"""Synthetic handovers for the two final reader versions. Runs locally with a model or a known label list.

Start a local server with the chosen alias and set MODEL_NAME, MODEL_API_KEY,
MODEL_BASE_URL on loopback. Only manufactured requests are sent. No task inputs.
No generated code is run and no proposed path is opened.
"""
import argparse
import asyncio
from collections import Counter
import csv
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import urlparse
import zipfile

from openpyxl import Workbook
import obligations

CASES=[
    ('fans','Fan balance','fan','flow_Ls','power_W','Annual energy'),
    ('light','Park lighting','pole','lux','hours','Illumination'),
    ('basin','Rain storage','tank','area_m2','volume_L','Volume basis'),
    ('trams','Transit counts','stop','arrivals','load_pct','Passenger flow'),
    ('shade','Public benches','seat','area_ft2','shade_pct','Shade analysis'),
    ('tiles','Paving quantities','panel','count','waste_m2','Cut list')]
MODELS={'ministral-8b':'M','qwen35-9b':'Q'}
TRANSFER=[('kiln','Ceramic inventory','crate','area_m2','units_each'),
          ('garden','Tree nursery','row','pots','soil_L'),
          ('exhibit','Exhibition stands','aisle','panels','width_cm')]


def nested(case,extra,revision):
    code,title,item,count,quantity=case
    tag='-revB' if revision else ''
    outer='deliverables/'+code+tag+'.zip'
    a='lists/'+item+tag+'.csv'
    b='review/'+code+tag+'.json'
    labels={a:['section',item+'_ref',count,quantity],b:['version','verified','source']}
    detail=(f"For the inventory use {a} with these mandatory headings in order "
            f"({', '.join(labels[a])}). Put the audit in {b}. "
            f"Include the object keys {', '.join(labels[b])} at top level. ")
    if extra:
        text=(title+". Early notes called for a flat inventory.csv. That format has been retired. "
              +detail+f"Both records go in {outer}, the only delivery. Preserve the two internal directories. "
              "Ignore the draft at input/counts.csv. Do not send a separate receipt.")
    else:
        text=(f"{title}. Hand over {outer}, including both internal directories. "
              +detail+"Keep original quantities in the stated units and do not round them.")
    return text,outer,labels


def brief(case,extra,revision):
    code,project,item,value,unit,title=case
    tail='_R2' if revision else ''
    outer=f'output/{code}{tail}.zip'
    a,b,c=f'{item}s{tail}.csv',f'check{tail}.json',f'basis{tail}.xlsx'
    demand={a:[item+'_id','zone',value,unit],
            b:['revision','accepted','basis_ref'],c:[title,'Review log']}
    statement=(f"{project}. File the review at {outer}. It must contain exactly three members at the archive root.\n"
               f"1. {a} must have these column headers: {', '.join(demand[a])}.\n"
               f"2. {b} requires these top-level keys: {', '.join(demand[b])}.\n"
               f"3. {c} must have two worksheet names: '{title}' and 'Review log'.\n"
               "Treat labels as case-sensitive. Readings are rounded to the closest whole unit.")
    if extra:
        statement=(
            f"{project}. Design minutes, initial issue. An old example placed {item}.csv "
            f"(id, region, rate) next to notes.xlsx, with tabs 'Summary' and 'Inputs'. "
            "These instructions have been withdrawn. The source observations in observations.json "
            "are for reference only. Do not copy the source file to the package.\n"
            f"Current transmittal, mandatory and superseding the minutes. Write {outer} with all three items at its root. "
            f"The register is {a}. The required headers are {', '.join(demand[a])}. "
            f"Replace the example workbook with {c}. Its mandatory sheet tabs are '{title}' and 'Review log'. "
            f"The third item, {b}, is a JSON object with {', '.join(demand[b])} as top-level keys. "
            "All names are case-sensitive. The project lead may keep a local preview.pdf and a cost column for "
            "private use. Neither belongs in the transmittal. Treat only the three stated items as deliverables.")
    return statement,outer,demand


class Session:
    def __init__(self,text):
        self.instruction=text
        self.workdir='/work'
        self.final_message=''
        self.calls=self.input_tokens=self.output_tokens=0

    def time_left(self):return 1500

    async def usage(self,name,inputs,outputs,cache):
        self.calls+=1
        self.input_tokens+=inputs
        self.output_tokens+=outputs

    async def log(self,*args):pass


async def propose(text,outer):
    from harness import Proofline
    agent=Proofline(Session(text))
    agent.add_support()
    agent.add_balance()
    try:
        table=await obligations.propose(agent)
        exception=0
    except Exception:
        exception=1
        table={}
    path=agent.path(outer)
    return table.get(path,{}),dict(found_path=int(path in agent.expected),
           outside_paths=sum(p!=path for p in table),error=exception,
           calls=agent.session.calls,input_tokens=agent.session.input_tokens,
           output_tokens=agent.session.output_tokens)


def member(name,headers,wrong=False):
    if name.endswith('.csv'):
        h=[*headers]
        sample=['007' if k.endswith('_id') else 'north' if k=='zone' else
                '400' if wrong and k==headers[-1] else '40' for k in h]
        return (','.join(h)+'\n'+','.join(sample)+'\n').encode()
    if name.endswith('.json'):
        values=dict(revision=2,accepted=True,basis_ref='A-04',version=2,verified=True,source='B-09')
        return json.dumps({k:values[k] for k in headers}).encode()
    book=Workbook()
    book.remove(book.active)
    for n in headers:
        tab=book.create_sheet(title=n)
        tab.append(['note','review'])
        tab.append(['example',40])
    out=BytesIO()
    book.save(out)
    book.close()
    return out.getvalue()


def cases(labels):
    base={k:member(k,h) for k,h in labels.items()}
    yield 'clean',base
    yield 'reordered',{k:member(k,list(reversed(h))) for k,h in reversed(list(labels.items()))}
    for k,h in labels.items():
        others={n:b for n,b in base.items() if n!=k}
        yield 'missing',others
        yield 'misplaced',others|{'archive/'+k:base[k]}
        for v in h:
            reduced=member(k,[a for a in h if a!=v])
            yield 'drop_'+k.rsplit('.',1)[1],base|{k:reduced}
    k=next(iter(labels))
    yield 'numeric',base|{k:member(k,labels[k],True)}


def test(outer,demand,proposal,folder):
    # Paths and members used for writes come only from the fixed generator.
    status=Counter()
    for fault,files in cases(demand):
        path=folder/Path(outer).name
        with zipfile.ZipFile(path,'w') as archive:
            for k,raw in files.items():archive.writestr(k,raw)
        expected=bool(obligations.review_contract(str(path),demand))
        assert expected==(fault not in ('clean','reordered','numeric'))
        status[fault]+=int(bool(obligations.review_contract(str(path),proposal)))
    target={(k,label) for k,h in demand.items() for label in h}
    observed={(k,label) for k,h in proposal.items() for label in h}
    assert len(target)==(9 if len(demand)==3 else 7)
    return dict(member_hits=len(set(demand)&set(proposal)),
                extra_members=len(set(proposal)-set(demand)),
                label_hits=len(target&observed),extra_labels=len(observed-target),
                exact=int(set(demand)==set(proposal) and observed==target),
                **status)


def restrict():
    x=urlparse(os.environ.get('MODEL_BASE_URL',''))
    if x.scheme!='http' or x.hostname not in ('127.0.0.1','localhost','::1'):
        raise ValueError('use a loopback model server')
    if not os.environ.get('MODEL_API_KEY') or os.environ.get('MODEL_NAME') not in MODELS:
        raise ValueError('set a local key and a supported model name')
    os.environ['NO_PROXY']='localhost,127.0.0.1,::1'
    os.environ['MAX_OUTPUT_TOKENS']='8192'
    os.environ['COMPACT_AT_TOKENS']='34500'
    os.environ['PROOF_BUDGET']='500000'


async def measure(oracle=False,transfer=False):
    if not oracle:restrict()
    name='oracle' if oracle else MODELS[os.environ['MODEL_NAME']]
    with tempfile.TemporaryDirectory() as d:
        for i,case in enumerate(TRANSFER if transfer else CASES):
            for j in (0,1):
                extra=(i+j)%2
                for r in (0,1):
                    revision=(i+j+r)%2
                    s,outer,want=(nested if transfer else brief)(case,extra,revision)
                    if oracle:
                        proposal=want
                        metrics=dict(found_path=1,outside_paths=0,error=0,calls=0,
                                     input_tokens=0,output_tokens=0)
                    else:
                        proposal,metrics=await propose(s,outer)
                    yield dict(actor=name,case=case[0],exceptions=extra,revision=revision,
                         **metrics,**test(outer,want,proposal,Path(d)))


async def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--oracle',action='store_true')
    parser.add_argument('--transfer',action='store_true')
    parser.add_argument('--out',type=Path,required=True)
    opt=parser.parse_args()
    with opt.out.open('x',encoding='utf-8',newline='') as f:
        n=0
        total=12 if opt.transfer else 24
        async for record in measure(opt.oracle,opt.transfer):
            if n==0:
                dest=csv.DictWriter(f,fieldnames=list(record),lineterminator='\n')
                dest.writeheader()
            dest.writerow(record)
            f.flush()
            n+=1
            if not n%4:print(n,'of',total,record['actor'],'error',record['error'],flush=True)
    assert n==total


if __name__=='__main__':asyncio.run(main())
