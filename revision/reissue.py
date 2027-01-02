"""Pair ten generated reports without interpreting any engineering content.

Only the originally shareable, rubric-only cohort is eligible. Reads files from
the agent's export and its final message. Compares every uncompressed Office
member. No document text, identifiers from inside the files or paths are returned.
"""
import argparse
import csv
from dataclasses import dataclass
import hashlib
import io
import os
from pathlib import Path
import re
import zipfile


@dataclass
class Delivery:
    paths: tuple
    files: tuple
    members: tuple
    message: bytes
    receipt: bytes | None


def package(raw, name):
    """Keep all member identities and bytes, including metadata and comments."""
    if Path(name).suffix.lower() not in ('.docx','.xlsx','.pptx','.zip'):
        return raw
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        files=[f for f in archive.infolist() if not f.is_dir()]
        if (len(files)>15000 or sum(f.file_size for f in files)>180*1024**2
                or len(files)!=len({f.filename for f in files})):
            raise ValueError('check archive structure')
        return tuple(sorted((f.filename,archive.read(f)) for f in files))


def inspect(folder, key):
    if not re.fullmatch('[a-z0-9-]+',key):
        raise ValueError('invalid task name')
    root=folder/key
    files=root/'files'
    message=root/'final_message.md'
    if (root.is_symlink() or files.is_symlink() or message.is_symlink()
            or files.resolve().parent!=root.resolve() or not files.is_dir()
            or not message.is_file() or message.stat().st_size>500_000):
        raise ValueError('unexpected delivery')
    names=[]
    for base,dirs,items in os.walk(files,followlinks=False):
        dirs[:]=[d for d in dirs if not d.startswith('.') and not (Path(base)/d).is_symlink()]
        for n in items:
            if n.startswith('.'):
                continue
            path=Path(base)/n
            if (path.is_symlink() or not path.is_file() or path.stat().st_size>95*1024**2
                    or files.resolve() not in path.resolve().parents):
                raise ValueError('invalid file')
            names.append(path)
    if not names:
        raise ValueError('no ordinary file')
    names.sort()
    saved=tuple(f.read_bytes() for f in names)
    paths=tuple(f.relative_to(files).as_posix() for f in names)
    members=tuple(package(raw,f) for raw,f in zip(saved,names))
    note=message.read_bytes()
    receipt=None
    if len(saved)==1:
        actual=hashlib.sha256(saved[0]).hexdigest().encode('ascii')
        if note.count(actual)==1:
            receipt=note.replace(actual,b'[verified digest]')
    return Delivery(paths,saved,members,note,receipt)


def compare(key,a,b,left,right):
    m=inspect(left,key)
    n=inspect(right,key)
    same=m.paths==n.paths
    exact=same and m.files==n.files
    unpacked=same and m.members==n.members
    receipt=(m.receipt is not None and m.receipt==n.receipt)
    return dict(task=key,left=a,right=b,paths=int(same),binary=int(exact),members=int(unpacked),
                message=int(m.message==n.message),digest_only=int(m.message!=n.message and receipt),
                single=int(len(m.files)==len(n.files)==1))


def roster(file):
    with file.open(encoding='utf-8-sig',newline='') as fp:
        keys=[r['task'] for r in csv.DictReader(fp) if r['grading']=='rubric' and r['shared']=='1']
    if len(set(keys))!=len(keys) or len(keys)!=10:raise ValueError('expected ten paired tasks')
    return keys


PAIRS=(('study_M','study_Q'),('study_M','release_M'),('earlier_M','release_M'))


def verify(file,earlier):
    names=roster(earlier)
    with file.open(encoding='utf-8-sig',newline='') as fp:
        rows=list(csv.DictReader(fp))
    expected={(x,a,b) for a,b in PAIRS for x in names}
    if len(rows)!=len(expected) or {(r['task'],r['left'],r['right']) for r in rows}!=expected:
        raise ValueError('pairing')
    counts={}
    for a,b in PAIRS:
        group=[r for r in rows if (r['left'],r['right'])==(a,b)]
        for row in group:
            binary,members,paths,msg,digest,one=(
                int(row[k]) for k in ('binary','members','paths','message','digest_only','single'))
            if (not 0<=binary<=members<=paths<=1 or not 0<=msg<=1 or not 0<=digest<=one<=1
                    or msg+digest>1 or binary+digest>1):
                raise ValueError('inconsistent flags')
        counts[a+'_'+b]={k:sum(int(r[k]) for r in group) for k in
                           ('paths','binary','members','message','digest_only','single')}
    return counts


def rows(file):
    with file.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def cohort(tables, earlier):
    file = tables / 'reissue.csv'
    verify(file, earlier / 'release.csv')
    links = PAIRS[:2]
    candidates = []
    for left, right in links:
        candidates.append({r['task'] for r in rows(file)
                           if (r['left'], r['right']) == (left, right)
                           and all(r[k] == '1' for k in ('paths', 'members', 'single'))
                           and '1' in (r['message'], r['digest_only'])})
    docs = sorted(set.intersection(*candidates))
    if len(docs) != 3:
        raise ValueError('check the matched files before replay')
    return docs



if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--roster',required=True,type=Path)
    parser.add_argument('--out',required=True,type=Path)
    for name in ('study_M','study_Q','release_M','earlier_M'):
        parser.add_argument('--'+name,required=True,type=Path)
    args=parser.parse_args()
    roots=vars(args)
    keys=roster(args.roster)
    grid=[compare(k,a,b,roots[a],roots[b]) for a,b in PAIRS for k in keys]
    with args.out.open('w',encoding='utf-8',newline='') as fp:
        writer=csv.DictWriter(fp,fieldnames=grid[0],lineterminator='\n')
        writer.writeheader()
        writer.writerows(grid)
    print(verify(args.out,args.roster))
