"""Does the force at a stepped opening do the correct work?

Each generated roof has a rectangular opening, one real seat on its lip
and an invalid point just inside. No PLE inputs, model or solver required.
"""
import argparse
import csv
from itertools import product
import math
from pathlib import Path
import numpy as np
from shapely import contains_xy
from shapely.geometry import box

from inertia import integrate
from membrane import Mesh
from roof_load import Overlay


def rectangle(a,b,i):
    # Integral of t**i from a to b. Coordinates are relative to the roof.
    return (b**(i+1)-a**(i+1))/(i+1)


def experiment():
    rng=np.random.default_rng(77)
    for side,k in product(range(4),range(36)):
        axis=side//2
        face=1 if side%2 else -1
        h=float(rng.choice((1.,2.,4.,8.)))
        origin=h*rng.integers(-40,40,size=2)
        extent=h*rng.integers(10,18,size=2)
        offset=rng.uniform(-.45,.45,size=2)
        offset[axis]=-face*(k+1)/80
        lower=h*(rng.integers(2,5,size=2)+offset)
        upper=lower+h*rng.integers(2,5,size=2)
        net=box(*origin,*(origin+extent)).difference(box(*(origin+lower),*(origin+upper)))
        mesh=Mesh(*extent,h,lambda x,y:np.where(contains_xy(net,x,y),0,-1),origin)
        domain=Overlay(mesh,net,[net])
        pos=(lower+upper)/2
        pos[axis]=(lower if face<0 else upper)[axis]
        seated=origin+pos
        wrong=seated.copy()
        wrong[axis]-=face*h*.001
        try:domain.seat(wrong)
        except ValueError:refused=1
        else:refused=0
        q,w=rng.uniform(.25,2.,2)
        f=integrate(mesh,q,[],[(*seated,w)],domain)
        def A(i,j):
            gross=rectangle(0,extent[0],i)*rectangle(0,extent[1],j)
            hole=rectangle(lower[0],upper[0],i)*rectangle(lower[1],upper[1],j)
            return q*(gross-hole)+w*pos[0]**i*pos[1]**j
        total=A(0,0)
        centre=np.array([A(1,0),A(0,1)])/total
        polar=A(2,0)+A(0,2)-total*(centre@centre)
        x,y=(mesh.pts-origin).T
        rx,ry=f.unit_couple.reshape(-1,2).T
        L=max(extent)
        translation=rotation=0.
        for i,j in product((0,1),repeat=2):
            phi=x**i*y**j
            scale=L**(i+j)
            translation=max(translation,abs(f.weight@phi-A(i,j))/(scale*total))
            # Work under a unit couple about the physical centre of mass.
            ex=(centre[1]*A(i,j)-A(i,j+1))/polar
            ey=(A(i+1,j)-centre[0]*A(i,j))/polar
            rotation=max(rotation,L*max(abs(rx@phi-ex),abs(ry@phi-ey))/scale)
        original=np.average(mesh.pts,axis=0,weights=mesh.area)
        drift=math.dist(original,net.centroid.coords[0])/h
        yield dict(side='WESN'[side],trial=k,
                   area_error_cells=abs(mesh.area.sum()-net.area)/h**2,
                   deck_shift_cells=drift,reach_cells=f.reach_cells,extended=int(f.extended),
                   void_refused=refused,centre_error_cells=math.dist(origin+centre,f.centre)/h,
                   polar_relative=abs(f.polar/polar-1),translation_work=translation,rotation_work=rotation)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    opt=parser.parse_args()
    rows=list(experiment())
    with opt.out.open('w',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=rows[0],lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows),{k:max(r[k] for r in rows) for k in rows[0] if k!='side'})
    print('Extended',sum(r['extended'] for r in rows),'refused',sum(r['void_refused'] for r in rows))
