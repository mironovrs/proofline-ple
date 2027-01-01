from fractions import Fraction
import unittest
from pickup import plan


class Commission(unittest.TestCase):
    def test_api(self):
        from pickup import solve
        doc = dict(system='pickup',loads={'A':[5,8],'B':[5,16]},first=['B'],
                   rating_kva=20,xd_pu=.2,dip_pct=25,intercept_s=.4,s_per_pct=.05,max_s=4)
        p = solve(doc)
        self.assertEqual(p['count'],1)
        self.assertEqual(p['steps'][0]['tags'],['A','B'])
        self.assertAlmostEqual(p['steps'][0]['dip'],2400/124)
        for bad in [dict(first=['X']),dict(xd_pu=False),dict(max_seconds=2),dict(max_s='7')]:
            with self.assertRaises(ValueError):
                solve(doc|bad)

    def setUp(self):
        self.terms = dict(source=100,kva=120,dip=20,intercept=1,slope='.1',seconds=3)

    def test_optional_in_first_step(self):
        stages = plan({'A':(8,10),'B':(5,15)},['A'],**self.terms)
        self.assertEqual(stages,[(('A','B'),25,0,20,3)])
        self.assertEqual(len(plan({'A':(8,10),'B':(5,'15.001')},['A'],**self.terms)),2)

    def test_order_matters(self):
        # C needs a growing running base before it can be connected.
        rows = plan({'A':(18,18),'B':(5,9),'C':(14,30)},['A'],**self.terms)
        self.assertEqual([x[0] for x in rows],[('A',),('B',),('C',)])
        self.assertEqual(rows[-1][3],Fraction(3000,153))
        with self.assertRaises(ValueError):
            plan({'A':(18,18),'B':(5,9),'C':(14,30)},['C'],**self.terms)

    def test_smooth_and_recover(self):
        loads = {'B':(8,10),'A':(6,9),'C':(10,13)}
        q = plan(loads,[],**self.terms)
        self.assertEqual(q[0][0],('C',))
        self.assertLess(max(v[3] for v in q),15)
        with self.assertRaises(ValueError):
            plan(loads,[],**(self.terms|dict(kva=23)))
        with self.assertRaises(ValueError):
            plan(loads,[],**(self.terms|dict(seconds=1)))
