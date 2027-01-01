from unittest import TestCase
import numpy as np
from reset_scan import grid,search


class ResetScan(TestCase):
    def test_grid(self):
        np.testing.assert_equal(grid(-.004,.0203),[0.,.01,.02])
        np.testing.assert_equal(grid(48.5,48.5),[48.5])
        with self.assertRaises(ValueError):grid(0.,900.)

    def test_repeated_ties_and_discontinuity(self):
        weather=np.array([4.,1.,1.,3.,5.,0.,6.,-.25])
        floors=np.array([2.,3.,3.2,4.7,5.,6.,6.2])
        offsets=np.array([0.,.3,.7,1.,2.,3.3,4.])
        design=4.5
        def model(f,o):
            t=np.maximum(f[:,None],weather+o[:,None])
            work=np.where(t>=5.,1.35,1.)*(t-5.3)**2
            water=(.09+.05*np.cos(t)**2)
            peak=.07*t+.33*(t<4.)
            other=.11*t
            event=np.maximum(f,o+design)*.146
            return work,water,peak,other,event
        def sample(x,reverse):
            return model(np.full_like(x,2.),x) if reverse else model(x,np.zeros_like(x))
        reserves=(0.,.03,.12,.99)
        expected={k:[] for k in reserves}
        for f in floors:
            for o in offsets:
                cost,water,peak,other,event=model(np.array([f]),np.array([o]))
                usage=max(float(event[0]),np.sum(water),np.max(peak))
                rating=max(usage,np.max(other))
                for k,options in expected.items():
                    if usage<=1-k and rating<=1.+1.e-9:
                        options.append((np.sum(cost)+2.*np.max(peak)+34.,usage,rating))
        self.assertGreater(len(expected[0]),len(expected[.12]))
        for block in (7,19,100):
            res=search(weather,floors,offsets,design,sample,34.,2.,reserves,batch=3,tile=block)
            self.assertEqual((res.pairs,res.profiles),(49,14))
            for s,rows in expected.items():
                self.assertEqual(res.passes[s],len(rows))
                chosen=res.choices[s]
                if not rows:
                    self.assertIsNone(chosen)
                    continue
                self.assertAlmostEqual(chosen.cost,min(rows)[0],10)
                a,b,c,d,e=model(np.array([chosen.floor]),np.array([chosen.offset]))
                self.assertAlmostEqual(chosen.cost,a.sum()+2*c.max()+34.)
                self.assertAlmostEqual(chosen.metered,max(float(e[0]),b.sum(),c.max()))
                self.assertAlmostEqual(chosen.worst,max(chosen.metered,d.max()))

    def test_invalid_profiles(self):
        def wrong(x,reverse):
            z=np.zeros((len(x),1))
            return z,z,z,z+np.nan,z.ravel()
        with self.assertRaises(ValueError):search([1],[1],[1],1,wrong,0,1)
        with self.assertRaises(ValueError):search([1],[1],[1],1,wrong,0,-1)
        with self.assertRaises(ValueError):search([1],[1],[1,1],1,wrong,0,1)
