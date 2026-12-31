"""Read the submitted DXF files and count text anchors outside a modeled view.

Only the original, top-down coordinate frame in these drawings is supported.
CAD clients can reset the view. Text bounds depend on fonts. This test checks
points, not glyphs, collisions or actual screen captures. It writes no drawings.
"""
import argparse
import csv
from pathlib import Path
import math
import io
import zipfile

import ezdxf
from ezdxf.math import Vec2, Vec3


def audit(payload):
    doc=ezdxf.read(io.StringIO(payload.decode('utf-8-sig')))
    report=doc.audit()
    assert not report.errors and not report.fixes
    vp,=doc.viewports.get('*Active')
    d=vp.dxf
    assert Vec3(d.direction).isclose((0,0,1)) and Vec3(d.target).isclose((0,0,0))
    assert d.view_twist==0 and d.height>0 and d.aspect_ratio>0
    y=d.height/2.
    origin=Vec2(d.center)
    labels=list(doc.modelspace().query('TEXT MTEXT'))
    anchors=[]
    for label in labels:
        assert label.dxf.text.strip()
        if label.dxftype()=='TEXT':
            assert Vec3(label.dxf.extrusion).isclose((0,0,1))
            _,point,second=label.get_placement()
            assert second is None
        else:
            point=label.dxf.insert
        anchors.append(Vec2(point)-origin)
    assert anchors and all(math.isfinite(a.x+a.y) for a in anchors)
    def outside(aspect):
        return sum(abs(pt.x)>y*aspect or abs(pt.y)>y for pt in anchors)
    return dict(entities=len(doc.modelspace()),labels=len(anchors),aspect=round(d.aspect_ratio,5),
                outside_saved=outside(d.aspect_ratio),outside_4_3=outside(4/3),outside_16_10=outside(16/10),
                outside_16_9=outside(16/9),outside_2_1=outside(2.),
                max_x_ratio=round(max(abs(v.x) for v in anchors)/y,6),
                max_y_ratio=round(max(abs(v.y) for v in anchors)/y,6))


def read(root):
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        index=0
        for archive in sorted((folder/'files').rglob('*.zip')):
            if archive.is_symlink() or any(piece.startswith('.') for piece in archive.relative_to(folder).parts):
                continue
            with zipfile.ZipFile(archive) as z:
                if sum(i.file_size for i in z.infolist())>150*1024**2:raise ValueError('oversize package')
                for name in sorted(k for k in z.namelist() if k.lower().endswith('.dxf')):
                    index+=1
                    yield dict(task=folder.name,drawing=index,**audit(z.read(name)))


if __name__=='__main__':
    app=argparse.ArgumentParser(description=__doc__)
    app.add_argument('artifacts',type=Path)
    app.add_argument('--out',type=Path,required=True)
    opt=app.parse_args()
    rows=list(read(opt.artifacts))
    assert rows
    with opt.out.open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows),'drawings inspected')
