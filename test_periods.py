"""Synthetic tests of half-open occupancy and shared procurement."""
import math
import random
from types import SimpleNamespace
import unittest
from circuits import ledger,split_time,stages
from periods import optimize


class CalendarTests(unittest.TestCase):
    def setUp(self):
        self.l=dict(meter=3000,supplemental=1200,rates=(3.,15.),exceptions={3:1000},
                    shift_price=150,metals={},ph_range=[6,9],temp=100,cap=30000,
                    haul=40,discharge=2,clean_due=120,hold_due=200,due=240)
        self.p={'A':SimpleNamespace(rent=600),'B':SimpleNamespace(rent=800)}
        self.d=dict(units=('A',),flow=10,required=20,available=30,earliest=0,power=20)

    def test_calendar_boundaries(self):
        self.assertEqual(list(split_time(12,24,12)),[(1,1.)])
        self.assertEqual(list(split_time(23,25,24)),[(0,.5),(1,.5)])
        rng=random.Random(51)
        for _ in range(300):
            a=rng.uniform(0,400)
            b=a+rng.uniform(.1,50)
            self.assertAlmostEqual(math.fsum(f for i,f in split_time(a,b,24)),1)

    def test_no_double_charge(self):
        a,b,c=('A','X'),('B','X'),('C','HOLD')
        work={a:dict(draw=1700),b:dict(draw=1400)}
        water,shifts,rentals,cost=ledger({a:(20,22,self.d),b:(22,24,self.d),c:(20,49,None)},work,self.p,self.l)
        self.assertEqual(cost,dict(skid_rental=600,attended_shifts=150,water=10.5))
        self.assertEqual(water,{0:3100})
        self.assertEqual(shifts,{1:4.})
        work[b]['draw']=2600
        with self.assertRaises(ValueError):ledger({a:(20,22,self.d),b:(22,24,self.d)},work,self.p,self.l)

    def test_lookahead(self):
        groups={i:dict(volume=v,system=v+20,n=3,accepted=True,hold=30,metals={},spentph=7.5,hydro=1,
                       options=[self.d],duty=self.d) for i,v in zip('pq',[160.,120.])}
        c=dict(ph=7.4,temperature=68,contact=3.,circulate=.5)
        order,work=stages(groups,c,self.l)
        self.assertEqual(sum(r['draw']-r['waste'] for r in work.values()),sum(g['system'] for g in groups.values()))
        events={}
        for i,k in enumerate(order):
            t=24*i
            for stage in ['INITIAL_FLUSH','CHEM_CLEAN','DRAIN_RINSE','PASSIVATE']:
                events[k,stage]=(t,t+3,self.d)
                t+=3
            events[k,'HOLD']=(t,t+30,None)
            events[k,'FINAL_FILL']=(100+3*i,103+3*i,self.d)
        water,_,_,cost=ledger(events,work,self.p,self.l)
        cost.update(haul=0,discharge=sum(x['waste'] for x in work.values())*self.l['discharge']/1000)
        final=optimize(groups,c,self.l,self.p,(events,work,water,cost,0))
        self.assertLess(sum(final[3].values()),sum(cost.values()))
        self.assertLessEqual(groups['p']['comparisons'][1][1],106)
        self.assertEqual(set(events),set(final[0]))
        self.assertGreaterEqual(final[0]['q','DRAIN_RINSE'][0],final[0]['p','DRAIN_RINSE'][1])

    def test_workface_and_retained_volume(self):
        groups={k:dict(volume=v,system=v+20,n=n,accepted=True,metals={},spentph=7.5)
                for k,v,n in [('aa',150,1),('bb',120,2),('cc',90,1)]}
        order,work=stages(groups,dict(ph=7.5,temperature=80),self.l)
        self.assertIsNone(groups['aa']['outlet'])
        self.assertIsNone(groups['bb']['inlet'])
        self.assertEqual(groups['cc']['inlet'],'bb')
        self.assertEqual(sum(r['draw']-r['waste'] for r in work.values()),sum(g['system'] for g in groups.values()))
        for r in work.values():
            self.assertGreaterEqual(min(r['draw'],r['waste']),0)
        with self.assertRaisesRegex(ValueError,'overlap'):
            ledger({('aa','CHEM_CLEAN'):(0,3,self.d),('bb','INITIAL_FLUSH'):(2,4,self.d)},work,self.p,self.l)
