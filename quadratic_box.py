"""Stationary points of a low-dimensional uncertain quadratic.

Fix the variables that occur only to first power at interval endpoints, one
at a time. This preserves the attainable minimum and maximum. If the remaining
polynomial is quadratic, its extrema are attained on faces of that smaller
box. On each face test stationary points in the free directions. A singular
stationary family reaches a smaller face with the same value along a null
direction. Thus singular systems are skipped and vertices always remain.
"""
from fractions import Fraction
from itertools import product
from math import prod


def solve(matrix,rhs):
    """Small rational elimination with a nonzero pivot in each column."""
    n=len(rhs)
    rows=[list(r)+[v] for r,v in zip(matrix,rhs)]
    for i in range(n):
        j=next((k for k in range(i,n) if rows[k][i]),None)
        if j is None:return
        rows[i],rows[j]=rows[j],rows[i]
        rows[i]=[x/rows[i][i] for x in rows[i]]
        for k,r in enumerate(rows):
            if k!=i and r[i]:
                rows[k]=[x-r[i]*y for x,y in zip(r,rows[i])]
    return [r[-1] for r in rows]


def candidates(poly,degree,sources,readings,axes):
    """Return each critical candidate in original column units."""
    affine=[i for i,n in enumerate(degree) if n==1]
    fixed=[i for i in range(len(sources)) if i not in axes]
    endpoints=[(x-s.radius,x+s.radius) for x,s in zip(readings,sources)]
    n=len(axes)
    for ends in product((0,1),repeat=len(affine)):
        row=list(readings)
        for i,k in zip(affine,ends):row[i]=endpoints[i][k]
        si=[src.convert(z) for z,src in zip(row,sources)]
        h=[[Fraction(0)]*n for _ in axes]
        linear=[Fraction(0)]*n
        for powers,coef in poly.items():
            terms=[j for j,i in enumerate(axes) for _ in range(powers[i])]
            if not terms:continue
            val=coef*prod(si[i]**powers[i] for i in fixed if powers[i])
            if len(terms)==1:
                linear[terms[0]]+=val
            else:
                j,k=terms
                h[j][k]+=val
                h[k][j]+=val
        for face in product((-1,0,1),repeat=n):
            free=[j for j,f in enumerate(face) if f<0]
            locked=[j for j,f in enumerate(face) if f>=0]
            candidate=row.copy()
            for j in locked:
                column=axes[j]
                candidate[column]=endpoints[column][face[j]]
            rhs=[-linear[j]-sum(h[j][k]*sources[axes[k]].convert(candidate[axes[k]])
                                for k in locked) for j in free]
            values=solve([[h[j][k] for k in free] for j in free],rhs)
            if values is None:continue
            for j,z in zip(free,values):
                i=axes[j]
                candidate[i]=(z-sources[i].offset)/sources[i].scale
            if all(a<=v<=b for v,(a,b) in zip(candidate,endpoints)):yield tuple(candidate)


def exact(poly,degree,sources,readings,point):
    axes=[i for i,n in enumerate(degree) if n>=2]
    if not axes or len(axes)>4 or any(sum(p[i] for i in axes)>2 for p in poly):return
    small=large=None
    for candidate in candidates(poly,degree,sources,readings,axes):
        v=point(poly,[s.convert(x) for x,s in zip(candidate,sources)])
        if small is None or v<small[0]:small=v,candidate
        if large is None or v>large[0]:large=v,candidate
    return small,large
