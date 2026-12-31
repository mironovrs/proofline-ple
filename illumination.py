"""Quadrant-symmetric Type C LM-63 and rectangular area work-plane integration."""
import math
import re
from collections import defaultdict
from functools import lru_cache
from types import SimpleNamespace
import numpy as np
from recordset import numeric,lookup,plain
from power_study import active_revision


class Candela:
    def __init__(self,src):
        body=re.split(r'TILT\s*=\s*NONE\s+',src,flags=re.I)
        if len(body)!=2:raise ValueError('unsupported tilt')
        x=np.array([float(t) for t in body[1].replace(',',' ').split()])
        v,h=map(int,x[3:5])
        if x[5]!=1 or len(x)!=13+v+h+v*h:raise ValueError('photometric type or length')
        self.lossless=x[1]*x[0]
        self.watts=x[12]
        self.theta=x[13:13+v]
        self.angles=x[13+v:13+v+h]
        self.grid=x[13+v+h:].reshape(h,v)*x[2]
        if (min(self.theta)!=0 or max(self.theta)!=90 or not np.all(np.diff(self.theta)>0)
                or min(self.angles)!=0 or not np.all(np.diff(self.angles)>0) or (h>1 and self.angles[-1]!=90)):
            raise ValueError('unsupported photometry')
        means=(self.grid[0] if h==1 else np.trapezoid(self.grid,self.angles,axis=0)/np.ptp(self.angles))
        self.flux=float(math.pi*np.dot(means[:-1]+means[1:],-np.diff(np.cos(np.radians(self.theta)))))

    def intensity(self,theta,phi):
        angles=np.abs(phi)%180
        angles=np.minimum(angles,180-angles)
        # Interpolate in the two measured planes and then between planes.
        v=np.clip(np.searchsorted(self.theta,theta),1,len(self.theta)-1)
        alpha=(theta-self.theta[v-1])/(self.theta[v]-self.theta[v-1])
        def val(h):
            return (1-alpha)*self.grid[h,v-1]+alpha*self.grid[h,v]
        if len(self.angles)==1:
            raw=val(0)
        else:
            h=np.clip(np.searchsorted(self.angles,angles),1,len(self.angles)-1)
            frac=(angles-self.angles[h-1])/(self.angles[h]-self.angles[h-1])
            raw=(1-frac)*val(h-1)+frac*val(h)
        return np.where((theta>=0)&(theta<90),raw,0.)


def direct(xy,h,targets,lamp):
    """Sum incidence-weighted intensity in feet. Split along calculation points for large rooms."""
    values=[]
    if h<=0:raise ValueError('work plane above source')
    for batch in np.array_split(targets,max(1,math.ceil(len(targets)*len(xy)/100000))):
        x,y=np.abs(batch[:,None,:]-xy[None,:,:]).transpose(2,0,1)
        rr=x*x+y*y
        theta=np.degrees(np.arctan2(np.sqrt(rr),h))
        phi=np.degrees(np.arctan2(y,x))
        cd=lamp.intensity(theta,phi)
        values.append((cd*h/(rr+h*h)**1.5).sum(axis=1))
    return np.concatenate(values)


def relayout(n,width,depth):
    cols=min(n,max(1,math.floor(math.sqrt(n*width/depth)+.5)))
    rows=math.ceil(n/cols)
    idx=np.arange(n)
    return np.column_stack((width*(idx%cols+.5)/cols,depth*(idx//cols+.5)/rows))


def room_score(space,lamp,positions):
    area=space.width*space.depth
    wall=2*space.height*(space.width+space.depth)
    ceiling,walls,floor=space.reflectance
    rho=((ceiling+floor)*area+walls*wall)/(2*area+wall)
    if not 0<=rho<1:raise ValueError('reflectance')
    points=direct(positions,space.mount-space.plane,space.grid,lamp)*space.llf
    total=lamp.flux*len(positions)*space.llf
    returned=max(0,total-points.mean()*area)*rho/((1-rho)*(2*area+wall))
    avg=float(points.mean()+returned)
    minimum=float(points.min()+returned)
    return dict(space=space.id,luminaire_type=space.kind,quantity=len(positions),
                avg_maintained_fc=avg,min_fc=minimum,uniformity=avg/minimum,lpd_w_ft2=lamp.watts*len(positions)/area,
                target_fc=space.target,uniformity_limit=space.max_uniformity,application=space.usage,
                modeled_quantity=len(space.original),floor_ft2=area,watts=lamp.watts*len(positions),
                emitted_lm=lamp.flux,direct_fc=float(points.mean()),reflected_fc=float(returned),grid_points=len(points))


def classify(usage,targets):
    keys=[('private|enclosed','enclosed'),('open.*office|office.*open','open plan'),
          ('class|training','training'),('conference|meeting','conference'),
          ('communication','communications'),('lobby|entrance|staff duty','lobby'),
          ('break|kitchen','break room'),('electrical','electrical'),('equipment|mechanical','mechanical'),
          ('corridor|circulation','corridor'),('toilet|locker','toilet'),('janitor','janitor'),('storage','storage')]
    for pat,word in keys:
        if re.search(pat,usage,re.I):
            return next((a,b) for title,(a,b) in targets.items() if word in title.lower())
    raise ValueError('missing application for '+usage)


def spaces(p):
    from ifcopenshell.util.placement import get_local_placement,get_axis2placement
    from ifcopenshell.util.unit import calculate_unit_scale
    scale=calculate_unit_scale(p.model)/.3048
    finishes={str(q[0]):list(map(float,q[-3:])) for q in p.rec.book('A-601')['A-601'][1:]}
    source=p.rec.text('^IES-')
    targets={plain(k):(float(a),float(b)) for k,a,b in re.findall(r'(?m)^([a-zA-Z ,()/-]+(?:\n[a-zA-Z ,()/-]+)*)\s+(\d+) (\d+)$',
                                  source.split('11.6 Interior')[-1].split('11.7 Interior')[0])}
    p.allowance=numeric(r'must not exceed ([\d.]+) watts per square foot',p.installation)
    p.tol=numeric(r'margin of error applied to each target is (\d+)',p.solar)/100
    plane=numeric(r'plane ([\d.]+) feet above',p.solar)
    llf=numeric(r'loss factor used for every .*? is ([\d.]+)\.',p.solar)
    roomlist={}
    for o in p.model.by_type('IfcSpace'):
        solid=o.Representation.Representations[0].Items[0]
        shape=solid.SweptArea
        if not shape.is_a('IfcRectangleProfileDef'):raise ValueError('nonrectangular space')
        transform=get_local_placement(o.ObjectPlacement)@get_axis2placement(solid.Position)
        if not np.allclose(transform[:3,:3],np.eye(3)):raise ValueError('room rotation')
        center=transform[:3,3]*scale
        center[:2]+=np.array(shape.Position.Location.Coordinates)*scale
        w,d,h=[round(u*scale,5) for u in (shape.XDim,shape.YDim,solid.Depth)]
        corner=center-np.array([w/2,d/2,0])
        usage=o.LongName
        target,uniformity=classify(usage,targets)
        nx,ny=max(1,math.floor(w)),max(1,math.floor(d))
        xx,yy=np.meshgrid(np.arange(nx)+.5,np.arange(ny)+.5)
        roomlist[o.Name]=SimpleNamespace(id=o.Name,width=w,depth=d,height=h,plane=plane,llf=llf,
            usage=usage,reflectance=finishes[o.Name],origin=corner,grid=np.column_stack((xx.flat,yy.flat)),
            target=target,max_uniformity=uniformity,fixtures=[])
    for o in p.model.by_type('IfcLightFixture'):
        pos=get_local_placement(o.ObjectPlacement)[:3,3]*scale
        inside=[]
        for r in roomlist.values():
            x,y,z=pos-r.origin
            if 0<=x<r.width and 0<=y<r.depth and 0<z<=r.height+1.e-5:inside.append((r,x,y,z))
        if len(inside)!=1:raise ValueError('ambiguous light placement')
        r,x,y,z=inside[0]
        r.fixtures.append((x,y,z,o.ObjectType))
    for r in roomlist.values():
        kinds={a[3] for a in r.fixtures}
        levels={round(a[2],5) for a in r.fixtures}
        if len(kinds)!=1 or len(levels)!=1:raise ValueError('fixture type or mounting')
        r.original=np.array([t[:2] for t in r.fixtures])
        r.mount=levels.pop()
        r.kind=kinds.pop()
    return roomlist


def design(p):
    rooms=spaces(p)
    schedule=p.rec.book('E-501')['Luminaires'][1:]
    p.lamps={s[0]:Candela(p.rec.text(re.escape(s[10].split('/')[-1])+'$')) for s in schedule
             if s[0] in {r.kind for r in rooms.values()}}
    for row in schedule:
        if row[0] in p.lamps and abs(float(row[4])-p.lamps[row[0]].watts)>.01:
            raise ValueError('photometry wattage')
    p.lights=[]
    cache={}
    for name,r in rooms.items():
        lamp=p.lamps[r.kind]
        def ok(q):
            return q['avg_maintained_fc']>=r.target*(1-p.tol) and q['uniformity']<=r.max_uniformity*(1+p.tol)
        original=room_score(r,lamp,r.original)
        result=None
        for n in range(1,4*len(r.original)+25):
            if n==len(r.original):
                row=original
            else:
                key=(r.kind,r.width,r.depth,r.height,r.mount,tuple(r.reflectance),n)
                if key not in cache:cache[key]=room_score(r,lamp,relayout(n,r.width,r.depth))
                row=dict(cache[key],space=name,application=r.usage,target_fc=r.target,
                         uniformity_limit=r.max_uniformity,modeled_quantity=len(r.original))
            if ok(row):
                result=row
                break
        if not result:raise ValueError('no lighting layout')
        if not ok(original):
            p.findings.append((p.rec.one(r'\.ifc$').name,'Space '+str(name)+' / '+r.usage,
                f'At {len(r.original)} {r.kind} fixtures the computed average is {original["avg_maintained_fc"]:.2f} fc '
                f'and avg/min is {original["uniformity"]:.3f}. Limits with margin are '
                f'{r.target*(1-p.tol):g} fc minimum and {r.max_uniformity*(1+p.tol):g} maximum.',
                f'Revise to {result["quantity"]} of {r.kind} and relay out per PCB §8. '
                'Clear the revision with the Contracting Officer.'))
        p.lights.append(result)
    p.watts=sum(row['watts'] for row in p.lights)
    p.area=sum(row['floor_ft2'] for row in p.lights)
    p.lpd=p.watts/p.area
    p.original_lpd=sum(p.lamps[row['luminaire_type']].watts*row['modeled_quantity'] for row in p.lights)/p.area
    if p.original_lpd>p.allowance:
        p.findings.append((p.rec.one(r'\.ifc$').name,'Whole building / interior lighting',
          f'Original connected density {p.original_lpd:.5f} W/ft2 exceeds {p.allowance:g} W/ft2.',
          f'Use the Photometric space schedule and PCB §8 for changes. Revised density {p.lpd:.5f} W/ft2.'))
    return p.lights
