"""Independent choices. Cheaper uncertain options require resolution."""
from copy import deepcopy
import io
import json
import unittest
import zipfile

import balance,shortlist


class Bids(unittest.TestCase):
    def setUp(self):
        self.offer=dict(mode='offers',objective=dict(file='buy.csv',column='cost',by=['bid'],unit='USD'),
                        checks={'rating':dict(columns={'n':['sets','1'],'r':['rated','A',1],
                                                       'd':['need','A']},
                                              left='n*r',right='d',unit='A',sense='>=',tolerance=0),
                                'power':dict(columns={'p':['draw','kW'],'u':['capacity','W']},
                                             left='p',right='u',unit='W',sense='<=',tolerance=0)})
        self.rows=b'bid,sets,rated,need,draw,capacity,cost\nc,2,30,60,1,1000,9\na,2,40,60,1,800,8\nb,1,70,60,1,1100,12\n'

    def test_priority_and_gap(self):
        data={'buy.csv':self.rows}
        result=balance.reconcile(self.offer,data)
        self.assertEqual(balance.paths(self.offer),['buy.csv'])
        self.assertEqual(result['counts'],dict(violated=1,certified=1,unresolved=1))
        self.assertEqual(result['selected'],'b')
        self.assertEqual(result['held_if_cheaper'],['c'])
        self.assertEqual((result['lower_bound'],result['remaining_gap']),(9.,3.))
        self.assertNotIn('ok',result)
        self.assertEqual(result['candidates']['b']['checks']['power']['margin'],[100,100,100])

    def test_no_pass_and_revised(self):
        blocked=balance.reconcile(self.offer,{'buy.csv':self.rows.replace(b'1100',b'900')})
        self.assertIsNone(blocked['selected'])
        self.assertIsNone(blocked['remaining_gap'])
        self.assertEqual(blocked['lower_bound'],9.)
        self.offer['checks']['rating']['columns']['r'][2]=0
        data=balance.reconcile(self.offer,{'buy.csv':self.rows})
        self.assertEqual(data['selected'],'c')
        self.assertEqual(data['remaining_gap'],0.)

    def test_duplicate_bids_and_unknown_dimensions(self):
        for raw in [self.rows.replace(b'c,2',b'a,2'),self.rows.replace(b',9\n',b',NaN\n')]:
            with self.assertRaises(ValueError):balance.reconcile(self.offer,{'buy.csv':raw})
        self.offer['checks']['power']['unit']='V'
        with self.assertRaises(ValueError):balance.reconcile(self.offer,{'buy.csv':self.rows})

    def test_record_alias_and_zip(self):
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:z.writestr('bids.csv',self.rows)
        doc=deepcopy(self.offer)
        doc['objective'].update(file='plan.zip',member='bids.csv')
        ans=shortlist.rank(balance.parse(json.dumps(doc)),{'plan.zip':b.getvalue()})
        self.assertEqual(ans['selected'],'b')
        doc['objective']['column']='draw'
        with self.assertRaises(ValueError):balance.reconcile(doc,{'plan.zip':b.getvalue()})
