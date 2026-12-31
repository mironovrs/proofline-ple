"""Compare the five takeoff exports, without printing any text or drawing data."""
from pathlib import Path
import argparse
import csv
import json
import zipfile


TASK='data-hall-device-takeoff'
SHEETS=('bom.csv','locations.csv','register.csv','takeoff.csv')
NAMES=('study_M','study_Q','draft_M','reader_M','release_M')


def files(folder):
    archive,=(folder/TASK/'files').rglob('*.zip')
    with zipfile.ZipFile(archive) as z:
        assert sorted(z.namelist())==sorted((*SHEETS,'basis.md'))
        assert sum(x.file_size for x in z.infolist())<16_000_000
        tables={name:z.read(name) for name in SHEETS}
        basis=z.read('basis.md')
    # Separate the heading added by estimate.narrative, trimming only line ends.
    main,marker,end=basis.partition(b'\n## Question for review\n')
    return tables,basis,main.rstrip(b'\r\n'),int(bool(marker and end.strip()))


def measure(runs):
    assert len(runs)==len(NAMES)
    first,doc,core,_=files(runs[0]/'artifacts')
    for key,p in zip(NAMES,runs):
        tables,basis,body,question=files(p/'artifacts')
        obs,=(t for t in json.loads((p/'results.json').read_text(encoding='utf-8'))['tasks'] if t['id']==TASK)
        assert obs['measured'] and obs['status']=='ok'
        yield dict(series=key,score=obs['score'],identical_tables=sum(first[k]==v for k,v in tables.items()),
                   same_main_text=int(core==body),optional_question=question,same_entire_note=int(doc==basis))


if __name__=='__main__':
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('runs',type=Path,nargs=5,help='Study M, study Q, draft, reader and release eval directories.')
    args.add_argument('--out',type=Path,required=True)
    opt=args.parse_args()
    rows=list(measure(opt.runs))
    with opt.out.open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
