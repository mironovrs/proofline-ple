"""Check internal claims in the released cable package with Python's standard library.

Run from any folder with 'python path/to/paper/receipt.py'. Uses only the published
files beside this study. No grading code, task download, agent import or network.
The readers below are deliberately limited to this export and are not general
DXF or Excel parsers. Use only with a trusted checkout. All probes stay in memory.
"""
from collections import Counter, defaultdict
import argparse
from decimal import Decimal
import csv
import hashlib
import io
import itertools
import json
import math
from pathlib import Path
import re
from xml.etree import ElementTree as XML
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
JOB=ROOT/'artifacts'/'lv-cable-sizing'


def workbook(raw):
    """Read the three value types used in our own spreadsheets. No formulas."""
    with ZipFile(io.BytesIO(raw)) as z:
        sheets=XML.fromstring(z.read('xl/workbook.xml')).findall('.//{*}sheet')
        targets={r.get('Id'):r.get('Target') for r in XML.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
        out={}
        for sheet in sheets:
            name=sheet.get('name')
            link,=[v for a,v in sheet.attrib.items() if a.endswith('}id')]
            src=targets[link]
            path=src[1:] if src.startswith('/') else 'xl/'+src
            doc=XML.fromstring(z.read(path))
            assert not doc.findall('.//{*}f')
            rows=[]
            for row in doc.findall('.//{*}row'):
                cells={}
                for c in row.findall('{*}c'):
                    column=re.fullmatch(r'([A-Z]+)\d+',c.get('r')).group(1)
                    assert column not in cells
                    if c.get('t')=='inlineStr':
                        val=''.join(v.text or '' for v in c.findall('.//{*}t'))
                    else:
                        assert c.get('t','n') in ('n','b')
                        val=c.findtext('{*}v')
                    cells[column]=val
                rows.append(cells)
            head=rows[0]
            assert len(set(head.values()))==len(head)
            out[name]=[{key:r.get(col) for col,key in head.items()} for r in rows[1:]]
        return out


def text_positions(raw):
    """Keep the original order of TEXT entities and their insertion points."""
    lines=raw.decode('utf-8-sig').splitlines()
    assert len(lines)%2==0
    positions=[]
    active=False
    item=None
    for code,value in zip(lines[::2],lines[1::2]):
        code=int(code)
        if code==0:
            if item is not None:
                x,y=map(float,(item[10],item[20]))
                positions.append((x,y,item[1]))
            item={} if active and value=='TEXT' else None
            if value=='ENDSEC':active=False
        elif code==2 and value=='ENTITIES':active=True
        elif item is not None and code in (1,10,20):
            assert code not in item
            item[code]=value
    return positions


def drawing(items):
    rows=defaultdict(dict)
    for x,y,value in items:
        assert x not in rows[y]
        rows[y][x]=value
    header,=[y for y,r in rows.items() if {'ID','Phase','A/set','%cum'}<=set(r.values())]
    coords={label:x for x,label in rows[header].items()}
    assert len(coords)==len(rows[header])
    fields=('ID','Phase','Sets','A/set','%cum')
    points={}
    keys={}
    for y,row in rows.items():
        if y>=header or not all(coords[k] in row for k in fields):continue
        ident,phase,count,rating,drop=[row[coords[k]] for k in fields]
        assert ident not in points
        points[ident]=(phase,int(count),float(rating),float(drop))
        keys[ident]=(coords['Phase'],y)
    return points,keys


def voltage(rows):
    """Compute real part of phasor voltage loss and accumulate percentage points."""
    end={v['to']:k for k,v in rows.items()}
    roots={v['from'] for v in rows.values()}-set(end)
    assert len(end)==len(rows) and len(roots)==1
    pct={}
    errors=[]
    for key,v in rows.items():
        f=lambda k:float(v[k])
        pf=f('power_factor')
        assert 0<pf<=1 and int(v['phases']) in (1,3)
        phasor=complex(pf,-math.sqrt((1-pf)*(1+pf)))*f('vd_load_a')/int(v['sets'])
        impedance=complex(f('r_ohm_per_kft'),f('x_ohm_per_kft'))*f('length_ft')/1000
        scale=2 if int(v['phases'])==1 else math.sqrt(3)
        drop=scale*(impedance*phasor).real
        errors.append(abs(drop-f('drop_v')))
        pct[key]=100*drop/f('system_voltage_v')
        assert abs(pct[key]-f('vd_pct'))<1.e-6
    residual=[]
    for key,v in rows.items():
        path=[key]
        while rows[path[-1]]['from'] not in roots:
            next_key=end[rows[path[-1]]['from']]
            assert next_key not in path
            path.append(next_key)
        residual.append(abs(math.fsum(pct[k] for k in path)-float(v['cumulative_vd_pct'])))
    assert max(errors)<1.e-6 and max(residual)<1.e-6
    return max(errors),max(residual)


def reconcile(book,note,rows):
    data={r['parameter']:r['value'] for r in book['front_sheet']}
    assert len(data)==len(book['front_sheet'])
    ledger=book['cost_ledger']
    total=ledger[-1]
    assert total['line']=='Total'
    D=lambda a:Decimal(str(a))
    for k in ('material_usd','labor_usd','amount_usd'):
        assert abs(sum(D(r[k]) for r in ledger[:-1])-D(total[k]))<=D('0.00001')
    for r in ledger:
        assert abs(D(r['material_usd'])+D(r['labor_usd'])-D(r['amount_usd']))<=D('0.00001')
    for v in (data['total_usd'],note['cost']['total_usd']):
        assert abs(D(v)-D(total['amount_usd']))<=D('0.00001')
    duties=book['duct_assignment']
    compare=[(k,i,s) for k,r in rows.items() for i,s in enumerate(r['duct_ids'].split(),1)]
    assert sorted(compare)==sorted((r['circuit'],int(r['set']),r['duct']) for r in duties)
    assert sorted(compare)==sorted((k,i,s) for k,w in note['duct_assignment'].items()
                                   for i,s in enumerate(w,1))
    return len(duties),len(ledger)-1


def sequence(items,expected):
    """Replicate ONLY the phase-label check in cable_issue.replay, not the solver."""
    strings=[value for x,y,value in items]
    try:
        return all(strings[strings.index(k)+7]==size for k,size in expected.items())
    except (ValueError,IndexError):
        return False


def swaps(rows,items):
    """Move two label anchors in a parsed copy, preserving all strings and order."""
    labels,anchor=drawing(items)
    expected={k:v['size'] for k,v in rows.items()}
    observed={k:points[0] for k,points in labels.items()}
    assert expected==observed
    address={(x,y):i for i,(x,y,string) in enumerate(items)}
    assert len(address)==len(items)
    original=sequence(items,expected)
    assert original
    backwards=list(reversed(items))
    unchanged=drawing(backwards)[0]==labels
    reversed_sequence=sequence(backwards,expected)
    assert unchanged and not reversed_sequence
    trials=missed=detected=common=0
    for a,b in itertools.combinations(observed,2):
        if observed[a]==observed[b]:continue
        copy=items.copy()
        i,j=address[anchor[a]],address[anchor[b]]
        copy[i]=(*anchor[b],items[i][2])
        copy[j]=(*anchor[a],items[j][2])
        assert [x[2] for x in copy]==[x[2] for x in items]
        changed=drawing(copy)[0]
        altered={k:v[0] for k,v in changed.items()}
        assert set(altered)==set(expected) and Counter(altered.values())==Counter(expected.values())
        trials+=1
        missed+=int(sequence(copy,expected))
        detected+=int({k for k in expected if expected[k]!=altered[k]}=={a,b})
        revised=expected.copy()
        revised[b],revised[a]=expected[a],expected[b]
        common+=int(revised==altered)
    assert trials==missed==detected==common
    return [('issued',1,int(not original),int(expected!=observed)),
            ('reverse_text_list',1,int(not reversed_sequence),int(not unchanged)),
            ('swap_anchor_pair',trials,trials-missed,detected)]


def run():
    assert __debug__,'enable Python assertions'
    file,=(JOB/'files').rglob('*.zip')
    raw=file.read_bytes()
    receipt=(JOB/'final_message.md').read_text(encoding='utf-8')
    assert file.name in receipt
    assert re.findall(r'\b[0-9a-f]{64}\b',receipt)==[hashlib.sha256(raw).hexdigest()]
    with ZipFile(io.BytesIO(raw)) as z:
        assert len(z.infolist())==len(set(z.namelist()))==5
        assert all('/' not in k for k in z.namelist())
        name,=[v for v in z.namelist() if v.endswith('.dxf')]
        texts=text_positions(z.read(name))
        labels,_=drawing(texts)
        schedule=list(csv.DictReader(io.StringIO(z.read('wire_schedule.csv').decode('utf-8-sig'))))
        rows={r['circuit']:r for r in schedule}
        assert len(rows)==len(schedule)==len(labels)==32 and set(rows)==set(labels)
        for k,r in rows.items():
            phase,sets,amps,loss=labels[k]
            assert phase==r['size'] and sets==int(r['sets'])
            assert abs(amps-float(r['corrected_ampacity_a']))<=.0000501
            assert abs(loss-float(r['cumulative_vd_pct']))<=.0000501
        basis=json.JSONDecoder().raw_decode(z.read('design_basis.md').decode().split('\n',1)[1])[0]
        book=workbook(z.read('calc_book.xlsx'))
        registry=workbook(z.read('constraint_register.xlsx'))['Register']
        assert len({r['req_id'] for r in registry})==len(registry)==146
    positions,terms=reconcile(book,basis,rows)
    dv,dp=voltage(rows)
    report=swaps(rows,texts)
    n=report[-1][1]
    print(f'Confirmed one file digest, five root files, {len(rows)} circuit keys, {len(registry)} requirement IDs.')
    print(f'{positions} position assignments agree in three places. {terms} ledger lines sum to the reported total.')
    print(f'Maximum voltage residual {dv:.3g} V. Maximum path residual {dp:.3g} percentage points.')
    print(f'Swaps of unlike phase sizes in parsed drawing rows: {n} of {math.comb(len(rows),2)} pairs.')
    print(f'Text sequence detects 0. Row coordinates identify both wrong IDs in {n} cases.')
    print('Reversing the entity list is harmless to the coordinate check but breaks the sequence check.')
    print('Changing the schedule to agree with the displaced labels defeats the coordinate comparison.')
    print('Internal agreement cannot validate the original assumptions or approve an installation.')
    return report


if __name__=='__main__':
    if not __debug__:raise SystemExit('Run with assertions enabled.')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,help='optional fresh CSV outside the submission')
    args=parser.parse_args()
    summary=run()
    if args.out:
        dst=args.out.resolve()
        if dst.is_relative_to((ROOT/'artifacts').resolve()):
            raise SystemExit('Choose a location outside the export.')
        with dst.open('x',encoding='utf-8',newline='') as f:
            w=csv.writer(f,lineterminator='\n')
            w.writerow(('test','examples','sequence_reject','coordinate_reject'))
            w.writerows(summary)
