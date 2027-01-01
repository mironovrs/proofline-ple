from copy import deepcopy
import itertools
import math
import unittest

import feeder


def sample():
    return dict(system='radial3',nodes={'tx':dict(fixed=400),'m':dict(kw=80,kvar=30,min=380)},
        links=[{'from':'tx','to':'m','id':'c1','r':.05,'x':.025,'limit':140}])


def exact(v,kw,kvar,r,x):
    """High-voltage root of the two-bus magnitude equation."""
    s=complex(kw,kvar)*1000
    a=complex(r,x)*s.conjugate()
    b=v*v-2*a.real
    y=(b+math.sqrt(b*b-4*abs(a)**2))/2
    return math.sqrt(y),abs(s)/math.sqrt(3*y)


class FeederTests(unittest.TestCase):
    def test_exact(self):
        for p,q in [(100,0),(50,40),(-55,18),(-10,-50),(0,0)]:
            d=sample()
            d['nodes']['m'].update(kw=p,kvar=q)
            z=feeder.solve(d)
            v,i=exact(400,p,q,.05,.025)
            self.assertAlmostEqual(z['links']['c1']['value'],i,7)
            self.assertAlmostEqual(z['nodes']['m']['value'],v,7)
            self.assertAlmostEqual(z['source_kw'],p+3*.05*i*i/1000,7)
            self.assertAlmostEqual(z['source_kvar'],q+3*.025*i*i/1000,7)
            self.assertLess(z['power_residual_va'],1.e-5)

    def test_enclosure(self):
        d=sample()
        d['nodes']['m'].update(dkw=10,dkvar=9)
        d['nodes']['tx']['radius']=2
        z=feeder.solve(d)
        self.assertLess(z['contraction'],1)
        for v,p,q in itertools.product([398,400,402],[70,77,90],[21,30,39]):
            for x,row in zip(exact(v,p,q,.05,.025),[z['nodes']['m'],z['links']['c1']]):
                self.assertLessEqual(row['range'][0],x)
                self.assertGreaterEqual(row['range'][1],x)
        witness=z['assessment']['witness']
        self.assertEqual(z['assessment']['status'],'violation')
        w=witness['demands']['m']
        vv,ii=exact(witness['source_v'],w['kw'],w['kvar'],.05,.025)
        self.assertAlmostEqual(ii,witness['value'])
        self.assertGreater(ii,witness['limit'])

    def test_unsettled_screen(self):
        d=sample()
        d['nodes']['m']['dkvar']=8.
        d['links'][0]['limit']=134.
        z=feeder.solve(d)
        self.assertEqual(z['assessment']['status'],'review')
        self.assertIsNone(z['assessment']['witness'])
        self.assertLess(z['links']['c1']['sampled'][1],134)
        d['nodes']['m']['kw']=2000
        z=feeder.solve(d)
        self.assertEqual(z['assessment']['status'],'review')
        self.assertIsNone(z['assessment']['witness'])

    def test_cancellation(self):
        d=sample()
        d['nodes']['hub']={}
        d['nodes']['pv']=dict(kw=-80,kvar=-30)
        d['links'][0].update({'from':'hub','r':0,'x':0})
        d['links'].extend([{'from':'hub','to':'pv','r':0,'x':0,'id':'pv'},
                           {'from':'tx','to':'hub','r':.02,'x':.02,'id':'main'}])
        z=feeder.solve(d)
        self.assertEqual(z['assessment']['status'],'within')
        self.assertEqual(z['links']['main']['value'],0)
        self.assertGreater(z['links']['pv']['value'],100)
        self.assertEqual(z['loss_kw'],0)

    def test_topology(self):
        for bad in [{'from':'m'},{'to':'tx'},{'r':-1},{'r':float('nan')},{'k':.1},{'limit':None}]:
            d=sample()
            d['links'][0].update(bad)
            self.assertRaises(ValueError,feeder.solve,d)
        for bad in [{'units':'VA'},{'kw':True},{'dkw':-1},{'fixed':400},{'max':-1}]:
            d=sample()
            d['nodes']['m'].update(bad)
            self.assertRaises(ValueError,feeder.solve,d)

    def test_permutation(self):
        d=sample()
        e=deepcopy(d)
        e['nodes']={'m':e['nodes']['m'],'tx':e['nodes']['tx']}
        self.assertEqual(feeder.solve(d),feeder.solve(e))

    def test_no_threshold(self):
        d=sample()
        del d['links'][0]['limit']
        del d['nodes']['m']['min']
        self.assertEqual(feeder.solve(d)['assessment']['status'],'no_limits')

    def test_slow_two_bus(self):
        d=sample()
        d['links'][0].update(r=.1,x=0)
        d['nodes']['m'].update(kw=399.999,kvar=0.)
        z=feeder.solve(d)
        u,i=exact(400,399.999,0.,.1,0.)
        self.assertAlmostEqual(z['nodes']['m']['value'],u)
        self.assertAlmostEqual(z['links']['c1']['value'],i)
        self.assertEqual(z['assessment']['status'],'violation')
        d['nodes']['m']['kw']=400.001
        self.assertEqual(feeder.solve(d)['assessment']['status'],'review')
