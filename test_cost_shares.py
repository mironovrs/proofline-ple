import unittest
from fractions import Fraction
from types import SimpleNamespace
from cost_shares import apportioned,bills,table


class Sharing(unittest.TestCase):
    def test_partial_attendance_and_union(self):
        uses = [('a',8,14,2),('b',14,16,2)]
        self.assertEqual(bills(uses,150,12),{'a':Fraction(375,2),'b':Fraction(225,2)})
        split = [('a',8,11,1),('a',11,14,1),('b',14,16,2),('x',19,30,0)]
        self.assertEqual(bills(reversed(split),150,12),bills(uses,150,12))
        held = [('a',23,25,None),('a',22,24,None),('b',25,27,None)]
        self.assertEqual(bills(held,96,24,reserved=True),{'a':128,'b':64})
        held.append(('b',24,25,None))
        with self.assertRaises(ValueError):
            bills(held,96,24,reserved=True)
        for invalid in [[('a',0,1,2)],[('a',0,2,1),('b',1,3,1)]]:
            with self.assertRaises(ValueError):
                bills(invalid,20,12)

    def test_cost_closure(self):
        s,p,d = [],{},[]
        for k,a,b,gallons in [('A',0,6,120),('B',6,8,60)]:
            s.append(dict(circuit_id=k,stage='INITIAL_FLUSH',start_h=a,finish_h=b,water_draw_gal=gallons,
                          crew_id='crew',skid_id='u'))
            p[k,'INITIAL_FLUSH']=dict(circuit_volume_gal=gallons,system_volume_gal=gallons,
                  flow_gpm=1,passes=1,discharge_route='SEWER',discharge_volume_gal=gallons)
            d.append(dict(circuit_id=k,product_id='salt',packages=1))
        def alloc():
            return apportioned(s,p,d,{'A':{},'B':{}},{'u':SimpleNamespace(rent=100)},
                               {'salt':{'price':12}},{},{'shift_price':90,'discharge':5},
                               dict(skid_rental=100,attended_shifts=90,water=18,discharge=.9,haul=0,chemicals=24))
        parts=alloc()
        self.assertEqual(list(parts['A'].values()),[75,60,12,Fraction(3,5),0,12])
        self.assertIn('159.60',table(parts))
        s[0]['finish_h']=3
        s[0]['water_draw_gal']=60
        s.append(dict(s[0],start_h=3,finish_h=6))
        self.assertEqual(alloc(),parts)
        d[0]['packages']=2
        with self.assertRaises(ValueError):
            alloc()
