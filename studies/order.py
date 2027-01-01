"""A purchasing decision under two instrument specifications, no model required."""
from pathlib import Path
import sys
import csv
import io
from decimal import Decimal as D

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import balance
import shortlist


# Pump flow is supplied at the shared operating head. Ignore common pipe
# interactions for this small arithmetic exercise. Count only running units.
BIDS=b"""bid,running,each_Lps,required_Lps,each_kW,line_W,price_USD
South,2,18.0,32,12.1,24000,7650
West,2,16.4,32,11.5,24000,7900
East,2,17.5,32,11.0,24000,9200
"""


def conditions(radius):
    flow={'q':['each_Lps','L/s',radius],'n':['running','1'],'d':['required_Lps','L/s']}
    line={'p':['each_kW','kW'],'n':['running','1'],'w':['line_W','W']}
    limits=dict(delivery=dict(columns=flow,left='n*q',right='d',unit='L/s',tolerance=0,sense='>='),
                power=dict(columns=line,left='p*n',right='w',unit='W',tolerance=0,sense='<='))
    # A second algebraic description. These identities do not independently
    # establish the pump curve, meter error or project requirements.
    other=dict(delivery=dict(columns=flow,left='d',right='q*n',unit='L/s',tolerance=0,sense='<='),
               power=dict(columns=line,left='w',right='n*p',unit='W',tolerance=0,sense='>='))
    goal=dict(file='offers.csv',column='price_USD',by=['bid'],unit='USD')
    return dict(mode='offers',objective=goal,checks=limits,confirm=other)


def review(radius):
    plan=conditions(radius)
    observed=shortlist.rank(plan,{'offers.csv':BIDS},details=True)
    # Independent reference, direct row arithmetic and a shared worst-case error.
    results={}
    for r in csv.DictReader(io.StringIO(BIDS.decode())):
        n=D(r['running'])
        margin=n*D(r['each_Lps'])-D(r['required_Lps'])
        limit=D(str(radius))*n
        watt=D(r['line_W'])-1000*D(r['each_kW'])*n
        status=('violated' if watt<0 or margin+limit<0 else
                'unresolved' if margin<limit else 'certified')
        results[r['bid']]=(status,margin-limit,watt)
        assert observed['candidates'][r['bid']]['state']==status
    # Even moving only the inequality sign should stop the independent check.
    plan['confirm']['delivery']['sense']='>='
    try:balance.reconcile(plan,{'offers.csv':BIDS})
    except ValueError as exc:
        if 'interpretations' not in str(exc):raise
    else:raise AssertionError('opposite requirement survived')
    return observed,results


if __name__=='__main__':
    for error,bid,gap in [(.8,'East',1300),(.4,'West',0),(.2,'West',0)]:
        out,rows=review(error)
        assert out['selected']==bid and out['remaining_gap']==gap
        print(f'Flow uncertainty +/- {error:.1f} L/s per pump')
        for label,(s,flow,power) in rows.items():
            print(f'  {label:<6} {s:<12} {flow:+.1f} L/s   {power:+.0f} W')
        print(f'  Choose {bid}. Unresolved price gap USD {gap:,.0f}.\n')
