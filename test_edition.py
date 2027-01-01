from types import SimpleNamespace
import json
import shlex
import unittest
from unittest.mock import AsyncMock

import edition

ROOT='/workspace/zone'
INPUT=ROOT+'/survey.csv'
OUTPUT=ROOT+'/output/final.csv'


class Stamp(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.agent=SimpleNamespace(session=SimpleNamespace(workdir=ROOT))
        self.agent.path=lambda s:s if s.startswith('/') else ROOT+'/'+s
        self.agent.balances={'flow':('plan',{'survey.csv':'c'*64,OUTPUT:'b'*64},{'ok':True})}

    def test_explicit_and_related_only(self):
        self.assertEqual(edition.resolve(self.agent,[OUTPUT],['survey.csv']),[INPUT])
        for bad in ['../X.csv',ROOT+'/../X.csv',OUTPUT,'/outside.dat','.private/sheet.csv','sheet.sh','private/sheet.csv']:
            with self.assertRaises(ValueError):
                edition.resolve(self.agent,[OUTPUT],[bad])
        self.assertEqual(edition.linked(self.agent,{OUTPUT:{'sha':'b'*64}}),{INPUT:'c'*64})
        self.assertEqual(edition.linked(self.agent,{OUTPUT:{'sha':'a'*64}}),{})
        self.assertEqual(edition.linked(self.agent,{}),{})

    async def test_complete_replies(self):
        self.agent.session.exec=AsyncMock()
        call=self.agent.session.exec
        call.return_value={'exit_code':0,'output':json.dumps({INPUT:{'sha':'a'*64}})}
        before=await edition.capture(self.agent,[INPUT],'# stand-in')
        self.assertEqual(before,{INPUT:'a'*64})
        self.assertEqual(shlex.split(call.await_args[0][0])[-1],INPUT)
        self.assertIn(INPUT,edition.warning(before,{INPUT:'b'*64}))
        self.assertFalse(edition.warning(before,before))
        for bad in (dict(output='{}'),dict(truncated=True),dict(exit_code=1)):
            call.return_value.update(bad)
            with self.assertRaises(ValueError):
                await edition.capture(self.agent,[INPUT],'# stand-in')


class Controller(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from harness import Proofline
        self.data='a'*64
        async def stamp(cmd,seconds):
            self.assertIn(INPUT,cmd)
            return {'exit_code':0,'output':json.dumps({INPUT:{'sha':self.data}})}
        class Session:
            workdir=ROOT
            mcp_servers=[]
            instruction='Deliver the table to output/final.csv'
            limits={}
            def time_left(self):return 1200
        s=Session()
        s.exec=stamp
        self.a=Proofline(s)
        self.a.snapshot=AsyncMock(return_value={OUTPUT:dict(ok=True,sha='b'*64,check='tabular')})
        self.a.bash=AsyncMock(return_value='exit code 0\npressure margin 3 kPa')

    async def test_moved_after_signoff(self):
        a=self.a
        self.assertIn('stable',await a.verify([OUTPUT],'check',sources=[INPUT]))
        self.assertEqual(await a.last_check('issued'),'issued')
        self.data='c'*64
        self.assertIn('Supporting file changed',await a.last_check('issued'))
        self.assertEqual(a.files,{})

    async def test_omitted_at_finish(self):
        a=self.a
        a.literal_outputs=[OUTPUT]
        self.assertIn('Format readback only',await a.last_check('issued'))
        a.snapshot.return_value={OUTPUT:dict(ok=False,issue='missing')}
        self.assertIn('Missing or unreadable',await a.last_check('issued'))
        a.session.time_left=lambda:15
        self.assertIn('Possible outputs',await a.last_check('issued'))
        self.assertEqual(a.snapshot.await_count,2)

    async def test_during_check(self):
        def change(*args):
            self.data='e'*64
            return 'exit code 0\npressure margin 3 kPa'
        self.a.bash.side_effect=change
        self.assertIn('changed during',await self.a.verify([OUTPUT],'check',sources=[INPUT]))
        self.assertFalse(self.a.files)

    async def test_support_missing_during_check(self):
        a=self.a
        a.session.exec=AsyncMock(side_effect=[
            dict(exit_code=0,output=json.dumps({INPUT:{'sha':self.data}})),
            dict(exit_code=0,output='{}')])
        msg=await a.verify([OUTPUT],'check',sources=[INPUT])
        self.assertIn('Supporting file unavailable',msg)
        self.assertFalse(a.files)
        self.assertFalse(a.supporting)

    async def test_implicit_balance_input(self):
        a=self.a
        a.balances={'drop':('test',{INPUT:'a'*64,OUTPUT:'b'*64},dict(ok=True))}
        self.assertIn('stable',await a.verify([OUTPUT],'check'))
        self.assertEqual(a.supporting,{INPUT:self.data})
        self.data='e'*64
        self.assertIn('Supporting file changed',await a.audit())
        self.assertFalse(a.files)
        self.assertIn('Run the affected table check',await a.verify([OUTPUT],'check'))
