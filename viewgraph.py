"""View-level change propagation from sheet plots and exported review records."""
from collections import defaultdict,deque
from datetime import date,datetime
from types import SimpleNamespace
import re,io,csv,math
from defusedxml.ElementTree import fromstring
from recordset import plain,numeric,number,lookup
import pageviews,plot_tokens


def rows(rec,pat):
    return list(csv.DictReader([s for s in rec.text(pat).strip().splitlines() if s.strip()]))


def measure(sheet,rec,record):
    """Recover view keys from paired title and scale anchors. Match annotations geometrically."""
    from pypdf import PdfReader
    from pypdf.generic import NullObject
    pdf=PdfReader(io.BytesIO(rec.raw(record)))
    if len(pdf.pages)!=1:raise ValueError('expect single-sheet plots')
    page=pdf.pages[0]
    points=[]
    rectangles=[]
    def visit(s,cm,tm,font,size):
        if s.strip():
            token=plot_tokens.transform(plain(s),cm,tm,size)
            if token:points.append(token)
    def drawing(op,args,cm,tm):
        if op==b're':
            frame=pageviews.outline(cm,args)
            if frame:rectangles.append(frame)
    page.extract_text(visitor_text=visit,visitor_operand_before=drawing)
    blocks=plot_tokens.read(points,rectangles)
    frames={k:v.frame for k,v in blocks.items()}
    marks=[]
    for ann in page.annotations or []:
        q=ann.get_object()
        code=str(q.get('/NM',''))
        if not re.fullmatch(r'MK-[\w-]+',code):continue
        bounds,area=pageviews.extent(q,float(page.get('/UserUnit',1)))
        view=pageviews.owner(frames,bounds.coords[:2],bounds.coords[2:])
        kind=pageviews.kind(q.get('/C',[]))
        stamp=q.get('/CreationDate')
        day=str(stamp)[2:10] if not isinstance(stamp,NullObject) and stamp else ''
        marks.append(SimpleNamespace(code=code,sheet=sheet.no,view=view,kind=kind,day=day,
                   owner=plain(q.get('/T','')),note=plain(q.get('/Contents','')),area=area))
    text=rec.text(record)
    title=plain(text.split('PRODUCTION DATA')[-1].split('STATUS:')[0])
    sheet.history=re.findall(r'(?m)^([A-Z]|\d+)[ \t]+(.+?) ([A-Z]{3} \d{4})[ \r]*$',text.split('OWNER')[0])
    sheet.blocks=blocks
    sheet.des=lookup(r'DESIGNED BY: (\w+)',title)
    sheet.drw=lookup(r'DRAWN BY: (\w+)',title)
    sheet.chk=lookup(r'CHECKED BY: (\w+)',title)
    sheet.seal=lookup(r'PROFESSIONAL - (\w+)',title)
    if sheet.no not in title:raise ValueError('sheet title mismatch')
    return marks


def sweep(edges,start):
    """Directed reverse reachability, including loops within a sheet. Preserve distinct view IDs."""
    queue=deque([start])
    seen={start}
    while queue:
        nxt=queue.popleft()
        for v in edges.get(nxt,[]):
            if v not in seen:
                seen.add(v)
                queue.append(v)
    return seen


def discipline(no):
    return {'S':'STRUCTURAL','A':'ARCHITECTURAL','C':'CIVIL','M':'MECHANICAL','E':'ELECTRICAL',
            'T':'TELECOMMUNICATIONS','P':'PLUMBING','L':'LANDSCAPE'}.get(no[0])


def validate(c,sheet,obj,roster):
    grounds=[]
    reviewer=roster.get(c.author)
    if obj is None:grounds.append('No matching annotation on the current issue. Reject retired and untraceable marks.')
    if reviewer is None:grounds.append('No matching author in the issued roster.')
    elif not reviewer['REGISTRATION_NO'] or not reviewer['REGISTRATION_FIELD']:
        grounds.append('No registered design field on the roster. Refer the observation to the discipline lead.')
    elif sheet and discipline(sheet.no) and reviewer['REGISTRATION_FIELD']!=discipline(sheet.no):
        grounds.append(f'Roster field {reviewer["REGISTRATION_FIELD"]} does not cover {discipline(sheet.no)} work here.')
    if obj is not None:
        if c.author!=obj.owner:grounds.append('Annotation author differs from review record.')
        if not re.fullmatch(r'\d{8}',obj.day):grounds.append('The PDF markup lacks a timestamp. The export date cannot authenticate it.')
        elif obj.day!=c.data['submitted'].replace('-',''):grounds.append('Submission and PDF dates disagree.')
    if any(not c.data.get(k) for k in ('review_concern','basis_for_concern','significance','probable_action')):
        grounds.append('Missing a required part of the review comment.')
    return ' '.join(grounds)


def discretionary(comment):
    """A minor colour code alone cannot convert a direction into an option."""
    basis=comment.data.get('basis_for_concern','')
    return bool(not comment.reason and comment.kind=='CLARIFICATION'
                and comment.significance in ('LOW','MEDIUM')
                and re.search(r'\b(?:professional opinion|preference|best practice|acceptable|consider)\b',basis,re.I)
                and not re.search(r'\b(?:must|shall|mandatory|violation|noncompliance)\b',basis,re.I))


def added_type(action):
    if not re.search(r'(?:additional|new) .{0,55}sheet',action,re.I):return
    action=re.split(r'\bsheet\b',action,flags=re.I)[0]
    if re.search(r'elevation',action,re.I):return 2
    if re.search(r'large.scale|enlarged plan',action,re.I):return 4
    if re.search(r'detail',action,re.I):return 5
    raise ValueError('sheet type unclear')


def revision(rec,source,roster):
    pack=source['PACKAGE']
    package=SimpleNamespace(name=pack,src=source,sheets={},comments=[],annotations={},edges=defaultdict(set))
    for row in rows(rec,'sheet_index_export_'+pack+r'\.csv'):
        tag=row['SHEET_NUMBER']
        sh=SimpleNamespace(no=tag,title=row['SHEET_NAME'],prefix=row['DISCIPLINE_DESIGNATOR'],
             type=int(row['SHEET_TYPE_DESIGNATOR']),rev=row['CURRENT_REVISION'],size=float(row['PLOT_PDF_MB']),
             dwg=row['NAVFAC_DWG_NO'],added=False)
        files=[f for f in rec.matches(pack+'_'+tag+r'\.pdf$') if '_current' in f.path.lower()]
        if len(files)!=1:raise ValueError('ambiguous current plot '+tag)
        for ann in measure(sh,rec,files[0]):
            if ann.code in package.annotations:raise ValueError('duplicate current markup')
            package.annotations[ann.code]=ann
        package.sheets[tag]=sh
    package.index=next(s.no for s in package.sheets.values() if 'DRAWING INDEX' in s.title)
    for sh in package.sheets.values():
        for key,block in sh.blocks.items():
            for dest,view,kind in block.refs:
                target=package.sheets[dest]
                if view not in target.blocks:raise ValueError('missing referenced view')
                if target.type!={'SECT':3,'DETA':5,'ELEV':2,'ENLA':4,'PLAN':1}[kind]:
                    raise ValueError('sheet type conflict')
                package.edges[dest,view].add((sh.no,key))
    previous=rows(rec,'review_checklist_'+pack)
    records=fromstring(rec.raw('markup_log_'+pack))
    if records.get('solicitation')!=source['SOLICITATION_NO']:raise ValueError('stale markup export')
    for el in sorted(records,key=lambda e:e.get('id')):
        parts={e.tag:plain(e.text or '') for e in el}
        c=SimpleNamespace(name=el.get('id'),author=parts['author'],data=parts,significance=parts['significance'])
        c.markup=el.get('markup_ref')
        mark=package.annotations.get(c.markup)
        sh=package.sheets[mark.sheet] if mark else None
        from review_history import resolve
        c.prior=resolve(c.name,previous)
        c.tombstone=bool(c.prior and c.prior.held)
        c.reason=validate(c,sh,mark,roster)
        if c.tombstone:c.reason=' '.join([c.prior.basis(),c.reason]).strip()
        c.sheet=mark.sheet if mark else ''
        c.view=mark.view if mark else ''
        c.note=mark.note if mark else ''
        c.area=mark.area if mark else 0
        c.kind=mark.kind if mark else 'NONE'
        c.impacted={s for s,v in sweep(package.edges,(c.sheet,c.view)) if s!=c.sheet} if mark else set()
        c.add=added_type(parts['probable_action']) if not c.reason else None
        c.optional=discretionary(c)
        package.comments.append(c)
    return package


def project(rec):
    roster={r['NAME']:r for r in rows(rec,'reviewer_roster')}
    return [revision(rec,r,roster) for r in rows(rec,'^solicitation_schedule')]
