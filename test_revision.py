"""Synthetic tests for integrating review decisions with the drawing issue."""
from datetime import date
import itertools
import random
from types import SimpleNamespace as NS
import unittest

from issueplan import batches
from revision_issue import audit_charges,check_prose
from viewgraph import discretionary,sweep


class ReviewTests(unittest.TestCase):
    def test_budget(self):
        # Exhaustive assignments include infeasible cases and the secondary page limit.
        rng=random.Random(44)
        for _ in range(60):
            cap=10
            limit=rng.randint(2,5)
            n=rng.randint(1,5)
            sheets=[NS(prefix=k,size=rng.randint(1,6)) for k in range(n) for _ in range(rng.randint(1,3))]
            best=None
            for count in range(1,n+1):
                for assignment in itertools.product(range(count),repeat=n):
                    loads=[[s.size for s in sheets if assignment[s.prefix]==i] for i in range(count)]
                    if all(sum(load)<=cap and len(load)<=limit for load in loads):
                        best=count
                        break
                if best:break
            bins=batches(sheets,cap,limit)
            self.assertEqual(len(bins) if bins else None,best)
            if bins:
                for k in range(n):
                    self.assertEqual(sum(any(s.prefix==k for s in group) for group in bins),1)

    def test_view_resolution(self):
        a,b,c,d,e=[('A',1),('B',1),('C',2),('C',3),('D',1)]
        edges={a:[b],b:[a,c],d:[e]}
        self.assertEqual(sweep(edges,a),{a,b,c})

    def test_source_overlap(self):
        words=['term'+chr(97+i) for i in range(18)]
        source=' '.join(words)
        candidate=' 37, b & '.join(words[1:-1]).upper()
        check_prose([' '.join(words[:15])],[source])
        with self.assertRaises(ValueError):check_prose([candidate],[source])

    def test_directive(self):
        c=NS(reason='',kind='CLARIFICATION',significance='LOW',data={'basis_for_concern':'Reviewer preference'})
        self.assertTrue(discretionary(c))
        c.data['basis_for_concern']='Local code dictates separation'
        self.assertFalse(discretionary(c))
        c.data['basis_for_concern']='A mandatory requirement overrides the drafting preference'
        self.assertFalse(discretionary(c))

    def test_same_total_wrong_items(self):
        p=NS(start=date(2030,1,1),speed=2,bdays=1,ndays=1,pre=4,post=2,
             setup=400,sheet=100,area=10,added=9,mark=20,dissent=5,step=12,quad=4,height=4)
        g=NS(live=True,ad=date(2029,12,8),bid=date(2030,1,4),all={'T':NS(history=[])},
             comments=[NS(name='Z',area=1,optional=False,reason='')])
        costs=dict(bundles_usd=400,sheets_usd=110,added_sheets_usd=0,revision_marks_usd=20,
                   overflow_option_usd=0,non_concurrence_usd=0,delay_usd=16,total_usd=546)
        data=dict(issue_state='AMENDMENT',n_bundles=1,production_days=2,backcheck_window_days=2,
                  delay_days=1,overflow_option='NONE',ledger=costs)
        args=(p,g,data,{'one.pdf':1},[dict(COMMENT_ID='Z',RESPONSE='CONCUR')],[dict(ISSUE_ACTION='REPLACE')],
              [dict(MARK='1',DATE='JAN 2030',SHEET_NUMBER='T',OVERFLOW_OPTION='NONE')])
        audit_charges(*args)
        costs.update(sheets_usd=113,bundles_usd=397)
        with self.assertRaisesRegex(ValueError,'cost'):audit_charges(*args)
        data['delay_days']=0
        with self.assertRaisesRegex(ValueError,'clock'):audit_charges(*args)
