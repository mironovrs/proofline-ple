import unittest

from rigid_limit import Plate, solve


class Lines(unittest.TestCase):
    def setUp(self):
        self.data=dict(system='rigid',supports={'a':['X',0,4],'b':['X',10,4],
                     'c':['Y',0,4],'d':['Y',10,4]},at=[5,5],load=[100,-40,200])

    def test_center(self):
        q=solve(self.data)
        self.assertEqual(q['center'],[5,5])
        self.assertEqual(q['translation_at_center'],[12.5,-5])
        self.assertEqual(q['rotation'],.5)
        self.assertEqual([v['force'] for v in q['supports'].values()],[60,40,-30,-10])
        self.assertEqual(q['assessment']['status'],'no_limits')
        self.data.update(at=[1,3],load=[100,-40,-160])
        self.assertEqual(q,solve(self.data))

    def test_redistribution(self):
        p=Plate([(0,2,2),(0,3,6),(1,8,2)])
        self.assertEqual(p.center,(8,2.75))
        force,motion,theta=p.reaction([5,2.75],[8,0,0])
        self.assertEqual(force,[2,6,0])
        self.assertEqual(theta,0)
        self.assertEqual(p.reaction([5,2.75],[0,0,4])[0],[4,-4,0])

    def test_witness(self):
        self.data['radius']=[4,8,20]
        self.data['supports']['c'].append(34.5)
        result=solve(self.data)
        self.assertEqual(result['assessment']['status'],'violation')
        w=result['assessment']['witness']
        self.assertIn(w['load'][0],(96,104))  # Both corners give the same force at this support.
        self.assertEqual(w['load'][1:],[-48,220])
        self.assertEqual(w['line'],'c')
        self.assertEqual(w['force'],-35.)
        actual=solve({**self.data,'load':w['load'],'radius':[0,0,0]})
        self.assertEqual(actual['supports']['c']['force'],w['force'])
        self.assertEqual(result['supports']['c']['low'],-35.)
        self.data['supports']['c'][-1]=35
        self.assertEqual(solve(self.data)['assessment']['status'],'within')

    def test_invalid(self):
        for data in ({'radius':[0,0,-1]},{'extra':0},{'at':[float('nan'),0]},
                     {'load':[0,0,False]},{'supports':{'a':['X',3,2],'b':['Y',2,3],'c':['Y',2,4]}}):
            with self.assertRaises(ValueError):solve({**self.data,**data})
