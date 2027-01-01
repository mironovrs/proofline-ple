"""Editable review memoranda. Source identifiers and computations survive export."""
import io
import re
from dataclasses import dataclass,field
from pathlib import PurePosixPath
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt,Inches,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align

from recordset import bounded_package,plain,word
import wordguard


@dataclass
class Memo:
    title:str
    subject:str=''
    meta:list=field(default_factory=list)
    sections:list=field(default_factory=list)
    sources:dict=field(default_factory=dict)
    anchors:list=field(default_factory=list)
    dates:dict=field(default_factory=dict)
    decision:str=''
    purpose:str=''
    authority:str=''
    review_questions:list=field(default_factory=list)
    fixed_review:bool=False
    uses_numbered_form:bool=False

    def add(self,heading,*blocks):
        if not plain(heading) or not blocks:
            raise ValueError('empty section')
        self.sections.append((heading,[b for b in blocks if b]))

    def cite(self,name):
        if name not in self.sources:
            used=set(self.sources.values())
            n=1
            while 'R'+str(n) in used:n+=1
            self.sources[name]='R'+str(n)
        return '['+self.sources[name]+']'


@dataclass
class Grid:
    columns:list
    rows:list
    widths:tuple=()
    numeric:tuple=()


def clean(text):
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]','',str(text)).strip()


def paint(cell,color):
    prop=cell._tc.get_or_add_tcPr()
    e=OxmlElement('w:shd')
    e.set(qn('w:fill'),color)
    prop.append(e)


def style_run(r,size,bold=False,color='203044'):
    r.font.name='Calibri'
    r.font.size=Pt(size)
    r.bold=bold
    r.font.color.rgb=RGBColor.from_string(color)
    return r


def settings_block(txt):
    rows=clean(txt).splitlines()
    return 3<=len(rows)<=24 and all(re.fullmatch(r'[A-Za-z]\w*\s+[-+.\w]+;',q) for q in rows)


def line(d,txt,size=11,bold=False,color='203044',gap=5,keep=False,before=0):
    p=d.add_paragraph()
    fmt=p.paragraph_format
    fmt.space_before,fmt.space_after=Pt(before),Pt(gap)
    fmt.line_spacing=1.09
    fmt.keep_with_next=keep
    fmt.widow_control=True
    run=p.add_run(clean(txt))
    style_run(run,size,bold,color)
    if settings_block(txt):
        fmt.keep_together=True
        fmt.left_indent=Pt(12)
        run.font.name='Consolas'
        run.font.size=Pt(9.5)
    return p


def grid(d,g):
    count=len(g.columns)
    if not 1<=count<=10 or any(len(row)!=count for row in g.rows):raise ValueError('ragged table')
    t=d.add_table(rows=0,cols=count)
    s=d.sections[-1]
    widths=g.widths or [1]*count
    if len(widths)!=count or min(widths)<=0:raise ValueError('column widths')
    w=(s.page_width or Inches(8.5))-(s.left_margin or Inches(1))-(s.right_margin or Inches(1))
    cw=[int(w*x/sum(widths)) for x in widths]
    t.autofit=False
    for col,w in zip(t.columns,cw):col.width=w
    for i,vals in enumerate([g.columns]+list(g.rows)):
        row=t.add_row()
        trpr=row._tr.get_or_add_trPr()
        trpr.append(OxmlElement('w:cantSplit'))
        if not i:trpr.append(OxmlElement('w:tblHeader'))
        for j,(cell,v) in enumerate(zip(row.cells,vals)):
            cell.width=cw[j]
            paint(cell,'183F5A' if not i else 'EAF3F5' if i%2 else 'F5F8FA')
            p=cell.paragraphs[0]
            p.paragraph_format.keep_with_next=i==0
            p.paragraph_format.space_before=p.paragraph_format.space_after=Pt(3)
            if j in g.numeric:p.alignment=Align.RIGHT
            style_run(p.add_run(clean(v)),9.5,not i,'FFFFFF' if not i else '142B42')
    line(d,'',3,gap=2)
    return t, d.paragraphs[-1]


def cells_objects(d):
    yield from d.paragraphs
    seen=set()
    for t in d.tables:
        for i,row in enumerate(t.rows):
            for j,cell in enumerate(row.cells):
                if cell._tc in seen:continue
                seen.add(cell._tc)
                yield from cell.paragraphs


def form_index(raw):
    d=Document(bounded_package(raw))
    pars=list(cells_objects(d))
    return [(i,plain(p.text),p.style.name if p.style else '') for i,p in enumerate(pars)]


def fill_form(raw,updates):
    """Update only fields selected from the source form, preserving paragraph properties."""
    d=Document(bounded_package(raw))
    pars=list(cells_objects(d))
    changed=set()
    for k,v in updates.items():
        if not str(k).isdigit() or int(k)>=len(pars) or not isinstance(v,str) or not v.strip():continue
        p=pars[int(k)]
        old=plain(p.text)
        if old and not re.search(r'\[|<|_{2,}|\.{4,}|«|placeholder|insert|^[-–—]+$|^TBD$|^(?:To|From|Date|Subject|Cc):$',old,re.I):
            continue
        if p.style and p.style.name.startswith('Heading'):continue
        prefix=old.split(':',1)[0]+': ' if ':' in old and old.index(':')<28 else ''
        p.clear()
        if prefix:style_run(p.add_run(prefix),10,True,'183F5A')
        style_run(p.add_run(clean(v)),10)
        changed.add(int(k))
    return d,changed


def source_lines(m):
    return [f'[{tag}]   {name}'+('    /    '+m.dates[name] if m.dates.get(name) else '')
            for name,tag in m.sources.items()]


def numbered(raw):
    """Recognize the purpose / documents / basis / findings / conclusion house layout."""
    ps=form_index(raw)
    labels=('purpose','documents reviewed','basis','findings','conclusion')
    marks=[]
    for label in labels:
        ix=next((i for i,t,_ in ps if re.match(r'^\d+[.)]\s*'+label+r'\b',t,re.I)),None)
        if ix is None:return
        marks.append(ix)
    return marks if sorted(marks)==marks else None


def report_form(m,template,marks):
    """Keep the original headings, line order, letterhead and signature boundary."""
    d=Document(bounded_package(template))
    ps=list(cells_objects(d))
    if marks[-1]+1>=len(d.paragraphs):raise ValueError('unexpected house layout')
    header={k.lower():v for k,v in m.meta if v}
    header['subject']=m.subject or m.title
    for p in ps[:marks[0]]:
        label=plain(p.text).strip(': ').lower()
        if label in header:
            p.clear()
            style_run(p.add_run(label.title()+'    '),10,True,'294B67')
            style_run(p.add_run(clean(header[label])),10)
            if label=='to' and header.get('cc'):
                style_run(p.add_run('    Cc    '),10,True,'294B67')
                style_run(p.add_run(clean(header['cc'])),10)
    p=ps[marks[-1]]
    for i in range(marks[-1]+1,min(len(d.paragraphs),marks[-1]+4)):
        if re.search('^(name|title|signed|date)$',plain(ps[i].text),re.I):break
        if not plain(ps[i].text) and i>=marks[-1]+3:break
        p=ps[i]
    last=ps.index(p)+1
    def replace_ph(slot,blocks):
        p=ps[marks[slot]]
        p.paragraph_format.keep_with_next=True
        end=marks[slot+1] if slot<4 else last
        for old in ps[marks[slot]+1:end]:
            parent=old._p.getparent()
            parent.remove(old._p)
        cursor=p._p
        for text,size,bold in blocks:
            if not text:continue
            if isinstance(text,Grid):
                tab,q=grid(d,text)
                cursor.addnext(tab._tbl)
                cursor=tab._tbl
            else:
                q=line(d,text,size,bold,'185461' if bold else '203044',gap=4,before=1,keep=bold and slot<4)
            cursor.addnext(q._p)
            cursor=q._p
    purpose=m.purpose or m.subject
    replace_ph(0,[(m.title,11,True),(purpose if purpose!=m.title else '',10.5,False)])
    replace_ph(1,[(v,9.5,False) for v in source_lines(m)])
    authority=m.authority or next((p for h,a in m.sections if h!='Determination'
                                   for p in a if type(p)==str),m.title)
    replace_ph(2,[(authority,10.5,False)])
    findings=[]
    for h,blocks in m.sections:
        if not blocks:continue
        parts=[b for b in blocks if isinstance(b,Grid) or (b!=authority and b!=m.decision)]
        if not parts:continue
        findings.append((h,10.5,True))
        findings.extend((b,10.5,False) for b in parts)
    if not findings:findings=[('See the attached calculations and record checks.',10,False)]
    replace_ph(3,findings)
    replace_ph(4,[(m.decision or 'For review. See the technical findings above.',10.5,True)])
    sender=header.get('from','').split(',',1)
    signed={'name':sender[0],'title':sender[1].strip() if len(sender)>1 else '','date':header.get('date','')}
    for p in ps[last:]:
        value=signed.get(plain(p.text).lower())
        if value:
            p.clear()
            style_run(p.add_run(clean(value)),10)
    return d


def render(m,template=None,updates=None):
    marks=numbered(template) if template else None
    m.uses_numbered_form=bool(marks)
    if marks:
        d=report_form(m,template,marks)
    elif template:
        d,changed=fill_form(template,updates or {})
        if changed:
            line(d,m.title,16,True,'163C5B',keep=True,before=10)
        else:
            raise ValueError('form was not populated')
    else:
        d=Document()
        s=d.sections[0]
        s.left_margin=s.right_margin=Inches(.85)
        s.top_margin=Inches(.85)
        s.bottom_margin=Inches(.73)
        s.header_distance=Inches(.39)
        s.footer_distance=Inches(.34)
        hdr=s.header.paragraphs[0]
        title=next((v for k,v in m.meta if k.lower()=='organization'),'ENGINEERING')
        style_run(hdr.add_run(title+'  /  TECHNICAL REVIEW'),9,True,'00796D')
        f=s.footer.paragraphs[0]
        f.alignment=Align.RIGHT
        style_run(f.add_run('Review copy     /     '),9,False,'516678')
        fld=OxmlElement('w:fldSimple')
        fld.set(qn('w:instr'),'PAGE')
        f._p.append(fld)
        line(d,m.title,20,True,'163C5B',gap=5,keep=True)
    d.core_properties.author='Engineering review'
    d.core_properties.last_modified_by='Engineering review'
    d.core_properties.title=clean(m.title)
    if m.subject and not marks:line(d,m.subject,11,True,'00796D',gap=7,keep=True)
    for k,v in ([] if marks else m.meta):
        p=line(d,k+'   /',10,True,'536C7D',gap=2,keep=True)
        style_run(p.add_run('    '+clean(v)),10)
    for heading,parts in ([] if marks else m.sections):
        if not parts:continue
        line(d,heading,13,True,'005E60',gap=4,before=9,keep=True)
        for block in parts:
            if isinstance(block,Grid):grid(d,block)
            elif settings_block(block):line(d,block)
            else:
                for p in re.split(r'\n+',clean(block)):
                    if p.strip():line(d,p)
    if m.sources and not marks:
        line(d,'Records used',12,True,'005E60',gap=4,before=8,keep=True)
        for text in source_lines(m):line(d,text,9,False,'35556B',gap=2)
    stream=io.BytesIO()
    d.save(stream)
    data=stream.getvalue()
    verify(data,m)
    return data


def verify(data,m):
    content=plain(word(data))
    actual=Document(bounded_package(data))
    wanted=wordguard.ordered(m,Grid,source_lines(m),m.uses_numbered_form,settings_block)
    wordguard.require(wanted,wordguard.scan(actual.iter_inner_content()),m.sources.values())
    # Templates retain their own headings. Check actual paragraphs even where a
    # calculation doubles as the basis or a decision moved to the conclusion.
    required=[m.title]+list(m.anchors)+list(m.sources)
    for k in required:
        if plain(clean(k)) not in content:raise ValueError('readback missing evidence')
    for heading,parts in m.sections:
        for block in parts:
            if isinstance(block,Grid):
                for row in block.rows:
                    if plain(' | '.join(map(clean,row))) not in content:raise ValueError('table row mismatch')
            elif plain(clean(block)) not in content:raise ValueError('lost finding')
    return len(content)


def destination(text,workdir):
    valid=[]
    for p in re.findall(r'(?<![\w./-])((?:/filesystem/|/app/files/)?(?:[\w.-]+/)*[\w.-]+\.docx)\b',text,re.I):
        parts=PurePosixPath(p).parts
        if '..' in parts or re.search('template|blank|example',parts[-1],re.I):continue
        if p not in valid:valid.append(p)
    if not valid:
        if 'output/' in text and re.search(r'\bword\b',text,re.I):
            return str(PurePosixPath(workdir)/'output'/'Technical_review.docx')
        return
    last=valid[-1]
    if last.startswith('/'):return last
    return str(PurePosixPath(workdir)/last)
