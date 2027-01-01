"""Trace selected centreline types through block transforms in model space.

A transformed arc can be elliptical. Length therefore depends on orientation
as well as the two scale factors. No scale is inferred from annotations.
"""
from collections import Counter,defaultdict
import math
from types import SimpleNamespace as NS
from drawing_guard import segment_length

KINDS={'LINE','ARC','CIRCLE','ELLIPSE','LWPOLYLINE','POLYLINE'}
IGNORED={'TEXT','MTEXT','ATTRIB','ATTDEF','POINT','HATCH','LEADER','MULTILEADER',
         'DIMENSION','SOLID','3DFACE','WIPEOUT','IMAGE','VIEWPORT','TRACE','RAY','XLINE'}


def arc_scale(u,v,start,sweep):
    """Average length of u cos(t) + v sin(t) along a signed angular interval."""
    if not all(math.isfinite(a) for a in (*u,*v,start,sweep)):raise ValueError('nonfinite transform')
    a=sum(x*x for x in u)
    c=sum(y*y for y in v)
    b=sum(x*y for x,y in zip(u,v,strict=True))
    gap=math.hypot(a-c,2*b)
    hi=.5*(a+c+gap)
    if not (math.isfinite(hi) and hi>0) or gap>=(1.-1.e-14)*hi:raise ValueError('degenerate plane')
    if gap<1.e-13*hi:return math.sqrt(hi)
    phase=start-.5*math.atan2(2*b,a-c)
    m=gap/hi
    if abs(sweep)<1.e-4:
        # Avoid cancellation in the elliptic primitive at very small angles.
        from scipy.integrate import quad
        def value(t):
            phi=start+t*sweep
            return math.hypot(*(x*math.cos(phi)+y*math.sin(phi) for x,y in zip(u,v)))
        return quad(value,0.,1.,epsabs=1.e-12,epsrel=2.e-11)[0]
    from scipy.special import ellipeinc
    return float(math.sqrt(hi)*(ellipeinc(phase+sweep,m)-ellipeinc(phase,m))/sweep)


def bulged(points,closed,u,v):
    """u,v are the images of one local planar length unit in world coordinates."""
    pts=list(points)
    if len(pts)<2 or len(pts)>250000:raise ValueError('invalid route count')
    def length(a,b):
        x,y=b[0]-a[0],b[1]-a[1]
        if not a[2]:return math.hypot(*(x*i+y*j for i,j in zip(u,v,strict=True)))
        theta=4*math.atan(a[2])
        tangent=math.atan2(y,x)-theta*.5
        return segment_length(a[:2],b[:2],a[2])*arc_scale(u,v,tangent,theta)
    return math.fsum(length(p,q) for p,q in zip(pts,pts[1:]+pts[:int(closed)]))


def sweep_angle(start,end):
    diff=end-start
    if not math.isfinite(diff) or abs(diff)>math.tau+1.e-8 or not diff:raise ValueError('arc span')
    if abs(abs(diff)-math.tau)<1.e-12:return math.tau
    return diff%math.tau


def length(e,m):
    from ezdxf.math import Vec3
    kind=e.dxftype()
    d=e.dxf
    world=m.transform_direction
    if kind=='LINE':return world(Vec3(d.end)-Vec3(d.start)).magnitude
    if kind=='ELLIPSE':
        major=Vec3(d.major_axis)
        minor=Vec3(d.extrusion).cross(major).normalize(major.magnitude*d.ratio)
        theta=sweep_angle(d.start_param,d.end_param)
        return theta*arc_scale(world(major),world(minor),d.start_param+math.pi/2,theta)
    if kind=='POLYLINE' and (not e.is_2d_polyline or d.flags&6):
        raise ValueError('mesh, three-dimensional or fitted legacy polyline')
    o=e.ocs()
    u,v=[world(o.to_wcs(q)) for q in [(1,0,0),(0,1,0)]]
    if kind=='LWPOLYLINE':return bulged(e.get_points('xyb'),e.closed,u,v)
    if kind=='POLYLINE':
        return bulged([(q.dxf.location.x,q.dxf.location.y,q.dxf.bulge) for q in e.vertices],e.is_closed,u,v)
    if kind in ('CIRCLE','ARC'):
        if d.radius<=0:raise ValueError('radius')
        start,sweep=(0.,math.tau) if kind=='CIRCLE' else (
            math.radians(d.start_angle),sweep_angle(math.radians(d.start_angle),math.radians(d.end_angle)))
        return d.radius*sweep*arc_scale(u,v,start+math.pi/2,sweep)
    raise ValueError('unsupported geometry')


def inventory(doc,limit=45000):
    from ezdxf.math import Matrix44
    from ezdxf.xclip import XClip
    totals=defaultdict(list)
    skipped=Counter()
    blocks=Counter()
    counts=Counter()
    direct=Counter()
    instances=[]
    anchors=[]
    budget=limit
    hidden={layer.dxf.name.casefold() for layer in doc.layers if layer.is_off() or layer.is_frozen()}
    def walk(layout,frame,inherited,path):
        nonlocal budget
        for e in layout:
            if budget==0:
                skipped['traversal limit reached']=1
                return
            budget-=1
            layer=inherited if e.dxf.layer=='0' else e.dxf.layer
            if layer.casefold() in hidden or e.dxf.get('invisible',0):
                skipped['hidden entities']+=1
                continue
            kind=e.dxftype()
            try:
                if kind=='INSERT':
                    if len(path)>=12 or e.dxf.name.casefold() in path:
                        skipped['cyclic or deep insertion']+=1
                        continue
                    block=e.block()
                    if block is None or block.block.dxf.flags&12:
                        skipped['external or missing block']+=1
                        continue
                    if e.has_extension_dict and XClip(e).is_clipping_enabled:
                        skipped['clipped block']+=1
                        continue
                    if e.mcount>min(1000,budget+1):
                        skipped['large array']+=1
                        continue
                    for insert in e.multi_insert() if e.mcount>1 else (e,):
                        if not budget:
                            skipped['traversal limit reached']=1
                            return
                        budget-=1
                        blocks[insert.dxf.name]+=1
                        if not path:direct[layer,insert.dxf.name]+=1
                        transform=insert.matrix44()@frame
                        if len(instances)<80:
                            p=transform.transform(block.block.dxf.base_point)
                            if all(math.isfinite(x) for x in p):
                                instances.append([layer,insert.dxf.name,len(path),list(p)])
                        walk(block,transform,layer,path+(e.dxf.name.casefold(),))
                elif kind in KINDS:
                    size=length(e,frame)
                    if not math.isfinite(size) or size<0:raise ValueError('invalid length')
                    totals[layer].append(float(size))
                    counts[layer,kind]+=1
                elif kind in ('TEXT','MTEXT') and len(anchors)<140:
                    # TEXT stores its insertion point in OCS. MTEXT uses WCS.
                    p=e.dxf.insert
                    if kind=='TEXT':p=e.ocs().to_wcs(p)
                    p=frame.transform(p)
                    text=e.plain_text() if kind=='MTEXT' else e.dxf.text
                    if text and all(math.isfinite(x) for x in p):
                        anchors.append([layer,' '.join(text.split())[:90],len(path),list(p)])
                elif kind not in IGNORED:skipped['unsupported '+kind]+=1
            except (ArithmeticError,ValueError,TypeError,AttributeError,IndexError):
                skipped['unreadable '+kind+' on '+layer]+=1
    walk(doc.modelspace(),Matrix44(),'0',())
    return NS(units=int(doc.header.get('$INSUNITS',0)),total={k:math.fsum(v) for k,v in totals.items()},
              counts=counts,skipped=skipped,blocks=blocks,direct=direct,instances=instances,anchors=anchors)


def schedule(r,request='',budget=2100):
    """Bounded survey with separate top-level counts and expanded lengths."""
    import json
    import re
    units={0:'unitless',1:'in',2:'ft',4:'mm',5:'cm',6:'m',21:'US survey ft'}
    query=set(re.findall(r'\w{2,}',request.casefold()))
    def priority(fields):
        words=set(re.findall(r'\w{2,}',' '.join(fields).casefold()))
        return -len(query & words)
    def pick(values):return sorted(values,key=lambda row:priority(row[:2]))
    layers=sorted(r.total,key=lambda k:(priority([k]),-r.total[k],k))
    linework=[[k,r.total[k],{kind:r.counts[k,kind] for kind in sorted(KINDS) if r.counts[k,kind]}]
              for k in layers]
    blocks=pick([[layer,name,n] for (layer,name),n in r.direct.most_common()])
    data=dict(INSUNITS=r.units,unit=units.get(r.units,'verify'),
        scope='Visible model space. Check drawing symbols, path duplication, revisions and scale.',
        length_rows='layer, expanded length in drawing units, geometry counts',
        insert_rows='layer, block, top-level instance count',
        sample_rows='layer, name or text, depth, world xyz. Samples only.',
        omitted=sum(r.skipped.values()),issues=[[k[:60],n] for k,n in r.skipped.most_common(3)],
        layer_count=len(layers),block_groups=len(blocks),lengths=[],inserts=[],points=[],texts=[])
    choices=[(data['lengths'],linework),(data['inserts'],blocks),
             (data['points'],pick(r.instances)),(data['texts'],pick(r.anchors))]
    def dump():return json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':'))
    for i in range(24):
        for out,rows in choices:
            if i>=len(rows) or i>=7 and (out is data['points'] or out is data['texts']):continue
            out.append(rows[i])
            if len(dump())>budget:out.pop()
    data['cropped']=bool(len(layers)!=len(data['lengths']) or len(blocks)!=len(data['inserts']))
    return dump()


def overview(doc,query=''):
    r=inventory(doc)
    units={0:'unitless',1:'in',2:'ft',4:'mm',5:'cm',6:'m',21:'US survey ft'}
    out=['Model-space centreline lengths in drawing units. INSUNITS '+
         str(r.units)+' '+units.get(r.units,'verify convention')+'. Includes visible lines, curves and block contents. '
         'Check layer scope, drafting symbols, duplicate paths and vertical rises before takeoff.']
    keys=sorted(r.total,key=lambda k:(k.casefold() not in query.casefold(),-r.total[k],k))
    for k in keys[:45]:
        kinds=', '.join(f'{kind} x{r.counts[k,kind]}' for kind in sorted(KINDS) if r.counts[k,kind])
        out.append(f'{k}  {r.total[k]:.9g}  {kinds}')
    if r.skipped:out.insert(1,'Omitted '+str(r.skipped.most_common(10))[:560])
    if r.blocks:out.insert(1,'Expanded blocks '+str(r.blocks.most_common(20))[:600])
    return '\n'.join(out)[:3800]
