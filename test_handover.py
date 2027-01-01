"""Independent fabricated projects. No benchmark or external model needed."""
import csv
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from briefpaths import active,explicit,target
from harness import Proofline
from handover import Handover
from test_proofline import Fake
from survey_package import inspect_project
import typed_bundle
from task_writer import read_xlsx


class Paths(unittest.TestCase):
    def test_alias(self):
        target_path='/workspace/site/output/issue_R2.ZIP'
        text='Supply '+target_path+'. The archive output/issue_R2.ZIP must include two parts.'
        self.assertEqual(explicit(text,'/workspace'),[target_path])
        self.assertEqual(target(text,'/workspace'),target_path)
        self.assertIsNone(target(text+' Also deliver /workspace/test/output/issue_R2.ZIP.','/workspace'))
        self.assertIsNone(target(text+' Also deliver output/issue_r2.zip.','/workspace'))
        self.assertIsNone(target(text+' And output/readme.md.','/workspace'))

    def test_revisions(self):
        base='Deliver output/current.zip.'
        self.assertEqual(target(base+' Ignore the old output/past.zip.','/workspace'),'/workspace/output/current.zip')
        self.assertEqual(target('Old output/past.zip is retired. '+base,'/workspace'),'/workspace/output/current.zip')
        self.assertIsNone(target('Do not create output/past.zip.','/workspace'))
        self.assertIsNone(target('Deliver output/../issue.zip.','/workspace'))
        self.assertIsNone(target('Deliver /workspace/../output/issue.zip.','/workspace'))
        self.assertIsNone(target('See old/output/demo.zip. Never write files.','/workspace'))
        self.assertIn('file.R2.xlsx',active('file.R2.xlsx is not obsolete.'))

    def test_initial(self):
        agent=Proofline(Example())
        agent.add_support()
        self.assertEqual(agent.expected,['/workspace/pipe/output/hand-in.zip'])

    def test_inventory(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve()
            (root/'loads.csv').write_text('circuit,amperes\nG,37\n',encoding='utf-8')
            (root/'trace.json').write_text('{"k":3}',encoding='utf-8')
            (root/'.internal').mkdir()
            (root/'.internal/key.json').write_text('{}')
            (root/'output').mkdir()
            path=root/'output/a.zip'
            files=inspect_project(root,path)
            self.assertEqual([r[0] for r in files['records']],['loads.csv','trace.json'])
            path.write_bytes(b'owner file')
            with self.assertRaises(ValueError):inspect_project(root,path)


class Format(unittest.TestCase):
    def test_geometry_and_xlsx(self):
        report={'title':'Pump station','sections':[{'heading':'Measured','paragraphs':['Duty flow 12.5 L/s.']}]}
        parts={'calcs/runs.csv':[{'asset':'X','L_s':12.5}],'audit.json':{'ok':True},
               'study.xlsx':{'Duty':[['id','L_s'],['X',12.5]]},'audit.pdf':report,
               'note.docx':report,'site.dxf':{'units':'m','layers':{'WATER':3},
                          'entities':[{'type':'LINE','layer':'WATER','points':[[0,1],[9,2]]}]}}
        blob,hashes,note=typed_bundle.assemble(json.dumps(parts).encode())
        self.assertEqual(len(hashes),6)
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            self.assertEqual(set(z.namelist()),set(parts))
            self.assertEqual(read_xlsx(io.BytesIO(z.read('study.xlsx'))),parts['study.xlsx'])
            part=z.read('calcs/runs.csv')
            self.assertEqual(hashlib.sha256(part).hexdigest(),hashes['calcs/runs.csv'])
            self.assertEqual(float(list(csv.DictReader(io.StringIO(part.decode())))[0]['L_s']),12.5)

    def test_negative(self):
        for candidate in ('{"../data.csv":[["x"],[4]]}','{"a.md":"ok","A.md":"other"}',
                          '{"sheet.xlsx":"text"}','{"flow.csv":[["a","b"],[3]]}',
                          '{"spec.pdf":{}}','{"v.json":{"n":NaN}}','{"a.md":"a","a.md":"b"}',
                          '{"v.csv":"a,a\\n1,2"}','{"sheet.docx":"  "}','{"p.pdf":""}'):
            with self.subTest(candidate=candidate), self.assertRaises((ValueError,TypeError)):
                typed_bundle.assemble(candidate.encode())


class Example(Fake):
    workdir='/workspace'
    instruction=('Send the final /workspace/pipe/output/hand-in.zip with pump.csv and audit.md. '
                 'Inside output/hand-in.zip keep both at the root. Recalculate flow in L/s, preserving IDs.')
    current=None
    data=b'{"pump.csv":[["id","L_s"],["X",12.5]],"audit.md":"Flow calculated at source."}'
    async def exec(self,command,timeout):
        if 'def inspect_project' in command:out=json.dumps({'records':[['test.csv',13]]})
        elif "os.path.lexists" in command:out='regular' if self.current is not None else 'absent'
        else:out=''
        return dict(exit_code=0,output=out)
    async def read_file(self,path):
        if path.startswith('/tmp/proofline-data-'):return self.data
        return self.current
    async def write_file(self,path,blob):
        assert path=='/workspace/pipe/output/hand-in.zip'
        self.current=blob
        return len(blob)


class Guard(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from test_staged import memory_files
        memory_files(self)

        self.agent=Proofline(Example())
        self.agent.add_support()
        self.guard=await Handover.open(self.agent)
        self.agent.delivery=self.guard
        self.code="emit('data.md','text')"

    async def test_preview(self):
        answer=await self.guard.preview('INSPECT {"file":"test.csv"}')
        self.assertIn('Partial project table',answer)
        for ref in ('../test.csv','/test.csv','different.csv'):
            with self.assertRaises(ValueError):
                await self.guard.preview('INSPECT '+json.dumps({'file':ref}))
        with self.assertRaises(ValueError):
            await self.guard.preview('INSPECT {"file":"test.csv","start":false}')
        self.assertIsNone(self.agent.session.current)

    async def test_recover_two_samples_on_a_small_budget(self):
        a=self.agent
        a.limit=90000
        a.output_ceiling=6500
        a.spent=2500
        calls=[]
        async def generate(agent,purpose,evidence,limit):
            calls.append(evidence)
            a.spent+=5000
            if len(calls)<3:
                return 'INSPECT '+json.dumps({'file':'test.csv','start':len(calls)})
            return self.code
        async def sample(text):
            return 'Sample-no-'+str(json.loads(text[8:])['start'])
        with patch('engineering.consult',generate),patch.object(self.guard,'preview',sample):
            await self.guard.draft()
        self.assertEqual(len(calls),3)
        self.assertIn('Sample-no-1',calls[2])
        self.assertIn('Sample-no-2',calls[2])
        self.assertIsNotNone(self.agent.session.current)

    async def test_retry_reserve_and_repeated_preview(self):
        self.agent.limit=90000
        self.agent.spent=2500
        self.assertTrue(self.guard.room_to_repair('short','scope'))
        self.assertFalse(self.guard.room_to_repair('short','x'*120000))
        with patch('engineering.consult',return_value='INSPECT {"file":"test.csv"}') as model:
            await self.guard.draft()
        self.assertEqual(model.call_count,2)
        self.assertIsNone(self.agent.session.current)
        self.agent.limit=20000
        self.assertFalse(self.guard.room_to_repair('scope','x'*25000))

    async def test_saved(self):
        answer=await self.guard.program(self.code)
        self.assertIn('reopened',answer)
        saved=self.agent.session.current
        self.agent.session.current=b'not a zip'
        self.assertIn('Recovered',await self.agent.close_archive('Done, all good'))
        self.assertEqual(self.agent.session.current,saved)
        self.assertEqual(self.agent.files,{})

    async def test_new_valid_wins(self):
        await self.guard.program(self.code)
        new,_,_=typed_bundle.assemble(b'{"pump.csv":[["id","L_s"],["X",11.8]],"audit.md":"New flow."}')
        self.agent.session.current=new
        self.assertEqual(await self.agent.close_archive('Revised'),'Revised')
        self.assertEqual(self.agent.session.current,new)
        self.assertEqual(self.guard.saved,new)

    async def test_reject_removed(self):
        await self.guard.program(self.code)
        saved=self.agent.session.current
        self.agent.session.data=b'{"audit.md":"not enough"}'
        self.assertIn('Retained',await self.guard.program(self.code))
        self.assertEqual(self.agent.session.current,saved)

    async def test_ordinary_existing_archive(self):
        prior,_,_=typed_bundle.assemble(b'{"prior.md":"Another candidate."}')
        self.agent.session.current=prior
        self.assertIn('already exists',await self.guard.program(self.code))
        self.assertEqual(self.agent.session.current,prior)

    async def test_text_to_binary(self):
        ans=await self.agent.run_tool('write_file',dict(path='hand-in.zip',content='fake'))
        self.assertIn('binary',ans)
        self.assertIsNone(self.agent.session.current)

    async def test_supplied_draft(self):
        with patch('engineering.consult',return_value=self.code):
            await self.agent.prepare_archive()
        self.assertIsNotNone(self.agent.delivery.saved)
        self.assertIn('Flow',self.agent.session.data.decode())
        self.assertIn('hand-in.zip',self.agent.context_note)
        self.agent.guidance.format(workdir='/',mcp='',minutes=2)
