from fractions import Fraction
from itertools import product
import unittest

from endurance import align,amendment


class Translation(unittest.TestCase):
    def test_cells(self):
        for p,q in product(range(-4,5),repeat=2):
            predicted=[4+p,16+q,30]
            observed=[4,16,30]
            center,radius=align(predicted,observed)
            grid=[Fraction(i,2) for i in range(-10,11)]
            losses=[max(abs(a-b-t) for a,b in zip(predicted,observed)) for t in grid]
            self.assertEqual(min(losses),radius)
            self.assertEqual(grid[losses.index(radius)],center)
        for a,b in (([],[]),([1],[1,2]),([-1],[3])):
            with self.assertRaises(ValueError):align(a,b)

    def test_change_in_governing_point(self):
        txt=('# original and proposal\nmetric,as_tested_min,revised_min\n'
             'single_point,55,67\naverage_rise,65,66\n')
        self.assertEqual(amendment(txt,55,65),(67,66,66))
        with self.assertRaises(ValueError):amendment(txt,55,67)
        with self.assertRaises(ValueError):amendment(txt+'average_rise,65,68\n',55,65)
        with self.assertRaises(ValueError):amendment(txt.replace('65,66','65,-1'),55,65)
