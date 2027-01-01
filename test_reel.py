from math import pi,exp
import unittest
from pull_audit import Event,manufacturing,envelope


def study(events,d=.05,w=.05,eye=12000,side=500):
    return envelope(events,90,6,eye,side,d,w)


class Reel(unittest.TestCase):
    def test_explicit(self):
        for label in ('+/- 2.5 percent','±2.5%','+ / − 2.5 %'):
            s='Weights and diameters are nominal and subject to manufacturing tolerances of '+label+'.'
            self.assertEqual(manufacturing(s),.025)
            self.assertIsNone(manufacturing(s+s))
            self.assertIsNone(manufacturing(s.replace('and diameters','')))
            self.assertIsNone(manufacturing(s.replace('and diameters','have been fixed. Diameters')))

    def test_interior_jam(self):
        q=study([Event(100,0,0,.2,1.2,3.26)],d=.18)
        self.assertLess(3.26/1.18,2.8)
        self.assertGreater(3.26/.82,3.2)
        self.assertAlmostEqual(3.26/q['jam_at'],3.)
        self.assertEqual(q['status'],'jam')
        self.assertIsNone(q['tension'])
        self.assertEqual(study([Event(100,0,0,.20,1.1,3.36)])['status'],'jam')
        self.assertEqual(study([Event(100,0,0,.2,1.1,3.27,30.)])['status'],'fill, jam')

    def test_triangular(self):
        q=study([Event(40,0,0,.4,1.1,2.77),Event(0,pi/2,4,.4,1.1,2.77)],d=.004,w=.07)
        wc=(1-(2.77/1.004-1)**-2)**-.5
        t=(90+40*.4*6*1.07*wc)*exp(.4*pi/2*wc)
        self.assertAlmostEqual(q['tension'],t)
        self.assertAlmostEqual(q['side'],t*wc/8)
        self.assertEqual(q['direction'],'can reverse')
        self.assertEqual(study([Event(10,0,0,.4,1.1,2.75)],d=.01)['status'],'fill')

    def test_direction(self):
        a,b,c=Event(100,0,0,.26,31/27,4),Event(0,pi/2,3,.12,1,0),Event(115,0,0,.26,1,0)
        self.assertEqual(study([a,b,c])['direction'],'can reverse')
        self.assertEqual(study([a,b,a])['direction'],'tie')
        self.assertEqual(study([a,b,c,c])['direction'],'retained')
        self.assertEqual(study([a,b,c],d=0.)['direction'],'retained')
        self.assertEqual(study([a,b,c],side=20,eye=350)['status'],'bearing, eye')
        with self.assertRaises(ValueError):study([a,b],d=1)

    def test_cradled_and_tray(self):
        q=study([Event(0,pi/2,3,.24,1.1,4),Event(30,0,0,.12,1,0)])
        wc=1+4/(3*(4/1.05-1)**2)
        bend=90*exp(.24*wc*pi/2)
        self.assertAlmostEqual(q['tension'],bend+30*.12*6*1.05)
        self.assertAlmostEqual(q['side'],bend*(3*wc-2)/9)
        self.assertEqual(q['direction'],'retained')
        self.assertAlmostEqual(q['fill'],300*1.05**2/16)
        self.assertEqual(study([Event(30,0,0,.12,1.,0)])['fill'],0.)
