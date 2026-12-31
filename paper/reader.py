"""Local engineering reader audit. Requires authorized cable input records.

This experiment creates and discards test bytes in memory. It does not load,
modify, grade, or create competition artifacts. Only counts are written.
"""
import argparse
import csv
import io
from pathlib import Path
import zipfile

from openpyxl import load_workbook
import cables
import cable_issue as design
from recordset import LocalRecords, sheets
from issue import table, bundle, records
import recordguard

CSV='wire_schedule.csv'
BOOK='constraint_register.xlsx'


def keys(pairs):
    out={}
    for k,row in pairs:
        if k is None or k in out:raise ValueError('missing or duplicate primary key')
        out[k]=row
    return out


def capture(files):
    schedule=records(files[CSV].decode('utf-8-sig'))
    registry=sheets(files[BOOK])['Register']
    return (keys((r['circuit'],r) for r in schedule),
            keys((row[0],row) for row in registry[1:]))


def book_change(data,action,i):
    b=load_workbook(io.BytesIO(data))
    ws=b['Register']
    if action=='remove':
        ws.delete_rows(i+2)
    elif action=='reverse':
        body=list(ws.values)[1:]
        for j,row in enumerate(reversed(body),2):
            for col,value in enumerate(row,1):
                ws.cell(j,col).value=value
    elif action!='roundtrip':
        raise ValueError('unknown edit')
    sink=io.BytesIO()
    b.save(sink)
    b.close()
    return sink.getvalue()


def cases(files):
    a=records(files[CSV].decode('utf-8-sig'))
    yield 'unchanged',0,files
    for i in range(len(a)):
        rotated=a[i+1:]+a[:i+1] if i<len(a)-1 else list(reversed(a))
        assert rotated!=a
        yield 'sort_rows',0,files|{CSV:table(rotated).encode('utf-8')}
        for mode,field,v in (
            ('ampacity','corrected_ampacity_a',float(a[i]['corrected_ampacity_a'])+1.0),
            ('installation','install_class',next(r['install_class'] for r in a
                                                if r['install_class']!=a[i]['install_class']))):
            changed=a.copy()
            changed[i]=dict(a[i],**{field:v})
            yield mode,1,files|{CSV:table(changed).encode('utf-8')}
    for action in ('roundtrip','reverse'):
        yield action,0,files|{BOOK:book_change(files[BOOK],action,0)}
    for i in range(len(sheets(files[BOOK])['Register'])-1):
        yield 'remove',1,files|{BOOK:book_change(files[BOOK],'remove',i)}


def run(folder):
    source=LocalRecords.from_disk(folder)
    p=cables.read(source)
    chosen=cables.solve(p)
    planned=recordguard.cable_reference(p,design.register(source,p,chosen))
    payload=design.issue(source,p,chosen)
    design.replay(payload,p)
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        clean={k:z.read(k) for k in z.namelist()}
    frozen=capture(clean)
    out={}
    for label,error,item in cases(clean):
        trial=bundle(item)
        with zipfile.ZipFile(io.BytesIO(trial)) as z:
            extracted={n:z.read(n) for n in z.namelist()}
        changed=capture(extracted)!=frozen
        assert changed==bool(error)
        try:
            design.replay(trial,p)
            rejected=False
        except ValueError:
            rejected=True
        try:
            recordguard.check_cables(planned,trial)
            caught=False
        except ValueError:
            caught=True
        row=out.setdefault(label,dict(test=label,defect=error,examples=0,existing_reader=0,
                                     keyed_copy_check=0,added_reader=0,combined_reader=0))
        row['examples']+=1
        row['existing_reader']+=int(rejected)
        row['keyed_copy_check']+=int(changed)
        row['added_reader']+=int(caught)
        row['combined_reader']+=int(rejected or caught)
    return list(out.values())


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('inputs',type=Path)
    ap.add_argument('counts',type=Path)
    args=ap.parse_args()
    rows=run(args.inputs)
    with args.counts.open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print(args.counts.read_text(encoding='utf-8'))
