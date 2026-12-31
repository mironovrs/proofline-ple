"""Deeper paired comparison for the ten shared, rubric-only deliverables.

Examine each generated Word package, including comments and attachments. A
matching value is an equality check on saved bytes, not a judgment of quality.
"""
import argparse
import csv
import hashlib
from itertools import combinations
from pathlib import Path
import io
import zipfile

from files import inventory, message, selected, tasks

LABELS=('draft','reader','release')


def complete(bundle, keep_core=True):
    parts={}
    for name,payload in bundle.items():
        ext=Path(name).suffix.casefold()
        if ext not in ('.docx','.xlsx','.pptx'):
            parts[name]=payload
            continue
        with zipfile.ZipFile(io.BytesIO(payload)) as z:
            names=[n for n in z.namelist() if not n.endswith('/')]
            assert len(set(names))==len(names)
            assert sum(t.file_size for t in z.infolist())<180*1024**2
            parts[name]={n:z.read(n) for n in names if keep_core or n!='docProps/core.xml'}
    return parts


def replace_digest(saved, note):
    """Replace only the exact SHA-256 printed for a single verified output."""
    if len(saved)!=1:return None
    data,=saved.values()
    digest=hashlib.sha256(data).hexdigest().encode('ascii')
    if note.count(digest)!=1:return None
    return note.replace(digest,b'[verified digest]')


def measure(roots,roster):
    with roster.open(encoding='utf-8-sig',newline='') as f:
        keys={r['task'] for r in csv.DictReader(f) if r['grading']=='rubric' and r['shared']=='1'}
    assert len(keys)==10
    folders=[tasks([r]) for r in roots]
    for folder in folders:
        assert keys<=set(folder) and len(folder)==24
    for i,j in combinations(range(3),2):
        for key in sorted(keys):
            a,b=folders[i][key],folders[j][key]
            x,y=inventory(a/'files'),inventory(b/'files')
            m,n=message(a),message(b)
            assert x and y and m and n
            u,v=replace_digest(x,m),replace_digest(y,n)
            yield dict(task=key,left=LABELS[i],right=LABELS[j],
                       exact=int(x==y),projection=int(selected(x)==selected(y)),
                       all_parts=int(complete(x,False)==complete(y,False)),message=int(m==n),
                       all_members=int(complete(x)==complete(y)),
                       digest_only=int(m!=n and u is not None and u==v))


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--exports',nargs=3,required=True,type=Path,metavar=('DRAFT','READER','RELEASE'))
    ap.add_argument('--roster',type=Path,default=Path(__file__).parent/'tables'/'release.csv')
    ap.add_argument('--out',required=True,type=Path)
    opt=ap.parse_args()
    pairs=list(measure(opt.exports,opt.roster))
    with opt.out.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(pairs[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(pairs)
    for a,b in combinations(LABELS,2):
        rows=[r for r in pairs if r['left']==a and r['right']==b]
        print(a,b,len(rows),{k:sum(r[k] for r in rows) for k in ('exact','projection','all_parts','message','all_members','digest_only')})
