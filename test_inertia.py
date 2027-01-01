from unittest import TestCase
import numpy as np

from membrane import Mesh
from inertia import integrate


class Weighted(TestCase):
    def setUp(self):
        self.m=Mesh(4.,4.,4.,lambda x,y:np.zeros_like(x,int),origin=(110.,-22.))

    def test_area(self):
        a=integrate(self.m,3,[],[])
        np.testing.assert_array_equal(a.weight,np.full(4,12.))
        self.assertEqual(a.centre,(112.,-20.))
        self.assertAlmostEqual(a.polar,128.)
        # A uniformly weighted square transmits a unit moment with
        # horizontal corner components of magnitude 1/(4*side).
        np.testing.assert_allclose(abs(a.unit_couple),np.full(8,1/16))

    def test_true_position(self):
        a=integrate(self.m,0,[],[(111.,-20.,6.),(113.,-20.,6.)])
        self.assertEqual(a.centre,(112.,-20.))
        self.assertAlmostEqual(a.polar,12.)
        self.assertEqual(a.off_grid,2)
        np.testing.assert_allclose(a.weight,np.full(4,3.))
        np.testing.assert_allclose(a.unit_couple[::2],0,atol=1.e-12)
        np.testing.assert_allclose(a.unit_couple[1::2],[-1/8,1/8,-1/8,1/8])

    def test_strip(self):
        a=integrate(self.m,0,[([0,1],3)],[])
        self.assertAlmostEqual(a.polar,16.)
        np.testing.assert_allclose(a.unit_couple,[0,-.25,0,.25,0,0,0,0],atol=1.e-12)
        self.assertRaises(ValueError,integrate,self.m,0,[([0,3],3)],[])
        self.assertRaises(ValueError,integrate,self.m,0,[],[(111.,-20.,6.)])
        self.assertRaises(ValueError,integrate,self.m,1,[],[(114.1,-20.,3.)])
        self.assertRaises(ValueError,integrate,self.m,1,[],[(113.,-20.,-3.)])
