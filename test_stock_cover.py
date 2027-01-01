"""Small stock domains with openings, tariffs and shared setup costs."""
from types import SimpleNamespace
import unittest
import numpy as np
from stock_cover import cover,material_first


def spec(ok):
    return SimpleNamespace(choices=[SimpleNamespace(rate=v,gage=i%2,config=i//2)
                                   for i,v in enumerate([1.,2.,4.])],
                           dx=1.,module=1.,maxrec=10,maxgages=2,maxpatterns=2,maxzones=3,
                           setups={'Zone':0,'Gage':0,'Pattern':0,'Rectangle':1},active=ok.any(axis=0))


class CoverTests(unittest.TestCase):
    def test_useful_setup(self):
        ok=np.array([[[1,1,1,0]],[[1,1,1,1]],[[1,1,1,1]]],bool)
        p=spec(ok)
        self.assertEqual(len(material_first(ok,[1,2,4])[1]),2)
        a,b=cover(p,ok)
        self.assertEqual(a.tolist(),[[0,0,0,1]])
        p.setups['Gage']=3
        # A third product shares the first gage. Without a pattern fee
        # [0,0,0,2] and [1,1,1,1] tie at 12 currency units.
        self.assertIn(cover(p,ok)[0].tolist(),([[0,0,0,2]],[[1,1,1,1]]))
        p.setups['Pattern']=1
        self.assertEqual(cover(p,ok)[0].tolist(),[[1]*4])
        p.maxgages=1
        self.assertEqual(len(cover(p,ok)[1]),1)
        self.assertIsNone(cover(p,ok,max_cells=1))
        self.assertIsNone(cover(p,ok,max_options=1))

    def test_hole_and_infeasible_schedule(self):
        ok=np.ones((3,3,3),bool)
        ok[:,1,1]=False
        p=spec(ok)
        a,b=cover(p,ok)
        self.assertEqual(len(b),4)
        self.assertTrue((a[ok.any(axis=0)]==0).all())
        self.assertEqual(a[1,1],-1)
        p.maxrec=3
        self.assertIsNone(cover(p,ok))
        p.active[1,1]=True
        with self.assertRaises(ValueError):cover(p,ok)
