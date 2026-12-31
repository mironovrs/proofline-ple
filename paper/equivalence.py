"""Compare cable packages from your own local runs without printing their contents.

Read one source of reference and any number of other artifacts directories.
Output row numbers follow the argument order. Use only your own trusted files.
"""
from pathlib import Path
import argparse
import csv
import difflib
import io
import sys
import zipfile
from xml.etree import ElementTree as XML


def unpack(data,prefix=''):
    with zipfile.ZipFile(data) as z:
        names=z.namelist()
        if len(set(names))!=len(names) or sum(x.file_size for x in z.infolist())>96*1024**2:
            raise ValueError('invalid study package')
        return {k:z.read(k) for k in names if k.startswith(prefix)}


def read(directory):
    archive,=(directory/'lv-cable-sizing'/'files').rglob('*.zip')
    return unpack(archive)


def xml(b,prefix):
    return unpack(io.BytesIO(b),prefix)


def entities(raw):
    lines=raw.splitlines()
    start=lines.index(b'ENTITIES')
    return lines[start:lines.index(b'ENDSEC',start)]


def changed(a,b):
    matcher=difflib.SequenceMatcher(None,a.splitlines(),b.splitlines(),autojunk=False)
    return sum(max(j-i,l-k) for op,i,j,k,l in matcher.get_opcodes() if op!='equal')


def compare(a,b):
    if a.keys()!=b.keys():raise ValueError('package member set changed')
    book='calc_book.xlsx'
    mask='xl/worksheets/'
    left=xml(a[book],mask)
    right=xml(b[book],mask)
    if not left or not right:raise ValueError('empty calculation book')
    dwg='E-621_wire_schedule.dxf'
    doc='design_basis.md'
    schedule='wire_schedule.csv'
    sheet=xml(b['constraint_register.xlsx'],mask)[mask+'sheet1.xml']
    if b'<!DOCTYPE' in sheet:raise ValueError('unexpected document type definition')
    rows=XML.fromstring(sheet).findall('.//{*}row')
    return dict(requirements=len(rows)-1,same_schedule=int(a[schedule]==b[schedule]),
                same_worksheets=int(left==right),sheets=len(right),
                same_workbook_content=int(xml(a[book],'xl/')==xml(b[book],'xl/')),
                same_drawing_entities=int(entities(a[dwg])==entities(b[dwg])),
                same_note=int(a[doc]==b[doc]),
                basis_lines_changed=changed(a[doc],b[doc]))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference',type=Path)
    parser.add_argument('studies',nargs='+',type=Path)
    args=parser.parse_args()
    base=read(args.reference)
    writer=csv.DictWriter(sys.stdout,fieldnames=['index',*compare(base,base)],lineterminator='\n')
    writer.writeheader()
    for i,run in enumerate(args.studies,1):writer.writerow(dict(index=i,**compare(base,read(run))))
