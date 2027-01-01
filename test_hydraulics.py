"""Independent balance on a branch with tabulated heads."""
import unittest
from hydraulics import Pipe, Pump, envelopes, confirm


def make_row(o):
    return dict(governing_segment=o['segment'],governing_id_in=o['diameter'],velocity_fps=round(o['velocity'],6),
                reynolds=round(o['reynolds'],6),required_head_ft=round(o['required'],6),
                skid_head_avail_ft=round(o['available'],6),flow_gpm=o['flow'])


class Hydraulics(unittest.TestCase):
    def setUp(self):
        main=Pipe('main',3,60,1,48,.00015)
        branches=Pipe('parallel',2,27,3,15,.00012)
        hose=Pipe('hose',2,45,1,4,.0002)
        self.units=[Pump('A',((70,74),(80,70),(145,41)),hose,10,7),
                    Pump('B',((62,78),(105,61),(140,45)),hose,10,6)]
        self.g=dict(pipes=[main,branches],losses=[(5,100,16)],lift=25.,nu=1.2e-5,speed=1.,screen=(4,70))
        self.choices=envelopes(self.g['pipes'],self.units,self.g['losses'],25,1.2e-5,1.,(4,70),20,.99)

    def test_curve_origin_and_ceiling(self):
        self.assertEqual(len(set(o['units'] for o in self.choices)),3)
        for o in self.choices:
            units=[u for u in self.units if u.unit in o['units']]
            self.assertLessEqual(o['flow'],100*(16/5)**.5)
            self.assertGreaterEqual(o['flow']/len(units),max(p.curve[0][0] for p in units))
            self.assertGreaterEqual(confirm(make_row(o),self.g,units,.99),0)

    def test_inconsistent_rows(self):
        o=next(o for o in self.choices if len(o['units'])==2)
        row=make_row(o)
        for k in row:
            bad=dict(row)
            bad[k]='other' if k=='governing_segment' else bad[k]+1
            with self.subTest(k=k), self.assertRaises(ValueError):
                confirm(bad,self.g,self.units,.99)
        with self.assertRaisesRegex(ValueError,'pressure drop'):
            confirm(row,dict(self.g,losses=[(7,100,3)]),self.units,.99)

    def test_no_intersection(self):
        self.assertFalse(envelopes(self.g['pipes'],self.units,[(2,20,1)],0,1.2e-5,1.,(4,70),20))
        with self.assertRaisesRegex(ValueError,'pump curve'):
            u=Pump('C',((70,74),(78,78)),self.units[0].hose,10,7)
            envelopes(self.g['pipes'],[u],[],0,1.2e-5,1.,(4,70),20)

    def test_single_setting(self):
        fixed=Pump('C',((100.,180.),(100.000006,177.)),self.units[0].hose,10,7)
        grid=envelopes(self.g['pipes'],[fixed],[],0,1.2e-5,1.,(4,70),20)
        self.assertEqual(len(grid),1)
        self.assertEqual(grid[0]['interval'],(100.,100.))
        self.assertEqual(grid[0]['next_stop'],'curve')
        missing=Pump('D',((100.000002,180.),(100.000006,177.)),self.units[0].hose,10,7)
        self.assertEqual(envelopes(self.g['pipes'],[missing],[],0,1.2e-5,1.,(4,70),20),[])

    def test_flow_ticks(self):
        for bank in (False,True):
            g=self.g
            test=envelopes(g['pipes'],self.units,g['losses'],g['lift'],g['nu'],g['speed'],g['screen'],
                           20,.99,scale=1,all_banks=bank)
            for ids in (['A'],['B'],['A','B']):
                fleet=[p for p in self.units if p.unit in ids]
                ok=[]
                for n in range(1,300):
                    u=n/len(ids)
                    if min(x.evaluate(n,g['nu'])[0] for x in g['pipes'])<1:continue
                    if 5*(n/100)**2>16:continue
                    h=25+sum(p.evaluate(n,g['nu'])[2] for p in g['pipes'] if bank or p.legs==1)
                    h+=5*(n/100)**2+4*(u/70)**2
                    if all(.99*p.pressure(u)>=h+p.hose.evaluate(u,g['nu'])[2] for p in fleet):
                        ok.append(n)
                got=[x for x in test if list(x['units'])==ids]
                if not ok:self.assertFalse(got)
                else:
                    self.assertEqual(got[-1]['interval'],(min(ok),max(ok)))
                    self.assertEqual(got[-1]['flow'],max(ok))
                    self.assertTrue(all(v['flow'] in ok for v in got))
