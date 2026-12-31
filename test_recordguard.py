"""Round-trip checks on entirely synthetic identifiers and records."""
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

import openpyxl
import balance
from harness import Proofline
from issue import bundle
import recordguard as rg
from test_proofline import Fake


def label_plan():
    return dict(mode='labels',
                left=dict(file='approved.csv',by=['id'],labels=['type','name']),
                right=dict(file='draft.zip',member='part.json',by=['key'],labels=['class','text']))


def inputs():
    rows=[dict(key='1',text='Tower',**{'class':'R'}),dict(key='01',text='Plant',**{'class':'M'})]
    return {'approved.csv':b'id,type,name\n01,M,Plant\n1,R,Tower\n',
            'draft.zip':bundle({'part.json':rows})}


class LabelTests(unittest.TestCase):
    def test_strict_keys(self):
        plan=label_plan()
        result=balance.reconcile(plan,inputs())
        self.assertTrue(result['ok'])
        self.assertEqual(result['matched'],2)
        renamed=inputs()
        renamed['approved.csv']=renamed['approved.csv'].replace(b'01,M',b'001,M')
        changed=balance.reconcile(plan,renamed)
        self.assertFalse(changed['ok'])
        self.assertEqual(changed['only_left'],1)
        self.assertEqual(changed['only_right'],1)

    def test_swapped(self):
        data=inputs()
        data['approved.csv']=b'id,type,name\n1,M,Tower\n01,R,Plant\n'
        r=balance.reconcile(label_plan(),data)
        self.assertFalse(r['ok'])
        self.assertEqual(r['label_mismatches'],2)
        self.assertEqual(r['changed_positions'],[1])

    def test_ambiguous(self):
        for item in (b'01,M,Plant\n01,M,Tower',b'01,M,Plant\n1, ,Tower',
                     b'1,M,=C2',b',M,Plant',b'1,R'):
            files=inputs()
            files['approved.csv']=b'id,type,name\n'+item+b'\n'
            with self.assertRaises(ValueError):balance.reconcile(label_plan(),files)

    def test_invalid_claims(self):
        for field in ('sum','rows','product'):
            p=label_plan()
            p['left'][field]='extra'
            with self.assertRaises(ValueError):balance.reconcile(p,inputs())
        p=label_plan()
        p['right']=p['left']
        with self.assertRaises(ValueError):balance.reconcile(p,inputs())
        p=label_plan()
        p['right']['labels']=['class']
        with self.assertRaises(ValueError):balance.reconcile(p,inputs())

    def test_numeric_type(self):
        self.assertTrue(rg.same_cell('',None))
        self.assertFalse(rg.same_cell('1',1))
        self.assertFalse(rg.same_cell(True,1))
        self.assertTrue(rg.same_cell(5.1234514499,5.1234514))
        self.assertFalse(rg.same_cell(1.0,1.00000006))
        self.assertFalse(rg.same_cell(1,float('nan')))
        self.assertFalse(rg.same_cell(float('inf'),float('inf')))


class Monitor(unittest.IsolatedAsyncioTestCase):
    async def test_source_can_change(self):
        files=inputs()
        session=Fake()
        session.read_file=AsyncMock(side_effect=lambda path:files[path.removeprefix('/app/')])
        a=Proofline(session)
        a.add_balance()
        r=await a.balance('issue and source',json.dumps(label_plan()))
        self.assertTrue(json.loads(r)['ok'])
        files['approved.csv']=files['approved.csv'].replace(b'Plant',b'Plant II')
        self.assertIn('changed',await a.audit())
        files.update(inputs())
        self.assertFalse(await a.replay_balances())


class DrawingRegister(unittest.TestCase):
    def setUp(self):
        self.rows=[['W1','guide','6','item',3.3,'m','hard','all','ok'],
                   ['W2','guide','8','other','a','','soft','part','done']]
        p=SimpleNamespace(lines={'Z':SimpleNamespace(label='Switch',install='Tray')})
        self.ref=rg.cable_reference(p,self.rows)

    def export(self,rows,category='Tray'):
        stream=io.BytesIO()
        wb=openpyxl.Workbook()
        ws=wb.active
        ws.title='Register'
        ws.append(list('abcdefghi'))
        for r in rows:ws.append(r)
        wb.save(stream)
        wb.close()
        return bundle({'wire_schedule.csv':[dict(circuit='Z',description='Switch',install_class=category)],
                       'constraint_register.xlsx':stream.getvalue()})

    def test_row_order(self):
        self.assertEqual(rg.check_cables(self.ref,self.export(self.rows[::-1])),(1,2))

    def test_missing_and_duplicate(self):
        for bad in (self.rows[:1],[self.rows[0]]*2):
            with self.assertRaises(ValueError):rg.check_cables(self.ref,self.export(bad))

    def test_transfer(self):
        self.rows[1][-1]='unresolved'
        with self.assertRaisesRegex(ValueError,'content'):rg.check_cables(self.ref,self.export(self.rows))

    def test_installation(self):
        with self.assertRaisesRegex(ValueError,'installation'):
            rg.check_cables(self.ref,self.export(self.rows,'Direct'))
