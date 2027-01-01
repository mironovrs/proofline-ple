from unittest import TestCase
from fractions import Fraction
from copy import deepcopy
import proof_bound as pb


def example():
    return dict(variables={'x':{'max':5,'cost':4},'y':{'max':5,'cost':4}},
                rows=[dict(a={'x':3,'y':3},min=10)])


class Bounds(TestCase):
    def test_rounding_with_sign(self):
        data=example()
        values={'x':2,'y':2}
        f=pb.generate(data,values)
        p=pb.evaluate(f,[[0,'4/3']])
        self.assertEqual(p['before_rounding'],'40/3')
        self.assertTrue(p['optimal'])
        self.assertEqual(p['lower'],'16')
        f=pb.round_rows(f)
        self.assertEqual(f.planes[1][1],-12)
        r=pb.evaluate(f,[[1,'4/3']])
        self.assertEqual(r['before_rounding'],'16')
        self.assertEqual(r['gap'],'0')
        replay={**r,'weights':[[1,'4/3']]}
        self.assertTrue(pb.replay(data,values,replay)['optimal'])
        self.assertRaises(ValueError,pb.replay,data,values,{**replay,'lower':'17'})
        data['rows'][0]['min']=8
        self.assertRaises(ValueError,pb.replay,data,values,replay)

    def test_negative_cost_and_constant(self):
        model=example()
        model['variables']['x']={'min':1.5,'max':1.5,'integer':False,'cost':1.5}
        model['variables']['y']['cost']=-3
        model['rows'][0]={'a':{'x':1,'y':1},'max':4.7}
        f=pb.round_rows(pb.generate(model,{'x':1.5,'y':3}))
        self.assertEqual(f.planes[1][1],Fraction(9,2))
        result=pb.evaluate(f,[[1,'3']])
        self.assertTrue(result['optimal'])
        self.assertEqual(result['cost'],'-27/4')
        model['variables']['x']['min']=1.
        f=pb.round_rows(pb.generate(model,{'x':1.5,'y':3}))
        self.assertEqual(len(f.planes),1)
        self.assertIsNone(pb.evaluate(f,[])['step'])

    def test_common_motion_and_fractional_scenario(self):
        model=example()
        row=model['rows'][0]
        row.update(drivers={'ambient':{'a':{'x':4,'y':-4}},'delivery':{'offset':-3},
                            'pressure':{'a':{'x':1}}},gamma=1.5,min=8)
        f=pb.generate(model,{'x':2,'y':2})
        self.assertFalse(f.issues)
        self.assertEqual(f.active['margin'],'0')
        self.assertEqual(f.active['worst'],'8')
        self.assertEqual(f.active['shock'],{'delivery':'1','pressure':'-1/2'})
        f=pb.generate(model,{'x':3,'y':1})
        self.assertTrue(f.issues)
        self.assertIn('ambient',f.active['shock'])
        self.assertRaises(ValueError,pb.evaluate,f,[[1,'-0.1']])
        self.assertRaises(ValueError,pb.evaluate,f,[[0,'1'],[0,'1']])
        row['radius']={}
        self.assertRaises(ValueError,pb.generate,model,{'x':2,'y':2})

    def test_no_rounding_through_a_continuous_variable(self):
        d=example()
        d['variables']['x']['integer']=False
        f=pb.generate(d,dict(x=1.3333333333333333,y=2))
        self.assertTrue(f.issues)
        self.assertFalse(pb.evaluate(f,[])['optimal'])
        d['variables']['x']['integer']=True
        d['rows']=[dict(a={'x':3},max=20,radius={'x':1},gamma=.5)]
        p=pb.generate(d,dict(x=4.5,y=1))
        self.assertTrue(p.issues)


class Program(TestCase):
    def test_tree(self):
        import robust
        for model in [example(),dict(variables={'x':{'max':6,'cost':2},'y':{'max':6,'cost':1}},
            rows=[dict(a={'x':3,'y':2},min=10,drivers={'balance':{'a':{'x':3,'y':-3}}})])]:
            result=robust.solve(model)
            self.assertTrue(result['certificate']['feasible'])
            self.assertTrue(pb.replay(model,result['values'],result['certificate'])['feasible'])

    def test_shared_factor_saves_one_unit(self):
        import robust
        data=example()
        row=data['rows'][0]
        row.update(a={'x':1,'y':1},min=2,drivers={'drift':{'a':{'x':.25,'y':-.25}}})
        result=robust.solve(data)
        self.assertEqual(result['values'],{'x':1,'y':1})
        self.assertTrue(result['certificate']['optimal'])
        self.assertEqual(result['cost'],8)
        row.pop('drivers')
        row['radius']={'x':.25,'y':.25}
        self.assertEqual(robust.solve(data)['cost'],12)
