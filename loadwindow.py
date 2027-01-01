"""Windowed feeder minimum with an interval ledger and independent count replay.

Input is an already aggregated local-clock feeder stream at a fixed cadence.
One timestamp denotes the beginning of an interval. Duplicated or missing
civil times inside the period require an operator record, not interpolation.
"""
from collections import Counter,defaultdict
from datetime import datetime,timedelta
from fractions import Fraction
import math
import re
from types import SimpleNamespace


def event(rest):
    text=' '.join(str(x) for x in rest if x is not None).lower()
    text=re.sub(r'\b(?:no|none|without)\s+(?:known\s+)?(?:feeder\s+)?(?:outages?|load transfers?|planned switching)\b','',text)
    tags=[label for label,pat in [('outage',r'\boutages?\b'),('transfer',r'\bload transfers?\b'),
                                  ('switching',r'\bplanned switching\b')] if re.search(pat,text)]
    if not tags:return ''
    if re.search(r'\b(?:cancelled|canceled|false|never|not|test only)\b',text):
        raise ValueError('ambiguous operational flag')
    return '+'.join(tags)


def profile(rows,asof,feeder,lo,hi,step=15):
    if (type(lo) is not int or type(hi) is not int or type(step) is not int or
        not 0<=lo<hi<=1440 or step<1 or 1440%step or lo%step or hi%step):
        raise ValueError('unaligned load window')
    end=asof.replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    start=end.replace(year=end.year-1)
    if start.tzinfo:raise ValueError('expected local civil clock')
    dt=timedelta(minutes=step)
    raw={}
    evidence=[]
    flagged=False
    for i,cells in enumerate(rows,1):
        if i>200000 or len(cells)>18:raise ValueError('oversized interval ledger')
        if not cells:continue
        stamp=cells[0]
        if i<=8 and not isinstance(stamp,datetime):evidence.append(' '.join(map(str,cells)))
        if not isinstance(stamp,datetime):
            if str(stamp or '').strip() and i>8 and re.search(r'\d[:/-]\d',str(stamp)):
                raise ValueError('unparsed interval time')
            continue
        if stamp.tzinfo:raise ValueError('confirm civil clock')
        if stamp<start or stamp>=end:continue
        if stamp in raw or (stamp-start)%dt:raise ValueError('duplicate or off-grid timestamp')
        if len(cells)<2:raise ValueError('missing reading column')
        value=cells[1]
        reason=event(cells[2:])
        if not reason and (type(value) not in (int,float) or not math.isfinite(value)):
            raise ValueError('invalid included reading')
        if any(str(v or '').strip() for v in cells[2:]):flagged=True
        raw[stamp]=(value,i,reason)
    header=' '.join(evidence)
    if not (re.search(r'(?<![\w-])'+re.escape(feeder)+r'(?![\w-])',header)
            and re.search(r'\bkW\b',header) and re.search(r'\b'+str(step)+r'[- ]min',header)):
        raise ValueError('feeder, unit or interval mismatch')
    if not raw:raise ValueError('no observations')
    ordered=sorted(raw)
    if len(ordered)!=(ordered[-1]-ordered[0])//dt+1:
        raise ValueError('internal gap in the interval record')
    expected=(end-start)//dt
    months_complete=len(ordered)==expected
    if not months_complete:
        # Only trim partial outer days. Internal gaps were refused above.
        first=ordered[0].replace(hour=0,minute=0,second=0,microsecond=0)
        if ordered[0]>first:first+=timedelta(days=1)
        last=(ordered[-1]+dt).replace(hour=0,minute=0,second=0,microsecond=0)
        start,end=first,last
        if end<=start:raise ValueError('no complete day of interval data')
    days=(end-start).days
    window=[]
    monthly=defaultdict(list)
    counters=Counter()
    all_hours=[]
    close=[]
    exc=Counter()
    n=0
    for t in ordered:
        if not start<=t<end:continue
        n+=1
        value,i,reason=raw[t]
        active=lo<=60*t.hour+t.minute<hi
        if reason:
            counters[reason]+=1
            if active:exc[reason]+=1
            continue
        row=(value,t,i)
        all_hours.append(row)
        if active:
            window.append(row)
            monthly[t.strftime('%Y-%m')].append(row)
        elif t.hour*60+t.minute==hi:close.append(row)
    if not window:raise ValueError('no usable load in the required clock window')
    if len(window)+sum(exc.values())!=days*((hi-lo)//step) or n!=days*(1440//step):
        raise ValueError('incorrect window count')
    # Independent calendar enumeration checks dates, the end rule and the row ID.
    replay=[]
    for d in range(days):
        ok=[]
        for m in range(lo,hi,step):
            timestamp=start+timedelta(days=d,minutes=m)
            power,row,cause=raw[timestamp]
            if not cause:ok.append((power,timestamp,row))
        if ok:replay.append((min(ok),len(ok)))
    if min(v for v,k in replay)!=min(window) or sum(k for v,k in replay)!=len(window):
        raise ValueError('clock replay disagreement')
    months=[(m,len(values),min(values)[0]) for m,values in sorted(monthly.items())]
    if sum(n for m,n,v in months)!=len(window):raise ValueError('monthly reconciliation')
    winning=min(window)
    return SimpleNamespace(start=start,end=end,day=winning,all_hours=min(all_hours),count=len(window),
        closed=min(window+close),full=n,inclusive=len(window)+len(close),excluded=sum(exc.values()),month=months,
        latest_year=months_complete,events=dict(counters),within=dict(exc),event_column=flagged,
        ties=sum(q==winning[0] for q,_,_ in window),day_count=len(replay),
        second=min((q for q,_,_ in window if q>winning[0]),default=None),
        after=min(close,default=None),total_supplied=len(ordered))


def decision(mw,kw):
    watts=Fraction(str(mw))*1000000
    limit=Fraction(str(kw))*1000
    if watts<0:raise ValueError('negative nameplate')
    return watts<=limit,float((limit-watts)/1000),float(watts*100/limit) if limit>0 else None
