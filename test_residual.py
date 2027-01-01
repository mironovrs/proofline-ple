from unittest import TestCase
from residual import agree
from shortlist import rank


class Interpretation(TestCase):
    def setUp(self):
        self.p=dict(columns={'n':['sets','1'],'a':['each','A',1],'d':['load','A',2]},
                    left='a*n',right='d',tolerance=0,sense='>=',unit='A')
        self.q=dict(columns={'x':['load','A',2],'y':['each','A',1],'z':['sets','1']},
                    left='x*2',right='y*z+z*y',tolerance=0,sense='<=',unit='A')

    def test_equivalent(self):
        self.assertTrue(agree(self.p,self.q))
        self.assertFalse(agree(self.p,self.q|{'sense':'>='}))
        self.assertFalse(agree(self.p,self.q|{'left':'x*3'}))
        self.assertFalse(agree(self.p,self.q|{'columns':self.q['columns']|{'y':['each','A',.9]}}))
        self.assertFalse(agree(self.p,self.q|{'columns':self.q['columns']|{'y':['spare','A',1]}}))
        self.assertTrue(agree(self.p|dict(sense='==',tolerance=.2),self.q|dict(sense='==',tolerance=.4)))
        self.assertFalse(agree(self.p|dict(sense='==',tolerance=.2),self.q|dict(sense='==',tolerance=.2)))
        self.assertFalse(agree(self.p|dict(tolerance=.21),self.q|dict(tolerance=.2)))
        with self.assertRaises(ValueError):agree(self.p,self.q|dict(right='y+0*z*y'))
        with self.assertRaises(ValueError):agree(self.p,self.q|dict(right='y+z'))

    def test_guard(self):
        f={'o.csv':b'id,cost,sets,each,load\none,7,1,1,8\ntwo,10,2,6,8\nthree,11,3,7,8\n'}
        p=dict(mode='offers',checks={'wire':self.p},confirm={'wire':self.q},
               objective=dict(file='o.csv',by=['id'],column='cost',unit='USD'),incumbent='three')
        result=rank(p,f)
        self.assertTrue(result['confirmed'])
        self.assertEqual(result['selected'],'two')
        with self.assertRaises(ValueError):rank(p|dict(incumbent='one'),f)
        with self.assertRaises(ValueError):rank(p|dict(confirm={}),f)
        with self.assertRaises(ValueError):rank(p|dict(confirm={'wire':self.q|dict(sense='>=')}),f)
