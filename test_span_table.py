from unittest import TestCase

import span_table as t


class Span(TestCase):
    def test_read(self):
        src="""Gage 6'-6" 5'-0" 7'-0"
21 116 135 100
20 135 167 119
Table 1"""
        self.assertEqual(t.allowable(src,5.),{21:135.,20:167.})
        self.assertEqual(t.allowable(src,6.5),{21:116.,20:135.})
        self.assertRaises(ValueError,t.allowable,src,6)
        self.assertRaises(ValueError,t.allowable,src.replace('20 135','21 135'),5.)
        self.assertRaises(ValueError,t.allowable,src.replace('7\'-0','5\'-0'),5.)

    def test_sections(self):
        src='Table 4-2 Gage 21, 5 ft-6 in span\nTable 3-4 Gage 19, 7 ft-0 in span'
        self.assertEqual(t.shear_tables(src,5.5),{21:'Table 4-2'})
