"""Positive and adversarial interface tests with entirely invented briefs."""
import hashlib
import io
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import AsyncMock

import briefpaths
import bindings
import drawing_guard
import issue
from math import hypot,pi,tan


class Geometry(unittest.TestCase):
    def test_literal_links(self):
        request='Provide output/file.zip with basis_R2.md and register.csv.'
        plan=bindings.Names(request)
        changed={'basis.md':b'Engineering summary','register.csv':b'code,report\nA,basis.md\n'}
        with self.assertRaisesRegex(ValueError,'cross-reference'):
            bindings.adapt_zip(issue.bundle(changed),plan)
        changed['register.csv']=b'code,report\nA,basis_R2.md\nB,design_basis.md\n'
        blob,receipt=bindings.adapt_zip(issue.bundle(changed),plan)
        self.assertIn('basis_R2.md',receipt)
        self.assertEqual(bindings.checked_view(blob,receipt),issue.bundle(changed))
        worksheet=issue.bundle({'xl/worksheets/sheet1.xml':b'<cell>See basis.md.</cell>'})
        self.assertEqual(bindings.stale_mentions({'schedule.xlsx':worksheet},{'basis.md'}),
                         [('schedule.xlsx','basis.md')])

    def test_signed_major(self):
        for angle in (.00001,pi*.49,pi,pi*1.1,pi*1.9,pi*1.9999):
            import math
            for sign in (-1,1):
                p=[(7,0,sign*tan(angle/4)),(7*math.cos(angle),7*math.sin(sign*angle),0)]
                self.assertAlmostEqual(drawing_guard.polyline_length(p),7*angle,places=8)
        self.assertAlmostEqual(drawing_guard.polyline_length([(2,0,1),(-2,0,1)],True),4*pi)
        with self.assertRaises(ValueError):drawing_guard.polyline_length([(1,2,1),(1,2,0)])

    def test_patient_reader(self):
        cols={'ID':'id','Tag':'tag'}
        data=[dict(id='A',tag='left',heat=3.111049),dict(id='B',tag='right',heat=-.3361)]
        anchors=[(0,14,'ID'),(3,14,'Tag'),(7,14,'Heat'),(0,9,'A'),(3,9,'left'),(7,9,'3.1110'),
                 (0,5,'B'),(3,5,'right'),(7,5,'-.3361')]
        def verify(points):return drawing_guard.schedule(points,data,'ID',cols,{'Heat':'heat'})
        self.assertEqual(verify(anchors[::-1]),6)
        for edit in (anchors[:-1],anchors+[anchors[-1]],anchors[:-1]+[(7,5,'nan')],
                     anchors[:-1]+[(7,5,'-.3362')],anchors[:4]+[(3,5,'left')]+anchors[5:7]+[(3,9,'right')]+anchors[8:]):
            with self.assertRaises(ValueError):verify(edit)

    def test_actual_drawing_reader(self):
        import ezdxf
        doc=ezdxf.new('R2010')
        sp=doc.modelspace()
        def add(text,x,y):
            return sp.add_text(text,height=1,dxfattribs={'layer':'S'}).set_placement((x,y))
        add('ID',5,45)
        add('Rating',9,45)
        point=add('35',9,22)
        add('A',5,22)
        def verify():
            return drawing_guard.schedule(drawing_guard.text_anchors(doc,{'S'}),[dict(id='A',rating=35)],
                                          'ID',{'ID':'id'},{'Rating':'rating'})
        self.assertEqual(verify(),2)
        point.dxf.rotation=45
        with self.assertRaises(ValueError):verify()


class Names(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from test_staged import memory_files
        memory_files(self)

        self.target='/workspace/zone/output/review_Rev02.ZIP'
        self.text=('Issue '+self.target+'. Include takeoff_r3.csv, locations-R2.csv, bom.CSV and register_final.csv. '
                   'Historical note. The file submission.zip is obsolete. Ignore it.')
        self.names=bindings.Names(self.text)
        self.body=issue.bundle({k:b'id,amount\nA,75\n' for k in ['takeoff.csv','locations.csv','bom.csv','register.csv']})

    def test_ignore_history(self):
        self.assertEqual(self.names.outer,self.target)
        self.assertEqual(self.names.route(),'plan_takeoff')
        self.assertEqual(bindings.Names(self.text+' Reconcile both takeoff_r3.csv and takeoff_r2.csv.').route(),None)
        self.assertEqual(bindings.Names(self.text.replace('bom.CSV','input/bom.CSV')).route(),None)
        self.assertEqual(bindings.Names(self.text+' Deliver output/site.dxf.').route(),None)
        self.assertEqual(bindings.Names('Review output/note.docx. Old file submission.zip is retired.').route(),'office_job')
        self.assertEqual(bindings.Names('Read inputs/bom.csv, takeoff.csv, register.csv and locations.csv. '
                                         'Supply output/update.zip.').route(),None)

    async def test_digest_of_literal_issue(self):
        receipt={}
        async def write(path,blob):receipt[path]=blob
        async def read(path):return receipt[path]
        a=SimpleNamespace(session=SimpleNamespace(write_file=write,read_file=read,exec=AsyncMock()),
                          path=lambda p:p,bindings=self.names)
        view,sha=await issue.deliver(a,self.target,self.body)
        self.assertEqual(hashlib.sha256(receipt[self.target]).hexdigest(),sha)
        self.assertNotEqual(view,receipt[self.target])
        self.assertEqual(issue.reopen(view),issue.reopen(self.body))
        with zipfile.ZipFile(io.BytesIO(receipt[self.target])) as z:
            self.assertEqual(sorted(z.namelist()),sorted(['takeoff_r3.csv','locations-R2.csv','bom.CSV','register_final.csv']))

    async def test_unreconciled(self):
        changed,back=bindings.adapt_zip(self.body,self.names)
        with zipfile.ZipFile(io.BytesIO(changed)) as z:
            files={name:z.read(name) for name in z.namelist()}
        files['bom.CSV']=b'id,amount\nA,74\n'
        with self.assertRaises(ValueError):bindings.checked_view(issue.bundle(files),back)
        del files['bom.CSV']
        with self.assertRaises(ValueError):bindings.checked_view(issue.bundle(files),back)

    def test_generator(self):
        import isometric
        script=isometric.script({},'output/model_R2.ifc','audit.json')
        compile(script,'issued.py','exec')
        self.assertIn(b'output/model_R2.ifc',script)
        with self.assertRaises(ValueError):isometric.script({},'output/../nope.ifc','audit.json')
