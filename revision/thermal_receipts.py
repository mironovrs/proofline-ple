"""Replay a supplied energy balance on the recorded synthetic mixing rows.

With --agent, run both comparisons using the submitted equation tool as
well as the direct calculation. The equation choices are supplied by the
researcher after the original trials. No generation or scoring is repeated.
"""
import argparse
import csv
from fractions import Fraction as F
import io
import json
from pathlib import Path
import sys

from commissions import encode
from receipt_check import load,roster,require,TOLERANCE

CP=F(4186,1000)


def sources(job):
    records={}
    for raw in job.files.values():
        for r in csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))):
            key=r.pop('equipment_id')
            row=records.setdefault(key,{})
            require(not (set(r)&set(row)),'overlapping columns')
            row.update(r)
    require(len(records)==7,'seven devices')
    return records


def compare(k,source,issued,use_tool):
    """Test necessary bounds under independent rounding of temperature and duty."""
    hot,cold=F(source['hot_L_s']),F(source['cold_L_s'])
    th,tc=F(source['hot_C']),F(source['cold_C'])
    loss=F(source['loss_kW'])
    temp,q=F(issued['mixed_C']),F(issued['cooling_kW'])
    # For water under the exercise convention, L/s equals kg/s numerically.
    hot_gap=CP*hot*(th-temp)-q
    cold_gap=CP*cold*(temp-tc)+loss-q
    out=[]
    for stream,gap,mass in [('hot',hot_gap,hot),('cold',cold_gap,cold)]:
        allowance=TOLERANCE*(1+CP*mass)
        fails=abs(gap)>allowance
        if use_tool:
            import balance
            a=dict(equipment_id=k,cp='4.186',**source)
            b=dict(equipment_id=k,**issued)
            # Convert the rational allowance to its finite decimal representation.
            millionths=allowance*10**6
            require(millionths.denominator==1,'input resolution')
            units,fraction=divmod(millionths.numerator,10**6)
            first={'m':[stream+'_L_s','kg/s'],'cp':['cp','kJ_per_kgK'],
                   'inlet':[stream+'_C','degC']}
            if stream=='cold':first['loss']=['loss_kW','kW']
            plan=dict(mode='equation',inputs=[
                dict(file='input.csv',by=['equipment_id'],columns=first),
                dict(file='reported.csv',by=['equipment_id'],columns={
                    'outlet':['mixed_C','degC'],'duty':['cooling_kW','kW']})],
                left='m*cp*(inlet-outlet)' if stream=='hot' else 'm*cp*(outlet-inlet)+loss',
                right='duty',unit='kW',sense='==',tolerance=f'{units}.{fraction:06d}')
            result=balance.reconcile(plan,{'input.csv':encode([a]),'reported.csv':encode([b])})
            require(result['matched']==1 and result['violated']==int(fails)
                    and result['certified']==int(not fails),'implemented energy check')
        out.append((gap,allowance,fails))
    return out


def evaluate(job,values,use_tool=False):
    data=sources(job)
    require(data.keys()==values.keys(),'mixed identifiers')
    return {k:compare(k,data[k],values[k],use_tool) for k in sorted(data)}


def loss_pattern(job,report):
    """How many failed cold balances fit the equation with its loss term removed?"""
    data=sources(job)
    return sum(cold[2] and abs(cold[0]-F(data[k]['loss_kW']))<=cold[1]
               for k,(_,cold) in report.items())


def summarize(tables,use_tool=False):
    jobs=roster()
    attempts=[r for r in load(tables) if r['family']=='mix']
    require(len(attempts)==4 and len({(i['actor'],i['controller'],i['format']) for i in attempts})==4,
            'mixing trials')
    results=[]
    for row in attempts:
        if row['status']!='ready':continue
        job=jobs['mix',row['format']]
        report=evaluate(job,json.loads(row['values']),use_tool)
        rejected=[sum(x[j][2] for x in report.values()) for j in (0,1)]
        either=sum(any(a[2] for a in pair) for pair in report.values())
        results.append((row['actor'],row['controller'],int(row['format']),*rejected,either,
                        loss_pattern(job,report)))
    return results


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--tables',type=Path,default=Path(__file__).resolve().parent/'tables')
    ap.add_argument('--agent',type=Path,help='optional path to the exact agent source checkout')
    a=ap.parse_args()
    if a.agent:
        src=a.agent.resolve(strict=True)
        require((src/'balance.py').is_file(),'agent folder')
        sys.path.insert(0,str(src))
    print('actor controller form hot cold either matches_loss_omission')
    for record in summarize(a.tables,a.agent is not None):print(*record)
