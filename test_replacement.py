"""A new package should not silently invalidate source-backed checks."""
import hashlib
import json
from types import SimpleNamespace as NS
import unittest

import balance
import dispatch_guard as dg
from handover import Handover
from test_dispatch_guard import PATH,PARTS,Session


def pack(value):
    return dg.packed({**PARTS,'pump.csv':f'id,kW\nA,{value}\n'.encode()})


class Guard(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from test_staged import memory_files
        memory_files(self)
        self.s=Session()
        self.a=NS(session=self.s,files={},balances={},contract={},evidence_log=[],finish_margin=90,
                  path=lambda p:p if p.startswith('/') else '/workspace/project/'+p)
        self.h=Handover(self.a,PATH,{'empty_delivery':True})
        self.old=pack(1.3)
        await self.h.publish(*self.old)
        self.s.storage['/workspace/project/duty.csv']=b'id,watts\nA,1400\n'
        self.plan=json.dumps(dict(mode='equation',inputs=[
            dict(file='output/run.zip',member='pump.csv',by=['id'],columns={'used':['kW','kW',.01]}),
            dict(file='duty.csv',by=['id'],columns={'cap':['watts','W']})],
            left='used',right='cap',sense='<=',tolerance=0,unit='W'))
        await self.trace()

    async def trace(self):
        result,hashes=await balance.perform(self.a,self.plan)
        self.a.balances['panel']=(self.plan,hashes,result)

    async def test_invalid_revision_then_repair(self):
        before=self.a.balances.copy()
        result=await self.h.publish(*pack(1.6))
        self.assertIn('Retained',result)
        self.assertIn('violated',result)
        self.assertEqual(self.s.writecount,1)
        self.assertEqual(self.s.storage[PATH],self.old[0])
        self.assertEqual(self.a.balances,before)
        self.assertIn('unresolved',await self.h.publish(*pack(1.4)))
        new=pack(1.36)
        await self.h.publish(*new)
        self.assertEqual(self.s.storage[PATH],new[0])
        self.assertEqual(self.h.held,'')
        _,hashes,out=self.a.balances['panel']
        self.assertEqual(hashes['output/run.zip'],hashlib.sha256(new[0]).hexdigest())
        self.assertEqual(out['margin_bounds'],[30,40,50])
        self.assertEqual(self.s.writecount,2)

    async def test_new_source_may_supersede_old_limit(self):
        self.s.storage['/workspace/project/duty.csv']=b'id,watts\nA,1900\n'
        proposal=pack(1.6)
        result=await self.h.publish(*proposal)
        self.assertIn('changed_inputs',result)
        self.assertFalse(self.a.balances['panel'][-1]['ok'])
        self.assertEqual(self.s.storage[PATH],proposal[0])
        await self.trace()
        self.assertTrue(self.a.balances['panel'][-1]['ok'])
        self.assertIn('Retained',await self.h.publish(*pack(2)))

    async def test_changed_elsewhere(self):
        proposal=pack(2)
        self.s.storage[PATH]=proposal[0]
        self.assertIn('Readable archive changed',await self.h.checkpoint(True))
        self.assertEqual(self.s.storage[PATH],proposal[0])
        self.assertEqual(self.s.writecount,1)
        self.assertEqual(self.h.saved,self.old[0])

    async def test_stale_underreported_source(self):
        self.s.storage['/workspace/project/duty.csv']=b'id,watts\nA,900\n'
        await self.trace()
        self.assertFalse(self.a.balances['panel'][-1]['ok'])
        proposal=pack(.8)
        await self.h.publish(*proposal)
        self.assertEqual(self.s.storage[PATH],proposal[0])

    async def test_intervening_writer(self):
        other=pack(1.15)[0]
        saved=self.s.read_file
        async def change(path):
            if path.endswith('duty.csv'):self.s.storage[PATH]=other
            return await saved(path)
        self.s.read_file=change
        result=await self.h.publish(*pack(1.2))
        self.assertIn('changed during review',result)
        self.assertEqual(self.s.storage[PATH],other)
        self.assertEqual(self.s.writecount,1)
