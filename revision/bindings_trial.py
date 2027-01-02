"""Label replay on existing development archives. No files are edited.

Run from a harness source checkout with authorized participant instructions
and an artifacts directory. The CSV contains aggregate counts only. There
is no access to the environment, scoring logic or saved grade reports.
"""
import argparse
from collections import Counter
import csv
import hashlib
import io
from pathlib import Path
import posixpath
import re
import zipfile

from bindings import Names,adapt_zip,checked_view


def content(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if len(set(z.namelist()))!=len(z.namelist()):
            raise ValueError('repeated outgoing member')
        return {k:hashlib.sha256(z.read(k)).hexdigest() for k in z.namelist()}


def literal(name):
    return re.compile(r'(?<![\w./:-])'+re.escape(name)+r'(?![\w/-]|\.\w)')


def changes(text,names):
    yield 'unmodified',text,{},True
    roles=[k for k in names if '/' not in k and literal(k).search(text)]
    for k in roles:
        stem,suffix=posixpath.splitext(k)
        label=stem+'_R2'+suffix
        changed=literal(k).sub(label,text)
        yield 'one_revision',changed,{k:label},True
        yield 'extension_case',literal(k).sub(stem+suffix.upper(),text),{k:stem+suffix.upper()},True
        yield 'retired',changed+'\nThe earlier '+k+' is superseded.\n',{k:label},True
        yield 'additional_live_revision',changed+'\nAlso deliver '+k+' in the package.\n',{},False
        yield 'new_folder',literal(k).sub('reissued/'+label,text),{},False
    all_roles={k:posixpath.splitext(k)[0]+'_R2'+posixpath.splitext(k)[1] for k in roles}
    for k,v in all_roles.items():
        text=literal(k).sub(v,text)
    yield 'all_revised',text,all_roles,True
    yield 'additional_package',text+'\nAlso supply output/second_issue.zip.\n',{},False


def replay(text,blob):
    initial=content(blob)
    root='/filesystem'
    wd=re.search(r'working in [\x60"\x27](/filesystem/[^ \n\x60"\x27]+)',text)
    if wd:
        root=wd[1].rstrip('/')
    route=Names(text,root).route()
    if not route:
        raise ValueError('cannot identify initial interface')
    for scenario,prompt,labels,automatic in changes(text,initial):
        plan=Names(prompt,root)
        stop=None
        if plan.route()!=route or not plan.outer:
            stop='no_match'
        else:
            try:
                wire,provenance=adapt_zip(blob,plan)
                reopened=checked_view(wire,provenance)
            except ValueError as exc:
                stop='link_review' if 'cross-reference' in str(exc) else 'binding_review'
        if stop:
            yield scenario,automatic,stop
        elif not automatic:
            yield scenario,automatic,'unexpected_accept'
        else:
            goal={labels.get(k,k):h for k,h in initial.items()}
            if content(wire)!=goal or content(reopened)!=initial:
                yield scenario,automatic,'mismatch'
            else:
                yield scenario,automatic,'exact'


def run(root,archives):
    counts=Counter()
    for task in sorted(archives.iterdir()):
        copies=list((task/'files').rglob('*.zip'))
        if not copies:
            continue
        if len(copies)!=1:
            raise ValueError('expected one issued archive per job')
        text=(root/task.name/'instruction.md').read_text(encoding='utf-8-sig')
        if text.startswith('version https://git-lfs'):
            raise ValueError('local participant files required')
        for category,automatic,action in replay(text,copies[0].read_bytes()):
            counts[category,int(automatic),action]+=1
    return [dict(intervention=k,expected_automatic=auto,observed=act,n=v)
            for (k,auto,act),v in sorted(counts.items())]


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tasks',type=Path)
    parser.add_argument('artifacts',type=Path)
    parser.add_argument('out',type=Path)
    opt=parser.parse_args()
    rows=run(opt.tasks,opt.artifacts)
    with opt.out.open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    for r in rows:
        print(*r.values())
