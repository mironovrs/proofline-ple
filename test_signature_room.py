"""An exhaustive partition oracle for small deliveries."""
from fractions import Fraction
from random import Random
from types import SimpleNamespace
import unittest

from signature_room import pack, reserve


def example(groups):
    return [SimpleNamespace(index=i,prefix=k,size=v)
            for k,values in enumerate(groups) for i,v in enumerate(values)]


def exhaustive(groups, cap, count):
    # Choose the entire group of the first remaining discipline as one block.
    from itertools import combinations
    def partitions(left):
        if not left:
            yield ()
            return
        first=min(left)
        for size in range(len(left)):
            for others in combinations(sorted(left-{first}), size):
                block=set(others)|{first}
                loads=[x for i in block for x in groups[i]]
                if sum(loads)>cap or len(loads)>count:continue
                for other in partitions(left-block):
                    yield ((cap-sum(loads),len(loads)),)+other
    return max(((-len(a),min(Fraction(v,n) for v,n in a),min(v for v,n in a))
                for a in partitions(set(range(len(groups))))),default=None)


class Packing(unittest.TestCase):
    def test_exact_capacity(self):
        for extra,expected in [(0.2,1),(0.200000001,2)]:
            plans=pack(example([[0.1],[extra]]),0.3,2)
            self.assertEqual(len(plans),expected)
            self.assertGreaterEqual(reserve(plans,0.3),0)
        self.assertIsNone(pack(example([[0.1,0.200000001]]),0.3,2))
        self.assertIsNone(pack(example([[0,0,1]]),2,2))
        with self.assertRaises(ValueError):
            pack(example([[-1]]),30,4)
        self.assertEqual(pack([],3,3),[])

    def test_peak_size_differs_from_safe_per_sheet_growth(self):
        sheets=example([[6],[2,1,1,1],[2]])
        files=pack(sheets,10,5)
        self.assertEqual(len(files),2)
        self.assertEqual(reserve(files,10),1)
        self.assertEqual([sum(sh.size for sh in f) for f in files],[8,5])

    def test_exhaustive(self):
        rng=Random(1701)
        for _ in range(84):
            groups=[[rng.randint(0,7) for _ in range(rng.randint(1,3))]
                    for _ in range(rng.randint(2,7))]
            capacity,limit=rng.randint(8,24),rng.randint(2,6)
            sheets=example(groups)
            actual=pack(sheets,capacity,limit)
            expected=exhaustive(groups,capacity,limit)
            if actual is None:
                self.assertIsNone(expected)
                continue
            self.assertTrue(all(0<len(f)<=limit for f in actual))
            self.assertEqual(len({id(s) for f in actual for s in f}),len(sheets))
            self.assertEqual(sum(len({s.prefix for s in f}) for f in actual),len(groups))
            self.assertEqual((-len(actual),reserve(actual,capacity),
                              min(capacity-sum(s.size for s in f) for f in actual)),expected)
