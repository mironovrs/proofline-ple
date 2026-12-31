"""Translate a coordinated set of plans into measured, typed dimensions (millimetres)."""
import re
import collections
import itertools
import numpy as np
from sheetvision import (Reader,calibrate,components,distance,gray,picture,read_bays,runs,tables,tile)


def read_number(t):
    return float(re.search(r'\d+(?:\.\d+)?',t)[0])


def equipment(reader,im):
    c,ch,p,t=tables(im)[:4]
    if [tbl.cols for tbl in (c,ch,p,t)]!=[12,10,8,7]:raise ValueError('schedule schema')
    rows=[]
    for i in c.rows:
        qty=reader.numeric(c.cell(i,2))
        seq=read_bays(reader,c.cell(i,5),qty)
        front=reader.line(c.cell(i,9)).upper()
        if front not in ('SOUTH','NORTH'):raise ValueError('front rail label')
        address=reader.line(c.cell(i,3)).strip().upper()
        x=tile(re.match(r'[A-Z]',address)[0]+'01')[0]
        rows.append(dict(name=chr(64+i),qty=qty,bays=seq,column=x,depth=reader.numeric(c.cell(i,6)),
                         ru=reader.numeric(c.cell(i,7)),h=reader.numeric(c.cell(i,8)),
                         north=front=='NORTH',kw=reader.numeric(c.cell(i,10),True),
                         load=reader.numeric(c.cell(i,11))))
    sizes={}
    for i in t.rows:
        w,d=reader.numeric(t.cell(i,2)),reader.numeric(t.cell(i,3))
        sizes['N' if 'DISTRIBUT' in reader.line(t.cell(i,1)).upper() else 'C',d]=w
    inrow=reader.pair(ch.cell(2,4))[0]
    for row in rows:
        def width(v):
            if v=='CA':return 0
            if v[0]=='_':return int(v[1:])
            if v=='CU':return inrow
            return sizes[v[0] if v!='SP' else 'C',row['depth']]
        row['widths']=list(map(width,row['bays']))
    cool=dict(width=reader.pair(ch.cell(1,4)),h=reader.numeric(ch.cell(1,5)),qty=reader.numeric(ch.cell(1,2)),
              duty=reader.numeric(ch.cell(1,6)),local=reader.numeric(ch.cell(2,6)),
              local_n=sum(reader.numeric(ch.cell(i,2)) for i in list(ch.rows)[1:]))
    if sum(r['bays'].count('CU') for r in rows)!=cool['local_n']:
        raise ValueError('reconcile cooler quantities')
    power=dict(width=reader.pair(p.cell(1,3)),h=reader.numeric(p.cell(1,4)),
               kva=reader.numeric(p.cell(1,5)),front=read_number(reader.line(p.cell(1,7))))
    return rows,cool,power


def construction(reader,im,section,task):
    c,p,s=tables(im)[:3]
    if (c.cols,p.cols,s.cols)!=(8,6,3):raise ValueError('pathways schedule schema')
    shelters=[]
    for i in c.rows:
        tag=reader.line(c.cell(i,0)).upper().strip()
        match=re.search(r'([A-Z])([A-Z])$',tag)
        if not match:raise ValueError('canopy tag')
        shelters.append(dict(rows=match[0],count=reader.numeric(c.cell(i,2)),width=reader.numeric(c.cell(i,3)),
                         thickness=reader.numeric(c.cell(i,4),True),z=reader.numeric(c.cell(i,5)),
                         doors=reader.numeric(c.cell(i,6)),door=reader.pair(c.cell(i,7))))
    size=[read_number(reader.line(s.cell(i,1))) for i in s.rows]
    tile_size=read_number(reader.line(s.cell(3,2)))
    section_text=reader.line(section[:int(.71*len(section))],2,11)
    deflector=float(re.search(r'PLANE[ ,]+([\d.]+)\s*BELOW',section_text,re.I)[1])
    head_z=float(re.search(r'HEAD\s*\+?\s*(\d{3,4})',section_text,re.I)[1])
    thermal=re.search(r'([\d.]+)\s*mm\s+pipe insulation',task,re.I)
    insulation=float(thermal[1]) if thermal else read_number(reader.line(p.cell(3,5)))
    return dict(cac=shelters,tile=tile_size,slab=-size[1],panel=size[2],soffit=size[3],
                headroom=size[4],standoff=size[5],deflector=size[3]-deflector,lower_head=head_z,
                tray=reader.pair(p.cell(1,3)),bus=reader.pair(p.cell(2,3)),
                od=read_number(reader.line(p.cell(3,3))),insulation=insulation,
                separation=read_number(reader.line(p.cell(1,5))),
                span=read_number(reader.line(p.cell(2,5))),
                tray_allowance=read_number(re.search(r'\d+\s+CLEAR UNDER PANEL',section_text,re.I)[0]))


def area_features(im,grid):
    # Recover the interrupted row pattern from the surface fills, without using file metadata.
    cabinets=np.all(im==[245,247,249],axis=2)
    bands=[(i,j) for i,j in runs(cabinets.sum(1)>70) if j-i>=8]
    merged=[]
    for i,j in bands:
        if merged and i-merged[-1][1]<7:merged[-1]=(merged[-1][0],j)
        else:merged.append((i,j))
    return [(u,v) for u,v in reversed(merged) if u>grid.y0-grid.height/grid.scale and v<grid.y0]


def structures(im,grid,tick,arch):
    cabinet=np.all(im==[92,100,114],axis=2)
    xy=[]
    for x,y,w,h,n in components(cabinet):
        if not (x>grid.x0 and x<grid.x0+grid.width/grid.scale and y<grid.y0):continue
        if n>65 and .7<w/h<1.3:xy.append(grid.xy(x+w/2,y+h/2))
    if not xy:raise ValueError('no structural grid')
    def axis(k):
        vals=sorted(set(distance(pt[k],tick/4) for pt in xy))
        vals=[min(vals,key=lambda v:abs(v-p)) for p in vals]
        return sorted(set(vals))
    dims=list(map(int,re.findall(r'\b\d{4,5}\b',arch)))
    def snap(x):
        return min([d for d in dims if abs(x-d)<.25*tick] or [distance(x,tick/4)],key=lambda d:abs(d-x))
    def snapped(k):
        at=0
        out=[]
        for v in axis(k):
            delta=snap(v-at)
            if delta<=0:continue
            at+=delta
            out.append(at)
        return out
    xx,yy=snapped(0),snapped(1)
    return sorted(set((min(xx,key=lambda a:abs(a-x)),min(yy,key=lambda a:abs(a-y))) for x,y in xy))


def entry(im,g,reader):
    arr=im.astype('int16')
    patches=components((arr[:,:,0]-arr[:,:,2]>30)&(arr[:,:,0]>200))
    found=[g.xy(x+w/2,y+h/2)[1] for x,y,w,h,n in patches if abs(x+w/2-g.x0)<5 and 14<w<46 and n>120]
    if len(found)!=1:raise ValueError('ambiguous service entry')
    level=found[0]
    # The dimension runs vertically from the west-wall feed to the south datum.
    for a,b in [(37,17),(39,18),(43,12)]:
        region=im[int(g.y0-level/g.scale)-8:int(g.y0),int(g.x0)-a:int(g.x0)-b]
        for z in [4,5]:
            s=reader.line(np.rot90(region,3),z,6,40)
            for d in re.findall(r'\d{4,5}',s):
                if abs(int(d)-level)<100:return int(d)
    return distance(level,25)


def mechanical(im,g,rows,cool,tick,reader,arch):
    bands=area_features(im,g)
    if len(bands)!=len(rows):raise ValueError('row projection disagreement')
    # Read the complete dimension chain from the plan. If OCR drops a link, use face-to-face gaps.
    H,W=arch.shape[:2]
    region=arch[int(.155*H):int(.44*H),int(.175*W):int(.2875*W)]
    dims=list(map(int,re.findall(r'\b\d{4,5}\b',reader.line(np.rot90(region,3),4,11))))
    choices=np.cumsum(dims[1:-1]).tolist() if sum(dims[1:])==g.height else []
    projected=[g.xy(0,(lo+hi)/2)[1] for lo,hi in bands]
    if len(choices)!=len(rows) or max(abs(a-b) for a,b in zip(choices,projected))>80:
        choices=[]
        for i,r in enumerate(rows):
            if i==0:choices.append(distance(projected[i],tick/2))
            else:
                d=(r['depth']+rows[i-1]['depth'])/2
                gap=distance(projected[i]-choices[-1]-d,tick)
                choices.append(choices[-1]+gap+d)
    # Align the downstream portion of every interrupted row to one common east aisle edge.
    votes=[]
    for (lo,hi),row in zip(bands,rows):
        xs=np.all(im[lo:hi]==[245,247,249],axis=2).sum(0)>max(4,(hi-lo)*.36)
        edge=[g.xy(i,0)[0] for i,j in runs(xs) if j-i>=4]
        if 'CA' not in row['bays']:continue
        i=row['bays'].index('CA')
        left=row['column']*tick+sum(row['widths'][:i])
        offset=sum(row['widths'][i+1:next((j for j in range(i+1,len(row['bays'])) if row['bays'][j][0]!='_'),len(row['bays']))])
        possible=[x-offset for x in edge if x>left+tick*.6+offset]
        if possible:votes.append(min(possible))
    east=distance(float(np.median(votes)),tick/2) if votes else None
    if east and min(abs(v-east) for v in votes)>tick/4:raise ValueError('aisle projection')
    for row,y in zip(rows,choices):
        row['y']=float(y)
        row['x']=row.pop('column')*tick
        row['aisle']=east
        cursor=row['x']
        for bay,w in zip(row['bays'],row['widths']):
            if bay=='CA':
                row['break_x']=cursor
                if east is None or east<=cursor:raise ValueError('aisle width')
                cursor=east
            else:
                cursor+=w
                if bay[0]!='_' and bay!='SP':row['end']=cursor
    a=im.astype('int16')
    perim=[]
    for x,y,w,h,n in components(a[:,:,1]-a[:,:,0]>10):
        if not (n>150 and w>h and x>g.x0 and x<g.x0+g.width/g.scale and abs(y+h-g.y0)<5):continue
        x,y=g.xy(x+w/2,y+h)
        perim.append(distance(x-cool['width'][0]/2,tick))
    if len(perim)!=cool['qty']:raise ValueError('gallery count')
    cool['x']=sorted(perim)


def electrical(im,g,rows,power):
    arr=im.astype('int16')
    icon=[]
    for x,y,w,h,n in components((arr[:,:,0]-arr[:,:,2]>32)&(arr[:,:,1]<240)):
        if not (x>g.x0 and x<g.x0+g.width/g.scale and y<g.y0 and n>155 and .62<w/h<1.4):continue
        x,y=g.xy(x+w/2,y+h/2)
        icon.append((y,x-power['width'][0]/2))
    if len(icon)!=len(rows):raise ValueError('power symbol count')
    # Infer a single working offset common to the bank. Verify against each drawn symbol.
    offsets=[x-r['end'] for r,(_,x) in zip(rows,sorted(icon))]
    pitch=power['front']
    gap=distance(float(np.median(offsets)),pitch/2)
    if max(abs(x-gap) for x in offsets)>100:raise ValueError('check power aisle dimensions')
    for row in rows:row['pdu']=row['end']+gap


def heads(im,g,rows):
    # Two red symbols can touch at the edge of a containment roof. Fit both using a shape basis.
    a=im.astype('int16')
    mask=(a[:,:,0]-a[:,:,1]>65)&(a[:,:,2]<160)
    cases=[]
    for x,y,w,h,n in components(mask):
        if not (x>g.x0 and x<g.x0+g.width/g.scale and y<g.y0 and n>25):continue
        if w<=12 and h<=12:
            cases.append((x+w/2,y+h/2,n>57))
        elif n<160:
            import cv2
            # Maximise disk occupancy for the solid glyph. Residual pixels locate the ring.
            patch=mask[y:y+h,x:x+w].astype('uint8')
            dist=cv2.distanceTransform(np.pad(patch,1),cv2.DIST_L2,5)[1:-1,1:-1]
            cy,cx=np.unravel_index(dist.argmax(),dist.shape)
            cases.append((x+cx+.5,y+cy+.5,True))
            yy,xx=np.where((patch>0)&((np.indices(patch.shape)[1]-cx)**2+
                                     (np.indices(patch.shape)[0]-cy)**2>5**2))
            if len(xx)>14:cases.append((x+(min(xx)+max(xx)+1)/2,y+(min(yy)+max(yy)+1)/2,False))
    raw=[(*g.xy(x,y),low) for x,y,low in cases]
    upper=sorted(x for x,y,b in raw if not b and y<min(q['y'] for q in rows))
    if len(upper)<2:raise ValueError('no sprinkler pitch')
    step=distance(float(np.median(np.diff(upper))),100)
    lowlines=[(a['y']+a['depth']/2+b['y']-b['depth']/2)/2 for a,b in zip(rows,rows[1:])
              if a['north'] and not b['north']]
    def snap(v):
        guess=round((v-step/2)/step)*step+step/2
        return guess if abs(v-guess)<55 else distance(v,25)
    return [(distance(x,25),min(lowlines,key=lambda y0:abs(y0-y)),True) if low
            else (snap(x),snap(y),False) for x,y,low in raw]


def read(records,task):
    reader=Reader()
    try:
        def sheet(code):return picture(records.raw('^'+code+r'.*\.png$'))
        rows,cool,power=equipment(reader,sheet('A-601'))
        c=construction(reader,sheet('A-602'),sheet('A-301'),task)
        a,m,f,e=(sheet(code) for code in ['A-101','M-101','F-101','E-101'])
        g=calibrate(m,c['tile'])
        notes=reader.line(m[int(.764*len(m)):int(.905*len(m)),int(.099*m.shape[1]):int(.661*m.shape[1])],4,6)
        if jacket:=re.search(r'INSULATION\s+([\d.]+)\s*MM',notes,re.I):
            c['jacket']=float(jacket[1])
        arch=reader.line(a[int(.095*len(a)):int(.51*len(a)),int(.17*a.shape[1]):int(.6*a.shape[1])],3,11)
        columns=structures(m,g,c['tile'],arch)
        mechanical(m,g,rows,cool,c['tile'],reader,a)
        ge=calibrate(e,c['tile'])
        electrical(e,ge,rows,power)
        heads_xy=heads(f,calibrate(f,c['tile']),rows)
        c.update(rows=rows,perimeter=cool,power=power,width=g.width,height=g.height,
                 recess=g.notch,columns=columns,heads=heads_xy,
                 water_entry=entry(m,g,reader),power_entry=entry(e,ge,reader))
        return c
    finally:
        reader.close()
