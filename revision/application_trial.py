"""Measure load transfer and beam section errors separately.

The teaching example is invented. The six-row engineering study requires
authorized project inputs. It records errors of our own procedure, with
no drawings, load schedules, grading code or private artifacts.
"""
import argparse
import csv
import math
from pathlib import Path

import beam_cuts
import section_envelope


def write(folder,stem,values):
    folder=Path(folder)
    folder.mkdir(exist_ok=True,parents=True)
    with (folder/(stem+'.csv')).open('w',encoding='utf-8',newline='') as fp:
        wr=csv.DictWriter(fp,fieldnames=values[0].keys(),lineterminator='\n')
        wr.writeheader()
        wr.writerows(values)


def illustration():
    """Ten-metre simple beam. 2 kN/m everywhere, 20 kN at x = 3 m."""
    r=(0,5,10)
    # Half of each bay's uniform load goes to each adjacent node.
    near=beam_cuts.solve(r,r,(5,30,5))
    # Transfer the point at x = 3 with weights 2/5 and 3/5.
    same=beam_cuts.solve(r,r,(13,22,5))
    beam=section_envelope.integrate(r,(2,2),[(3,20)])
    if not (near.reactions==(20,20) and beam.reactions==same.reactions==(24,16)
            and max(near.peak)==75 and max(same.peak)==55 and max(beam.peak)==63):
        raise ValueError('teaching beam')
    rows=[]
    for i in range(101):
        x=i/10
        rows.append(dict(x_m=x,snapped=15*min(x,10-x),distributed=11*min(x,10-x),
                         continuous=24*x-x*x-20*max(0.,x-3)))
    return rows


def measure(p):
    import numpy as np
    import seismic
    import beam_box
    from membrane import consistent
    rows=[]
    for erection in (False,True):
        g=seismic.state(p,erection)
        m=g.m
        for index,(d,phase) in enumerate(g.keys):
            fixed='left' if erection and d==1 else None
            # Reconstruct the earlier nearest-node rule under the same geometry.
            mass=m.area*p.psf/1000
            for i,side in enumerate(g.sides):
                if side.axis==d or (erection and i==3):continue
                ids,t=m.along(side)
                mass[ids]+=consistent(t,0.,side.length)*p.trib*p.panel/1000
            changes=[]
            for _,x,y,load,k in p.mech:
                if x>g.dims[0] or (k==2 and phase!='future'):continue
                distances=np.linalg.norm(m.pts-[x,y],axis=1)
                j=np.argmin(distances)
                if distances[j]>m.h:raise ValueError('unsupported old mapping')
                changes.append((distances[j],load,m.pts[j]-[x,y]))
                mass[j]+=load
            field=g.inertial[index]
            dw=abs(mass.sum()-field.weight.sum())
            first=sum((w*r for gap,w,r in changes),np.zeros(2))
            shape=g.overlay.shape
            deck=p.psf/1000*(m.area@m.pts-shape.area*np.array(shape.centroid.coords[0]))
            # Equal areas need not have the same first moments. Compare seat
            # rounding alone, then the old combination with the stepped deck.
            if not np.allclose((mass-field.weight)@m.pts,first+deck,rtol=0.,atol=1.e-7):
                raise ValueError('weight transfer')
            if dw>1.e-7:raise ValueError('area difference prevents a fixed-weight contrast')
            centre=np.average(m.pts,axis=0,weights=mass)
            drift=float(np.linalg.norm(first)/mass.sum()/m.h)
            combined=float(np.linalg.norm(centre-field.centre)/m.h)
            if abs(combined-np.linalg.norm(first+deck)/mass.sum()/m.h)>1.e-9:
                raise ValueError('centroid discrepancy')
            strip=g.overlay.strips[1-d]
            s,b=strip.stations,strip.breadth
            edge,points=g.loads[index]
            exact,grid=strip.reductions(p.psf/1000,edge,points,fixed)
            fe=beam_cuts.solve(np.arange(0.,g.dims[1-d]+.01,m.h),m.pts[:,1-d],field.weight,fixed)
            if max(abs(x-y) for x,y in zip((*fe.reactions,fe.moments[0]),
                                          (*exact.reactions,exact.moments[0])))>1.e-6:
                raise ValueError('membrane end reactions')
            # A second solver uses rational polynomial bounds even between
            # stations. No added uncertainty is assumed on this project.
            doc=dict(system='beam',fixed=fixed or 'simple',stations=s.tolist(),
                     line=(b*p.psf/1000+edge).tolist(),points=[list(map(float,pt)) for pt in points])
            check=beam_box.solve(doc)['actions']
            if not all(r['exact'] for r in check.values()):raise ValueError('unresolved bound')
            differential=[abs(check[name]['absolute']-value) for name,value in (
                ('left',abs(exact.reactions[0])),('right',abs(exact.reactions[1])),
                ('shear',max(exact.shear)),('moment',max(exact.peak)))]
            if max(differential)>1.e-6:raise ValueError('rational beam comparison')
            da=max(abs(x-y) for x,y in zip(grid.reactions,exact.reactions))
            dm=max(abs(x-y) for x,y in zip(grid.moments,exact.moments))
            if max(da,dm)>1.e-6:raise ValueError('grid checks')
            def missed(a,b):
                if b<=0 or a>b+1.e-6:raise ValueError('incompatible peak')
                return max(0.,(b-a)*100/b)
            rows.append(dict(stage=phase,axis='XY'[d],support=fixed or 'simple',units=len(changes),
                   offset_units=sum(v[0]>1.e-9 for v in changes),
                   largest_move_cells=max((v[0]/m.h for v in changes),default=0.),
                   total_weight_error_kip=float(dw),first_moment_error_kip_ft=float(np.linalg.norm(first)),
                   centre_shift_cells=drift,seat_error_ft=field.position_error,
                   stepped_deck_shift_cells=float(np.linalg.norm(deck)/mass.sum()/m.h),
                   combined_shift_cells=combined,fringe_units=int(field.extended),
                   reach_cells=float(field.reach_cells),
                   support_error_kip=float(da),station_moment_error_kip_ft=float(dm),
                   peak_shear_gap_kip=differential[2],peak_moment_gap_kip_ft=differential[3],
                   shear_shortfall_pct=missed(max(map(abs,grid.shear)),max(exact.shear)),
                   moment_shortfall_pct=missed(max(grid.peak),max(exact.peak))))
    if len(rows)!=6:raise ValueError('expected two directions at three stages')
    return rows


def run(rec,folder):
    import seismic
    obs=measure(seismic.parse(rec))
    write(folder,'application',obs)
    write(folder,'beam_example',illustration())
    return obs


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--project',type=Path)
    args=parser.parse_args()
    if args.project:
        from recordset import LocalRecords
        print(run(LocalRecords.from_disk(args.project),args.out))
    else:write(args.out,'beam_example',illustration())
