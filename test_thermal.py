"""Independent limits on synthetic networks. No project records are needed."""
import math
import random
from types import SimpleNamespace as NS
import unittest
from cables import heat,thermal_headroom,partitions


class DuctTests(unittest.TestCase):
    def test_partitions(self):
        for counts in [(2,2),(1,3),(2,1,1),(3,2,1)]:
            legal=list(partitions(tuple(range(7)),counts))
            expect=math.perm(7,sum(counts))//math.prod(map(math.factorial,counts))
            self.assertEqual(len(legal),expect)
            self.assertEqual(len(set(legal)),expect)
            for x in legal:
                self.assertEqual(sum(counts),len(set(sum(x,()))))

    def test_thermal_threshold(self):
        rng=random.Random(277)
        for _ in range(120):
            bank=NS(inside=4.,outside=4.5,L=rng.uniform(30,55),db=19.)
            p=NS(banks={'K':bank},rhoi=3.,rhop=5.,air=.4,rho=rng.uniform(.7,1.3),enc=.6)
            c=NS(ambient=rng.uniform(10,38),ccc=3,install='',bank='K',cap=75)
            w=NS(hot=rng.uniform(.00015,.0005),area=90000,od=.55,table=(400.,500.))
            measured=rng.uniform(1,18)
            th=heat(p,c,w,rise=measured)
            sets=rng.randint(1,4)
            c.current=sets*min(th,500)*rng.uniform(.7,.99)
            o=NS(line=c,phase=w,sets=sets,rise=measured,thermal=th)
            # Direct heat balance in terms of sums of log ratios and W/m.
            r=(p.rhoi*math.log(.55/.3)+p.rhop*math.log(4.5/4.)+
               p.rho*math.log(19/4.5)+p.enc*math.log(4*bank.L/19))/math.tau+p.air
            def resid(scale):
                return c.ambient+measured*scale**2+3*w.hot*(c.current/sets)**2*r-90
            alpha=thermal_headroom(p,o)
            self.assertGreater(alpha,1.)
            self.assertLess(resid(alpha-.00001),0)
            self.assertGreater(resid(alpha+.00001),0)
            self.assertAlmostEqual(resid(alpha),0.,10)
