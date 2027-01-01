"""Small independent checks on the distinction between local and mean demand."""
from types import SimpleNamespace as NS
import unittest
import numpy as np
from refinement import measure, alternatives, choose


class Refinement(unittest.TestCase):
    def test_savings_must_be_verified(self):
        from refinement import trim,savings
        x=np.array([1,1,1])
        options=savings(x,np.array([4.,4.,4.]),np.ones(3),np.array([2.,3.]),
                        np.ones(2),np.array([5.,8.]),2,9.,np.zeros((3,3)))
        self.assertEqual(list(options[0]),[0,0,0])
        initial=NS(cost=9)
        ok=NS(raw=.95,fixed=.92)
        bound=lambda o:6+sum(o)
        check=lambda o:NS(cost=bound(o))
        def verify(o):return NS(raw=1.02 if o.cost==6 else .98,fixed=.95)
        kept,detail,n,m=trim(initial,ok,options,bound,check,verify)
        self.assertEqual(kept.cost,7)
        # A local one-zone move may precede the two-zone saving.
        self.assertIn(m,(2,3))
        self.assertLessEqual(m,n)
        self.assertEqual(detail.raw,.98)
        # A low material estimate is insufficient when the connection cost rises.
        first,*_=trim(initial,ok,options,bound,lambda o:NS(cost=12),verify)
        self.assertIs(first,initial)
        with self.assertRaises(ValueError):
            trim(initial,ok,options,bound,lambda o:NS(cost=5),verify)

    def setUp(self):
        ij=np.array([[0,1],[1,1],[0,0],[1,0]])
        self.m=NS(centres=.5*(ij+.5),h=.5,ij=ij,zone=np.array([0]*4))
        self.q=np.array([[1.,-1.6],[1.,1.5],[-1.,1.5],[-1.,-.8]])

    def test_signed_average_preserves_cases(self):
        r=measure(self.m,self.q,[1250],1.)
        self.assertAlmostEqual(r.raw,1.28)
        self.assertAlmostEqual(r.fixed,.12)
        self.assertEqual((r.case,r.overloads,r.x,r.y),(1,3,.25,.75))
        # Permuting cells changes neither signed averages nor location.
        for key in ('zone','centres','ij'):
            setattr(self.m,key,getattr(self.m,key)[::-1])
        rr=measure(self.m,self.q[::-1],[1250],1.)
        self.assertAlmostEqual(rr.fixed,r.fixed)
        self.assertEqual(rr.x,r.x)
        self.assertEqual(rr.y,r.y)

    def test_invalid_blocks(self):
        for cap,h in [([0],1),([1250],.9),([1250],2)]:
            with self.assertRaises(ValueError):measure(self.m,self.q,cap,h)
        self.m.zone[1]=1
        with self.assertRaises(ValueError):measure(self.m,self.q,[1250,1250],1)

    def test_catalogue_and_budget(self):
        args=([0,1,1],[1300,400,700],[1,1,1],[1,2,4],[12,16,15],[1000,1200,1700],2)
        choices=alternatives(*args,8.)
        self.assertIn((2,1,1),[tuple(x) for x in choices])
        self.assertTrue(all(len(set(q))<=2 for q in choices))
        self.assertFalse(alternatives(*args,2.9))
        self.assertFalse(alternatives([0],[500],[1],[2,4],[10,12],[600,700],1,300))

    def test_full_constraint_rejection(self):
        a,b,c,d,e=[NS(cost=v) for v in [10,5,11,13,12]]
        peak=lambda x:NS(raw=x,fixed=.8)
        checked=lambda x:None if x is b else x
        high=lambda x:peak(1.05 if x is c else .99)
        answer,detail,seen,runs=choose(a,peak(1.1),[b,c,d,e],checked,high)
        self.assertIs(answer,e)
        self.assertEqual((seen,runs),(4,3))
        for seq in ([b,c],[]):
            self.assertIs(choose(a,peak(1.1),seq,checked,high)[0],a)
        self.assertIs(choose(a,peak(1.1),[c],checked,lambda x:peak(float('nan')))[0],a)
        self.assertEqual(choose(a,peak(.9),[e],checked,high)[2:],(0,0))


if __name__=='__main__':unittest.main()
