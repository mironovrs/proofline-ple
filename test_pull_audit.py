from types import SimpleNamespace as NS
from math import exp,pi
import unittest
from pull_audit import Event,Way,force,drag_limit,review


class Pull(unittest.TestCase):
    def setUp(self):
        self.p=NS(site=NS(vertical=36,tray=24,rigid=36,sweep=25,turn_total=270),eyelimit=5000,side=450,factor=.006,feed=95,conduits={('CE',4):(4.2,4)},
                  drag={'CE':.26,'tray':.10})
        self.wire=NS(od=1,weight=2,mils=325000,min_radius=1.5)
        self.job=NS(building=False)
        self.ways=[Way('CE',4,((0,0),(90,0),(90,125)))]
        self.g=31/27

    def test_expanded(self):
        events=[Event(0,pi/2,4,.28,1.1,3.8),Event(30,0,0,.24,1.06,4),Event(0,pi/4,22,.20,1.05,4)]
        t1=100*exp(1.1*.28*pi/2)
        t2=(t1+3*30*.24*1.06)*exp(.20*1.05*pi/4)
        t2b,peak=force(events,100,3)
        self.assertAlmostEqual(t2b,t2)
        self.assertAlmostEqual(peak,max(t1*1.3/12,t2*1.15/(3*22)))

    def test_limit(self):
        events=[Event(25,0,0,.4,1.,4.)]
        lo,hi=drag_limit(events,100,3,140,200)
        self.assertLessEqual(lo,4/3)
        self.assertGreaterEqual(hi,4/3)
        self.assertLess(hi-lo,1.e-7)
        self.assertEqual(drag_limit(events,100,3,160,200),(2.,None))
        with self.assertRaises(ValueError):drag_limit(events,100,3,115,200)

    def test_reconstruct(self):
        link=exp(.26*self.g*pi/2)
        t=((95*link+90*6*.26*self.g)*link+125*6*.26*self.g)*link
        s=t*(3*self.g-2)/9
        pair=('wire','START','END',215,t,s,4,18.75)
        items=review(self.p,self.job,self.wire,self.ways,[],[pair])
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]['bends'],3)
        for mod in [dict(i=4,v=t+1),dict(i=3,v=218),dict(i=6,v=5)]:
            row=list(pair)
            row[mod['i']]=mod['v']
            with self.assertRaises(ValueError):
                review(self.p,self.job,self.wire,self.ways,[],[row])
        for node in [('M1','MH',90,0),('M1','MH',88,4)]:
            with self.assertRaises(ValueError):review(self.p,self.job,self.wire,self.ways,[node],[pair])

    def test_tangent(self):
        ways=[Way('CE',4,((0,0),(10,0),(10,65)))]
        with self.assertRaisesRegex(ValueError,'tangent'):
            review(self.p,self.job,self.wire,ways,[],[('L','START','END',75,0,0,0,0)])
