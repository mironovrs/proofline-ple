"""An existing destination must be distinguishable from a late edit."""
from hashlib import sha256
from pathlib import PurePosixPath
from types import SimpleNamespace
import unittest

from bindings import Names
from briefpaths import clean,explicit,target
from issue import deliver
from test_dispatch_guard import Session
from test_staged import memory_files


class Starters(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        memory_files(self)
        self.root=PurePosixPath('/app/files/exercise')
        self.p=lambda name:str(self.root/name)
        self.s=Session()
        self.a=SimpleNamespace(session=self.s,path=self.p,opening={})
        self.first=b'provided starter'
        self.revised=b'new issue'

    def set_slot(self,name):
        path=self.p(name)
        self.a.bindings=Names('Deliver the replacement at '+path+'.',str(self.root))
        self.s.storage[path]=self.first
        self.a.opening[path]=dict(sha=sha256(self.first).hexdigest())
        return path

    async def test_confirmed_starters(self):
        for slot in ('output/solution.py','submission/model.ifc'):
            path=self.set_slot(slot)
            data,digest=await deliver(self.a,path,self.revised,replace_slot=slot)
            self.assertEqual(self.s.storage[path],self.revised)
            self.assertEqual(digest,sha256(data).hexdigest())
            last=b'updated'
            await deliver(self.a,path,last,replace_slot=slot)
            self.assertEqual(self.s.storage[path],last)

    async def test_no_overwrite_by_default(self):
        path=self.set_slot('output/solution.py')
        with self.assertRaises(ValueError):await deliver(self.a,path,self.revised)
        self.assertEqual(self.s.storage[path],self.first)

    async def test_project_root_and_revision(self):
        for slot in ('output/solution.py','submission/model.ifc'):
            named=slot.replace('.', '_R3.')
            path=self.set_slot(named)
            self.a.bindings=Names('Deliver ./'+named+'.',str(self.root))
            self.assertEqual(self.a.bindings.output_name(slot),named)
            await deliver(self.a,path,self.revised,replace_slot=slot)
            self.assertEqual(self.s.storage[path],self.revised)

    async def test_refuse_competing_explicit_roots(self):
        slot='output/solution.py'
        path=self.set_slot(slot)
        self.a.bindings=Names('Deliver ./'+slot+' and '+self.p('another/'+slot),str(self.root))
        with self.assertRaises(ValueError):await deliver(self.a,path,self.revised,replace_slot=slot)
        self.assertEqual(self.s.writecount,0)

    def test_strict_spelling(self):
        root=str(self.root)
        rel='./deliverables/sketch.zip'
        self.assertFalse(clean(rel))
        self.assertEqual(target('Write '+rel,root),self.p(rel))
        self.assertEqual(target('Write '+rel+' or '+self.p('second/'+rel),root),None)
        for bad in ('././output/a.zip','../output/a.zip','.//output/a.zip',
                    './output/../output/a.zip','./.hidden/output/a.zip','./other/output/a.zip',
                    'site/./output/a.zip','./output/.secrets/a.zip','./output//a.zip'):
            self.assertEqual(explicit('Write '+bad,root),[],bad)

    async def test_stale_and_unconfirmed(self):
        slot='output/solution.py'
        path=self.set_slot(slot)
        self.s.storage[path]=b'changed since inspection'
        with self.assertRaises(ValueError):await deliver(self.a,path,self.revised,replace_slot=slot)
        self.a.opening.clear()
        with self.assertRaises(ValueError):await deliver(self.a,path,self.revised,replace_slot=slot)
        self.assertEqual(self.s.storage[path],b'changed since inspection')
        self.assertEqual(self.s.writecount,0)

    async def test_wrong_role(self):
        slot='output/solution.py'
        path=self.set_slot(slot)
        for dest,role in ((path,'submission/model.ifc'),(path,'input/starter.py'),
                          ('output/computation.py',slot),('source/solution.py',slot)):
            with self.assertRaises(ValueError):await deliver(self.a,dest,self.revised,replace_slot=role)
        self.assertEqual(self.s.writecount,0)
