"""Synthetic criterion revisions, station degeneracy and survey conflicts."""
from types import SimpleNamespace as Record
import unittest

from wall_criteria import compare_register, method, minimum, scan, station_audit


RULES = """Project P
Use the term (2 Ec I) + 1.4 h / (G A) in the denominator.
Pier drift must not exceed h / 360.
Record relative change between L2 and L3 in the reaction of wall line S1
under scenario A7, which must not exceed 3 %.
Level L2 is the level at which the submitted quantities are obtained.
Use station fractions 0.1, 0.5, 0.8 of the line.
The values must agree within 8 % or 20 plf / 3 kips / 0.03 in, whichever is larger."""


class Limits(unittest.TestCase):
    def test_change_rule(self):
        c = method(RULES)
        self.assertEqual((c.line,c.case,c.shear,c.drift,c.change),('S1','A7',1.4,360,3))
        self.assertTrue(c.within(-108,-100,'kip'))
        self.assertFalse(c.within(-108.001,-100,'kip'))
        self.assertTrue(c.within(3,0,'kip'))
        self.assertFalse(c.within(0.031,0,'in'))
        self.assertFalse(c.within(float('nan'),0,'in'))
        self.assertEqual(minimum('With a minimum of four per panel.'),4)
        self.assertEqual(minimum('With a minimum of 6 per panel.'),6)
        for amended in (RULES.replace('0.5','0.9'), RULES.replace('Level L2','Level L3'),
                        RULES+RULES.replace('h / 360','h / 480')):
            with self.assertRaises(ValueError):
                method(amended)

    def test_panel_extent(self):
        p = Record(scan=('Typical parapet\nThe top of panel is 14 ft. '
                         'Between x = 5 ft and x = 13 ft on the north elevation '
                         'the top of panel is 19 ft.'),
                   panels={i:Record(a=a,b=b,side='N3',top=t)
                           for i,(a,b,t) in enumerate([(0,5,14),(5,9,19),(9,13,19),(13,15,14)])})
        self.assertEqual(scan(p),14)
        p.panels[1].top=14
        with self.assertRaisesRegex(ValueError, 'elevation'):
            scan(p)
        p.panels[1].top=19
        p.panels[1].a=5.1
        with self.assertRaisesRegex(ValueError, 'extent'):
            scan(p)

    def test_required_register(self):
        header='document clause requirement value units items'.split()
        rows=[('letter','b','load factor','0.83','-','wind')]
        compare_register([header,*rows],rows)
        with self.assertRaises(ValueError):
            compare_register([header],rows)
        with self.assertRaises(ValueError):
            compare_register([header,['letter','c',*rows[0][2:]]],rows)

    def test_both_neighbors(self):
        import numpy as np
        c=method(RULES)
        wall=Record(axis=0,start=(0,0),end=(4,0),cross=0.)
        points=np.array([[.5,.5],[1.5,.5],[2.5,.5],[3.5,.5]])
        grid=Record(h=1.,centres=points,stations={('S1',x):i for x,i in zip(c.points,[0,1,3])})
        forces=np.array([[1.,-1.],[.012,-.103],[.046,.10],[1.,-1.]])
        p=Record(lines={'S1':wall},method=c,cases=['A7','A9'])
        trial=Record(model=grid,stress=forces)
        total,changed,(gap,where)=station_audit(p,trial)
        self.assertEqual((total,changed,where),(2,1,'A7 on S1 at 0.5'))
        self.assertAlmostEqual(gap,34.)
        grid.stations['S1',.5]=2
        with self.assertRaisesRegex(ValueError,'convention'):
            station_audit(p,trial)
