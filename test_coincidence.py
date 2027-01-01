from collections import namedtuple
from itertools import permutations
from unittest import TestCase
import coincidence


P=namedtuple('P','sheet x y mark view',defaults=(0,'AA',''))


class Sights(TestCase):
    def test_chain(self):
        points=[P('H',3),P('R',0),P('J',8)]
        r=coincidence.partition(points)
        self.assertEqual(len(r.groups),2)
        self.assertEqual((r.ambiguous,r.ties),(1,0))
        self.assertEqual(r.largest,3)
        for group in permutations(points):self.assertEqual(coincidence.partition(group),r)

    def test_paired(self):
        items=[P('A',1),P('B',-1),P('B',1.8),P('C',2)]
        r=coincidence.partition(items)
        self.assertEqual(len(r.groups),2)
        self.assertEqual(sorted(len(v) for v in r.groups),[1,3])
        self.assertEqual(r.ambiguous,1)
        chosen,review=coincidence.issue(r,lambda x,y:'C')
        self.assertEqual(set(chosen),{P('B',-1),P('C',2)})
        self.assertEqual(review,0)

    def test_coordinates(self):
        points=[P('A',0),P('A',1),P('A',1,mark='BB'),P('A',-6)]
        self.assertEqual(len(coincidence.partition(points+[P('B',-12)]).groups),5)
        self.assertEqual(len(coincidence.partition([P('A',3),P('A',4,view='2')]).groups),1)
        r=coincidence.partition([P('C',0),P('P',1),P('P',-1)])
        self.assertEqual(r.ties,1)
        with self.assertRaises(ValueError):coincidence.partition([P('A',float('inf'))])
        with self.assertRaises(ValueError):coincidence.partition(points,0)
        with self.assertRaises(ValueError):coincidence.partition([P(str(i),1) for i in range(19)])

    def test_motion_enclosure(self):
        base=[P('A',1),P('B',5),P('C',12),P('D',0,mark='BB')]
        v=coincidence.sensitivity(base)
        self.assertEqual((v.few,v.many,v.changed),(3,4,(('AA',2,3),)))
        from itertools import product
        for delta in product([-1,0,1],repeat=3):
            moved=[p._replace(x=p.x+t) for p,t in zip(base,(*delta,0))]
            count=len(coincidence.partition(moved).groups)
            self.assertTrue(v.few<=count<=v.many)
        self.assertEqual(coincidence.sensitivity(base,shift=0).changed,())
        self.assertFalse(coincidence.sensitivity([P(str(i),1) for i in range(19)]).exact_edges)
        with self.assertRaises(ValueError):coincidence.sensitivity(base,shift=3)
        with self.assertRaises(ValueError):coincidence.sensitivity(base,shift=-1)
