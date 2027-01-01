"""Bounds from serialized fields, including physical conversions and joint totals."""
from fractions import Fraction as F
import json
import unittest
from balance import reconcile
from metrology import Range


class Bounds(unittest.TestCase):
    def test_straddles(self):
        plan={'mode':'interval','unit':'kW','sense':'<=','tolerance':0,
              'left':dict(file='readings.csv',by=['tag'],product={'I':'A','U':'V'},resolution={'I':.1}),
              'right':dict(file='capacity.csv',by=['tag'],product={'capacity':'kW'})}
        data={'readings.csv':b'tag,I,U\nC01,5.00,200\nC02,6.6,200\nC03,6.5,200\n',
              'capacity.csv':b'tag,capacity\nC03,1.3\nC01,1.01\nC02,1.3\n'}
        answer=reconcile(plan,data)
        self.assertEqual([answer[k] for k in ['certified','unresolved','violated']],[1,1,1])
        self.assertEqual(answer['margin_bounds'],[-.03,-.02,-.01])
        self.assertFalse(answer['ok'])
        plan['left']['radius']={'I':.2}
        with self.assertRaises(ValueError):reconcile(plan,data)

    def test_zero_crossing(self):
        x=Range.reading(F(-1),F(2))
        y=Range.reading(F(1),F(3))
        self.assertEqual(x*y,Range(-12,-1,6))
        self.assertEqual((x*y).margin('==',F(2)),Range(-10,1,2))
        self.assertEqual((x*y).margin('>=',F(1)),Range(-11,0,7))

    def test_heat(self):
        plan={'mode':'interval','unit':'kW','sense':'>=','tolerance':0,
              'left':dict(file='readings.csv',by=['area'],product={'mass':'kg/s','c':'kJ_per_kgK','dT':'delta_degF'},
                          radius={'mass':.1},sum=True),
              'right':dict(file='load.json',by=['id'],product={'load':'W'})}
        table={'readings.csv':b'area,mass,c,dT\nB1,2,4.2,18\nB1,3,4.2,18\n',
               'load.json':b'[{"id":"B1","load":200000}]'}
        check=reconcile(plan,table)
        self.assertTrue(check['ok'])
        self.assertEqual(check['margin_bounds'],[1.6,10,18.4])
        plan['left']['product']['dT']='degF'
        with self.assertRaises(ValueError):reconcile(plan,table)

    def test_voltage_drop(self):
        plan={'mode':'interval','unit':'V','tolerance':.0002,
              'left':dict(file='wire.csv',by=['id'],product={'A':'A','distance':'ft','R':'ohm/kft'}),
              'right':dict(file='report.csv',by=['id'],product={'drop':'mV'})}
        data={'wire.csv':b'id,A,distance,R\nA,50,100,.32\n','report.csv':b'id,drop\nA,1600\n'}
        self.assertTrue(reconcile(plan,data)['ok'])
        plan['left']['radius']={'R':.01}
        self.assertEqual(reconcile(plan,data)['unresolved'],1)
        plan['left']['radius']={'K':.2}
        with self.assertRaises(ValueError):reconcile(plan,data)

    def test_exact_key(self):
        plan={'mode':'interval','unit':'kW','tolerance':0,
              'left':dict(file='a.csv',by=['id'],product={'x':'kW'}),
              'right':dict(file='b.csv',by=['id'],product={'y':'W'})}
        result=reconcile(plan,{'a.csv':b'id,x\n07,1.5','b.csv':b'id,y\n7,1500'})
        self.assertFalse(result['ok'])
        self.assertEqual(result['only_left'],1)
        self.assertEqual(result['only_right'],1)
