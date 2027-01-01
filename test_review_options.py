"""Same footprint, different dissent counts and large overlapping clusters."""
import unittest
from review_options import union_options


class Dissent(unittest.TestCase):
    def test_histories(self):
        rows=[('M',True,['S','A'],6),('X',False,['A'],4),('Y',False,['A'],1),('Z',False,['T'],5)]
        choices=list(union_options('G',rows))
        self.assertEqual(len(choices),6)
        self.assertEqual(sum(r.count for r in choices),8)
        pair=[r for r in choices if len(r.accepted)==2 and r.changed==set('GSA')]
        self.assertEqual(len(pair),1)
        self.assertEqual(pair[0].count,2)
        self.assertEqual(pair[0].extent,7)
        self.assertEqual(pair[0].accepted,set('MY'))

    def test_many(self):
        options=list(union_options('I',[(str(i),False,['A'],i/2) for i in range(30)]))
        self.assertEqual(len(options),31)
        self.assertEqual(sum(v.count for v in options),2**30)
        for v in options:
            k=len(v.accepted)
            self.assertEqual(float(v.extent),k*(k-1)/4)
        with self.assertRaises(ValueError):list(union_options('I',[('x',True,['A'],-1)]))
        with self.assertRaises(ValueError):list(union_options('I',[('y',False,['A'],float('nan'))]))
        with self.assertRaises(ValueError):list(union_options('I',[('x',True,['A'],1)]*2))
