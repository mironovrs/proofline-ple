"""Count matches on pairs of team-generated exports. Only equality indicators leave memory.

Exact mode compares all regular files under files/ except hidden state. Selected
mode compares a pre-specified projection. Never execute a solution, follow a
symlink, read application snapshots, or interpret a transcript.
"""
import argparse
import csv
import io
import os
from pathlib import Path
import re
import zipfile


def inventory(folder):
    files={}
    for root,dirs,names in os.walk(folder,followlinks=False):
        root=Path(root)
        dirs[:]=[d for d in dirs if not d.startswith('.') and not (root/d).is_symlink()]
        for n in names:
            if n.startswith('.'):continue
            f=root/n
            if f.is_symlink() or not f.is_file() or f.stat().st_size>95*1024**2:
                raise ValueError('unexpected artifact type')
            files[f.relative_to(folder).as_posix()]=f.read_bytes()
    return files


def selected(files,depth=0):
    if depth>3:raise ValueError('unexpected nesting')
    result={}
    for name,payload in files.items():
        ext=Path(name).suffix.lower()
        if ext in ('.zip','.docx','.xlsx'):
            with zipfile.ZipFile(io.BytesIO(payload)) as z:
                if sum(t.file_size for t in z.infolist())>180*1024**2:
                    raise ValueError('unexpected size')
                names=[n for n in z.namelist() if not n.endswith('/')]
                if len(names)!=len(set(names)):raise ValueError('duplicate name')
                if ext=='.docx':
                    result[name]=z.read('word/document.xml')
                elif ext=='.xlsx':
                    sheets=[k for k in names if k.startswith('xl/worksheets/') or k=='xl/sharedStrings.xml']
                    if not sheets:raise ValueError('empty workbook')
                    result[name]={k:z.read(k) for k in sheets}
                else:
                    result[name]=selected({k:z.read(k) for k in names},depth+1)
        elif ext=='.dxf':
            lines=payload.splitlines()
            start=lines.index(b'ENTITIES')
            result[name]=lines[start:lines.index(b'ENDSEC',start)]
        else:
            result[name]=payload
    return result


def tasks(directories):
    out={}
    for root in directories:
        for folder in root.iterdir():
            if folder.name.startswith('.') or not folder.is_dir():continue
            if folder.is_symlink() or not re.fullmatch('[a-z0-9-]+',folder.name):
                raise ValueError('unexpected export')
            if folder.name in out:raise ValueError('duplicate task')
            out[folder.name]=folder
    return out


def message(folder):
    f=folder/'final_message.md'
    if f.is_symlink():raise ValueError('unexpected message')
    return f.read_bytes() if f.is_file() else None


def compare(left,right):
    a=tasks(left)
    b=tasks(right)
    if a.keys()!=b.keys():raise ValueError('use paired tasks')
    for t in sorted(a):
        u=inventory(a[t]/'files')
        v=inventory(b[t]/'files')
        m,n=message(a[t]),message(b[t])
        exact=projection=''
        if u and v:
            exact=int(u==v)
            try:projection=int(selected(u)==selected(v))
            except (ValueError,KeyError,zipfile.BadZipFile):pass
        yield dict(task=t,left_files=len(u),right_files=len(v),equal_files=exact,
                   equal_selection=projection,equal_message=int(m==n) if m and n else '')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--left',nargs='+',type=Path,required=True)
    ap.add_argument('--right',nargs='+',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True)
    opts=ap.parse_args()
    pairs=list(compare(opts.left,opts.right))
    if not pairs:raise ValueError('no pairs')
    with opts.out.open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(pairs[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(pairs)
    for k in ('equal_files','equal_selection','equal_message'):
        print(k,sum(r[k]==1 for r in pairs),'of',len(pairs),'unavailable',sum(r[k]=='' for r in pairs))
