from unittest import TestCase
import asyncio
from types import SimpleNamespace
import evidence
import key_search as ks
import recordset as rs


class Keys(TestCase):
    def test_hierarchy(self):
        for spelling,expected in [('AHU-07','AHU-07'),('ahu–07','AHU-07'),('AHU07','AHU07'),
                                  ('AHU 07','AHU 07'),('P-4-7B','P-4-7B'),
                                  ('section 12.2.3','12.2.3'),('N - 3','N-3')]:
            self.assertEqual(ks.labels(spelling),(expected,))
        self.assertNotIn('N-3',ks.labels('NN-3 N-31 N-03 N-3A N-3-7 N-3.1'))
        self.assertFalse(ks.labels('size between 12.5 and 15 mm'))

    def test_evidence(self):
        idx=evidence.Index()
        idx.insert('x/f.pdf',[('10','D-5 110')])
        idx.insert('y/f.pdf',[('2','D-5 603')])
        idx.insert('transmittal.csv',[('1','file,status\nx/f.pdf,withdrawn\ny/f.pdf,issued')])
        hints=ks.statuses(idx)
        self.assertEqual(hints['R2'][0],1)
        self.assertEqual(hints['R1'][0],-1)
        result,absent=ks.search(idx,'D-5',500,hints)
        self.assertTrue(result.startswith('[R2]'))
        self.assertIn('R3',result)
        self.assertFalse(absent)
        self.assertIn('No exact match for D-05',ks.report(idx,'D-05',500))
        self.assertEqual(ks.statuses(idx,complete={}),{})
        self.assertEqual(ks.search(idx,'voltage',450),(idx.search('voltage',450),()))

    def test_center(self):
        idx=evidence.Index()
        idx.insert('panel.md',[('rows','old setting 5\n'*61+'RS-36 current 61 A\n'+'old setting 5\n'*24)])
        msg,missing=ks.search(idx,'RS-36',196)
        self.assertFalse(missing)
        self.assertLessEqual(len(msg),196)
        self.assertIn('RS-36 current 61 A',msg)
        self.assertNotIn('RS-365',msg)

    def test_extend(self):
        reads=[]
        async def open_file(path):
            reads.append(path)
            return b'item 5'
        items=[rs.Item(f'panel_{n:02}.txt',f'/app/set/panel_{n:02}.txt',6) for n in range(45)]
        shelf=ks.Shelf(rs.Records(items),'/app/set')
        session=SimpleNamespace(instruction='check',read_file=open_file)
        async def two_queries():
            await shelf.lookup(session,'panel')
            self.assertEqual(len(reads),30)
            self.assertNotIn('/app/set/panel_44.txt',reads)
            first=shelf.index.titles.copy()
            await shelf.lookup(session,'panel_44.txt')
            self.assertTrue(first.items()<=shelf.index.titles.items())
        asyncio.run(two_queries())
        self.assertEqual(reads[30],'/app/set/panel_44.txt')
        self.assertEqual(len(set(reads)),38)
