from fractions import Fraction
from itertools import product
import unittest

from printed_scale import Enclosure, check_length, compare_printed, interval


class PrintedScale(unittest.TestCase):
    def test_digits(self):
        self.assertEqual(interval('7.30'),(Fraction(7295,1000),Fraction(7305,1000)))
        self.assertNotEqual(interval('7.30'),interval('7.3'))
        for x in ('0','0.0','-0.1','inf','0.4.0','12m',3.0,'1e10'):
            with self.assertRaises(ValueError):interval(x)

    def test_corners(self):
        for inputs in (('8.0','1.28','1001','343.2','9.8'),
                       ('3','1.1','1100','280','9.810'),
                       ('9.100','0.999','1010','300','9.79')):
            a=check_length(*inputs,'2.0')
            vals=[(q*10**6)**2/(r*r*c*c*t*t*g)
                  for q,r,c,t,g in product(*map(interval,inputs))]
            self.assertEqual((a.left5,a.right5),(min(vals),max(vals)))
            for n in (0,1,5):
                x,y=a.decimal_bounds(n)
                tick=Fraction(1,10**n)
                self.assertTrue(x**5<=min(vals)<(x+tick)**5)
                self.assertTrue((y-tick)**5<max(vals)<=y**5)

    def test_touch(self):
        a=Enclosure(Fraction(1),Fraction(32),(Fraction(2),Fraction(3)))
        self.assertTrue(a.overlaps())
        self.assertEqual(a.decimal_bounds(),(1,2))
        self.assertFalse(Enclosure(Fraction(1),Fraction(32),interval('2.1')).overlaps())

    def test_read(self):
        study=('rho_inf = 1.0 kg, cp = 1000 J, T_inf = 310 K, g = 9.8 m/s2. '
               'Characteristic plume diameter D* = 70 m')
        summary='front segment, 4.1 MW'
        self.assertFalse(compare_printed(study,summary).overlaps())
        with self.assertRaises(ValueError):compare_printed(study+' g = 9.5 m/s2',summary)
        with self.assertRaises(ValueError):compare_printed(study,summary+' front segment, 4.0 MW')
