"""Small independent checks. All data are synthetic and generated here."""
import itertools
import unittest

import numpy as np
from studies import checks
from ground import density_check,lift_record,movement_rates,oedometer,rectangle_stress
from membrane import consistent,rotation_force,strain
from support import ranges
from wind import load_box,pressure_bounds


class MovementTests(unittest.TestCase):
    def test_straddling_yield(self):
        for pre in (20.,40.,55.,60.,90.):
            r=oedometer(10.,.7,.3,.04,40.,pre,20.)
            self.assertLessEqual(r['split'],r['virgin']+1e-14)
            if pre<=40:self.assertAlmostEqual(r['split'],r['virgin'])
            if pre>=60:self.assertAlmostEqual(r['split'],r['virgin']*.04/.3)
        with self.assertRaises(ValueError):oedometer(4.,1.,.04,.3,40.,45.,1.)

    def test_irregular_intervals(self):
        days,v=movement_rates([[1,'03/01/2020',0.],[2,'03/04/2020',-.09],
                               [3,'03/08/2020',None],[4,'03/10/2020',-.15]],2)
        self.assertEqual(days,[3,6])
        np.testing.assert_allclose(v,[-.03,-.01])

    def test_foundation_response(self):
        for index in range(10):
            self.assertLess(checks.stress_error(index),1e-11)
        self.assertAlmostEqual(rectangle_stress(2,1,7,3,5,4),rectangle_stress(1,-2,7,5,3,4))
        with self.assertRaises(ValueError):rectangle_stress(1,1,0,1,1,3)

    def test_both_criteria_at_limits(self):
        for water in (7.5,10.5):
            v=density_check(110*.96,water,8.5,110.,96.,-1.,2.)
            self.assertTrue(v['density'] and v['moisture'])
        self.assertFalse(density_check(120,7.49,8.5,110.,96.,-1.,2.)['moisture'])
        self.assertFalse(density_check(105.599,9.5,8.5,110.,96.,-1.,2.)['density'])

    def test_traceability(self):
        book={'Front':[('Borrow source','Sample Pit'),('Proctor reference','Z51')],
              'Sheet':[('Lift','Loads','Area (sf)','Source','Date'),
                       (3,1138,18000,None,'08/10'),(5,4666,23000,'Other Pit','08/21')]}
        v=lift_record(book,'3','Sample Pit','Z51')
        self.assertEqual((v['material'],v['reference'],v['area']),(True,True,18000))
        self.assertFalse(lift_record(book,'5','Sample Pit')['material'])
        book['Sheet'].append((3,7100,15000,None,'08/24'))
        v=lift_record(book,'3','Sample Pit')
        self.assertTrue(v['multiple'])
        self.assertFalse(v['material'])

    def test_repeated_values_and_empty_windows(self):
        a=np.array([.50,.70,.50,.40])
        v=np.array([3.,1.,2.,0.])
        np.testing.assert_array_equal(ranges(a,v,np.array([.5,.7,.8]),0.),[2,1,-1])
        np.testing.assert_array_equal(ranges(a,v,np.array([.5,.7,.8]),.001,.05),[-1,-1,-1])
        self.assertEqual(ranges(np.array([]),np.array([]),np.array([.6]),.1)[0],-1)
        with self.assertRaises(ValueError):ranges(a,v,a,.1,1.)

    def test_dynamic_program_and_fixed_cost(self):
        for index in range(16):
            checks.line_case(index+40)
            checks.fixed_case(index+40)


class MembraneTests(unittest.TestCase):
    def test_patch_and_rigid_rotation(self):
        corners=np.array([[0,0],[1,0],[1,1],[0,1]],float)
        for u,v in itertools.product((-.8,0,.7),repeat=2):
            B=strain(u,v)
            np.testing.assert_allclose(B@((corners[:,::-1]*[1,-1])+[4,5]).ravel(),0,atol=2e-15)
            np.testing.assert_allclose(B@(corners@[[2,1],[2,4]]).ravel(),[2,4,3])

    def test_moment_from_partial_span_and_force_couple(self):
        points=np.array([[0.,0.],[5.,0.],[2.,8.],[1.,2.]])
        p=rotation_force(points,np.array([3.,6.,2.,3.]),[8.,-12.])
        np.testing.assert_allclose(p.reshape(4,2,-1).sum(0),0.,atol=1e-13)
        np.testing.assert_allclose(points[:,0]@p[1::2]-points[:,1]@p[0::2],[8.,-12.])
        x=np.array([0.,2.,4.,6.,7.])
        loads=consistent(x,1.3,6.1)
        self.assertAlmostEqual(x@loads,.5*(6.1**2-1.3**2))

    def test_adjoints_and_vertices(self):
        for index in range(5):
            p,m,z=checks.facade(925+index)
            self.assertLess(checks.extreme_error(p,m,z),1e-9)
            self.assertLess(checks.gradients(p,m,z)[2],5e-6)
            value=pressure_bounds(p,m,z)
            self.assertAlmostEqual(value.predicted,value.observed,9)
            with self.assertRaisesRegex(ValueError,'torsion sign change'):load_box(p,m,500.)

    def test_stale_load_basis(self):
        p,m,z=checks.facade(971)
        m.force[0,1]+=.15
        with self.assertRaisesRegex(ValueError,'cannot replay'):pressure_bounds(p,m,z)


if __name__=='__main__':unittest.main()
