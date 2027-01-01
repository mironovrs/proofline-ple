from unittest import TestCase
from beam_cuts import solve


class BoundaryTests(TestCase):
    def test_free_ends(self):
        for left in [0,-999.,100.]:
            grid=[left+i for i in [0,2,7,9]]
            p=solve(grid,[grid[3]],[4],'left')
            self.assertEqual(p.moments,(-36,-28,-8,0))
            self.assertEqual(p.shear,(4,4,4))
            self.assertEqual(p.reactions,(4,0))
            q=solve(grid,[grid[0]],[4],'right')
            self.assertEqual(q.moments,(0,-8,-28,-36))
            self.assertEqual(q.shear,(-4,-4,-4))

    def test_interior_and_support_loads(self):
        simple=solve([0,5,10],[0,5,5,10],[3,7,-1,2])
        self.assertEqual(simple.reactions,(6,5))
        self.assertEqual(simple.shear,(3,-3))
        self.assertEqual(simple.moments,(0,15,0))
        left=solve([0,5,10],[0,5,5],[3,7,-1],'left')
        self.assertEqual(left.moments,(-30,0,0))
        self.assertEqual(left.peak,(30,0))

    def test_error(self):
        for s,x,w in [([1,1],[1],[2]),([0,1],[.5],[3]),([0,1],[-1],[3]),
                      ([0,1],[1],[float('nan')]),([0,1],[0,1],[3])]:
            with self.assertRaises(ValueError):solve(s,x,w)
