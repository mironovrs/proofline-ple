"""Rectangular campus planner for program / survey / IFC exchanges.

Work in metres. Search permutations, floor plates, buffers and a straight
access spine. Admit only geometrically checked candidates. Noise uses
distance to *each* source, finite height screens and logarithmic summation.
Heuristics are restricted to a rectangular parcel with a southern frontage.
"""
from dataclasses import dataclass
from itertools import permutations
import math
import random
import re
from step_writer import Model


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    X: float
    Y: float

    @property
    def area(self):
        return (self.X-self.x)*(self.Y-self.y)

    @property
    def center(self):
        return ((self.x+self.X)/2,(self.y+self.Y)/2)

    @property
    def vertices(self):
        return [(self.x,self.y),(self.X,self.y),(self.X,self.Y),(self.x,self.Y)]

    def inset(self, d):
        return Rect(self.x+d,self.y+d,self.X-d,self.Y-d)

    def distance(self, b):
        return math.hypot(max(self.x-b.X,b.x-self.X,0), max(self.y-b.Y,b.y-self.Y,0))

    def contains(self, b):
        return self.x<=b.x<b.X<=self.X and self.y<=b.y<b.Y<=self.Y

    def clip(self, a, b):
        # Parametric slab clipping. Treat tangency as a crossing.
        lo,hi=0.,1.
        for start,end,small,big in zip(a,b,[self.x,self.y],[self.X,self.Y]):
            delta=end-start
            if abs(delta)<1e-10:
                if not small<=start<=big:
                    return None
                continue
            ta,tb=(small-start)/delta,(big-start)/delta
            lo,hi=max(lo,min(ta,tb)),min(hi,max(ta,tb))
            if lo>hi:
                return None
        return lo,hi


def bounds(points):
    xs,ys=zip(*points)
    return Rect(min(xs),min(ys),max(xs),max(ys))


def parse_limits(text):
    text=re.sub(r'(?<=\d),(?=\d{3}\b)','',text)
    text=' '.join(text.split())
    def numbers(pattern):
        return [float(s) for s in re.findall(pattern,text,flags=re.I)]
    def val(pattern,default):
        return min(numbers(pattern) or [default])
    height=val(r'(?:exceed|maximum height (?:of|is)) ([\d.]+) m in height',12)
    return {
        'setback':val(r'set back (?:not less than |at least )?([\d.]+) m',0),
        'height':height,
        'access':val(r'(?:occupied and hazardous-use structures|apparatus access)[^:]{0,20}: within ([\d.]+) m',10),
        'separation':val(r'(?:generation; fuel storage|fuel storage)\): ([\d.]+) m to any occupied',0),
        'retention':val(r'surface area of (?:not less than |at least )?([\d.]+) percent',15)/100,
        'noise':val(r'exceed ([\d.]+) dB',math.inf),
        'coverage':val(r'shall not exceed ([\d.]+) percent of the gross lot',100)/100,
        'cost':val(r'roadway length in metres, shall not exceed ([\d]+(?:\.\d+)?)',math.inf),
        'initial':val(r'phase 1 roadway length(?: \([^)]*\))? (?:shall not exceed|capped at) ([\d]+(?:\.\d+)?)',math.inf),
    }


def blocked(origin,z,receiver,eye,others):
    for rect,h in others:
        interval=rect.inset(.05).clip(origin,receiver)
        if interval:
            a,b=interval
            if min(z+(eye-z)*t for t in (a,b)) < h-.05:
                return True
    return False


def sound(sources,obstacles,receiver,eye=1.5):
    energy=0.
    for name,power in sources.items():
        rect,height=obstacles[name]
        z=max(2.,height)
        origin=rect.center
        d=math.hypot(math.dist(origin,receiver),z-eye)
        shadow=blocked(origin,z,receiver,eye,(item for k,item in obstacles.items() if k!=name))
        level=power-20*math.log10(max(.01,d))-11-10*shadow
        energy+=10**(level/10)
    return 10*math.log10(energy) if energy else -math.inf


def free_segments(start,end,blocked_intervals):
    x=start
    for lo,hi in sorted(blocked_intervals):
        if lo>x:
            yield x,min(lo,end)
        x=max(x,hi)
        if x>=end:
            return
    if end>x:
        yield x,end


def length(polyline):
    return sum(math.dist(x,y) for x,y in zip(polyline,polyline[1:]))


def design(data,budget=1800,seed=91,review=None):
    site=data['site']
    source=next(e['point'] for e in site['utility_entries'] if e['kind']=='power')
    parcel=bounds(site['parcel'])
    if set(map(tuple,site['parcel']))!=set(parcel.vertices):
        raise ValueError('rectangular survey required')
    if not any(site['parcel'][i][1]==site['parcel'][(i+1)%4][1]==parcel.y for i in site['frontage_edge']):
        raise ValueError('unsupported frontage')
    p={item['id']:item for item in data['program']}
    if len(p)!=len(data['program']) or not 1<=len(p)<=10:
        raise ValueError('a row with a unique ID is required for each asset')
    def typed(kind):
        return [k for k in p if p[k]['type']==kind]
    halls=typed('data_hall')
    bus,=typed('substation')
    basins=typed('stormwater_retention')
    screens=typed('berm')
    utilities=basins+screens
    hazards=typed('generator_yard')+typed('fuel_storage')
    solids=[k for k in p if k not in utilities]
    if len(hazards)>1 or len(basins)>1 or len(screens)>1 or len(solids)>7:
        raise ValueError('use wider layout search')
    priority={k:int(p[k].get('phase',1)) for k in p}
    phases=sorted(set(priority.values()))
    receivers=[s['point'] for s in site.get('receptors',[])]
    rules=parse_limits(data['brief_document'])
    if review:
        for key,value in review.items():
            if key in rules and not math.isfinite(rules[key]) and 0<value<1e6:
                rules[key]=value
    weight=data.get('objective',{}).get('weights',{})
    w_mv,w_road=weight.get('mv_cable_length',1),weight.get('road_length',1)
    setback=rules['setback']+.35
    zone=parcel.inset(setback)
    forbidden=[bounds(o['polygon']).inset(-o.get('buffer_m',0)-.3) for o in site.get('exclusions',[])]
    road_width=6.5
    half=road_width/2
    roads_y=max([zone.y]+[o.Y for o in forbidden])+half+.75
    shelf_y=roads_y+half+.85
    shelf_depth=zone.Y-shelf_y
    if shelf_depth<4:
        raise ValueError('no deep shelf')
    cuts=[(r.x-half-1,r.X+half+1) for r in forbidden]
    spines=[(l,r) for l,r in free_segments(parcel.x+half+1,parcel.X-half-1,cuts) if r-l>1]
    if not spines:
        raise ValueError('no straight access spine')
    area={k:float(p[k]['min_area_m2']) for k in p}
    floors={k:max(1,math.ceil(p[k].get('min_gfa_m2',0)/area[k])) for k in p}
    pitch=(review or {}).get('floor',None)
    if not pitch or not 3.2<=pitch<=5.5:
        pitch=4.5
    def elevation(k):
        if k in basins:return 0.
        if k in screens:return 6.
        if k in hazards:return 3.6
        if k in halls:return min(pitch*floors[k],rules['height']-.2)
        return min(5.4,rules['height']-.2)
    heights={k:elevation(k) for k in p}
    rng=random.Random(seed)
    orders=[order for order in permutations(solids) if not hazards or order[-1] in hazards or order[0] in hazards]
    rng.shuffle(orders)
    candidates=0
    best=None
    for i in range(budget):
        order=orders[i%len(orders)]
        xsp=rng.uniform(*rng.choice(spines))
        layout={}
        slots=[]
        widths=0.
        last=None
        for k in order:
            max_ratio=min(2.35,p[k].get('aspect_max',2.4)*.97)
            base=math.sqrt(area[k])
            depth=min(shelf_depth,base*rng.uniform(1.,math.sqrt(max_ratio)))
            if k in halls:
                depth=min(shelf_depth,base)*rng.uniform(.91,1.)
            depth=math.floor(depth*10)/10
            width=math.ceil((area[k]+1.)*10/depth)/10
            if max(width/depth,depth/width)>max_ratio+.001:
                break
            gap=(rules['separation']+.7 if k in hazards or last in hazards else rng.uniform(1.,3.)) if last else 0
            offset=rng.uniform(0,max(0,min(shelf_depth-depth,rules['access']-half-3)))
            slots.append((k,widths+gap,width,depth,offset))
            widths+=gap+width
            last=k
        if len(slots)!=len(order) or widths>=zone.X-zone.x:
            continue
        x0=rng.uniform(zone.x,zone.X-widths)
        for k,start,w,d,offset in slots:
            x,y=round(x0+start,4),round(shelf_y+offset,4)
            layout[k]=Rect(x,y,round(x+w,4),round(y+d,4))
        left=layout[order[0]].X
        right=layout[order[-1]].x
        lane_left=min(xsp,left+rng.uniform(0,5))
        lane_right=max(xsp,right-rng.uniform(0,5))
        road=[[xsp,parcel.y],[xsp,roads_y]]
        paths=[road]
        for x in (lane_left,lane_right):
            if abs(x-xsp)>.6:
                paths.append([road[-1],[x,roads_y]])
        road_len=sum(map(length,paths))
        roof=sum(layout[k].area for k in solids)
        if basins:
            key=basins[0]
            target=max(area[key],rules['retention']*(roof+(road_len+road_width*len(paths))*road_width)*1.12)
            clear_y=min([r.y for r in forbidden]+[roads_y-half])-parcel.y-2.
            if clear_y<2:continue
            d=min(clear_y,math.sqrt(target))
            w=math.ceil(target/d)
            lo,hi=max([(parcel.x+1,xsp-half-1),(xsp+half+1,parcel.X-1)],key=lambda pair:pair[1]-pair[0])
            if hi-lo<w:continue
            xx=lo+(hi-lo-w)/2
            layout[key]=Rect(xx,parcel.y+1,xx+w,parcel.y+1+d)
        if screens:
            key=screens[0]
            side=1 if (not hazards or layout[hazards[0]].center[0]>xsp) else -1
            lo,hi=(xsp+half+1,parcel.X-1) if side==1 else (parcel.x+1,xsp-half-1)
            ytop=roads_y-half-1.
            h= max(3.0,(area[key]+1)/max(1.,hi-lo))
            # Exclusions project into forbidden horizontal intervals at this elevation.
            ranges=[(r.x,r.X) for r in forbidden if r.Y>=ytop-h]
            choices=[(b-a,a,b) for a,b in free_segments(lo,hi,ranges) if b-a>1]
            if not choices:continue
            width,lo,hi=max(choices)
            h=max(h,(area[key]+1)/width)
            layout[key]=Rect(lo,ytop-h,hi,ytop)
        if any(not parcel.contains(layout[k]) or any(b.distance(layout[k])<=0 for b in forbidden) for k in utilities):
            continue
        if any(layout[k].distance(layout[j])<=0 for k in utilities for j in layout if j!=k):continue
        networks=[dict(id='access'+str(n),type='road',width_m=road_width,phase=phases[0],geom=path)
                  for n,path in enumerate(paths)]
        edges=[]
        station=layout[bus]
        # Bring the utility and feeders to distinct points on the front face.
        drops=[(source,'GRID',bus,'utility_feed',priority[bus])]
        for k in halls:
            target=layout[k]
            drops.append(([station.center[0],station.y-.5],bus,k,'power_feed',priority[k]))
        for a,u,v,typ,phase in drops:
            end=layout[v]
            b=[end.center[0],end.y]
            mid_y=roads_y+min(1.5,len(edges)*.6)
            if u=='GRID':
                route=[a,b]
            else:
                route=[a,[a[0],mid_y],[b[0],mid_y],b]
                # Feeders crossing common ground may share a duct, but
                # use a separate circuit and geometric route for each.
                if abs(a[0]-b[0])<.6:route=[a,b]
            name='feeder'+str(len(edges))
            networks.append(dict(id=name,type='mv_power',width_m=0.,phase=phase,geom=route))
            edges.append(dict(u=u,v=v,type=typ,via=name))
        payload={'networks':networks,'graph':{'nodes':list(p)+['GRID'],'edges':edges}}
        bad=[]
        if roof/parcel.area>rules['coverage']:bad.append('coverage')
        if any(not zone.contains(layout[k]) for k in solids):bad.append('setback')
        if any(min(bounds(path).distance(layout[k]) for path in paths)>rules['access'] for k in solids):bad.append('access')
        if any(min(math.dist(a,b) for a,b in zip(n['geom'],n['geom'][1:]))<.5 for n in networks):continue
        if any(layout[k].inset(-.02).clip(a,b) for n in networks if n['type']=='mv_power'
               for a,b in zip(n['geom'],n['geom'][1:]) for k in solids if priority[k]!=n['phase']
               and not (k==bus and a[1]==station.y and a[0]==station.center[0])):continue
        costs=[]
        peak=-math.inf
        for phase in phases:
            cost=sum(length(n['geom'])*(w_mv if n['type']=='mv_power' else w_road)
                     for n in networks if n['phase']<=phase)
            costs.append(cost)
            if cost>(rules['initial'] if phase==phases[0] else rules['cost']):bad.append('cost')
            obstacles={k:(r,heights[k]) for k,r in layout.items() if priority[k]<=phase and k not in basins}
            sources={k:p[k]['sound_power_db'] for k in obstacles if 'sound_power_db' in p[k]}
            for rec in receivers:
                peak=max(peak,sound(sources,obstacles,rec))
                for k in hazards:
                    if k in obstacles and not blocked(layout[k].center,heights[k],rec,1.7,
                                [v for j,v in obstacles.items() if j!=k]):
                        bad.append('screen')
        if peak>rules['noise']-.2:bad.append('sound')
        candidates+=1
        key=(len(set(bad)),max(0.,peak-rules['noise']+.2),costs[-1],costs[0])
        if best is None or key<best[0]:
            best=(key,layout,payload,costs,peak,sorted(set(bad)))
    if not best:
        raise ValueError('no layout found in parametric family')
    _,layout,payload,costs,peak,bad=best
    model=Model(str(data['id']))
    for k,item in p.items():
        model.building(k,item['type'],priority[k],layout[k].vertices,heights[k],floors[k])
    return model.finish(payload),dict(candidates=candidates,attempts=budget,seed=seed,
             costs=costs,peak_db=peak,flags=bad,limits=rules,
             rectangles={k:list(vars(r).values()) for k,r in layout.items()},network=payload)
