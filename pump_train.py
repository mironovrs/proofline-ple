"""A steady duty screen for a series of pipe banks fed by parallel pumps."""
from itertools import combinations
import math

from hydraulics import Pipe, Pump, validate, window


def amount(x):
    if type(x) not in (int,float) or not abs(x)<=1.e9 or (x and abs(x)<1.e-12):
        raise ValueError('bad pump input magnitude')
    return float(x)


def values(a,n):
    if not isinstance(a,list) or len(a)!=n:raise ValueError('wrong vector')
    return tuple(map(amount,a))


def mapping(a,limit):
    if type(a)!=dict or not 1<=len(a)<=limit or any(not k.strip() or len(k)>60 for k in a):
        raise ValueError('expected named list within planning bound')
    return a.items()


def pipe(key,row):
    inches,length,n,eq,rough=values(row,5)
    if n!=int(n) or not 1<=n<=1000 or inches<.01:raise ValueError('bad pipe size or circuit count')
    return Pipe(key,inches,length,int(n),eq,rough)


def solve(doc):
    needed={'system','banks','pumps','nu','static','kw','speed','scale'}
    if set(doc)-needed-{'screen','losses','usable'} or needed-set(doc) or doc['system']!='pump':
        raise ValueError('expected series banks, pump catalogue, fluid, duty and scale')
    pipes=[pipe(k,v) for k,v in mapping(doc['banks'],40)]
    pumps=[]
    for k,data in mapping(doc['pumps'],6):
        if type(data)!=dict or set(data)!={'curve','hose','kw'} or not 2<=len(data['curve'])<=120:
            raise ValueError('pump needs 2 to 120 curve points, one hose and kW')
        curve=tuple(values(pair,2) for pair in data['curve'])
        pumps.append(Pump(k,curve,pipe(k,data['hose']),amount(data['kw']),0.))
    if type(doc.get('losses',[]))!=list or len(doc.get('losses',[]))>36:
        raise ValueError('bad losses')
    losses=[values(q,3) for q in doc.get('losses',[])]
    screen=values(doc.get('screen',[0,1]),2)
    nu,static,kw,speed,usable=map(amount,(doc['nu'],doc['static'],doc['kw'],doc['speed'],doc.get('usable',1)))
    scale=doc['scale']
    validate(pipes,pumps,losses,static,nu,speed,screen,kw,usable,scale)
    result=[]
    screened=0
    for n in range(1,len(pumps)+1):
        for fleet in combinations(pumps,n):
            if sum(p.kw for p in fleet)>kw:continue
            screened+=1
            bracket=window(pipes,fleet,losses,static,nu,speed,screen,usable,scale,True)
            if bracket is None:continue
            low,high,stop,evaluate=bracket
            a,_=evaluate(low)
            b,_=evaluate(high)
            result.append(dict(fleet=a['units'],kw=a['power'],first_gpm=a['flow'],last_gpm=b['flow'],
                 v_low_fps=a['velocity'],v_high_fps=b['velocity'],slowest=a['segment'],
                 branch_at_high=b['branch'],head_needed_ft=b['required'],head_at_high_ft=b['available'],
                 next_rejection=stop))
    result.sort(key=lambda r:(-r['last_gpm'],r['kw'],r['fleet']))
    return dict(units='US gpm, ft of liquid, ft/s, ft²/s, kW. Pipe ID in inches. Darcy friction factor.',
        limits=dict(static_ft=static,available_kw=kw,minimum_fps=speed,head_fraction=usable,
                    scale=scale,sets_within_power=screened),
        scope='Equal flow per pump with individual trim and equal division among identical legs per bank. '
              'One hose and one screen per pump. All banks in series. Laminar below Re 2000, '
              'otherwise Colebrook. Assumes spare head can be dissipated. Check transition, '
              'suction pressure, trim authority, motor duty and surge before specifying equipment.',
        assessment=dict(status='within' if result else 'review',first=None if result else
                'No set satisfies all declared requirements on this flow grid.',witness=None),
        bands=result)
