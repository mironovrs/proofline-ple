from fractions import Fraction as F
import itertools
from random import Random
import unittest

from price_range import Run,measure,summarize


class Sensitivity(unittest.TestCase):
    def test_orders_and_judges(self):
        def draw():
            c=r.randrange(40)
            return Run(c+r.randrange(40),c,r.randrange(1,10),tuple(F(r.randrange(21),20) for _ in range(2)))
        def total(rows,prices):
            c,i,o=prices
            return sum(c*x.cached+i*(x.prompt-x.cached)+o*x.output for x in rows)
        r=Random(37204)
        for _ in range(60):
            pairs=[(draw(),draw())for i in range(5)]
            before,after=zip(*pairs)
            v=measure(pairs)
            ratios=[F(total(after,t),total(before,t))
                    for t in itertools.combinations_with_replacement(range(6),3) if t[-1]]
            self.assertEqual((min(ratios),max(ratios)),v[3:5])
            gains=[sum(b.grade[i]-a.grade[i] for (a,b),i in zip(pairs,which))/len(pairs)
                   for which in itertools.product((0,1),repeat=len(pairs))]
            self.assertEqual((min(gains),max(gains)),v[-2:])

    def test_family(self):
        a,b=Run(5,3,1,(F(1),)),Run(5,3,2,(F(0),))
        result=summarize('M','local',{'a':[(a,b),(a,b)],'b':[(b,a),(b,a)]})
        self.assertEqual(float(result['score_low']),0)
        self.assertEqual(float(result['drop_score_high']),1)
        self.assertEqual(float(result['drop_ratio_low']),.5)
        self.assertEqual(float(result['drop_ratio_high']),2.)

    def test_undefined(self):
        with self.assertRaises(ValueError):measure([])
        good=Run(10,9,1,(F(1),))
        for bad in (Run(1,2,1,(0,)),Run(1,0,0,(1,)),Run(1,0,1,(F(11,10),))):
            with self.assertRaises(ValueError):measure([(bad,good)])
