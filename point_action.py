"""Transfer an action at its actual point, including near a mesh opening."""
import math


def corners(x,y,active):
    """x and y in grid intervals. active holds lower-left indices of squares.

    Q4 shape values give the unique four weights reproducing 1, x, y, xy.
    An edge or vertex can be on the boundary of several squares. Those
    squares must assign identical positive weights to their common nodes.
    """
    def locate(v):
        if not math.isfinite(v):raise ValueError('nonfinite coordinate')
        k=round(v)
        if abs(k-v)<1.e-10:return float(k),(k-1,k)
        return v,(math.floor(v),)
    x,ix=locate(float(x))
    y,iy=locate(float(y))
    found=()
    for i in ix:
        for j in iy:
            if (i,j) not in active:continue
            u,v=x-i,y-j
            rows=tuple(sorted((a,b,w) for a,b,w in (
                (i,j,(1-u)*(1-v)),(i+1,j,u*(1-v)),(i+1,j+1,u*v),(i,j+1,(1-u)*v)) if w>0))
            if found and rows!=found:raise ValueError('incompatible boundary weights')
            found=rows
    if not found:raise ValueError('no active element at the applied point')
    return found
