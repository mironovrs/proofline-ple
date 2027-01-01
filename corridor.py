"""Survey-driven visibility candidates, trench cross sections and conductor thermal states."""
from collections import defaultdict
from dataclasses import dataclass
from itertools import product
from types import SimpleNamespace
import csv
import math
import re
import numpy as np
from shapely.geometry import LineString,Polygon,Point,box
from shapely.ops import substring,unary_union
from recordset import plain,numeric,number,lookup,dxf


def labels(model,layer):
    return [(e.dxf.text,Point(tuple(e.dxf.insert)[:2])) for e in model.query('TEXT') if e.dxf.layer==layer]


def polygons(model,layer):
    return [Polygon(e.get_points('xy')) for e in model.query('LWPOLYLINE') if e.dxf.layer==layer]


def data_points(text):
    return list(csv.DictReader([line for line in text.splitlines() if line.strip()]))


def boreholes(p):
    data=p.rec.book('^Thermal')['Field_Tests']
    p.borings=[]
    geo=plain(p.rec.text('^GEO-'))
    for f in p.rec.matches(r'^B-\d+\.csv'):
        rows=list(csv.reader(x for x in p.rec.text(f).splitlines() if x.strip()))
        index=next(i for i,row in enumerate(rows) if row[0]=='depth_top_ft')
        head=dict(row[:2] for row in rows[:index])
        boring=head['boring_id']
        point=(float(head['x_ft']),float(head['y_ft']))
        water=head['groundwater_depth_ft']
        gw=float(water) if water[0].isdigit() else math.inf
        row=next(row for row in data if row[0]==boring)
        rho=float(row[5])
        if math.dist(point,row[1:3])>.1:raise ValueError('boring coordinates')
        summary=numeric(r'\b'+boring+r' \d+ \d+ 3\.0 (\d+)',geo)
        if abs(rho-summary)>.1:
            p.findings.append((p.rec.one('^GEO-').name,'Table 3, '+boring,
                       f'Summary {summary:g} and field workbook {rho:g} C-cm/W disagree.',
                       f'Use the field result {rho:g} at 3 ft under IEDS 1.3.'))
        layers=[]
        for row in rows[index+1:]:
            depth=float(row[0])
            strength=float(row[4]) if row[4] else 0
            c='C' if row[2].startswith(('S','G')) or strength<=.5 else (
                'A' if strength>=1.5 and 'fill' not in row[2].lower() else 'B')
            layers.append((depth,c))
        p.borings.append(SimpleNamespace(name=boring,pt=point,water=gw,layers=layers,rho=rho))
        grade=re.search(r'\b'+boring+r' (.+?)\s+([\d.]+)\s*-\s*[\d.]+\s+([ABC])\b',
                        geo.split('OSHA soil type')[-1])
        granular=[a for a,letter in layers if letter=='C']
        if grade and granular and grade[3]<'C':
            p.findings.append((p.rec.one('^GEO-').name,boring+' OSHA soil summary',
                f'Table shows {grade[3]}, though the boring contains {grade[1]} and a C layer at {min(granular):g} ft.',
                'Use the least stable layer penetrated, with C for granular or submerged excavation.'))
    p.sites=np.array([b.pt for b in p.borings])


def survey(p):
    model=dxf(p.rec.raw('^C-101')).modelspace()
    floor=dxf(p.rec.raw('^E-101')).modelspace()
    p.limit=polygons(model,'SITE-BOUNDARY')[0]
    p.buildings=polygons(model,'BLDG')
    p.build=unary_union(p.buildings)
    p.crane=unary_union(polygons(model,'AREA-CRANE'))
    p.congested=unary_union(polygons(model,'AREA-CONGESTED'))
    p.no_air=unary_union([p.crane,p.congested])
    roads=polygons(model,'PAVEMENT')
    txt=labels(model,'PAVEMENT')
    p.roads=[q for q in roads if any('DO NOT OPEN' in name and q.covers(x) for name,x in txt)]
    p.pavement=unary_union(roads)
    p.patch=unary_union([q for q in roads if q not in p.roads])
    p.fuel=next(Point(tuple(v.dxf.location)[:2]) for v in model.query('POINT') if v.dxf.layer=='FUELING')
    channel=polygons(model,'CHANNEL')
    p.channel=min(channel,key=lambda q:q.area)
    p.buffer=max(channel,key=lambda q:q.area)
    rails=[LineString([tuple(v.dxf.start)[:2],tuple(v.dxf.end)[:2]]) for v in model.query('LINE')
           if v.dxf.layer=='RAIL']
    p.rail=unary_union(rails).convex_hull.buffer(p.site.rail_margin,join_style='mitre')
    p.trees=[]
    drawings=dict((s.split()[0],q) for s,q in labels(model,'TREES'))
    for row in data_points(p.rec.text('^TS-')):
        if row['status'].lower()!='retain':continue
        pos=Point(float(row['x_ft']),float(row['y_ft']))
        p.trees.append(pos.buffer(p.site.root*float(row['dbh_in']),quad_segs=24))
        if row['tree_id'] not in drawings:
            p.findings.append(('C-101','Tree '+row['tree_id'],'Retained tree absent from the plan label set.',
                               'Apply the surveyed position and DBH exclusion radius.'))
    p.rootzones=unary_union(p.trees)
    p.utilities={}
    origin=defaultdict(list)
    for row in data_points(p.rec.text('Utility_Survey')):
        origin[row['utility_id']].append(row)
    notes=plain(p.rec.text('^C-101'))
    for key,rows in origin.items():
        axis=LineString([(float(row['x_ft']),float(row['y_ft'])) for row in rows])
        od=max(float(r['outside_diameter_in']) for r in rows)
        depth=min(float(r['top_of_pipe_depth_in']) for r in rows)
        p.utilities[key]=(axis,od,depth)
        prior=re.search(r'\('+re.escape(key)+r'\).{0,41}?APPROX (\d+) IN',notes)
        if prior and abs(float(prior[1])-depth)>.001:
            p.findings.append((p.rec.one('^C-101').name,key,
                f'Plan lists {prior[1]} in. Current SUE shows {depth:g} in depth.',
                'Govern by the SUE survey. Confirm depth by exposure before crossing.'))
    p.rooms=[(r[0],box(*r[1:5]),r[6],r[7]) for r in p.rec.book('A-501')['Ceiling Space'][2:] if r[1]!=None]
    p.keepout=unary_union(polygons(floor,'KEEPOUT'))
    p.indoor=unary_union([shape for _,shape,height,_ in p.rooms if height>=p.site.rigid_clear])
    p.available=unary_union([shape for _,shape,height,_ in p.rooms if height>=p.site.tray_clear]).difference(p.keepout)
    p.pads={}
    terminals=labels(model,'TERMINALS')
    for v in model.query('POINT'):
        if v.dxf.layer!='TERMINALS':continue
        point=Point(tuple(v.dxf.location)[:2])
        label=min(terminals,key=lambda t:t[1].distance(point))[0].split()[0]
        p.pads[label]=point.coords[0]
    for v in floor.query('CIRCLE'):
        if v.dxf.layer!='EQUIP':continue
        point=Point(tuple(v.dxf.center)[:2])
        label=min(labels(floor,'EQUIP'),key=lambda t:t[1].distance(point))[0].split()[0]
        p.pads[label]=point.coords[0]
    p.zones=[]
    for v in model.query('LINE'):
        if v.dxf.layer!='TERMINALS':continue
        axis=LineString([tuple(v.dxf.start)[:2],tuple(v.dxf.end)[:2]])
        label=min(terminals,key=lambda t:t[1].distance(axis))[0]
        q=axis.interpolate(.5,normalized=True)
        b=min(p.buildings,key=lambda t:t.exterior.distance(q))
        dx,dy=np.array(axis.coords[1])-axis.coords[0]
        n=np.array([-dy,dx])/axis.length
        if b.contains(Point(q.x+n[0],q.y+n[1])):n=-n
        p.zones.append((label,axis,n))
    boreholes(p)


def terminals(p,key):
    if key in p.pads:
        return [(p.pads[key],None)]
    if key.split('-')[-1] in p.pads:return [(p.pads[key.split('-')[-1]],None)]
    part=key.split('-')[-1]
    code={'N':'NORTH','S':'SOUTH','E':'EAST','W':'WEST'}.get(part,part)
    for label,axis,normal in p.zones:
        if code in label.replace('-',''):
            return [(tuple(axis.interpolate(t,normalized=True).coords[0]),normal) for t in (.5,.15,.85)]
    raise ValueError('unmatched entry zone '+key)


def stations(path):
    xy=np.array(path.coords)
    return np.cumsum([0]+list(np.linalg.norm(np.diff(xy,axis=0),axis=1)))


def angle(a,b,c):
    ab=np.subtract(b,a)
    bc=np.subtract(c,b)
    return math.acos(np.clip(np.dot(ab,bc)/math.hypot(*ab)/math.hypot(*bc),-1,1))


def reduce_line(points):
    out=[]
    for x in points:
        if out and math.dist(out[-1],x)<1.e-6:continue
        if len(out)>1 and angle(out[-2],out[-1],x)<1.e-7:out.pop()
        out.append(tuple(x))
    return LineString(out)


def candidates(p,c,prior=()):
    """Vary entry position, wall stubs and lateral transitions in the survey coordinate system."""
    used=set()
    found=[]
    obstacle=p.build.buffer(-.02).union(p.rootzones.buffer(2.5)) if not c.building else p.keepout.buffer(.3)
    for (a,na),(b,nb) in product(terminals(p,c.src),terminals(p,c.dst)):
        ext=math.dist(a,b)
        def legs(point,normal):
            if normal is None:return [(point,)]
            return [(point,np.array(point)+normal*x) for x in (30,55,90,140,225,min(355,ext*.5)) if x<.75*ext]
        for (start,end) in product(legs(a,na),legs(b,nb)):
            x,y=start[-1]
            u,v=end[-1]
            offsets=[(.5,),(.2,),(.8,)]
            bends=[[],[(x,v)],[(u,y)]]
            for t in (.1,.25,.4,.6,.75,.9):
                bends.extend([[(x,y+(v-y)*t),(u,y+(v-y)*t)],[(x+(u-x)*t,y),(x+(u-x)*t,v)]])
            for s in (-110,-65,-30,0,30,65,110):
                bends.extend([[(.5*(x+u),.5*(y+v)+s)],[(.5*(x+u)+s,.5*(y+v))]])
            if c.building:
                for _,room,height,_ in p.rooms:
                    if height>=p.site.rigid_clear:
                        center=room.centroid
                        for z in [center.y,room.bounds[1]+4,room.bounds[3]-4]:
                            bends.append([(x,z),(u,z)])
            for mids in bends:
                path=reduce_line([*start,*mids,*reversed(end)])
                if path.length>1.55*ext or path.wkb in used:continue
                used.add(path.wkb)
                if not path.is_simple or obstacle.intersects(path):continue
                if c.building:
                    if not p.indoor.buffer(.001).covers(path):continue
                elif not p.limit.covers(path):continue
                if any(c.bus and other.bus and c.bus!=other.bus and
                       substring(path,p.site.exception,path.length-p.site.exception).distance(
                           substring(r,p.site.exception,r.length-p.site.exception))<p.site.separate+.05
                       for other,r in prior):continue
                xy=list(path.coords)
                bends_radians=[angle(*t) for t in zip(xy,xy[1:],xy[2:])]
                if any(q>math.pi/2+.001 for q in bends_radians):continue
                required=[0]+[(p.site.rigid/12 if c.building else p.site.sweep)*math.tan(q/2) for q in bends_radians]+[0]
                if any(math.dist(s,t)<required[i]+required[i+1]-.001 for i,(s,t) in enumerate(zip(xy,xy[1:]))):continue
                score=path.length+12*sum(bends_radians)+3*len(bends_radians)
                if not c.building:
                    score+=.7*path.intersection(p.patch).length+1.25*path.intersection(p.rail).length
                    if p.fuel.distance(path)<20:continue
                    if any(0<path.intersection(r).length<.5 for r in p.roads):continue
                found.append((score,path))
    return [r for s,r in sorted(found,key=lambda q:q[0])]


def components(ob):
    if ob.is_empty:return
    if hasattr(ob,'geoms'):
        for g in ob.geoms:yield from components(g)
    else:yield ob


def nearest_sections(sites,points):
    """Intersect the polyline with closed nearest-site cells.

    Along an edge a + t*b every squared distance has the same quadratic
    term. Pairwise comparisons reduce to intervals on t. Retain both
    owners of a tie, even a zero-length contact, for envelope checks.
    """
    sites=np.asarray(sites,dtype=float)
    points=np.asarray(points,dtype=float)
    if (sites.ndim!=2 or points.ndim!=2 or sites.shape[1]!=points.shape[1] or
        not 0<len(sites)<=512 or len(points)<2 or
        not np.isfinite(points).all() or not np.isfinite(sites).all()):
        raise ValueError('invalid station coordinates')
    offset=0.
    for a,b in zip(points,points[1:]):
        v=b-a
        length=math.hypot(*v)
        if length==0:continue
        delta=sites-a
        base=np.einsum('ij,ij->i',delta,delta)
        slope=-2*(delta@v)
        # i is nearest iff (slope_i - slope_j)*t <= base_j - base_i for all j.
        denom=slope[:,None]-slope
        diff=base-base[:,None]
        cut=np.divide(diff,denom,out=np.zeros_like(diff),where=denom!=0)
        start=np.max(cut,axis=1,where=denom<0,initial=0.)
        end=np.min(cut,axis=1,where=denom>0,initial=1.)
        valid=(start<=end+1.e-12)&~np.any((denom==0)&(diff<0),axis=1)
        for i in np.flatnonzero(valid):
            yield int(i),offset+length*min(1.,start[i]),offset+length*max(0.,end[i])
        offset+=length
    if not offset:raise ValueError('degenerate route')


def nearby(p,path):
    ids={i for i,_,_ in nearest_sections(p.sites,path.coords)}
    return [p.borings[i] for i in sorted(ids)]


def terrain(p,path,depth):
    sites=nearby(p,path)
    wet=any(b.water<depth for b in sites)
    soil='C' if wet else max(c for b in sites for elevation,c in b.layers if elevation<depth)
    return soil,'box' if depth>=p.site.protect_at else 'none',wet,max(b.rho for b in sites)


def intervals(p,path):
    """Clip the path to fixed crossing corridors; preserve path stations and treatment."""
    zones=[]
    def include(boundary,extra,method,cover):
        for part in components(boundary.intersection(path)):
            if part.length<.05:continue
            u,v=sorted([path.project(Point(part.coords[j])) for j in (0,-1)])
            code=method
            if method=='rail':code='JB' if v-u<=p.site.jack_length else 'JS'
            zones.append((max(0,u-extra),min(path.length,v+extra),code,cover))
    for q in p.roads:include(q,min(9.,p.site.bore_end,p.site.bore_ext),'HDD',p.site.pave_cover)
    include(p.buffer,min(1.,p.site.bore_ext),'HDD',p.site.other_cover)
    include(p.rail,.1,'rail',p.site.rail_cover)
    include(p.patch,p.site.pave_ext+.1,'paving',24)
    for key,(axis,od,top) in p.utilities.items():
        for pt in components(path.intersection(axis)):
            if pt.geom_type!='Point':raise ValueError('parallel utility')
            v=path.project(pt)
            here=max([18]+[cover for a,b,_,cover in zones if a<=v<=b])
            if top-p.site.across<here+22 and here<top+od+p.site.across:
                # The protected interval must end inside the crossing band if a trenchless method is used.
                width=7 if here>=48 else 14
                zones.append((max(0,v-width),min(path.length,v+width),'clear',math.ceil(top+od+p.site.across)))
    cuts=sorted(set([0.,path.length]+[i for zone in zones for i in zone[:2]]))
    sections=[]
    for x,y in zip(cuts,cuts[1:]):
        if y-x<1.e-5:continue
        active=[(k,d) for u,v,k,d in zones if u<(x+y)/2<v]
        verbs=[key for key,depth in active if key in ('HDD','JB','JS')]
        if len(set(verbs))>1:raise ValueError('overlapping crossings')
        code=verbs[0] if verbs else 'CE'
        cover=max([18]+[d for key,d in active])
        reinforce=code=='CE' and (('paving',24) in active or cover>=48)
        treatment=(code,cover,reinforce)
        if sections and sections[-1][2:]==treatment:sections[-1]=(sections[-1][0],y,*treatment)
        else:sections.append((x,y,*treatment))
    result=[]
    for a,b,code,level,reinforced in sections:
        if code in ('HDD','JB','JS') and result and result[-1][2]==code:
            a,_,_,last,_=result.pop()
            level=max(level,last)
        result.append((a,b,code,level,reinforced))
    return result


def envelope(p,tag,diameter,rows,cols):
    od,_=p.conduits[tag,diameter]
    side=2*p.site.duct_veil if tag=='CE' else 0
    gap=p.site.duct_gap
    return (cols*(od+gap)-gap+side,rows*(od+gap)-gap+side)


def geometry(p,path,sets,diameter,kind='CEDB'):
    if kind in ('EMT','RMC','TRAY-EN','TRAY-LD'):
        return [SimpleNamespace(tag=kind,path=path,cover=None,rows=1,cols=sets,diameter=diameter,
            spares=0,reinforce=False,soil=None,protect='none',wet=False,rho=0,a=0,b=path.length)]
    sections=intervals(p,path)
    if kind=='HDD':sections=[(0,path.length,'HDD',p.site.other_cover,False)]
    result=[]
    for a,b,tag,cover,reinforced in sections:
        if tag=='CE' and kind!='CEDB':
            tag={'DBC':'DB','UEDB':'UE'}[kind]
            reinforced=False
        ducts=sets+max(1,math.ceil(sets/2))
        if tag=='HDD':ducts=next(n for n in p.bore_rates if n>=ducts)
        rows=2 if ducts>=4 else 1
        cols=math.ceil(ducts/rows)
        spares=cols*rows-sets
        if tag in ('CE','UE'):
            w,h=envelope(p,tag,diameter,rows,cols)
            depth=(cover+h+3)/12
        elif tag=='DB':
            rows=cols=spares=0
            depth=(cover+7)/12
        else:depth=(cover+diameter)/12
        block=substring(path,a,b)
        soil,protection,wet,rho=terrain(p,block,depth)
        if tag in ('HDD','JB','JS'):protection,wet='none',False
        result.append(SimpleNamespace(tag=tag,path=block,cover=cover,rows=rows,cols=cols,diameter=diameter,
                         spares=spares,reinforce=reinforced,soil=soil,protect=protection,wet=wet,rho=rho,a=a,b=b))
    return result


def import_project(p):
    p.standard=plain(p.rec.text('^PCSFA-IEDS'))
    import site_rules
    p.site=site_rules.read(p.standard)
    p.sheet=p.rec.text('^TD-.*pdf')
    p.tables=p.rec.book('^TD-.*xlsx')
    data=p.rec.book('Protective_Device')['Settings']
    devices={r[0]:r for r in data if isinstance(r[6],(float,int)) and isinstance(r[12],(float,int))}
    p.jobs={}
    original=plain(p.rec.text('^E-001'))
    for k,src,dst,key in re.findall(r'(?m)^(C\d\d) ([\w-]+) ([\w-]+) ([\w-]+) ',p.rec.text('^RFP')):
        r=devices[key]
        pre=numeric('52 '+re.escape(key)+r' 51P PICKUP (\d+)',original)
        if pre!=r[6]:
            p.findings.append((p.rec.one('^E-001').name,key+' 51P pickup',
                 f'One-line {pre:g} A differs from {r[6]} A in the protective settings schedule.',
                 f'Use {r[6]} A under IEDS 1.3 and 2.2. Revise one-line.'))
        head=re.search(r'bus ([A-Z])\b',r[1])
        factor=p.site.mission if key in p.site.group else p.site.base
        p.jobs[k]=SimpleNamespace(id=k,src=src,dst=dst,relay=key,load=r[6],fault=r[12],clear=r[13],
                                  bus=head[1] if head else None,lf=factor,building=src.startswith('MSG-'))
    survey(p)
    return p
