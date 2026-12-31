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
FONT=Path(os.environ.get('PROOFLINE_FONTS',HOME/'fonts'))
if not FONT.is_dir() and (HOME.parent/'work'/'paper-fonts').is_dir():
    FONT=HOME.parent/'work'/'paper-fonts'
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


def cover():
    # An original exploded cable drawing. No project dimensions are plotted.
    base='#0A2631'
    p=Plate(base,h=832)
    white='#FFF9E8'
    slate='#85AAB1'
    coral='#FFA065'
    for x in range(0,1601,32):
        p.rule(x,0,x,832,'#12333D' if x%160 else '#183C46',.52 if x%160 else .74)
    for y in range(0,833,32):
        p.rule(0,y,1600,y,'#12333D' if y%160 else '#183C46',.52 if y%160 else .74)
    p.text(800,91,'P H Y S I C A L    E N G I N E E R I N G ’ S    L A S T    E X A M',19,'b',MINT,'center')
    p.text(800,204,'Proofline',146,'strong',white,'center')
    p.text(800,315,'Did the check survive the last edit?',39,'s',white,'center')
    for s in (-1,1):
        p.rule(800+s*315,91,800+s*727,91,'#48717B',1.25,z=2.8)
        p.dot(800+s*315,91,3.8,MINT,z=3)
    # Orthographic projection on a skewed axis. A cylinder is represented by
    # a shaded side, generating lines, two semi-ellipses and a cut section.
    theta=-.19
    u=np.array([math.cos(theta),math.sin(theta)])
    v=np.array([-u[1],u[0]])
    origin=np.array([782.,572.])
    ratio=.43
    def point(a,b=0):return origin+u*a+v*b
    def rim(x,y,r,dt=0):
        s=np.linspace(0,2*np.pi,141)
        return origin+u[None,:]*(x+dt+ratio*r*np.cos(s))[:,None]+v[None,:]*(y+r*np.sin(s))[:,None]
    def rod(left,right,center,r,low,high,cut,ed,z,lines=8,outline=True):
        th=np.linspace(-np.pi/2,np.pi/2,69)
        for i,(a,b) in enumerate(zip(th[:-1],th[1:])):
            q=math.sin(.5*(a+b))
            shade=.24+.36*(1-q)+.13*math.cos(3*a+.9)
            col=blend(low,high,min(1,max(.0,shade)))
            def c(x,ang):return point(x-ratio*r*math.cos(ang),center+r*math.sin(ang))
            p.poly([c(left,a),c(right,a),c(right,b),c(left,b)],col,col,.85,z)
        if outline:
            for a in np.linspace(-np.pi/2,np.pi/2,lines):
                y=center+r*np.sin(a)
                p.path([point(left-ratio*r*math.cos(a),y),point(right-ratio*r*math.cos(a),y)],
                       ed if a in (-np.pi/2,np.pi/2) else blend(low,high,.7),1.2,z+.15)
        p.poly(rim(right,center,r),cut,ed,1.9,z+.3)
    p.path([point(-1050),point(950)],'#5F969F',1.1,z=2.2,dash=(0,(19,5,4,5)))
    # The visible layers progress from the jacket to individual wires.
    rod(-1140,-273,0,162,'#09242D','#236873','#0D2C36','#80CED0',3,20)
    p.poly(rim(-273,0,140),'#143F49','#6C9DA6',1.5,3.5)
    rod(-274,-69,0,134,'#183C45','#66C0B5','#BADACE','#9EDDD1',4,15)
    p.poly(rim(-69,0,117),'#173D44','#163F48',1.7,4.5)
    rod(-69,95,0,112,'#112D37','#315762','#0D232B','#95D9CA',5,11)
    p.poly(rim(95,0,98),'#0B2631','#63949D',1.8,5.5)
    wires=[]
    for i in range(-2,3):
        for j in range(-2,3):
            if max(abs(i),abs(j),abs(i+j))<=2:
                wires.append((np.sqrt(3)*i*19.2,(i+2*j)*19.2))
    for k,(depth,yy) in enumerate(sorted(wires,reverse=True)):
        z=6+.51*k
        q=ratio*depth
        rod(92+q,326+q,yy,18.55,'#69331F','#FFAC63','#D57541','#301D19',z,3,False)
        p.poly(rim(326+q,yy,15.9),'#FCA267','#FFCA93',.8,z+.35)
    # Inspection plane and dimension witnesses.
    for a,r in [(-483,163),(-73,135),(96,112),(327,100)]:
        for sign in (-1,1):
            p.path([point(a,sign*(r+8)),point(a,sign*(r+35))],slate,1.25,z=20)
    p.path([point(-562,-135),point(-455,-135),point(-361,-211)],MINT,1.7,z=21)
    p.dot(*point(-562,-135),4.8,MINT,z=21)
    i,j=point(-361,-211)
    p.text(i,j-20,'OUTER JACKET',17.5,'b',MINT,'center',z=22)
    p.path([point(274,63),point(405,184),(1398,point(405,184)[1])],coral,1.7,z=21)
    p.dot(*point(274,63),4.5,coral,z=22)
    i,j=point(405,184)
    p.text(i+9,j-18,'CONDUCTOR',17.5,'b',coral,z=22)
    cx,cy=1395,392
    p.dot(cx,cy,122,base,'#336571',1.1,z=3)
    for rad,line in [(115,slate),(99,'#72BEBC'),(82,MINT),(69,'#426F79')]:
        p.dot(cx,cy,rad,'none',line,1.4,z=4)
    for a,b in wires:
        p.dot(cx+.68*a,cy+.68*b,11.8,'#482E25',coral,1.5,z=5)
    for a,b in [((-144,0),(144,0)),((0,-144),(0,144))]:
        p.rule(cx+a[0],cy+a[1],cx+b[0],cy+b[1],'#658D96',1.1,(0,(8,4,2,4)),z=6)
    p.path([point(334,0),point(382,0),[1229,392],[1269,392]],'#80ABB2',1.1,z=22,dash=(0,(6,5)))
    p.text(1395,564,'SECTION   A–A',17,'s',slate,'center')
    p.text(1520,771,'CONCEPTUAL SECTION     /     NOT TO SCALE',15.7,'s',slate,'right')
    p.save('cover',150)


def architecture():
    p=Plate()
    p.header('01','Architecture','A check belongs to one version of a file',
        'The agent chooses a method from the brief. When the file changes, the previous check no longer covers it.')
    def node(x,y,w,tag,a,b,c,accent,fc):
        p.rect(x,y,w,145,fc,z=2)
        p.rect(x,y,5,145,accent,z=3)
        p.text(x+20,y+24,tag,16,'b',accent,maxw=w-29)
        p.text(x+20,y+61,a,27.5,'b',INK,maxw=w-30)
        p.text(x+20,y+96,b,21,'r',INK,maxw=w-29)
        p.text(x+20,y+121,c,21,'r',INK,maxw=w-30)
    node(65,318,247,'01    /    BRIEF','Read the request','Find the files, units','and current revision.',BLUE,'#EAF0F5')
    node(385,227,329,'02A   /   KNOWN FORMAT','Run a domain solver','Extract typed inputs. Test the','design against constraints.',TEAL,'#E0F0EA')
    node(385,411,329,'02B   /   OPEN TASK','Use the model’s tools','Search records. Write a script','and test its assumptions.',BLUE,'#EAF0F5')
    node(793,318,293,'03    /    DELIVERY','Write the package','Save to the requested path.','Record a file fingerprint.',TEAL,'#E0F0EA')
    node(1172,318,363,'04    /    READBACK','Check the saved bytes','Open the file. Recompute key','quantities where supported.',TEAL,'#E0F0EA')
    p.path([(312,390),(348,390)],MUTE,2.4)
    for y in [299.5,483.5]:
        p.path([(348,390),(348,y)],MUTE,2.4)
        p.arrow(348,y,380,y,MUTE)
        p.path([(715,y),(749,y),(749,390)],MUTE,2.4)
    p.dot(348,390,5,MUTE)
    p.dot(749,390,5,MUTE)
    p.arrow(749,390,787,390,MUTE)
    p.arrow(1086,390,1166,390,MUTE)
    p.path([(1354,318),(1354,253),(938,253)],RED,2.45)
    p.arrow(938,253,938,312,RED,w=2.45)
    p.text(1146,231,'Revision or failed check',21,'s',RED,'center')
    p.arrow(1354,463,1354,504,TEAL,w=2.5)
    p.text(1354,528,'Report limits or request review',22,'b',TEAL,'center')
    p.rule(65,594,1535,594,INK,1.4)
    p.text(65,631,'IN THE LOGS',18.5,'b',TEAL)
    p.text(65,677,'Cable sizing',31,'strong')
    p.text(65,715,'Two local runs',21,'r',MUTE)
    p.text(65,745,'on the same project',21,'r',MUTE)
    cases=rows('delivery.csv')
    for x,label,align in [(412,'Mode','left'),(740,'Reads','right'),(935,'Saves','right'),
                           (1140,'Readbacks','right'),(1535,'Archive structure','right')]:
        p.text(x,632,label,21,'s',MUTE,align)
    for y,c,label in zip((694,761),cases,['General loop','Cable procedure']):
        style=TEAL if label.startswith('Cable') else INK
        p.rule(410,y-34,1536,y-34,GRID,1)
        p.text(412,y,label,23.5,'b',style)
        for x,key in [(740,'read_events'),(935,'write_events'),(1140,'postwrite_reads')]:
            p.text(x,y,c[key],24,'s',style,'right')
        p.text(1535,y,c['members']+(' files at root' if int(c['at_root']) else ' file in a subfolder'),
               23.5,'s',style,'right')
    p.foot('Reads and saves count file API calls. Readbacks are reads after a save. Shell I/O is outside these counts.',
           'LOCAL RUNS    /    MINISTRAL')
    p.save('architecture')


def controlled():
    p=Plate()
    data=rows('registry.csv')
    ref=[v for v in data if v['set']=='pilot']
    score={(int(row['requirements']),row['filenames']):float(row['score']) for row in ref}
    assert len(ref)==len(score)==4
    low,high=score[90,'simplified'],score[146,'exact']
    assert all(r==score[k,'exact'] for (k,v),r in score.items())
    counts={(k,v):sum((int(r['requirements']),r['filenames'])==(k,v) for r in data) for k,v in score}
    assert len(data)==12 and set(counts.values())=={3}
    assert len({(r['set'],r['actor']) for r in data})==3
    assert all(float(r['score'])==score[int(r['requirements']),r['filenames']] for r in data)
    p.header('02','Electrical design','The same wire schedule earned two scores',
             'The first test changes the evidence behind the design. The second changes the thermal margin required of it.')
    p.rule(756,227,756,793,GRID,1.5)
    p.text(65,245,'A    /    EVIDENCE',19,'b',TEAL)
    p.text(65,289,'What changed the grade?',32,'strong')
    p.text(66,333,'Local score on one project. Three runs per cell.',22,'r',MUTE)
    p.text(65,395,'Register',22,'s',MUTE)
    for j,label in enumerate(['Short filenames','Exact filenames']):
        p.text(360+j*224,395,label,21.5,'s',MUTE,'center')
    for i,level in enumerate([90,146]):
        y=417+i*110
        p.text(64,y+51,f'{level} rows',25,'b')
        for j,key in enumerate(['simplified','exact']):
            x=251+224*j
            col=TEAL if i else '#DBE9E7'
            p.rect(x,y,218,104,col)
            p.text(x+109,y+51,f'{score[level,key]:.4f}',39,'b',PAPER if i else INK,'center')
    p.text(65,687,f'+{high-low:.4f}',41,'b',TEAL)
    p.text(232,689,'for wider coverage under either naming rule',22.4,'s',INK,maxw=480)
    p.text(65,756,'The added rows link design decisions to source clauses.\nAll 12 runs wrote the same conductor schedule.',22,'r',MUTE,space=1.16)
    p.text(814,245,'B    /    HEAT TRANSFER',19,'b',TEAL)
    p.text(814,289,'What changed the price?',32,'strong')
    p.text(815,333,'Cost premium over the nominal design',22,'r',MUTE)
    trace=rows('reserve.csv')
    xy=lambda x,y:(891+x*30.4,665-y*28.3)
    for y in (0,2,4,6,8,10):
        x1,y1=xy(0,y)
        p.rule(x1,y1,xy(20,0)[0],y1,INK if y==0 else GRID,1.3)
        p.text(x1-14,y1,f'{y}%',18.5,'s',MUTE,'right')
    for x in (0,5,10,15,20):
        x1,y1=xy(x,0)
        p.rule(x1,y1,x1,y1+6,MUTE,1.2)
        p.text(x1,y1+26,str(x)+'%',18.5,'s',MUTE,'center')
    xyvals=[(float(v['required_pct']),float(v['cost_index'])-100) for v in trace]
    points=[]
    for i,(lo,cost) in enumerate(xyvals):
        hi=xyvals[i+1][0] if i+1<len(trace) else 20
        points.extend([xy(lo,cost),xy(hi,cost)])
    p.poly([*points,xy(20,0),xy(0,0)],'#DFEEE6',z=1)
    p.path(points,TEAL,4.2,z=4,cap='butt',join='miter')
    for x,y in xyvals:
        p.dot(*xy(x,y),4.4,PAPER,TEAL,2.2,z=5)
    x,y=xy(1,xyvals[1][1])
    p.dot(x,y,7.4,RED,PAPER,2,z=7)
    p.path([(x,y-8),(x,476),(x+31,476)],RED,1.8,z=6)
    p.text(x+40,455,'1% more current',22,'b',RED)
    p.text(x+40,487,f'+{xyvals[1][1]:.2f}% cost',23,'s',INK)
    p.text(x+40,521,'3 circuits resized',20.5,'r',MUTE)
    p.text(1498,390,f'+{xyvals[-1][1]:.2f}%',22.5,'b',TEAL,'right')
    p.text(1194,732,'Extra current in neighboring ducts',22.6,'s',INK,'center')
    p.text(1194,774,'Each step comes from a new integer optimization.',20.5,'r',MUTE,'center')
    p.foot('A shows a pilot and repeats with Ministral and Qwen. In B, each circuit’s duty stays fixed as its neighbors run hotter.',
           'ONE PROJECT    /    TWO TESTS')
    p.save('cables')


def geometric():
    p=Plate()
    d=js('geometry.json')
    pop=d['n']
    w,l,h=[i/1000 for i in d['example_dimensions_mm']]
    p.header('07','Independent check','Two matching files can share the same error',
             f'We planted one defect at a time in {pop} synthetic slab designs. Each column adds one more test on the saved files.')
    p.text(65,242,'A    /    DEFECTS CAUGHT',19,'b',TEAL)
    p.text(65,283,'Each cell counts projects out of '+str(pop),28,'strong')
    p.text(65,344,'Planted defect',21,'s',MUTE)
    labels=['Tables','+ Volume','+ Position\nand size']
    for i,k in enumerate(labels):
        p.text(455+145*i,340,k,21.5,'s',MUTE,'center',space=.98)
    for i,(k,name) in enumerate([
            ('invoice_only','One quantity doubled'),('shared_depth','Depth wrong in both tables'),
            ('translated','Slab moved by 250 mm'),('reshaped','Shape changed at fixed volume'),
            ('common_origin','Wrong depth in all three files')]):
        y=407+i*70
        p.text(65,y,name,22,'s',INK,maxw=305)
        for j,key in enumerate(('table','volume','extent')):
            count=pop-d['counts'][k][key]
            x=455+145*j
            p.rect(x-70,y-33,140,65,TEAL if count else '#E9EDE9')
            p.text(x,y,count,28,'b',PAPER if count else MUTE,'center')
        if i<4:p.rule(65,y+35,366,y+35,GRID,1)
    p.text(65,763,'All three checks accepted every clean file and every harmless row reorder.',21,'r',MUTE,maxw=763)
    p.rule(873,226,873,790,GRID,1.4)
    p.text(924,242,'B    /    ONE CONTROLLED CHANGE',19,'b',TEAL)
    p.text(924,283,'Same area, different footprint',28,'strong')
    area=w*l
    p.text(925,329,f'Plan view of the first test slab, {h*1000:.0f} mm thick',21,'r',MUTE)
    cx,cy=1226,532
    scale=74
    def box(w,l,fc,line,dashed=False):
        x1=cx-scale*w/2
        y1=cy-scale*l/2
        if fc!='none':p.rect(x1,y1,w*scale,l*scale,fc)
        p.path([(x1,y1),(2*cx-x1,y1),(2*cx-x1,2*cy-y1),(x1,2*cy-y1),(x1,y1)],
               line,3.8,z=5,dash=(0,(4,2.4)) if dashed else '-',cap='butt',join='miter')
    box(w,l,'#D6EBE5',TEAL)
    box(w/2,2*l,'none',RED,True)
    p.rect(cx-w*scale/4,cy-l*scale,w*scale/2,2*l*scale,'#F9E4D9',z=.95)
    p.rule(cx,360,cx,704,SLATE,1.2,(0,(8,6)))
    p.rule(1085,cy,1367,cy,SLATE,1.2,(0,(8,6)))
    p.dot(cx,cy,4.7,INK)
    p.text(931,413,'Table',23,'b',TEAL)
    p.text(931,448,f'{w:g} × {l:g} m',22,'s')
    p.path([(1001,469),(1057,469),(1119,490)],TEAL,2)
    p.dot(1119,490,4.1,TEAL)
    p.text(1388,596,'IFC model',23,'b',RED)
    p.text(1388,634,f'{w/2:g} × {2*l:g} m',22,'s')
    p.path([(1389,657),(1349,657),(cx+w*scale/4,670)],RED,2)
    p.dot(cx+w*scale/4,670,4.1,RED)
    p.text(1224,745,f'Both footprints cover {area:.2f} m².',24,'b',INK,'center')
    p.text(1224,780,'The edge locations reveal the change.',21,'r',MUTE,'center')
    p.foot(f'Tables match quantities by ID. The next tests measure IFC volume and global limits. A second mesh reader checked {d["base_meshes"]} original solids.',
           'SYNTHETIC    /    120 PROJECTS')
    p.save('geometry')


def interval(x):
    means=np.random.default_rng(3107).choice(x,(10000,len(x))).mean(axis=1)
    return np.quantile(means,[.025,.975])


def delay():
    p=Plate()
    studies=js('tiny.json')
    ex=next(r for r in studies if r['blocks']==3 and r['days']==5)['worst']
    v=rows('neighborhood.csv')
    assert all(t['status']=='0' and t['radius']=='3' for t in v) and len(v)==20
    saved=np.array([int(t['old'])-int(t['new']) for t in v])
    finish=np.array([int(t['old_finish'])-int(t['finish']) for t in v])
    lo,hi=interval(saved)
    p.header('08','Scheduling','Why a good schedule sometimes starts later',
        'Each job needs a crane on only some days. Minimizing the sum of finish dates can favor a deliberate delay.')
    p.rule(790,225,790,797,GRID,1.4)
    p.text(65,242,'A    /    EXACT COUNTEREXAMPLE',19,'b',TEAL)
    p.text(65,287,'Three jobs share one crane',31,'strong')
    p.text(66,330,'All jobs last five days. Colored cells use the crane.',22,'r',MUTE)
    x0=147
    width=38
    for i in range(10):
        p.text(x0+(i+.5)*width,383,str(i+1),18,'s',MUTE,'center')
    p.text(66,383,'Day',18,'s',MUTE)
    p.text(594,383,'Sum of finishes',18,'s',MUTE)
    for k,(schedule,label,col,score) in enumerate([([0,0,5],'Earliest start',BLUE,ex['priority']),
                     (ex['starts'],'Wait on job B',TEAL,ex['exact'])]):
        y=421+k*167
        for j,(mask,first) in enumerate(zip(ex['masks'],schedule)):
            mid=y+j*41
            p.text(91,mid,'ABC'[j],22,'b',INK,'center')
            for d in range(10):
                inside=first<=d<first+len(mask)
                use=inside and mask[d-first]=='1'
                x=x0+d*width+1
                p.rect(x,mid-15,width-2,30,col if use else '#DDE6E5' if inside else PAPER,GRID if not inside else 'none',.85)
            p.text(x0+10*width+24,mid,str(first+5),20,'b',INK,'center')
        assert sum(t+5 for t in schedule)==score
        p.text(592,y+17,str(score)+' days',37,'b',col)
        p.text(594,y+62,label,21,'s',MUTE)
    p.rule(65,545,737,545,GRID,1)
    p.text(65,754,'Even the best of six priority orders needs 20 days in total.\nDelaying B by one day lets C finish two days earlier.',21.7,'r',MUTE,space=1.13)
    p.text(844,242,'B    /    ONE DEVELOPMENT PROJECT',19,'b',TEAL)
    p.text(844,287,'A second pass on 20 plans',31,'strong')
    p.text(845,330,'Days saved across the lifts when starts can shift by ±3 days',21.6,'r',MUTE)
    mapx=lambda x:940+x*13.9
    for x in range(0,41,10):
        p.text(mapx(x),382,str(x),18.6,'s',MUTE,'center')
        p.rule(mapx(x),405,mapx(x),674,GRID,1.05)
    p.text(845,382,'Seed',18.5,'s',MUTE)
    for j,(r,val) in enumerate(zip(v,saved)):
        y=410+j*13.6
        if j in [0,5,10,15,19]:p.text(845,y,r['seed'],17.5,'s',MUTE)
        p.rule(mapx(0),y,mapx(val),y,'#71B5A7',3.3)
        p.dot(mapx(val),y,4.55,TEAL,z=4)
    p.rule(mapx(saved.mean()),400,mapx(saved.mean()),680,RED,2.1,(0,(3,3)),z=5)
    p.text(844,722,f'Mean {saved.mean():.2f} days',28,'b',RED)
    p.text(1099,722,f'95% paired interval  {lo:.2f} to {hi:.2f}',21,'s',INK)
    p.text(845,773,f'The project finish moved only {finish.mean():.1f} days earlier on average.',21.7,'r',MUTE)
    p.foot('A is synthetic. B uses 20 search seeds on one frame. The interval resamples seeds 10,000 times. All shifts passed resource replay.',
           'SEARCH    /    INTEGER SHIFTS')
    p.save('delay')


def search():
    p=Plate()
    data=rows('search.csv')
    refs=rows('reference.csv')[0]
    methods={'local':('Local search',TEAL),'nsga2':('NSGA-II',BLUE),'restart':('Restarts',RED)}
    def pts(method,budget,key='sum_days'):
        return np.array([float(i[key]) for i in sorted(data,key=lambda d:int(d['seed']))
                         if i['method']==method and int(i['budget'])==budget])
    p.header('09','Optimization','What did the next thousand schedules buy?',
             'Each method built 1,024 schedules per seed. The same decoder checked resource limits and counted completion days.')
    p.rule(898,225,898,793,GRID,1.5)
    p.text(65,242,'A    /    FIXED SEARCH BUDGETS',19,'b',TEAL)
    p.text(65,287,'Mean sum of finish dates',31,'strong')
    p.text(65,329,'Lower is better. Bands show the middle half of seeds.',21.5,'r',MUTE)
    counts=[32,128,512,1024]
    x=lambda v:155+math.log2(v/32)*102
    y=lambda v:718-(v-3800)*.56
    for m in [3800,3900,4000,4100,4200,4300,4400]:
        p.text(135,y(m),f'{m:,}',18,'s',MUTE,'right')
        p.rule(153,y(m),771,y(m),GRID,1.1)
    base=int(refs['sum_days'])
    p.rule(153,y(base),770,y(base),MUTE,1.6,(0,(3,4)))
    p.text(777,y(base),'Initial',18,'s',MUTE)
    for n in counts:p.text(x(n),748,f'{n:,}',18.5,'s',MUTE,'center')
    p.text(470,789,'Schedules built per seed   ·   log₂ scale',21,'s',INK,'center')
    for key in ['restart','nsga2','local']:
        label,col=methods[key]
        a=np.array([pts(key,n) for n in counts])
        assert a.shape==(4,20)
        band=[(x(n),y(k)) for n,k in zip(counts,np.quantile(a,.25,axis=1))]
        band+=[(x(n),y(k)) for n,k in list(zip(counts,np.quantile(a,.75,axis=1)))[::-1]]
        p.poly(band,(*to_rgb(col),.13),z=1)
        vals=[(x(n),y(t)) for n,t in zip(counts,a.mean(1))]
        p.path(vals,col,3.8,z=5)
        for u,v in vals:p.dot(u,v,6.3,col,PAPER,1.45,z=6)
        u,v=vals[-1]
        dy={'restart':0,'nsga2':-19,'local':19}[key]
        p.path([(u+8,v),(u+31,v+dy),(u+41,v+dy)],col,1.5)
        p.text(u+50,v+dy,label,21,'b',col)
    p.text(946,242,'B    /    PAIRED DIFFERENCES',19,'b',TEAL)
    p.text(946,287,'Did local search win?',31,'strong')
    p.text(946,329,'Days saved against each method at 1,024 trials',21.5,'r',MUTE)
    u=lambda a:982+(a+100)*1.28
    for a in [-100,0,100,200,300]:
        p.rule(u(a),391,u(a),626,MUTE if not a else GRID,1.3,':' if a else '-')
        p.text(u(a),649,str(a).replace('-','−'),18,'s',MUTE,'center')
    other=pts('local',1024)
    for k,key in enumerate(['restart','nsga2']):
        raw=pts(key,1024)-other
        val=raw.mean()
        low,high=interval(raw)
        yy=457+121*k
        name,col=methods[key]
        p.rect(938,yy-67,600,39,PAPER,z=3)
        p.text(948,yy-47,name,21.5,'b',col)
        p.text(1527,yy-47,f'{val:+.2f}    [{low:.1f}, {high:.1f}]'.replace('-','−'),20,'s',INK,'right')
        seen=[]
        for a in np.sort(raw):
            x=u(a)
            level=next(y for y in (0,-9,9,-18,18,-27) if all((x-b)**2+(y-h)**2>=8.6**2 for b,h in seen))
            seen.append((x,level))
            p.dot(x,yy+level,4.05,blend(PAPER,col,.67),PAPER,.65,z=5)
        p.rule(u(low),yy+27,u(high),yy+27,col,4.1,z=6)
        p.dot(u(val),yy+27,6.8,col,PAPER,1,z=7)
    p.text(1230,690,'Positive values favor local search',20,'s',INK,'center')
    p.text(946,761,'The advantage over restarts is clear here. The interval\nagainst NSGA-II still includes zero.',22,'r',MUTE,space=1.13)
    p.foot('Same frame, 20 paired seeds. Dots show individual gains. The intervals use percentiles of 10,000 bootstrap means.',
           '61,440 SCHEDULES    /    1 JOB')
    p.save('search')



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

def matrix():
    data=rows('runs.csv')
    mat={(d['task'],d['actor'],d['method']):d for d in data}
    assert len(data)==len(mat) and {a for a,b,c in mat}==set(NAMES)
    return mat


def grades(data,actor,method,judge='M',keys=None):
    records=[data[k,actor,method] for k in (keys if keys is not None else NAMES)]
    return np.array([float(v['grade_'+judge]) for v in records])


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


def failures():
    p=Plate(h=1080)
    data=matrix()
    assert len(data)==116
    info={k:data[k,'M','full'] for k in NAMES}
    groups=[[k for k in NAMES if info[k]['grading']==name] for name in ['checks','checks-judge','rubric']]
    assert list(map(len,groups))==[12,3,14]
    passed=[sum(data[k,a,b]['screen']=='open' for k in NAMES) for a,b in ARMS]
    p.header('04','Failure analysis','A readable package can still earn very little',
        f'The structural screen passed {passed[0]} → {passed[2]} of 29 with Ministral and {passed[1]} → {passed[3]} with Qwen. Each number below is a local task grade.')
    p.rule(800,221,800,899,GRID,1.3)
    status={'no-file':'N','parse':'F','content':'F','parts':'P','multiple':'P','open':''}
    for panel,keys in enumerate([groups[0]+groups[1],groups[2]]):
        start=64+panel*762
        cols=[start+270+j*110+(j//2)*10 for j in range(4)]
        p.text(start,233,'A    /    12 CHECKS + 3 MIXED' if not panel else 'B    /    14 RUBRICS',18.7,'b',TEAL)
        p.text(start,284,'Task',20.5,'s',MUTE)
        for j,label in enumerate(['General loop','Full procedure']):
            x,y=cols[j*2],cols[j*2+1]+106
            p.text((x+y)/2,233,label,23,'b',TEAL if j else INK,'center')
            p.rule(x,257,y,257,TEAL if j else INK,1.6)
            for i,alias in enumerate('MQ'):
                p.text(cols[2*j+i]+53,284,MODEL[alias],19.5,'s',MUTE,'center')
        for i,k in enumerate(keys):
            y=310+i*38.0+(10 if i>=12 and not panel else 0)
            if i>=12 and not panel and i==12:
                p.rule(start,y-7,start+706,y-7,INK,1)
            p.text(start,y+17.5,NAMES[k]+('  †' if info[k]['shareable']=='0' else ''),22.2,'s',INK,maxw=252)
            p.rule(start,y+35,start+247,y+35,GRID,.85)
            for x,(a,b) in zip(cols,ARMS):
                v=data[k,a,b]
                score=float(v['grade_M'])
                sym=status[v['screen']]
                p.rect(x,y,106,35,score_color(score))
                color=label_color(score_color(score))
                p.text(x+64,y+17.5,f'{score:.3f}',20.9,'s',color,'center')
                if sym:
                    p.rect(x+3,y+3,23,29,'#F9E4D6',z=5)
                    p.text(x+14.5,y+17.5,sym,17.4,'x','#953916','center')
                else:p.dot(x+15.0,y+17.5,3.8,TEAL if score<.42 else color)
        if panel:
            p.text(start,876,'†   Local measurement only. Omitted from the public export.',19.5,'s',MUTE)
    p.rule(64,907,1536,907,INK,1.45)
    p.dot(72,947,5,TEAL)
    p.text(91,947,'Opened',21,'s')
    x=231
    for label,desc,advance in [('N','No expected file',248),('F','Unreadable file or content',331),
                               ('P','Missing parts or ambiguous package',428)]:
        p.rect(x,932,24,30,'#F9E4D6')
        p.text(x+12,947,label,18,'x','#953916','center')
        p.text(x+34,947,desc,20.5,'s',INK)
        x+=advance
    for j in range(110):
        p.rect(1310+j*1.72,938,2,18,score_color(j/109))
    p.text(1296,947,'0',18.6,'s',MUTE,'right')
    p.text(1513,947,'1',18.6,'s',MUTE)
    p.text(65,983,'The last three rows in A combine checks and judgment. The screen only tests selected files, formats and member paths.',19.3,'r',MUTE)
    p.foot('All four runs use the same local Ministral judge where needed. A file can fail our screen and still earn points from other evidence.',
           '116 RUNS    /    29 TASKS')
    p.save('failures')



def cost():
    """Panel A charges every reported token. B changes only five numerical caps."""
    p=Plate(h=1010)
    data=matrix()
    assert len(data)==116
    points={}
    for actor,method in ARMS:
        sel=[data[k,actor,method] for k in NAMES]
        x=sum(int(row['reported_tokens']) for row in sel)/1e6
        points[actor,method]=(x,grades(data,actor,method).mean())
    costs=rows('curve.csv')
    standard=[r for r in costs if r['population']=='standardized']
    assert [r['budget'] for r in standard]==BANDS
    y=[float(r['mean_score']) for r in standard]
    assert abs(y[3]-points['M','full'][1])<1e-8
    costs=[int(r['agent_seconds']) for r in standard]
    p.header('03','Compute budget','Where did extra search pay off?',
        'A changes the procedure on all 29 tasks. B changes five search limits with the procedure and the other 24 outcomes fixed.')
    p.rule(799,221,799,668,GRID,1.3)
    p.text(65,236,'A    /    MEASURED COST',19,'b',TEAL)
    p.text(65,283,'Local mean vs. reported tokens',31,'strong')
    p.text(841,236,'B    /    NUMERICAL SEARCH',19,'b',TEAL)
    p.text(841,283,'Local mean by budget, enlarged scale',31,'strong')
    L,H=141,749
    xlo=math.floor(math.log10(min(q[0] for q in points.values())*.83)*2)/2
    xhi=math.ceil(math.log10(max(q[0] for q in points.values())*1.1)*2)/2
    ymax=.2*math.ceil((max(q[1] for q in points.values())+.065)/.2)
    X=lambda a:L+(math.log10(a)-xlo)*(H-L)/(xhi-xlo)
    Y=lambda v:578-v/ymax*249
    for v in np.arange(0,ymax+.001,.2):
        p.rule(L,Y(v),H,Y(v),INK if v==0 else GRID,1.2)
        p.text(121,Y(v),f'{v:.1f}',19.2,'s',MUTE,'right')
    ticks=[v for v in [.05,.1,.2,.5,1,2,5,10,20,50,100] if L-.01<=X(v)<=H+.01]
    for v in ticks:
        p.rule(X(v),578,X(v),586,MUTE,1.4)
        p.text(X(v),602,f'{v:g}',19,'s',MUTE,'center')
    p.text(445,640,'Million tokens for 29 tasks  ·  logarithmic scale',20.5,'s',MUTE,'center')
    # Use small, data-positioned marks, then give each cluster a direct key.
    # A change in algorithm does not define a continuous compute frontier.
    for method in ('full','general'):
        full=method=='full'
        left=344 if full else 293
        top=352 if full else 479
        p.rect(left-9,top-16,309,111,PAPER,z=3)
        p.text(left,top,'Full procedure' if full else 'General loop',21.5,'b')
        p.text(left+193,top,'Score',18.5,'s',MUTE,'right')
        p.text(left+289,top,'Tokens',18.5,'s',MUTE,'right')
        p.rule(left,top+18,left+289,top+18,GRID,1.3,z=4)
        ranked=sorted('MQ',key=lambda a:-points[a,method][1])
        for i,actor in enumerate(ranked):
            yy=top+41+i*34
            a,b=points[actor,method]
            x0,y0=X(a),Y(b)
            col=TEAL if actor=='M' else BLUE
            if actor=='M':p.dot(x0,y0,4.7,col if full else PAPER,col,1.6,z=7)
            else:
                p.poly([(x0,y0-6.4),(x0+5.0,y0),(x0,y0+6.4),(x0-5.0,y0)],
                    col if full else PAPER,col,1.6,z=7)
            if full:p.path([(x0,y0+(-5 if i==0 else 6)),(x0+14,yy),(left-12,yy)],col,1.5,z=5)
            else:p.path([(x0-(0 if i==0 else 5),y0-(7 if i==0 else 0)),(x0-18,yy),(left+302,yy)],col,1.5,z=5)
            p.text(left,yy,MODEL[actor],20.5,'s',col)
            p.text(left+193,yy,f'{b:.4f}',21,'b',col,'right')
            p.text(left+289,yy,f'{a:.3f}M',20.2,'s',col,'right')
    # B is intentionally categorical, since budgets are vectors rather than one count.
    lo=math.floor((min(y)-.0018)*200)/200
    hi=math.ceil((max(y)+.0018)*200)/200
    right=lambda k:977+129*k
    ry=lambda a:551-(a-lo)/(hi-lo)*216
    step=.01 if hi-lo<.061 else .02
    for v in np.arange(math.ceil(lo/step-1e-9)*step,hi+1e-7,step):
        p.rule(920,ry(v),1535,ry(v),GRID,1.15)
        p.text(901,ry(v),f'{v:.2f}',19,'s',MUTE,'right')
    p.path([(right(i),ry(v)) for i,v in enumerate(y)],TEAL,3.8,z=4)
    p.text(841,596,'Level',19,'s',MUTE)
    p.text(841,638,'Minutes',19,'s',MUTE)
    for i,r in enumerate(standard):
        u,v=right(i),ry(y[i])
        col=RED if i==3 else TEAL
        p.dot(u,v,8,col,PAPER,2,z=5)
        p.text(u if i else u+32,v-27 if i else v+25,f'{y[i]:.4f}',22,'b',col,'center')
        p.text(u,596,['Small','Mid','Bridge*','Default','Stress*'][i],20.5,'b',col if i==3 else INK,'center')
        p.text(u,638,f'{costs[i]/60:.2f}',20.8,'s',MUTE,'center')
    p.rule(64,676,1535,676,INK,1.3)
    p.text(64,705,'Task score by search level',20.5,'b',TEAL)
    p.text(64,745,'Each cell gives a requested limit',20,'r',MUTE)
    p.text(64,773,'and the score on that task.',20,'r',MUTE)
    raw=rows('budget.csv')
    assert len(raw)==25
    headroom=sum(1-float(r['score']) for r in raw if r['budget']=='default')/29
    p.text(64,820,'Plateau from Mid onward',21.5,'b',INK)
    p.text(64,853,f'{y[3]-y[1]:+.4f}  from Mid to Default',20.5,'s',MUTE)
    p.text(64,885,f'At most +{headroom:.4f} if all five',20.5,'s',TEAL)
    p.text(64,916,'reach 1.0 from Default.',20.5,'s',TEAL)
    grid={(r['budget'],r['task']):r for r in raw}
    names=[r['task'] for r in raw if r['budget']=='small']
    for i,k in enumerate(names):
        x=582+210*i
        p.text(x,704,NAMES[k],21,'b',INK,'center',maxw=204)
        for j,label in enumerate(BANDS):
            r=grid[label,k]
            v=float(r['score'])
            u=747+35*j
            if i==0:p.text(461,u,['Small','Mid','Bridge*','Default','Stress*'][j],20.3,'b',RED if j==3 else MUTE,'right')
            p.rect(x-102,u-16,203,32,blend(PAPER,TEAL,.04+v*.19),z=1)
            p.text(x-14,u,f'{int(r["limit"]):,}',19.8,'s',MUTE,'right')
            p.text(x+71,u,f'{v:.3f}',20.5,'b',INK,'right')
    p.foot('Input, including cached tokens, plus output. Minutes sum agent execution only. * Two later probes. Times vary with local load.',
           'B    /    MINISTRAL ONLY')
    p.save('cost')



def judges():
    data=matrix()
    p=Plate()
    p.header('05','Grading uncertainty','The preferred memo changed on a second reading',
       'A replays two frozen files. B switches the judge on the same actor outputs. Neither experiment measures an official score.',47.5)
    p.rule(786,225,786,795,GRID,1.3)
    p.text(65,241,'A    /    REPEATED GRADING',19,'b',TEAL)
    p.text(65,286,'One fire simulation review',31,'strong')
    p.text(66,330,'Each file received three grades from Ministral.',22,'r',MUTE)
    series=rows('repeat.csv')
    x=lambda i:205+222*i
    by=lambda a:681-300*a
    for v in (0,.25,.5,.75,1):
        p.rule(134,by(v),717,by(v),GRID,1.35)
        p.text(112,by(v),f'{v:.2f}',19.5,'s',MUTE,'right')
    for j in range(3):
        p.text(x(j),712,['Initial grade','Replay 1','Replay 2'][j],21,'s',MUTE,'center')
    for typ,col in [('original',TEAL),('revised',RED)]:
        vals=[float(r['score']) for r in series if r['version']==typ]
        assert len(vals)==3
        p.path([(x(i),by(z)) for i,z in enumerate(vals)],col,3.8,z=3)
        for i,z in enumerate(vals):
            u,v=x(i),by(z)
            if typ=='original':p.dot(u,v,8,col,PAPER,2,z=5)
            else:p.poly([(u,v-10),(u+10,v),(u,v+10),(u-10,v)],col,PAPER,2.1,z=5)
            dy=-27 if (typ=='original')==(i==0) else 28
            p.text(u,v+dy,f'{z:.3f}',20.6,'b',col,'center')
        yy=773
        xx=86 if typ=='original' else 433
        if typ=='original':p.dot(xx,yy,7,col)
        else:p.poly([(xx,yy-9),(xx+9,yy),(xx,yy+9),(xx-9,yy)],col)
        p.text(xx+20,yy,typ.capitalize()+f'   ·   mean {np.mean(vals):.3f}',23.5,'b',col)
    p.text(833,241,'B    /    CROSS-GRADING',19,'b',TEAL)
    p.text(833,286,'Two judges, four sets of files',31,'strong')
    p.text(834,330,'The 12 automatic grades stay fixed in each mean of 29.',22,'r',MUTE)
    p.text(834,398,'Actor',20.5,'s',MUTE)
    p.text(992,398,'Procedure',20.5,'s',MUTE)
    for x0,a in zip([1233,1419],'MQ'):
        p.text(x0,398,MODEL[a]+' judge',20.5,'s',MUTE,'center')
    p.rule(833,424,1536,424,INK,1.5)
    for j,(a,b) in enumerate(ARMS):
        y=470+72*j
        p.text(833,y,MODEL[a],23.5,'b')
        p.text(992,y,'General' if b=='general' else 'Full',22.5,'s',INK)
        for xc,judge in zip([1233,1419],'MQ'):
            v=grades(data,a,b,judge).mean()
            p.rect(xc-91,y-34,180,67,score_color(v))
            p.text(xc,y,f'{v:.4f}',29,'b',label_color(score_color(v)),'center')
        if j==1:p.rule(833,y+36,1138,y+36,GRID,1)
    g=[abs(float(r['grade_M'])-float(r['grade_Q'])) for r in data.values() if r['grading']!='checks' and r['kit_export']=='ok']
    assert len(g)==65
    p.text(834,750,f'Median absolute difference on {len(g)} replayed pairs   {np.median(g):.3f}.',21.6,'s',INK,maxw=700)
    p.text(834,779,'Three empty Qwen exports scored zero without a second judge.',20.6,'r',MUTE)
    p.foot('A is an earlier pilot. In B the actor judged its own work first. The differences combine judge choice and repeat variability.',
        'LOCAL GRADES    /    0 TO 1')
    p.save('judges')


def protection():
    p=Plate()
    v=rows('threshold.csv')
    levels=sorted(set(float(r['gamma']) for r in v))
    assert levels==[0,.5,1,1.5,2,3,4]
    groups=[[r for r in v if float(r['gamma'])==g] for g in levels]
    assert all(len(q)==128 for q in groups)
    band=np.array([np.percentile([float(r['premium_pct']) for r in q],[10,50,90]) for q in groups])
    hit=np.array([sum(int(r['passes_at_1_5']) for r in q) for q in groups])
    p.header('10','Synthetic stress test','How much protection did the extra cost buy?',
        'A plant must supply enough power and stay below a weight limit. Four module types can each vary within a specified range.')
    p.rule(800,227,800,788,GRID,1.4)
    for i,(tag,title,note) in enumerate([
        ('COST','Price of a larger safety margin','Percentage above the cheapest nominal plant'),
        ('COVERAGE','Would the design survive 1½ shocks?','Designs meeting both limits at a common test level')]):
        start=65+i*760
        p.text(start,241,'AB'[i]+'    /    '+tag,19,'b',TEAL)
        p.text(start,289,title,30,'strong',maxw=706)
        p.text(start,334,note,22,'r',MUTE)
        X=lambda u:start+73+u*150
        Y=lambda a:664-261*a/(30 if i==0 else 128)
        for h in ([0,10,20,30] if i==0 else [0,32,64,96,128]):
            p.text(start+52,Y(h),str(h)+('%' if not i else ''),19,'s',MUTE,'right')
            p.rule(start+70,Y(h),start+682,Y(h),GRID,1.1)
        p.rule(X(1.5),383,X(1.5),667,RED,1.8,(0,(3,3)),z=4)
        for g in levels:
            p.text(X(g),693,f'{g:g}',19.2,'b' if g==1.5 else 's',RED if g==1.5 else MUTE,'center')
        if i==0:
            p.poly([(X(g),Y(t)) for g,t in zip(levels,band[:,0])]+
                   [(X(g),Y(t)) for g,t in zip(levels[::-1],band[::-1,2])],'#D2E8E3',z=1)
            p.path([(X(g),Y(t)) for g,t in zip(levels,band[:,1])],TEAL,3.6)
            for g,t in zip(levels,band[:,1]):p.dot(X(g),Y(t),6.6,RED if g==1.5 else TEAL,PAPER,1.3)
            p.text(X(1.5)-18,Y(band[3,1])-33,f'{band[3,1]:.2f}%',23,'b',RED,'right')
            p.text(X(4)-2,Y(band[-1,1])-31,f'{band[-1,1]:.2f}%',21.3,'b',TEAL,'right')
        else:
            for g,count in zip(levels,hit):
                col=RED if g==1.5 else TEAL
                p.rule(X(g),Y(0),X(g),Y(count),blend(PAPER,col,.27),17)
                p.dot(X(g),Y(count),7.3,col,PAPER,1.5)
                p.text(X(g),Y(count)-24,str(count),21,'b',col,'center')
        p.text(start+366,735,'Shock budget used to select the plant',22,'s',INK,'center')
        p.text(start+365,780,('Median premium and central 80% of 128 cases.' if not i else
            'All 896 designs matched exhaustive minimum costs.'),20.9,'r',MUTE,'center')
    p.foot('One shock uses the full tolerance on one coefficient. A budget of 1½ can also be spread across all four coefficients in a row.',
           '128 SYNTHETIC PLANTS')
    p.save('protection')



def revisions():
    p=Plate()
    data={s['intervention']:s for s in rows('revisions.csv')}
    ex=js('revisions.json')
    old,new=ex['original'],ex['shared_scale']
    assert old['minutes']==new['minutes'] and old['watts']*10==new['watts']
    assert len(data)==10 and {int(r['fixtures']) for r in data.values()}=={160}
    p.header('06','Revision control','A file can go stale without a single byte changing',
             'A meter reading was corrected after the first check. The package still agrees with itself. Which test asks for a second look?',47)
    p.rule(713,221,713,790,GRID,1.3)
    p.text(65,240,'A    /    ONE METER READING',19,'b',TEAL)
    p.text(65,288,'What the latest record says',30.5,'strong')
    p.text(66,333,'Synthetic meter '+ex['zone']+f' ran for {old["minutes"]} minutes.',22,'r',MUTE)
    p.text(66,405,'Source',20,'s',MUTE)
    p.text(456,405,'Power',20,'s',MUTE,'right')
    p.text(657,405,'Energy',20,'s',MUTE,'right')
    p.rule(65,430,657,430,INK,1.4)
    for i,(label,v,col) in enumerate([('Issued copy',old,INK),('Updated record',new,RED)]):
        y=478+95*i
        p.text(66,y,label,23.5,'b',col)
        p.text(456,y,f'{v["watts"]:,} W',27,'s',col,'right')
        p.text(657,y,f'{v["kWh"]} kWh',27,'b',col,'right')
        p.rule(65,y+46,657,y+46,GRID,1.1)
    p.text(65,666,'Energy in kWh = watts × minutes / 60,000',23,'s',TEAL)
    p.text(65,714,'The old calculation is still correct for the old input.',22,'r',MUTE,maxw=609)
    p.text(65,751,'Only the external reading has changed.',22,'r',MUTE)
    p.text(763,240,'B    /    FLAGS FOR REVIEW',19,'b',TEAL)
    p.text(763,288,'What each check noticed',30.5,'strong')
    p.text(764,333,'160 packages per row, tested before and after each edit.',22,'r',MUTE)
    p.text(764,407,'Change since last check',20,'s',MUTE)
    cols=[(1132,'changed_file','File bytes'),(1299,'internal_relation','Two files\nin package'),
          (1462,'current_source_relation','Current\nsource')]
    for x,k,title in cols:p.text(x,399,title,20.8,'s',MUTE,'center',space=.97)
    p.rule(763,436,1536,436,INK,1.4)
    plots=[('original','None'),('reorder','Harmless row reorder'),('swap_values','Two values swapped'),
           ('shared_scale','Both files scaled by 10'),('source_revision','New source, old files')]
    for j,(mode,title) in enumerate(plots):
        y=471+j*59
        item=data[mode]
        p.text(764,y,title,21.6,'b' if j==4 else 's',INK,maxw=276)
        if j<4:p.rule(764,y+29.5,1042,y+29.5,GRID,1)
        for x,key,label in cols:
            v=int(item[key])
            assert v in {0,160}
            unexpected=(v>0)!=bool(int(item['should_revisit']))
            fc='#F8E3D7' if unexpected else TEAL if v else SOFT
            p.rect(x-77,y-27,154,54,fc)
            p.text(x,y,v,24,'b',RED if unexpected else PAPER if v else MUTE,'center')
    p.rect(765,761,18,18,'#F8E3D7')
    p.text(795,770,'Unnecessary review or missed defect',20.5,'s',RED)
    p.foot('We assigned the sources in advance. Five of ten synthetic conditions are shown. The test measures alerts before any model or repair.',
           '160 MATCHED FIXTURES')
    p.save('revisions')


def installation():
    base=rows('installation.csv')[0]
    hist=rows('layouts.csv')
    assert float(base['required_pct'])==0.
    h={i:sum(int(r['count']) for r in hist if float(r['required_pct'])==0.
          and int(r['margin_floor_K'])==i) for i in range(-11,1)}
    assert sum(h.values())==int(base['all_n'])==1260
    assert max(h.values())<250 and h[0]==1
    p=Plate()
    p.header('11','Installation sensitivity','Only one of 1,260 layouts met the heat limit',
             'The order, loads and cable sizes stay fixed. Only the occupied ducts change. These counts describe one design.',49)
    p.text(65,244,'A    /    EACH LAYOUT COUNTS ONCE',20,'x',TEAL)
    p.text(65,288,'How close was the next layout?',32,'strong',INK)
    p.text(65,336,'Layouts in each 1 K interval',22,'s',MUTE)
    X=lambda v:125+(v+11)*57
    Y=lambda v:673-v*1.12
    for v in range(0,251,50):
        p.rule(X(-11),Y(v),X(1),Y(v),GRID if v else INK,1.25)
        p.text(107,Y(v),v,19.5,'s',MUTE,'right')
    for k,n in h.items():
        p.rect(X(k)+2,Y(n),53,Y(0)-Y(n),TEAL if k>=0 else '#D38767',z=3)
    for k in (-11,-9,-7,-5,-3,-1,0,1):
        p.text(X(k),701,str(k).replace('-','−'),19,'s',TEAL if k==0 else MUTE,'center')
    p.rule(X(0),372,X(0),675,TEAL,2.1,'--',4)
    p.text(X(0)-11,383,'Limit',20.5,'b',TEAL,'right')
    p.text(466,745,'Smallest temperature margin in the layout (K)',23,'s',INK,'center')
    p.text(66,788,'Negative margins exceed the limit. The final bar represents just one layout.',20.6,'r',MUTE,maxw=765)
    p.dot(X(.5),Y(1),5.5,TEAL,PAPER,1.4)
    p.path([(X(.5),Y(1)-8),(X(.5),511),(819,511)],TEAL,1.6)
    p.text(806,482,'1',25,'b',TEAL,'center')
    p.rule(865,229,865,797,GRID,1.4)
    p.text(914,244,'B    /    ASSUMPTIONS MATTER',20,'x',TEAL)
    p.text(914,287,'What if the ground is warmer?',31,'strong',INK,maxw=620)
    p.text(914,335,'Change in ambient temperature',21.5,'s',MUTE)
    p.text(1534,335,'Within limit',21.5,'s',MUTE,'right')
    for j,(label,t) in enumerate([('1 K colder',-1),('As modeled',0),('1 K warmer',1)]):
        y=386+55*j
        p.rule(914,y-28,1536,y-28,GRID,1.2)
        if t==0:p.rect(912,y-27,627,54,'#DEEEE8',z=1)
        p.text(927,y,label,23,'b' if t==0 else 's',TEAL if t==0 else INK)
        p.text(1521,y,f'{sum(n for b,n in h.items() if b>=t)} of 1,260',24,'b',TEAL if t==0 else INK,'right')
    p.rule(914,523,1536,523,GRID,1.2)
    p.text(915,573,'Issued layout',21.5,'s',MUTE)
    p.text(1230,573,'Best alternative',21.5,'s',MUTE)
    for v,x,c in [('issued_margin_K',914,TEAL),('best_other_margin_K',1229,RED)]:
        p.text(x,621,f'{float(base[v]):+.3f} K'.replace('-','−'),39,'strong',c)
    p.text(914,694,'All 12 swaps across circuits and all 16 moves into an\nempty duct exceeded the limit. Checking quantities\nalone would miss every one of these changes.',23.5,'r',INK,v='top',space=1.2,maxw=622)
    p.foot('Thermal screen only. The ambient shift leaves material properties fixed. A census of layouts cannot predict field risk.',
           'ONE CABLE ORDER')
    p.save('installation')


def interfaces():
    p=Plate()
    p.header('12','Changing the interface','Which check runs when a filename changes?',
             'The first decision can change with the spelling of a file. A separate experiment tested the fallback on artificial requests.')
    p.rule(799,221,799,797,GRID,1.3)
    p.text(65,242,'A    /    FIRST DECISION ON 29 BRIEFS',19.6,'b',TEAL)
    p.text(65,286,'Add a revision suffix',32,'strong')
    p.text(65,329,'Example     flow.csv     →     flow_R2.csv',23,'s',MUTE)
    counts={}
    for r in rows('selector.csv'):
        if r['intervention']!='revision':continue
        key=(r['original'],r['selected'])
        counts[key]=counts.get(key,0)+int(r['tasks'])
    assert counts=={('narrow','narrow'):2,('narrow','office'):2,('narrow','general'):12,('office','office'):13}
    p.text(66,391,'Original text',20.5,'s',MUTE)
    p.text(743,391,'With suffix',20.5,'s',MUTE,'right')
    def ribbon(y,v,n,col):
        x1,x2=246,552
        h=8*n
        t=np.linspace(0,1,80)
        edge=[(x1+(x2-x1)*z,y+(v-y)*z*z*(3-2*z)) for z in t]
        p.poly([*edge,*[(x,y+h) for x,y in reversed(edge)]],blend(PAPER,col,.37),z=3)
        p.rect(x1-11,y,11,h,col,z=4)
        p.rect(x2,v,11,h,col,z=4)
    ribbon(436,423,2,TEAL)
    ribbon(454,477,12,RED)
    ribbon(552,603,2,GOLD)
    ribbon(620,621,13,BLUE)
    p.text(66,503,'Narrow     16',24,'b',INK)
    p.text(66,672,'Office       13',24,'b',INK)
    p.text(580,429,'2    Narrow',23.5,'b',TEAL)
    p.text(580,524,'12   General',23.5,'b',RED)
    p.text(580,654,'15   Office',23.5,'b',BLUE)
    p.text(580,689,'13 kept it, 2 joined',18.5,'s',MUTE,maxw=194)
    p.text(66,769,'Whitespace changes alone preserved all 29 first choices.',21.3,'r',MUTE,maxw=705)
    p.text(842,242,'B    /    SYNTHETIC ARCHIVE REVIEW',19.6,'b',TEAL)
    p.text(842,286,'Recover every file and label',32,'strong')
    p.text(842,329,'Briefs with an exact list of requirements',22,'s',MUTE)
    p.text(843,390,'Local actor',20.5,'s',MUTE)
    p.text(1345,390,'Before',20.5,'s',MUTE,'right')
    p.text(1533,390,'After',20.5,'s',TEAL,'right')
    def exact(stem,n):
        r=rows('contracts_'+stem+'.csv')
        assert len(r)==n
        return sum(int(z['exact']) for z in r)
    for j,(n,label) in enumerate([(24,'Three files at root'),(12,'Two files in subfolders')]):
        base=437+j*173
        p.rule(842,base-22,1535,base-22,GRID,1.3)
        p.text(842,base,label,21,'b',INK)
        for i,k in enumerate(['m','q']):
            y=base+47+50*i
            u=exact(('transfer_' if j else '')+k,n)
            v=exact(('revision_transfer_' if j else 'revised_')+k,n)
            p.text(843,y,MODEL[k.upper()],22,'s')
            start=978
            for value,yy,col in [(u,y-8,'#93A6AB'),(v,y+7,TEAL)]:
                for d in range(n):
                    w=255/n
                    p.rect(start+w*d,yy-5.8,w-1.6,11.6,col if d<value else SOFT)
            p.text(1345,y,f'{u} / {n}',23.2,'s',MUTE,'right')
            p.text(1533,y,f'{v} / {n}',24.5,'b',TEAL,'right')
    p.text(843,769,'Changes to the prompt and reader were tested together.',21.3,'r',MUTE,maxw=698)
    p.foot('A stops before any file is opened. B supplies the archive. An exact label list still misses a changed numerical value.',
           'NO BENCHMARK GRADES')
    p.save('interfaces')


def placement():
    p=Plate()
    p.header('13','Design under installation error','A cooler cable can need a larger ground wire',
             'What would it cost to let the installer rearrange every set within its duct bank? The circuit duties stay fixed.')
    data=rows('placements.csv')
    d={(x['condition'],x['requested_K']):x for x in data}
    checks=js('rearrangement.json')
    assert len(d)==13 and all(int(v['found']) for v in data)
    p.rule(737,226,737,796,GRID,1.3)
    p.text(64,244,'A    /    WORST CASE',19,'b',TEAL)
    p.text(64,290,'Pair heat with influence',32,'strong')
    p.text(65,370,'Fix one receiving duct. Its greatest temperature rise\ncomes from matching the largest heat source with\nthe strongest thermal link, then the next largest pair.',22.8,'r',MUTE,space=1.15)
    p.text(65,448,'Three neighboring positions, illustrative units',20.5,'s',MUTE)
    q=[3.,2.,0.]
    h=[.4,.2,.1]
    for j,(lab,power,color) in enumerate([('Opposite order',q[::-1],MUTE),('Same order',q,TEAL)]):
        x=65+327*j
        p.rule(x,472,x+291,472,GRID,1.25)
        p.text(x,500,lab,22.4,'s',INK)
        p.text(x+290,500,f'{sum(a*b for a,b in zip(power,h)):.1f} K',24,'b',color,'right')
        for i,(a,b) in enumerate(zip(power,h)):
            y=550+41*i
            p.rect(x,y-11,90,22,SOFT)
            p.rect(x+90-90*a/3,y-11,90*a/3,22,color)
            p.text(x+104,y,f'{a:g}',20,'s',INK)
            p.text(x+132,y,'×',20,'r',MUTE)
            p.text(x+154,y,f'{b:.1f}',20,'s',INK)
            p.rect(x+202,y-11,88,22,SOFT)
            p.rect(x+202,y-11,88*b/.4,22,blend(RED,PAPER,.22))
    p.text(66,681,'Heat (W/m)  ×  influence (K·m/W).  Zero marks a vacancy.',19.6,'r',MUTE)
    c=checks['cable']
    p.text(65,756,f'The sorted bound agreed with full enumeration of\n{c["placements"]:,} layouts across {c["bank_orders"]} orders for individual banks.',22.7,'s',INK,space=1.16)
    p.text(791,244,'B    /    COST OF THE GUARANTEE',19,'b',TEAL)
    p.text(791,290,'Premium over the original order',32,'strong')
    p.text(791,348,'Minimum thermal margin in every permitted layout',22.4,'r',MUTE)
    p.text(792,401,'Additional condition',21.2,'s',MUTE)
    for j,k in enumerate(['0','1','2','5']):
        p.text(1113+j*120,401,k+' K',21.2,'s',MUTE,'center')
    for i,(key,name) in enumerate([('thermal','None'),('no_larger','Ground adequate'),('exact','Ground exact')]):
        y=426+i*67
        p.text(792,y+31,name,23.5,'b',TEAL if i==1 else INK)
        for j,k in enumerate(['0','1','2','5']):
            a=float(d[key,k]['cost_index'])-100
            x=1055+j*120
            focus=i==1 and j==0
            p.rect(x,y,116,62,TEAL if focus else blend('#F1F4F0','#B4CFCD',a/12.))
            p.text(x+58,y+31,f'{a:.2f}%',23.6,'b' if focus else 's',PAPER if focus else INK,'center')
    r=d['thermal','0']
    s=d['no_larger','0']
    p.text(792,709,f'The least expensive thermal solution needs a larger grounding\nconductor in {int(r["larger_required"]):,} of {int(r["combinations"]):,} layouts. With a {float(s["cost_index"])-100:.2f}% premium,\nthe selected grounding wires cover every recalculated size.',23,'r',INK,space=1.17)
    p.foot('Grounding uses the project rule at nominal ambient. Costs refer to the same finite menu of candidate orders.','ONE PROJECT    /    TWO BANKS')
    p.save('placement')


def effort():
    p=Plate()
    data=rows('effort.csv')
    grid=rows('effort_seeds.csv')
    assert len(data)==12 and len(grid)==180
    counts=[int(r['attempts']) for r in data]
    assert counts==sorted(counts)
    grades=[float(r['site_score']) for r in data]
    plateau=next(k for k in range(len(data)) if all(v==1. for v in grades[k:]))
    ref=data[plateau]
    assert counts[plateau]<=64
    e={(int(r['seed']),int(r['attempts'])):r['status'] for r in grid}
    n_ok=lambda n:sum(e[s,n]=='clean' for s in range(710,730))
    p.header('14','Search budget','One perfect score can hide an unreliable search',
             'Only the campus layout budget changes. One experiment uses the kit. The other repeats the search with twenty seeds.')
    p.rule(799,221,799,792,GRID,1.3)
    p.text(65,241,'A    /    KIT MEASUREMENTS',19,'b',TEAL)
    p.text(65,281,'Development mean vs. layouts tried',31,'strong')
    p.text(65,326,'One search seed. The other 28 grades stay fixed.',21.5,'r',MUTE)
    values=[float(r['standardized_mean']) for r in data]
    lo=.005*math.floor((min(values)-.0018)/.005)
    hi=.005*math.ceil((max(values)+.0018)/.005)
    X=lambda n:144+math.log(n/4)/math.log(3000)*595
    Y=lambda v:602-(v-lo)/(hi-lo)*205
    for v in np.arange(lo,hi+.0001,.01 if hi-lo>.041 else .005):
        p.rule(138,Y(v),749,Y(v),GRID,1.2)
        p.text(122,Y(v),f'{v:.3f}',18.7,'s',MUTE,'right')
    for n in [4,16,64,256,1024,3000,12000]:
        p.rule(X(n),602,X(n),610,MUTE)
        p.text(X(n),629,f'{n:,}',18.5,'s',MUTE,'center')
    p.text(441,664,'Layout attempts  ·  logarithmic scale',20.5,'s',MUTE,'center')
    p.rule(X(counts[plateau]),Y(values[plateau]),X(12000),Y(values[-1]),TEAL,2.4)
    for i,(n,r) in enumerate(zip(counts,data)):
        col=RED if i==plateau else TEAL
        p.dot(X(n),Y(values[i]),6.7 if i!=plateau else 8.6,col,PAPER,2,z=8 if i==plateau else 6)
    x=X(counts[plateau]);y=Y(values[plateau])
    p.path([(x,y-8),(x,369),(362,369)],RED,1.45)
    p.text(374,369,f'{counts[plateau]} attempts   ·   site grade 1.000',21.6,'b',RED,maxw=375)
    p.text(748,y+36,f'{values[-1]:.5f} on 29',21,'b',TEAL,'right')
    p.text(65,727,f"At {counts[plateau]} attempts, {ref['retained']} layouts passed the geometric screen.\nAt 12,000, {int(data[-1]['retained']):,} passed. The kit grade was the same.",22.3,'s',INK,space=1.18)
    p.text(844,241,'B    /    INTERNAL TESTS',19,'b',TEAL)
    p.text(844,281,'When did each seed find a plan?',31,'strong')
    p.text(844,326,'Fixed constraints. Each row repeats one seed.',21.5,'r',MUTE)
    levels=[n for n in counts if n<=64]
    assert len(levels)==9
    ux=lambda j:966+66*j
    p.text(844,374,'Attempts',19.8,'s',MUTE)
    colors={'no_layout':RED,'clean':TEAL,'flagged':'#D1DAD7'}
    for j,n in enumerate(levels):
        x=ux(j)
        p.text(x,374,n,20.5,'s',INK,'center')
        for i,k in enumerate(range(710,730)):
            y=399+i*13
            p.rect(x-30.5,y-5.8,61,11.3,colors[e[k,n]])
            if j==0 and i in (0,5,10,15,19):p.text(915,y,k,17.4,'s',MUTE,'right')
        p.text(x,680,n_ok(n),22.5,'b',TEAL,'center')
    p.text(844,680,'Clean',19.8,'s',TEAL)
    for x,label,col in [(845,'Clean',TEAL),(986,'Flagged',colors['flagged']),(1142,'No layout',RED)]:
        p.rect(x,711,15,14,col)
        p.text(x+22,719,label,19.5,'s',INK)
    p.text(844,769,f'{n_ok(32)} of 20 seeds passed at 32 attempts, {n_ok(64)} at 64.',22.7,'s',INK)
    p.foot('A uses first measurements, with seven follow-up runs. B tests the same project without model calls or kit grades.',
           'MINISTRAL    /    CAMPUS')
    p.save('effort')


def stability():
    p=Plate()
    layers={r['task']:r for r in rows('stability.csv') if r['left']=='reader' and r['right']=='release'}
    earlier={r['task']:r for r in rows('intermediate.csv')}
    later={r['task']:r for r in rows('release.csv')}
    same=lambda k:layers[k]['all_members']==layers[k]['digest_only']=='1'
    assert len(layers)==10 and sum(map(same,layers))==6
    order=sorted(layers,key=lambda k:(not same(k),NAMES[k]))
    p.header('15','Repeatability','How stable is a document grade?',
        'Each row compares two generations. Within each panel, the same saved files and final message were judged twice.')
    p.text(65,241,'RUBRIC TASKS',19,'b',TEAL)
    p.rect(221,232,15,15,INK)
    p.text(247,240,'First',20,'s',MUTE)
    p.dot(324,240,8,TEAL)
    p.text(342,240,'Replay',20,'s',MUTE)
    p.text(65,293,'Task',20,'s',MUTE)
    p.text(395,293,'Parts',20,'s',MUTE,'center')
    panels=[(earlier,'reader','Earlier reader'),(later,'submitted_files','Release')]
    for j,(group,col,title) in enumerate(panels):
        x=498+533*j
        p.text(x,240,title,27,'strong',INK)
        p.text(x+494,240,'Ministral',18.5,'s',MUTE,'right')
        for a in (0,.25,.5,.75,1):
            v=x+342*a
            p.rule(v,314,v,710,GRID,1.05)
            p.text(v,293,f'{a:g}',18.9,'s',MUTE,'center')
        p.text(x+412,293,'First',19.1,'s',INK,'right')
        p.text(x+497,293,'Replay',19.1,'s',TEAL,'right')
    for i,k in enumerate(order):
        y=330+39*i+(9 if i>=6 else 0)
        if i==6:p.rule(64,y-24,1536,y-24,INK,1.35)
        p.text(65,y,NAMES[k],21.4,'s',INK,maxw=256)
        p.rect(339,y-15,110,30,'#DEEEE8' if same(k) else '#F6E9E0')
        p.text(394,y,'Same' if same(k) else 'Changed',19.7,'s',TEAL if same(k) else RED,'center')
        for j,(group,col,_) in enumerate(panels):
            x=498+533*j
            a,b=(float(group[k][(col+t).replace('submitted_files_replay','submitted_replay')]) for t in ('','_replay'))
            u,v=x+342*a,x+342*b
            p.rule(u,y,v,y,SLATE,3.8,z=3)
            p.rect(u-7.5,y-7.5,15,15,INK,PAPER,1.3,z=4)
            p.dot(v,y,7.8,TEAL,PAPER,1.85,z=5)
            p.text(x+412,y,f'{a:.3f}',20.8,'s',INK,'right')
            p.text(x+497,y,f'{b:.3f}',20.8,'s',TEAL,'right')
    p.rule(64,724,1536,724,INK,1.2)
    p.text(65,765,'Mean on these ten tasks',22.4,'b',INK)
    for j,(group,col,_) in enumerate(panels):
        x=498+533*j
        a,b=[np.mean([float(group[k][(col+t).replace('submitted_files_replay','submitted_replay')]) for k in order]) for t in ('','_replay')]
        gap=np.mean([abs(float(group[k][col])-float(group[k][col.replace('submitted_files','submitted')+'_replay'])) for k in order])
        p.text(x,765,f'Mean absolute shift  {gap:.3f}',21.7,'s',MUTE)
        p.text(x+412,765,f'{a:.3f}',23.2,'b',INK,'right')
        p.text(x+497,765,f'{b:.3f}',23.2,'b',TEAL,'right')
    p.foot('Same means every unpacked Word member matched across versions. Only the verified file digest changed in the message.',
           '10 TASKS    /    40 GRADES')
    p.save('stability')


def information():
    p=Plate()
    data=rows('information.csv')
    r={(x['slots'],int(x['limit'])):x for x in data if x['condition']=='no_larger'}
    assert len(data)==42 and len(r)==14
    p.header('16','Placement information','Why a vacant duct can be worth checking',
        'Assume the quantities are right. Which positions must match the drawing to rule out overheating or an undersized ground?')
    p.rule(851,225,851,797)
    p.text(65,241,'A    /    WHOLE PROJECT',19,'b',TEAL)
    p.text(64,286,'Price of the least expensive order',32,'strong')
    p.text(65,329,'Premium over the original price, within the same menu',22,'r',MUTE)
    X=lambda k:147+k*78.5
    Y=lambda v:692-v*63.5
    def price(s,k):return float(r[s,k]['cost_index'])-100
    for level in range(6):
        y=Y(level)
        p.rule(121,y,799,y,INK if level==0 else GRID,1.3)
        p.text(106,y,str(level)+'%',19.6,'s',MUTE,'right')
    for k in range(9):p.text(X(k),725,k,20,'s',MUTE,'center')
    p.text(458,776,'Positions known to match the issued drawing',21.5,'s',INK,'center')
    p.path([(X(i),Y(price('occupied',i))) for i in range(9)],BLUE,3)
    p.path([(X(i),Y(price('all',i))) for i in range(5)],TEAL,3.8,z=4)
    def mark(x,y,group):
        if group=='occupied':
            p.dot(x,y,10.6,PAPER,BLUE,3.2)
        else:
            p.rect(x-5.8,y-5.8,11.6,11.6,TEAL,z=7)
    for s,kmax in [('occupied',8),('all',4)]:
        for i in range(kmax+1):
            mark(X(i),Y(price(s,i)),s)
    p.rect(472,362,322,95,PAPER,z=3)
    for j,(s,txt) in enumerate([('occupied','Occupied positions only'),('all','Vacancies allowed')]):
        mark(503,401+38*j,s)
        p.text(528,401+38*j,txt,21.5,'s',INK)
    for k,s in [(0,'all'),(3,'all'),(6,'occupied')]:
        h=price(s,k)
        dx=43 if k==3 else 0
        p.rect(X(k)+dx-31,Y(h)-41,62,24,PAPER,z=6)
        p.text(X(k)+dx,Y(h)-29,f'{h:.2f}%',20,'b',INK,'center')
    p.text(899,241,'B    /    ILLUSTRATION',19,'b',TEAL)
    p.text(898,286,'Knowing the counts changes the test',31.5,'strong',maxw=643)
    p.text(899,329,'Suppose two ducts carry A, one carries B and one is empty.',21.7,'r',MUTE)
    for i,label in enumerate(['A','A','B','Empty']):
        x=960+i*164
        shade=TEAL if i>1 else MUTE
        p.dot(x,419,51,blend(PAPER,TEAL,.09) if i>1 else PAPER,shade,2.4)
        p.dot(x,419,43,PAPER,shade,1.25)
        p.text(x,419,label,25 if i==3 else 32,'b',shade,'center')
        p.text(x,502,'Confirm' if i>1 else 'Infer',21,'s',shade,'center')
    p.text(899,550,'Confirm B and the vacancy. Both remaining positions must be A.',21.7,'r',INK,maxw=641)
    p.rule(899,593,1536,593)
    p.text(899,633,'IN THE PROJECT',19,'b',TEAL)
    best=r['all',4]
    assert best['pass_layouts']==best['max_consistent']==best['sufficient_sets']=='1'
    assert best['all_sets']=='715' and r['occupied',8]['minimum']=='8'
    p.text(898,687,'1 in 715',42,'strong',TEAL)
    p.text(1095,672,'Only one four-position subset pins down',22.4,'s')
    p.text(1095,704,'the original layout. It includes vacancies.',22.4,'s')
    p.text(899,764,'With occupied positions alone, eight matches are necessary.',21.6,'r',MUTE)
    p.foot('At each budget the order is reoptimized. Each observation fixes one label. A mismatch requires review.',
           'CONDITIONAL MODEL    /    2 BANKS')
    p.save('information')


def mesh():
    t={(r['transfer'],int(r['level'][1:])):r for r in rows('mesh.csv')}
    assert len(t)==12
    p=Plate()
    p.header('17','Wind analysis','A stable wall reaction can hide a local peak',
             'The design stayed fixed. Each step halved the cell width. At the finest level, four cells exceeded the modeled limit.')
    p.text(64,244,'A    /    WHAT THE DESIGN CHECK SEES',20,'x',TEAL)
    p.text(881,244,'B    /    DOES THE SUPPORT MODEL MATTER?',20,'x',TEAL)
    p.text(64,293,'Maximum shear demand divided by local capacity',24,'b')
    p.text(881,293,'Level 4, using the same materials and wind cases',24,'b')
    p.rule(841,235,841,790,GRID)
    x=[144,318,492,666]
    def y(r):return 702-(r-.50)*347
    p.rect(120,y(1.46),551,y(1.)-y(1.46),blend(PAPER,RED,.06))
    for v in (.50,.75,1,1.25):
        p.rule(120,y(v),671,y(v),RED if v==1 else GRID,1.7 if v==1 else 1.15,'--' if v==1 else '-')
        p.text(109,y(v),f'{v:.2f}',19,'m',RED if v==1 else MUTE,'right')
    p.text(127,y(1)-19,'CAPACITY',17.5,'b',RED)
    for i,xi in enumerate(x):
        r=t['snap',i+1]
        p.text(xi,735,'L'+str(i+1),22,'b',INK,'center')
        p.text(xi,768,f"{int(r['cells']):,}",19,'m',MUTE,'center')
    p.text(725,768,'cells',19,'r',MUTE)
    for field,col in [('utilization',RED),('l2_utilization',TEAL)]:
        pts=[(xi,y(float(t['snap',j+1][field]))) for j,xi in enumerate(x) if t['snap',j+1][field]]
        p.path(pts,col,3.8,z=4,dash='-' if col==RED else (0,(5,3)))
        for j,(u,v) in enumerate(pts):
            if col==RED:
                p.dot(u,v,8,col,PAPER,2,z=6)
            else:
                p.rect(u-7,v-7,14,14,PAPER,col,2.7,z=5)
            val=(702-v)/347+.5
            if col==RED:
                offset=26 if j==2 else -28
                p.text(u,v+offset,f'{val:.3f}',20.5,'b',col,'center')
            elif j==2:
                p.text(u+18,v,f'{val:.3f}',21,'b',col)
    p.text(407,387,'Cell maximum',22.5,'b',RED)
    p.arrow(552,401,602,455,RED,1.6,11)
    p.text(355,657,'After averaging over L2 squares',21.5,'b',TEAL)
    p.arrow(435,637,459,609,TEAL,1.55,11)
    p.text(883,361,'Transfer to the spring',19.8,'s',MUTE)
    p.text(1290,361,'Cell peak',19.8,'s',MUTE,'right')
    p.text(1535,361,'L2 averages',19.8,'s',MUTE,'right')
    p.rule(881,385,1535,385,INK,1.6)
    for j,(k,label) in enumerate([('snap','Nearest node, as issued'),('point','Exact midpoint'),('width','Full support width')]):
        r=t[k,4]
        assert int(r['zones_over'])==2 and int(r['cells_over'])==4
        v=422+63*j
        p.text(882,v,label,23,'b' if not j else 'r')
        p.text(1290,v,f"{float(r['utilization']):.3f}",22,'m',RED,'right')
        p.text(1535,v,f"{float(r['l2_utilization']):.3f}",22,'m',TEAL,'right')
        p.rule(881,v+31,1535,v+31)
    a,b=t['snap',3],t['snap',4]
    diff=lambda k:abs(1-float(a[k])/float(b[k]))
    p.text(882,623,'LAST REFINEMENT    /    RELATIVE TO LEVEL 4',18.5,'x',TEAL)
    p.text(881,679,f"{diff('reference'):.3%}",40,'strong',INK)
    p.text(1197,679,f"{diff('cell_peak'):.1%}",40,'strong',RED)
    p.text(883,729,'Wall reaction',22,'s')
    p.text(1198,729,'Peak cell shear',22,'s')
    p.text(883,776,'Averaging changes the question. It cannot certify capacity.',22,'r',MUTE)
    p.foot('Signed shear is averaged before taking maxima over areas and load cases. The last grid extends the delivered calculation.',
           'ONE DESIGN    /    12 SOLVES')
    p.save('mesh')

def differences():
    raw=rows('release.csv')
    assert len(raw)==29
    d=lambda r:float(r['submitted_qwen'])-float(r['submitted_replay'])
    entries=sorted((r for r in raw if r['grading']=='rubric' and int(r['shared'])),key=d)
    mixed=[r for r in raw if r['grading']=='checks-judge' and int(r['shared'])]
    assert len(entries)==10 and len(mixed)==3
    assert all(not d(r) for r in raw if r not in entries+mixed)
    ma=np.mean([abs(d(r)) for r in entries])
    mean=np.mean([d(r) for r in entries])
    means=[np.mean([float(r[k]) for r in raw]) for k in ('submitted_replay','submitted_qwen')]
    assert sum(d(r)>0 for r in entries)==sum(d(r)<0 for r in entries)==5
    assert abs(sum(d(r) for r in entries+mixed)/29-(means[1]-means[0]))<1e-10
    p=Plate()
    p.header('18','Release replays','Nearly identical averages, very different grades',
             'The same submitted files and final messages went to each local judge. Five rubric grades went up and five went down.',48)
    p.text(64,239,'A    /    ALL TEN PUBLISHED RUBRIC TASKS',19.2,'x',TEAL)
    p.text(1146,239,'B    /    WHAT CANCELS OUT',19.2,'x',TEAL)
    p.rule(1114,224,1114,787,GRID,1.3)
    p.text(64,297,'Task',20.5,'s',MUTE)
    p.text(359,297,'Ministral',20,'s',MUTE,'right')
    p.text(472,297,'Qwen',20,'s',MUTE,'right')
    p.text(804,268,'Qwen minus Ministral',20,'b',INK,'center')
    p.rule(64,323,1084,323,INK,1.3)
    scale=lambda a:805+a*343
    for v in [-.75,-.5,-.25,0,.25,.5,.75]:
        x=scale(v)
        p.rule(x,323,x,784,INK if v==0 else GRID,1.5 if v==0 else 1.0)
        p.text(x,298,'0' if not v else f'{v:+.2f}'.replace('-','−'),18.8,'s',MUTE,'center')
    for j,r in enumerate(entries):
        y=347+j*46
        v=d(r)
        a,b=float(r['submitted_replay']),float(r['submitted_qwen'])
        p.text(64,y,NAMES[r['task']],21.4,'s',maxw=215)
        p.text(359,y,f'{a:.3f}',20,'m',INK,'right')
        p.text(472,y,f'{b:.3f}',20,'m',INK,'right')
        if j<9:p.rule(64,y+23,472,y+23,GRID,.85)
        u=scale(v)
        col=TEAL if v>0 else RED
        p.rect(min(805,u),y-9,abs(u-805),18,col,z=4)
        p.text(u+(10 if v>0 else -10),y,f'{v:+.3f}'.replace('-','−'),19.4,'b',col,'left' if v>0 else 'right')
    p.rule(64,784,1084,784,INK,1.3)
    p.text(1147,304,'On these ten tasks',25,'b')
    p.text(1145,361,f'{ma:.4f}',45,'strong',RED)
    p.text(1147,408,'Mean absolute gap',21.5,'s',MUTE)
    p.text(1145,468,f'{mean:+.4f}'.replace('-','−'),45,'strong',INK)
    p.text(1147,515,'Mean signed gap',21.5,'s',MUTE)
    p.rule(1147,551,1536,551)
    p.text(1147,594,'Across all 29 tasks',25,'b')
    for j,(label,grade) in enumerate(zip(['Ministral','Qwen'],means)):
        y=649+j*52
        p.text(1147,y,label,23,'s')
        p.text(1534,y,f'{grade:.5f}',26.5,'m',TEAL,'right')
    p.text(1147,760,'Includes five zeros for omissions.',21.3,'r',MUTE,maxw=390)
    p.foot('Three mixed tasks were also regraded. Eleven automatic grades stayed fixed. Judge choice and repeat variation are intertwined.',
           'RELEASE    /    TWO REPLAYS')
    p.save('differences')

def coordinates():
    """Two ways a file can retain its strings and change the engineering meaning."""
    p=Plate()
    samples={x['test']:x for x in rows('anchors.csv')}
    displaced=samples['swap_anchor_pair']
    total=int(displaced['examples'])
    counts=[int(displaced[k]) for k in ('sequence_reject','coordinate_reject')]
    assert total==446 and counts==[0,total]
    assert samples['reverse_text_list']['sequence_reject']=='1'
    assert samples['reverse_text_list']['coordinate_reject']=='0'
    arcs={int(x['segments']):x for x in rows('route_length.csv') if x['turn']=='1'}
    assert len(arcs)==8
    p.header('19','Reading drawings','The right numbers can still be in the wrong place',
             'One check follows text order. Another follows row coordinates. A separate length test changes how a curve is encoded.',48.5)
    p.rule(799,221,799,797,GRID,1.3)
    p.text(65,236,'A    /    RELEASED CABLE SCHEDULE',19,'b',TEAL)
    p.text(64,284,'Move the labels, keep the text',31,'strong')
    p.text(65,326,'Illustration with two sample wire sizes in mm².',22,'r',MUTE)
    for j,x in enumerate((65,501)):
        p.text(x,382,'Original drawing' if j==0 else 'After the swap',21.5,'s')
        p.rule(x,404,x+242,404,INK,1.5)
        for k,key in enumerate(('K1','K2')):
            y=440+k*69
            p.text(x+7,y,key,23.5,'m')
            p.rule(x,y+34,x+242,y+34)
            ix=k if j==0 else 1-k
            color=TEAL if ix==0 else RED
            u=x+184
            if ix==0:p.dot(u,y,23,color)
            else:p.rect(u-22,y-22,44,44,color)
            p.text(u,y,(25,35)[ix],23.5,'b',PAPER,'center')
    p.arrow(283,440,488,509,TEAL,3.8,20)
    p.rule(318,498,450,453,PAPER,11,z=7)
    p.arrow(283,509,488,440,RED,3.8,20,z=8)
    p.text(65,583,'All 446 unlike pairs among 32 circuits, tested one at a time.',21.5,'r',MUTE,maxw=680)
    for j,(x,label) in enumerate([(65,'Text order in the entry'),(412,'Row coordinates in this study')]):
        p.text(x,638,label,22.2,'s',INK,maxw=332)
        p.text(x,691,f'{counts[j]} of {total}',42,'strong',RED if j==0 else TEAL)
        p.text(x,737,'swaps detected',21,'r',MUTE)
    p.text(65,788,'Reversing the list alone fooled only the text-order check.',21,'s',INK)
    p.text(842,236,'B    /    SYNTHETIC ROUTE',19,'b',TEAL)
    p.text(841,284,'One semicircle, eight encodings',31,'strong')
    p.text(842,326,'The radius is 10 ft. Every arc follows the same circle.',22,'r',MUTE,maxw=682)
    for j,n in enumerate((1,2,8)):
        u=947+j*239
        v=524
        rad=94
        row=arcs[n]
        point=lambda a:(u-rad*math.cos(a),v-rad*math.sin(a))
        path=[point(k*math.pi/180) for k in range(181)]
        pts=[point(k*math.pi/n) for k in range(n+1)]
        p.text(u,382,f'{n} arc'+('s' if n!=1 else ''),21.5,'s',align='center')
        p.poly(path+pts[::-1],blend(PAPER,TEAL,.11),z=1)
        p.path(path,TEAL,5.3)
        p.path(pts,RED,2.7,z=4,dash=(0,(5,2)))
        for x,y in pts:p.dot(x,y,5.5,RED,PAPER,1)
        p.text(u,580,f"{float(row['read_ft']):.3f} ft",28.3,'b',RED,'center')
        p.text(u,619,f"{float(row['short_pct']):.2f}% short",21,'s',MUTE,'center')
    p.rule(842,665,902,665,TEAL,5)
    p.text(918,665,'True arc   31.416 ft',21.3,'s')
    p.rule(1181,665,1244,665,RED,3,(0,(5,2)))
    p.text(1258,665,'Chords read by agent',21.3,'s')
    p.text(842,718,'At eight arcs, both lengths round up to 32 ft.',25,'b')
    p.text(842,757,'All 32 project paths used straight segments. Their lengths',21.4,'r',MUTE)
    p.text(842,790,'agreed with a separate sum of the drawing primitives.',21.4,'r',MUTE)
    p.foot('A changes only the positions in parsed copies. B uses independent test drawings. Neither test changes a submitted file.',
           'READBACK    /    TWO TESTS')
    p.save('coordinates')

PLOTS={'cover':cover,'architecture':architecture,'cables':controlled,'cost':cost,'failures':failures,
       'judges':judges,'revisions':revisions,'geometry':geometric,'delay':delay,
       'search':search,'protection':protection,'installation':installation,'interfaces':interfaces,
       'placement':placement,'effort':effort,'stability':stability,'information':information,'mesh':mesh,'differences':differences,'coordinates':coordinates}
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('names',nargs='*',help='Choose from '+', '.join(PLOTS))
    names=parser.parse_args().names or list(PLOTS)
    for name in names:
        if name not in PLOTS:parser.error(f'Unknown plate {name}')
        PLOTS[name]()
