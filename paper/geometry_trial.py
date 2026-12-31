"""Independent, synthetic study. Put the submitted harness on PYTHONPATH.

No task or evaluation files are used. Build test solids from millimetre records,
serialize and reopen each model, and compare the agent's geometric extractor
against a second route through the triangulated Open Cascade representation.
"""
import json
import random
import math
import argparse
import csv
import io
import copy
from decimal import Decimal
from pathlib import Path
from collections import Counter

import ifcopenshell as ifc
import ifcopenshell.geom as geom
import ifcopenshell.util.unit as unit
import ifcopenshell.util.shape as shape
import numpy as np

import extrusions
import balance
import issue

VARIANTS=('valid','reorder','invoice_only','shared_depth','translated','reshaped','common_origin')
PLAN={'left':{'file':'dimensions.csv','by':['item'],'product':{'wide':'m','long':'m','deep':'mm'}},
      'right':{'file':'quantities.csv','by':['item'],'product':{'quantity':'m3'}},
      'unit':'m3','tolerance':'0.0000005'}


def sample(i):
    rng=random.Random(74101+i)
    parts=[]
    for j in range(6):
        w,l,d=rng.randrange(16,54)*100,rng.randrange(8,50)*100,rng.randrange(8,23)*20
        x,y,h=15000*j+rng.randrange(-500,500),rng.randrange(-4400,4401),rng.randrange(-500,500)
        parts.append([f'S{j+1}',x,y,h,w,l,d])
    return parts


def model(parts,i):
    g=ifc.file(schema='IFC4')
    # One length declaration per file. Translation and sweep coordinates
    # are expressed in model units. All references used for scoring are SI.
    mm=i%2==0
    div=1. if mm else 1000.
    rng=random.Random(111+i)
    def pt(x,y,z):
        return g.createIfcCartesianPoint((x/div,y/div,z/div))
    def ax(x,y,z,u=(1.,0.,0.)):
        return g.createIfcAxis2Placement3D(pt(x,y,z),g.createIfcDirection((0.,0.,1.)),g.createIfcDirection(u))
    world=g.createIfcGeometricRepresentationContext(None,'Model',3,1e-8,ax(0,0,0),None)
    length=g.createIfcSIUnit(None,'LENGTHUNIT','MILLI' if mm else None,'METRE')
    units=g.createIfcUnitAssignment([length])
    uid=lambda:ifc.guid.compress('%032x'%rng.getrandbits(128))
    g.createIfcProject(uid(),None,'Synthetic quantities',None,None,None,None,[world],units)
    # Quarter turn and translation at parent level. Use the inverse
    # displacement formula here rather than the harness transform.
    base=g.createIfcLocalPlacement(None,ax(-1300,5500,-120,(0.,1.,0.)))
    for k,x,y,h,w,l,d in parts:
        flip=rng.randrange(2)
        down=rng.randrange(2)
        z=h+(d if down else 0)
        orient=(1.,0.,0.) if flip else (0.,-1.,0.)
        local=g.createIfcLocalPlacement(base,ax(y-5500,-x-1300,z+120,orient))
        width,depth=(l,w) if flip else (w,l)
        profile=g.createIfcRectangleProfileDef('AREA',None,None,width/div,depth/div)
        direction=g.createIfcDirection((0.,0.,-1. if down else 1.))
        solid=g.createIfcExtrudedAreaSolid(profile,ax(0,0,0),direction,d/div)
        rep=g.createIfcShapeRepresentation(world,'Body','SweptSolid',[solid])
        geomdef=g.createIfcProductDefinitionShape(None,None,[rep])
        g.createIfcSlab(uid(),None,k,None,None,local,geomdef,None,'FLOOR')
    return g.to_string()


def observed(text,check_mesh=False):
    g=ifc.file.from_string(text)
    factor=unit.calculate_unit_scale(g)
    props={}
    worst=0.
    settings=geom.settings()
    settings.set(settings.USE_WORLD_COORDS,True)
    for obj in g.by_type('IfcSlab'):
        solid=extrusions.from_product(obj,factor)
        props[obj.Name]=solid
        if check_mesh:
            occ=geom.create_shape(settings,obj)
            verts=shape.get_vertices(occ.geometry)
            delta=max(np.max(np.abs(verts.min(0)-solid.lo)),np.max(np.abs(verts.max(0)-solid.hi)))
            volume=math.prod(solid.extent(j) for j in range(3))
            if abs(shape.get_volume(occ.geometry)-volume)>1.e-7 or delta>1.e-7:
                raise ValueError('independent mesh discrepancy')
            worst=max(worst,float(delta))
    assert len(props)==6
    return props,worst


def tables(parts,kind):
    dim=[]
    qty=[]
    for k,x,y,h,w,l,d in parts:
        if k=='S1' and kind in ('shared_depth','common_origin'):d*=2
        q=Decimal(w*l*d)/10**9
        if k=='S1' and kind=='invoice_only':q*=2
        m=lambda z:str(Decimal(z)/1000)
        dim.append(dict(item=k,x=m(x),y=m(y),base=m(h),wide=m(w),long=m(l),deep=d))
        qty.append(dict(item=k,quantity=str(q)))
    if kind=='reorder':qty.reverse()
    return {'dimensions.csv':issue.table(dim).encode('utf-8'),
            'quantities.csv':issue.table(qty).encode('utf-8')}


def gate(files,solids):
    a=balance.reconcile(PLAN,files)['ok']
    def read(name):
        return {r['item']:r for r in csv.DictReader(io.StringIO(files[name].decode('utf-8-sig')))}
    dims=read('dimensions.csv')
    qty=read('quantities.csv')
    assert set(dims)==set(qty)==set(solids)
    b=a
    c=True
    for k,s in solids.items():
        volume=math.prod(s.extent(j) for j in range(3))
        b=b and abs(float(qty[k]['quantity'])-volume)<=.0000005
        row=dims[k]
        x,y,z,w,l,d=[float(row[label]) for label in ('x','y','base','wide','long','deep')]
        limits=(x-w/2,y-l/2,z,x+w/2,y+l/2,z+d/1000)
        c=c and max(abs(old-new) for old,new in zip(s.lo+s.hi,limits))<=.000001
    return a,b,b and c


def study(n):
    rows={k:Counter() for k in VARIANTS}
    peak=0.
    for i in range(n):
        truth=sample(i)
        original,err=observed(model(truth,i),True)
        peak=max(peak,err)
        for k in VARIANTS:
            solids=original
            if k in ('translated','reshaped','common_origin'):
                alt=copy.deepcopy(truth)
                if k=='translated':alt[0][1]+=250
                if k=='reshaped':
                    alt[0][4]//=2
                    alt[0][5]*=2
                if k=='common_origin':alt[0][6]*=2
                solids,_=observed(model(alt,i))
            ok=gate(tables(truth,k),solids)
            for label,flag in zip(('table','volume','extent'),ok):
                rows[k][label]+=int(flag)
    w,l,d=sample(0)[0][4:]
    return dict(n=n,measures='packages accepted',solids_per_fixture=6,base_meshes=6*n,
                example_dimensions_mm=[w,l,d],maximum_corner_error_m=peak,counts=rows)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--n',type=int,default=120)
    parser.add_argument('--out',type=Path)
    opt=parser.parse_args()
    result=json.dumps(study(opt.n),indent=2)
    if opt.out:opt.out.write_text(result+'\n',encoding='utf-8')
    print(result)
