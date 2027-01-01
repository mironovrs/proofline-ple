"""Compare a specialist's consumed source bytes and last saved edition at return.

Observe only files actually fetched or issued in this job. The receipt is
a bounded, sequential check. A source may be irrelevant, a different source
may be missing, and another edit could arrive after its final observation.
No application state, solution quality or authority can be inferred here.
"""
from hashlib import sha256
import json
import re
import shlex
import time

import briefpaths

MAX_SOURCE=256
MAX_BYTES=320*1024**2
BATCH=52
BLOCK=re.compile(r'(?i)(?:^|[/._-])(?:tokens?|keys?|credentials?|private|secret[s]?|passwords?|'
                 r'graders?|evaluators?|verifiers?|reference_answers?)(?:[/._-]|$)')


def safe(path):
    return (isinstance(path,str) and path.startswith(('/workspace/','/filesystem/','/app/files/'))
            and len(path)<=420 and not BLOCK.search(path) and briefpaths.clean(path)
            and all(ord(c)>=32 for c in path))


class Ledger:
    def __init__(self):
        self.opened={}
        self.bytes=0
        self.changed=set()
        self.partial=False

    def add(self,path,raw):
        if not safe(path):
            self.partial=True
            return
        if path not in self.opened:
            if len(self.opened)>=MAX_SOURCE or self.bytes+len(raw)>MAX_BYTES:
                self.partial=True
                return
            self.bytes+=len(raw)
        digest=sha256(raw).hexdigest()
        if self.opened.setdefault(path,digest)!=digest:self.changed.add(path)


def observe(agent,path,raw):
    ledger=getattr(agent,'source_versions',None)
    if ledger is not None:ledger.add(path,raw)
    return raw


async def read(agent,path):
    return observe(agent,path,await agent.session.read_file(path))


# The task process receives filenames only, never the expected digests.
# Check the file type and resolved name before streaming each known path.
SCRIPT="""import hashlib,json,os,stat,sys
def current(path):
    try:
        if os.path.realpath(path)!=path:return None
        before=os.stat(path,follow_symlinks=False)
        if not stat.S_ISREG(before.st_mode) or before.st_size>80000000:return None
        h=hashlib.sha256()
        with open(path,'rb') as f:
            if not os.path.samestat(before,os.fstat(f.fileno())):return None
            total=0
            while True:
                block=f.read(262144)
                if not block:break
                total+=len(block)
                if total>before.st_size:return None
                h.update(block)
        after=os.stat(path,follow_symlinks=False)
        if (total!=before.st_size or after.st_mtime_ns!=before.st_mtime_ns or
                after.st_size!=total or not os.path.samestat(before,after)):return None
        return h.hexdigest()
    except OSError:
        return None
print(json.dumps([current(p) for p in sys.argv[1:]],separators=(',',':')))"""


async def check(session,book,saved):
    """Return one of stale, incomplete and stable. A known change takes priority."""
    sources=book.opened
    stale=bool(book.changed)
    partial=book.partial or not saved or not sources
    versions=dict(sources)
    for path,digest in saved.items():
        if not safe(path) or not re.fullmatch('[a-f0-9]{64}',str(digest)):
            partial=True
            continue
        if path in sources:stale=True
        versions[path]=digest
    paths=sorted(versions,key=lambda k:(k not in saved,k))
    start=time.monotonic()
    verified=0
    for i in range(0,len(paths),BATCH):
        left=session.time_left()
        if time.monotonic()-start>24 or (left is not None and left<55):
            partial=True
            break
        batch=paths[i:i+BATCH]
        try:
            cmd=shlex.join(['python3','-I','-S','-c',SCRIPT,*batch])
            r=await session.exec(cmd,15)
            if r.get('exit_code')!=0 or r.get('truncated') or r.get('timed_out'):
                partial=True
                break
            result=json.loads(r['output'])
            if type(result)!=list or len(result)!=len(batch):raise ValueError('incomplete digest list')
            for k,actual in zip(batch,result):
                if actual is None:partial=True
                elif not isinstance(actual,str) or not re.fullmatch('[a-f0-9]{64}',actual):partial=True
                elif actual!=versions[k]:stale=True
                else:verified+=1
        except Exception:
            partial=True
            break
    state='stale' if stale else 'incomplete' if partial else 'stable'
    return state,verified,len(versions)


async def close(agent,answer):
    """Keep the saved draft and flag a failed final comparison without reissuing."""
    book=agent.source_versions
    issued=getattr(agent,'issued_hashes',{})
    if not answer or not issued:return answer
    try:
        status,verified,n=await check(agent.session,book,issued)
    except Exception:
        status,verified,n='incomplete',0,0
    if status=='stale':
        return ('A checked record changed during preparation. Treat the saved issue as provisional. '
                'Reconcile current sources and repeat the calculation before relying on it.\n'+answer)
    if status=='incomplete':
        return ('The last version comparison was incomplete. Reconfirm the current files before use.\n'+answer)
    try:await agent.session.log(f'Version check. {verified} of {n} tracked files retained the observed bytes.')
    except Exception:pass
    return answer
