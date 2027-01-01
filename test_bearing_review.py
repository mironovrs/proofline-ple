"""Independent small checks of construction costs and pressure verification."""
import itertools
from types import SimpleNamespace as Record
import unittest
from unittest.mock import patch

import bearing_review as br


def sample():
    p=Record(layers=[Record(phi=21,wt=114,coh=.15),Record(phi=27,wt=120,coh=.08),Record(phi=36,wt=126,coh=.03)],
             water=62.,tz={21:(15.,8.,5.),27:(22.,15.,12.),36:(50.,35.,34.)},season=1.,drained_model=True,
             maxbar=12,rho=.0018,thick=.002)
    unit=Record(first=4.5,second=11.,service=21)
    pad=Record(fs=3.,gwt=3.25)
    return p,pad,unit


class Checks(unittest.TestCase):
    def test_equal_weight_limit(self):
        p,pad,u=sample()
        p.layers=[p.layers[0]]*3
        base=br.pressure(p,pad,u,5,8,2,7)
        submerged=br.pressure(p,pad,u,5,8,2,2)
        partial=br.pressure(p,pad,u,5,8,2,6)
        for a,b,c in zip(base,submerged,partial):
            self.assertGreater(a,c)
            self.assertAlmostEqual(c,.2*b+.8*a,places=11)
        # Plane above the base changes surcharge as well as submerged volume.
        self.assertTrue(all(x<y for x,y in zip(br.pressure(p,pad,u,5,8,2,1),submerged)))

    def test_scalar_verification_reads_design_values(self):
        p,pad,unit=sample()
        a=br.pressure(p,pad,unit,7,9,3,pad.gwt)
        b=br.pressure(p,pad,unit,7,9,3,pad.gwt-p.season)
        entry=dict(bar_size=5,bar_spacing_in=8,thickness_in=18,reinforcement_ratio=round(.31/144,10),
                   B_in=84,L_in=108,q_allow_net_ksf=round(min(*a[1:],*b[1:]),7))
        self.assertEqual(len(br.verify(p,pad,unit,entry,36)),3)
        for k,v in [('B_in',87),('L_in',105),('bar_size',4),('bar_spacing_in',9),
                    ('reinforcement_ratio',.0028),('q_allow_net_ksf',entry['q_allow_net_ksf']+.02)]:
            with self.assertRaises(ValueError):br.verify(p,pad,unit,{**entry,k:v},36)
        p.drained_model=False
        with patch.object(br,'pressure',return_value=(.51,1.3,1.4)):
            with self.assertRaises(ValueError):br.verify(p,pad,unit,{**entry,'q_allow_net_ksf':1.3},36)
            br.verify(p,pad,unit,{**entry,'q_allow_net_ksf':.51},36)

    def test_tied_and_unfavorable_piers(self):
        costs=[(5,3),(8,9),(3,3),(2,0),(7,6)]
        for slots in [1,2,3,7]:
            for price in [0,1.2,3.8,25]:
                vals=br.fleet(costs,slots,price)
                for k,v in enumerate(vals):
                    brute=min(sum(c[int(j in combo)] for j,c in enumerate(costs)) for combo in
                              itertools.combinations(range(len(costs)),k))
                    self.assertAlmostEqual(v,brute+((k+slots-1)//slots)*price)
        with self.assertRaises(ValueError):br.fleet(costs,0,20)
        with self.assertRaises(ValueError):br.fleet([(0,float('nan'))],2,10)


if __name__=='__main__':unittest.main()
