"""Independent planar rigid-body limit for axis-aligned elastic lines.

The result gives forces delivered to supports, positive in global X and Y.
Input M is a free couple, positive counterclockwise. K is force per length.
No uplift, yielding, offset between axes or change in active supports.
"""
from fractions import Fraction
import math


def number(x):
    if (type(x) not in (int,float) or not abs(x)<=1.e12 or
        (x!=0 and abs(x)<1.e-12)):raise ValueError('invalid magnitude')
    return Fraction(str(x))


class Plate:
    def __init__(self,lines):
        # Each line is (axis, perpendicular coordinate, stiffness).
        if not lines or any(d not in (0,1) or k<=0 for d,v,k in lines):
            raise ValueError('positive elastic lines on coordinate axes required')
        self.lines=lines
        self.k=tuple(sum(k for j,v,k in lines if j==d) for d in (0,1))
        if min(self.k)<=0:raise ValueError('unrestrained translation')
        self.center=tuple(sum(k*v for j,v,k in lines if j==d)/self.k[d] for d in (1,0))
        self.legs=[(v-self.center[1-d])*(2*d-1) for d,v,k in lines]
        self.polar=sum(k*r*r for (_,_,k),r in zip(lines,self.legs))
        if self.polar<=0:raise ValueError('unrestrained rotation')

    def reaction(self,on,load):
        x,y=on
        fx,fy,m=load
        yaw=(m+fy*(x-self.center[0])-fx*(y-self.center[1]))/self.polar
        drift=(fx/self.k[0],fy/self.k[1])
        values=[k*(drift[d]+r*yaw) for (d,v,k),r in zip(self.lines,self.legs)]
        return values,drift,yaw


def solve(doc):
    """Componentwise exact line bounds over three independent load intervals."""
    if set(doc)-{'system','supports','at','load','radius'} or doc.get('system')!='rigid':
        raise ValueError('unknown rigid-body fields')
    data=doc.get('supports')
    if not isinstance(data,dict) or not 3<=len(data)<=160:raise ValueError('need 3 to 160 support lines')
    lines=[]
    limits=[]
    for name,row in data.items():
        if (type(name)!=str or not name.strip() or len(name)>90 or not isinstance(row,list)
                or len(row) not in (3,4) or row[0] not in ('X','Y')):
            raise ValueError('each support needs X or Y, offset, stiffness and optional force limit')
        lines.append(('XY'.index(row[0]),number(row[1]),number(row[2])))
        cap=number(row[3]) if len(row)>3 else None
        if cap is not None and cap<=0:raise ValueError('bad force limit')
        limits.append(cap)
    def vector(v,n):
        if not isinstance(v,list) or len(v)!=n:raise ValueError('wrong vector')
        return [number(x) for x in v]
    at=vector(doc.get('at'),2)
    action=vector(doc.get('load'),3)
    radius=vector(doc.get('radius',[0,0,0]),3)
    if min(radius)<0:raise ValueError('negative half width')
    p=Plate(lines)
    nominal,translation,yaw=p.reaction(at,action)
    cols=[p.reaction(at,[v if i==j else 0 for i,v in enumerate(radius)])[0] for j in range(3)]
    result={}
    witness=first=None
    for i,(name,cap) in enumerate(zip(data,limits)):
        base=nominal[i]
        terms=[row[i] for row in cols]
        spread=sum(map(abs,terms))
        r=result[name]=dict(force=float(base),low=float(base-spread),high=float(base+spread))
        if cap is None:continue
        r['reserve']=float(cap-abs(base)-spread)
        r['status']='within' if abs(base)+spread<=cap else 'violation'
        if r['status']=='violation' and not witness:
            test=[x+(d if (base>=0)==(s>=0) else -d) for x,d,s in zip(action,radius,terms)]
            reaction=p.reaction(at,test)[0][i]
            if abs(reaction)!=abs(base)+spread:raise ArithmeticError('corner did not reproduce peak')
            first=name
            witness=dict(line=name,load=list(map(float,test)),force=float(reaction),limit=float(cap))
    count=sum(v is not None for v in limits)
    status='violation' if first else 'within' if count else 'no_limits'
    return dict(units='One consistent force and length system. Moment in force-length. Rotation in radians.',
                scope='In-plane perfectly rigid plate, bilateral elastic lines. Only explicit line limits checked. '
                      'The line extremes can occur at different load corners.',
                limits=count,assessment=dict(status=status,first=first,witness=witness),
                center=list(map(float,p.center)),translation_at_center=list(map(float,translation)),
                rotation=float(yaw),supports=result)
