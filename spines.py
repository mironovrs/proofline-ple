"""Generate and screen a finite family of orthogonal branch-and-spine designs."""
from math import ceil,sqrt,isfinite
from laterals import Offer,optimize


def loads(p,items,wet):
    layout=[dict(r) for r in p['rows']]
    if wet:
        boundary=p['perimeter']
        dx,dy=boundary['width']
        if boundary['x']:
            layout.append(dict(y=dy/2,targets=[x+dx/2 for x in boundary['x']],gallery=True))
        for r in layout:
            if not r.get('gallery'):
                r['targets']=[it['center'][0] for it in items if it['kind']=='CRAH'
                              and it['properties'].get('Row')==r['name']]
    return sorted(layout,key=lambda r:r['y'])


def search(p,kind,items,w,d,z,feed,coverage,reach,grid=80,buffer=60.):
    wet=kind=='CHW'
    overhead=z>0
    rows=loads(p,items,wet)
    if not (1<=len(rows)<=90 and 0<coverage<=1 and 0<buffer<reach and 1<=grid<=180
            and min(w,d)>0 and w/2<=feed<=p['height']-w/2):
        raise ValueError('unsupported coordination envelope')
    room=p['height']
    tile=p['tile']
    R=reach-buffer
    first=min(r['x'] for r in p['rows'])
    lbound=w/2+buffer
    ubound=first-w/2-buffer
    if lbound>ubound:raise ValueError('insufficient entry aisle')
    # A finite search, not a continuous global optimum. Never move a spine
    # inside the occupied row to shorten the length billed on a branch.
    original=max(lbound,min(ubound,first/2))
    deflector=p['deflector']
    low_clearance=overhead and deflector-z-d/2<450
    locations={original,lbound,ubound,(ubound+lbound)/2}
    if low_clearance:
        # Keep the inlet corridor fixed. Validate the feed and spine too.
        locations={original}
    sprinklers=[(x,y) for x,y,b in p['heads'] if not b]
    heads=sprinklers if overhead and z+d/2>deflector-p['standoff'] else []
    obstacles=[]
    if overhead:
        obstacles.extend((x-tile/2,x+tile/2,y-tile/2,y+tile/2) for x,y in p['columns'])
        if wet:
            for item in items:
                if item['kind']!='PDU':continue
                x,y,_=item['center']
                a,b,_=item['size']
                obstacles.append((x-a/2,x+a/2,y-b/2,y+b/2))
    dx,dy=p.get('recess',(0,0))
    if dx and dy:obstacles.append((p['width']-dx,p['width'],room-dy,room))

    def clear(x0,x1,y0,y1):
        for a,b,c,e in obstacles:
            if max(a-x1,x0-b,c-y1,y0-e)<buffer-1.e-7:return False
        return all(max(x-x1,x0-x,y-y1,y0-y)>=buffer-1.e-7 for x,y in heads)

    def proposals(vx):
        start=vx+w/2
        # A feasible lateral on the far side of a blocked spine is not an
        # offer. Check this before pruning dominated prefixes at that y.
        bottom,top=w/2+buffer,room-w/2-buffer
        for a,b,c,e in obstacles+[(x,x,y,y) for x,y in heads]:
            if max(a-start,vx-w/2-b)>=buffer-1.e-7:continue
            if e<feed:bottom=max(bottom,e+w/2+buffer)
            elif c>feed:top=min(top,c-w/2-buffer)
            else:return
        if not bottom<=feed<=top:return
        for i in range(len(rows)):
            for j in range(i+1,len(rows)+1):
                group=rows[i:j]
                if group[-1]['y']-group[0]['y']>2*R:break
                lo=max(bottom,group[-1]['y']-R)
                hi=min(top,group[0]['y']+R)
                if lo>hi:continue
                target=sum(r['y'] for r in group)/len(group)
                # Retain exact endpoints, feed and obstacle boundaries in
                # addition to the drawing grid. A narrow corridor can fall
                # between two consecutive grid samples.
                levels={lo,hi,feed,target,*[r['y'] for r in group]}
                levels.update(lo+(hi-lo)*k/grid for k in range(1,grid))
                levels.update(v for a,b,c,e in obstacles
                             for v in (c-w/2-buffer,e+w/2+buffer) if lo<=v<=hi)
                levels.update(v for x,y in heads for v in (y-w/2-buffer,y+w/2+buffer) if lo<=v<=hi)
                fixed=max([start+buffer]+[r['x']+coverage*(r['end']-r['x'])
                          for r in group if not r.get('gallery')])
                for y in sorted(levels):
                    if not lo<=y<=hi:continue
                    stop=fixed
                    valid=True
                    for r in group:
                        if not r.get('targets'):continue
                        span=sqrt(max(0.,R*R-(y-r['y'])**2))
                        if start>min(r['targets'])+span+1.e-7:
                            valid=False
                            break
                        stop=max(stop,max(r['targets'])-span)
                    if not valid:continue
                    stop=ceil(stop/10)*10.
                    if stop>p['width'] or not clear(start,stop,y-w/2,y+w/2):continue
                    penalty=0.
                    if low_clearance:
                        gap=min((abs(y-y0)-w/2 for x0,y0 in sprinklers if vx-w/2<x0<stop+w/2),default=2*tile)
                        penalty=5*max(0.,1.8*tile-gap)
                    yield Offer(i,j,y,stop-start,penalty,abs(y-target))

    best=None
    for vx in sorted(locations):
        if not clear(0,vx-w/2,feed-w/2,feed+w/2):continue
        choice=optimize(len(rows),proposals(vx),feed,w+5)
        if not choice:continue
        score,real,count,drift,group=choice
        lower=min(feed,group[0].y)-w/2
        upper=max(feed,group[-1].y)+w/2
        if not clear(vx-w/2,vx+w/2,lower,upper):continue
        fixed=vx-w/2+w
        value=(score+fixed,real+fixed,count,drift,vx,group)
        if best is None or value<best:best=value
    if not best:raise ValueError('no viable lateral grouping')
    score,real,count,drift,vx,group=best
    if not isfinite(real):raise ValueError('bad spine length')
    branches=[(v.penalty,v.y,v.length+vx+w/2) for v in group]
    return vx,branches,real
