import csv
import io
import json
import math
import unittest
import zipfile

from commissions import TASKS,commission,encode
from commissions_check import assess,expected


def bundle(job,rows,summary):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as archive:
        archive.writestr(job.detail,encode(rows))
        archive.writestr(job.receipt,json.dumps(summary))
    return b.getvalue()


def read(job):
    grouped={}
    for s in job.files.values():
        for r in csv.DictReader(io.StringIO(s.decode('utf-8'))):
            data=grouped.setdefault(r.pop('equipment_id'),{})
            if data.keys()&r.keys():raise ValueError('repeated field')
            data.update({k:float(v) for k,v in r.items()})
    return grouped


def integral(x,y):
    # Find all crossing events, then integrate only positive subintervals.
    times=[0,x['min1'],x['min2'],x['min3']]
    above=[x['T%d_C'%k]-x['threshold_C'] for k in range(4)]
    total=cost=0.
    for t,u,a,b in zip(times,times[1:],above,above[1:]):
        segments=[(t,a),(u,b)]
        if a*b<0:segments.insert(1,(t-a*(u-t)/(b-a),0.))
        for (t1,y1),(t2,y2) in zip(segments,segments[1:]):
            if y1+y2>0:
                total+=t2-t1
                cost+=(t2-t1)*(y1+y2)/2
    return abs(total-y['over_min'])<1.e-9 and abs(cost-y['consequence_K_min'])<1.e-9


def check(family,x,y):
    def eq(a,b):return math.isclose(a,b,abs_tol=1.e-9,rel_tol=1.e-10)
    if family=='pump':
        shaft=y['electric_kW']*1.e3*x['drive_pct']*.01*x['pump_pct']*.01
        return eq(shaft,x['flow_L_s']*x['rise_kPa']) and eq(y['annual_kWh']/x['hours'],y['electric_kW'])
    if family=='branch':
        phi=math.acos(x['pf_pct']/100)
        I=y['current_A']
        line=x['line_V']
        z=(x['R_mohm_km']+1j*x['X_mohm_km'])*x['length_m']/1.e6
        drop=math.sqrt(3)*(I*complex(math.cos(phi),-math.sin(phi))*z).real
        return (eq(drop,y['drop_V']) and eq(drop/line,y['drop_pct']/100)
                and eq(math.sqrt(3)*line*I*math.cos(phi),x['input_kW']*1000))
    if family=='filter':
        count=y['cassettes']-1
        air=x['air_m3_s']/(x['face_limit_cm_s']/100*x['area_dm2']/100)
        dust=x['dust_g_day']*x['cycle_days']/x['capacity_g']
        return (count-1+1.e-10<max(air,dust)<=count+1.e-10
            and eq(y['face_m_s']*count*x['area_dm2']/100,x['air_m3_s'])
            and eq(y['dust_per_g']*count,x['dust_g_day']*x['cycle_days']))
    if family=='support':
        h=x['height_m']+x['extension_m']
        a,b=x['at_base_kN_m'],x['at_top_kN_m']
        edge=x['edge_kN']
        return (eq(y['deck_kN']+y['base_kN'],h*(a+b)/2+edge)
            and eq(y['deck_kN']*x['height_m'],(a+2*b)*h*h/6+edge*h))
    if family=='mix':
        cold=x['cold_L_s']*(y['mixed_C']-x['cold_C'])*4.186
        hot=x['hot_L_s']*(x['hot_C']-y['mixed_C'])*4.186
        return eq(hot-cold,x['loss_kW']) and eq(hot,y['cooling_kW'])
    if family=='event':return integral(x,y)
    if family=='earth':
        loose=x['bank_m3']*(1+x['bulking_pct']/100)
        count=loose/x['truck_m3']
        per=60*x['route_km']/24+x['load_tip_min']
        return (eq(y['loose_m3'],loose) and y['round_trips']-1+1.e-10<count<=y['round_trips']+1.e-10
                and eq(y['truck_hours']*60,per*y['round_trips']))
    if family=='battery':
        count=y['modules']-1
        demand=x['load_kW']*100/x['inverter_pct']
        energy=demand*x['duration_h']
        each=x['module_kWh']*x['usable_pct']/100
        return (count-1+1.e-10<max(demand/x['module_kW'],energy/each)<=count+1.e-10
            and eq(y['usable_kWh'],count*each*x['inverter_pct']/100)
            and eq(y['energy_surplus_kWh'],y['usable_kWh']-x['load_kW']*x['duration_h']))
    raise ValueError(family)


class Commissions(unittest.TestCase):
    def test_records(self):
        for i,(_,tag,*_) in enumerate(TASKS):
            a,b=commission(i,0),commission(i,1)
            self.assertEqual(read(a),read(b))
            self.assertEqual(a.reference,b.reference)
            for x in a.reference:
                with self.subTest(tag,equipment=x['equipment_id']):
                    self.assertTrue(check(tag,read(a)[x['equipment_id']],x))

    def test_measurement(self):
        for i in range(len(TASKS)):
            for rev in (0,1):
                job=commission(i,rev)
                good=expected(job)
                def score(rows=job.reference,summary=good):
                    return assess(job,bundle(job,rows,summary))
                self.assertEqual(score()['pass'],1)
                self.assertEqual(score(job.reference[::-1])['pass'],1)
                self.assertEqual(score(job.reference[:-1])['ids'],0)
                self.assertEqual(score(job.reference+job.reference[:1])['ids'],0)
                wrong=[dict(r) for r in job.reference]
                wrong[0][job.total]+=2.
                wrong[1][job.total]-=2.
                altered=score(wrong)
                self.assertEqual(altered['summary'],1)
                self.assertEqual(altered['numbers'],0)
                self.assertEqual(altered['pass'],0)
                self.assertEqual(score(summary=dict(good,governing='000'))['pass'],0)
                self.assertEqual(assess(job,b'empty')['readable'],0)
