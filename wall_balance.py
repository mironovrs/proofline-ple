"""Static audit of the exported line loads, support reactions and pure couples.

Integrate each band from its end elevations. For a uniform load on a
straight side use its midpoint. Tangential support reactions on one line
share a moment arm. Only their sign needs the signed calculation record,
because the issued schedule uses absolute values.
"""
import math
from types import SimpleNamespace


def band(bot,top,deck,width,pressure):
    if not 0<=bot<=top or min(width,deck)<=0 or not math.isfinite(pressure):
        raise ValueError('invalid loading band')
    applied=pressure*width*(top-bot)
    bearing=pressure*width*(top*top-bot*bot)/(2*deck)
    return bearing,applied-bearing


def check(lines,supports,e,width,depth,axis):
    """line = (x, y, fx, fy). External loads and outgoing actions are in the same frame."""
    def reduce(items):
        return (math.fsum(item[2] for item in items),math.fsum(item[3] for item in items),
                math.fsum(x*fy-y*fx for x,y,fx,fy in items))
    f,g=reduce(lines),reduce(supports)
    couple=e*(width if axis==1 else depth)*abs(f[axis])
    return f[0]-g[0],f[1]-g[1],f[2]+couple-g[2],couple


def sense(outline,line):
    """Find the inward normal from the solid area, independently of wall labels."""
    from shapely import contains_xy
    x,y=line.midpoint()
    h=min(.001,line.length*.001)
    inside=[s for s in (-1,1) if contains_xy(outline,x+s*h*line.axis,y+s*h*(1-line.axis))]
    if len(inside)!=1:raise ValueError('wall is not on the outside boundary')
    return inside[0]


def verify(p,z,rows):
    values={}
    for case,label,q,r in rows:
        key=case,label
        if key in values or min(q,r)<0 or not math.isfinite(q+r):raise ValueError('line entries')
        values[key]=(q,r)
    expected={(c,k) for c in p.cases for k in p.lines}
    if set(values)!=expected:raise ValueError('line load coverage')
    direction={k:sense(p.outline,l) for k,l in p.lines.items()}
    terms=[]
    for (name,band_id),(lo,hi,_,_) in p.patch.items():
        w=p.panels[name]
        ref=p.h if hi<=p.h else w.top
        kz=p.kz*(max(p.zmin,ref)/p.zg)**p.exponent
        vel=p.mult*p.speed*p.speed*p.kzt*p.kd*math.exp(-p.altitude_factor*p.elevation)*kz
        terms.append((w.side,name+'-'+band_id,band(lo,hi,p.h,w.length,vel)[0]))
    err_load=err_force=err_moment=0.
    for i,(case,(az,e)) in enumerate(p.cases.items()):
        loads,actions=[],[]
        for j,(k,l) in enumerate(p.lines.items()):
            q,r=values[case,k]
            a,b=l.midpoint()
            total=math.fsum(t*p.coef[patch,az] for key,patch,t in terms if key==k)
            total*=p.asd*(p.torsion if e else 1.)
            err_load=max(err_load,abs(q-abs(total)/l.length))
            inward=direction[k]*math.copysign(q*l.length/1000,total)
            tangent=math.copysign(r,z.rx[j,i])
            loads.append((a,b,inward*l.axis,inward*(1-l.axis)))
            actions.append((a,b,tangent*(1-l.axis),tangent*l.axis))
        axis=1 if az%180==0 else 0
        dx,dy,dm,couple=check(loads,actions,e,p.width,p.depth,axis)
        err_force=max(err_force,math.hypot(dx,dy))
        err_moment=max(err_moment,abs(dm),abs(couple-z.model.couple[i]))
    if err_load>1e-4 or err_force>2e-5 or err_moment>.005:
        raise ValueError(f'line equilibrium {err_load:g} plf {err_force:g} kip {err_moment:g} kip-ft')
    return SimpleNamespace(rows=len(values),plf=err_load,kip=err_force,torque=err_moment)
