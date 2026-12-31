"""All inputs in this file are synthetic and unrestricted."""
from copy import deepcopy
import io
import json
import unittest
from unittest.mock import AsyncMock

from openpyxl import Workbook

import balance
from harness import Proofline
from issue import bundle
from test_proofline import Fake
from studies.transfers import generate,accepted,VALID,DEFECT


def delivery(first=7.5):
    wb=Workbook()
    ws=wb.active
    ws.title='Summary'
    ws.append(['area','energy'])
    ws.append(['A',first])
    ws.append(['B',0.125])
    out=io.BytesIO()
    wb.save(out)
    return {'readings.csv':b'zone,load,time\nB,0.5,0.25\nA,1.5,3\nA,3,1\n',
            'design.zip':bundle({'report.xlsx':out.getvalue()})}


class KeyedTests(unittest.TestCase):
    def test_examples(self):
        plan=balance.EXAMPLE
        r=balance.reconcile(plan,delivery())
        self.assertTrue(r['ok'])
        self.assertEqual((r['matched'],r['rows']),(2,[3,2]))
        self.assertTrue(balance.reconcile(plan,delivery(7.505))['ok'])
        self.assertFalse(balance.reconcile(plan,delivery(7.50501))['ok'])
        self.assertTrue(balance.reconcile(dict(plan,sense='<='),delivery(8))['ok'])
        self.assertFalse(balance.reconcile(dict(plan,sense='>='),delivery(8))['ok'])
        self.assertFalse(balance.reconcile(dict(plan,sense='<='),delivery(7))['ok'])
        with self.assertRaises(ValueError):
            balance.reconcile(plan,delivery('=15/2'))
        with self.assertRaises(ValueError):
            balance.reconcile(dict(plan,unit='kW'),delivery())
        with self.assertRaises(ValueError):
            balance.reconcile(dict(plan,left=dict(plan['left'],sum=False)),delivery())

    def test_malformed(self):
        for x in ('NaN','',None,1e59,'−0.01','61,100','inf',True):
            with self.assertRaises(ValueError):balance.number(x)
        with self.assertRaises(ValueError):balance.parse('{"unit":"kWh","unit":"kW"}')
        with self.assertRaises(ValueError):balance.scale(['V/A/s'])
        with self.assertRaises(ValueError):balance.scale(['gal'])
        payload=delivery()
        payload['readings.csv']=b'zone,load,time,load\nB,0.5,0.25,1\n'
        with self.assertRaises(ValueError):balance.reconcile(balance.EXAMPLE,payload)
        same=deepcopy(balance.EXAMPLE)
        same['right']=dict(same['left'])
        with self.assertRaises(ValueError):balance.reconcile(same,delivery())

    def test_experiment_controls(self):
        for i in range(8):
            for mode in VALID+DEFECT:
                domain,plan,archive=generate(i,mode)
                parsed,_,ok=accepted(plan,archive)
                self.assertTrue(parsed)
                self.assertEqual(ok,mode in VALID+('shared_scale',),(domain,mode))

    def test_imperial(self):
        r=dict(file='log.json',by=['tag'],product={'q':'US_gal/min','time':'min'},rows='log')
        q=dict(file='schedule.csv',by=['key'],product={'draw':'L'})
        files={'log.json':b'{"log":[{"tag":"05","q":1,"time":10}]}',
               'schedule.csv':b'key,draw\n05,37.85411784\n'}
        plan=dict(left=r,right=q,tolerance=0,unit='L')
        self.assertTrue(balance.reconcile(plan,files)['ok'])
        files['schedule.csv']=b'key,draw\n5,37.85411784\n'
        result=balance.reconcile(plan,files)
        self.assertFalse(result['ok'])
        self.assertEqual(result['only_right'],1)
        self.assertEqual(result['only_left'],1)
        self.assertNotIn('margin',result)


class Loop(unittest.IsolatedAsyncioTestCase):
    async def test_stale(self):
        s=Fake()
        files=delivery()
        s.read_file=AsyncMock(side_effect=lambda path:files[path.removeprefix('/app/')])
        a=Proofline(s)
        a.add_balance()
        args=dict(reference='kWh by zone',plan=json.dumps(balance.EXAMPLE))
        self.assertTrue(json.loads(await a.run_tool('reconcile_tables',args))['ok'])
        files.update(delivery(6.7))
        self.assertIn('changed',await a.audit())
        files.update(delivery())
        self.assertEqual('',await a.replay_balances())
