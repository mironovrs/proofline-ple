"""Raster plan measurement, schedule segmentation and local OCR for vector-origin sheets."""
import io
import os
import re
import collections
import itertools
from dataclasses import dataclass
import numpy as np
from PIL import Image,ImageOps
import cv2


def picture(data):
    im=Image.open(io.BytesIO(data))
    if im.width*im.height>28_000_000:raise ValueError('image too large')
    return np.array(im.convert('RGB'))


def gray(aa):
    return cv2.cvtColor(aa,cv2.COLOR_RGB2GRAY) if aa.ndim==3 else aa


def runs(mask):
    a=np.flatnonzero(mask)
    return [(int(q[0]),int(q[-1])+1) for q in np.split(a,np.flatnonzero(np.diff(a)>1)+1) if len(q)]


def components(image):
    stats=cv2.connectedComponentsWithStats(image.astype('uint8'),8)[2]
    return [tuple(map(int,r)) for r in stats[1:]]


class Reader:
    def __init__(self):
        import tesserocr as tess
        self.api=tess.PyTessBaseAPI(path=os.environ.get('PROOF_OCR_PATH','/opt/harness/ocr'),lang='eng',psm=7)

    def close(self):self.api.End()

    def line(self,a,z=5,mode=7,contrast=85,chars=''):
        b=gray(a)
        b=cv2.resize(b,None,fx=z,fy=z,interpolation=cv2.INTER_CUBIC)
        if contrast:b=np.clip((b.astype('int')-contrast)*(255/(245-contrast)),0,255).astype('uint8')
        self.api.SetPageSegMode(mode)
        self.api.SetVariable('tessedit_char_whitelist',chars)
        self.api.SetImage(ImageOps.expand(Image.fromarray(b),10,fill='white'))
        return self.api.GetUTF8Text().strip()

    def numeric(self,a,decimal=False):
        for z,mode in ((5,7),(4,7),(7,6),(3,13)):
            s=self.line(a,z,mode,chars='0123456789.' if decimal else '0123456789')
            if re.fullmatch(r'\d+(\.\d+)?',s):return float(s) if decimal else int(s)
        raise ValueError('numeric OCR failed')

    def pair(self,a):
        for mode in [7,6,13]:
            s=self.line(a,5,mode,chars='0123456789.xX*')
            q=re.search(r'(\d+(?:\.\d+)?)\s*[xX*]\s*(\d+(?:\.\d+)?)',s)
            if q:return tuple(map(float,q.groups()))
        raise ValueError('dimension OCR failed')


@dataclass
class Table:
    array:np.ndarray
    x:list
    y:list
    origin:tuple

    def cell(self,i,j):
        return self.array[self.y[i][1]+1:self.y[i+1][0]-1,self.x[j][1]+1:self.x[j+1][0]-1]

    @property
    def rows(self):return range(1,len(self.y)-1)

    @property
    def cols(self):return len(self.x)-1


def tables(im):
    a=gray(im)
    H,W=a.shape
    found=[]
    for x,y,w,h,sz in components(a<139):
        if not (W*.21<w<W*.84 and H*.039<h<H*.42):continue
        region=a[y:y+h,x:x+w]
        X=runs((region<180).mean(axis=0)>.74)
        Y=runs((region<180).mean(axis=1)>.72)
        if len(X)>2 and len(Y)>2 and min(b[0]-a[1] for a,b in zip(Y,Y[1:]))>6:
            found.append(Table(region,X,Y,(x,y)))
    return sorted(found,key=lambda r:(r.origin[1],r.origin[0]))


def distance(value,unit):
    return int(round(value/unit)*unit)


def tile(value):
    m=re.fullmatch(r'([A-Z]+)(\d+)',value.strip().upper())
    if not m:raise ValueError('bad tile address')
    n=0
    for v in m[1]:n=n*26+ord(v)-64
    return n-1,int(m[2])-1


def pattern(s,qty):
    """Expand repeated bays, preserving intentional vacancies and structural gaps."""
    text=s.upper().replace('€','C').replace('CL','C1').replace('CI','C1').replace('NL','N1')
    text=re.sub(r'^A(?=\d)','',text)
    text=re.sub(r'(?<=\d)-{1,2}(?=[68]00\b)','—',text)
    text=re.sub(r'\bA(?=C[12]\b)','4',text)
    items=re.findall(r'(\d{0,2})\s*(CU|CA|SP|[CN][12]|[—–−-][68]00)',text)
    bays=[]
    for number,v in items:
        if v[-2:]=='00':v='_'+v[-3:]
        bays.extend([v]*int(number or '1'))
    n=sum(1 for v in bays if v[0] in 'NC' and v[1].isdigit())
    if n==qty and 'CU' in bays:return bays


def read_bays(reader,cell,qty):
    counts=collections.Counter()
    for z,contrast in ((5,85),(4,50),(6,0),(7,120),(3,80),(5,30),(4,110)):
        text=reader.line(cell,z,7,contrast)
        bays=pattern(text,qty)
        if bays:
            counts[tuple(bays)]+=1
            if counts[tuple(bays)]>=2:return bays
    if counts:return list(counts.most_common(1)[0][0])
    raise ValueError('no OCR sequence agrees with the installed quantity')


def projected_grid(gray_plan):
    """Recover an orthogonal plan perimeter and an optional upper-right recess."""
    H,W=gray_plan.shape
    a=gray_plan.copy()
    a[:int(.112*H)]=255
    a[int(.725*H):]=255
    a[:,:int(.124*W)]=255
    a[:,int(.65*W):]=255
    xs=[(i+j)/2 for i,j in runs((a<50).sum(0)>H*.078)]
    ys=[(i+j)/2 for i,j in runs((a<50).sum(1)>W*.088)]
    if not (2<=len(xs)<=3 and 2<=len(ys)<=3):raise ValueError('unsupported polygon')
    return xs,ys


@dataclass
class Grid:
    width:int
    height:int
    notch:tuple
    x0:float
    y0:float
    scale:float

    def xy(self,x,y):
        return (x-self.x0)*self.scale,(self.y0-y)*self.scale


def calibrate(im,tile_size):
    xs,ys=projected_grid(gray(im))
    # Pale blue grid lines repeat every tile. Fit their pitch independent of the sheet label.
    grid=np.all(np.abs(im.astype('int16')-[216,220,225])<=3,axis=2)
    xsamp=np.array([(i+j)/2 for i,j in runs(grid.sum(0)>.14*im.shape[0])
                    if xs[0]<i and j<xs[-1]])
    differences=np.diff(xsamp)
    step=float(np.mean(differences[differences<np.median(differences)*1.45]))
    if not (4<step<45):raise ValueError('no readable tile lattice')
    w=round((xs[-1]-xs[0])/step)
    ns=np.rint((xsamp-xs[0])/step)
    for _ in range(3):
        step,origin=np.polyfit(ns,xsamp,1)
        ns=np.rint((xsamp-origin)/step)
    scale=tile_size/step
    width=distance((xs[-1]-xs[0])*scale,tile_size)
    height=distance((ys[-1]-ys[0])*scale,tile_size)
    scale=(width/(xs[-1]-xs[0])+height/(ys[-1]-ys[0]))*.5
    notch=(distance((xs[-1]-xs[1])*scale,tile_size),distance((ys[1]-ys[0])*scale,tile_size)) if len(xs)==3 else (0,0)
    return Grid(width,height,notch,xs[0],ys[-1],scale)
