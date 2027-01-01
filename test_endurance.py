from unittest import TestCase
from decimal import Decimal
from endurance import defensible_radius,stress,linked_value,construction,outstanding
import endurance as h


class HeatEvidence(TestCase):
    def test_limit_with_two_distinct_tests(self):
        x=h.thermal_limits('11','10',[.5,.4],10)
        self.assertTrue(x['inside'])
        self.assertTrue(x['resolved'])
        self.assertLess(x['unqualified_limit'],x['maximum'])
        y=h.thermal_limits('1.15','1',[.09,.12],14)
        self.assertFalse(y['inside'])
        self.assertFalse(y['resolved'])
        self.assertEqual(y['unqualified_limit'],y['maximum'])
        self.assertAlmostEqual(h.thermal_limits(90,100,[10],10)['E'],-10)
        self.assertRaises(ValueError,h.thermal_limits,1,1,[],5)

    def test_events_round_once(self):
        t=h.exact_minutes([0,5,10,15],[0,20,6,25],18)
        r=h.reporting(t,11.49,2,9)
        self.assertEqual((r['point'],r['mean'],r['run_lag'],r['test_lag']),(5,11,6,7))
        self.assertEqual(r['lag_change'],-1)
        self.assertTrue(r['paired'])
        self.assertFalse(h.reporting(5,12,2,7)['paired'])
        self.assertRaises(ValueError,h.reporting,12,5,2,7)
        self.assertRaises(ValueError,h.exact_minutes,[0,3],[2,4],7)

    def test_unrelated_values_never_override_a_dimension(self):
        size=h.drawing_check
        self.assertEqual(size('Leaf',30,['Scale 30 mm']),'size only')
        self.assertEqual(size('Leaf',30,['130 mm']),'unread')
        self.assertEqual(size('Leaf',30,['Leaf thickness 30.0 mm']),'linked')
        self.assertEqual(size('Pitch',45,['wire length 45 mm','Vertical spacing 40 mm']),'conflict')
        self.assertEqual(size('Pitch',45,['Vertical spacing 45 mm','Vertical spacing 40 mm']),'conflict')

    def test_source_features(self):
        parts='Leaf thickness 40 mm. Overall specimen thickness 290 mm. Height 45 mm.'
        self.assertTrue(linked_value('Leaf',40,parts,0))
        self.assertFalse(linked_value('Leaf',45,parts,0))
        self.assertFalse(linked_value('Overall',40,parts,0))
        self.assertFalse(linked_value('Leaf',40,parts+' Leaf thickness 45 mm.',0))
        alt='20 mm embedment per leaf at 320 mm vertical spacing'
        self.assertTrue(linked_value('Embedment',20,alt,1))
        self.assertTrue(linked_value('Pitch',320,alt,1))
        self.assertFalse(linked_value('Wire',20,alt,1))
        build='Printed siliceous concrete, open air. Galvanized truss rods.'
        self.assertTrue(construction([build,build]))
        self.assertFalse(construction([build,build.replace('Galvanized','No galvanized')]))

    def test_display(self):
        names=['T_unexposed_avg_C','T_unexposed_max_C']
        data=','.join(names)+'\n1.0,1.0\n2.0,8.0\n14.0,16.0\n'
        self.assertEqual(defensible_radius(data,names),Decimal('.05'))
        self.assertIsNone(defensible_radius(data.replace('2.0,','2.00,'),names))
        txt=stress(data,[0,10,20],[1,2,14],[1,8,16],10,8,8)
        self.assertIn('at 10 min',txt)
        self.assertIn('1.40 °C',txt)
        self.assertIn('at 17 min',txt)

    def test_actions(self):
        msg=outstanding([('83','Check regime',' '),('24','Solver package','X'),
                         ('9a','Record pressures',' '),('92','Administrative hold',' ')])
        self.assertIn('83',msg)
        self.assertIn('9a',msg)
        for tag in ['24','92']:self.assertNotIn(tag,msg)
