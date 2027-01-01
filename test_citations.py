from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from issue import bundle
import citations as c


class RegisterReview(unittest.IsolatedAsyncioTestCase):
    def test_exact_or_unresolved(self):
        names=['doc/MD-08_Rev_B.txt','doc/MD-08_Rev_C.txt','MD-081.txt']
        self.assertEqual(c.match('MD-08',names),names[:2])
        self.assertEqual(c.match('MD-08 revision B',names),names[:1])
        self.assertEqual(c.match('MD-08_Rev_C.txt',names),names[1:2])
        self.assertEqual(c.match('8',names),[])

    def test_declared_clauses_and_dimensions(self):
        raw=('1.2 Main clearance 2 ft.\n1.21 Maximum auxiliary clearance 15 in.\n'
             '2.1 Return temperature 32 °F\n2.2 Draw 23 kW at 460 V\n'
             '2.3 Between 4 A and 6 A\n3.2 Duty 2 kW\n3.2 Idle 9 W').encode()
        sections=c.clauses('power.md',raw)
        def read(clause,value,unit='',rule=''):
            return c.trace(dict(clause=clause,value=value,unit=unit,rule=rule),sections)[0]
        self.assertEqual(read('§1.2','24 in'),'value located')
        self.assertEqual(read('1.2','15 in'),'recheck')
        self.assertEqual(read('1.21','15','in'),'value located')
        self.assertEqual(read('Section 2.1',0,'degC'),'value located')
        self.assertEqual(read('2.2','23,000 W'),'value located')
        self.assertEqual(read('2.2','23000','kW'),'recheck')
        self.assertEqual(read('2.2','230','ft'),'no comparable reading')
        self.assertEqual(read('2.3','2 A'),'multiple readings')
        self.assertEqual(read('3.2','9 W'),'repeated heading')
        self.assertEqual(read('2.2','2 kW',rule='calculated demand'),'derived')
        self.assertEqual(read('1.2','13'),'no single reading')
        self.assertEqual(read('2.1','32 °C'),'recheck')
        self.assertEqual(read('1.2','12 in','ft'),'no single reading')

    async def test_saved_records(self):
        raw=b'4.3 Maximum process demand 5 kW.\n4.4 Connected load 5.2 kW.'
        parts={'requirements.csv':b'source_doc,section,value,units\nP-101,4.3,5000,W\nP-101,4.4,5000,W\nP-102,4.3,2,W\n'}
        s=SimpleNamespace(read_file=AsyncMock(return_value=raw))
        result=await c.study(s,'/project',[['P-101.md',len(raw)],['archive/P-102.md',30]],bundle(parts))
        self.assertEqual(result['counts'],{'value located':1,'recheck':1,'source not resolved':1})
        self.assertEqual(result['alerts'][0]['row'],3)
        self.assertEqual(result['alerts'][0]['printed'],'5.2 kW')
        self.assertIn('applicability',c.notice(result))
        s.read_file.assert_awaited_once_with('/project/P-101.md')
