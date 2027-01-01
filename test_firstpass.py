from fractions import Fraction as F
import unittest
from firstpass import Window,envelope,first,margin,whole


class Hitting(unittest.TestCase):
    def test_premature_peak(self):
        # The early pulse can reach 4 or undershoot. The later one always reaches it.
        q=first([0,2,4,10],[0,2,0,6],[0,6,0,6],4)
        self.assertTrue(q.certain)
        self.assertEqual(q.windows,(Window(F(4,3),2),Window(8,8)))
        self.assertFalse(q.intersects(3,6))
        self.assertTrue(q.intersects(2,2))
        self.assertTrue(q.all_in(1,8))
        self.assertFalse(q.all_in(2,8))

    def test_plateau(self):
        q=first([0,1,2,3],[1,2,3,4],[1,3,3,7],3)
        self.assertEqual(q.windows,(Window(1,1),Window(2,2)))
        q=first([0,1,2,3],[1,2,3,4],[1,3,4,7],3)
        self.assertEqual(q.windows,(Window(1,2),))

    def test_censoring(self):
        q=envelope([4,8],[4,3],4,1)
        self.assertTrue(q.starts_above and q.may_miss)
        self.assertFalse(q.certain)
        self.assertFalse(q.all_in(0,100))
        with self.assertRaises(ValueError):q.range_if_certain()
        absent=envelope([4,8],[1,2],4,1)
        self.assertTrue(absent.may_miss)
        self.assertFalse(absent.windows)
        q=envelope([4,8],[4,2],4,0)
        self.assertEqual(q.range_if_certain(),(4,4))

    def test_temperature_and_deadline(self):
        t=[0,5,8,10]
        y=[0,30,10,40]
        lower,upper=envelope(t,y,35,1).range_if_certain()
        self.assertEqual((lower,upper),(F(48,5),F(146,15)))
        self.assertEqual(margin(t,y,35,9),5)
        self.assertEqual(margin(t,y,35,9.5),F(5,2))
        self.assertEqual(whole(F(19,2)),10)
        for t,y in [([1,1],[0,2]),([0,1],[1,float('nan')]),([1],[0])]:
            with self.assertRaises(ValueError):envelope(t,y,1,.1)
