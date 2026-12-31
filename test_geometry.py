"""Metamorphic checks of swept geometry and load-carrying strips."""
import unittest
import numpy as np

from extrusions import prism
from wind import Panel,legs
from corridor import nearest_sections


class Sweeps(unittest.TestCase):
    def test_signed_units(self):
        shape=[(0,0),(12,0),(12,6),(0,6)]
        frame=np.array([[0,-1,0,24],[1,0,0,48],[0,0,1,36],[0,0,0,1]])
        for direction in (1,-1):
            s=prism('A',shape+[shape[0]],(0,0,direction*12),frame,1/12)
            self.assertEqual(s.lo,(1.5,4,min(3,3+direction)))
            self.assertEqual(s.hi,(2,5,max(3,3+direction)))
            r=prism('A',shape[::-1],(0,0,direction*12),frame,1/12)
            self.assertEqual(r,s)

    def test_invalid_is_not_boxed(self):
        rect=[(0,0),(12,0),(12,6),(0,6)]
        for shape in (rect[:3],rect[:3]+[(1,6)],[rect[k] for k in (0,1,3,2)]):
            with self.assertRaises(ValueError):prism('test',shape,(0,0,12),np.eye(4),1)
        with self.assertRaises(ValueError):prism('test',rect,(.5,0,12),np.eye(4),1)

    def test_wall(self):
        w=Panel('A','E',0,26,10,8,[(12,17),(5,11),(16,19)])
        result=list(legs(w,10,2,3000,.4))
        self.assertEqual([(r.a,r.b) for r in result],[(0,5),(19,26)])
        for r in result:
            # Closed form for flexure and shear compliance, expressed by aspect ratio.
            rho=10/(r.b-r.a)
            self.assertAlmostEqual(r.k,8*3000/(4*rho**3+3*rho),places=9)


class NearestSite(unittest.TestCase):
    def test_short_contact(self):
        centers=[(1,0),(1.01,0),(1.02,0),(4,0)]
        clips=list(nearest_sections(centers,[(0,0),(4,0)]))
        self.assertAlmostEqual(clips[1][2]-clips[1][1],.01)
        # A regular four-foot sampling interval would miss both internal sites.
        self.assertEqual([x[0] for x in clips],[0,1,2,3])
        tied=list(nearest_sections([(0,2),(0,-2)],[(0,0),(20,0)]))
        self.assertEqual(tied,[(0,0,20),(1,0,20)])

    def test_all_crossings(self):
        # Independent oracle: sort every pairwise bisector, sample each open interval.
        rng=np.random.default_rng(16)
        for _ in range(90):
            c=rng.uniform(-1,1,(9,2))
            a,b=rng.uniform(-1,1,(2,2))
            length=np.linalg.norm(b-a)
            cuts=[0.,1.]
            for i,x in enumerate(c):
                for y in c[:i]:
                    normal=y-x
                    t=((x+y)/2-a)@normal/((b-a)@normal)
                    if 0<t<1:cuts.append(t)
            cuts.sort()
            truth=np.zeros(len(c))
            for u,v in zip(cuts,cuts[1:]):
                t=(u+v)*.5
                owner=np.argmin(np.linalg.norm(c-(a+t*(b-a)),axis=1))
                truth[owner]+=(v-u)*length
            for points in ((a,b),(b,a),(a,a+.47*(b-a),b)):
                covered=np.zeros(len(c))
                for i,u,v in nearest_sections(c,points):covered[i]+=v-u
                np.testing.assert_allclose(covered,truth,atol=1.e-11,rtol=0.)
