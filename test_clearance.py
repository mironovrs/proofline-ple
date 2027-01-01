"""Independent horizontal clearance checks on artificial plans."""
from types import SimpleNamespace as NS
from shapely import box,Point
from clearance import inspect,improve
import unittest


class RoofPlan(unittest.TestCase):
    def setUp(self):
        self.p=NS(intake=[],space=4.)
        z=box(0,0,40,25)
        self.q=NS(zone=z,frames=[(z,15)])
        self.c=NS(w=5,h=5,gap=2.,weight=100)
        self.r=[(box(x,2,x+5,7),15) for x in (2,9,16)]

    def test_equal_slack_analytic(self):
        loc,result=improve(self.p,self.q,self.c,self.r)
        self.assertAlmostEqual(result['margin'],(40-15)/4-2,places=5)
        self.assertEqual(result['initial'],0)
        self.assertEqual([x.centroid.x for x,y in self.r],[4.5,11.5,18.5])
        self.assertAlmostEqual(loc[0][0].bounds[0],6.25,places=5)

    def test_fixed_frame_and_corner(self):
        self.p.intake=[Point(-1,-1)]
        self.q.frames=[(self.q.zone,8), (self.r[0][0],15)]
        loc,result=improve(self.p,self.q,self.c,self.r)
        self.assertEqual(loc,self.r[:1]+[(g,8) for g,_ in self.r[1:]])
        self.assertEqual(result['margin'],0)
        self.p.intake=[Point(1,1)]
        with self.assertRaises(ValueError):inspect(self.p,self.q,self.c,[g for g,v in self.r])

    def test_cutout_and_wrong_aspect(self):
        self.q.zone=self.q.zone.difference(box(0,10,5,14))
        _,report=improve(self.p,self.q,self.c,self.r)
        self.assertEqual(report['margin'],0)
        for g in [box(2,2,4.5,12),box(3,10,8,15),box(5,11,10,16)]:
            with self.assertRaises(ValueError):inspect(self.p,self.q,self.c,[g])

    def test_diagonal_pair_and_load(self):
        first=self.r[0][0]
        with self.assertRaises(ValueError):
            inspect(self.p,self.q,self.c,[first,box(8.5,8.5,13.5,13.5)])
        self.c.weight=500
        with self.assertRaises(ValueError):inspect(self.p,self.q,self.c,[first])
