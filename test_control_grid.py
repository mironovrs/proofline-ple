"""Independent limits and adverse interaction cases, in local physical units."""
import unittest
from types import SimpleNamespace as NS
import numpy as np
from control_grid import CUBE, CENTRE, screen, settings, perturbed, salt_targets, reduced


class Controls(unittest.TestCase):
    def test_pump_stage(self):
        from control_grid import breakpoints,secondary
        x=breakpoints(3,6,400.,1550.,3160.)
        # Two running pumps and four cells switch at Q=2400.
        self.assertTrue({2399.99,2400.,2400.01}<=set(x))
        self.assertTrue((x*.995>=1550.).all() and (x*1.005<=3160.).all())
        self.assertEqual(len(breakpoints(2,4,230.,599.,601.)),0)
        first=settings(1800.,57.,3.,1550.,3160.,20.)
        nexts=secondary(first,1800.,57.,3.,3,6,400.,1550.,3160.,54.,102.,82.)
        self.assertTrue(len(nexts))
        self.assertFalse(set(map(tuple,first))&set(map(tuple,nexts)))
        self.assertEqual(len(set(map(tuple,nexts))),len(nexts))

    def test_interaction(self):
        flow,offset,co=perturbed(200,2,4.0)
        self.assertEqual(len(set(zip(flow,offset,co))),27)
        self.assertEqual((flow[CENTRE],offset[CENTRE],co[CENTRE]),(200.,2.,4.))
        ratio=.94+.04*(flow<200)+.04*(offset>2)
        r=NS(exceed={'kw':ratio},worst=ratio,annual=np.zeros((27,4)),demand=ratio*100,index=9-co)
        s=screen(r,300,100,4)
        self.assertEqual((s.passed,s.joint_only,s.one_at_time),(24,3,0))
        self.assertAlmostEqual(s.power,-2.)
        self.assertAlmostEqual(s.psi,.98)
        r.worst=ratio+.1
        with self.assertRaises(ValueError):screen(r,300,100,4)

    def test_extreme_flow_caps(self):
        pts=settings(207.1,70.,.1,197,208,3.257)
        self.assertTrue(len(pts))
        self.assertGreaterEqual(pts[:,0].min()*.995,197.)
        self.assertLessEqual(pts[:,0].max()*1.005,208.)
        self.assertLessEqual(pts[:,2].max(),3.257)
        self.assertEqual(len(settings(100,50,5,100,100,10)),0)
        def cap(x):return np.where(x==200,3.,4.2)
        out=salt_targets(np.array([204.,200.,200.]),cap)
        np.testing.assert_allclose(out,[4.179,2.979,2.979])

    def test_staged_failure_between_corners(self):
        class Device:
            def __call__(self,Q,F,O,C):
                return NS(worst=np.where((O==2)&(Q==200),1.01,.70))
        x=np.array([[200,60,2],[199,60,3]],float)
        co=np.array([2.5,2.9])
        self.assertEqual(reduced(x,co,Device()).tolist(),[False,True])
        self.assertEqual(reduced(x,co,Device(),1).tolist(),[False,True])

    def test_monotonicity_reduction(self):
        policy=lambda x:4.7-np.sin(x*.2)*.025
        def meter(Q,F,O,C):
            salt=C/policy(Q)
            evaporation=Q*(9-O)*.0004
            drift=.003*F
            water=evaporation+np.maximum(drift,evaporation/(C-1))
            return NS(worst=np.maximum.reduce([salt,water/.735,Q/210]))
        pts=settings(203.,55.,1.5,170.,220.,6.)
        cap=salt_targets(pts[:,0],policy)
        result=reduced(pts,cap,meter)
        exact=[]
        for (q,f,o),c in zip(pts,cap):
            water,reset,ratio=perturbed(q,o,c)
            exact.append(meter(water,f,reset,ratio).worst.max()<=1+1.e-8)
        self.assertTrue(any(exact) and not all(exact))
        self.assertEqual(result.tolist(),exact)


if __name__=='__main__':unittest.main()
