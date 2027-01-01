import unittest

import retaining as r


class StripChecks(unittest.TestCase):
    def test_triangle(self):
        for h in (1.,7.,30.):
            p,md=r.resultant([r.Strip(1.,1+h,0.,20.)],about=1.)
            self.assertAlmostEqual(p,10*h)
            self.assertAlmostEqual(md,10*h*2*h/3)
        f,m=r.resultant([r.Strip(2,10,5,21)],stop=4)
        self.assertAlmostEqual(f,14)
        self.assertAlmostEqual(m,14*2+4*(5+2*9)/6)

    def test_uniform_material_or_artificial_interfaces(self):
        for table in (0.,.1,3.,4.,8.,12.):
            soil,water,v=r.layers([(3.,20,.25),(4.,20,.25),(8.,20,.25)],table,10,10)
            water_load=max(0,8-table)**2*5
            self.assertEqual(v,170.)
            self.assertAlmostEqual(r.resultant(soil)[0],.25*(10*8+20*8**2/2-water_load))
            self.assertAlmostEqual(r.resultant(water)[0],water_load)

    def test_coefficient_step_preserves_overburden(self):
        s,w,v=r.layers([(1.,20,.25),(2.,30,.5)],1.,10.,10.)
        self.assertEqual(s[0].right,7.5)
        self.assertEqual(s[1].left,15.)
        self.assertEqual(s[1].right,25.)
        self.assertEqual(v,60.)
        self.assertEqual(w[1].right,10.)

    def test_force_balance_does_not_close_moments(self):
        b=r.balance(100,300,1,6,2,60,1.5)
        self.assertEqual(b['tie'],50.)
        self.assertEqual(b['allowable'],80.)
        self.assertEqual(b['residual'],180.)
        self.assertEqual(b['arm']*b['needed'],300.)

    def test_interior_peak(self):
        q=[r.Strip(0,10,3,3)]
        x,m=r.bending(q,0,15)
        self.assertAlmostEqual(x,5.)
        self.assertAlmostEqual(m,-37.5)
        self.assertAlmostEqual(r.section(q,0,15,x)[0],0.)
        x,m=r.bending(q,4,0)
        self.assertAlmostEqual(x,10)
        self.assertAlmostEqual(m,150.)

    def test_interface(self):
        for d,want in [(0,6),(4,6),(7,3),(10,0),(50,0)]:
            start,end,got,hit=r.seat(10,30,4,6,10-d*.5)
            self.assertAlmostEqual(start,8.)
            self.assertAlmostEqual(end,5.)
            self.assertAlmostEqual(hit,d)
            self.assertAlmostEqual(got,want)

    def test_dual_limit(self):
        p,fs,h,z=r.heave(12,9,20,10,15,.8,1.6)
        self.assertEqual((p,fs,h,z),(60,.8,12,15))
        self.assertAlmostEqual(r.heave(z,9,20,10,15,.8,1.6)[1],1.6)
        self.assertAlmostEqual(r.heave(12,9,20,10,h,.8,1.6)[1],1.6)

    def test_reject(self):
        for args in [(-1,3,1,1),(0,0,2,2),(0,1,-1,4),(1,2,float('nan'),5)]:
            self.assertRaises(ValueError,r.Strip,*args)
        self.assertRaises(ValueError,r.layers,[(1,2,.3),(0,1,.4)],0,1)
        self.assertRaises(ValueError,r.seat,5,0,3,2,1)
