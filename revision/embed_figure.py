"""Refresh or verify the observations in the self-contained Figure J reader."""
import argparse
import csv
import json
from pathlib import Path


START = '<script type="application/json" id="observations">'
END = '</script>'


def payload(directory):
    with (directory/'strips.csv').open(encoding='utf-8-sig', newline='') as fp:
        rows = list(csv.DictReader(fp))
    by = {(r['group'], int(r['case'])):r for r in rows}
    if len(by) != 600 or len(rows) != len(by):
        raise ValueError('incomplete strip table')
    result = []
    for name,n in (('lower',360),('upper',240)):
        for i in range(n):
            r = by[name,i]
            result.append([[float(r[key + '_' + letter]) for letter in 'ABCDEFG']
                           for key in ('x','u1','u2','u3','u4')])
    return json.dumps(result, separators=(',',':'), allow_nan=False)


def embed(folder,template):
    if template.count(START)!=1:
        raise ValueError('missing or duplicate measurement section')
    before, tail = template.split(START)
    _, after = tail.split(END, 1)
    return before+START+payload(folder)+END+after


if __name__ == '__main__':
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tables', type=Path, default=here/'tables')
    parser.add_argument('--template', type=Path, default=here/'explore.html')
    parser.add_argument('--out', type=Path)
    opt = parser.parse_args()
    base = opt.template.read_text(encoding='utf-8')
    code = embed(opt.tables,base)
    if opt.out:
        opt.out.write_text(code, encoding='utf-8', newline='\n')
    elif code != base:
        raise ValueError('embedded data differ from the measurements')
    print('600 models, 7 points and 4 cases per model')
