"""Independent checks for the roof schedule, source editions and loading tables."""
import math
import re
from column_pair import read
from document_status import current_revisions
from recordset import plain


def released(records,index,selector):
    """Match the revision in the file suffix, including a one-candidate list."""
    choices=[]
    for f in records.matches(selector):
        rev=index.get(f.name.split('_')[0])
        if rev and re.search(r'(?i)[_-]rev[_. -]?'+re.escape(rev)+r'\.[^.]+$',f.name):choices.append(f)
    if len(choices)!=1:raise ValueError('no unique active edition of '+selector)
    return choices[0]


def check_heading(text,code,index):
    revs=re.findall(r'(?<![\w-])'+re.escape(code)+r'\s+Rev(?:ision)?\.?\s+([\w.-]+)(?=\s|$)',text[:500],re.I)
    if set(revs)!={index[code]}:raise ValueError('revision missing or different on cover')


def join(records,p,index):
    p.issue_map=index
    model=p.mdl.split('_')[0]
    keys={p.eor,p.lat,p.study,model,p.pricelist}
    if not keys<=set(index):raise ValueError('unconfirmed drawing or assessment report')
    p.issued=[(code,v) for code,v in index.items() if code in keys]
    for code,text in ((p.study,records.text('^SNOW-')),(p.lat,p.report),(p.eor,p.criteria)):
        check_heading(text,code,index)
    p.record_model=model
    p.joist_title=records.book('^Joist_and_')['Joists'][0][0].split(':')[-1].strip()
    p.stock_title=records.book('^Deck_Stock')['Availability'][0][0].strip()
    notes={str(k):plain(v) for k,v in records.book('^Cost_Plan')['Notes'] if str(k).isdigit()}
    for key,terms in [('2',('net','opening')),('3',('panel','support','cover width','spacing')),
                      ('4',('sidelap','line count')),('5',('zone','pattern','rectangle','gage'))]:
        if not all(k in notes.get(key,'').lower() for k in terms):raise ValueError('review estimating conventions')
    owner=plain(records.text('^OBD-.*docx'))
    frame=re.search(r'(?:^|\s)3\.4\s+(.*?)(?= 5 [A-Za-z])',owner)
    if not frame or not (re.search(rf'\b{p.dx:g} ft-0 in',frame[1]) and re.search(
            rf'\b{p.dy:g} ft-0 in',frame[1])):raise ValueError('roof framing basis differs from schedule')
    if not re.search(rf'\b5 .+?\b{p.delivery:g} weeks of release',owner):raise ValueError('release period')
    p.reg_header=tuple(records.book('^constraint_register_TEMPLATE')['Register'][0])


def standards(records,p):
    """Read both unit columns of the applicable live load row and the cited supplement."""
    ufc=records.one(r'^UFC_3-301-01')
    code=ufc.name.split('_Structural')[0].replace('_',' ')
    basis=plain(p.criteria)
    if not all(term in basis for term in (code,'Table E-1 item 51','ordinary flat roof','not occupiable')):
        raise ValueError('unconfirmed load category or standard')
    page,customary,metric=read(records.raw(ufc),'Ordinary flat','psf','kPa','51. Roofs','not occupiable')
    if not math.isclose(float(customary),p.live,abs_tol=1e-8,rel_tol=0):
        raise ValueError('load table and criteria disagree')
    spec=plain(records.text(ufc))
    if not re.search(r'3-4\.1 Section 7\.4 .{0,360}snow buildup.{0,80}obstructions',spec,re.I):
        raise ValueError('review snow supplement')
    if not re.search(r'per '+re.escape(code)+r' paragraph 3-4\.1',basis,re.I):
        raise ValueError('unconfirmed supplemental load basis')
    p.standard=code
    p.live_reading=(page,customary,metric)
    import xml.etree.ElementTree as ET
    source=records.raw(r'^29_CFR_1926')
    if b'<!ENTITY' in source:raise ValueError('unsupported regulation record')
    doc=ET.fromstring(source)
    parts=[v for v in doc.iter() if v.get('N')=='1926.754' and v.get('TYPE')=='SECTION']
    if len(parts)!=1:raise ValueError('ambiguous steel erection provision')
    text=plain(' '.join(parts[0].itertext()))
    scope=re.search(r'\(3\)\s+Covering roof and floor openings(.{0,900})',text,re.I)
    if not scope or not all(word in scope[1].lower() for word in ('twice','secured','marked')):
        raise ValueError('missing cover requirements')


def trace(p):
    edition=', '.join(f'{k} Rev {v}' for k,v in p.issued)
    page,customary,metric=p.live_reading
    return (f'{p.transmittal} §1 confirms {edition}. Its geometry and revision notes in §3 control site layout '
            'and the choice of design criteria. '
            f'The owner framing in §3.4 agrees with {p.joist_title}. The delivery window comes from §5. '
            f'{p.standard} Table E-1, item 51 (PDF page {page}) shows {customary} psf and {metric} kPa '
            'on the same line. Their rounding intervals overlap. Use the customary value in this calculation. '
            'Use §3-4.1 for snow around obstructions. Frame openings separately. Temporary covers require '
            'their own strength, restraint and warning markings under 29 CFR 1926.754(e)(3).')


def cost_note(p,res,counts):
    fasteners=counts['support fasteners']
    sides=counts['sidelap connectors']
    area=sum(c for k,c in counts.items() if k.startswith('deck area '))
    cover=p.cover*p.dx
    return (f'{p.pricelist}, Notes 2–5. Measure {area:,.0f} sf net of openings. Divide each scheduled area '
            f'by {p.cover:g} × {p.dx:g} = {cover:g} sf, then multiply by the zone connection counts. '
            f'This prices {fasteners:,.0f} support fasteners and {sides:,.0f} sidelap connectors. '
            f'The estimate includes {len(res["rect"])} rectangle setups. These are contractual pricing '
            'quantities. Verify actual end supports and cuts when detailing the installation.')
