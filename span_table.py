"""Bind an issued catalogue column by physical span, not by its index."""
import math
import re


def allowable(source,length):
    cols=None
    data={}
    for line in source.splitlines():
        if line.strip().lower().startswith('gage ') and "'" in line and '"' in line:
            cols=[int(a)+int(b)/12 for a,b in re.findall(r"(\d+)'\s*-\s*(\d+)\"",line)]
            if not cols or len(set(cols))!=len(cols):raise ValueError('ambiguous deck spans')
            if not any(math.isclose(x,length,abs_tol=1.e-7) for x in cols):
                raise ValueError('untabulated deck span')
            index=min(range(len(cols)),key=lambda i:abs(cols[i]-length))
            continue
        if cols and line.strip():
            fields=line.replace(',','').split()
            if not fields[0].isdigit():break
            if len(fields)!=1+len(cols):raise ValueError('ragged allowable table')
            g=int(fields[0])
            if g in data:raise ValueError('two ratings at the same gage')
            q=float(fields[index+1])
            if not 0<q<math.inf:raise ValueError('invalid allowable deck load')
            data[g]=q
    if not data:raise ValueError('span table missing')
    return data


def shear_tables(source,length):
    found={}
    for section,g,ft,inch in re.findall(r'(?im)^Table\s+(\d+-\d+)\s+Gage\s+(\d+),\s+(\d+) ft-(\d+) in span',source):
        if not math.isclose(int(ft)+int(inch)/12,length,abs_tol=1e-7):continue
        if int(g) in found:raise ValueError('duplicate deck table')
        found[int(g)]='Table '+section
    return found
