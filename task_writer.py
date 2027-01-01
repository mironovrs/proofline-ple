"""Prelude for a solver program inside the isolated project, standard library only."""
import csv
import json
import math
import io
import re
import sys
import zipfile
import posixpath
from pathlib import Path
import xml.etree.ElementTree as ET

_packet={}
_sources={}


def excerpt(ref):
    """Recheck the file fingerprint before using a partial extract."""
    import hashlib
    item=_sources[ref]
    root=Path.cwd()
    for name,digest in [(item['file'],item['sha256']),*item.get('_issue_stamps',[])]:
        p=root/name
        if not p.is_relative_to(root) or p.resolve()!=p or not p.is_file() or p.stat().st_size>4_000_000:
            raise ValueError('extract path changed')
        if hashlib.sha256(p.read_bytes()).hexdigest()!=digest:
            raise ValueError('source changed after survey')
    if item.get('_check_issue'):
        raise ValueError('unresolved issue status. Inspect original records to resolve scope or revision')
    return item['text']


def emit(name,data):
    if not isinstance(name,str) or not name or name in _packet:raise ValueError('distinct member name required')
    _packet[name]=data


def fill_template(path,sheets,header=1):
    """Request a literal table overlay. Only surveyed blank forms qualify."""
    import base64
    loc=Path(path)
    if loc.is_absolute() or '..' in loc.parts or not loc.parts or loc.suffix.lower()!='.xlsx':
        raise ValueError('need relative .xlsx template path')
    file=Path.cwd()/loc
    if file.resolve()!=file or not file.is_file() or file.stat().st_size>1_500_000:
        raise ValueError('invalid template location or size')
    with file.open('rb') as stream:raw=stream.read(1_500_001)
    if len(raw)>1_500_000:raise ValueError('large template')
    return {'fill_template':loc.as_posix(),'header':header,'sheets':sheets,
            'original_base64':base64.b64encode(raw).decode('ascii')}


def read_csv(path):
    with open(path,encoding='utf-8-sig',newline='') as f:
        rows=csv.DictReader(f,delimiter='\t' if str(path).lower().endswith('.tsv') else ',',strict=True)
        heads=rows.fieldnames or []
        if not heads or len(set(heads))!=len(heads) or not all(k.strip() for k in heads):
            raise ValueError('check delimiter and header row. Use records for preambles or partial columns')
        result=[]
        for r in rows:
            if None in r or None in r.values():
                raise ValueError('uneven fields in CSV near line '+str(rows.line_num))
            result.append(r)
        return result


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def _xml(z,path):
    info=z.getinfo(path)
    if info.file_size>12500000:raise ValueError('workbook part too large')
    xml=z.read(info)
    if b'<!' in xml or b'\x00' in xml:raise ValueError('unexpected XML declaration')
    return ET.fromstring(xml)


def read_xlsx(path,*,_metadata=None):
    """Return sheet -> matrix. A formula without a cached value remains literal."""
    with zipfile.ZipFile(path) as z:
        if len(set(z.namelist()))!=len(z.filelist):raise ValueError('duplicate workbook part')
        if sum(x.file_size for x in z.infolist())>54000000:raise ValueError('large workbook')
        rels=_xml(z,'xl/_rels/workbook.xml.rels')
        links={e.get('Id'):e.get('Target') for e in rels if e.get('TargetMode')!='External'}
        sst=[]
        if 'xl/sharedStrings.xml' in z.namelist():
            sst=[''.join(t.text or '' for t in s.findall('.//{*}t')) for s in _xml(z,'xl/sharedStrings.xml')]
        output={}
        cells=0
        for sh in _xml(z,'xl/workbook.xml').findall('.//{*}sheet'):
            rel=next((v for k,v in sh.attrib.items() if k.endswith('}id')),None)
            if rel not in links:continue
            ref=posixpath.normpath(posixpath.join('xl',links[rel])).lstrip('/')
            if not ref.startswith('xl/worksheets/'):continue
            name=sh.get('name')
            if not name or name in output:raise ValueError('ambiguous worksheet')
            xml=_xml(z,ref)
            table=[]
            formulas=set()
            for row in xml.findall('.//{*}sheetData/{*}row'):
                i=int(row.get('r',len(table)+1))
                if not len(table)<i<=28000:raise ValueError('duplicate, unordered or out-of-range worksheet row')
                while len(table)<i:table.append([])
                target=table[i-1]
                occupied=set()
                for cell in row.findall('{*}c'):
                    col=len(target)+1
                    if cell.get('r'):
                        row_id,col=_address(cell.get('r'))
                        if row_id!=i:raise ValueError('conflicting row address')
                    if col in occupied or not 1<=col<=900:raise ValueError('repeated or out-of-range cell')
                    occupied.add(col)
                    cells+=max(0,col-len(target))
                    if cells>500000:raise ValueError('large book')
                    target.extend([None]*(col-len(target)))
                    kind=cell.get('t','n')
                    value=cell.findtext('{*}v')
                    formula=cell.find('{*}f')
                    if formula is not None:formulas.add((i,col))
                    if formula is not None and not value:value='='+(formula.text or '')
                    elif kind=='inlineStr':value=''.join(t.text or '' for t in cell.findall('.//{*}t'))
                    elif kind=='s':
                        if not value or not 0<=int(value)<len(sst):raise ValueError('unknown shared string')
                        value=sst[int(value)]
                    elif kind=='b':
                        if value not in ('0','1'):raise ValueError('invalid boolean')
                        value=value=='1'
                    elif value and kind=='n':value=int(value) if re.fullmatch(r'-?\d+',value) else float(value)
                    if type(value)==float and not math.isfinite(value):raise ValueError('nonfinite workbook number')
                    target[col-1]=value
            output[name]=table
            if _metadata is not None:
                _metadata[name]=(formulas,[v.get('ref') for v in xml.findall('.//{*}mergeCell')])
    return output


def _address(coord):
    match=re.fullmatch(r'([A-Za-z]{1,3})(\d{1,6})',coord)
    if not match:raise ValueError('invalid cell address')
    col=0
    for ch in match[1].upper():col=26*col+ord(ch)-64
    return int(match[2]),col


def _table(path,sheet=None,delimiter=None):
    ext=Path(path).suffix.lower()
    if ext=='.xlsx':
        metadata={}
        book=read_xlsx(path,_metadata=metadata)
        if sheet is None and len(book)==1:sheet=next(iter(book))
        if sheet not in book:raise ValueError('choose one exact sheet from '+repr(list(book)[:16]))
        return book[sheet],*metadata[sheet]
    if ext not in ('.csv','.tsv') or sheet is not None:raise ValueError('select a CSV, TSV or worksheet')
    if Path(path).stat().st_size>10000000:raise ValueError('large table. Read with csv.reader directly')
    sep=delimiter or ('\t' if ext=='.tsv' else ',')
    with open(path,encoding='utf-8-sig',newline='') as f:
        data=[]
        count=0
        for line in csv.reader(f,delimiter=sep,strict=True):
            count+=len(line)
            if count>800000 or len(data)>150000:raise ValueError('large table. Read with csv.reader directly')
            data.append(line)
    return data,set(),[]


def records(path,columns,sheet=None,header=None,*,delimiter=None,locations=False):
    """Project exact labels onto a matrix without assigning ambiguous units.

    The 1-based header can identify one row or consecutive rows. Merged
    groups are inherited only from explicit workbook merge instructions.
    No values are inferred by fill-down, arithmetic or delimiter guessing.
    """
    def label(value):return ' '.join(str(value).split()) if value is not None else ''
    if isinstance(columns,(list,tuple)):
        if len(columns)!=len(set(columns)):raise ValueError('repeated output field')
        columns={s:s for s in columns}
    if not isinstance(columns,dict) or not columns:raise ValueError('supply the expected fields')
    expected={}
    for name,choices in columns.items():
        if not isinstance(name,str) or not name.strip() or (locations and name=='_row'):
            raise ValueError('invalid field name')
        if isinstance(choices,str):choices=[choices]
        if not isinstance(choices,(tuple,list)) or not all(isinstance(s,str) and label(s) for s in choices):
            raise ValueError('list exact source headings')
        for s in choices:
            v=label(s)
            if v in expected:raise ValueError('overlapping aliases for '+v)
            expected[v]=name
    rows,formulas,spans=_table(path,sheet,delimiter)
    if header is None:probes=[(n,n) for n in range(1,min(32,len(rows))+1)]
    elif type(header)==int:probes=[(header,header)]
    elif isinstance(header,(tuple,list)) and len(header)==2:probes=[tuple(header)]
    else:raise ValueError('header must be a row number or a pair')
    matched=[]
    for a,b in probes:
        if type(a)!=int or type(b)!=int or not 1<=a<=b<=len(rows) or b-a>=4:
            raise ValueError('header outside table or spans over four rows')
        heads=[list(map(label,r)) for r in rows[a-1:b]]
        for ref in spans:
            (i,j),(u,v)=map(_address,ref.split(':'))
            if i>b or u<a:continue
            if not a<=i<=u<=b or not 1<=j<=v<=900:
                if header is not None:raise ValueError('header cuts merged region '+ref)
                heads=[]
                break
            if (i,j) in formulas:raise ValueError('formula in merged heading')
            if j>len(heads[i-a]):continue
            for line in heads[i-a:u-a+1]:
                line.extend(['']*(v-len(line)))
                for c in range(j-1,v):
                    if line[c] and line[c]!=heads[i-a][j-1]:raise ValueError('ambiguous merged header')
                    line[c]=heads[i-a][j-1]
        found={}
        for k in range(max(map(len,heads),default=0)):
            parts=[]
            for line in heads:
                if k<len(line) and line[k] and (not parts or parts[-1]!=line[k]):parts.append(line[k])
            field=expected.get(' / '.join(parts))
            if field is not None:found.setdefault(field,[]).append(k)
        if len(found)==len(columns):
            if any(len(v)!=1 for v in found.values()):raise ValueError('ambiguous columns at row '+str(a))
            matched.append((a,b,{key:found[key][0] for key in columns}))
    if len(matched)!=1:
        raise ValueError('need one matching header, found '+str(len(matched))+'. First rows '+repr(rows[:5])[:480])
    a,b,pick=matched[0]
    if any(n>=a and k-1 in pick.values() for n,k in formulas):
        raise ValueError('selected cells include formulas. Inspect original expressions and recalculate')
    result=[]
    for n,r in enumerate(rows[b:],b+1):
        if not any(map(label,r)):continue
        row={key:r[i] if i<len(r) else None for key,i in pick.items()}
        if all(label(value) in expected and expected[label(value)]==key for key,value in row.items()):
            raise ValueError('repeated header at row '+str(n))
        if locations:row['_row']=n
        result.append(row)
    return result


def index_unique(rows,*keys):
    """Reject missing or repeated identifiers before merging schedules."""
    if not keys:raise ValueError('name one or more joining keys')
    out={}
    for row in rows:
        parts=tuple(row[k] for k in keys)
        if any(v is None or isinstance(v,bool) or not str(v).strip() or
                  (isinstance(v,str) and v!=v.strip()) or
                  (isinstance(v,float) and not math.isfinite(v)) for v in parts):
            raise ValueError('bad or untrimmed joining field '+repr(parts))
        key=parts[0] if len(parts)==1 else parts
        if key in out:raise ValueError('duplicate key '+repr(key))
        out[key]=row
    return out


def _finish_packet():
    _packet_path=Path(sys.argv[1])
    if not _packet:raise ValueError('no members emitted')
    text=json.dumps(_packet,ensure_ascii=False,allow_nan=False)
    if len(text.encode())>7000000:raise ValueError('large output, use ordinary files')
    with _packet_path.open('x',encoding='utf-8') as f:f.write(text)
