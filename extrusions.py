"""Independent geometry of rectangular IFC sweeps, in global coordinates.

Reject holes in the profile, non-axis-aligned sweeps and mapped items. Never
replace a nonrectangular footprint by its bounding box. Relative placements
and the depth direction are both applied before changing units.
"""
from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class Solid:
    name:str
    lo:tuple
    hi:tuple

    def extent(self,axis):
        return self.hi[axis]-self.lo[axis]


def prism(name,xy,vector,transform,scale):
    corners=np.asarray(xy,dtype=float)
    if corners.shape==(5,2) and np.allclose(corners[0],corners[-1],rtol=0,atol=1.e-7):
        corners=corners[:-1]
    if corners.shape!=(4,2) or not np.isfinite(corners).all():
        raise ValueError('require one rectangle per body')
    transform=np.asarray(transform,dtype=float)
    if transform.shape!=(4,4) or not np.all(np.isfinite(transform)) or not np.isfinite(scale) or scale<=0:
        raise ValueError('invalid project transform')
    if not np.allclose(transform[:3,:3].T@transform[:3,:3],np.eye(3),atol=1.e-7,rtol=0):
        raise ValueError('nonrigid placement')
    along=transform[:3,:3]@np.asarray(vector)*scale
    if not np.isfinite(along).all() or np.linalg.norm(along[:2])>1.e-6 or abs(along[2])<1.e-6:
        raise ValueError('only vertical extrusions are supported')
    a=(transform[:3,:2]@corners.T).T+transform[:3,3]
    b=np.round(a*scale,6)
    if np.ptp(b[:,2])>1.e-6:raise ValueError('inclined base')
    edges=np.roll(b[:,:2],1,axis=0)-b[:,:2]
    if (len(set(map(tuple,b[:,:2])))!=4 or any(len(set(k))!=2 for k in b[:,:2].T) or
            not np.all(np.count_nonzero(edges,axis=1)==1)):
        raise ValueError('nonrectangular footprint')
    cloud=np.vstack((b,b+along)).round(6)
    return Solid(name,tuple(map(float,cloud.min(axis=0))),tuple(map(float,cloud.max(axis=0))))


def from_product(entity,factor):
    import ifcopenshell.util.placement as placement
    bodies=[r for r in entity.Representation.Representations if r.RepresentationIdentifier=='Body']
    if len(bodies)!=1 or len(bodies[0].Items)!=1:
        raise ValueError('expected one body')
    item=bodies[0].Items[0]
    if not item.is_a('IfcExtrudedAreaSolid'):raise ValueError('unsupported body')
    frame=placement.get_local_placement(entity.ObjectPlacement)
    if item.Position:frame=frame@placement.get_axis2placement(item.Position)
    direction=np.asarray(item.ExtrudedDirection.DirectionRatios)
    if np.linalg.norm(direction)<1.e-12:raise ValueError('empty direction')
    orientation=direction*item.Depth/np.linalg.norm(direction)
    profile=item.SweptArea
    if profile.is_a()=='IfcRectangleProfileDef':
        if profile.Position:frame=frame@placement.get_axis2placement(profile.Position)
        x,y=profile.XDim/2,profile.YDim/2
        corners=[(-x,-y),(x,-y),(x,y),(-x,y)]
    elif profile.is_a()=='IfcArbitraryClosedProfileDef' and profile.OuterCurve.is_a('IfcPolyline'):
        corners=[q.Coordinates[:2] for q in profile.OuterCurve.Points]
    else:raise ValueError('unsupported profile')
    return prism(entity.Name,corners,orientation,frame,factor)
