from itertools import combinations
from types import SimpleNamespace
import unittest

import numpy as np
from drawing_guard import rectangle
from zoning import partition, packing, propose


class Recheck(unittest.TestCase):
    def test_perimeter_not_extents(self):
        points=[(0,0,0),(2,0,0),(2,1,0),(0,1,0)]
        self.assertEqual(rectangle(reversed(points)),(0,0,2,1))
        for bad in ([(0,0,1)]+points[1:], [points[k] for k in (0,2,3,1)], points[:3]+[points[0]]):
            with self.assertRaises(ValueError):rectangle(bad)

    def test_pairwise_incompatibility(self):
        ok=np.ones((2,3,3),bool)
        ok[:,1,1]=False
        witness=packing(ok)
        self.assertEqual(len(witness),4)
        for (x,y),(u,v) in combinations(witness,2):
            self.assertTrue(min(x,u)<=1<=max(x,u) and min(y,v)<=1<=max(y,v))
        value,rect=partition(ok,[2.,3.],8.,[0,1])
        self.assertEqual(value,48.)
        self.assertEqual(len(rect),4)

    def test_mixed_and_setup(self):
        ok=np.array([[[1,1,0]],[[1,1,1]]],bool)
        cheaper,split=partition(ok,[2.,3.],1.,[0,1])
        fee,combined=partition(ok,[2.,3.],3.,[0,1])
        self.assertEqual((cheaper,len(split)),(9.,2))
        self.assertEqual((fee,len(combined)),(12.,1))
        ok[1,0,0]=False
        self.assertEqual(len(packing(ok)),2)
        self.assertIsNone(partition(ok,[2.,3.],1.,[0]))
        spec=SimpleNamespace(choices=[SimpleNamespace(rate=v,G=v*10.) for v in [2.,3.]],dx=1.,module=1.,
                             maxzones=2,active=ok.any(axis=0),setups={'Rectangle':1.})
        result=list(propose(spec,ok,5))
        self.assertTrue(result)
        for field,rect in result:
            self.assertEqual(field[0,0],0)
            self.assertEqual(field[0,-1],1)
