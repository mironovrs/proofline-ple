"""Coordination envelopes. All plans and calculations use millimetres and finished-floor datum."""
from collections import Counter
import itertools
import math


def geometry(p):
    items=[]
    rows={}
    def add(kind,tag,x,y,z,w,d,h,turn=False,**details):
        if not (w>0 and d>0 and h>0):raise ValueError('invalid envelope')
        items.append(dict(kind=kind,tag=tag,center=[x+w/2,y+d/2,z+h/2],size=[w,d,h],
                          turn=bool(turn),properties=details))
    for k,(x,y) in enumerate(p['columns'],1):
        dim=p['tile']
        add('Column',f'COL-{k:02}',x-dim/2,y-dim/2,0,dim,dim,p['soffit'])
    for k,row in enumerate(p['rows'],1):
        name=row['name']
        rows[name]=row
        x=row['x']
        y=row['y']-row['depth']/2
        n=nc=0
        front='North' if row['north'] else 'South'
        for bay,w in zip(row['bays'],row['widths']):
            if bay=='CA':
                x=row['aisle']
                continue
            if bay=='CU':
                nc+=1
                add('CRAH',f'CRAH-{name}{nc:02}',x,y,0,w,row['depth'],p['perimeter']['h'],
                    not row['north'],Row=name,Placement='InRow',Facing=front,Capacity_kW=p['perimeter']['local'])
            elif bay[0] in 'NC':
                n+=1
                add('Rack',f'RACK-{name}{n:02}',x,y,0,w,row['depth'],row['h'],not row['north'],
                    Row=name,Index=n,RU=row['ru'],Facing=front,CabinetType=bay,
                    Power_kW=row['kw'],Load_kg=row['load'])
            x+=w
        if n!=row['qty']:raise ValueError('scheduled quantity mismatch')
        w,d=p['power']['width']
        yy=y+row['depth']-d if row['north'] else y
        add('PDU',f'PDU-{k:02}',row['pdu'],yy,0,w,d,p['power']['h'],not row['north'],
            Row=name,Facing=front,Rating_kVA=p['power']['kva'])
    for k,x in enumerate(p['perimeter']['x'],1):
        add('CRAH',f'CRAH-{k:02}',x,0,0,*p['perimeter']['width'],p['perimeter']['h'],
            Placement='Perimeter',Facing='North',Capacity_kW=p['perimeter']['duty'])
    for c in p['cac']:
        left,right=[rows[v] for v in c['rows']]
        low=left['y']+left['depth']/2
        high=right['y']-right['depth']/2
        y=(low+high)/2
        tag='CAC-'+c['rows']
        spans=[(min(left['x'],right['x']),min(left['break_x'],right['break_x'])),
               (left['aisle'],max(left['end'],right['end']))]
        panels=spans[:]
        for x0,y0 in p['columns']:
            if abs(y0-y)>=(c['width']+p['tile'])/2:continue
            u,v=x0-p['tile']/2-5,x0+p['tile']/2+5
            panels=[s for a,b in panels for s in ((a,min(b,u)),(max(v,a),b)) if s[1]-s[0]>25]
        if len(panels)!=c['count']:raise ValueError('panel partition conflict')
        for i,(a,b) in enumerate(panels,1):
            add('ContainmentRoof',f'{tag}-ROOF-{i:02}',a,y-c['width']/2,c['z'],
                b-a,c['width'],c['thickness'],Aisle=tag)
        thick,height=c['door']
        for k,x in enumerate(itertools.chain(*spans)):
            add('ContainmentDoor',f'{tag}-DOOR-{k+1:02}',x-(thick if k%2==0 else 0),
                low+1,0,thick,high-low-2,height,Aisle=tag)
    for k,(x,y,lower) in enumerate(p['heads'],1):
        z=p['lower_head'] if lower else p['deflector']
        top=min(c['z'] for c in p['cac']) if lower else p['soffit']
        add('Sprinkler',f'SP-{k:03}',x-12,y-12,z,24,24,top-z,
            Location='InAisle' if lower else 'Ceiling',DeflectorZ_mm=z)
    return items


def box(it):
    return [(v-w/2,v+w/2) for v,w in zip(it['center'],it['size'])]


def conflict(a,b,tol=2):
    return all(min(u[1],v[1])-max(u[0],v[0])>tol for u,v in zip(a,b))


def clearance(a,b):
    return max(max(u[0],v[0])-min(u[1],v[1]) for u,v in zip(a,b))


def collisions(items):
    b=list(map(box,items))
    return [(items[i]['tag'],items[j]['tag']) for i,j in itertools.combinations(range(len(b)),2)
            if conflict(b[i],b[j])]


def groupings(rows,reach):
    if not rows:
        yield []
        return
    for i in range(1,len(rows)+1):
        subset=rows[:i]
        if subset[-1]['y']-subset[0]['y']>2*reach:break
        for others in groupings(rows[i:],reach):yield [subset]+others


def station_plan(p,kind,items,w,d,z,feed,coverage,reach):
    """Minimum installed length among branch-and-spine groupings with a discrete lateral search."""
    rows=[dict(r) for r in p['rows']]
    ceiling=z>0
    wet=kind=='CHW'
    lower=p['perimeter']
    margin=60
    vx=max(w/2+margin,min(r['x'] for r in rows)/2)
    if wet:
        rows=[dict(x=lower['x'][0],y=lower['width'][1]/2,end=max(lower['x'])+lower['width'][0],
                   consumers=[x+lower['width'][0]/2 for x in lower['x']],gallery=True)]+rows
    if wet:
        for r in rows:
            if 'gallery' in r:continue
            r['consumers']=[it['center'][0] for it in items if it['kind']=='CRAH' and
                            it['properties'].get('Row')==r['name']]
    allowed=reach-margin
    def branch(group):
        ymin=max(w/2+margin,group[-1]['y']-allowed)
        ymax=min(p['height']-w/2-margin,group[0]['y']+allowed)
        if ymin>ymax:return
        target=sum(r['y'] for r in group)/len(group)
        best=None
        for y in [target]+[ymin+(ymax-ymin)*i/80 for i in range(81)]:
            if not ymin<=y<=ymax:continue
            stop=vx+w+margin
            for r in group:
                if not r.get('gallery'):
                    stop=max(stop,r['x']+coverage*(r['end']-r['x']))
                if wet:
                    for x in r.get('consumers',[]):
                        stop=max(stop,x-math.sqrt(max(0,allowed**2-(r['y']-y)**2)))
            stop=math.ceil(stop/10)*10
            if ceiling and any(abs(y-cy)<(w+p['tile'])/2+margin and cx-p['tile']/2<stop+margin
                               for cx,cy in p['columns']):continue
            # A pipe may not enter a distribution board's dedicated vertical prism.
            if wet and ceiling and any(it['kind']=='PDU' and box(it)[0][0]<stop+margin and
                                      abs(y-it['center'][1])<(w+it['size'][1])/2+margin for it in items):continue
            # If installed high enough to affect a head, prefer the central clear corridor.
            heads=[(x,hy) for x,hy,b in p['heads'] if not b and vx-w/2<x<stop+w/2]
            gap=min((abs(y-hy)-w/2 for x,hy in heads),default=p['tile']*4)
            if ceiling and (z+d/2>p['deflector']-p['standoff'] and gap<margin):continue
            risk=max(0,1.8*p['tile']-gap) if ceiling and p['deflector']-z-d/2<450 else 0
            merit=stop+abs(target-y)*.04+5*risk
            rec=(merit,y,stop)
            if best is None or rec<best:best=rec
        return best
    choices={}
    best=None
    for grouping in groupings(rows,allowed):
        picked=[]
        for group in grouping:
            idx=tuple(r['y'] for r in group)
            if idx not in choices:choices[idx]=branch(group)
            if not choices[idx]:break
            picked.append(choices[idx])
        if len(picked)!=len(grouping):continue
        ys=[v[1] for v in picked]+[feed]
        if min(abs(a-b) for a,b in itertools.combinations(ys,2))<w+5 and len(ys)>2:
            if any(abs(a-b)<w+5 for a,b in itertools.combinations(ys[:-1],2)):continue
        score=sum(q[0] for q in picked)+max(ys)-min(ys)
        if best is None or score<best[0]:best=(score,picked)
    if best is None:raise ValueError('no viable lateral grouping')
    branches=best[1]
    return segments_for(kind,w,d,z,feed,vx,branches)


def plan(p,kind,items,w,d,z,feed,coverage,reach):
    import spines
    vx,branches,length=spines.search(p,kind,items,w,d,z,feed,coverage,reach)
    segments=segments_for(kind,w,d,z,feed,vx,branches)
    if not math.isclose(sum(it['properties']['Length_mm'] for it in segments),length,abs_tol=.001):
        raise ValueError('length mismatch')
    return segments


def segments_for(kind,w,d,z,feed,vx,branches):
    ys=[q[1] for q in branches]+[feed]
    segments=[]
    def segment(x,y,x1,y1):
        i=len(segments)+1
        length=abs(x1-x)+abs(y1-y)
        along='X' if x1!=x else 'Y'
        size=[length,w,d] if along=='X' else [w,length,d]
        segments.append(dict(kind=kind,tag=f'{kind}-{i:03}',center=[(x+x1)/2,(y+y1)/2,z],
                             size=size,turn=False,properties=dict(Service=kind,Axis=along,
                             Length_mm=length,Width_mm=w,Height_mm=d,CenterZ_mm=z,
                             Zone='Overhead' if z>0 else 'Underfloor')))
    segment(vx,max(0,min(ys)-w/2),vx,max(ys)+w/2)
    segment(0,feed,vx-w/2,feed)
    for _,y,x in branches:segment(vx+w/2,y,x,y)
    return segments


def route(p,coverage=.86,reach=2500,planner=plan):
    items=geometry(p)
    tray_w,tray_h=p['tray']
    bus_w,bus_h=p['bus']
    water=max(p['od']+2*p['insulation'],p.get('jacket',0))
    min_top=-p['panel']-p['tray_allowance']-5
    tray_z=min_top-tray_h/2
    bus_z=p['headroom']+bus_h/2+6
    water_z=min_top-tray_h-30-water/2
    if water_z-water/2<p['slab']+15:raise ValueError('plenum depth')
    segments=[]
    for typ,w,h,z,feed in [('Tray',tray_w,tray_h,tray_z,p['power_entry']),
                     ('Busway',bus_w,bus_h,bus_z,p['power_entry']),
                     ('CHW',water,water,water_z,p['water_entry'])]:
        new=planner(p,typ,items,w,h,z,feed,coverage,reach)
        if typ=='CHW':
            for e in new:
                e['properties'].update(OuterDiameter_mm=p['od'],Insulation_mm=p['insulation'])
        segments+=new
    return items+segments


def check(p,items,reach=2500,threshold=.80):
    clashes=collisions(items)
    if clashes:raise ValueError('clash '+str(clashes[:6]))
    totals={}
    margin=math.inf
    for kind in ('Tray','CHW','Busway'):
        s=[e for e in items if e['kind']==kind]
        if not s:raise ValueError('missing service')
        for it in s:
            axis=it['properties']['Axis']
            if axis not in ('X','Y') or not all(math.isfinite(x) for x in it['center']+it['size']):
                raise ValueError('bad axis or coordinate')
            if min(it['size'])<=0 or not math.isclose(it['size'][axis=='Y'],
                      it['properties']['Length_mm'],abs_tol=.001):
                raise ValueError('inconsistent service length')
        b=list(map(box,s))
        feed=p['water_entry' if kind=='CHW' else 'power_entry']
        reached={i for i,a in enumerate(b) if a[0][0]<=1 and a[1][0]<=feed<=a[1][1]}
        for _ in range(len(b)):
            reached|={i for i,a in enumerate(b) if any(clearance(a,b[j])<.1 for j in reached)}
        if len(reached)!=len(s):raise ValueError('disconnected service')
        for row in p['rows']:
            span=row['end']-row['x']
            extent=max([0]+[min(row['end'],bb[0][1])-max(row['x'],bb[0][0]) for it,bb in zip(s,b)
                     if abs(it['center'][1]-row['y'])<=reach and it['properties']['Axis']=='X'])
            if span<=0 or extent/span<threshold-1.e-9:raise ValueError('insufficient coverage')
            margin=min(margin,extent/span)
        if kind=='CHW':
            for cooler in (i for i in items if i['kind']=='CRAH'):
                x,y=cooler['center'][:2]
                dist=min(math.hypot(max(0,x-x1,x0-x),max(0,y-y1,y0-y))
                         for ((x0,x1),(y0,y1),_) in b)
                if dist>reach:raise ValueError('cooler reach')
        for bb in b:
            (x0,x1),(y0,y1),_=bb
            dx,dy=p.get('recess',(0,0))
            if (min(x0,y0)<-1.e-6 or x1>p['width']+1.e-6 or y1>p['height']+1.e-6 or
                  (dx and dy and x1>p['width']-dx+1.e-6 and y1>p['height']-dy+1.e-6)):
                raise ValueError('route outside floor outline')
            if bb[2][0]<0 and (bb[2][1]>-p['panel'] or bb[2][0]<p['slab']):
                raise ValueError('plenum')
            if bb[2][0]>=0 and (bb[2][0]<p['headroom'] or bb[2][1]>p['soffit']):
                raise ValueError('overhead depth')
            for x,y,low in p['heads']:
                if bb[0][0]<=x<=bb[0][1] and bb[1][0]<=y<=bb[1][1]:
                    bottom=p['lower_head'] if low else p['deflector']
                    if bb[2][0]<bottom and bottom-bb[2][1]<p['standoff']:raise ValueError('sprinkler zone')
        totals[kind]=sum(it['properties']['Length_mm'] for it in s)
    sep=min(clearance(box(a),box(b)) for a in items if a['kind']=='Tray'
            for b in items if b['kind']=='Busway')
    if sep<p['separation']:raise ValueError('electrical spacing')
    return dict(lengths=totals,least_coverage=margin,separation=sep,count=len(items))



def taps(p,items):
    """Branch take-offs at the nearest projected load, with no fabricated drop through a floor."""
    for service in ('Tray','CHW','Busway'):
        candidates=[it for it in items if it['kind']==service and it['properties']['Axis']=='X'
                    and it['properties']['Length_mm']>=40 and box(it)[0][0]>1]
        targets=[it for it in items if it['kind']==('CRAH' if service=='CHW' else 'Rack')]
        if targets and not candidates:raise ValueError('no eligible take-off')
        groups={}
        for it in targets:
            x,y,z=it['center']
            def nearest(b):
                (lo,hi),_,_=box(b)
                xx=min(max(x,lo+20),hi-20)
                return math.hypot(x-xx,y-b['center'][1]),xx
            branch=min(candidates,key=nearest)
            dist,x0=nearest(branch)
            # Collect coincident take-offs into a shared multi-load connector.
            groups.setdefault((branch['tag'],round(x0)),[branch,[]])[1].append(it['tag'])
        for (tag,xx),(b,loads) in groups.items():
            y,z=b['center'][1:]
            r=b['size'][2]/2
            height=15 if z<0 else min(5,z-r-p['headroom'])
            if height<=0:raise ValueError('insufficient take-off clearance')
            center=[xx,y,z+(r+height/2)*(1 if z<0 else -1)]
            yield dict(kind='Tap',tag=tag+'-T'+str(xx),center=center,size=[16,16,height],turn=False,
                       properties=dict(Service=service,Branch=tag,Serves=', '.join(loads)))


def inspect_taps(items,connections,reach):
    """Reconstruct load assignments from the properties going to the IFC file."""
    catalog={it['tag']:it for it in items}
    if len(catalog)!=len(items):raise ValueError('repeated equipment tag')
    expected=Counter((k,it['tag']) for it in items for k in
             {'CRAH':('CHW',),'Rack':('Tray','Busway')}.get(it['kind'],()))
    found=Counter()
    far={}
    for tap in connections:
        props=tap['properties']
        branch=catalog.get(props['Branch'])
        service=props['Service']
        if not branch or branch['kind']!=service or branch['properties']['Axis']!='X' or (
              abs(clearance(box(tap),box(branch)))>.01):
            raise ValueError('unattached take-off')
        x,y,_=tap['center']
        for tag in props['Serves'].split(', '):
            if (service,tag) not in expected:raise ValueError('unexpected load assignment')
            found[service,tag]+=1
            x0,y0,_=catalog[tag]['center']
            far[service]=max(far.get(service,0),math.hypot(x0-x,y0-y))
    if found!=expected or far.get('CHW',0)>reach:raise ValueError('take-off coverage')
    return dict(connectors=len(connections),load_assignments=sum(found.values()),
                maximum_plan_offset_mm=far)


def coordinated(p,coverage,reach,planner):
    items=route(p,coverage,reach,planner)
    stats=check(p,items,reach,coverage)
    connections=list(taps(p,items))
    stats['terminals']=inspect_taps(items,connections,reach)
    if collisions(items+connections):raise ValueError('conflict at a take-off')
    from laterals import lower
    stats['relaxed_minimum_mm']={kind:lower(p['rows'],coverage,reach,
                                p['water_entry' if kind=='CHW' else 'power_entry'])
                                for kind in stats['lengths']}
    if any(v>stats['lengths'][k]+.001 for k,v in stats['relaxed_minimum_mm'].items()):
        raise ValueError('inconsistent routing bound')
    stats['planning_coverage']=coverage
    stats['routing_method']=planner.__name__
    return items,connections,stats


def design(p,threshold=.80,reach=2500):
    coverage=min(1.,threshold+.06)
    try:
        items,connections,stats=coordinated(p,coverage,reach,plan)
    except ValueError:
        if len(p['rows'])>14:raise
        items,connections,stats=coordinated(p,coverage,reach,station_plan)
    w,h,t=p['width'],p['height'],p['panel']
    dx,dy=p['recess']
    ring=[(0,0),(w,0)]+([(w,h-dy),(w-dx,h-dy),(w-dx,h)] if dx and dy else [(w,h)])+[(0,h)]
    floor=dict(kind='AccessFloor',tag='Access floor',center=[0,0,-t/2],size=[w,h,t],turn=False,
               outline=ring,properties=dict(Tile_mm=p['tile'],PlenumDepth_mm=-p['slab']))
    all_objects=items+connections
    longest=max(it['properties']['Length_mm'] for it in items if it['kind']=='Busway')
    record={
        'A-101':f"Plan {w} × {h} mm. Recess {dx} × {dy} mm. Grid tile {p['tile']} mm. Column axes from grid chain.",
        'A-301':f"Minimum headroom {p['headroom']} mm. Slab datum {p['slab']} mm, access panel {t} mm, "
                f"soffit {p['soffit']} mm. Reserved {p['tray_allowance']} mm above tray.",
        'A-601':{r['name']:dict(cabinets=r['qty'],depth_mm=r['depth'],height_mm=r['h'],ru=r['ru'],
                          first_x_mm=r['x'],axis_y_mm=r['y'],pdu_front_flush=True) for r in p['rows']},
        'A-602':dict(aisles=p['cac'],tray_mm=p['tray'],busway_mm=p['bus']),
        'M-101':dict(entry_mm=p['water_entry'],pipe_OD_mm=p['od'],minimum_radial_insulation_mm=p['insulation'],
                collision_diameter_mm=max(p['od']+2*p['insulation'],p.get('jacket',0)),
                gallery_mm=p['perimeter']['width'],gallery_height_mm=p['perimeter']['h']),
        'E-101':dict(entry_mm=p['power_entry'],required_separation_mm=p['separation'],
                achieved_mm=stats['separation'],pdu_mm=p['power']['width'],pdu_front_mm=p['power']['front'],
                support_limit_mm=p['span'],max_unbracketed_model_span_mm=longest,
                detail='Busway supports left for detailing. Water in plenum, outside the overhead electrical prism.'),
        'F-101':dict(upper_mm=p['deflector'],lower_mm=p['lower_head'],standoff_mm=p['standoff'],
                     quantity=len(p['heads'])),
        'terminals':'Branch take-off positions only. Connections downstream of the taps remain for detailed coordination.',
        'replay':stats}
    return dict(items=all_objects,floor=floor,reconcile=record),stats


def script(design,model_path='output/model.ifc',ledger='reconciliation.json'):
    import json
    from pathlib import Path
    source=Path(__file__).with_name('ifc_issue.py').read_text(encoding='utf8')
    from briefpaths import clean
    if (not clean(model_path) or not model_path.startswith('output/') or
            not clean(ledger) or '/' in ledger):raise ValueError('generator names')
    source=source.replace("'output/model.ifc'",repr(model_path)).replace("'reconciliation.json'",repr(ledger))
    data=json.dumps(design,ensure_ascii=True,separators=(',',':'),allow_nan=False)
    return ('DATA='+repr(data)+'\n'+source).encode('utf-8')
