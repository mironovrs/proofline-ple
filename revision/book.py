"""Plot measured plates and bind a searchable PDF with tested data links.

All tables and scripts are committed before the PDF. Pin each data link to
that commit. The entry and the dataset for the figures have separate pins.
"""
from pathlib import Path
import argparse
import io
import math
import re
import matplotlib
import plates as art
import charts
from matplotlib.backends.backend_pdf import PdfPages
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import Fit

HOME=Path(__file__).resolve().parent
PROJECT='https://github.com/mironovrs/proofline-ple/'
CONTENTS=(
 ('procedure','Procedure','Follow one check from the brief to the final file','METHODS.md'),
    ('reset','A faster weather sweep','Compare the same controls two ways','reset_pairs.csv reset_surface.csv reset_schedule.csv'),
 ('transfer','Unfamiliar work','Score the archived numbers in eight families','transfer_sample.csv transfer_pairs.csv'),
 ('paired','The 29 development tasks','Hold the judge fixed within each pair','paired_dev.csv paired_summary.csv'),
 ('efficiency','What the searches cost','Separate the numerical limits from model usage','cost_actors.csv cost_caps.csv cost_series.csv'),
 ('breakdown','When a file reads cleanly','Locate low grades after successful delivery','output_files.csv paired_dev.csv'),
 ('stamps','An edit after a check','Distinguish a stale test from a changed answer','stamp_initial.csv stamp_candidate.csv'),
 ('mechanics','What equilibrium misses','Recover every nodal force without the solver','work_example.csv work.csv'),
 ('positions','Between the grid lines','Where a load acts and where the peak falls','beam_example.csv application.csv inertia.csv'),
 ('checkpoints','Which two forces to check','Choose locations using the solved displacements','CHECKPOINTS.md strips.csv pairs.csv'),
 ('readings','An unchanged delivery','See how individual changes offset one another','public_issue.csv reissue.csv'),
 ('mixing','Where did the heat go?','Recover the missing loss from seven energy balances','RECEIPTS.md receipt_values.csv'))
assert set(charts.PLOTS)=={k for k,*_ in CONTENTS}


def rect(p,x,y,w,h):
    if not (0<=x<x+w<=p.W and 0<=y<y+h<=p.H):raise ValueError((x,y,w,h))
    return tuple(.72*i for i in (x,p.H-y-h,x+w,p.H-y))


def cover():
    # The edge is in its own coordinate system. Bars are signed x components,
    # not arrows depicting a transverse loading. The step trace is cumulative.
    values=[r for r in charts.rows('work_example') if r['load']=='orthogonal']
    values.sort(key=lambda r:int(r['index']))
    f=[float(r['delta_kip']) for r in values]
    s=[math.fsum(f[:i]) for i in range(len(f)+1)]
    assert len(f)==7 and abs(s[-1])<1.e-10 and abs(math.hypot(*f)-1)<1.e-10
    for i in range(1,5):
        d=[float(r[f'u{i}_ft']) for r in values]
        assert abs(math.sumprod(f,d))<1.e-10*max(math.hypot(*d),1.)
    bg='#0B2833'
    white='#FFF9E8'
    silver='#B1CED0'
    rule='#29505A'
    warm='#F29770'
    p=art.Plate(bg,h=900)
    p.rule(65,49,100,49,art.MINT,8)
    p.text(118,49,'PROOFLINE',22,'x',art.MINT)
    p.text(275,49,'/    ENGINEERING FIELD STUDY',20,'s',silver)
    p.text(1535,49,'ROMAN MIRONOV     /     PHYSICAL ENGINEERING’S LAST EXAM',18,'s',silver,'right')
    p.rule(65,102,1535,102,rule,1.3)
    p.text(61,171,'Did the check\nsurvive the\nlast edit?',85,'strong',white,space=1.09,maxw=699,v='top')
    p.text(65,666,'The total force is unchanged.\nWhich check finds the error?',29,'r',silver,space=1.34,maxw=662)
    p.text(805,171,'ONE EDIT ON A MODEL EDGE',20,'x',art.MINT)
    p.text(1535,171,'SYNTHETIC    /    FIG. H',17,'s',silver,'right')
    p.text(805,222,'Change in horizontal force at each node, kip',24,'s',white)
    left=811
    pitch=102
    centre=431
    a=max(abs(v) for v in f+s)
    scale=143/a
    for j in range(8):
        x=left+j*pitch
        p.rule(x,263,x,603,rule,1)
    p.rule(left,centre,left+7*pitch,centre,silver,1.25)
    for i,z in enumerate(f):
        x=left+(i+.5)*pitch
        label=f'{z:+.4f}'.replace('-','−')
        col=art.MINT if z>=0 else warm
        p.rect(x-17,min(centre,centre-scale*z),34,abs(z)*scale,col,z=4)
        p.text(x,640,str(i+1),17,'m',silver,'center')
        p.text(x,677,label,20.5,'s',col,'center')
    pts=[(left,centre)]
    for i,j in enumerate(s[1:]):
        x=left+(i+.5)*pitch
        pts.extend([(x,centre-scale*s[i]),(x,centre-scale*j),(x+pitch/2,centre-scale*j)])
    p.path(pts,bg,7,z=6)
    p.path(pts,white,2.4,z=7)
    p.dot(left+7*pitch,centre,6.6,white,bg,2,z=8)
    p.rule(810,735,853,735,white,2.4)
    p.text(867,735,'The running sum returns to zero.',22,'s',white)
    p.rule(65,802,1535,802,rule,1.3)
    p.text(65,851,'LOCAL MODELS     /     DEVELOPMENT GRADES AND CONTROLLED EXPERIMENTS',18.5,'s',silver)
    p.text(1470,851,'OPEN FIGURE INDEX',18.5,'b',art.MINT,'right')
    p.arrow(1495,851,1536,851,art.MINT,2.7)
    return p,[(rect(p,0,0,p.W,p.H),1)]


def menu(base,release):
    p=art.Plate(h=1016)
    links=[]
    p.header('·','Index','Twelve ways to examine a delivery',
             'Choose a figure. Its top edge links to the measurements and back to this index.')
    for j,(_,name,description,_) in enumerate(CONTENTS):
        x=65+756*(j//6)
        y=245+116*(j%6)
        p.text(x,y,chr(65+j),25,'m',art.TEAL)
        p.text(x+69,y,name,34,'strong',art.INK,maxw=579)
        p.text(x+69,y+43,description,22.7,'r',art.MUTE,maxw=622)
        p.arrow(x+672,y,x+702,y,art.TEAL,2.4)
        p.rule(x,y+78,x+702,y+78,art.GRID,1.3)
        links.append((rect(p,x,y-33,702,110),2+j))
    p.text(65,966,'The study covers 29 development tasks. Hidden performance is unknown.',19,'r',art.MUTE,maxw=632)
    p.text(889,966,'EARLIER STUDY',19.5,'b',art.TEAL,'right')
    links.append((rect(p,730,943,167,46),PROJECT+'tree/90b5c34eadcd404205d54917525e5e49f2fe98df/paper'))
    for x,w,label,url in [(971,140,'METHODS',base+'METHODS.md'),(1149,149,'RESULTS',base+'RESULTS.md'),
                           (1325,210,'AGENT SOURCE',PROJECT+'tree/'+release)]:
        p.text(x+w,966,label,19.5,'b',art.TEAL,'right')
        links.append((rect(p,x,943,w,46),url))
    return p,links


def links_for(p,sources,base):
    links=[(rect(p,1322,20,90,48),1)]
    p.text(1403,44,'INDEX',18,'b',art.TEAL,'right')
    p.rule(1419,33,1419,55,art.GRID,1.4)
    right=1310
    for name in reversed(sources.split()):
        path='tables/'+name if name.endswith('.csv') else name
        if not (charts.DATA/name).is_file() and (name.endswith('.csv') or not (HOME/name).is_file()):
            raise FileNotFoundError(path)
        obj=p.text(right,44,name,18.3,'s',art.TEAL,'right')
        length=obj.get_window_extent(p.fig.canvas.get_renderer()).width
        links.append((rect(p,right-length-7,20,length+14,48),base+path))
        right-=length+36
        p.rule(right+17,41,right+17,47,art.GRID,2.4)
    assert right>605,sources
    return links


def validate(p):
    p.fig.canvas.draw()
    renderer=p.fig.canvas.get_renderer()
    old=[]
    for obj,width in p.bounds:
        r=obj.get_window_extent(renderer)
        assert r.x0>=0 and r.y0>=0 and r.x1<=p.W and r.y1<=p.H,obj.get_text()
        assert not width or r.width<=width+1,(obj.get_text(),r.width,width)
        for previous,t in old:
            w=min(t.x1,r.x1)-max(t.x0,r.x0)
            h=min(t.y1,r.y1)-max(t.y0,r.y0)
            if w>4 and h>3.1:raise ValueError((obj.get_text(),previous,w,h))
        old.append((obj.get_text(),r))


def write(target,source,release,proof=None):
    if not __debug__:raise ValueError('run with assertions enabled')
    if not all(re.fullmatch('[a-f0-9]{40}',h) for h in (source,release)):raise ValueError('full Git pin required')
    base=PROJECT+'blob/'+source+'/revision/'
    pages=[]
    titles=[]
    raw=io.BytesIO()
    original=art.Plate.save
    with matplotlib.rc_context({'pdf.fonttype':42,'pdf.use14corefonts':False}),PdfPages(raw) as pdf:
        def add(pair,title):
            p,links=pair
            validate(p)
            pages.append(links)
            titles.append(title)
            if proof and len(pages)<=2:
                proof.mkdir(parents=True,exist_ok=True)
                p.fig.savefig(proof/('book'+str(len(pages))+'.png'),dpi=68,facecolor=p.cb)
            pdf.savefig(p.fig,facecolor=p.cb,dpi=155)
            art.plt.close(p.fig)
        def save(p,key,*args,**kwargs):
            k,name,_,files=CONTENTS[len(pages)-2]
            if key!=k:raise ValueError((key,k))
            add((p,links_for(p,files,base)),name)
        add(cover(),'Proofline')
        add(menu(base,release),'Figure index')
        art.Plate.save=save
        try:
            for k,*_ in CONTENTS:charts.PLOTS[k]()
        finally:art.Plate.save=original
    src=PdfReader(raw)
    assert len(src.pages)==len(titles)==len(pages)==len(CONTENTS)+2
    writer=PdfWriter()
    writer.append(src,import_outline=False)
    writer.add_metadata({'/Title':'Proofline | Did the check survive the last edit?',
                         '/Author':'Roman Mironov','/Subject':'Local experiments with engineering agents'})
    for num,links in enumerate(pages):
        writer.add_outline_item(title=titles[num],page_number=num,fit=Fit.fit())
        for box,goal in links:
            if isinstance(goal,int):
                assert goal<len(pages)
                link=Link(rect=box,target_page_index=goal,fit=Fit.fit())
            else:
                assert goal.startswith(PROJECT)
                link=Link(rect=box,url=goal)
            writer.add_annotation(page_number=num,annotation=link)
    out=io.BytesIO()
    writer.write(out)
    check=PdfReader(out,strict=True)
    assert len(check.pages)==len(check.outline)==len(pages)
    for page,expected in zip(check.pages,pages):
        assert len(page['/Annots'])==len(expected)
        for ann,(_,goal) in zip(page['/Annots'],expected):
            link=ann.get_object()
            assert link['/Subtype']=='/Link'
            if isinstance(goal,int):
                assert link['/Dest'][0]==check.pages[goal].indirect_reference
            else:
                assert str(link['/A']['/URI'])==goal
    target.write_bytes(out.getvalue())
    print(target.name,len(pages),'pages',sum(map(len,pages)),'links',len(out.getvalue()),'bytes')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('release')
    parser.add_argument('--proof',type=Path)
    parser.add_argument('--out',type=Path,default=HOME/'Proofline-Figures.pdf')
    args=parser.parse_args()
    write(args.out,args.source,args.release,args.proof)
