"""Associate plot-space symbols with their enclosing drawing, never by stream proximity.

Scope: orthogonal, single-sheet vector plots with boxed views and caption keys
at the lower left. Coordinates are in the same default user space as /Rect.
Ambiguous ownership is a review hold, not a nearest-caption guess.
"""
from dataclasses import dataclass
from math import hypot,isfinite


@dataclass(frozen=True,order=True)
class Frame:
    left:float
    bottom:float
    right:float
    top:float

    def __post_init__(self):
        if not (all(map(isfinite,self.coords)) and self.left<self.right and self.bottom<self.top):
            raise ValueError('invalid view bounds')

    @property
    def coords(self):return self.left,self.bottom,self.right,self.top

    @property
    def width(self):return self.right-self.left

    @property
    def height(self):return self.top-self.bottom

    def contains(self,pt,eps=.01):
        x,y=pt
        return self.left-eps<=x<=self.right+eps and self.bottom-eps<=y<=self.top+eps

    def caption_gap(self,key):
        x,y=key
        if not (self.left<=x<=self.left+.2*self.width and
                self.bottom-.18*self.height<=y<=self.bottom+.05*self.height):return
        return hypot(x-self.left,y-self.bottom)


def outline(cm,values):
    a,b,c,d,e,f=map(float,cm)
    if not ((abs(b)<1e-10 and abs(c)<1e-10) or (abs(a)<1e-10 and abs(d)<1e-10)):return
    x,y,w,h=map(float,values)
    x1=a*x+c*y+e
    y1=b*x+d*y+f
    x2=x1+a*w+c*h
    y2=y1+b*w+d*h
    if not all(map(isfinite,(x1,y1,x2,y2))) or x1==x2 or y1==y2:return
    return Frame(min(x1,x2),min(y1,y2),max(x1,x2),max(y1,y2))


def locate(keys,outlines):
    """Match a view key to a lower edge and reject overlapping view interiors."""
    candidates=set(outlines)
    frames={}
    for name,key in keys.items():
        matches=sorted((r.caption_gap(key),r) for r in candidates if r.caption_gap(key) is not None)
        if not matches or (len(matches)>1 and matches[1][0]-matches[0][0]<.01):
            raise ValueError('no unique frame for caption')
        frame=matches[0][1]
        for other in frames.values():
            if (min(frame.right,other.right)>max(frame.left,other.left)+.01 and
                min(frame.top,other.top)>max(frame.bottom,other.bottom)+.01):
                raise ValueError('overlapping drawing frames')
        frames[name]=frame
    return frames


def owner(frames,*points):
    matched=[name for name,r in frames.items() if points and all(r.contains(p) for p in points)]
    if len(matched)!=1:raise ValueError('no unique enclosing drawing block')
    return matched[0]


def kind(rgb):
    if len(rgb)!=3:raise ValueError('RGB review colors expected')
    channels=[float(c) for c in rgb]
    if not all(0<=c<=1 for c in channels):raise ValueError('invalid colour')
    first,second,_=sorted(channels,reverse=True)
    if first-second<.1:raise ValueError('unclear directing colour')
    return ['DELETION','ADDITION','CLARIFICATION'][channels.index(first)]


def extent(annotation,units=1):
    """Return visual bounds and extent, excluding a PDF annotation's display border.

    The quantity here is the span of the markup box. For a polygon the vertex
    envelope is an independent way to recover that span. Do not silently use
    a stroke width, the area of its ink or the area of the drawing view.
    """
    x,y,z,t=map(float,annotation['/Rect'])
    x,z=sorted((x,z))
    y,t=sorted((y,t))
    left,bottom,right,top=map(float,annotation.get('/RD',(0,0,0,0)))
    if min(left,bottom,right,top)<0 or not isfinite(units) or units<=0:
        raise ValueError('invalid annotation scale or inset')
    bounds=Frame(x+left,y+bottom,z-right,t-top)
    vertices=annotation.get('/Vertices')
    if vertices is not None:
        if len(vertices)<6 or len(vertices)%2:raise ValueError('incomplete polygon')
        xs,ys=list(map(float,vertices[::2])),list(map(float,vertices[1::2]))
        if not all(map(isfinite,xs+ys)):raise ValueError('nonfinite vertex')
        check=Frame(min(xs),min(ys),max(xs),max(ys))
        if not all(Frame(x,y,z,t).contains(pt) for pt in zip(xs,ys)):
            raise ValueError('vertex outside annotation')
        if '/RD' in annotation and max(abs(a-b) for a,b in zip(bounds.coords,check.coords))>.01:
            raise ValueError('annotation extent conflicts with geometry')
        bounds=check
    amount=bounds.width*bounds.height*(units/72)**2
    if not isfinite(amount) or amount<=0:raise ValueError('invalid physical extent')
    return bounds,round(amount,5)
