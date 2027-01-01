"""Independent schedule and arc checks. Coordinates are in the drawing frame."""
import math
from collections import defaultdict


def segment_length(a,b,bulge):
    """Arc length from the signed tangent of a quarter of the included angle.

    The bulge belongs to the starting vertex. abs(b)>1 denotes a major arc.
    The product form below avoids squaring a large bulge or dividing a very
    small one into a separately rounded chord angle.
    """
    t=abs(float(bulge))
    c=math.dist(a,b)
    if not math.isfinite(c) or not math.isfinite(t):raise ValueError('nonfinite route')
    if not t:return c
    if not c:raise ValueError('ambiguous coincident arc endpoints')
    theta4=math.atan(t)
    value=c*(theta4/t+theta4*t)
    if not math.isfinite(value):raise ValueError('arc extent')
    return value


def rectangle(points):
    """Return a true axis-aligned rectangle after testing its boundary in order."""
    data=list(points)
    if len(data)!=4 or any(len(p)!=3 for p in data):
        raise ValueError('expected four plan vertices with bulges')
    if any(b!=0 or not math.isfinite(x) or not math.isfinite(y) for x,y,b in data):
        raise ValueError('curved or nonfinite rectangle edge')
    pts=[(x,y) for x,y,b in data]
    xs,ys=zip(*pts)
    if len(set(pts))!=4 or len(set(xs))!=2 or len(set(ys))!=2:
        raise ValueError('invalid rectangle corners')
    for (x,y),(u,v) in zip(pts,pts[1:]+pts[:1]):
        if x!=u and y!=v:raise ValueError('diagonal rectangle edge')
    return min(xs),min(ys),max(xs),max(ys)


def polyline_length(points,closed=False):
    """Measure an ordered sequence of x,y,bulge vertices in local plan units."""
    pts=list(points)
    if len(pts)<2 or any(len(p)!=3 for p in pts):raise ValueError('polyline needs xy and bulge')
    pairs=zip(pts,pts[1:]+(pts[:1] if closed else []))
    return math.fsum(segment_length(a[:2],b[:2],a[2]) for a,b in pairs)


def schedule(items,records,key,labels,numbers=None,precision=4,xy_tol=1e-5):
    """Join a rectangular drawing table to source rows by the *displayed* key.

    items: sequence of (x,y,text) in one coordinate system, left-aligned.
    key: header of the ID column. labels and numbers map headers to record
    fields. An empty field may be absent from the drawing. Reject duplicate
    cells, conflicting row anchors, off-grid labels and ambiguous headers.
    """
    if not 0<xy_tol<.1 or type(precision)!=int or not 0<=precision<=10:
        raise ValueError('tolerance')
    numbers=numbers or {}
    fields={**labels,**numbers}
    if set(labels)&set(numbers) or key not in labels or len(fields)<2:
        raise ValueError('invalid column mapping')
    expected={}
    for r in records:
        ident=str(r[labels[key]])
        if not ident.strip() or ident in expected:raise ValueError('duplicate or empty source key')
        expected[ident]=r
    if not expected:raise ValueError('no source rows')
    data=[(float(x),float(y),str(v)) for x,y,v in items]
    if not all(math.isfinite(x) and math.isfinite(y) for x,y,_ in data):
        raise ValueError('nonfinite insertion point')
    headings=[]
    for _,y,name in data:
        if name!=key:continue
        row=[(v,x) for x,h,v in data if abs(h-y)<=xy_tol and v in fields]
        if set(dict(row))==set(fields):
            if len(row)!=len(fields):raise ValueError('duplicate header')
            headings.append((y,dict(row)))
    if len(headings)!=1:raise ValueError('expected one complete header row')
    top,cols=headings[0]
    xs=sorted(cols.values())
    if any(b-a<=2*xy_tol for a,b in zip(xs,xs[1:])):raise ValueError('overlapping columns')
    by_id={}
    for x,y,v in data:
        if abs(x-cols[key])<=xy_tol and y<top-xy_tol:
            if v not in expected or v in by_id:raise ValueError('unknown or duplicate row label')
            by_id[v]=y
    if set(by_id)!=set(expected):raise ValueError('missing row label')
    ys=sorted(by_id.values())
    if any(b-a<=2*xy_tol for a,b in zip(ys,ys[1:])):raise ValueError('overlapping rows')
    # Binary search avoids scanning every row for a drawing with many cells.
    from bisect import bisect_left
    def locate(sequence,value):
        j=bisect_left(sequence,value-xy_tol)
        if j<len(sequence) and abs(sequence[j]-value)<=xy_tol:return sequence[j]
    names={x:k for k,x in cols.items()}
    keys={y:k for k,y in by_id.items()}
    table=defaultdict(dict)
    for x,y,v in data:
        h=locate(ys,y)
        if h is None:continue
        point=locate(xs,x)
        if point is None:continue
        row=table[keys[h]]
        field=names[point]
        if field in row:raise ValueError('duplicate drawing cell')
        row[field]=v
    inspected=0
    for ident,r in expected.items():
        for k,d in fields.items():
            value=r[d]
            shown=table[ident].get(k,'')
            if value is None or value=='':
                equal=shown==''
            elif k in numbers:
                a,b=float(value),float(shown)
                equal=(math.isfinite(a) and math.isfinite(b) and
                       abs(a-b)<=.5*10**(-precision)+2*max(math.ulp(a),math.ulp(b)))
            else:equal=str(value)==shown
            if not equal:raise ValueError('drawing cell mismatch '+ident[:85]+' / '+k)
            inspected+=1
    return inspected


def text_anchors(drawing,layers):
    """Read plain, unrotated TEXT at its world insertion point, never by order."""
    for e in drawing.modelspace():
        if e.dxf.layer not in layers or e.dxftype() not in ('TEXT','MTEXT'):continue
        if (e.dxftype()!='TEXT' or e.dxf.rotation or e.dxf.halign or e.dxf.valign
                or e.dxf.text_generation_flag or e.dxf.height<=0 or e.dxf.width<=0):
            raise ValueError('ambiguous drawing text placement')
        x,y,z=e.ocs().to_wcs(e.dxf.insert)
        if abs(z)>1e-6 or not math.isfinite(z):raise ValueError('unexpected text elevation')
        yield x,y,str(e.dxf.text)
