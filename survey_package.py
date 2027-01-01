"""Static survey run by the task's isolated python3 -I -S interpreter.

Describe project files and bounded samples for the solver. No imports from
the project, no execution of inputs, no extraction and no network.
"""
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

EXTENSIONS=set('csv tsv txt md pdf png jpg jpeg json xlsx docx dxf ifc idf eml yaml yml dwg xml html zip'.split())
EXCLUDE=set('tests test grader graders scoring private .git answers solution solutions output deliverables submission __pycache__ node_modules'.split())


def names_of(book):
    with zipfile.ZipFile(book) as z:
        info=z.getinfo('xl/workbook.xml')
        if info.file_size>450000:return []
        xml=z.read(info)
        if b'<!' in xml or b'\x00' in xml:return []
        return [v.get('name','')[:50] for v in ET.fromstring(xml).iter() if v.tag.endswith('}sheet')][:25]


def describe(path):
    kind=path.suffix.lower()
    if kind=='.xlsx':return names_of(path)
    if kind not in ('.csv','.tsv','.md','.txt','.json'):return ''
    with path.open('rb') as f:raw=f.read(1700)
    if not raw or b'\x00' in raw:return ''
    text=raw.decode('utf-8-sig',errors='replace')
    if kind in ('.csv','.tsv'):
        return text.splitlines()[0][:230]
    if kind=='.json':return re.findall(r'"([^"\n]{1,60})"\s*:',text)[:10]
    return next((t.strip()[:98] for t in text.splitlines() if t.strip()),'')


def inspect_project(folder,output):
    if not folder.is_absolute() or folder.resolve()!=folder or output.parent.parent!=folder:
        raise ValueError('unconfirmed project folder')
    if not folder.is_dir() or output.parent.is_symlink() or os.path.lexists(output):
        raise ValueError('not an unused delivery path')
    if output.parent.exists() and not output.parent.is_dir():raise ValueError('not a folder')
    files=[]
    for base,dnames,fnames in os.walk(folder,followlinks=False):
        root=Path(base)
        depth=len(root.relative_to(folder).parts)
        dnames[:]=sorted(n for n in dnames if depth<5 and not n.startswith('.') and
                         n.lower() not in EXCLUDE and not (root/n).is_symlink())[:55]
        for n in sorted(fnames):
            p=root/n
            if (n.startswith('.') or p.suffix.lower()[1:] not in EXTENSIONS or p.is_symlink() or
                    not p.is_file() or len(n)>175 or any(ord(a)<32 for a in n)):continue
            if re.search(r'(?:^|[_-])(?:tokens?|keys?|credentials?|grader|verifier|secrets?|passwords?|reference_answer)(?:[_\-.]|$)',n,re.I):continue
            rel=p.relative_to(folder).as_posix()
            if len(rel)>220:continue
            size=p.stat().st_size
            files.append((rel,size))
            if len(files)>=260:break
        if len(files)>=260:break
    order={'.csv':0,'.tsv':1,'.xlsx':2,'.json':3,'.dxf':4,'.pdf':5,'.md':6}
    files.sort(key=lambda t:(order.get(Path(t[0]).suffix.lower(),7),len(t[0]),t[0]))
    seen=[]
    left=15000
    for i,(name,size) in enumerate(files):
        if left<300:break
        row=[name,size]
        if i<70 and left>2200:
            try:extra=describe(folder/name)
            except Exception:extra=''
            if extra:row.append(extra)
        left-=len(json.dumps(row,ensure_ascii=True))
        seen.append(row)
    empty=not output.parent.exists() or next(output.parent.iterdir(),None) is None
    inventory=dict(records=seen,truncated=len(seen)!=len(files),total_observed=len(files),empty_delivery=empty)
    # Keep these separately from the evidence sent to the reader. A program
    # cannot designate its own workbook as the original after the fact.
    forms={}
    remaining=7_000_000
    for row in seen:
        rel,size=row[:2]
        if (not rel.lower().endswith('.xlsx') or not 1<=size<=min(1_500_000,remaining)
                or not re.search(r'(?:^|[_./ -])(?:templates?|blanks?)(?:[_./ -]|$)',rel,re.I)
                or re.search(r'(?:^|[_./ -])(?:obsolete|void|superseded|retired)(?:[_./ -]|$)',rel,re.I)):
            continue
        p=folder/rel
        if p.resolve()!=p or not p.is_file():continue
        try:
            with p.open('rb') as f:raw=f.read(size+1)
        except OSError:continue
        if len(raw)!=size:continue
        forms[rel]=hashlib.sha256(raw).hexdigest()
        remaining-=size
        if len(forms)>=18:break
    if forms:inventory['form_digests']=forms
    return inventory


if __name__=='__main__':
    dest=Path(sys.argv[1])
    print(json.dumps(inspect_project(dest.parent.parent,dest),ensure_ascii=True))
