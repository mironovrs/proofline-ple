from unittest import TestCase

import folded_load as f


class FoldedLoad(TestCase):
    def test_intermediate_witness(self):
        v,x=f.extreme(2,[0],-1,.25,[1])
        self.assertAlmostEqual(v,2.)
        self.assertAlmostEqual(x[0],-.25)
        self.assertLess(max(abs(2-abs(.25+t)) for t in (-1,1)),v)

    def test_stable(self):
        v,x=f.extreme(-7,[1,-3,2],-2,9,[1,3,1])
        self.assertAlmostEqual(v,25+abs(1-2)+abs(-3-6)+abs(2-2))
        self.assertEqual(len(x),3)

    def test_constant(self):
        self.assertAlmostEqual(f.extreme(3,[],5,-6,[])[0],33)
        self.assertAlmostEqual(f.extreme(-1,[1,3,4],7,0,[0,0,0])[0],9.)
        self.assertRaises(ValueError,f.extreme,1,[3,4],1,2,[.2])

    def test_fractional_knapsack(self):
        x=f.half_space([-1.,-3.,-4.],-1.5,[1.,1.,1.])
        self.assertEqual(x,[1.,1.,-.5])
        self.assertIsNone(f.half_space([3.],-2.,[1.]))
