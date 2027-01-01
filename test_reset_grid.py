import unittest
import numpy as np
from reset_grid import Cuts,Trade


class SplitTests(unittest.TestCase):
    def test_endpoints_repeats_and_negative_peaks(self):
        w=np.array([40.,-6.,40.,1.,0.])
        f=np.array([60.,40.,-9.,2.])
        o=np.array([0.,1.,30.])
        model=Cuts(w,f,o)
        fi,oi=model.settings(-9.)
        profile=-np.maximum(fi[:,None],w[None,:]+oi[:,None])**2-3.
        area=model.combine(profile)
        peak=model.combine(profile,True)
        mixed=-np.maximum(f[:,None,None],w+o[:,None])**2-3.
        np.testing.assert_array_equal(area,mixed.sum(-1))
        np.testing.assert_array_equal(peak,mixed.max(-1))
        np.testing.assert_array_equal(model.event(-6.,profile[:,1]),mixed[:,:,1])
        np.testing.assert_array_equal(model.k,[[5,5,3],[5,3,3],[0,0,0],[3,3,0]])

    def test_full_sensor_has_priority(self):
        cuts=Cuts([.1],[.3,.4],[.2])
        self.assertEqual(cuts.k[0,0],0)  # .1+.2 is slightly greater than .3
        trade=Trade(cuts,np.array([[100.],[92.]]),np.array([[.91],[.91]]),np.array([[.90],[.91]]))
        self.assertEqual(trade.select(.10,1)[0].item(),0)
        self.assertEqual(trade.select(.08,1)[0].item(),1)

    def test_unavailable_banks(self):
        with self.assertRaises(ValueError):Cuts([],[-4.],[1.])
        with self.assertRaises(ValueError):Cuts([1.],[2.],[-1.])
        cuts=Cuts([0.],[1.],[2.])
        with self.assertRaises(ValueError):cuts.combine([[3.]])
        with self.assertRaises(ValueError):cuts.combine([[1.],[float('nan')]])
        with self.assertRaises(ValueError):cuts.settings(2.)
        with self.assertRaises(ValueError):cuts.event(1.,[2.])
