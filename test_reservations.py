"""Tiny single-workface scheduling examples with explicit tariffs."""
import unittest
from types import SimpleNamespace
from reservations import bounds, ledger, shifted, offsets, retained, batches, excess, improve


class Bookings(unittest.TestCase):
    def setUp(self):
        self.p={'s':SimpleNamespace(rent=30)}
        self.d={'units':('s',),'earliest':0}
        self.l=dict(due=120,clean_due=35,hold_due=100,exceptions={0:42,1:58},
                    meter=100,rates=(1,3),supplemental=0,shift_price=10)

    def test_supply_intersection(self):
        k=('x','FILL')
        events={k:(19,29,self.d)}
        work={k:dict(draw=100)}
        offers=[]
        for x in offsets(events,{k},work,self.l,-1,2,ticks=60):
            try:w,s,r,c=ledger(shifted(events,{k},x),work,self.p,self.l)
            except ValueError:continue
            offers.append(x)
            self.assertEqual(len(s),2)
            self.assertAlmostEqual(w[1],58)
        self.assertEqual(offers,[.8])

    def test_single_workface(self):
        f=('q','FINAL_FILL')
        events={('p','HYDRO'):(1,4,None),('q','HOLD'):(2,10,None),f:(3,8,self.d)}
        with self.assertRaises(ValueError):ledger(events,{},self.p,self.l)
        events[f]=(11,16,self.d)
        self.assertEqual(bounds(events,{f},self.l),(-1,0))
        with self.assertRaises(ValueError):bounds(events,{('p','HYDRO')},self.l)

    def test_booking_cuts_a_shift(self):
        d=self.d
        events={('p','INITIAL_FLUSH'):(11,12,d),('p','PASSIVATE'):(12,13,d),
                ('p','HOLD'):(13,23,None),('p','FINAL_FILL'):(24,25,d)}
        work={k:dict(draw=0) for k in events}
        before=sum(ledger(events,work,self.p,self.l)[-1].values())
        plan,_,price,stats=improve(events,work,self.p,self.l)
        self.assertLess(sum(price.values()),before)
        self.assertLessEqual(plan['p','FINAL_FILL'][1],25)
        self.assertGreaterEqual(retained(plan,'p'),10)
        self.assertGreater(stats[-1],0)

    def test_batch_while_other_circuit_is_holding(self):
        d=self.d
        events={('p','PASSIVATE'):(10,11,d),('p','HOLD'):(11,26,None),
                ('q','PASSIVATE'):(18,19,d),('q','HOLD'):(19,34,None),
                ('p','FINAL_FILL'):(34,35,d),('q','FINAL_FILL'):(35,36,d)}
        work={k:dict(draw=0) for k in events}
        groups={cid:dict(hold_max=17) for cid in 'pq'}
        self.assertEqual(excess(events,groups),6.)
        plan,_,cost,n=batches(events,groups,work,self.p,self.l)
        self.assertGreater(n,0)
        self.assertEqual(excess(plan,groups),0)
        self.assertLess(plan['p','FINAL_FILL'][0],34)
        for cid in groups:
            self.assertGreaterEqual(retained(plan,cid),15)
        self.assertEqual(cost['attended_shifts'],30)

    def test_infeasible_dwell_no_false_solution(self):
        d=self.d
        events={('a','PASSIVATE'):(10,11,d),('a','HOLD'):(11,26,None),('a','FINAL_FILL'):(34,35,d)}
        g={'a':dict(hold_max=14)}
        plan,_,_,n=batches(events,g,{k:dict(draw=1) for k in events},self.p,self.l)
        self.assertEqual(plan,events)
        self.assertGreater(excess(plan,g),0)
        self.assertEqual(n,0)
