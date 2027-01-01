from unittest import TestCase
import numpy as np
from shapely import contains_xy
from shapely.geometry import Polygon,box,LineString,GeometryCollection
from membrane import Mesh
from inertia import integrate
from plan_audit import loops
from roof_load import Overlay


class NetPlan(TestCase):
    def setUp(self):
        full=box(0,0,9,7)
        hole=box(2.6,2.2,5.6,4.2)
        self.roof=g=full.difference(hole)
        self.m=Mesh(9.,7.,1.,lambda x,y:np.where(contains_xy(g,x,y),0,-1))
        self.domain=Overlay(self.m,g,[g])

    def test_equal_areas_and_different_centres(self):
        m=self.m
        d=self.domain
        a=integrate(m,4,[],[],d)
        old=integrate(m,4,[],[])
        self.assertAlmostEqual(a.weight.sum(),old.weight.sum())
        self.assertGreater(np.linalg.norm(np.subtract(a.centre,old.centre)),.01)
        np.testing.assert_allclose(a.centre,self.roof.centroid.coords[0])
        def polar(x,y,w,h):
            return 4*w*h*((w*w+h*h)/12+(x-a.centre[0])**2+(y-a.centre[1])**2)
        self.assertAlmostEqual(a.polar,polar(4.5,3.5,9,7)-polar(4.1,3.2,3,2))
        self.assertGreater(d.fringe,0)
        self.assertAlmostEqual(d.reach,.4)
        self.assertTrue(np.all(a.weight>=0))

    def test_force_at_the_lip(self):
        d=self.domain
        m=self.m
        seat=(5.6,3.1)
        ids,b,reach=d.seat(seat)
        self.assertAlmostEqual(reach,.4)
        self.assertLess(min(b),0)
        # Reproduce all kinematically bilinear motions, including xy.
        x,y=m.pts[ids].T
        for f in (lambda x,y:x*0+1,lambda x,y:x,lambda x,y:y,lambda x,y:x*y):
            self.assertAlmostEqual(b@f(x,y),f(*seat))
        a=integrate(m,4,[],[(*seat,7)],d)
        self.assertEqual(a.extended,1)
        np.testing.assert_allclose(a.weight@m.pts,4*57*np.array(self.roof.centroid.coords[0])+7*np.array(seat))
        self.assertRaises(ValueError,d.seat,(5.59,3.1))
        self.assertRaises(ValueError,d.cell,(4.5,3.0),(0.,0.))

    def test_strip_checks(self):
        for axis,s in enumerate(self.domain.strips):
            self.assertAlmostEqual(s.breadth@np.diff(s.stations),57)
            for fixed in ('left','right',None):
                beam,grid=s.reductions(4.,0.,[(3.1,7.)],fixed)
                self.assertAlmostEqual(beam.total,235)
                self.assertAlmostEqual(sum(beam.reactions),235)
                first=57*4*self.roof.centroid.coords[0][axis]+3.1*7
                self.assertAlmostEqual(beam.reactions[1]*s.stations[-1]-beam.moments[0]+beam.moments[-1],first)
                np.testing.assert_allclose(beam.moments,grid.moments,atol=1.e-8)
                self.assertLessEqual(max(grid.peak),max(beam.peak)+1.e-8)

    def test_geometry_guards(self):
        self.assertRaises(ValueError,Overlay,self.m,self.roof,[self.roof,self.roof])
        self.assertRaises(ValueError,Overlay,self.m,self.roof,[box(0,0,2,2)])
        x=Polygon([(0,0),(9,0),(0,7)])
        self.assertRaises(ValueError,Overlay,self.m,x,[x])
        # Only positive area pieces get closed drawing outlines.
        edge=LineString([(8,3),(8,2)])
        group=GeometryCollection([self.roof,edge])
        self.assertEqual(list(loops(group)),list(loops(self.roof)))
        self.assertRaises(ValueError,list,loops(edge))

    def test_matching_mesh(self):
        plan=box(-3,4,6,9)
        m=Mesh(9.,5.,1.,lambda x,y:np.zeros_like(x,int),origin=(-3.,4.))
        d=Overlay(m,plan,[plan])
        loads=[(-2.2,4.5,9.),(-1.,8.5,6.)]
        orig=integrate(m,3,[],loads)
        new=integrate(m,3,[],loads,d)
        self.assertAlmostEqual(new.polar,orig.polar)
        np.testing.assert_allclose(new.weight,orig.weight)
        np.testing.assert_allclose(new.unit_couple,orig.unit_couple,atol=1.e-12)
        self.assertEqual(new.extended,0)
        self.assertEqual(d.fringe,0)
