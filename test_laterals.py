"""Small, hand-computable coordination and hand-off cases, in millimetres."""
import unittest
from laterals import Offer,optimize,lower
import isometric as iso
import spines


class RouteTests(unittest.TestCase):
    def test_price_extremes(self):
        bids=[Offer(0,1,1,10),Offer(1,2,7,10)]
        for feed,expected in [(-3,30),(1,26),(5,26),(7,26),(12,31)]:
            answer=optimize(2,bids,feed,5)
            self.assertEqual(answer[:3],(expected,expected,2))

    def test_lookahead_and_separation(self):
        # The cheapest first bid leaves too little room for the second.
        offers=[Offer(0,1,10,5),Offer(0,1,9,7),Offer(1,2,13,3)]
        self.assertEqual(optimize(2,offers,12,4)[1],14)
        self.assertIsNone(optimize(2,offers,12,5))
        offers.append(Offer(0,2,13,12,4))
        self.assertEqual(optimize(2,offers,12,4)[1],14)
        self.assertEqual(optimize(2,offers,12,5)[:2],(17,13))

    def test_disjoint_bound(self):
        rows=[dict(x=0,end=20,y=10),dict(x=5,end=15,y=16),dict(x=0,end=20,y=21)]
        self.assertEqual(lower(rows,.8,5,0),48)
        rows[-1]['y']=20
        self.assertEqual(lower(rows,.8,5,0),31)

    def test_stations(self):
        p=dict(width=6000,height=5000,rows=[dict(name='A',x=1000,y=1300,end=5000),
                    dict(name='B',x=1000,y=3000,end=5000)],heads=[],columns=[],
               deflector=3500,tile=500,standoff=500,perimeter=dict(width=(500,500),x=[]))
        segments=iso.plan(p,'Tray',[],200,50,-150,2100,.85,1200)
        self.assertEqual(len(segments),3)
        self.assertEqual(segments[-1]['center'][1],2100)
        self.assertAlmostEqual(sum(x['properties']['Length_mm'] for x in segments),4400)
        p['columns']=[(3000,2100)]
        vx,branches,real=spines.search(p,'Busway',[],200,80,2650,2100,.85,1200,8)
        self.assertEqual(len(branches),2)
        self.assertTrue(all(abs(y-2100)>=410 for _,y,_ in branches))

    def test_assignment(self):
        pipe=iso.segments_for('CHW',100,100,-300,900,450,[(0,900,3200)])
        for n in range(40):
            pipe.append(dict(kind='CRAH',tag='unit-'+str(n),center=[3000,500+n*80,1100]))
        taps=list(iso.taps({},pipe))
        self.assertEqual(len(taps),1)
        self.assertEqual(iso.inspect_taps(pipe,taps,3000)['load_assignments'],40)
        with self.assertRaises(ValueError):iso.inspect_taps(pipe,taps,200)
        with self.assertRaises(ValueError):iso.inspect_taps(pipe,taps+taps,3000)
        taps[0]['properties']['Serves']=taps[0]['properties']['Serves'][:240]
        with self.assertRaises(ValueError):iso.inspect_taps(pipe,taps,3000)

    def test_decline(self):
        for bad in [Offer(0,2,0,1),Offer(0,1,1,0),Offer(0,1,1,float('nan'))]:
            with self.assertRaises(ValueError):optimize(1,[bad],0,1)
