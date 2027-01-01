from unittest import TestCase
from fractions import Fraction as F
from itertools import product

import beam_box as b
from section_envelope import integrate


class Strength(TestCase):
    def test_station_omission(self):
        doc=dict(system='beam',stations=[0,5,10],line=[2,2],points=[[3,20]],limits=dict(moment=60))
        r=b.solve(doc)
        self.assertEqual(r['assessment']['status'],'violation')
        self.assertEqual(r['assessment']['witness']['position'],3.)
        self.assertEqual(r['actions']['moment']['signed'],63.)
        self.assertEqual(r['actions']['shear']['signed'],24.)
        self.assertEqual(r['actions']['right']['signed'],16.)
        self.assertEqual(b.solve(dict(doc,limits={'moment':63}))['assessment']['status'],'within')

    def test_refine(self):
        doc=dict(system='beam',stations=[0,1,3,4],line=[0,3,0],points=[[1,-5],[3,-1]],limits={'moment':1.6})
        r=b.solve(doc,splits=0)
        self.assertEqual(r['assessment']['status'],'review')
        self.assertEqual((r['actions']['moment']['absolute'],r['actions']['moment']['upper']),(1.5,2.))
        u=b.solve(doc)
        self.assertEqual(u['subdivisions'],1)
        self.assertEqual(u['assessment']['status'],'violation')
        self.assertEqual(u['actions']['moment']['rational']['coordinate'],'7/3')
        self.assertEqual(u['actions']['moment']['rational']['upper'],'5/3')

    def test_shared_factor(self):
        doc=dict(system='beam',stations=[-10,10],points=[[0,[7,4]],[0,[2,-4]]],factors=['shift'])
        result=b.solve(doc)
        self.assertEqual(result['actions']['moment']['signed'],45)
        self.assertEqual(result['assessment']['status'],'no_limits')
        doc['points']=[[0,[7,4,0]],[0,[2,0,-4]]]
        doc['factors']=['A','B']
        self.assertEqual(b.solve(doc)['actions']['moment']['signed'],85)
        self.assertEqual(b.solve(dict(doc,gamma=1.5))['actions']['moment']['signed'],75)

    def test_faces(self):
        # A load on the left bearing is not applied a second time in the first open interval.
        r=b.solve(dict(system='beam',stations=[0,7],points=[[0,10],[3,7],[7,2]]))
        self.assertEqual(r['actions']['shear']['signed'],4)
        self.assertEqual(r['actions']['moment']['signed'],12)
        self.assertEqual(r['actions']['left']['signed'],14)
        self.assertEqual(r['actions']['right']['signed'],5)

    def test_extreme_loads(self):
        doc=dict(system='beam',stations=[0,5,7],line=[[1,4,1],[-2,1,-1]],
                 points=[[3,[4,-7,8]],[7,[0,3,4]]],factors=['A','B'])
        def apply(row,x,y):return row[0]+x*row[1]+y*row[2]
        for fixed in ('simple','left','right'):
            ref=[integrate(doc['stations'],[apply(q,x,y) for q in doc['line']],
                           [(s,apply(v,x,y)) for s,v in doc['points']],None if fixed=='simple' else fixed)
                 for x,y in product((-1,1),repeat=2)]
            answer=b.solve(dict(doc,fixed=fixed))['actions']
            self.assertAlmostEqual(answer['moment']['absolute'],max(max(c.peak) for c in ref))
            self.assertAlmostEqual(answer['shear']['absolute'],max(max(c.shear) for c in ref))
            self.assertTrue(all(v['exact'] for v in answer.values()))

    def test_inputs(self):
        doc=dict(system='beam',stations=[0,4],factors=['wind'])
        for bad in [dict(points=[[5,2]]),dict(line=[2,5]),dict(factors=['a','a']),dict(gamma=2),
                    dict(line=[[3,4,5]]),dict(fixed='both'),dict(limits={'moment':-1}),
                    dict(points=[[4,True]]),dict(line=[float('nan')]),dict(guess=1)]:
            self.assertRaises(ValueError,b.solve,{**doc,**bad})
        self.assertEqual(b.adverse((F(-2),F(-1),F(4)),F(3,2)),(F(13,2),(F(1,2),F(-1))))
