"""Positive and negative controls for repairs without changing a payload."""
import hashlib
import io
import unittest
import zipfile

import dispatch_guard as dg
import fieldnotes
from handover import Handover
from types import SimpleNamespace as NS

PATH='/workspace/project/output/run.zip'
REQUEST=('Send /workspace/project/output/run.zip. Include at the archive root '
         'pump.csv with columns id, kW. Add audit.json with keys source, status.')
PARTS={'pump.csv':b'id,kW\nA,1.3\n','audit.json':b'{"source":"test","status":true}'}


def wrap(parts,request=REQUEST):
    d,b=dg.declarations(request,PATH,{})
    return dg.remove_wrapper(*dg.packed(parts)[:2],d,b)


class Contracts(unittest.TestCase):
    def test_parentheses_and_quoted_labels(self):
        text=('Send output/run.zip. Inputs appear in src/t.csv with columns A, B.\n'
              'meters.csv (headings id, kW)\nReport.xlsx (worksheets "Sums", "Costs")\n'
              'detail.json with keys \x60total\x60 and \x60valid\x60.')
        facts,muted,_=fieldnotes.inspect(text,[PATH])
        self.assertIn('src/t.csv',muted)
        self.assertEqual(facts,{'meters.csv':['id','kW'],'Report.xlsx':['Sums','Costs'],
                                'detail.json':['total','valid']})

    def test_named_only(self):
        text='Submit output/run.zip. Include only fans.csv and review.md.'
        rows,_=fieldnotes.merge(text,[PATH],{PATH:{'fans.csv':['rpm']}})
        self.assertEqual(rows[PATH],{'fans.csv':['rpm'],'review.md':[]})

    def test_precedence(self):
        text='Issue output/run.zip. check.csv - column labels: id, v. audit.json with keys date, ok.'
        a,why=fieldnotes.merge(text,[PATH],{PATH:{'date':['date'],'check.csv':['time']}})
        self.assertEqual(a,{PATH:{'check.csv':['id','v'],'audit.json':['date','ok']}})
        self.assertIn('date',why)
        self.assertIn('check.csv',why)
        b,_=fieldnotes.merge(text+' Also include the extensionless file named date here.',
                             [PATH],{PATH:{'date':[]}})
        self.assertIn('date',b[PATH])

    def test_exclusion(self):
        text=('Send output/run.zip. A former example contained inputs/Q.csv with headers x, y. '
              'Optional backup.json with keys id, price. '
              'Send only t.csv with columns date, qty.')
        out,_=fieldnotes.merge(text,[PATH],{PATH:{'inputs/Q.csv':['x'],'backup.json':['id']}})
        self.assertEqual(out,{PATH:{'t.csv':['date','qty']}})

    def test_contradiction(self):
        text='Use output/run.zip. Include a.csv with headings A, B. The columns in a.csv are A, C.'
        out,causes=fieldnotes.merge(text,[PATH],{PATH:{'a.csv':['A','B']}})
        self.assertEqual(out,{})
        self.assertIn('a.csv',causes)

    def test_root(self):
        for mixed in (True,False):
            raw,ids,note=wrap({('' if mixed and k.endswith('csv') else 'folder/')+k:v for k,v in PARTS.items()})
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                self.assertEqual({k:z.read(k) for k in z.namelist()},PARTS)
            self.assertEqual(ids,{k:hashlib.sha256(v).hexdigest() for k,v in PARTS.items()})

    def test_nested(self):
        text=('Send output/run.zip. Preserve both directories. '
              'logs/pump.csv with headers id, kW. proof/audit.json with keys source, status.')
        parts={'pack/logs/pump.csv':PARTS['pump.csv'],'pack/proof/audit.json':PARTS['audit.json']}
        raw,ids,note=wrap(parts,text)
        self.assertEqual(set(ids),{'logs/pump.csv','proof/audit.json'})
        self.assertIsNone(wrap(PARTS,text))

    def test_abstain(self):
        trial={'pack/'+k:v for k,v in PARTS.items()}
        for p in (PARTS,{'pack/pump.csv':PARTS['pump.csv']},dict(trial,extra=b'unknown'),
                  {**trial,'pack/pump.csv':b'tag,kW\nA,1.3\n'},
                  {**trial,'pack/audit.json':b'{"source":"pack/pump.csv","status":true}'},
                  {'inputs/'+k:v for k,v in PARTS.items()},
                  {'pack/pump.csv':PARTS['pump.csv'],'second/audit.json':PARTS['audit.json']}):
            self.assertIsNone(wrap(p))
        for text in [REQUEST+' Do not put anything at the root.',REQUEST.replace('at the archive root',''),
                     REQUEST+' Preserve both directories.',REQUEST+' Include a.csv with headings a, b.']:
            self.assertIsNone(wrap(trial,text))


class Session:
    def __init__(self):
        self.instruction=REQUEST
        self.storage={PATH.rsplit('/',1)[0]+'/'+k:v for k,v in PARTS.items()}
        self.writecount=0
    def time_left(self):return 150
    async def exec(self,cmd,timeout):
        path=cmd.split()[-1]
        return dict(exit_code=0,output='regular' if path in self.storage else 'absent')
    async def read_file(self,path):return self.storage[path]
    async def write_file(self,path,value):
        self.storage[path]=value
        self.writecount+=1


class Recovery(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from test_staged import memory_files
        memory_files(self)

        self.session=Session()
        self.a=NS(session=self.session,files={},contract={},evidence_log=[],finish_margin=90)
        self.h=Handover(self.a,PATH,{'empty_delivery':True})
        for path,v in self.session.storage.items():
            self.h.track(path,hashlib.sha256(v).hexdigest())

    async def test_complete(self):
        self.assertIsNone(self.h.saved)
        result=await self.h.checkpoint(True)
        self.assertIn('Packed',result)
        self.assertIn(PATH,self.session.storage)
        self.assertEqual(self.session.writecount,1)
        await self.h.checkpoint(True)
        self.assertEqual(self.session.writecount,1)

    async def test_stale(self):
        self.session.storage[next(iter(self.session.storage))]=b'bad'
        await self.h.checkpoint(True)
        self.assertEqual(self.session.writecount,0)

    async def test_occupied(self):
        self.h.survey['empty_delivery']=False
        await self.h.checkpoint(True)
        self.assertEqual(self.session.writecount,0)

    async def test_preserve_verified_field(self):
        first=dg.packed(PARTS)
        await self.h.publish(*first)
        second=dg.packed(dict(PARTS,**{'pump.csv':b'id,L_s\nA,1.9\n'}))
        result=await self.h.publish(*second)
        self.assertIn('disappear',result)
        self.assertEqual(self.session.storage[PATH],first[0])

    async def test_external_change_notice_only(self):
        first=dg.packed(PARTS)
        await self.h.publish(*first)
        other=dg.packed(dict(PARTS,**{'pump.csv':b'id,L_s\nA,1.9\n'}))
        self.session.storage[PATH]=other[0]
        result=await self.h.checkpoint(True)
        self.assertIn('changed required labels',result)
        self.assertEqual(self.h.saved,first[0])
        self.assertEqual(self.session.storage[PATH],other[0])

    def test_exact_edits(self):
        a='x = 1\ns = x + 1'
        self.assertEqual(dg.revise(a,'x = 1','x = 3'),'x = 3\ns = x + 1')
        for old,new in [('x','y'),('y',''),('s',None),('', 'p')]:
            with self.assertRaises(ValueError):dg.revise(a,old,new)

    async def test_readback_difference(self):
        broken=dg.packed({'pump.csv':b'id,L_s\nA,1.9\n'})
        await self.h.publish(*broken)
        self.assertEqual(self.h.outstanding['audit.json'],'missing member')
        self.assertEqual(self.h.outstanding['pump.csv']['missing_or_duplicated'],['kW'])
        await self.h.publish(*dg.packed(PARTS))
        self.assertFalse(self.h.outstanding)

    async def test_single_directory(self):
        self.session.storage[PATH]=dg.packed({'outer/'+k:v for k,v in PARTS.items()})[0]
        self.assertIn('Removed one',await self.h.checkpoint(True))
        self.assertEqual(self.session.writecount,1)
        self.assertEqual(self.h.saved,self.session.storage[PATH])


if __name__=='__main__':unittest.main()
