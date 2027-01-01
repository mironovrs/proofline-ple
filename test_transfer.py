"""Synthetic project tests. No gated records are needed."""
import io
import itertools
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from docx import Document
import numpy as np
from unittest.mock import AsyncMock
from harness import Proofline
from test_proofline import Fake
import probe
import office
import recordset
import robust
import workbench


class CheckMILP(unittest.TestCase):
    def test_against_enumeration(self):
        rng=np.random.default_rng(92)
        for k in range(48):
            cost=rng.integers(1,9,3).tolist()
            a=rng.integers(3,10,3).tolist()
            rad=rng.integers(0,4,3).tolist()
            demand=int(rng.integers(10,65))
            gamma=(0.,.5,1.,1.5,2.,2.5,3.)[k%7]
            keys='xyz'
            data={'variables':{n:{'max':3,'cost':c} for n,c in zip(keys,cost)},
                  'rows':[{'a':dict(zip(keys,a)),'min':demand,'radius':dict(zip(keys,rad)),
                           'gamma':gamma,'unit':'kW'}, {'a':dict(x=1,y=1,z=1),'max':6}]}
            alternatives=[u for u in itertools.product((0,.5,1),repeat=3) if sum(u)<=gamma]
            feasible=[]
            for q in itertools.product(range(4),repeat=3):
                if sum(q)>6:continue
                if all(sum((nom-r*d)*x for nom,r,d,x in zip(a,rad,u,q))>=demand for u in alternatives):
                    feasible.append(sum(c*x for c,x in zip(cost,q)))
            sol=robust.solve(data)
            if feasible:self.assertEqual(sol['cost'],min(feasible))
            else:self.assertEqual(sol['status'],'infeasible')

    def test_radii_limit_and_upper(self):
        d={'variables':{'fan':{'cost':-1,'max':6,'integer':False}},
           'rows':[{'id':'panel','a':{'fan':3},'max':13,'radius':{'fan':.5},'gamma':.5}]}
        s=robust.solve(d)
        self.assertAlmostEqual(s['values']['fan'],4)
        self.assertAlmostEqual(s['tight'][0]['slack'],0)
        d['rows'][0]['gamma']=2
        with self.assertRaises(ValueError):robust.solve(d)


class CheckDelivery(unittest.TestCase):
    def test_package(self):
        good={'support.csv':'id,kip\nA,31\n','cost.json':'{"c":42}','trace.py':'assert 2+3==5'}
        with tempfile.TemporaryDirectory() as h:
            dest=Path(h)/'issue.zip'
            for fault,replace in [(False,{}),(True,{'support.csv':'id,kip\nA'}),
                (True,{'cost.json':'{"c":1,"c":2}'}),(True,{'trace.py':'x=)'}),
                (True,{'COST.JSON':'{}'}),(True,{'model.ifc':'STEP'}),
                (True,{'sheet.xlsx':'not a book'}),(True,{'plan.dxf':'0\nSECTION\n'})]:
                with zipfile.ZipFile(dest,'w') as z:
                    for n,t in (good|replace).items():z.writestr(n,t)
                self.assertEqual(probe.inspect(dest)['ok'],not fault,replace)

    def test_reports(self):
        data={'title':'Pump choice','sections':[{'heading':'Spare capacity','paragraphs':['Check measured current.'],
              'table':{'columns':['ID','Power (kW)'],'rows':[['A',11],['B',20]]}}]}
        raw=workbench.report('report.docx',data)
        self.assertIn('B | 20',recordset.word(raw))
        pdf=workbench.report('report.pdf',data)
        self.assertTrue(pdf.startswith(b'%PDF-'))
        form=Document()
        for v in ['Report','To:', '1. PURPOSE','placeholder','2. DOCUMENTS REVIEWED','placeholder',
                  '3. BASIS','placeholder','4. FINDINGS','placeholder','5. CONCLUSION','placeholder','Name','Title','Date']:
            form.add_paragraph(v)
        stream=io.BytesIO()
        form.save(stream)
        data.update(header={'To':'Review team'},decision='Pending confirmation.',basis='Panel data')
        filled=workbench.report('memo.docx',data,stream.getvalue())
        body=recordset.word(filled)
        self.assertIn('Review team',body)
        self.assertEqual(body.count('B | 20'),1)
        self.assertEqual(body.count('Pending confirmation.'),1)
        self.assertNotIn('placeholder',body)

    def test_schedule(self):
        data={'sheets':{'Areas':[['ID','Area'],['=label',27.5],['B',3]]}}
        b=workbench.schedule('schedule.xlsx',data)
        self.assertEqual(recordset.sheets(b),data['sheets'])
        with self.assertRaises(ValueError):workbench.schedule('schedule.xlsx',{'sheets':{'Areas':[['ID','Price'],['B',1]]}},b)

    def test_drawing(self):
        doc={'units':'mm','layers':{'GRID':7},'entities':[
            {'type':'CIRCLE','layer':'GRID','x':0,'y':0,'radius':75},
            {'type':'TEXT','layer':'GRID','text':'B1','height':2,'x':-3,'y':5},
            {'type':'LINE','layer':'GRID','points':[[0,0],[1,1]]}]}
        raw=workbench.drawing('site.dxf',doc)
        p=recordset.dxf(raw)
        self.assertEqual(p.units,4)
        self.assertEqual(next(iter(p.modelspace())).dxf.radius,75)

    def test_paths(self):
        a=Proofline(Fake())
        for bad in ['/root/x','/etc/passwd','../x','/app/../x','/app1/g']:
            with self.assertRaises(ValueError):workbench.path(a,bad)
        self.assertEqual(workbench.path(a,'out.json'),'/app/out.json')


class CheckAgent(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from test_staged import memory_files
        memory_files(self)

    async def test_no_double_send(self):
        a=Proofline(Fake())
        server=AsyncMock()
        server.call.return_value='ok'
        a.mcp={'dummy__post':(server,{'name':'app_create_note'})}
        self.assertEqual(await a.run_tool('dummy__post',{'text':'test'}),'ok')
        self.assertIn('already attempted',await a.run_tool('mcp_call',{'tool':'dummy__post','arguments':{'text':'test'}}))
        self.assertEqual(server.call.await_count,1)

    async def test_works_across_formats(self):
        s=Fake()
        s.instruction='Put a compressed schedule in /workspace/project/output/drawings.zip'
        memory={'/app/spec.json':json.dumps({'sheets':{'Size':[['key','width mm'],['A',45]]}}).encode(),
                '/app/package.json':b'{"members":{"schedule.xlsx":"sheet.xlsx"}}'}
        async def read(path):return memory[path]
        async def write(path,data):memory[path]=data
        s.read_file=read
        s.write_file=write
        a=Proofline(s)
        a.add_support()
        a.add_support()
        self.assertEqual(a.expected,['/workspace/project/output/drawings.zip'])
        self.assertEqual(sum(t['function']['name']=='workbench' for t in a.tools),1)
        for mode,source,output in [('schedule','spec.json','sheet.xlsx'),('bundle','package.json',a.expected[0])]:
            result=await a.run_tool('workbench',dict(mode=mode,source=source,output=output))
            self.assertIn('Reopened',result)
        with zipfile.ZipFile(io.BytesIO(memory[a.expected[0]])) as z:
            self.assertEqual(recordset.sheets(z.read('schedule.xlsx'))['Size'][1],['A',45])


class ScopeTest(unittest.TestCase):
    def test_partial_word_delivery(self):
        from briefing import other_outputs
        path='/workspace/job/output/review.docx'
        self.assertEqual(other_outputs('Use source/book.xlsx to prepare output/review.docx.',path),[])
        self.assertEqual(other_outputs('Submit output/review.docx with output/fees.xlsx and output/fees.xlsx.',path),
                         ['output/fees.xlsx'])
        self.assertEqual(other_outputs('Also supply /filesystem/submission/plan.dxf',path),
                         ['/filesystem/submission/plan.dxf'])
