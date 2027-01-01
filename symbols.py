"""Read the symbol vocabulary from the drawing set. Do not ship reference images."""
from collections import Counter,defaultdict
from difflib import SequenceMatcher
from dataclasses import dataclass
from functools import lru_cache
import math
import re
import cv2
import numpy as np
from PIL import Image
from recordset import scan,plain


def runs(mask,gap=0):
    idx=np.flatnonzero(mask)
    return [(int(a[0]),int(a[-1]+1)) for a in np.split(idx,np.flatnonzero(np.diff(idx)>1+gap)+1) if len(a)]


def ink(gray):
    return cv2.subtract(195,gray).astype(np.uint8)


def groups(a,lo,hi):
    return [(f,t) for f,t in runs(a) if lo<=t-f<=hi]


def rows(text):
    return [[s.strip(' *'+'\x60') for s in x.strip('| ').split('|')]
            for x in text.splitlines() if x.startswith('|') and '---' not in x]


def vocab(rec):
    raw=rows(rec.text('^E-.*device.*schedule.*md'))
    header=raw[0]
    return {row[0]:dict(zip(header,row)) for row in raw[1:] if len(row)==len(header)}


def read_image(rec,key,color=False):
    import io
    with Image.open(io.BytesIO(rec.raw(key))) as source:
        if max(source.size)>14000 or source.width*source.height>55_000_000:
            raise ValueError('unsupported drawing resolution')
        return np.asarray(source.convert('RGB' if color else 'L'))


def legend_from(a,marks):
    """Infer plotted pitch, then cross-check row identification using OCR of the descriptions."""
    h,w=a.shape
    # Across the long legend box find the first two rules and the bottom boundary.
    dark=a[:int(.87*h),:]<130
    levels=[(x+y)//2 for x,y in runs(dark.sum(1)>.65*w) if x>.05*h]
    top,head,bottom=levels[:3]
    pitch=(bottom-head)/len(marks)
    if not .77<(head-top)/pitch<1.24:raise ValueError('nonuniform legend')
    axes=runs(dark[head+5:bottom-5].sum(0)>.88*(bottom-head))
    left=next(a0 for a0,b in axes if a0>.05*w)
    # First populated mark to the right of the cell boundary, preceding the alphanumeric column.
    edges=runs(dark[head+5:bottom-5,left+8:left+int(pitch*2)].any(0),gap=4)
    center=round(left+8+sum(edges[0])/2)
    span=int(pitch*.28)
    clip=a[head:bottom,center+span:center+int(21*pitch)]
    words=scan(Image.fromarray(clip),6)[0]
    words=[plain(x).upper() for x in words.splitlines() if len(plain(x))>8]
    if len(words)!=len(marks):raise ValueError('legend OCR did not cover all type marks')
    known={}
    for i,line in enumerate(words):
        def similarity(k):
            desc=marks[k]['DESCRIPTION'].upper()
            return SequenceMatcher(None,line,desc).ratio()+(.4 if re.search(r'\b'+re.escape(k)+r'\b',line) else 0)
        mark=max(marks,key=similarity)
        if similarity(mark)<.63 or mark in known:raise ValueError('ambiguous legend symbol')
        y=round(head+(i+.5)*pitch)
        known[mark]=ink(a[y-span:y+span+1,center-span:center+span+1])
    return known


def components(pic):
    count,labs,stats,centers=cv2.connectedComponentsWithStats(pic,8)
    return stats[1:]


@dataclass(frozen=True)
class Detection:
    mark:str
    x:int
    y:int
    score:float
    coverage:float
    pieces:int


def inner_profile(image):
    """Distinguish symbols with the same border but different enclosed signs.

    The ink of a near-identical frame dominates cross correlation. Recover an
    internal closed component at contour depth two, before the inner hole.
    Ignore touching components, single outlines and small antialiasing gaps.
    """
    contours,tree=cv2.findContours(image.astype(np.uint8),cv2.RETR_TREE,cv2.CHAIN_APPROX_NONE)
    if tree is None:return
    for i,c in enumerate(contours):
        parent=tree[0,i,3]
        if parent<0 or tree[0,parent,3]<0 or tree[0,i,2]<0:continue
        x,y,w,h=cv2.boundingRect(c)
        if min(w,h)<10 or max(w,h)>min(image.shape)*.50 or abs(w-h)>3:continue
        if abs(x+w/2-image.shape[1]/2)>2 or abs(y+h/2-image.shape[0]/2)>2:continue
        ratio=cv2.contourArea(c)/(w*h)
        corners=len(cv2.approxPolyDP(c,.04*cv2.arcLength(c,True),True))
        if corners>=6 and .59<ratio<.87:return 'round'
        if corners==4 and .35<ratio<.57:return 'diamond'
        if corners==4 and ratio>.8:return 'square'


def proposals(pic,templates):
    """Match ink at paper scale, including marks touching walls or other marks."""
    limit=0.75
    high=cv2.GaussianBlur(ink(pic),(7,7),1.25)
    out=[]
    for name,obj in templates.items():
        t=cv2.GaussianBlur(obj,(7,7),1.25)
        pad=t.shape[0]//2
        # Bounded stripe width for the two-core, four GB evaluation process.
        for top in range(0,len(high)-2*pad,704):
            z=high[top:top+704+2*pad]
            match=cv2.matchTemplate(z,t,cv2.TM_CCORR_NORMED)
            if cv2.minMaxLoc(match)[1]<limit:continue
            local=cv2.dilate(match,np.ones((13,13),np.uint8))
            ry,rx=np.where((match>limit)&(match==local))
            out.extend((float(match[y,x]),name,int(x)+pad,int(y)+pad+top)
                       for y,x in zip(ry[:1000],rx[:1000]))
    return sorted(out,reverse=True)


def candidates(pic,templates,peaks=None):
    """Symmetric score for isolated marks, asymmetric coverage for overlays.

    Do not merge close symbols solely because they share connected ink.
    Resolve ambiguous circular outlines using the number of disconnected strokes.
    """
    pad=next(iter(templates.values())).shape[0]//2
    cores={name:(t>96).astype(np.uint8) for name,t in templates.items()}
    profiles={k:inner_profile(v) for k,v in cores.items()}
    dots={name for name,t in cores.items() if len(components(t))>=6}
    out=[]
    if peaks is None:
        peaks=proposals(pic,templates)
    for score,name,x,y in peaks:
        if min(x,y)<=pad:continue
        if any(abs(x-o.x)<pad*.61 and abs(y-o.y)<pad*.61 for o in out):continue
        field=pic[y-pad:y+pad+1,x-pad:x+pad+1]
        mask=cores[name]
        if mask.shape!=field.shape:continue
        inked=(field<100).astype(np.uint8)
        pieces=len(components(inked))
        if pieces>=6 and name not in dots:
            other=next(((v,k,c,r) for v,k,c,r in peaks if k in dots and abs(x-c)<3 and abs(y-r)<3),None)
            if other:
                score,name,x,y=other
                mask=cores[name]
                field=pic[y-pad:y+pad+1,x-pad:x+pad+1]
                if field.shape!=mask.shape:continue
                inked=(field<100).astype(np.uint8)
                pieces=len(components(inked))
        cover=float((mask*cv2.dilate(inked,np.ones((3,3),np.uint8))).sum()/mask.sum())
        extra=float(inked.sum()/mask.sum())
        # Penalize saturated engraving and text. A nearby stroke can raise mass
        # without obscuring any of the plotted strokes of the symbol itself.
        if score<.87 and not (cover>.99 and extra<1.78 or (pieces>=6 and name in dots)):continue
        if cover<.84 and name not in dots:continue
        seen=inner_profile(inked) if profiles[name] else None
        if seen and seen!=profiles[name] and seen not in profiles.values():
            name='?'+seen+' centre in a box, nearest '+name+' has '+profiles[name]+' centre'
        out.append(Detection(name,x,y,round(score,4),round(cover,4),pieces))
    return sorted(out,key=lambda o:(o.y,o.x))


def crop_text(a,rect,table=False):
    """Read a normalized region. Suppress long table rulings before recognition."""
    h,w=a.shape
    x,y,r,b=rect
    clip=a[int(h*y):int(h*b),int(w*x):int(w*r)].copy()
    if table:
        for shape in [(1,75),(45,1)]:
            ruled=cv2.morphologyEx((clip<100).astype(np.uint8),cv2.MORPH_OPEN,np.ones(shape,np.uint8))
            clip[ruled>0]=255
    return scan(Image.fromarray(clip),6)[0]


def notes(a):
    s=crop_text(a,(.705,.034,.882,.411))
    return plain(s).upper().split('SHEET KEYNOTES')[-1].split('ABBREVIATIONS')[0]


def partitions(a):
    """Axes of the two perimeter double lines and the thick internal wall.

    Use the centre of each wall where the drawing convention provides a double line.
    """
    h,w=a.shape
    z=a[:int(.67*h),:int(.66*w)]<108
    x=[(f,t) for f,t in runs(z.sum(0)>.44*h) if f>.05*w]
    y=[(f,t) for f,t in runs(z.sum(1)>.38*w) if f>.05*h]
    if len(x)==6:x=x[:2]+[(x[2][0],x[3][1])]+x[4:]
    if len(y)==4:y=[(y[0][0],y[1][1]),(y[2][0],y[3][1])]
    if len(x)!=5 or len(y)!=2:raise ValueError('unsupported wall layout')
    u,v=x[0][0]+2,x[-1][1]-2
    top,bottom=y[0][0]+2,y[-1][1]-2
    vx=((x[0][0]+x[1][1])/2,sum(x[2])/2,(x[3][0]+x[4][1])/2)
    return (u,top,v,bottom),vx,tuple(sum(q)/2 for q in y)


def axes(a):
    """Robust orthogonal lattice fit from the repeated square structural fills."""
    h,w=a.shape
    clip=a[:int(.83*h),:int(.69*w)]
    chosen=[]
    for x,y,b,d,n in components(((clip>=177)&(clip<=185)).astype('uint8')):
        if min(b,d)>.006*w and .7<b/d<1.3 and n>.37*b*d:
            chosen.append((float(x+b/2),float(y+d/2)))
    def line(i):
        points=sorted(p[i] for p in chosen)
        groups=[]
        for p in points:
            if not groups or p>groups[-1][-1]+.007*w:groups.append([])
            groups[-1].append(p)
        return tuple(float(np.median(g)) for g in groups if len(g)>=2)
    col,row=line(0),line(1)
    if min(len(col),len(row))<2:raise ValueError('few control points')
    return col,row


def damp(a):
    """Recover stippled zones from the periodic dot hatch, bridging label gaps."""
    h,w=a.shape
    region=a[:int(.7*h),:int(.66*w)]
    pts=np.zeros(region.shape,np.uint8)
    for x,y,b,d,n in components((region<100).astype('uint8')):
        if 4<=b<=6 and 4<=d<=6 and n>=10:
            pts[y+d//2,x+b//2]=1
    # Detect long spans in each axis independently to avoid spanning between aprons.
    high=runs(pts.sum(0)>3,gap=25)
    zones=[]
    for l,r in high:
        for t,b in runs(pts[:,l:r].sum(1)>=3,gap=115):
            if b-t>60 and r-l>35:zones.append((l-9,t-9,r+9,b+9))
    return zones


@dataclass(frozen=True)
class Point:
    sheet:str
    mark:str
    x:float
    y:float
    source:str
    fixed:str=''
    view:str=''


def labels(a,fraction=.55):
    h,w=a.shape
    limits=runs((a[:,int(w*.045):int(w*.671)]<90).sum(1)>fraction*w)
    bands=[f for f,t in limits if h*.25<f<h*.94 and t-f>=6]
    return bands


def dates(a):
    block=crop_text(a,(.882,.725,.977,.87))
    return sorted(re.findall(r'\d{4}-\d\d-\d\d',block))


def cloud(a):
    """Trace the repeated scallops on a revision cloud, ignoring solid rules."""
    h,w=a.shape
    block=a[int(.05*h):labels(a)[0]-100,int(.048*w):int(.68*w)]<110
    def edges(x):
        return [(f,t) for f,t in runs(x.sum(0)>.045*h,gap=1) if .0011*w<t-f<.0033*w]
    sides=edges(block)
    ends=edges(block.T)
    if len(sides)!=2 or not ends:raise ValueError('review revision cloud')
    l,r=[sum(x)/2+int(.048*w) for x in sides]
    y=sum(ends[0])/2+int(.05*h)
    return l,y,r,(sum(ends[-1])/2+int(.05*h) if len(ends)>1 else h)


def quadrant(a,reference,caption):
    if not ('WEST' in caption or 'EAST' in caption) or not ('SOUTH' in caption or 'NORTH' in caption):
        raise ValueError('cannot orient quadrant')
    tx,ty=reference
    xs,ys=axes(a)
    cx=tx[:len(xs)] if 'WEST' in caption else tx[-len(xs):]
    cy=ty[:len(ys)] if 'NORTH' in caption else ty[-len(ys):]
    slopes=np.array([(np.ptp(xs)/np.ptp(cx)),(np.ptp(ys)/np.ptp(cy))])
    if slopes.max()/slopes.min()>1.02:raise ValueError('registration residual too large')
    scale=float(slopes.mean())
    x0=float(np.median(np.subtract(cx,np.divide(xs,scale))))
    y0=float(np.median(np.subtract(cy,np.divide(ys,scale))))
    return lambda x,y:(x0+x/scale,y0+y/scale)


def details(key,a,found):
    """Extract detail identifiers and control points from drawing titles and linework."""
    h,w=a.shape
    right=int(.663*w)
    bands=labels(a,.4)
    entries=[]
    high=int(.412*h)
    left=int(.046*w)
    for line in bands:
        title=scan(Image.fromarray(a[line-int(.051*h):line-1,left:right]),6)[0]
        hits=re.findall(r'(ENTRY|GALLERY)\s*[^A-Za-z0-9]*\s*(\d+)\s+OF\s+(\d+)',title.upper())
        top=line-high
        bottom=line-int(.055*h)
        strip=a[top:bottom,left:right]
        walls=[(f+t)/2+left for f,t in runs((strip<100).sum(0)>.5*len(strip))]
        cuts=[]
        for name,pos,total in hits:
            if len(walls)<2:raise ValueError('wall pair absent')
            west=name=='ENTRY'
            edges=walls[:4 if west else 2]
            walls=walls[len(edges):]
            near=edges[0] if west else edges[-1]
            width=(edges[1]-edges[0])
            cuts.append((near-(3 if west else 28)*width,near+(12 if west else 2)*width))
            i,n=int(pos)-1,int(total)
            lo,hi=cuts[-1]
            region=a[top:bottom,round(lo):round(hi)]
            lines=[(f+t)/2 for f,t in runs((region<100).sum(1)>.56*region.shape[1])
                   if f>10]
            end=None
            if lines:
                if i==0:end=lines[-1]
                if i==n-1:end=lines[0]
            points=[(d.mark,d.x,d.y-top) for d in found if lo<=d.x<hi and top<=d.y<bottom]
            entries.append(dict(key=key,name=name,i=i,n=n,anchor=near,width=width,end=end,points=points))
    return entries


def map_details(entries,box,vx):
    """Register opposite extremities, not a separate guessed origin for each crop."""
    left,top,right,bottom=box
    for name in sorted(set(e['name'] for e in entries)):
        panels=sorted((e for e in entries if e['name']==name),key=lambda p:p['i'])
        if (len(panels)<2 or any(p['n']!=len(panels) for p in panels)
                or [p['i'] for p in panels]!=list(range(panels[0]['n']))):
            raise ValueError('check detail sequence')
        west=name=='ENTRY'
        x0=left if west else right
        # Both views show the same double line. Compensate for line width by
        # comparing the centre-to-centre separation, not the two ink extents.
        scale=float(np.median([p['width'] for p in panels]))/(2*abs(vx[0 if west else -1]-x0))
        start,stop=panels[0]['end'],panels[-1]['end']
        if start is None or stop is None or not scale>0:raise ValueError('incomplete detail anchors')
        step=((bottom-top)*scale+stop-start)/(len(panels)-1)
        if not 0<step<start*1.25:raise ValueError('implausible overlap')
        for p in panels:
            for mark,x,y in p['points']:
                yield Point(p['key'],mark,x0+(x-p['anchor'])/scale,
                            bottom+(y-start-step*p['i'])/scale,'detail',view=f"{name}-{p['i']+1}")


def equipment(a):
    """Count discrete hatched plan footprints, including revisions to in-row bays."""
    h,w=a.shape[:2]
    region=a[:int(.63*h),:int(.5*w)]
    r,g,b=cv2.split(region)
    green=(g>r)&(g>b)
    copper=(r>g)&(g>b)
    def rectangles(mask):
        connected=cv2.morphologyEx(mask.astype('uint8'),cv2.MORPH_CLOSE,np.ones((6,6),np.uint8))
        for x,y,dx,dy,n in components(connected):
            if (w*.005<dx<w*.024 and h*.01<dy<h*.045 and n>.19*float(dx*dy)
                    and w*.10<x<w*.47 and h*.15<y<h*.57):
                yield (int(x+dx/2),int(y+dy/2),int(dx),int(dy))
    units=list(rectangles(green))
    pdus=list(rectangles(copper))
    # Register equipment positions via repeated column centroids.
    dark=((r<140)&(g<140)&(b<140)).astype(np.uint8)
    dots=[]
    for x,y,dx,dy,n in components(dark):
        if .006*w<dx<.01*w and abs(int(dx)-int(dy))<=4 and n>.75*float(dx*dy):
            dots.append((float(x+dx/2),float(y+dy/2)))
    return units,pdus,dots


def condition(mark,x,y,marks,vx,hy,zones,preset=''):
    row=marks[mark]
    if row['BRANCH']=='EMERGENCY':return 'EMERGENCY'
    if 'ISOLATED GROUND' in row['DESCRIPTION']:return 'IG'
    if 'DUCT' in row['MOUNTING'] or 'CEILING' in row['MOUNTING']:return 'CEILING'
    if 'ACCESS FLOOR' in row['MOUNTING']:return 'ACCESS-FLOOR'
    if preset:return preset
    if any(l<=x<=r and t<=y<=b for l,t,r,b in zones):return 'DAMP'
    dist=[(abs(y-v),'DRY-MASONRY') for v in hy]
    dist.extend((abs(x-v),c) for v,c in zip(vx,['DRY-STUD','RATED-2HR','DRY-STUD']))
    return min(dist)[1]


def label(marks,pattern):
    return next(m for m,row in marks.items() if re.search(pattern,row['DESCRIPTION'],re.I))


def containing(b,x,y):
    return b[0]<=x<=b[2] and b[1]<=y<=b[3]


def deduplicate(points,tolerance=6):
    import coincidence
    return coincidence.issue(coincidence.partition(points,tolerance))[0]


def equip_transform(ctrl,ref):
    # The unlabelled equipment plan's repeated column lines provide ties to A-102.
    xx=[x for x,c in Counter(int(x) for x,y in ctrl).items() if c]
    yy=[y for y,c in Counter(int(y) for x,y in ctrl).items() if c]
    cx,cy=ref
    if len(xx)!=len(cx) or len(yy)<2:raise ValueError('equipment registration')
    k=np.ptp(cx)/np.ptp(xx)
    return lambda x,y:(cx[0]+k*(x-min(xx)),cy[-1]-k*(max(yy)-y))


def count_note_devices(rec,marks,ref,box,power,alarm,note):
    from recordset import lookup
    left,top,right,bottom=box
    cols,rows=ref
    points=[]
    def own(x,y):
        return power[('NORTH' if y<np.median(rows) else 'SOUTH','WEST' if x<np.median(cols) else 'EAST')]
    visible=label(marks,r', VISIBLE,')
    if 'STRUCTURAL COLUMN BAY' in note and 'NORTH AND SOUTH' in note:
        for i,j in zip((left,)+cols,cols+(right,)):
            for y in [top,bottom]:
                points.append(Point(alarm,visible,(i+j)/2,y,'perimeter note','DRY-MASONRY'))
    a=read_image(rec,r'^A-102_')
    doors=crop_text(a,(.703,.833,.885,.918),True)
    door_rows=[l for l in doors.upper().splitlines() if re.search(r'D[-–]\s*[0-9O]+',l)]
    if not door_rows or 'EGRESS' not in doors:raise ValueError('door table unreadable')
    exits=[]
    if 'EXIT DOOR' in note:
        for row in door_rows:
            if not re.search(r'\bYES\b',row):continue
            door=lookup(r'(D[-–]\s*[0-9O]+)',row)
            wall=lookup(r'\b((?:P-R\d|W-[EWNS]))\b',row)
            col='DRY-STUD' if wall in ('W-W','W-E') else 'DRY-MASONRY' if wall.startswith('W-') else 'RATED-2HR'
            # Look up the identifier near the corresponding wall, if legible.
            x=right if wall=='W-E' else left
            margin=int((right-left)*.13)
            area=a[top:bottom,max(0,x-margin):x+margin]
            tokens=scan(Image.fromarray(area),11,True)[0]
            y=next((top+int(parts[7]) for parts in (l.split('\t') for l in tokens.splitlines())
                    if len(parts)>=12 and door in parts[-1].upper()),(top+bottom)/2)
            points.append(Point(alarm,visible,x,y,'egress '+door,col))
            exits.append(door)
    a=read_image(rec,r'^A-101_.*equipment',True)
    units,pdus,grid=equipment(a)
    project=equip_transform(grid,ref)
    a=read_image(rec,r'^A-601_.*schedule')
    issued=crop_text(a,(.056,.178,.69,.235),True).upper()
    distribution=crop_text(a,(.056,.256,.382,.362),True).upper()
    in_rows=int(lookup(r'IN ROW[^|]+\|\s*(\d+)',issued))
    outside=int(lookup(r'PERIMETER\s*\|\s*(\d+)',issued))
    counts=(len(units),len(pdus),len(exits),in_rows,outside)
    if not pdus or len(pdus)!=len(re.findall(r'PDU\s*-\s*\S+',distribution)) or not units:
        raise ValueError('check equipment legend and issued schedule')
    if 'EACH CRAH' in note:
        for x,y,w,h in units:
            u,v=project(x,y)
            points.append(Point(own(u,v),label(marks,'WEATHER-RESISTANT'),u,v,'plant note','DRY-STUD'))
    if 'EACH PDU' in note:
        for x,y,w,h in pdus:
            u,v=project(x,y)
            points.append(Point(own(u,v),label(marks,'BOX, OUTLET, FLOOR'),u,v,'floor note','ACCESS-FLOOR'))
    return points,counts,exits


def revise(rec,marks,a,original,latest):
    """Apply a matching instruction to plotted marks strictly within its cloud."""
    changes=[]
    from addenda import chronology,position_list,select
    records=((q.name,plain(rec.text(q))) for q in rec.matches(r'^ADD-.*\.md$'))
    from recordset import lookup
    for date,filename,change in chronology(records,latest):
        if 'DELETE' not in change:continue
        old=lookup(r'DELETE THE (\w+) RECEPTACLES',change)
        new=lookup(r'ONE (\w+) RECEPTACLE EACH',change)
        order=lookup(r'POSITIONS OF THE (.*?) DELETED RECEPTACLES',change)
        sequence=position_list(order)
        source=label(marks,rf'RECEPTACLE, {old}, .+WALL-MOUNTED')
        result=label(marks,rf'RECEPTACLE, {new},')
        boundary=cloud(a)
        within=[o for o in original if o.mark==source and containing(boundary,o.x,o.y)]
        chosen,end=select(within,sequence,change)
        original=[o for o in original if o not in within]
        for o in chosen:
            original.append(Detection(result,o.x,o.y,o.score,o.coverage,o.pieces))
        positions=', '.join(map(str,sequence))
        changes.append(f'{filename} dated {date} supersedes sheet issue {latest} in the cloud. '
                       f'Removed {len(within)} {source} and added {len(sequence)} {result} at '
                       f'positions {positions} from the {end} end.')
    return original,changes


def census(rec,observations=None):
    """Read plot space first, register to the reference plan and only then aggregate."""
    cv2.setNumThreads(1)
    marks=vocab(rec)
    legend=legend_from(read_image(rec,r'^E-.*_symbol_legend'),marks)
    a=read_image(rec,r'^A-102_')
    box,vx,hy=partitions(a)
    reference=axes(a)
    zones=damp(a)
    del a
    power={}
    points=[]
    panels=[]
    sources=set()
    revisions=[]
    ambiguity=[]
    for f in rec.matches(r'^E-.*(?:device_plan|enlarged).*png'):
        key=f.name.split('_')[0]
        a=read_image(rec,f)
        h,w=a.shape
        body=a[:int(.927*h),:int(.69*w)]
        peaks=None if observations is None else observations(key)
        found=candidates(body,legend,peaks)
        if 'enlarged' in f.name.lower():
            panels.extend(details(key,a,found))
            continue
        line=labels(a)[0]
        found=[o for o in found if o.x>w*.05 and h*.045<o.y<line-h*.04]
        caption=scan(Image.fromarray(a[line-130:line-20,405:2450]),6)[0].upper()
        sources.add(notes(a))
        if 'POWER' in caption:
            quadrant_key=('NORTH' if 'NORTH' in caption else 'SOUTH','WEST' if 'WEST' in caption else 'EAST')
            power[quadrant_key]=key
            trans=quadrant(a,reference,caption)
            if quadrant_key==('SOUTH','WEST'):
                found,changes=revise(rec,marks,a,found,max(dates(a)))
                revisions+=changes
        elif 'FIRE ALARM' in caption and axes(a)==reference:
            alarm=key
            trans=lambda x,y:(x,y)
        else:
            raise ValueError('unrecognized device sheet')
        for d in found:
            x,y=trans(d.x,d.y)
            if containing(box,x,y):points.append(Point(key,d.mark,x,y,'plan'))
            if d.score<.88 and d.pieces<5:
                ambiguity.append((key,d.mark,d.score))
        del body,a
    points+=list(map_details(panels,box,vx))
    exceptions=[]
    resolved=[]
    for p in points:
        if p.mark.startswith('?'):
            bay=chr(65+sum(p.x>x for x in reference[0]))+str(1+sum(p.y<y for y in reference[1]))
            exceptions.append((p.sheet,bay,p.mark[1:]))
        else:
            resolved.append(p)
    import coincidence
    overlap=coincidence.partition(resolved)
    span=coincidence.sensitivity(resolved)
    if not span.few<=len(overlap.groups)<=span.many:
        raise ValueError('inconsistent nominal and displaced counts')
    xmid,ymid=map(np.median,reference)
    def owner(x,y):
        return power.get(('NORTH' if y<ymid else 'SOUTH','WEST' if x<xmid else 'EAST'))
    unique,disputed=coincidence.issue(overlap,owner)
    extra,counts,exits=count_note_devices(rec,marks,reference,box,power,alarm,' '.join(sorted(sources)))
    loc=Counter()
    for p in unique+extra:
        bay=chr(65+sum(p.x>x for x in reference[0]))+str(1+sum(p.y<y for y in reference[1]))
        c=condition(p.mark,p.x,p.y,marks,vx,hy,zones,p.fixed)
        loc[(p.sheet,p.mark,bay,c)]+=1
    stats=dict(plans=len(power)+1,panels=len(panels),revision=revisions,counts=counts,exits=exits,
                 dropped=len(resolved)-len(unique),drawn=len(unique),keyed=len(extra),ambiguous=ambiguity,
                 unresolved=exceptions,largest_overlap=overlap.largest,ambiguous_grouping=overlap.ambiguous,
                 tied_grouping=overlap.ties,disputed=disputed,
                 registration=(span.few,span.many,span.exact_edges,span.changed))
    return marks,loc,stats
