"""Independent small order problems with synthetic line types and prices."""
from types import SimpleNamespace as NS
from itertools import product
import math
import unittest
from procurement import portfolios,totals


class Choice(NS):
    def price(self,d):return self.fixed+self.variable*(1-d)


def simple():
    c=NS(id='line',ccc=3,install='tray',current=100,mode='feeder',sets=2)
    p=NS(catalog={('CU','1'):NS(area=5)},max_size=2,lines={'line':c},paths={'line':['line']},
         feeder=2.5,discount=.2,break_ft=199.5,tray=4,use=1.)
    def option(n,cost,amp,drop):
        return Choice(line=c,sets=n,phase=NS(size=str(n),area=8+n),
                      variable=cost,fixed=5*n,length=100*n,width=1.5*n,pct=drop,amp=amp)
    trays=[(3,dict(line=[(option(1,100,100,2.4),)])),(6,dict(line=[(option(2,118,55,1.3),)]))]
    return p,trays


class PortfolioTests(unittest.TestCase):
    def test_exact_break_and_buffer(self):
        p,trays=simple()
        self.assertEqual(totals(p.lines.values()),[3,6])
        options=portfolios(p,{},trays)
        self.assertEqual([x.ntray for x in options],[3,6])
        self.assertAlmostEqual(min(s.cost for s in options),104.4)
        p.break_ft=201
        self.assertEqual(min(s.cost for s in portfolios(p,{},trays)),105)
        self.assertEqual(min(s.cost for s in portfolios(p,{},trays,uplift=.01)),128)
        self.assertEqual(portfolios(p,{},trays,uplift=.12),[])
        p.tray=2
        self.assertEqual(portfolios(p,{},trays,reserve=.2),[])
        with self.assertRaises(ValueError):portfolios(p,{},trays,reserve=-.5)

    def test_no_discount(self):
        p,trays=simple()
        p.discount=0.
        p.break_ft=10
        self.assertEqual(len(portfolios(p,{},trays)),2)
        p.discount=.2
        p.break_ft=math.inf
        self.assertEqual(min(s.cost for s in portfolios(p,{},trays)),105)

    def test_shared_tray_counts(self):
        self.assertEqual(totals([]),[0])
        entries=[NS(ccc=n,sets=m) for n,m in [(3,3),(4,2),(2,2),(2,3)]]
        expected=sorted(set(map(sum,product(*[range(c.ccc,c.ccc*c.sets+1,c.ccc) for c in entries]))))
        self.assertEqual(totals(entries),expected)
        self.assertEqual(len(totals([NS(ccc=3,sets=4)]*45)),136)
