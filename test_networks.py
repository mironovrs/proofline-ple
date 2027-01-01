"""Independent values for series, parallel, reversal and disconnected networks."""
import json
import unittest
from networks import solve


def fixture(system='dc'):
    return {'system':system,
            'nodes':{'V':{'fixed':24},'A':{'demand':2.,'radius':.2,'min':22}},
            'links':[{'from':'V','to':'A','id':'lead','r':.7,'limit':2.1}]}


class NetworkTest(unittest.TestCase):
    def test_linear(self):
        ans=solve(fixture())
        self.assertAlmostEqual(ans['nodes']['A']['value'],22.6)
        self.assertAlmostEqual(ans['nodes']['A']['range'][0],22.46)
        self.assertAlmostEqual(ans['links']['lead']['value'],2.)
        self.assertEqual(ans['links']['lead']['status'],'violation')
        self.assertAlmostEqual(ans['link_witness']['flow'],2.2)
        self.assertAlmostEqual(ans['fixed_demand_dissipation'],2.8)
        self.assertEqual(json.loads(json.dumps(ans,allow_nan=False)),ans)

    def test_decision_and_witness(self):
        x=fixture()
        info=solve(x)['assessment']
        self.assertEqual(info['status'],'violation')
        self.assertEqual(info['first']['id'],'lead')
        self.assertAlmostEqual(info['witness']['margin'],-.1)
        del x['links'][0]['limit']
        self.assertEqual(solve(x)['assessment']['status'],'within')
        x['nodes']['A']['min']=22.8
        info=solve(x)['assessment']
        self.assertEqual(info['first']['kind'],'node')
        self.assertAlmostEqual(info['witness']['demands']['A'],2.2)
        self.assertAlmostEqual(info['witness']['value'],22.46)
        x['nodes']['A']['min']=22.46
        self.assertEqual(solve(x)['assessment']['status'],'review')
        del x['nodes']['A']['min']
        self.assertEqual(solve(x)['assessment']['status'],'no_limits')
        x['nodes']['A'].update(max=22.7)
        self.assertAlmostEqual(solve(x)['assessment']['witness']['value'],22.74)

    def test_opposing_signs(self):
        # A balanced ring: equal demands give zero on the tie. Opposite
        # deviations overload it. Testing only all-high/all-low misses it.
        x={'system':'dc','nodes':{'s':{'fixed':50},'x':{'demand':3,'radius':.6},
                                  'y':{'demand':3,'radius':.6}},
           'links':[dict(id='x1',to='x',r=1,**{'from':'s'}),
                    dict(id='y1',to='y',r=1,**{'from':'s'}),
                    dict(id='bridge',to='y',r=1,limit=.3,**{'from':'x'})]}
        ans=solve(x)
        tie=ans['links']['bridge']
        for value,truth in zip(tie['range'],[-.4,.4]):self.assertAlmostEqual(value,truth)
        self.assertAlmostEqual(tie['value'],0)
        self.assertEqual(tie['status'],'violation')
        self.assertAlmostEqual(abs(ans['link_witness']['flow']),.4)
        self.assertAlmostEqual(sum(ans['link_witness']['demands'].values()),6.)

    def test_parallel_quadratic(self):
        x=fixture('water')
        x['nodes']['A']={'demand':3.,'radius':.45}
        x['links']=[{'id':'one','from':'V','to':'A','k':4,'lift':1},
                    {'id':'two','from':'V','to':'A','k':1,'lift':1}]
        ans=solve(x)
        self.assertAlmostEqual(ans['links']['one']['value'],1.)
        self.assertAlmostEqual(ans['links']['two']['value'],2.)
        self.assertAlmostEqual(ans['nodes']['A']['value'],21.)
        self.assertAlmostEqual(ans['links']['one']['range'][0],.85)
        self.assertAlmostEqual(ans['links']['two']['range'][1],2.30)
        x['links'][1].update(limit=2.2)
        w=solve(x)['assessment']['witness']
        self.assertAlmostEqual(w['value'],2.3)
        self.assertAlmostEqual(w['margin'],-.1)

    def test_all_fixed_and_zero(self):
        x=fixture('air')
        x['nodes']['A']={'fixed':24}
        x['links'][0].update(k=4.,r=0.)
        self.assertEqual(solve(x)['links']['lead']['value'],0.)
        x['nodes']['A']={'fixed':40}
        self.assertAlmostEqual(solve(x)['links']['lead']['value'],-2.)
        x['system']='heat'
        x['links'][0].update(k=0,r=.5)
        self.assertAlmostEqual(solve(x)['links']['lead']['value'],-32.)

    def test_one_way_and_borderline(self):
        x=fixture('water')
        x['nodes']['A']={'demand':-1.,'radius':1.}
        x['links']=[{'id':'drain','from':'V','to':'A','k':.1,'max':0}]
        r=solve(x)
        self.assertEqual(r['links']['drain']['status'],'review')
        self.assertAlmostEqual(r['nodes']['A']['range'][1],24.4)
        self.assertAlmostEqual(r['links']['drain']['range'][0],-2.)
        x['links'][0]['min']=0.
        self.assertEqual(solve(x)['links']['drain']['status'],'violation')

    def test_refusals(self):
        for action in [
            lambda x:x['nodes'].update(b={}),
            lambda x:x['links'][0].update(r=-1.),
            lambda x:x['nodes']['A'].update(radius=-.001),
            lambda x:x['links'][0].update(r=0,k=.01),
            lambda x:x['links'].append(x['links'][0]),
            lambda x:x['nodes']['V'].update(demand=1.),
            lambda x:x['links'][0].update(max=2.1),
            lambda x:x['nodes']['A'].update(demand=float('nan')),
            lambda x:x.update(system='ac')]:
            x=fixture()
            action(x)
            with self.assertRaises(ValueError):solve(x)


if __name__=='__main__':unittest.main()
