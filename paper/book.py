"""Compose the 19 vector figures and link their sources. Run from the repository root."""
from __future__ import annotations

import io
from contextlib import contextmanager
from pathlib import Path
import matplotlib
import plates as art
from matplotlib.backends.backend_pdf import PdfPages
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import Fit

HOME = Path(__file__).resolve().parent
PROJECT = 'https://github.com/mironovrs/proofline-ple/'
RELEASE = '97a8b48b834a41d20297e945f8a525e678eaaca3'
BASE = PROJECT + 'blob/paper/paper/'
TABLE = BASE + 'tables/'
CONTENTS = (
    ('architecture', 'What gets checked', 'From the brief to the saved file', 'delivery.csv'),
    ('cables', 'One schedule, two scores', 'Record coverage and thermal headroom', 'registry.csv reserve.csv'),
    ('cost', 'Search effort', 'Score, time and reported tokens', 'curve.csv budget.csv'),
    ('failures', 'Readable, yet incomplete', 'Two procedures and two actors', 'runs.csv'),
    ('judges', 'When preferences flip', 'Grades on unchanged work', 'repeat.csv runs.csv'),
    ('revisions', 'The wrong revision', 'Detecting a change in the source', 'revisions.csv revisions.json'),
    ('geometry', 'Shared errors', 'What an independent mesh reveals', 'geometry.json'),
    ('delay', 'The value of waiting', 'A counterexample in scheduling', 'tiny.json neighborhood.csv'),
    ('search', 'Equal search budgets', 'Paired trials on a single project', 'search.csv reference.csv'),
    ('protection', 'Uncertain coefficients', 'Cost at seven levels of protection', 'threshold.csv ties.csv'),
    ('installation', 'One layout in 1,260', 'Thermal checks for a fixed order', 'installation.csv layouts.csv'),
    ('interfaces', 'What a filename changes', 'Routing and label recovery', 'selector.csv /'),
    ('placement', 'The grounding constraint', 'Protecting against every placement', 'placements.csv rearrangement.json'),
    ('effort', 'A perfect score, revisited', 'Seed sensitivity at the same search limit', 'effort.csv effort_seeds.csv'),
    ('stability', 'Grading the same files twice', 'Matched documents across versions', 'stability.csv intermediate.csv release.csv'),
    ('information', 'The value of a vacancy', 'Which labels must match?', 'information.csv'),
    ('mesh', 'A stable reaction and a local peak', 'Three support models under refinement', 'mesh.csv'),
    ('differences', 'When the averages agree', 'A second judge on the same release', 'release.csv'),
    ('coordinates', 'Reading a drawing', 'When checking the text misses the error', 'anchors.csv route_length.csv'),
)
assert [c[0] for c in CONTENTS] == list(art.PLOTS)[1:]
SECTION = [('THE DELIVERY', (1,6,7,12)), ('CABLE DESIGN', (2,11,13,16)),
           ('SEARCH EFFORT', (3,8,9,14)), ('UNCERTAINTY', (4,5,10,15))]
assert sorted(v for _,ids in SECTION for v in ids)==list(range(1,17))
SCALE = 72 / 100


def rect(p, x, y, w, h):
    assert 0 <= x < x+w <= p.W and 0 <= y < y+h <= p.H
    return tuple(i*SCALE for i in (x, p.H-y-h, x+w, p.H-y))


def menu(enabled):
    p = art.Plate()
    links = []
    p.rule(64, 43, 99, 43, art.TEAL, 8)
    p.text(113,44,'PROOFLINE',20,'x',art.TEAL)
    p.text(254,44,'/    FIGURE INDEX',19,'s',art.MUTE)
    p.text(1535,44,'PLE    /    DEVELOPMENT STUDY',18,'s',art.MUTE,'right')
    p.text(62,107,'Did the check survive the last edit?',51,'strong')
    p.text(65,164,'Select a figure below. On each page, the filenames open the source tables. Choose INDEX to return.',25,'r',art.MUTE)
    p.rule(64,196,1536,196,art.INK,1.8)
    for col,(name,indices) in enumerate(SECTION):
        x = 64 + col*377
        p.text(x,241,name,20,'x',art.TEAL)
        p.rule(x,268,x+341,268,art.INK,1.6)
        for row,num in enumerate(indices):
            n = num-1
            key, label, subtitle, _ = CONTENTS[n]
            y = 300+115*row
            color = art.INK if key in enabled else art.SLATE
            p.text(x,y,f'{n+1:02}',20,'m',art.TEAL)
            p.text(x,y+33,label,24.5,'b',color,maxw=341)
            p.text(x,y+66,subtitle,19.5,'r',art.MUTE,maxw=341)
            p.rule(x,y+90,x+341,y+90)
            if key in enabled:
                links.append((rect(p,x,y-24,341,113),enabled.index(key)+2))
    assert len(CONTENTS)==19
    for j,(key,label,subtitle,_) in enumerate(CONTENTS[16:]):
        x=64+502*j
        p.rect(x,745,468,71,art.blend(art.PAPER,art.TEAL,.07))
        p.text(x+14,770,str(17+j),20,'m',art.TEAL)
        p.text(x+54,769,label,22.5,'b',art.INK,maxw=358)
        p.text(x+54,796,subtitle,19.5,'r',art.MUTE,maxw=358)
        p.arrow(x+412,779,x+447,779,art.TEAL)
        if key in enabled:
            links.append((rect(p,x,745,468,71),enabled.index(key)+2))
    p.rule(64,827,1536,827,art.GRID,1.4)
    p.text(64,860,'Local development grades and separate synthetic tests. No hidden results.',19.5,'r',art.MUTE)
    for left,w,label,url in [(935,142,'METHODS',BASE+'METHODS.md'), (1110,184,'RESULT TABLES',BASE+'RESULTS.md'),
            (1324,211,'SUBMITTED SOURCE',PROJECT+'tree/'+RELEASE)]:
        p.text(left+w,860,label,18.3,'b',art.TEAL,'right')
        links.append((rect(p,left,837,w,46),url))
    p.fig.canvas.draw()
    ren = p.fig.canvas.get_renderer()
    for txt, limit in p.bounds:
        if limit:
            assert txt.get_window_extent(ren).width<=limit+1, txt.get_text()
    return p, links


def sources(p, entry):
    # Lay the links out using the same font metrics as the panels.
    links = [(rect(p,1310,21,102,46),1)]
    p.text(1403,44,'INDEX',18,'b',art.TEAL,'right')
    p.rule(1419,33,1419,55,art.GRID,1.4)
    right = 1350-36
    for filename in reversed(entry[3].split()):
        if filename == '/':
            label='all tables'
            dest=PROJECT+'tree/paper/paper/tables'
        else:
            assert (HOME/'tables'/filename).is_file()
            label=filename
            dest=TABLE+filename
        obj=p.text(right,44,label,18.4,'s',art.TEAL,'right')
        length=obj.get_window_extent(p.fig.canvas.get_renderer()).width
        links.append((rect(p,right-length-7,21,length+14,46),dest))
        right-=length+42
        p.rule(right+20,41,right+20,47,art.GRID,2.4)
    assert right>635,entry
    return links


@contextmanager
def collector(save):
    old=art.Plate.save
    art.Plate.save=save
    try:
        yield
    finally:
        art.Plate.save=old


def write(target, selected=None):
    target=Path(target)
    names=[entry[0] for entry in CONTENTS if selected is None or entry[0] in selected]
    if selected is not None:
        assert set(names)==set(selected) and len(names)>0
        assert target.resolve().parent!=HOME
    raw=io.BytesIO()
    pages=[]
    titles=[]
    with matplotlib.rc_context({'pdf.fonttype':42, 'pdf.use14corefonts':False}), PdfPages(raw) as pdf:
        def save(p, name, quality=None):
            if name=='cover':
                links=[(rect(p,0,0,p.W,p.H),1)]
                title='Proofline'
            elif name=='index':
                links=menu_links
                title='Figure index'
            else:
                number=list(art.PLOTS).index(name)
                entry=CONTENTS[number-1]
                title=f'{number:02}   {entry[1]}'
                links=sources(p,entry)
            pages.append(links)
            titles.append(title)
            pdf.savefig(p.fig,facecolor=p.cb,dpi=155)
            art.plt.close(p.fig)
        with collector(save):
            art.PLOTS['cover']()
            index,menu_links=menu(names)
            index.save('index')
            for name in names:
                art.PLOTS[name]()
    document=PdfReader(raw)
    assert len(document.pages)==len(titles)==len(pages)==len(names)+2
    writer=PdfWriter()
    writer.append(document,import_outline=False)
    writer.add_metadata({'/Title':'Proofline | Did the check survive the last edit?',
                         '/Author':'Roman Mironov','/Subject':'Figures and linked tables for the PLE development study'})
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
        for ann,(_,target_link) in zip(page['/Annots'],expected):
            link=ann.get_object()
            assert link['/Subtype']=='/Link'
            if isinstance(target_link,int):
                assert link['/Dest'][0]==check.pages[target_link].indirect_reference
            else:
                assert str(link['/A']['/URI'])==target_link
    target.write_bytes(out.getvalue())
    print(target.name,len(pages),'pages',sum(map(len,pages)),'links',len(out.getvalue()),'bytes')


if __name__ == '__main__':
    write(HOME/'Proofline-Figures.pdf')
