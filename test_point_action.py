from unittest import TestCase

from point_action import corners
from section_envelope import integrate


class Loads(TestCase):
    def test_patch(self):
        for x,y in [(.21,.57),(0.,1.),(.6,0.),(1.,.51)]:
            weights=corners(x,y,{(0,0)})
            self.assertTrue(all(w>0 for i,j,w in weights))
            for f in (lambda i,j:1,lambda i,j:i,lambda i,j:j,lambda i,j:i*j):
                self.assertAlmostEqual(sum(w*f(i,j) for i,j,w in weights),f(x,y))
        # A hole bounded by valid nodes is still a hole.
        edge={(i,j) for i in range(-1,2) for j in range(-1,2) if i or j}
        self.assertRaises(ValueError,corners,.7,.2,edge)
        self.assertEqual(corners(.5,0,edge),((0,0,.5),(1,0,.5)))
        self.assertEqual(corners(0,0,edge),((0,0,1.),))
        self.assertRaises(ValueError,corners,float('nan'),0,edge)

    def test_midspan_and_sign(self):
        line=integrate([0,8],[6],[])
        self.assertEqual(line.moments,(0,0))
        self.assertEqual(line.shear,(24,))
        self.assertEqual(line.peak,(48,))
        self.assertEqual(line.where,(4,))
        point=integrate([0,8],[0],[(3,10)])
        self.assertEqual(point.reactions,(6.25,3.75))
        self.assertEqual(point.peak,(18.75,))
        self.assertEqual(point.where,(3,))
        mirror=integrate([0,8],[0],[(3,-10)])
        self.assertEqual(point.peak,mirror.peak)
        self.assertEqual(point.shear,mirror.shear)

    def test_cantilever(self):
        a=integrate([1,4,7],[2,4],[(2,3),(7,5),(1,11),(2,1)],'left')
        b=integrate([1,4,7],[4,2],[(6,4),(1,5),(7,11)],'right')
        self.assertEqual(a.shear,(27,17))
        self.assertEqual(a.reactions,(38,0))
        self.assertEqual(a.moments,(-97,-33,0))
        self.assertEqual(a.moments,b.moments[::-1])
        self.assertEqual(a.shear,b.shear[::-1])
        self.assertEqual(a.peak,b.peak[::-1])

    def test_jumps(self):
        matched=integrate([0,3,7],[0,0],[(0,20),(3,7),(7,7)])
        self.assertEqual(matched.shear,(4,3))
        self.assertEqual(matched.peak,(12,12))
        self.assertEqual(matched.where,(3,3))
        for x in (-1,8,float('nan')):
            self.assertRaises(ValueError,integrate,[0,7],[0],[(x,2)])
        self.assertRaises(ValueError,integrate,[0,3,2],[0,0],[])
        self.assertRaises(ValueError,integrate,[0,7],[0],[(1,float('nan'))])
