import unittest

from site_rules import quantity, duty, FIELDS


class Criteria(unittest.TestCase):
    def test_group_by_key(self):
        for label in ('E18, AL-22, and D9','D9 and E18, AL-22'):
            keys,special,base=duty('Mission feeders '+label+' from A-17: 95 %. All other feeders: 62.5 percent.')
            self.assertEqual(keys,{'E18','AL-22','D9'})
            self.assertNotIn('E1',keys)
            self.assertEqual((special,base),(95,62.5))
        with self.assertRaises(ValueError):duty('Mission feeders E from S: 102%. All other feeders: 50%.')

    def test_changes(self):
        for value in (8,12.5,26,72):
            sample=f'Detail 5.3. See 19 ft span. Transverse braces every {value} ft. Previous note removed.'
            self.assertEqual(quantity(sample,*FIELDS['lateral']),value)
            for s in (sample+sample, sample.replace('ft.','m.'), sample.replace('every','every -')):
                with self.assertRaises(ValueError):quantity(s,*FIELDS['lateral'])
        self.assertEqual(quantity('radius 11 ft and bend radius 9.5 in','bend radius','in'),9.5)
        for sample in ['radius 4 inches','radius -8 in','radius 0 in','radius 12 mm','radius 4 in and radius 4.2 in']:
            with self.assertRaises(ValueError):quantity(sample,'radius','in')
