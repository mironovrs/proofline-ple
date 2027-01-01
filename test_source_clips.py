from pathlib import Path
import tempfile
import hashlib
import unittest
from unittest.mock import patch

from source_clips import choose, chunks, eligible, shortlist, collect
import task_writer


class SourceGuide(unittest.IsolatedAsyncioTestCase):
    async def test_conflicting_documents(self):
        class Records:
            def __init__(self):
                self.read=[]
            async def read_file(self,path):
                self.read.append(path)
                return files[path[3:]]
        files={'a.pdf':b'not a PDF','data/demand.csv':b'branch,A\n1,12',
               'criteria.md':b'Normal duty on branch 1 shall be limited to 10 A.',
               'rfi.txt':b'RFI 113 supersedes the earlier branch limit. Maximum current is 9 A.',
               'old/superseded.txt':b'12 A minimum','output/test.txt':b'maximum 1 amp'}
        session=Records()
        table=[[k,len(v)] for k,v in files.items() if not k.endswith('.pdf')]
        cards=await collect(session,'/p',table,'For branch 1 review the current and cite the RFI.')
        self.assertEqual(len(cards),3)
        self.assertEqual(set(session.read),{'/p/'+k for k in ('data/demand.csv','criteria.md','rfi.txt')})
        self.assertEqual(cards['E1']['file'],'rfi.txt')
        self.assertIn('9 A',cards['E1']['text'])

    def test_supply(self):
        q='Check cold design flow. Include standby and the feeder current.'
        values=chunks('pipes.md',b'Cold design flow 19 L/s.\nOnly standby permitted.\n'*900)
        values+=chunks('feeder.md',b'The primary feeder must be limited to 112 A.')
        values+=chunks('standby.md',b'When starting a standby pump the limit is 75 A.')
        selected=choose(q,values,2000)
        self.assertEqual({row['file'] for row in selected.values()},{'pipes.md','feeder.md','standby.md'})
        self.assertEqual(selected,choose(q,values,2000))

    def test_paths(self):
        for name in ['../a.txt','/other/a.txt','records/.private.txt','foo/backup/spec.md',
                     'inputs/credentials.xlsx','inputs/reference_answer.md','a/../a.txt',
                     'archive/terms.txt','obsolete.docx','foo\\b.pdf','docs/test\x00.md','solution/pipes.csv']:
            self.assertFalse(eligible(name),name)
        self.assertTrue(eligible('issued/avoid interference.pdf'))
        self.assertTrue(eligible('issued/pump room plan.dxf'))
        self.assertEqual(shortlist([['a/b.pdf',8],['x.md',12],['/bad.pdf',1]],'review x.md')[0],('x.md',12))
        self.assertEqual(choose('limit',chunks('data.md',b'temperature 62 degC'),100),{})

    def test_visible_paths(self):
        import ezdxf,io,json
        doc=ezdxf.new('R2010')
        doc.units=4
        doc.modelspace().add_line((0,0),(3,4))
        stream=io.StringIO()
        doc.write(stream)
        items=chunks('drawing.dxf',stream.getvalue().encode('utf-8'),'route length')
        row=json.loads(items[0]['text'])
        self.assertEqual(row['lengths'][0][1],5)
        self.assertEqual(row['unit'],'mm')

    def test_recheck_source(self):
        with tempfile.TemporaryDirectory() as root:
            file=Path(root)/'spec.txt'
            file.write_bytes(b'limit 90')
            item=chunks('spec.txt',file.read_bytes())[0]
            self.assertEqual(item['sha256'],hashlib.sha256(file.read_bytes()).hexdigest())
            with patch.object(task_writer,'_sources',{'E2':item}),patch.object(Path,'cwd',return_value=Path(root).resolve()):
                self.assertEqual(task_writer.excerpt('E2'),'limit 90')
                file.write_bytes(b'limit 99')
                with self.assertRaisesRegex(ValueError,'source changed'):task_writer.excerpt('E2')
