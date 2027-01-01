"""Replay a pair of roof views against independently evaluated load envelopes.

Model-space only. Leaders, notes and outlines are distinct from the numerical
callouts that commit the engineering design. Compare each bill and each point
on its own layer. A label copied to the opposite plan does not satisfy this.
"""
import math
from collections import Counter


def values(doc,layers):
    if doc.units!=2:raise ValueError('drawing unit mismatch')
    places=[]
    edges=[]
    for e in doc.modelspace():
        layer=e.dxf.layer
        if layer not in layers:continue
        d=e.dxf
        if not doc.layers.has_entry(layer) or doc.layers.get(layer).is_off() or doc.layers.get(layer).is_frozen():
            raise ValueError('required plan layer is not visible')
        if d.get('invisible',0):raise ValueError('hidden design mark')
        if e.dxftype()=='TEXT':
            if (d.rotation or d.text_generation_flag or d.height<=0 or d.width<=0 or
                (d.halign,d.valign) not in ((0,0),(1,2))):
                raise ValueError('unexpected note orientation')
            pt=e.ocs().to_wcs(d.align_point if d.halign else d.insert)
            if not all(map(math.isfinite,pt)) or abs(pt.z)>1.e-6:raise ValueError('invalid note position')
            places.append((layer,pt.x,pt.y,d.text.strip()))
        elif e.dxftype()=='LINE' and layer in ('CHORD','COLLECTOR','S-CHRD','S-COLL','S-GRID',
                                              'S-DIAP-SHEAR','S-WALL-REAC'):
            if max(abs(d.start.z),abs(d.end.z))>1.e-6:raise ValueError('line elevation')
            edges.append((layer,(d.start.x,d.start.y),(d.end.x,d.end.y)))
    return places,edges


def equal_lines(required,actual):
    def keys(rows):
        out=Counter()
        for layer,a,b in rows:
            if math.dist(a,b)<1e-6 or not all(math.isfinite(t) for t in (*a,*b)):
                raise ValueError('bad steel run')
            pair=tuple(sorted((round(x,5),round(y,5)) for x,y in (a,b)))
            out[layer,pair]+=1
        return out
    if keys(required)!=keys(actual):raise ValueError('steel extent or count differs')


def labels(required,actual,epsilon=.002):
    """Match by layer, insertion point and exact text. Never reuse a note."""
    if len(required)!=len(actual):raise ValueError('label count differs')
    used=set()
    for layer,x,y,text in required:
        fits=[n for n,(k,a,b,shown) in enumerate(actual) if k==layer and
              math.hypot(x-a,y-b)<epsilon and shown==text]
        if len(fits)!=1 or fits[0] in used:raise ValueError('missing or displaced annotation '+text[:80])
        used.add(fits[0])
    return len(used)


def seismic(doc,p,z,pitch,spacing):
    import shapely
    layers={'DECK_ZONE','WALL_FORCE','CHORD','COLLECTOR','DIAPHRAGM_SHEAR'}
    actual,edges=values(doc,layers)
    required=[]
    runs=[]
    for d in (0,1):
        where=[j for j,cfg in enumerate(p.cases.values()) if cfg[0]==d]
        if not where:raise ValueError('missing lateral direction')
        def note(layer,x,y,body):
            required.append((layer,x+pitch*d,y,body))
        w,h=p.width,p.depth
        x=w+31
        target=z.system.cf*p.wpx[d]
        note('DIAPHRAGM_SHEAR',0,h+23,
             f'w_px = {1000*target/p.span[d]:.2f} plf    /    F_px = {target:.2f} kip    /    BASE')
        for i,k in enumerate(p.run):
            force=max(z.wall[i,j]+z.direct[i,j] for j in where)
            base=max(z.wall[i,j] for j in where)
            note('WALL_FORCE',x,43-7*i,f'{k}   Fx = {force:.2f} kip    /    ROOF {base:.2f}')
            a,b=[(w/2,-13),(w/2,h+12),(-20,h/2),(w+15,h/2)][i]
            note('WALL_FORCE',a,b,f'{k}   {force:.1f} k')
        for i,(name,zone) in enumerate(p.zones.items()):
            xy=shapely.maximum_inscribed_circle(zone,tolerance=.3).coords[0]
            a,b=xy
            value=max(z.zone[i,j] for j in where)
            note('DECK_ZONE',a,b+2,f'{name}   /   {z.pat[i]}')
            note('DIAPHRAGM_SHEAR',a,b-2,f'{value:.1f} plf')
        for i,(name,line) in enumerate(p.lines.items()):
            drag=name.startswith('DR-')
            layer='COLLECTOR' if drag else 'CHORD'
            factor=z.system.om if drag else 1.
            demand=max(z.axial[i,j] for j in where)*factor
            note(layer,x,h+2-spacing*i,f'{name}   /   {z.sections[i]}   /   {demand:.2f} kip')
            shift=[pitch*d,0.]
            if drag:shift[1-line.axis]+=2.4 if line.cross>0 else -2.4
            def move(q):return tuple(t+a for t,a in zip(q,shift))
            runs.append((layer,move(line.start),move(line.end)))
            if drag or name.startswith('OP-'):
                a,b=move(line.midpoint())
                note(layer,a-pitch*d+(6 if line.axis else 0),b+(0 if line.axis else 3.8),name)
    equal_lines(runs,edges)
    return labels(required,actual)


def loops(geom):
    # Intersecting two valid zones can return a polygon plus a separate
    # zero-width edge or vertex. Only the area has a closed deck perimeter.
    if not geom.is_valid or geom.is_empty or geom.area<=0:
        raise ValueError('invalid deck boundary')
    if geom.geom_type=='Polygon':
        for ring in [geom.exterior,*geom.interiors]:
            yield list(ring.coords)[:-1]
    elif geom.geom_type in ('GeometryCollection','MultiPolygon'):
        for part in geom.geoms:
            if part.area>0:yield from loops(part)
    else:raise ValueError('unsupported deck geometry')


def arrow(point,axis,r,maximum):
    """Show in-plane diaphragm action on the wall. A signed arrow has one fork."""
    if axis not in (0,1) or not abs(r)<=maximum or not math.isfinite(maximum):
        raise ValueError('reaction scale')
    def at(x,y):
        return (point[0]+x,point[1]+y) if not axis else (point[0]+y,point[1]+x)
    if f'{abs(r):.2f}'=='0.00':
        return [(at(-1,-1),at(1,1)),(at(-1,1),at(1,-1))]
    a=math.copysign(4.+3.5*math.sqrt(abs(r)/maximum),r)
    base=a-math.copysign(2.4,r)
    return [(at(-a,0),at(a,0)),(at(base,1.2),at(a,0)),(at(base,-1.2),at(a,0))]


def read_arrow(parts,axis,point,r):
    """Recover the sign from endpoints, independently of DXF segment direction."""
    if f'{abs(r):.2f}'=='0.00':
        if len(parts)!=2:raise ValueError('zero symbol')
        for a,b in parts:
            if math.dist([(x+y)/2 for x,y in zip(a,b)],point)>1e-5:
                raise ValueError('zero mark displaced')
        return
    if len(parts)!=3:raise ValueError('missing arrow')
    degree=Counter((round(x,5),round(y,5)) for ab in parts for x,y in ab)
    tips=[k for k,n in degree.items() if n==3]
    if len(tips)!=1:raise ValueError('arrowhead detached')
    a,b=max(parts,key=lambda ab:math.dist(*ab))
    other=1-axis
    if (abs(a[other]-b[other])>1.e-5 or math.dist([(x+y)/2 for x,y in zip(a,b)],point)>1.e-5
            or (tips[0][axis]-point[axis])*r<=0):
        raise ValueError('wall force direction')


def ring_key(points):
    """A closed outline up to cyclic start and traverse direction."""
    pts=[(round(float(x),5),round(float(y),5)) for x,y in points]
    if len(pts)<3 or len(set(pts))!=len(pts):raise ValueError('degenerate outline')
    i=pts.index(min(pts))
    a=pts[i:]+pts[:i]
    return min(tuple(a),tuple(a[:1]+a[:0:-1]))


def wind(doc,p,z):
    import numpy as np
    layers={'S-DIAP-SHEAR','S-WALL-REAC','S-CHRD','S-COLL','S-GRID','S-DIAP-ZONE','S-ANNO-TEXT'}
    actual,edges=values(doc,layers)
    required=[]
    listed=[]
    rings=Counter()
    for e in doc.modelspace():
        if e.dxf.layer!='S-DIAP-ZONE':continue
        if e.dxftype()!='LWPOLYLINE' or not e.closed or e.has_arc or abs(e.dxf.elevation)>1.e-6:
            raise ValueError('deck drawing boundaries')
        rings[ring_key((v.x,v.y) for v in e.vertices_in_wcs())]+=1
    observed=[(a,b) for k,a,b in edges if k=='S-WALL-REAC']
    wanted=Counter()
    for d,azimuth in enumerate([0,90]):
        dx=d*(p.width+90)
        case=next(i for i,row in enumerate(p.cases.values()) if row==(azimuth,0))
        key=list(p.cases)[case]
        def shift(x,y):return float(x)+dx,float(y)
        def note(x,y,text):required.append(('S-ANNO-TEXT',*shift(x,y),text))
        def segment(layer,x,y):listed.append((layer,shift(*x),shift(*y)))
        note(0,p.depth+44,('LONGITUDINAL' if d else 'TRANSVERSE')+f'   /   {key}   /   ASD')
        note(0,p.depth+35,'PLAN FT    /    EDGE SHEAR PLF    /    IN-PLANE WALL ACTION KIP')
        note(0,-37,f'ASD   /   {p.asd:g}W     |     DECK PLF ARE LOCAL MAXIMA. EDGE TAGS SAMPLE THE SPECIFIED STATIONS.')
        note(0,-44,'ARROWS FOLLOW DIAPHRAGM FORCE ON WALL. CROSS DENOTES ROUNDING TO ZERO. USE LABELS FOR VALUES.')
        for line in p.grids:segment('S-GRID',line.start,line.end)
        for tag,line in p.bars.items():
            segment('S-CHRD' if tag.startswith('C-') else 'S-COLL',line.start,line.end)
            x,y=line.midpoint()
            note(x+3*line.axis,y+3*(1-line.axis),tag)
        for i,(tag,g) in enumerate(p.zones.items()):
            for pts in loops(g):wanted[ring_key(shift(*q) for q in pts)]+=1
            q=g.buffer(0).representative_point()
            note(q.x,q.y+2,tag+'   '+str(p.stock[z.deck[i]][0]))
            demand=max(abs(z.stress[z.model.zone==i,case]))*1000
            note(q.x,q.y-2,f'{demand:.0f} plf max')
        for j,(tag,line) in enumerate(p.lines.items()):
            ax=line.axis
            side=-1 if tag[0] in 'SW' else 1
            def offset(position,distance):
                return (line.cross+side*distance,position) if ax else (position,line.cross+side*distance)
            mid=(line.start[ax]+line.end[ax])/2
            r=float(z.rx[j,case])
            label=offset(mid,30 if ax else 21.5)
            note(*label,f'{tag}   {abs(r):.2f} kip')
            center=offset(mid,15.5)
            group=[(a,b) for a,b in observed if max(math.dist(a,shift(*center)),math.dist(b,shift(*center)))<=7.501]
            read_arrow(group,ax,shift(*center),r)
            for a,b in arrow(center,ax,r,max(abs(z.rx[:,case]))):segment('S-WALL-REAC',a,b)
            for f in p.method.points:
                q=min(line.start[ax],line.end[ax])+f*line.length
                value=abs(z.stress[z.model.stations[tag,f],case])*1000
                end=2.+5.5*value/np.max(z.maxshear)
                segment('S-DIAP-SHEAR',offset(q,0),offset(q,end))
                note(*offset(q,9.5),f'{value:.0f}')
    if rings!=wanted:raise ValueError('deck opening or perimeter differs')
    equal_lines(listed,edges)
    return labels(required,actual)
