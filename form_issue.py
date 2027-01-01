"""Literal tables in a previously fingerprinted, simple blank XLSX.

A packet supplies inert bytes. Never resolve a supplied path in the harness.
The table plan is keyed by exact headings. Rebuild only selected worksheet
parts. Keep all other part contents identical and read back with a second
reader. Formulas, external links, objects and hidden data are out of scope.
"""
import base64
import hashlib
import io
import math
import posixpath
import re
from xml.etree import ElementTree as ET
import zipfile

from task_writer import read_xlsx,_address


MAIN='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
PART=re.compile(r'(?:\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:app|core)\.xml|'
                r'xl/(?:workbook\.xml|_rels/workbook\.xml\.rels|styles\.xml|sharedStrings\.xml|'
                r'worksheets/sheet[0-9]+\.xml|theme/theme[0-9]+\.xml))')
ADDRESS=re.compile(r'([A-Z]{1,3})([1-9]\d{0,5})')
BAD_TEXT=re.compile(r'[\x00-\x08\x0b-\x1f]|_x[0-9a-f]{4}_|[\ud800-\udfff\ufffe\uffff]',re.I)


def open_parts(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if (len(z.filelist)>40 or sum(p.file_size for p in z.filelist)>14_000_000 or
                len(set(z.namelist()))!=len(z.filelist) or
                any(not PART.fullmatch(p.filename) or p.flag_bits&1 for p in z.filelist)):
            raise ValueError('only simple .xlsx template parts supported')
        docs={n:z.read(n) for n in z.namelist()}
    parsed={}
    for name,data in docs.items():
        if b'<!' in data or b'\x00' in data or b'<?' in data.removeprefix(b'<?xml'):
            raise ValueError('unsupported template markup')
        root=ET.fromstring(data)
        if name.endswith('.rels'):
            for rel in root:
                target=rel.get('Target','')
                if (rel.get('TargetMode','Internal')!='Internal' or ':' in target or '\\' in target
                    or target.startswith('//') or not target or '..' in target.split('/')):
                    raise ValueError('nonlocal workbook link')
        if name=='[Content_Types].xml' and any(re.search('vba|macro|oleObject|activex',q.get('ContentType',''),re.I)
                                               for q in root):raise ValueError('active content')
        if name.startswith('xl/worksheets/'):
            forbidden={'f','formula','formula1','formula2','hyperlinks','sheetProtection',
                       'oleObjects','controls','extLst','tableParts','drawing','legacyDrawing'}
            for node in root.iter():
                if not node.tag.startswith(MAIN) or node.tag[len(MAIN):] in forbidden:
                    raise ValueError('template requires a richer editor')
                if node.get('hidden') in ('true','1') or node.get('zeroHeight') in ('true','1'):
                    raise ValueError('hidden template rows or columns')
                if node.get('t')=='e':raise ValueError('template error cell')
                if any(k.endswith('}Ignorable') for k in node.attrib):
                    raise ValueError('worksheet extensions')
        parsed[name]=root
    book=parsed['xl/workbook.xml']
    # Writers may include an empty workbookProtection element by default.
    # Reject any configured protection, including a stored password verifier.
    if any(v.attrib or len(v) or (v.text or '').strip() for v in book.findall(MAIN+'workbookProtection')):
        raise ValueError('workbook protection')
    # A legacy filter with a fixed range would hide new rows from filtering.
    if book.findall('.//'+MAIN+'definedName'):raise ValueError('fixed ranges')
    links={}
    for link in parsed['xl/_rels/workbook.xml.rels']:
        if link.get('Id') in links:raise ValueError('duplicate relationship')
        links[link.get('Id')]=posixpath.normpath(posixpath.join('xl',link.get('Target'))).lstrip('/')
    names={}
    for node in book.findall('.//'+MAIN+'sheet'):
        title=node.get('name')
        target=links.get(next((v for k,v in node.attrib.items() if k.endswith('}id')),None),'')
        if (not title or node.get('state','visible')!='visible' or title.casefold() in
                {s.casefold() for s in names} or not target.startswith('xl/worksheets/') or
                target not in parsed or target in names.values()):raise ValueError('ambiguous or hidden sheet')
        names[title]=target
    if not names or set(names.values())!={q for q in parsed if q.startswith('xl/worksheets/')}:
        raise ValueError('unexpected worksheet part')
    return docs,parsed,names


def same(x,y):
    if x is None or x=='':return y is None or y==''
    if type(x)==bool or type(y)==bool:return type(x)==type(y) and x==y
    if type(x) in (float,int):return type(y) in (float,int) and x==y
    return type(x)==type(y) and x==y


def shape(table,header,data):
    if type(header)!=int or not 1<=header<=min(150,len(table)):raise ValueError('header row')
    labels=list(table[header-1])
    while labels and labels[-1] in (None,''):labels.pop()
    if (not 1<=len(labels)<=180 or not all(type(k)==str and k.strip() for k in labels)
            or len(set(labels))!=len(labels)):raise ValueError('require distinct literal headings')
    if not isinstance(data,list) or not data or len(data)>20000 or len(labels)*len(data)>90000:
        raise ValueError('empty or large form table')
    plan=[]
    changes={}
    for i,rec in enumerate(data,header+1):
        earlier=table[i-1] if i<=len(table) else []
        if not isinstance(rec,dict) or set(rec)!=set(labels):raise ValueError('full heading set required')
        row=tuple(rec[k] for k in labels)
        if all(v in ('',None) for v in row):raise ValueError('empty table entry')
        for j,v in enumerate(row,1):
            if (type(v) not in (int,float,str,bool,type(None))
                or (type(v)==int and abs(v)>999999999999999)
                or (type(v)==float and (not math.isfinite(v) or abs(v)>1.e300))
                or (type(v)==str and (len(v)>20000 or BAD_TEXT.search(v)))):
                raise ValueError('use simple, finite literals')
            old=earlier[j-1] if len(earlier)>=j else None
            if same(old,v):continue
            if old not in (None,''):raise ValueError(f'populated cell at row {i}, column {j}')
            changes[i,j]=v
        plan.append(row)
    for i,row in enumerate(table[header:]):
        if any(v not in ('',None) for v in row[len(labels) if i<len(data) else 0:]):
            raise ValueError('unaccounted body cells or footer')
    if not changes:raise ValueError('no new calculated entries')
    return labels,plan,changes


def letters(j):
    text=''
    while j:
        j,s=divmod(j-1,26)
        text=chr(65+s)+text
    return text


def put_cell(cell,value):
    if any(v.tag not in (MAIN+'v',MAIN+'is') for v in cell):raise ValueError('unusual cell')
    for v in list(cell):cell.remove(v)
    if type(value)==str:
        cell.set('t','inlineStr')
        text=ET.SubElement(ET.SubElement(cell,MAIN+'is'),MAIN+'t')
        text.set('{http://www.w3.org/XML/1998/namespace}space','preserve')
        text.text=value
    else:
        cell.set('t','b' if type(value)==bool else 'n')
        ET.SubElement(cell,MAIN+'v').text=str(int(value) if type(value)==bool else value)


def overlay(root,header,labels,values,changes):
    for merge in root.iter(MAIN+'mergeCell'):
        if max(_address(cell)[0] for cell in merge.get('ref','').split(':'))>=header:
            raise ValueError('merged table cells')
    if root.find(MAIN+'autoFilter') is not None:raise ValueError('fixed filter region')
    body=root.find(MAIN+'sheetData')
    if body is None:raise ValueError('no rows')
    rows={}
    cells={}
    max_r=header+len(values)
    max_c=len(labels)
    for row in body:
        i=int(row.get('r','0'))
        if not 1<=i<=30000 or i in rows:raise ValueError('ambiguous row address')
        rows[i]=row
        max_r=max(max_r,i)
        for c in row:
            a=c.get('r','')
            if not ADDRESS.fullmatch(a) or c.tag!=MAIN+'c':raise ValueError('unusual cell reference')
            r,j=_address(a)
            if r!=i or not 1<=j<=300 or (i,j) in cells:raise ValueError('inconsistent cell addresses')
            cells[i,j]=c
            max_c=max(max_c,j)
    if max_r*max_c>350000:raise ValueError('sparse book too large')
    for (i,j),v in changes.items():
        cell=cells.get((i,j))
        if cell is None:
            row=rows.get(i)
            if row is None:
                row=rows[i]=ET.Element(MAIN+'row',{'r':str(i)})
            row.attrib.pop('spans',None)
            cell=ET.SubElement(row,MAIN+'c',{'r':letters(j)+str(i)})
            exemplar=cells.get((header+1,j))
            if exemplar is not None and exemplar.get('s') is not None:cell.set('s',exemplar.get('s'))
        elif any(t.text for t in cell.iter() if t.tag in (MAIN+'v',MAIN+'t')):
            raise ValueError('unresolved original value')
        put_cell(cell,v)
    for row in rows.values():row[:]=sorted(row,key=lambda c:_address(c.get('r'))[1])
    body[:]=[rows[i] for i in sorted(rows)]
    dim=root.find(MAIN+'dimension')
    if dim is not None:dim.set('ref',f'A1:{letters(max_c)}{max_r}')
    return ET.tostring(root,encoding='utf-8',xml_declaration=True)


def check_saved(output,expected,old,untouched):
    import openpyxl
    with zipfile.ZipFile(io.BytesIO(output)) as z:
        if set(z.namelist())!=set(old) or any(z.read(k)!=old[k] for k in untouched):
            raise ValueError('unexpected package change')
    wb=openpyxl.load_workbook(io.BytesIO(output),read_only=True,data_only=False,keep_links=False)
    try:
        for name,(header,labels,planned) in expected.items():
            ws=wb[name]
            obs=ws.iter_rows(min_row=header,max_row=header+len(planned),max_col=len(labels),values_only=True)
            for i,(wanted,found) in enumerate(zip([labels,*planned],obs,strict=True),header):
                if not all(same(v,w) for v,w in zip(wanted,found,strict=True)):
                    raise ValueError(f'issued cells differ at row {i}')
    finally:wb.close()


def issue_form(obj,approved):
    if set(obj)!={'fill_template','header','sheets','original_base64'}:
        raise ValueError('unsupported template request')
    path=obj['fill_template']
    data=obj['original_base64']
    if (type(path)!=str or path not in approved or type(data)!=str or len(data)>2000000
            or not isinstance(obj['sheets'],dict) or not obj['sheets']):
        raise ValueError('choose a surveyed blank form and its data rows')
    raw=base64.b64decode(data,validate=True)
    if hashlib.sha256(raw).hexdigest()!=approved[path]:raise ValueError('template changed after survey')
    old,parsed,names=open_parts(raw)
    tables=read_xlsx(io.BytesIO(raw))
    changes={}
    expected={}
    for sheet,rows in obj['sheets'].items():
        if sheet not in names or sheet not in tables:raise ValueError('unknown template sheet')
        ref=names[sheet]
        h=obj['header']
        labels,values,cells=shape(tables[sheet],h,rows)
        expected[sheet]=h,labels,values
        changes[ref]=overlay(parsed[ref],h,labels,values,cells)
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for name,doc in old.items():
            f=zipfile.ZipInfo(name,date_time=(2000,1,1,0,0,0))
            z.writestr(f,changes.get(name,doc),compress_type=zipfile.ZIP_DEFLATED)
    out=stream.getvalue()
    if not 1<=len(out)<=6_000_000:raise ValueError('large issued form')
    check_saved(out,expected,old,set(old)-set(changes))
    return out
