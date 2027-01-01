"""Synthetic physical balances including repeated uncertain observations."""
import asyncio
from fractions import Fraction
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from balance import reconcile,perform
from enclosure import coefficients


def relation(columns,left,right,unit,sense='<=',tolerance=0):
    return dict(mode='equation',inputs=[dict(file='a.csv',by=['tag'],columns=columns)],
                left=left,right=right,unit=unit,sense=sense,tolerance=tolerance)


class Equations(unittest.TestCase):
    def setUp(self):
        self.mixer=relation({'f':['damper','%',5],'a':['warm','kW'],'b':['cool','W'],'cap':['limit','kW']},
                            'f*a+(1-f)*b','cap','W')
        self.source={'a.csv':b'tag,damper,warm,cool,limit\nS,60,10,9600,9.89\n'}
        self.power=relation({'i':['amps','A',2],'v':['V','V'],'r':['R','ohm'],'p':['limit','W']},
                             'i*(v-i*r)','p','W')
        self.values={'a.csv':b'tag,amps,V,R,limit\nC,4,10,1,25\n'}

    def test_degree_elevation(self):
        self.assertEqual(coefficients(2,3,Fraction(-1),Fraction(1)),[1,Fraction(-1,3),Fraction(-1,3),1])
        self.assertEqual(coefficients(4,4,Fraction(-2),Fraction(3)),[16,-24,36,-54,81])

    def test_shared_reading(self):
        result=reconcile(self.mixer,self.source)
        self.assertTrue(result['ok'])
        self.assertEqual(result['margin_bounds'],[30,50,70])
        self.assertNotIn('counterexample',result)

    def test_joint_uncertainty(self):
        self.mixer['inputs'][0]['columns']['a'].append(.1)
        result=reconcile(self.mixer,self.source)
        self.assertFalse(result['ok'])
        self.assertEqual(result['worst_state'],'unresolved')
        self.assertEqual(result['margin_bounds'],[-35,50,125])
        self.assertEqual(result['counterexample']['values']['a'],['101/10','kW'])
        self.assertEqual(result['counterexample']['margin'],'-35')
        self.assertEqual(result['counterexample']['key'],('S',))

    def test_refine_unresolved(self):
        result=reconcile(self.power,self.values)
        self.assertEqual(result['quadratic_checks'],1)
        self.assertTrue(result['ok'])
        self.assertEqual(result['residual_bounds'],[-9,-1,0])
        self.values['a.csv']=self.values['a.csv'].replace(b',25',b',24.9')
        hit=reconcile(self.power,self.values)
        self.assertEqual(hit['counterexample']['values']['i'],['5','A'])
        self.assertEqual(hit['counterexample']['margin'],'-1/10')
        self.assertEqual(hit['worst_state'],'unresolved')

    def test_non_dyadic_maximum(self):
        # The maximum is 25 at x=5/3. No finite binary bisection of [1,3]
        # lands there. The valid inequality may remain inconclusive.
        plan=relation({'i':['A','A',1],'v':['V','V'],'r':['R','ohm'],'p':['P','W']},
                      'i*(v-i*r)','p','W')
        result=reconcile(plan,{'a.csv':b'tag,A,V,R,P\na,2,30,9,25\n'})
        self.assertEqual(result['certified'],1)
        self.assertEqual(result['residual_bounds'],[-16,-1,0])
        case=reconcile(plan,{'a.csv':b'tag,A,V,R,P\na,2,30,9,24.5\n'})
        self.assertEqual(case['counterexample']['values']['i'],['5/3','A'])
        self.assertEqual(case['counterexample']['residual'],'1/2')

    def test_tangent_quartic_hold(self):
        plan=relation({'x':['value','1',1]},'-(3*x-5)^4','0','1')
        result=reconcile(plan,{'a.csv':b'tag,value\na,2\n'})
        self.assertEqual(result['unresolved'],1)
        self.assertNotIn('counterexample',result)
        self.assertEqual(result['subdivisions'],12)

    def test_singular_extremum(self):
        plan=relation({'x':['x','1',3],'y':['y','1',2]},'-(x-y-0.1)^2','0','1')
        result=reconcile(plan,{'a.csv':b'tag,x,y\na,1,1\n'})
        self.assertEqual(result['margin_bounds'],[0,.01,26.01])
        self.assertTrue(result['ok'])

    def test_interior_and_boundary(self):
        plan=relation({'x':['x','1',4],'y':['y','1',2]},'(x+y-2)^2+3*(y-0.5)^2','0','1','>=')
        result=reconcile(plan,{'a.csv':b'tag,x,y\na,0,0\n'})
        self.assertTrue(result['ok'])
        self.assertEqual(result['margin_bounds'],[0,4.75,82.75])
        plan['right']='0.01'
        case=reconcile(plan,{'a.csv':b'tag,x,y\na,0,0\n'})
        self.assertEqual(case['counterexample']['values'],{'x':['3/2','1'],'y':['1/2','1']})
        # A boundary minimum on x=4 with stationary y=1.25.
        plan['left']='(x+y-9)^2+3*y^2'
        plan['right']='18.75'
        self.assertTrue(reconcile(plan,{'a.csv':b'tag,x,y\na,0,0\n'})['ok'])

    def test_mixed_temperature_sources(self):
        plan=relation({'m':['mass','kg'],'cp':['Cp','kJ_per_kgK'],'a':['Tin','degC']},
                      'm*cp*(b-a)','w','kWh','==')
        plan['inputs'].append(dict(file='b.json',by=['id'],columns={'b':['Tout','degF'],'w':['energy','Wh']}))
        data={'a.csv':b'tag,mass,Cp,Tin\nA,20,3.6,20\nB,10,3.6,10\n',
              'b.json':b'[{"id":"B","Tout":68,"energy":100},{"id":"A","Tout":86,"energy":200}]'}
        fake=SimpleNamespace(session=SimpleNamespace(read_file=AsyncMock(side_effect=data.get)),path=lambda name:name)
        result,hashes=asyncio.run(perform(fake,json.dumps(plan)))
        self.assertTrue(result['ok'])
        self.assertEqual(result['matched'],2)
        self.assertEqual(set(hashes),set(data))
        data['b.json']=data['b.json'].replace(b'200',b'210')
        result=reconcile(plan,data)
        self.assertEqual(result['violated'],1)
        self.assertEqual(result['counterexample']['key'],('A',))
        data['b.json']=data['b.json'].replace(b'"B"',b'"D"')
        with self.assertRaises(ValueError):reconcile(plan,data)

    def test_signs_and_impedance(self):
        p=relation({'v':['V','V'],'i':['I','A',.1],'r':['R','mohm']},'v','2*i*r','mV','>=')
        out=reconcile(p,{'a.csv':b'tag,V,I,R\nalpha,.12,3,20\nbeta,.02,3,20\n'})
        self.assertEqual((out['violated'],out['unresolved']),(1,1))
        self.assertEqual(out['margin_bounds'],[-104,-100,-96])
        self.assertEqual(out['key'],('beta',))

    def test_invalid_claims(self):
        for bad in ['i+v+r','i**v*r','i*v + r','i*v*2**8*r','__import__("os")','v/(1/i)+i*i*r',
                    'i*0+12*r+v','i*v-i*i*r+p-p+1','i*r+v','i*v-r*i*i/(2-2)']:
            with self.subTest(expression=bad),self.assertRaises(ValueError):
                reconcile(dict(self.power,left=bad),self.values)
        for temp in ['a+b','a*2-b','a/b','b*b-a*a','-a-b']:
            p=relation({'a':['x','degC'],'b':['y','degF'],'d':['dz','delta_K']},temp,'d','delta_K')
            with self.assertRaises(ValueError):reconcile(p,{'a.csv':b'tag,x,y,d\nx,0,50,10\n'})
        self.mixer['inputs'][0]['columns']['b']=['warm','W']
        with self.assertRaises(ValueError):reconcile(self.mixer,self.source)
