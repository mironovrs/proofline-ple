"""Rebuild the editorial plates from aggregate tables, without task inputs."""
from __future__ import annotations
from pathlib import Path
import math
import csv
import json
import argparse
import os
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Rectangle, Circle, FancyArrowPatch, PathPatch, Polygon, Ellipse
from matplotlib.collections import LineCollection
from matplotlib.path import Path as Curve
from matplotlib.colors import to_rgb, to_hex, LinearSegmentedColormap

HOME=Path(__file__).resolve().parent
FONT=Path(os.environ.get('PROOFLINE_FONTS',HOME.parent/'paper'/'fonts'))
DATA=HOME/'tables'
OUT=HOME/'figures'
PROOF=HOME/'previews'
INK='#102D39'
MUTE='#4C6269'
TEAL='#006C63'
BLUE='#2B5B99'
RED='#B44622'
GOLD='#BD7B22'
MINT='#52E1BE'
PAPER='#FCFBF6'
GRID='#CED8D4'
SOFT='#E6ECE8'
SLATE='#83949A'
MONO='DejaVu Sans Mono'
FACES={'b':'SourceSans3-Bold','s':'SourceSans3-Semibold','r':'SourceSans3-Regular',
       'x':'SourceSans3-Black','title':'SourceSerif4-Semibold','strong':'SourceSerif4-Bold'}
def face(key):
    if key=='m':return font_manager.FontProperties(family=MONO)
    path=FONT/(FACES[key]+'.ttf')
    if not path.exists():raise FileNotFoundError(f'Provide {path.name} in {FONT}')
    return font_manager.FontProperties(fname=str(path))

def blend(c1,c2,a):
    return to_hex((1.-a)*np.array(to_rgb(c1))+a*np.array(to_rgb(c2)))


def rows(name):
    with (DATA/name).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def js(name):return json.loads((DATA/name).read_text(encoding='utf-8-sig'))


class Plate:
    W=1600
    H=900
    def __init__(self,color=PAPER,h=900):
        self.H=h
        self.fig=plt.figure(figsize=(16,h/100),facecolor=color,dpi=100)
        self.ax=self.fig.add_axes([0,0,1,1],frameon=False)
        self.ax.set(xlim=(0,self.W),ylim=(h,0))
        self.ax.set_axis_off()
        self.bounds=[]
        self.cb=color

    def text(self,x,y,s,n=23,f='r',col=INK,align='left',v='center',space=1.1,z=9,maxw=None,angle=0):
        obj=self.ax.text(x,y,str(s),fontproperties=face(f),fontsize=n*.72,ha=align,va=v,
                     linespacing=space,color=col,zorder=z,rotation=angle,parse_math=False)
        self.bounds.append((obj,maxw))
        return obj

    def rule(self,x1,y1,x2,y2,c=GRID,lw=1.3,ls='-',z=2,cap='butt'):
        self.ax.plot([x1,x2],[y1,y2],color=c,lw=.72*lw,ls=ls,solid_capstyle=cap,zorder=z)

    def path(self,pts,col=TEAL,w=2.4,z=3,dash='-',cap='round',join='round'):
        self.ax.plot(*zip(*pts),color=col,lw=.72*w,ls=dash,zorder=z,
                     solid_capstyle=cap,solid_joinstyle=join)

    def rect(self,x,y,w,h,fc,ec='none',lw=0,z=1):
        self.ax.add_patch(Rectangle((x,y),w,h,facecolor=fc,edgecolor=ec,lw=.72*lw,zorder=z))

    def dot(self,x,y,r,fc,ec='none',lw=0,z=5):
        self.ax.add_patch(Circle((x,y),r,facecolor=fc,edgecolor=ec,lw=.72*lw,zorder=z))

    def poly(self,pts,fc,ec='none',lw=0,z=4):
        self.ax.add_patch(Polygon(pts,facecolor=fc,edgecolor=ec,lw=.72*lw,zorder=z))

    def arrow(self,x,y,u,v,col=INK,w=2.25,size=15,z=6):
        self.ax.add_patch(FancyArrowPatch((x,y),(u,v),arrowstyle='-|>',mutation_scale=size*.72,
                          shrinkA=0,shrinkB=0,color=col,lw=w*.72,zorder=z))

    def header(self,no,slug,title,sub,sz=49):
        self.rule(64,43,99,43,TEAL,8)
        self.text(113,44,'PROOFLINE',20,'x',TEAL)
        self.text(254,44,'/    '+slug.upper(),19,'s',MUTE)
        self.text(1535,44,'FIG.  '+no,18,'m',MUTE,'right')
        self.text(62,107,title,sz,'strong',INK,maxw=1470)
        self.text(65,164,sub,25,'r',MUTE,maxw=1470)
        self.rule(64,196,1536,196,INK,1.8)

    def foot(self,s,tag='PLE    /    DEVELOPMENT SET'):
        self.rule(64,self.H-73,1536,self.H-73,GRID,1.4)
        self.text(65,self.H-39,s,18.7,'r',MUTE,maxw=1197)
        self.text(1536,self.H-39,tag,16,'b',TEAL,'right',maxw=275)

    def save(self,name,quality=155):
        OUT.mkdir(exist_ok=True,parents=True)
        PROOF.mkdir(exist_ok=True,parents=True)
        self.fig.canvas.draw()
        r=self.fig.canvas.get_renderer()
        old=[]
        for item,limit in self.bounds:
            box=item.get_window_extent(r)
            text=item.get_text().splitlines()[0][:35] if item.get_text() else 'empty'
            if box.x0<1 or box.y0<1 or box.x1>self.W-1 or box.y1>self.H-1 or (limit and box.width>limit+1):
                print(name,'text bounds',text,round(box.width),limit)
            for k,prev in old:
                w,h=min(box.x1,prev.x1)-max(box.x0,prev.x0),min(box.y1,prev.y1)-max(box.y0,prev.y0)
                if w>4 and h>3.1:
                    print(name,'overlap',k,text,round(w),round(h))
            old.append((text,box))
        for folder,dpi in [(OUT,quality),(PROOF,68)]:
            self.fig.savefig(folder/(name+'.png'),dpi=dpi,facecolor=self.cb,metadata={'Title':name,'Software':'Proofline research plots'})
        plt.close(self.fig)


NAMES={
 'data-hall-mep-routing':'Hall routing',
 'data-hall-mep-routing-offset':'Offset routing',
 'data-center-site-model':'Campus model',
 'frame-extension-method':'Frame sequence',
 'mv-conveyance-study':'Distribution study',
 'data-hall-device-takeoff':'Equipment count',
 'division-26-specifications':'Specifications',
 'heat-rejection-life-cycle-cost':'Cooling lifecycle',
 'cooling-water-flush-plan':'Pipe flushing',
 'wind-diaphragm-shear':'Wind shear',
 'seismic-diaphragm-shear':'Seismic shear',
 'roof-deck-design':'Roof deck',
 'eor-review-corrections':'Drawing revisions',
 'foundation-strategy':'Foundations',
 'lv-cable-sizing':'Cable sizing',
 'fire-test-validation-memo':'Fire validation',
 'landscape-sheet-revision':'Landscape revision',
 'engineers-estimate-check':'Estimate check',
 'footing-settlement-verification':'Settlement',
 'solar-supplemental-review':'Solar review',
 'fire-solve-convergence':'Flow convergence',
 'les-mesh-resolution':'Mesh resolution',
 'fill-compaction-acceptance':'Fill compaction',
 'shoring-design-verification':'Excavation support',
 'emergency-spillway-check':'Spillway',
 'solar-witness-test-package':'Witness test',
 'pre-application-capacity-response':'Capacity request',
 'permission-to-operate-memo':'Permission to run',
 'backfeed-energization-reply':'Backfeed request',
}
BANDS=['small','medium','bridge','default','stress']
ARMS=[('M','general'),('Q','general'),('M','full'),('Q','full')]
MODEL={'M':'Ministral','Q':'Qwen'}

def score_color(value):
    # Piecewise ramp, no difference in chroma between arms at equal values.
    if value<=.45:return blend('#EFF1EC','#96C9BC',value/.45)
    return blend('#96C9BC','#075651',(value-.45)/.55)


def label_color(fill):
    """Keep the text/background contrast at or above 4.5 on the score ramp."""
    def light(color):
        linear=[u/12.92 if u<=.04045 else ((u+.055)/1.055)**2.4 for u in to_rgb(color)]
        return .05+sum(a*b for a,b in zip(linear,(.2126,.7152,.0722)))
    c=light(fill)
    for shade in (INK,PAPER,'#000000','#FFFFFF'):
        v=light(shade)
        if max(c,v)>=4.5*min(c,v):return shade
    raise ValueError('no readable label')
