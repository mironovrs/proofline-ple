"""Bind shop elevations to the analysis model independently of enumeration order.

The elevation drawing uses global horizontal stations in feet; the baseline
for height is local to each elevation. Read only the active shop issue.
"""
from collections import defaultdict
from dataclasses import dataclass, replace
import math
import re

from drawing_guard import rectangle


@dataclass(frozen=True)
class Shop:
    revision:str
    count:int
    matched:int
    discrepancies:tuple
    displayed:tuple
    prior:tuple

    def summary(self):
        message=(f'PC-S02 Rev {self.revision} was checked separately from the panel list. '
                 f'Joined {self.count} shop elevations by mark, station and thickness. '
                 f'{self.matched} drawn openings match the solid-model cuts including sill and head. ')
        if self.displayed:
            message+='Reconcile top elevations for '+', '.join(self.displayed)+' against the scan. '
        if self.prior:
            message+='Shop openings without a matching current cut on '+', '.join(self.prior)+'. '
        checks=[]
        for mark,left,right,net,before,after in self.discrepancies:
            effect=(f' ({100*(after/before-1):+.2f}%)' if before>0 else '')
            checks.append(f'{mark}, additional opening from {left:g} to {right:g} ft. '
                          f'Eligible width {net:g} ft. The sum of pier stiffnesses changes from '
                          f'{before:.3f} to {after:.3f} kip/in{effect} when using the current openings.')
        if checks:
            message+=' '.join(checks)+' This comparison holds thickness, material and deck height fixed. '
            message+='Only the current geometry enters the design.'
        return message.strip()


def match(panels,profiles,marks,openings,current,revision,stiffness):
    """Match panel geometry at drafting precision. Reject competing assignments."""
    if not panels or len(panels)!=len(profiles) or not revision:
        raise ValueError('incomplete elevation inventory')
    def owner(x,y):
        candidates=[i for i,(l,b,r,t) in enumerate(profiles) if l<x<r and b<y<t]
        if len(candidates)!=1:raise ValueError('ambiguous shop mark or cut')
        return candidates[0]
    def close(a,b):return abs(a-b)<=1.e-5
    lookup={}
    changed=[]
    for name,x,y,thickness in marks:
        if name not in panels or name in lookup.values():raise ValueError('unknown or double panel mark')
        i=owner(x,y)
        if i in lookup:raise ValueError('two marks in one panel')
        left,bottom,right,top=profiles[i]
        panel=panels[name]
        if not (close(left,panel.a) and close(right,panel.b) and close(thickness,panel.thickness)):
            raise ValueError('shop station or thickness disagreement')
        if not close(top-bottom,panel.top):changed.append(name)
        lookup[i]=name
    if len(lookup)!=len(profiles):raise ValueError('missing shop marks')
    fabrication=defaultdict(list)
    for x,y,u,v in openings:
        i=owner((x+u)/2,(y+v)/2)
        left,bottom,right,top=profiles[i]
        if not left<=x<u<=right or not bottom<=y<v<=top:raise ValueError('cut crosses a joint')
        fabrication[lookup[i]].append((x,u,y-bottom,v-bottom))
    matched=0
    missing=[]
    prior=[]
    if not set(current)<=set(panels):raise ValueError('unknown parent')
    for key,panel in panels.items():
        cuts=list(fabrication[key])
        extra=[]
        for hole in current.get(key,[]):
            hits=[i for i,cut in enumerate(cuts) if all(close(a,b) for a,b in zip(hole,cut,strict=True))]
            if len(hits)>1:raise ValueError('coincident shop openings')
            if hits:
                matched+=1
                cuts.pop(hits[0])
            else:extra.append(hole)
        if cuts:prior.append(key)
        if extra:
            old=replace(panel,holes=[c[:2]for c in fabrication[key]])
            _,k0=stiffness(old)
            net,k1=stiffness(panel)
            if not all(math.isfinite(x) and x>=0 for x in (net,k0,k1)):raise ValueError('pier comparison')
            for left,right,*_ in extra:missing.append((key,left,right,net,k0,k1))
    return Shop(revision,len(lookup),matched,tuple(sorted(missing)),tuple(sorted(changed)),tuple(sorted(prior)))


def read(doc,transmittal,panels,holes,stiffness):
    if doc.units!=2:raise ValueError('drawing must use feet')
    boxes=defaultdict(list)
    marks=[]
    revisions=[]
    for entity in doc.modelspace():
        layer=entity.dxf.layer
        if layer in ('P-PANEL','P-OPEN'):
            if (entity.dxftype()!='LWPOLYLINE' or not entity.closed or entity.dxf.elevation
                or tuple(entity.dxf.extrusion)!=(0.,0.,1.)):raise ValueError('opening geometry')
            boxes[layer].append(rectangle(entity.get_points('xyb')))
        if entity.dxftype()=='TEXT' and layer=='P-ANNO':
            txt=entity.dxf.text.strip()
            mark=re.fullmatch(r'(\S+)\s+t\s*=\s*(\d+(?:\.\d+)?)"',txt,re.I)
            if mark:
                if entity.dxf.halign or entity.dxf.valign or entity.dxf.rotation:raise ValueError('tag anchor')
                marks.append((mark[1],*tuple(entity.dxf.insert)[:2],float(mark[2])))
            title=re.search(r'\bSHEET\s+PC-S02\s+REV\s+(\w+)\s+(\d{4}-\d\d-\d\d)\b',txt)
            if title:revisions.append(title.groups())
    if len(revisions)!=1:raise ValueError('shop revision')
    rev,date=revisions[0]
    actual=re.findall(r'\bPC-S02\b[^\n]*?\s+(\w+)\s+(\d{4}-\d\d-\d\d)\s+issued\b',transmittal)
    if actual!=[(rev,date)]:raise ValueError('shop issue conflicts with release record')
    current=defaultdict(list)
    for (name,i),(_,sill,head) in holes.items():
        current[name].append((*panels[name].holes[i],sill,head))
    if sum(map(len,current.values()))!=sum(len(q.holes) for q in panels.values()):
        raise ValueError('model opening coverage')
    return match(panels,boxes['P-PANEL'],marks,boxes['P-OPEN'],current,rev,stiffness)
