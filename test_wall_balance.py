from unittest import TestCase
import wall_balance as wall


class GravityFreeBody(TestCase):
    def test_patch(self):
        for a,b in [(0,18),(18,24),(24,30)]:
            top,f=wall.band(a,b,24,10,-4.)
            self.assertAlmostEqual(top+f,(b-a)*10*-4.)
            self.assertAlmostEqual(top*24,.5*(a+b)*(top+f))
            if a>=24:self.assertGreater(f,0)
        self.assertRaises(ValueError,wall.band,10,9,20,1,7)

    def test_closure(self):
        # A horizontal force at y=5 resisted at y=0 and 10.
        loads=[(5,5,10,0)]
        a=[(5,0,6,0),(5,10,4,0)]
        self.assertEqual(wall.check(loads,a,.1,18,10,0),(0,0,0,10))
        self.assertEqual(wall.check(loads,a[::-1],-.1,18,10,0),(0,0,-20,-10))
        self.assertEqual(wall.check([(5,10,0,10)],[(0,2,0,4),(10,9,0,6)],.1,10,22,1),(0,0,0,10))

    def test_opposite_suction(self):
        loads=[(5,10,0,-7),(5,0,0,-3)]
        supports=[(0,0,0,-4),(10,0,0,-6)]
        self.assertEqual(wall.check(loads,supports,-.1,10,10,1),(0,0,0,-10))
