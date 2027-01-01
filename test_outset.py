"""Distinguish old templates from actual content changes in a named deliverable."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import probe


class Outset(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.path=str(self.root/'issue.zip')
        self.rows={'flow.csv':b'code,v\nW,4\n','notes.md':b'Check at entry.'}
        self.issue(self.rows)
        self.before=probe.opening([self.path])

    def issue(self,things,method=zipfile.ZIP_STORED):
        with zipfile.ZipFile(self.path,'w',method) as f:
            for k,v in things.items():f.writestr(k,v)

    def compare(self):
        with patch.object(probe,'CONTENT_KEYS',[self.path],create=True):
            return probe.same_at_start(self.before,{self.path:probe.inspect(self.path)})

    def test_existing(self):
        self.assertEqual(self.compare()[self.path],'same file bytes')
        self.issue(dict(reversed(list(self.rows.items()))),zipfile.ZIP_DEFLATED)
        self.assertEqual(self.compare()[self.path],'same extracted content')
        updated=dict(self.rows)
        updated['flow.csv']=b'code,v\nW,5\n'
        self.issue(updated)
        self.assertFalse(self.compare())

    def test_label_change(self):
        self.issue({'revised.csv':self.rows['flow.csv'],'notes.md':self.rows['notes.md']})
        self.assertFalse(self.compare())
        self.issue({'../ignore.txt':b'line'})
        self.assertFalse(probe.contents_key(self.path))
        self.assertFalse(self.compare())

    def test_skip(self):
        empty=self.root/'empty.md'
        empty.write_bytes(b'')
        self.assertFalse(probe.opening([str(self.root),str(self.root/'missing'),str(empty),'relative']))
        self.assertFalse(probe.same_at_start(self.before,{self.path:dict(ok=True)}))

    def test_office_properties(self):
        self.path=str(self.root/'study.docx')
        self.issue({'word/document.xml':b'<body/>','docProps/core.xml':b'old'})
        a=probe.contents_key(self.path)
        self.assertTrue(a)
        self.issue({'word/document.xml':b'<body/>','docProps/core.xml':b'new'})
        self.assertEqual(a,probe.contents_key(self.path))
        self.issue({'word/document.xml':b'<body>Updated</body>','docProps/core.xml':b'new'})
        self.assertNotEqual(a,probe.contents_key(self.path))
