"""A disposable, offline task environment for the invented commissions.

The controller and checker stay outside. Only a short standard library file
service and synthetic problem inputs enter an unprivileged container. Local
Docker is required. There is no mounted host directory and no image pull.
"""
import base64
import json
import re
import subprocess


WORKER=r'''
import base64,json,os,signal,subprocess,sys,tempfile
from pathlib import Path

def request(row):
    op=row['op']
    if op=='start':
        p=Path(row['folder'])
        if p.parent!=Path('/workspace'):raise ValueError('folder')
        p.mkdir()
        os.chdir(p)
        for k,v in row['files'].items():
            f=Path(k)
            if f.is_absolute() or '..' in f.parts:raise ValueError('input path')
            f.parent.mkdir(parents=True,exist_ok=True)
            f.write_bytes(base64.b64decode(v,validate=True))
        return 'active'
    if op=='read':
        f=Path(row['path'])
        if not f.is_file() or f.stat().st_size>8_000_000:raise FileNotFoundError('missing or oversized file')
        with f.open('rb') as inp:return base64.b64encode(inp.read(8_000_001)).decode()
    if op=='write':
        f=Path(row['path'])
        f.parent.mkdir(parents=True,exist_ok=True)
        raw=base64.b64decode(row['data'],validate=True)
        with f.open('ab' if row['append'] else 'wb') as out:out.write(raw)
        return f.stat().st_size
    if op!='exec':raise ValueError('unknown action')
    with tempfile.TemporaryFile() as temp:
        p=subprocess.Popen(['/bin/bash','-c',row['command']],stdin=subprocess.DEVNULL,stdout=temp,
                           stderr=subprocess.STDOUT,start_new_session=True)
        expired=False
        try:p.wait(timeout=max(1,min(180,float(row['timeout']))))
        except subprocess.TimeoutExpired:
            expired=True
            try:os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            p.wait(timeout=5)
        temp.seek(0)
        data=temp.read(180001)
        return dict(exit_code=p.returncode,timed_out=expired,truncated=len(data)>180000,
                    output=data[:180000].decode('utf-8',errors='replace'))

for line in sys.stdin.buffer:
    try:value={'out':request(json.loads(line))}
    except Exception as error:value={'failure':type(error).__name__+' '+str(error)[:160]}
    print(json.dumps(value,ensure_ascii=True),flush=True)
'''


def command(image):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,160}',image):raise ValueError('local image name')
    return ['docker','run','--pull=never','-i','--rm','--init','--network=none','--read-only','--pids-limit=32',
            '--cap-drop=ALL','--security-opt=no-new-privileges','--user=65534:65534','--workdir=/workspace',
            '--tmpfs','/tmp:rw,mode=1777,size=160m','--tmpfs','/workspace:rw,mode=1777,size=160m',
            '--cpus=1','--memory=768m','--memory-swap=768m','--env','HOME=/tmp','--env','PYTHONDONTWRITEBYTECODE=1',
            '--env','OPENBLAS_NUM_THREADS=1','--env','OMP_NUM_THREADS=1',
            '--entrypoint','/usr/bin/env',image,'python3','-I','-S','-u','-c',WORKER]


class Channel:
    def __init__(self,image):
        self.p=subprocess.Popen(command(image),stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        self.writer,self.reader=self.p.stdin,self.p.stdout

    def close(self):
        self.writer.close()
        self.p.wait(timeout=20)
        self.reader.close()
        if self.p.returncode!=0:raise RuntimeError('container did not close normally')

    def send(self,op,**kwargs):
        self.writer.write((json.dumps(dict(op=op,**kwargs),ensure_ascii=True)+'\n').encode())
        self.writer.flush()
        line=self.reader.readline(12_000_000)
        if not line:raise ConnectionError('no task reply')
        row=json.loads(line)
        if 'failure' in row:raise OSError(row['failure'])
        return row['out']

    def open(self,job):
        result=self.send('start',folder=job.root,files={n:base64.b64encode(v).decode() for n,v in job.files.items()})
        if result!='active':raise ConnectionError('task setup')
