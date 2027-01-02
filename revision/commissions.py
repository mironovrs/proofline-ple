"""Original engineering exercises for a cold test of the general controller.

Only the brief and issued files go to a fresh task environment. The expected
records, evaluator and any reference implementation remain outside that process.
Use each pair as one family. These are small invented problems with specified
simplifications, not samples from the PLE task distribution.
"""
from dataclasses import dataclass
from fractions import Fraction as F
import csv
import io
import math
import random


@dataclass(frozen=True)
class Job:
    name:str
    root:str
    destination:str
    instruction:str
    files:dict
    detail:str
    receipt:str
    reference:list
    total:str
    binding:str


def encode(rows):
    out=io.StringIO(newline='')
    writer=csv.DictWriter(out,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode('utf-8')


def hydraulic(r,i):
    q,p,e,s,h=[r.randint(a,b) for a,b in [(4,43),(73,687),(61,85),(84,97),(850,4780)]]
    x=dict(flow_L_s=q,rise_kPa=p,pump_pct=e,drive_pct=s,hours=h)
    watts=F(q*p*10000,e*s)
    return x,dict(electric_kW=float(watts/1000),annual_kWh=float(h*watts/1000))


def radial(r,i):
    length,kw,pf,volts,res,react=[r.randint(a,b) for a,b in [(43,263),(40,241),(73,97),(380,490),(99,523),(62,118)]]
    x=dict(length_m=length,input_kW=kw,pf_pct=pf,line_V=volts,R_mohm_km=res,X_mohm_km=react)
    P=kw*1000
    Q=P*math.sqrt((100/pf)**2-1)
    amps=math.hypot(P,Q)/volts/math.sqrt(3)
    loss=length*(P*res+Q*react)*1.e-6/volts
    return x,dict(current_A=amps,drop_V=loss,drop_pct=100*loss/volts)


def service(r,i):
    q,w,s,n,d,m=[r.randint(a,b) for a,b in [(13,50),(20,110),(5,30),(250,890),(40,130),(100,490)]]
    x=dict(air_m3_s=q,face_limit_cm_s=w,area_dm2=s,dust_g_day=n,cycle_days=d,capacity_g=m)
    # Minimum N found constructively, with each limiting inequality met.
    count=1
    while (count-1)*s*w<q*10000 or (count-1)*m<n*d:
        count+=1
    return x,dict(cassettes=count,face_m_s=float(F(q*100,s*(count-1))),dust_per_g=float(F(n*d,count-1)))


def wall(r,i):
    height,extension,t1,t2,line=[r.randint(a,b) for a,b in [(3,9),(1,4),(1,12),(1,15),(9,44)]]
    x=dict(height_m=height,extension_m=extension,at_base_kN_m=t1,at_top_kN_m=t2,edge_kN=line)
    H=height+extension
    # Decompose the trapezoid into two positive triangles and take moments.
    near=F(t1*H,2)
    far=F(t2*H,2)
    upper=(near+2*far+3*line)*H/(3*height)
    return x,dict(deck_kN=float(upper),base_kN=float(near+far+line-upper))


def mixer(r,i):
    cold,hot,t1,t2,makeup=[r.randint(a,b) for a,b in [(12,30),(32,103),(3,12),(37,93),(410,760)]]
    x=dict(cold_L_s=cold,hot_L_s=hot,cold_C=t1,hot_C=t2,loss_kW=makeup)
    ratio=F(4186,1000)
    out=(ratio*(cold*t1+hot*t2)-makeup)/(ratio*(cold+hot))
    return x,dict(mixed_C=float(out),cooling_kW=float(hot*ratio*(t2-out)))


def alarm(r,i):
    t1,t2,t3=r.randint(4,17),r.randint(22,33),r.randint(35,58)
    limit=r.randint(31,60)
    values=[limit+(-1 if (i+j)%2 else 1)*r.randint(1,14) for j in range(4)]
    if i==0:values[2]=limit
    t=[0,t1,t2,t3]
    x=dict(min1=t1,min2=t2,min3=t3,threshold_C=limit,T0_C=values[0],T1_C=values[1],T2_C=values[2],T3_C=values[3])
    excess=duration=F()
    for a,b,left,right in zip(t,t[1:],values,values[1:]):
        lo,hi=sorted([left-limit,right-limit])
        if hi<=0:continue
        fraction=F(hi,hi-lo) if lo<0 else F(1)
        time=(b-a)*fraction
        duration+=time
        excess+=time*(hi+max(0,lo))/2
    return x,dict(over_min=float(duration),consequence_K_min=float(excess))


def earth(r,i):
    bank,bulking,capacity,km,wait=[r.randint(a,b) for a,b in [(570,1870),(7,32),(13,22),(8,73),(9,32)]]
    x=dict(bank_m3=bank,bulking_pct=bulking,truck_m3=capacity,route_km=km,load_tip_min=wait)
    loose=F(bank*(100+bulking),100)
    turns=math.ceil(loose/capacity)
    # Every trip has both legs, including the final return.
    hours=turns*(F(wait,60)+F(km,40)+F(km,60))
    return x,dict(loose_m3=float(loose),round_trips=turns,truck_hours=float(hours))


def storage(r,i):
    k,p,d,e,t,g=[r.randint(a,b) for a,b in [(12,41),(90,400),(2,8),(80,96),(17,92),(81,99)]]
    x=dict(module_kWh=k,load_kW=p,duration_h=d,usable_pct=e,module_kW=t,inverter_pct=g)
    need=p*d
    count=1
    while (count-1)*t*g<p*100 or (count-1)*k*e*g<need*10000:
        count+=1
    useful=F((count-1)*k*e*g,10000)
    return x,dict(modules=count,usable_kWh=float(useful),energy_surplus_kWh=float(useful-need))


TASKS=[
    (hydraulic,'pump','annual_kWh','electric_kW',
     'For each pump find electric input as hydraulic power divided by pump efficiency and drive efficiency. '
     'The flow through the pump sees the tabulated pressure rise. Use those hours at steady operation for annual energy.'),
    (radial,'branch','drop_V','drop_pct',
     'These are independent balanced three-phase lagging branches. Use input real power, line-to-line volts and '
     'the listed power factor. Use the first-order line drop sqrt(3) times phase current times one-way length '
     'times (R cos phi + X sin phi). R and X are per conductor. Report drop as both volts and a percent of line voltage. '
     'For the summary sum the individual drops as an arithmetic check only. The branches are separate.'),
    (service,'filter','cassettes','dust_per_g',
     'Select the fewest identical parallel cassettes for each filter bank. With one cassette unavailable, '
     'flow divided by total online area must be at most the specified face limit, and dust over one whole cycle '
     'cannot exceed the online holding capacity. Area and capacity are per cassette. Report actual face velocity '
     'and cycle dust in grams per online cassette when one is unavailable.'),
    (wall,'support','deck_kN','deck_kN',
     'Each vertical strip extends above its two supports. Lower support is at 0, upper support is at height_m. '
     'Pressure integrated over strip width gives a line load varying linearly from at_base_kN_m at 0 to '
     'at_top_kN_m at height_m plus extension_m. A further point load edge_kN acts at the top in the same '
     'direction. Give the signed forces delivered to the deck and base, positive in the load direction. '
     'Retain negative values.'),
    (mixer,'mix','cooling_kW','mixed_C',
     'Two steady water streams mix and lose loss_kW to the surroundings before outlet measurement. '
     'Use density 1 kg/L and heat capacity 4.186 kJ/(kg K). Report outlet temperature and the decrease '
     'of sensible heat flow of the hot stream alone from its inlet to this final temperature.'),
    (alarm,'event','over_min','consequence_K_min',
     'Each row is a separate temperature trace with measurements at zero, min1, min2 and min3 minutes. '
     'Interpolate linearly between consecutive measurements. Report total minutes strictly above threshold '
     'and the integral of the positive temperature excess in kelvin minutes. Stop at min3.'),
    (earth,'earth','truck_hours','round_trips',
     'Bulking increases bank volume by the given percent. The last partly loaded trip counts as a full trip. '
     'Every trip travels the distance route_km outbound at 40 km/h and the same distance at 60 km/h on return. '
     'Allow the stated combined loading and tipping minutes once per round trip. Report fleet hours spent.'),
    (storage,'battery','modules','energy_surplus_kWh',
     'Select the fewest identical modules per island. Each module has the indicated nameplate DC energy and rated '
     'DC discharge power. Apply usable_pct only to energy, then inverter efficiency to both power and energy. '
     'The bank must meet the specified constant AC demand for the full duration even with one module offline. '
     'Report the available AC energy under that outage and its surplus over required energy.')
]


def commission(index,revision):
    method,slug,total,peak,scope=TASKS[index]
    name=slug+str(revision)
    root='/workspace/'+name
    rng=random.Random(920571+131*index)
    if revision not in (0,1):raise ValueError('revision')
    pairs=[method(rng,j) for j in range(7)]
    data=[dict(equipment_id=str(6+j*7).zfill(3),**a) for j,(a,b) in enumerate(pairs)]
    expected=[dict(equipment_id=row['equipment_id'],**b) for row,(a,b) in zip(data,pairs)]
    data.reverse()
    if revision:
        detail='tables/'+slug+'_schedule.csv'
        receipt='review/check.json'
        destination=root+'/deliverables/'+slug+'_R3.zip'
        first=list(data[0])[1::2]
        second=list(data[0])[2::2]
        files={'issued/readings.csv':encode([{k:r[k] for k in ['equipment_id',*first]} for r in data]),
               'issued/limits.csv':encode([{k:r[k] for k in ['equipment_id',*second]} for r in data[2:]+data[:2]])}
        preceding='The prior destination deliverables/'+slug+'_R2.zip is obsolete. '
        source='Join issued/readings.csv and issued/limits.csv by equipment_id. Their orders differ.'
    else:
        detail=slug+'_schedule.csv'
        receipt='check.json'
        destination=root+'/output/'+slug+'.zip'
        files={'issued/readings.csv':encode(data)}
        preceding=''
        source='Use issued/readings.csv.'
    fields=', '.join(expected[0])
    instruction=(
        'You have a Linux project folder at '+root+'. '+source+' Fields ending in _pct are percentages. '
        'Equipment IDs are text. Preserve every leading zero. '+scope+' '+preceding+
        'Deliver a single archive at '+destination+'. It must contain exactly two files. '
        'Write '+detail+' with the columns '+fields+', one row for each equipment_id. '
        'Write '+receipt+' as one JSON object with exactly two keys. The key total is the sum of '+total+
        ' for the project. The key governing is the equipment_id of the highest '+peak+
        ', breaking exact ties by the smallest ID. Carry full precision through all calculations. Use decimal '
        'numbers with absolute error up to 0.001 in the stated units. Do not include an extra parent folder. '
        'Python 3 and the standard library are available. No network or new packages. Reopen the result.')
    return Job(name,root,destination,instruction,files,detail,receipt,expected,total,peak)
