"""Plot a displacement field from the same controlled experiment as Fig. H.

The height is the horizontal component. It is an ordinate in a graph.
All intermediate values follow the bilinear interpolation of the element.
"""
from pathlib import Path
import argparse
import csv
import numpy as np
from matplotlib.colors import LinearSegmentedColormap,to_hex
import plates as art


def data(folder):
    def rows(name):
        with (folder/(name+'.csv')).open(encoding='utf-8-sig',newline='') as fp:
            return list(csv.DictReader(fp))
    r=rows('field')
    x=sorted({float(v['x_ft']) for v in r})
    y=sorted({float(v['y_ft']) for v in r})
    field={(float(v['x_ft']),float(v['y_ft'])):float(v['u_ft']) for v in r}
    if (len(r)!=len(field) or x!=[4*i for i in range(10)] or y!=[4*i for i in range(5)]):
        raise ValueError('incomplete rectangular mesh')
    for s in rows('work_example'):
        observed=field[float(s['position_ft']),0]
        if abs(observed-float(s['u1_ft']))>1.e-12:raise ValueError('edge trace mismatch')
    return np.array([[field[a,b] for a in x] for b in y])*1000


def draw(folder):
    u=data(folder)
    white='#FFF9E8'
    mint='#65E3C0'
    light='#AFCCD1'
    bg='#0A2631'
    p=art.Plate(bg,h=832)
    for x in range(0,1601,32):
        p.rule(x,0,x,832,'#102E39' if x%160 else '#153742',.65)
    for y in range(0,833,32):
        p.rule(0,y,1600,y,'#102E39' if y%160 else '#153742',.65)
    p.text(800,66,'P H Y S I C A L    E N G I N E E R I N G ’ S    L A S T    E X A M',20,'b',mint,'center')
    p.text(800,185,'Proofline',131,'strong',white,'center')
    p.text(800,316,'Did the check survive the last edit?',39,'s',white,'center')
    for sign in (-1,1):
        p.rule(800+sign*317,66,800+sign*718,66,'#48717B',1.25,z=2.8)
        p.dot(800+sign*317,66,3.8,mint,'none',z=3)
    def place(i,j,z=0):
        return 132+108*i+91*j,622+6*i-44*j-48*z
    for j in range(5):p.path([place(0,j),place(9,j)],'#577880',1,z=3,dash=(0,(4,4)))
    for i in range(10):p.path([place(i,0),place(i,4)],'#577880',1,z=3,dash=(0,(4,4)))
    # Draw subcells back to front with shared nodal samples.
    n=8
    cmap=LinearSegmentedColormap.from_list('field',
        [(0.,'#D96E43'),(.31,'#643E42'),(.38,'#243C52'),(.54,'#126073'),(.82,'#10AD9A'),(1.,'#92F4AE')])
    for j in range(3,-1,-1):
        for i in range(9):
            def z(a,b):
                return (1-b)*((1-a)*u[j,i]+a*u[j,i+1])+b*((1-a)*u[j+1,i]+a*u[j+1,i+1])
            def v(a,b):return place(i+a,j+b,z(a,b))
            for k in range(n-1,-1,-1):
                for m in range(0,n):
                    a,b=m/n,k/n
                    rect=[v(a,b),v(a+1/n,b),v(a+1/n,b+1/n),v(a,b+1/n)]
                    col=to_hex(cmap((z(a+.5/n,b+.5/n)+1.4)/4.7))
                    p.poly(rect,col,col,.7,z=12-2*j)
            for m in range(n+1):
                w=1.25 if m in (0,n) else .57
                col='#B6FFEA' if m in (0,n) else '#81C6C1'
                for low,high in ((v(0,m/n),v(1,m/n)),(v(m/n,0),v(m/n,1))):
                    p.path([low,high],col,w,z=13-2*j)
    for i in range(10):
        for j in (0,4):
            q=place(i,j,u[j,i])
            p.dot(*q,3.1,white,bg,1,z=23)
            if j==0:
                p.path([q,place(i,j)],'#C0D6D6',.9,z=20,dash=(0,(5,3)))
                p.dot(*place(i,j),2.6,bg,'#B3D3D0',1,z=21)
    # The seven stations at which the perturbation was imposed.
    p.path([place(i,0,u[0,i]) for i in range(7)],white,3.,z=21)
    for i in range(7):
        p.dot(*place(i,0,u[0,i]),6.7,bg,white,2.1,z=23)
    p.text(84,776,'SYNTHETIC ROOF     /     36 ELEMENTS',18.5,'x',mint)
    p.text(722,775,'Horizontal displacement   /   10⁻³ ft',19.8,'s',light,'right',maxw=338)
    p.text(795,775,'−1.4',18.5,'m',white,'right')
    for k in range(160):
        p.rect(810+1.57*k,769,1.64,12,to_hex(cmap(k/159)),z=4)
    p.text(1078,775,'+3.3',18.5,'m',white)
    p.text(1516,776,'SEVEN TEST NODES     /     FIG. H',18.5,'x',mint,'right')
    return p


if __name__=='__main__':
    root=Path(__file__).resolve().parent
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tables',type=Path,default=root/'tables')
    parser.add_argument('--out',type=Path,default=root/'figures')
    args=parser.parse_args()
    art.OUT=args.out
    art.PROOF=args.out.parent/'previews'
    draw(args.tables).save('cover',150)
