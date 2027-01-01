from printqueue import Plot,schedule
import unittest


class Calendar(unittest.TestCase):
    def test_capacity(self):
        # Individually affordable at 4/day. Combining the demands overloads day two.
        a=Plot('A',1,5,2,4)
        b=Plot('B',1,4,2,3)
        self.assertEqual(schedule([b,a],4),[(a,5,2,3),(b,9,3,-1)])
        c=Plot('B',1,4,3,4)
        self.assertEqual(schedule([c,a],4),[(a,5,2,3),(c,9,3,3)])
        with self.assertRaises(ValueError):schedule([b,Plot('B',2,1,2,4)],4)
        with self.assertRaises(ValueError):schedule([a],0)
