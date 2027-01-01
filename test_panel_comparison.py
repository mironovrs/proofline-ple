from dataclasses import dataclass
import unittest

from panel_comparison import match


@dataclass
class Panel:
    a:float
    b:float
    top:float
    thickness:float
    holes:list


class Fabrication(unittest.TestCase):
    def setUp(self):
        self.items={'AA':Panel(0,8,7,9,[(3,6)]),'BB':Panel(8,15,9,8,[(10,12)])}
        self.profiles=[(0,20,8,27),(8,20,15,28)]
        self.marks=[('BB',9,21,8),('AA',2,21,9)]
        self.cuts=[(3,20,6,26)]
        self.current={'AA':[(3,6,0,6)],'BB':[(10,12,2,7)]}

    def check(self):
        def stiffness(w):
            net=w.b-w.a-sum(j-i for i,j in w.holes)
            return net,net**3
        return match(self.items,self.profiles,self.marks,self.cuts,self.current,'G',stiffness)

    def test_compare(self):
        self.profiles.reverse()
        z=self.check()
        self.assertEqual(z.matched,1)
        self.assertEqual(z.displayed,('BB',))
        self.assertEqual(z.discrepancies,(('BB',10,12,5,343,125),))
        self.assertIn('kip/in',z.summary())

    def test_vertical(self):
        self.cuts[0]=(3,21,6,26)
        z=self.check()
        self.assertEqual(z.matched,0)
        self.assertEqual(z.prior,('AA',))

    def test_invalid_assignment(self):
        for delta in [('AA',9,21,8),('BB',9,21,7),('BB',8,20,8),('BB',3,21,8),('CC',9,21,8)]:
            self.marks[0]=delta
            with self.assertRaises(ValueError):self.check()

    def test_bad_cut(self):
        for cut in [(7,21,10,26),(2,19,4,27),(3,21,6,33),(3,20,6,26)]:
            self.cuts.append(cut)
            with self.assertRaises(ValueError):self.check()
            self.cuts.pop()
