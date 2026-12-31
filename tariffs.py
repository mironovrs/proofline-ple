"""Estimate from labor classifications and weighted contractor crews. USD, imperial units."""
from collections import defaultdict
from datetime import datetime
import bisect
import json
import math
import re
from types import SimpleNamespace
import numpy as np
from recordset import plain,numeric,number,lookup,pages


def wages(p):
    data=p.rec.book('Payroll_Burden')
    comp={str(r[0]):r[3] for r in data['Burden_2026'] if isinstance(r[3],(int,float))}
    payroll=sum(comp[k] for k in ('FICA','FUTA','CA_SUI'))
    decision=lookup(r'Wage Determination ([A-Z]+\d+) Modification',p.trans)
    active=max(p.rec.matches(decision),key=lambda q:numeric(r'Mod(\d+)',q.name))
    revision=int(numeric(r'Mod(\d+)',active.name))
    wd=plain(p.rec.text(active))
    effective=datetime.strptime(lookup(decision+r' (\d\d/\d\d/\d{4})',wd),'%m/%d/%Y')
    if (p.bid-effective).days<10:raise ValueError('check publication date against sealed bid exception')
    p.wage_doc=decision+' Mod '+str(revision)
    p.labor={}
    for craft,group,position,code in data['Class_Assignment'][2:]:
        block=wd.split(group)[-1]
        if craft=='SPLICER_IN':
            base=p.labor['ELECTRICIAN'][3]*(1+numeric(r'REC[IE]+VE\s*(\d+)% ADDITIONAL',block)/100)
            fringe=p.labor['ELECTRICIAN'][4]
        else:
            title=position.split(' (P')[0] if ' (P' in position else position
            q=re.split(re.escape(title),block,flags=re.I)
            if len(q)<2:raise ValueError('WD classification '+craft)
            base,fringe=map(float,re.findall(r'\$\s*([\d.]+)\s+([\d.]+)',q[1])[0])
        burden=payroll+comp[str(code)]
        p.labor[craft]=[craft,group,position,base,fringe,burden,base*(1+burden/100)+fringe]
    prior=numeric(decision+r' Modification (\d+)',p.trans)
    if revision!=prior:
        p.findings.append(('Attachment J-3','Wage determination',
            f'{decision} Modification {prior:g} is older than Modification {revision}, effective {effective.date()}.',
            f'Apply {p.wage_doc} before sealed bid opening under 29 CFR 1.6.'))


def equipment(p):
    # The regional appendix can be beyond the normal document preview limit.
    d=plain(' '.join(pages(p.rec.raw('EP_.*Vol'),limit=580)))
    appendix=d.split('APPENDIX B AREA FACTORS WEST')[-1].split('B-1')[0]
    fuels=[float(t) for t in re.findall(r'\$([\d.]+) /gal',appendix)]
    invoice=plain(p.rec.text('^Fuel'))
    job=[numeric(r'Gasoline.*? \d+ \$([\d.]+)',invoice),numeric(r'dyed \(off-road\) \d+ \$([\d.]+)',invoice)]
    ratios={k:(new/old if abs(new/old-1)>.10 else 1.) for k,new,old in zip(('G','D-off'),job,fuels)}
    p.eq={}
    for group,n,role,key,name,wd,num in p.crews:
        if 'owned' not in role or key in p.eq:continue
        row=re.search(key+r' ((?:\d+\.\d\d ){7}\d+\.\d\d)',d)
        if not row:raise ValueError('missing hourly equipment row')
        parts=list(map(float,row[1].split()))
        if abs(sum(parts[:7])-parts[7])>.08:raise ValueError('inconsistent equipment rate')
        fuel=lookup(key+r'.{1,260}?\bHP (D-off|G) \$',d)
        rate=parts[7]+(parts[2]+parts[3])*(ratios[fuel]-1)
        p.eq[key]=[key,name,'EP 1110-1-8 Region VII, average. Fuel and FOG adjusted',rate]
    for key,label,value in re.findall(r'(?m)^(RQ-\w+) (.+?) \$([\d.]+)',p.rec.text('^Rental')):
        p.eq[key]=[key,label,p.rec.one('^Rental').name,float(value)]
    p.crew=defaultdict(lambda:[0.,0.])
    for key,size,role,code,label,group,n in p.crews:
        if role=='Labor':p.crew[key][0]+=n*p.labor[code][-1]/size
        else:p.crew[key][1]+=n*p.eq[code][-1]/size


def suppliers(p):
    q=p.supplier=plain(p.rec.text('^Supplier'))
    p.conduits={}
    for mat,size,od,inside in re.findall(r'(PVC Type EB-20|PVC Schedule 40|HDPE SDR 11|Rigid galvanized steel|EMT) '
                                          r'(\d+) ([\d.]+) ([\d.]+)',q):
        typ={'PVC Type EB-20':'CE','PVC Schedule 40':'UE','HDPE SDR 11':'HDD',
             'Rigid galvanized steel':'RMC','EMT':'EMT'}[mat]
        p.conduits[typ,int(size)]=float(od),float(inside)
    series=lookup(r'PPI series (\w+)',q)
    base=numeric(r'base month \w+ \d+ \(([\d.]+)\)',q)
    indices=json.loads(p.rec.text('^BLS_PPI'))['Results']['series']
    data=next(x['data'] for x in indices if x['seriesID']==series)
    newest=max(((int(x['year']),int(x['period'][1:])),float(x['value'])) for x in data
               if x['period'].startswith('M') and (int(x['year']),int(x['period'][1:]))<(p.study.year,p.study.month))
    p.index=newest[1]/base
    p.tax=numeric(r'([\d.]+) percent sales tax',p.rfp)
    p.material={}
    for line,code,desc,unit,price,waste in re.findall(
            r'(?ms)^(\d+) ([A-Z][A-Z0-9/.-]+) (.+?) (EA|SY|LB|LF|CY) \$([\d,.]+) (\d+) %',p.rec.text('^Supplier')):
        if int(line)!=len(p.material)+1:raise ValueError('supplier line sequence')
        cost=number(price)*(1+float(waste)/100)*(p.index if '(I)' in desc else 1)*(1+p.tax/100)
        p.material[code]=(unit,cost)
    hdd=plain(p.rec.text('^Subcontract.*HDD'))
    jack=plain(p.rec.text('^Subcontract.*Jack'))
    p.bore_rates={int(k):number(v) for k,v in re.findall(r'\b(\d+) conduits \$([\d.,]+)',hdd)}
    p.bore_min=numeric(r'Minimum charge - per bore \$([\d.,]+)',hdd)
    p.bore_pit=numeric(r'demobilization - per bore \$([\d.,]+)',hdd)
    p.deep=numeric(r'exceeding (\d+) in',hdd)
    p.extra=numeric(r'(\d+) % of footage price',hdd)/100
    p.jacking=[number(v) for v in re.findall(r'\b(?:LF|EA) \$([\d.,]+)',jack)]
    if len(p.jacking)!=6:raise ValueError('jack quote')


def escalation(knots,when):
    i=bisect.bisect_right([v[0] for v in knots],when)
    if i<1 or i>=len(knots):raise ValueError('date outside escalation index')
    a,rate=knots[i-1]
    b,end=knots[i]
    return rate+(end-rate)*(when-a)/(b-a)


def markup(p):
    r=p.rfp
    pct=lambda word:numeric(word+r' ([\d.]+) percent',r)
    performance=numeric(r'duration (\d+) months',r)
    budget=numeric(r'programmed amount of \$([\d,]+)',r)
    sub=pct(r'performance period and')
    # UFC 3-740-05 11-2.2. Interpolate within each bracket before weighting.
    size=float(np.interp(budget,[1e5,5e6],[.12,.05]) if budget<=5e6 else (.04 if budget<=1e7 else .03))
    duration=float(np.interp(performance,[1,24],[.03,.12]))
    subcontracting=float(np.interp(sub,[0,80],[.12,.03]))
    table=r.split('Profit factor Rate (%) Weight')[-1].split('3.7 Take-off')[0]
    factors=[]
    for title,weight in [('Degree of Risk',None),('Relative Difficulty of Work',None),('Size of the Job',size),
              ('Period of Performance',duration),("Contractor's Investment",None),('Assistance by Government',None),
              ('Subcontracting',subcontracting)]:
        rate=numeric(re.escape(title)+r' (\d+)',table)
        if weight is None:weight=numeric(re.escape(title)+r' \d+ ([\d.]+)',table)
        factors.append((title,rate,weight))
    p.profit=factors
    dates=[r[5:7] for r in p.rec.book(r'UFS_.*xlsx')['Table 4-2'] if isinstance(r[5],datetime) and r[6]]
    ratio=escalation(dates,p.mid)/escalation(dates,p.study)
    factor=next(x[2] for x in p.rec.book('Government_Estimate')['Summary'] if 'Area Cost Factor' in str(x[1]))
    p.findings.append((p.rec.one('Government_Estimate').name,'Summary lines 2 and 3',
        f'Application of the {factor:g} area cost factor would adjust a locally priced estimate twice.',
        'Apply 1.00 under the RFP and UFS 3-701-01 location adjustment rule.'))
    p.mark={'jooh_pct':pct('JOOH'),'hooh_pct':pct('HOOH'),'profit_pct':sum(r*w for k,r,w in factors),
            'bond_rate_pct':0.,'escalation_factor':ratio,'contingency_pct':pct('Design contingency'),
            'sioh_pct':pct('SIOH'),'area_cost_factor_applied':1.,'wage_determination':p.wage_doc}
    s=plain(p.rec.text('Surety'))
    p.surety=[(number(x),number(y)) for x,y in re.findall(r'(?:First|Next) \$([\d,]+)(?: \([^)]+\))? \$([\d.]+)',s)]
    p.surety.append((math.inf,numeric(r'Over \$[\d,]+ \$([\d.]+)',s)))
    p.surcharge=1+max(0,performance-numeric(r'stipulated contract time of (\d+) months',s))*numeric(
                                r'surcharge of (\d+) %',s)/100


def bond(p,base):
    remaining=base
    fee=0.
    for portion,rate in p.surety:
        cost=min(portion,remaining)
        fee+=cost*rate/1000
        remaining-=cost
    return 100*fee*p.surcharge/base


def roll(mark,direct):
    jooh=direct*mark['jooh_pct']/100
    hooh=(direct+jooh)*mark['hooh_pct']/100
    profit=(direct+jooh+hooh)*mark['profit_pct']/100
    principal=direct+jooh+hooh+profit
    surety=principal*mark['bond_rate_pct']/100
    escalation=(principal+surety)*(mark['escalation_factor']-1)
    contract=principal+surety+escalation
    contingency=contract*mark['contingency_pct']/100
    inspection=(contract+contingency)*mark['sioh_pct']/100
    gross=contract+contingency+inspection
    return [direct,jooh,hooh,profit,surety,escalation,contract,contingency,inspection,gross]


def line(p,code,qty,large=False):
    if code.startswith('SUB-'):return (1,'LS',0.,0.,0.,0.,qty)
    if code in p.units:
        unit,h,basis,crew=p.units[code]
        if code=='STRING' and large:h=p.large
        if 'P-405' in basis:h*=p.production
        if code in ('PULL-MV','DBC-LAY'):h*=p.puller
        if code in ('XARM','GUY','STRING'):h*=p.bucket
        labor,equip=p.crew[crew]
        if code=='TBOX':equip+=p.eq['RQ-TBX'][-1]/p.crew_size[crew]
        return qty,unit,qty*h,qty*h*labor,qty*h*equip,0.,0.
    unit,rate=p.material[code]
    return qty,unit,0.,0.,0.,qty*rate,0.


def estimate(rec):
    p=SimpleNamespace(rec=rec,rfp=plain(rec.text('^RFP')),trans=plain(rec.text('^Transmittal')),findings=[])
    def date(label):
        return datetime.strptime(lookup(label+r' (\d{4}-\d\d-\d\d)',p.rfp),'%Y-%m-%d')
    p.bid=date(r'Bid opening \(sealed bidding\)')
    p.study=date('Study date')
    p.mid=date('midpoint of construction')
    labor=rec.book('Labor_Unit')
    p.crews=labor['Crews'][3:]
    p.crew_size={r[0]:r[1] for r in p.crews}
    p.units={r[0]:tuple(r[2:6]) for r in labor['LaborUnits'][4:]}
    notes=plain(' '.join(x[0] for x in labor['Notes']))
    p.production=numeric(r'MH x (\d+)/',notes)/numeric(r'MH x \d+/(\d+)',notes)
    p.puller=numeric(r'cable puller use ([\d.]+)',notes)
    p.bucket=numeric(r'bucket truck use ([\d.]+)',notes)
    p.large=numeric(r'larger than #\d+: use ([\d.]+)',notes)
    wages(p)
    equipment(p)
    suppliers(p)
    markup(p)
    return p
