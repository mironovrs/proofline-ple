"""One-file handover from a chunked, non-atomic task file interface.

Only an already checked byte string enters the task staging area. A partial
transfer cannot truncate the last delivery. Check the observed prior version
again immediately before rename. This assumes one project writer. Concurrent,
uncooperative writers would require a filesystem transaction or a shared lock.
"""
import errno
import hashlib
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import stat
import sys
import tempfile


def identity(path):
    if not os.path.lexists(path):return 'absent'
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:raise ValueError('not a single regular file')
    with path.open('rb') as f:
        h=hashlib.sha256()
        while chunk:=f.read(262144):h.update(chunk)
    return h.hexdigest()


def commit(src,dest,previous,after):
    """The source is an exclusively staged task file. Never move a project input."""
    src,dest=Path(src),Path(dest)
    if (not dest.is_absolute() or src==dest or src.parent!=Path(tempfile.gettempdir()).resolve()
         or not re.fullmatch(r'proofline-[0-9a-f]{32}\.part',src.name)
         or not re.fullmatch(r'[0-9a-f]{64}',after)
         or not re.fullmatch(r'absent|[0-9a-f]{64}',previous)):
        raise ValueError('invalid delivery request')
    if not src.is_file() or src.is_symlink():raise ValueError('missing staging file')
    copy=None
    try:
        if identity(src)!=after:raise ValueError('staged bytes differ')
        if dest.parent.resolve()!=dest.parent:raise ValueError('unconfirmed output directory')
        dest.parent.mkdir(parents=True,exist_ok=True)
        if dest.parent.resolve()!=dest.parent:raise ValueError('output folder changed')
        if identity(dest)!=previous:raise ValueError('output changed before commit')
        try:os.replace(src,dest)
        except OSError as ex:
            if ex.errno!=errno.EXDEV:raise
            fd,tmp=tempfile.mkstemp(prefix='.proofline-',suffix='.part',dir=dest.parent)
            copy=Path(tmp)
            with os.fdopen(fd,'wb') as out,src.open('rb') as data:
                shutil.copyfileobj(data,out,262144)
                out.flush()
                os.fsync(out.fileno())
            if identity(copy)!=after or identity(dest)!=previous:
                raise ValueError('cross-volume delivery changed')
            os.replace(copy,dest)
        if identity(dest)!=after:raise ValueError('destination mismatch')
        return after
    finally:
        if copy is not None:copy.unlink(missing_ok=True)
        src.unlink(missing_ok=True)


async def put(session,path,data,previous='absent'):
    """The target must still be absent or match the last project-side readback."""
    if not isinstance(data,(bytes,bytearray)) or not data:raise ValueError('nothing to deliver')
    temp='/tmp/proofline-'+secrets.token_hex(16)+'.part'
    sha=hashlib.sha256(data).hexdigest()
    code=Path(__file__).read_text(encoding='utf-8')
    cmd='python3 -I -S -c '+shlex.quote(code)+' '+shlex.join((temp,path,previous,sha))
    await session.write_file(temp,data)
    result=await session.exec(cmd,40)
    if result.get('exit_code')!=0 or result.get('output','').strip()!=sha:
        # A late acknowledgement can be lost. Do not retry an uncertain commit.
        raise ValueError('no matching delivery receipt. Check the last file before retrying')
    return sha


if __name__=='__main__':
    print(commit(*sys.argv[1:]))
