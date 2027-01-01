"""Version checks use in-memory files and a task-like read interface."""
from hashlib import sha256
import json
import shlex
import types
from unittest import IsolatedAsyncioTestCase
import file_versions as version
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def digest(b):return sha256(b).hexdigest()


class Session:
    def __init__(self):
        self.files={}
        self.left=2000
        self.seen=[]
        self.logs=[]

    def time_left(self):return self.left
    async def read_file(self,path):return self.files[path]
    async def log(self,line):self.logs.append(line)

    async def exec(self,cmd,seconds):
        args=shlex.split(cmd)
        assert args[:5]==['python3','-I','-S','-c',version.SCRIPT]
        assert seconds==15
        names=args[5:]
        assert 0<len(names)<=version.BATCH
        self.seen+=names
        return dict(exit_code=0,output=json.dumps([digest(self.files[n]) if n in self.files else None for n in names]))


class Edits(IsolatedAsyncioTestCase):
    def test_stream(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve()
            sensed=root/'Head A, №4.csv'
            raw=b'X'*262151
            sensed.write_bytes(raw)
            files=[sensed,root/'missing',root]
            if os.name=='posix':
                alias=root/'alias'
                alias.symlink_to(sensed)
                files.append(alias)
            seen=subprocess.check_output([sys.executable,'-I','-S','-c',version.SCRIPT,*map(str,files)])
            self.assertEqual(json.loads(seen),[digest(raw)]+[None]*(len(files)-1))

    def setUp(self):
        self.s=Session()
        self.book=version.Ledger()
        self.source="/workspace/Robert's schedule 01.csv"
        self.output='/workspace/output/usage.csv'
        self.s.files={self.source:b'name,power\nA,100\n',self.output:b'name,use\nA,0.3\n'}
        self.issued={self.output:digest(self.s.files[self.output])}
        self.agent=types.SimpleNamespace(session=self.s,source_versions=self.book,issued_hashes=self.issued)
        self.book.add(self.source,self.s.files[self.source])

    async def verify(self,expected):
        result=await version.check(self.s,self.book,self.issued)
        self.assertEqual(result[0],expected)
        return result

    async def test_source(self):
        self.s.files['/workspace/not_used.csv']=b'adjusted'
        self.assertEqual(await self.verify('stable'),('stable',2,2))
        self.assertEqual(self.s.seen,[self.output,self.source])
        self.assertEqual(await version.close(self.agent,'ok'),'ok')
        self.assertEqual(len(self.s.logs),1)
        self.s.files[self.source]+=b'\n'
        await self.verify('stale')
        self.assertIn('provisional',await version.close(self.agent,'ok'))
        del self.s.files[self.source]
        await self.verify('incomplete')

    async def test_reread(self):
        before=self.s.files[self.source]
        self.s.files[self.source]=before+b'changed'
        await version.read(self.agent,self.source)
        self.s.files[self.source]=before
        await self.verify('stale')

    async def test_last_output(self):
        first=self.s.files[self.output]
        self.s.files[self.output]=first+b'edited'
        await self.verify('stale')
        self.issued[self.output]=digest(self.s.files[self.output])
        await self.verify('stable')
        self.s.files[self.output]=first
        await self.verify('stale')

    async def test_batches(self):
        for i in range(120):
            key='/app/files/source '+str(i)+'.pdf'
            self.s.files[key]=str(i).encode()
            self.book.add(key,self.s.files[key])
        self.assertEqual(await self.verify('stable'),('stable',122,122))
        self.assertCountEqual(self.s.seen,self.s.files)
        self.s.left=54
        self.assertEqual(await self.verify('incomplete'),('incomplete',0,122))

    async def test_unobservable(self):
        async def unknown(*args):return dict(exit_code=0,output='[]')
        self.s.exec=unknown
        await self.verify('incomplete')
        self.assertIn('incomplete',await version.close(self.agent,'ok'))

    async def test_scope(self):
        for name in ('/elsewhere.csv','/workspace/../input','/workspace/.private',
                     '/workspace/passwords.csv','/app/files/x\nrecord.txt','/filesystem/a/../B'):
            self.book.add(name,b'')
        await self.verify('incomplete')
        self.assertEqual(self.s.seen,[self.output,self.source])
        self.assertEqual(len(self.book.opened),1)
