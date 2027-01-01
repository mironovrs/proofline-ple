"""Fault injection for the task-side one-file commit."""
import errno
import hashlib
from pathlib import Path
import tempfile
import secrets
import unittest
from unittest.mock import patch
import staged


def memory_files(case):
    """Add the same replace-if-unchanged semantics to the in-memory file fixtures."""
    async def put(session,path,data,previous):
        try:old=await session.read_file(path)
        except (KeyError,FileNotFoundError):old=None
        seen='absent' if old is None else hashlib.sha256(old).hexdigest()
        if seen!=previous:raise ValueError('output changed before commit')
        await session.write_file(path,data)
        return hashlib.sha256(data).hexdigest()
    case.enterContext(patch('staged.put',put))


class Commit(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name).resolve()
        self.dest=self.folder/'products'/'issue.zip'
        self.src=Path(tempfile.gettempdir()).resolve()/('proofline-'+secrets.token_hex(16)+'.part')
        self.addCleanup(self.src.unlink,missing_ok=True)
        self.src.write_bytes(b'current')
        self.sha=staged.identity(self.src)

    def prior(self):
        self.dest.parent.mkdir()
        self.dest.write_bytes(b'prior')
        return staged.identity(self.dest)

    def test_create(self):
        self.assertEqual(staged.commit(self.src,self.dest,'absent',self.sha),self.sha)
        self.assertFalse(self.src.exists())
        self.assertEqual(self.dest.read_bytes(),b'current')

    def test_partial(self):
        old=self.prior()
        self.src.write_bytes(b'cur')
        with self.assertRaisesRegex(ValueError,'staged bytes'):
            staged.commit(self.src,self.dest,old,self.sha)
        self.assertEqual(self.dest.read_bytes(),b'prior')

    def test_newer(self):
        old=self.prior()
        self.dest.write_bytes(b'other writer')
        with self.assertRaisesRegex(ValueError,'output changed'):
            staged.commit(self.src,self.dest,old,self.sha)
        self.assertEqual(self.dest.read_bytes(),b'other writer')

    def test_copy(self):
        old=self.prior()
        replace=staged.os.replace
        def exdev(a,b):
            if a==self.src:raise OSError(errno.EXDEV,'different mount')
            return replace(a,b)
        with patch.object(staged.os,'replace',exdev):
            staged.commit(self.src,self.dest,old,self.sha)
        self.assertEqual(self.dest.read_bytes(),b'current')
        self.assertEqual(list(self.dest.parent.iterdir()),[self.dest])

    def test_full(self):
        old=self.prior()
        with patch.object(staged.os,'replace',side_effect=OSError(errno.EXDEV,'different mount')), \
             patch.object(staged.shutil,'copyfileobj',side_effect=OSError(errno.ENOSPC,'full')):
            with self.assertRaises(OSError):staged.commit(self.src,self.dest,old,self.sha)
        self.assertEqual(self.dest.read_bytes(),b'prior')
        self.assertEqual(list(self.dest.parent.iterdir()),[self.dest])

    async def test_cancel(self):
        class Session:
            async def write_file(inner,path,value):
                self.assertNotEqual(path,str(self.dest))
                raise InterruptedError('disconnected after one chunk')
        with self.assertRaises(InterruptedError):
            await staged.put(Session(),str(self.dest),b'proposal',self.prior())
        self.assertEqual(self.dest.read_bytes(),b'prior')
