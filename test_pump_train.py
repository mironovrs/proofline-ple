from unittest import TestCase
from pump_train import solve


class Window(TestCase):
    def setUp(self):
        unit=dict(curve=[[20,75],[90,30],[120,20]],kw=13,hose=[4,60,1,5,.0001])
        self.doc=dict(system='pump',banks={'supply':[3,140,1,15,.00012],'rack':[2,5,4,0,.0001]},
                      pumps={'L':unit,'R':unit},nu=1.1e-5,static=8,kw=26,speed=.6,
                      scale=10,screen=[4,90],losses=[[4,80,9]],usable=.95)

    def test_duty(self):
        ans=solve(self.doc)
        self.assertEqual(ans['limits']['sets_within_power'],3)
        self.assertEqual(len(ans['bands']),3)
        best=ans['bands'][0]
        self.assertEqual(best['last_gpm'],120)
        self.assertEqual(best['slowest'],'rack')
        self.assertGreaterEqual(best['v_low_fps'],.6)
        self.assertEqual(best['next_rejection'],'component 1')
        self.assertEqual(best['fleet'],('L','R'))
        self.assertLess(best['head_needed_ft'],.95*best['head_at_high_ft'])
        self.assertEqual(solve(dict(self.doc,kw=12))['assessment']['status'],'review')

    def test_invalid(self):
        for arg in (dict(speed=0),dict(kw=False),dict(static=-10),dict(scale=.5),dict(tolerance=.1),
                    dict(screen=[10,0]),dict(losses=[[4,-30,20]]),dict(banks={'x':[3,15,.5,1,.05]})):
            with self.assertRaises(ValueError):solve({**self.doc,**arg})
