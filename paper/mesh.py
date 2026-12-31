"""Refine the wind mesh on a fixed order read from the delivered workbook.

The two alternative transfers are numerical experiments. Each still has just
one scalar spring per support. This is not a new structural design or a grade.
Provide authorized inputs and our own untouched exported submission.zip.
"""
import argparse
import csv
from pathlib import Path
import numpy as np
from scipy import sparse
from scipy.sparse.linalg import splu

import wind
import wind_issue
from recordset import LocalRecords, sheets
from issue import reopen
from membrane import consistent


MODES=('snap','point','width')


def transfer(p,m,mode):
    """Row i of B averages displacement parallel to the resisting wall."""
    rr,cc,v=[],[],[]
    worst=0.
    for i,pier in enumerate(p.piers):
        line=p.lines[pier.panel.side]
        nodes,x=m.along(line)
        s=(pier.a+pier.b)*.5
        d=2*nodes+line.axis
        if mode=='snap':
            w=(d==m.sd[i]).astype(float)
        elif mode=='point':
            w=np.maximum(0.,1.-abs(x-s)/m.h)
        elif mode=='width':
            w=consistent(x,pier.a,pier.b)/(pier.b-pier.a)
        else:
            raise ValueError(mode)
        assert np.isclose(w.sum(),1.,rtol=0,atol=1.e-10) and w.min()>=-1.e-12
        shift=abs(float(w@x)-s)/m.h
        worst=max(worst,shift)
        for j in np.flatnonzero(w):
            rr.append(i)
            cc.append(int(d[j]))
            v.append(float(w[j]))
    assert worst<=(.5 if mode=='snap' else 0)+1.e-8
    B=sparse.csr_matrix((v,(rr,cc)),shape=(len(p.piers),m.n))
    return B,worst


def aggregate(m,s,h0):
    """Max absolute signed average over the *same* coarse squares and cases."""
    n=round(h0/m.h)
    assert n>=1 and abs(h0/m.h-n)<1.e-10
    ij,ind,count=np.unique(m.ij//n,axis=0,return_inverse=True,return_counts=True)
    assert (count==n*n).all()
    total=np.zeros((len(ij),s.shape[1]))
    np.add.at(total,ind.ravel(),s)
    return ij,np.max(abs(total))/(n*n)


def fixed_limit(m,s,capacity,h):
    """Re-bin signed shear by fixed L2 squares, preserving case identity."""
    if m.h>h:
        return ''
    n=round(h/m.h)
    ij,ind,count=np.unique(m.ij//n,axis=0,return_inverse=True,return_counts=True)
    assert (count==n*n).all()
    total=np.zeros((len(ij),s.shape[1]))
    caps=np.zeros(len(ij))
    np.add.at(total,ind.ravel(),s)
    np.maximum.at(caps,ind.ravel(),capacity)
    np.testing.assert_array_equal(caps[ind.ravel()],capacity)
    return 1000*np.max(abs(total)/caps[:,None])/(n*n)


def solve(p,z,m,mode):
    B,shift=transfer(p,m,mode)
    shear=z.stiffness*12
    ea=p.rod[z.rods]*p.steel
    K=m.stiffness(shear,ea)-m.kfix+B.T@sparse.diags(m.sk)@B
    u=splu(K.tocsc()).solve(m.force)
    residual=np.max(abs(K@u-m.force))
    r=m.sk[:,None]*(B@u)
    f=m.force-B.T@r
    imbalance=np.max(abs(f.reshape(-1,2,f.shape[1]).sum(0)))
    torque=np.max(abs(m.pts[:,0]@f[1::2]-m.pts[:,1]@f[0::2]))
    assert residual<1e-6 and imbalance<1e-5 and torque<1.e-4
    # Compute engineering shear directly from the four corner displacements
    # ordered lower left, lower right, upper right, upper left.
    x,y=u[2*m.conn],u[2*m.conn+1]
    gamma=(x[:,2]+x[:,3]-x[:,0]-x[:,1]+y[:,1]+y[:,2]-y[:,0]-y[:,3])/(2*m.h)
    s=gamma*shear[m.zone,None]
    if mode=='snap':
        control=m.solve(shear,ea,m.force,verify=True)
        for a,b in [(s,control.stress),(r,control.restoring),(u,control.u)]:
            np.testing.assert_allclose(a,b,rtol=1e-7,atol=1e-8)
    key=abs(r[m.side_id==list(p.lines).index('W'),0].sum())
    peak=np.max(abs(s))*1000
    ratios=np.zeros(len(z.deck))
    capacity=p.strength[z.deck[m.zone]]
    cells=1000*np.max(abs(s),axis=1)/capacity
    np.maximum.at(ratios,m.zone,cells)
    windows,fixed=aggregate(m,s,p.level['L1'])
    return windows,dict(transfer=mode,level=m.level,cells=len(m.zone),step=m.h/p.level['L1'],
        max_snap_in_steps=shift,reference=key,cell_peak=peak,fixed_peak=fixed*1000,
        utilization=np.max(ratios),zones_over=int(np.sum(ratios>1+1e-9)),
        cells_over=int(np.sum(cells>1+1e-9)),
        l2_utilization=fixed_limit(m,s,capacity,p.level['L2']),
        equilibrium_bound=max(residual/1.e-6,imbalance/1.e-5,torque/1.e-4))


def run(inputs,archive):
    p=wind.read(LocalRecords.from_disk(inputs))
    raw=archive.read_bytes()
    z=wind_issue.replay(raw,p)
    rows=sheets(reopen(raw)['lateral_schedule.xlsx'])['Convergence']
    measured={x[0]:x[1:] for x in rows[1:]}
    assert tuple(p.level)==('L1','L2','L3') and set(measured)==set(p.level)
    p.level['L4']=p.level['L3']/2
    table=[]
    for level in p.level:
        m=wind.model(p,level)
        for mode in MODES:
            windows,row=solve(p,z,m,mode)
            if not table:
                same=windows
            np.testing.assert_array_equal(windows,same)
            if level in measured and mode=='snap':
                np.testing.assert_allclose(
                    [m.h,row['cells'],row['cell_peak'],row['reference']],
                    measured[level],rtol=1.e-7,atol=1.e-6)
            table.append(row)
    # Use the same L2 anchors for all rows, with fixed_peak normalized by
    # the original L2 cell maximum to keep the two shear scales comparable.
    base=next(t.copy() for t in table if t['level']=='L2' and t['transfer']=='snap')
    for t in table:
        t['reference']/=base['reference']
        t['cell_peak']/=base['cell_peak']
        t['fixed_peak']/=base['cell_peak']
        for k,v in t.items():
            if k=='equilibrium_bound':
                # Store a conservative decade ceiling on a normalized residual,
                # rather than claim reproducible last bits from sparse solvers.
                t[k]=int(max(-12,np.ceil(np.log10(max(v,1.e-12)))))
            elif isinstance(v,(float,np.floating)):
                t[k]=round(float(v),8)
    return table


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inputs',type=Path)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    opt=parser.parse_args()
    table=run(opt.inputs,opt.archive)
    with opt.out.open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(table[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(table)
