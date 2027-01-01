import unittest
from types import SimpleNamespace
from document_status import identify, transmittal, bind


def item(path):
    return SimpleNamespace(name=path.split('/')[-1],path=path)


class Source(unittest.TestCase):
    def setUp(self):
        self.items=[item('/mnt/p/admin/F-21_R2.pdf'),item('/mnt/p/admin/F-21_R4.pdf'),
                    item('/mnt/p/91_archive/F-21_R5.pdf'),item('/mnt/p/other/F-21_R4.pdf')]
        self.data='1 admin/F-21_R2.pdf - ISSUED FOR RECORD\n2 admin/F-21_R4.pdf - ISSUED FOR CONSTRUCTION\n' \
                  '3 91_archive/F-21_R5.pdf - ISSUED FOR DESIGN\n'

    def test_strict(self):
        scope=transmittal(self.data)
        self.assertIs(identify(self.items,'^F-21_',scope),self.items[1])
        self.assertIsNone(scope['f-21_r5.pdf'])
        for tail in ['admin/F-21_R4.pdf - rejected','other/F-21_R4.pdf - Approved',
                     'admin/F-21_R4.pdf - approved except area H','admin/F-21_R4.pdf - pending']:
            with self.assertRaises(ValueError):identify(self.items,'^F-21_',transmittal(self.data+tail))
        with self.assertRaises(ValueError):identify(self.items[:1],'^F-21_',scope)
        with self.assertRaises(ValueError):identify(self.items,'^F-21_',{},False)
        self.assertIs(identify(self.items[:1],'^F-21_',{},False),self.items[0])

    def test_binding(self):
        rows=[('a','C1',4),('b','C2',5)]
        self.assertEqual(bind(rows,{'C1':'file.pdf'},external=('C2',)),
                         [('a','file.pdf',4),('b','C2',5)])
        for labels in ({'C1':'file.pdf'},{'C1':'x_old_obsolete.txt','C2':'b.pdf'}):
            with self.assertRaises(ValueError):bind(rows,labels)

    def test_scope(self):
        from document_status import select
        rec=SimpleNamespace(items=self.items+[item('other/D-12.pdf'),item('service/pumps.csv')])
        chosen,aliases=select(rec,transmittal(self.data),{'detail':'^F-21_'},{'plan':'^D-'})
        self.assertEqual(len(rec.items),6)
        self.assertEqual([x.name for x in chosen.items],['F-21_R4.pdf','D-12.pdf','pumps.csv'])
        self.assertEqual(aliases,{'detail':'F-21_R4.pdf','plan':'D-12.pdf'})

    def test_partial_join(self):
        from document_status import hints
        def q(name,body=''):
            return dict(file=name,location='text',text=body,sha256='x')
        register=q('Issue register.csv','item,file name,status\n2,"west/a, rev D.pdf",Approved\n'
                    '4,west/E.pdf,ISSUED FOR REVIEW\n7,west/K.csv,HOLD\n8,H.csv,approved')
        cards=[register,q('west/a, rev D.pdf'),q('west/E.pdf'),q('west/K.csv'),q('H.csv'),q('A.pdf')]
        evidence=hints(cards,['other/H.csv'])
        self.assertEqual([x.get('_check_issue') for x in evidence],[None,False,True,True,True,None])
        self.assertEqual(evidence[1]['_issue_stamps'],[(register['file'],'x')])
        cards.append(q('admin/Transmittal.txt','west/a, rev D.pdf - pending'))
        # The plain schedule grammar does not claim filenames containing spaces.
        cards.append(q('issue_index.csv','path|disposition\nwest/a, rev D.pdf|superseded'))
        self.assertTrue(hints(cards)[1]['_check_issue'])

    def test_dependency(self):
        from document_status import hints
        import tempfile,hashlib,task_writer
        from pathlib import Path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            rows=[]
            for name,text in [('log.txt','unit rating 90 A'),('transmittal.csv','document,status\nlog.txt,issued\n')]:
                b=text.encode()
                (root/name).write_bytes(b)
                rows.append(dict(file=name,text=text,sha256=hashlib.sha256(b).hexdigest()))
            result=hints(rows)[0]
            with patch.object(task_writer,'_sources',{'E1':result}),patch.object(Path,'cwd',return_value=root):
                self.assertEqual(task_writer.excerpt('E1'),'unit rating 90 A')
                (root/'transmittal.csv').write_text('document,status\nlog.txt,void\n',encoding='utf-8')
                with self.assertRaisesRegex(ValueError,'source changed'):task_writer.excerpt('E1')

    def test_scoped_collision(self):
        from document_status import hints
        def verify(text,*names):
            cards=[dict(text=text,file='Issue_index.csv',sha256='s')]
            cards.extend(dict(text='load 100 kN',file=k,sha256='h') for k in names)
            return [x.get('_check_issue') for x in hints(cards)[1:]]
        self.assertEqual(verify('file,status\na/P.txt,Issued\nb/P.txt,Issued for comment','a/P.txt','b/P.txt'),
                         [False,True])
        self.assertEqual(verify('file,status\nP.txt,Approved','P.txt','p.txt'),[True,True])
        self.assertEqual(verify('file,status\nP.txt,IFC','P.txt'),[True])
        self.assertEqual(verify('Legend: IFC = Issued for construction\nfile,status\nP.txt,IFC','P.txt'),[False])
        self.assertEqual(verify('Document a/P.txt is marked approved as noted.','a/P.txt'),[True])
        self.assertEqual(verify('The file W 12.txt has status Issued for construction.','W 12.txt'),[False])

    def test_pipe_header_governs(self):
        from document_status import listing
        self.assertEqual(listing('file | status | notes\nF.txt | Issued for use |'),{'f.txt':'F.txt'})
        self.assertEqual(listing('file | status | notes\nF.txt | Issued | Pending review'),{'f.txt':None})
        self.assertEqual(listing('file | comments\nF.txt | Issued'),{})
        self.assertEqual(listing('file | old | status\nF.txt | Issued | Withdrawn'),{'f.txt':None})
        self.assertEqual(listing('file | status | status\nF.txt | Issued | Issued'),{})
        self.assertEqual(listing('file | status\nF.txt | Issued\nF.txt | Void | more'),{})
        self.assertEqual(listing('F.txt | issued\nB.txt | withdrawn'),{'f.txt':'F.txt','b.txt':None})
