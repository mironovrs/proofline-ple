"""Condense the common roof translation of shear-flexible panels connected at vertical joints."""
import math
from types import SimpleNamespace
import re
import numpy as np
from recordset import plain,numeric,number,lookup


def segment(width_ft,thickness,height_ft,fc,joint,solid=1.,crack=.5):
    """Return force effects per unit shear. Joint stiffness is total per joint in kip/in."""
    lengths=np.array(width_ft,dtype=float)*12
    n=len(lengths)
    h=height_ft*12.
    if min(*lengths,thickness,h,fc,crack)<=0 or min(np.atleast_1d(solid))<=0 or joint<0:
        raise ValueError('positive lengths, material and stiffness')
    ec=57.*math.sqrt(fc)
    shear=ec/2.4
    area=lengths*thickness
    k_axial=ec*area/h
    EI=crack*ec*area*lengths**2/12*solid
    GA=shear*area*(5./6)*solid
    a=h**3/(3*EI)+h/GA
    b=h*h/(2*EI)
    c=h/EI
    det=a*c-b*b
    kuu,kut,ktt=c/det,-b/det,a/det
    K=np.zeros((1+2*n,1+2*n))
    K[0,0]=kuu.sum()
    K[0,2::2]=K[2::2,0]=kut
    K[1::2,1::2]=np.diag(k_axial)
    K[2::2,2::2]=np.diag(ktt)
    S=np.zeros((n-1,len(K)))
    for i in range(n-1):
        S[i,2*i+1:2*i+5]=[1,.5*lengths[i],-1,.5*lengths[i+1]]
    K+=joint*(S.T@S)
    f=np.zeros(len(K))
    f[0]=1.
    v=np.linalg.solve(K,f)
    if np.max(abs(K@v-f))>1.e-6:raise ValueError('coupled wall residual')
    k=1/v[0]
    q=kuu*v[0]+kut*v[2::2]
    # Report the base couple in the protocol's positive end-force convention.
    M=q*h-(kut*v[0]+ktt*v[2::2])
    N=k_axial*v[1::2]
    T=np.abs(M)/(.8*lengths)+abs(N)
    js=joint*(S@v)
    if not math.isclose(sum(q),1.,abs_tol=1.e-8) or abs(N.sum())>1e-8:
        raise ValueError('wall balance')
    return SimpleNamespace(k=k,q=q,moment=M,axial=N,hold=T,joint=js,slip=S@v)


def verify(doc):
    case=plain(doc.split('APPENDIX A')[-1])
    width=numeric(r'from \w+ ([\d.]+) ft panels',case)
    n=round(numeric(r'segment ([\d.]+) ft long',case)/width)
    h=numeric(r'cantilever height ([\d.]+) ft',case)
    t=numeric(r'panels, ([\d.]+) in solid',case)
    fc=numeric(r"f' *c = ([\d,]+) psi",case)
    spring=numeric(r'joint spring [\d.]+ x [\d.]+ = ([\d.]+) kip/in',case)
    z=segment([width]*n,t,h,fc,spring)
    zero=segment([width]*n,t,h,fc,0)
    checks=[]
    for name,value,pat in [('Stiffness',z.k,r'k_seg ([\d,.]+) kip'),('End joint',abs(z.joint[0]),r'end joint\).+?force ([\d.]+) kip'),
                           ('Inner joint',abs(z.joint[1]),r'middle joint\).+?force ([\d.]+) kip'),
                           ('Base moment',abs(z.moment[0]),r'base moment.+?force ([\d.]+) kip'),
                           ('Axial',abs(z.axial[0]),r'axial force.+?segment force ([\d.]+) kip'),
                           ('Isolated',zero.k,r'has k *seg = ([\d,.]+) kip')]:
        stated=lookup(pat,case)
        last=10**(-len(stated.split('.')[-1]))
        checks.append((name,value,number(stated),abs(value-number(stated))/last))
    return checks
