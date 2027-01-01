"""Material balance by route station. Distinguish conductor feet from circuit feet."""
import math
from collections import defaultdict
from types import SimpleNamespace
from shapely.geometry import Point
from corridor import components,envelope
from tariffs import line,roll


def walls(p,path):
    hits={}
    for name,room,space,rating in p.rooms:
        if not rating:continue
        for point in components(room.boundary.intersection(path)):
            if not isinstance(point,Point):continue
            u=round(path.project(point),4)
            if u<.01 or u>=path.length-.01:continue
            hits[u]=max(hits.get(u,0),rating)
    return list(hits.values())


def takeoff(p,d):
    q=defaultdict(float)
    def pair(code,mat,qty):
        q[code]+=qty
        q[mat]+=qty
    n=d.n
    wire=d.w
    if d.job.building:
        length=d.path.length
        bends=len(d.path.coords)-2
        ratings=walls(p,d.path)
        q['PULL-IN']=n*(length+2*p.site.rise+20)
        q['CBL-'+wire.name]=q['PULL-IN']*3
        pair('TERM-IN','TERM-KIT',n*6)
        pair('SEISMIC','SEISMIC-BR',math.ceil(length/p.site.lateral)+math.ceil(length/p.site.longitudinal))
        pair('PBOX','PBOX-36',len(d.nodes))
        if d.kind.startswith('TRAY'):
            pair('TRAY-24','TRAY-24-'+('SB' if d.kind=='TRAY-EN' else 'LD'),length)
            if d.kind=='TRAY-EN':pair('TRAY-COV','TRAY-COV-24',length)
            pair('TRAY-BOND','BOND-2',length)
            pair('RMC-5','RGS-5',n*2*p.site.rise)
            pair('ELBOW-5','ELBOW-RGS5',2*n)
            area=(p.conduits['RMC',4][1]/wire.od)**2*.4
            pair('FIRE-SLV','FIRE-SLV-4',ratings.count(2)*math.ceil(3*n/max(1,math.floor(area))))
            pair('FIRE-RMC','FIRESTOP-RMC5',ratings.count(1)*n)
        else:
            codes=('RMC-5','RGS-5') if d.kind=='RMC' else ('EMT-4','EMT-4IN')
            pair(*codes,n*(length+2*p.site.rise))
            pair('ELBOW-5','ELBOW-RGS5',n*(2+bends))
            pair('FIRE-RMC','FIRESTOP-RMC5',n*len(ratings))
        return q

    pits=sum(s.kind=='MH' for s in d.nodes)
    risers=sum(s.kind=='RISER_POLE' for s in d.nodes)
    trench=direct=air=0.
    for s in d.segments:
        tag=s.tag
        L=s.path.length
        if tag=='OH':
            air+=L
            continue
        trench+=L
        count=s.rows*s.cols
        if tag=='HDD':
            cost=p.bore_rates[count]*L*(1+p.extra*(s.cover>p.deep))+p.bore_pit
            q['SUB-HDD']+=max(cost,p.bore_min)
        if tag in ('JB','JS'):
            jb,extra,mob,js,carrier,pit=p.jacking
            q['SUB-'+tag]+=((jb+(count-1)*extra)*L+mob if tag=='JB' else (js+count*carrier)*L+pit)
            q['RGS-'+str(s.diameter)]+=count*L
        if tag not in ('CE','UE','DB'):continue
        pair('TAPE','TAPE-DET',L)
        if tag in ('CE','UE'):
            w,h=envelope(p,tag,s.diameter,s.rows,s.cols)
            depth=(s.cover+h+3)/12
            width=w/12+1
            env=w*h*L/144/27
            od=p.conduits[tag,s.diameter][0]
            pair('DUCT-'+tag,('EB20-' if tag=='CE' else 'SCH40-')+str(s.diameter),L*count)
            q['SPACER']+=count*(math.floor(L/5)+1)
            pair('GND-DB','GND-4/0',L)
            sand=0.
            if tag=='CE':
                pair('CONC-PL','CONC-3000',env-count*math.pi/4*(od/12)**2*L/27)
                if s.reinforce:
                    bars=6 if w>30 else 4
                    ties=math.floor(L/3)+1
                    pair('REBAR','REBAR-4',bars*.668*L+ties*.376*2*(w+h-6)/12)
            else:
                sand=width*(h+9)/12*L/27-env
            excav=depth*width*L/27
            q['EX-MACH']+=excav
        else:
            direct+=L
            width=8/12
            height=2.155*wire.od
            depth=(s.cover+height+3)/12
            sand=width*(height+6)/12*L/27
            env=0.
            excav=width*depth*L/27
            q['EX-TRCH']+=L
        pair('SAND-BED','SAND',sand)
        q['BF-COMP']+=excav-env-sand
        q['DEWATER']+=L*s.wet
        q['TBOX']+=L*(s.protect=='box')
        pair('PAVE-CUT','ASPHALT',s.path.intersection(p.patch).length*(width+2)/9)
    for z in d.nodes:
        if z.kind=='MH':
            excav=11.33*13.33*8/27
            rock=11.33*13.33*.5/27
            q['EX-MACH']+=excav
            q['BF-COMP']+=excav-7.33*9.33*7.5/27-rock
            q['TBOX']+=20*(z.protect=='box')
            q['DEWATER']+=25*z.wet
            pair('MH-SET','MH-PRECAST',1)
            pair('MH-BASE','ROCK-BASE',rock)
        if 'POLE' in z.kind:
            pair('POLE-SET','POLE-'+str(z.height),1)
            q['POLE-HOLE']+=1
            pair('XARM','XARM-ASSY',1+z.dead)
            pair('GUY','GUY-ASSY',z.guys)
    if air>0:
        pair('RISER','RISER-ASSY',n*risers)
        pair('STRING','ACSR-'+d.acsr,3*air*1.015)
    circuit=trench+6*pits+36+40*risers
    q['DBC-LAY']+=n*direct
    q['PULL-MV-L' if wire.mils>=250000 else 'PULL-MV']+=n*(circuit-direct)
    q['CBL-'+wire.name]+=3*n*circuit
    pair('TERM-MV','TERM-KIT',6*n)
    pair('SPLICE-MV','SPLICE-KIT',max(0,math.ceil(circuit/p.reel)-1)*3*n)
    pair('FIREPROOF','FIRETAPE',12*3*n*pits)
    return q


def price(p,d):
    quantities=takeoff(p,d)
    if min(quantities.values())<-.00001:raise ValueError('negative quantity')
    d.lines={code:line(p,code,qty,d.acsr in ('336.4','477')) for code,qty in sorted(quantities.items()) if qty>1.e-7}
    d.money=[math.fsum(r[i] for r in d.lines.values()) for i in range(2,7)]
    d.direct=math.fsum(d.money[1:])
    d.length=math.fsum(s.path.length for s in d.segments)
    return d
