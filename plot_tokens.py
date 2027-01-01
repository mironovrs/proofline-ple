"""Read stacked callouts and captions from upright vector drawings.

A PDF stream is a painting program. Two text objects adjacent in the stream
can belong to different views. Distances below are expressed in local font
heights, allowing a sheet to be translated and rescaled. The reader accepts
a fixed family of three-run symbols and requires unique physical matches.
"""
from dataclasses import dataclass
from math import hypot,isfinite
import re
from types import SimpleNamespace
import pageviews


TYPES={'DETA','SECT','ELEV','ENLA','PLAN'}
KEY=re.compile(r'[A-Z0-9]{1,3}')
SHEET=re.compile(r'[A-Z]{1,3}(?:[-.][A-Z]?)?\d{2,4}(?:[A-Z]|[.-]\d{1,2})?')


@dataclass(frozen=True)
class Run:
    text:str
    x:float
    y:float
    em:float

    @property
    def pos(self):return self.x,self.y

    def __post_init__(self):
        if not (all(map(isfinite,(self.x,self.y,self.em))) and self.em>0):
            raise ValueError('bad text geometry')


def transform(text,cm,tm,size):
    """Compose the text basis with the device transform. Keep the text origin."""
    a,b,c,d,e,f=map(float,cm)
    r,s,t,u,x,y=map(float,tm)
    hx,hy=a*r+c*s,b*r+d*s
    vx,vy=a*t+c*u,b*t+d*u
    if not (hx>0 and vy>0 and abs(hy)<=.03*hx and abs(vx)<=.03*vy):
        if text in TYPES or text.startswith('SCALE:'):raise ValueError('rotated view label')
        return
    return Run(text,a*x+c*y+e,b*x+d*y+f,float(size)*hypot(vx,vy))


def caption(key,title,scale):
    return (.8*scale.em<=title.y-scale.y<=4*scale.em
            and abs(title.x-scale.x)<=scale.em
            and abs(key.y-title.y)<=.45*title.em
            and title.em<=title.x-key.x<=6*title.em)


def stacked(detail,sheet):
    return (-1.5*sheet.em<=detail.x-sheet.x<=3.25*sheet.em
            and 1.1*sheet.em<=detail.y-sheet.y<=5*sheet.em)


def callout(detail,sheet,kind):
    return (3*kind.em<=kind.x-sheet.x<=13*kind.em
            and .6*kind.em<=kind.y-sheet.y<=5*kind.em
            and stacked(detail,sheet)
            and .15*kind.em<=detail.y-kind.y<=3.5*kind.em
            and detail.x<kind.x)


def unique(triples,used,role):
    """No hard decisions about ordering or distance in a crowded symbol."""
    match=None
    for triple in triples:
        if match is not None:raise ValueError('ambiguous '+role)
        match=triple
    if match is None:raise ValueError('incomplete '+role)
    if len(set(match))!=3 or used.intersection(match):raise ValueError('shared '+role)
    used.update(match)
    return match


def read(runs,rectangles):
    if len(runs)>10000:raise ValueError('drawing text budget')
    scales=[p for p in runs if p.text.startswith('SCALE:')]
    keys=[p for p in runs if KEY.fullmatch(p.text)]
    sheets=[p for p in runs if SHEET.fullmatch(p.text)]
    if not scales or len(scales)>128 or len(keys)>2000:raise ValueError('view key count')
    blocks={}
    used=set()
    for s in sorted(scales,key=lambda p:(-p.y,p.x)):
        titles=[p for p in runs if .8*s.em<=p.y-s.y<=4*s.em and abs(p.x-s.x)<=s.em]
        if len(titles)>16:raise ValueError('overprinted caption')
        key,name,_=unique(((k,t,s) for t in titles for k in keys if caption(k,t,s)),used,'caption')
        if key.text in blocks:raise ValueError('duplicate view key')
        blocks[key.text]=SimpleNamespace(xy=key.pos,title=name.text,refs=[])
    frames=pageviews.locate({k:v.xy for k,v in blocks.items()},rectangles)
    for k,frame in frames.items():blocks[k].frame=frame
    kinds=[p for p in runs if p.text in TYPES and p not in used]
    if len(kinds)>500 or len(sheets)>2000:raise ValueError('view link count')
    for t in sorted(kinds,key=lambda p:(-p.y,p.x)):
        nearby=[p for p in sheets if 3*t.em<=t.x-p.x<=13*t.em and .6*t.em<=t.y-p.y<=5*t.em]
        # A multiline sheet title can leave the word PLAN on its own.
        # A nearby target or any tag inside a view still needs all three runs.
        if not nearby and not any(r.contains(t.pos) for r in frames.values()):continue
        if len(nearby)>16:raise ValueError('overprinted callout')
        k,d,_=unique(((k,s,t) for s in nearby for k in keys if callout(k,s,t)),used,'callout')
        parent=pageviews.owner(frames,k.pos,d.pos,t.pos)
        blocks[parent].refs.append((d.text,k.text,t.text))
    for sheet in sheets:
        if sheet in used:continue
        inside=[r for r in frames.values() if r.contains(sheet.pos)]
        if inside and any(k not in used and stacked(k,sheet)
                          and any(r.contains(k.pos) for r in inside) for k in keys):
            raise ValueError('unlabelled reference')
    return blocks
