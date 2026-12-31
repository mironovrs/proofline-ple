"""Does a cable route keep its length when an identical arc is split in CAD?

The default experiment builds its own tiny in-memory records. With --inputs
only, separately inspect the polyline features used on an authorized local job.
Nothing is graded. Only aggregate counts and synthetic dimensions leave memory.
"""
import argparse
import csv
import io
import math
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import ezdxf
import cables
from recordset import dxf, LocalRecords


R=10.0


def geometry(parts,turn):
    """Produce a diameter or an exact upper/lower half-circle with the same ends."""
    doc=ezdxf.new('R2010',units=ezdxf.units.FT)
    points=[]
    for i in range(parts+1):
        a=math.pi*i/parts
        if turn:
            x,y=R*math.cos(a),turn*R*math.sin(a)
        else:
            x,y=R*(1-2*i/parts),0
        bulge=turn*math.tan(math.pi/(4*parts)) if i<parts else 0
        points.append((x,y,bulge))
    doc.modelspace().add_lwpolyline(points,format='xyb',dxfattribs={'layer':'E-RTE-Demo'})
    text=io.StringIO()
    doc.write(text)
    return text.getvalue().encode('utf-8')


class Records:
    """One fictional feeder. Only the DXF stored in memory varies."""
    def __init__(self,body):
        self.body=body

    def raw(self,key):
        assert key=='Drawing'
        return self.body

    def text(self,key):
        return "Demo RISE 0'"

    def book(self,key):
        if key=='connected_load':
            return {'Connected loads':[[],['Demo','Example','Start','End','Feeder',400,3,100,60,
                                         0.95,'inside','Drawing','no']]}
        if key=='equipment_schedule':
            return {'Equipment':[[],['Start','Source',100,0,75,'S',1],['End','Panel',100,0,75,'S',1]]}
        if key=='motor_schedule':return {'Motors and packaged equipment':[[]]}
        raise ValueError(key)


def model(body):
    p=SimpleNamespace(catalog={('CU','S'):SimpleNamespace(area=1)},max_sets=1,allow=0,
                      banks=[],plenum=25,origin='Start')
    # Replace the specification data only. Execute the entry's route reader unchanged.
    with patch.object(cables,'parameters',return_value=p):
        line=cables.read(Records(body)).lines['Demo']
    return line.plan,line.length


def expanded(path):
    """Independent check using ezdxf's LINE and ARC primitives."""
    total=[]
    for entity in path.virtual_entities():
        if entity.dxftype()=='LINE':
            total.append(math.dist(entity.dxf.start,entity.dxf.end))
        elif entity.dxftype()=='ARC':
            a=(entity.dxf.end_angle-entity.dxf.start_angle)%360
            total.append(entity.dxf.radius*math.radians(a))
        else:
            raise ValueError(entity.dxftype())
    return math.fsum(total)


def examples():
    for turn in (0,1,-1):
        truth=math.pi*R if turn else 2*R
        for n in (1,2,4,8,16,32,64,128):
            payload=geometry(n,turn)
            ref=expanded(dxf(payload).modelspace().query('LWPOLYLINE')[0])
            assert abs(ref-truth)<1e-9
            estimate,rounded=model(payload)
            chord=2*R*n*math.sin(math.pi/(2*n)) if turn else 2*R
            assert abs(estimate-chord)<1e-9
            yield dict(turn=turn,segments=n,length_ft=f'{truth:.9f}',expanded_ft=f'{ref:.9f}',
                       read_ft=f'{estimate:.9f}',short_pct=f'{100*(truth-estimate)/truth:.7f}',
                       required_ft=math.ceil(truth),reported_ft=rounded)


def survey(folder):
    source=LocalRecords.from_disk(folder)
    p=cables.read(source)
    need={(c.sheet,c.id):c.plan for c in p.lines.values()}
    measured={key:[] for key in need}
    counts=dict(circuits=len(need),polylines=0,with_arcs=0,closed=0,comparable=0)
    for sheet in sorted({s for s,k in need}):
        plan=dxf(source.raw(sheet))
        for poly in plan.modelspace().query('LWPOLYLINE'):
            layer=poly.dxf.layer
            if not layer.startswith('E-RTE-'):continue
            key=(sheet,layer[6:])
            if key not in need:continue
            counts['polylines']+=1
            counts['with_arcs']+=int(poly.has_arc)
            counts['closed']+=int(poly.closed)
            measured[key].append(expanded(poly))
    for key,v in need.items():
        assert measured[key]
        counts['comparable']+=int(math.isclose(v,math.fsum(measured[key]),rel_tol=1.e-10,abs_tol=1.e-9))
    return counts


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--inputs',type=Path,help='optional authorized cable inputs')
    args=ap.parse_args()
    rows=list(examples())
    with args.out.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    print(len(rows),'tests',sum(r['reported_ft']!=r['required_ft'] for r in rows),'integer discrepancies')
    if args.inputs:print(survey(args.inputs))
