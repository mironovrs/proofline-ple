"""Edit SpecsIntact sections from structured XML. All master prose is loaded at runtime."""
from collections import defaultdict
import io
import math
import re
from lxml import etree
from recordset import plain,word,sheets
from issue import bundle,reopen
from cable_issue import workbook
import spec_outline


def xml_text(node):
    if node.tag in ('NTE','NPR','MET','HDR','AST','TAB','REF','WEB','URL','TBP'):return ''
    if node.tag=='TAI' and 'ARMY' not in node.get('OPT','').split(','):return ''
    if node.tag=='BRK':return ' '
    return (node.text or '')+''.join(xml_text(e)+(e.tail or '') for e in node)


def imperial(text):
    def degrees(m):return f'{float(m[1])*1.8+32:g} degrees F'
    text=re.sub(r'(-?\d+(?:\.\d+)?)\s*(?:degrees? |°)C\b',degrees,text)
    return plain(text.replace('  .','.').replace(' ,',',').replace(' .','.').replace(' ;',';')
             .replace(' ( )','').replace('()','').replace(' ,',',').replace('\xa0',' '))


def edit_choices(text):
    # A standalone optional paragraph or blank needs project language in the overlay.
    if text.startswith('[') and text.endswith(']') and text.count('[')==1:return ''
    if '[' not in text:return text
    prior=''
    for i in range(8):
        if prior==text:break
        prior=text
        def select(m):
            values=re.findall(r'\[([^\[\]]*)\]',m[0])
            first=next((v for v in values if v.strip() and not re.search(r'__|\.\.\.',v)),'')
            if len(values)>1 and len(first)<126:return first
            if re.fullmatch(r'\s*(?:as indicated|as shown|as specified|where indicated)\s*',first,re.I):return first
            if not first:return ' UNRESOLVED '
            return ''
        text=re.sub(r'\[[^\[\]]*\](?:\s*\[[^\[\]]*\])*',select,text)
    return plain(text)


OFFSCOPE=re.compile(
 r'\b(?:Navy|Naval|Air Force|Marines?|NAVFAC|AFCEC|AFMAN|AFI|VA facilities|medical|hospital|shipboard|aircraft|airfield|'
 r'busways?|cable trays?|motor control cent(?:er|re)s?|residential|housing units?|hazardous locations?|'
 r'load centers?|classified locations?|270 V|400 Hz|medium[- ]voltage|polyvinyl chloride cable|armored cable|'
 r'metal.clad cable|alumin(?:um|ium) (?:conductors?|wire|bus)|paralleling (?:gear|controls?|switchgear|operation)|'
 r'fire pumps?|renovation|demolition|removal and relocation|existing installations|photovoltaic|'
 r'nonmetallic flexible|flexible nonmetallic|flat conductor|surface nonmetallic|liquidtight nonmetallic|'
 r'(?:LFNC|ENT|IMC)|intermediate metal conduit|rigid aluminum conduit|motor controllers?|electric motors?|'
 r'manual motor starters|watthour meter|energy monitor|digital meters?|electric meters?|instrument transformers?|'
 r'lighting control panels?|centralized control|remote LED drivers?|linear LED lamps?|high bay|tunable white|'
 r'day tanks?|air driven|starting air|fuel transfer pumps?|bulk storage tank|compressed air|gas engines?|'
 r'pyrometer|remote annunciator and control system|load flow|paralleling|remote monitoring network|'
 r'fuel oil heaters?|gasoline|natural gas|gas.fired|propane|biodiesel|LPG|compressed air starting|'
 r'prime power|remote radiator|cooling towers?|water cooled exhaust|marine|salt spray|hurricane|'
 r'Lighting Relay Panel|Lighting Control Panelboard|networked|wireless|BACnet|DALI|local area controller|'
 r'UMCS|building automation|photometric plans?|fluorescent|incandescent|ballasts?|mercury|high intensity discharge|'
 r'HID lamps?|LEED|photometric layout|lighting samples|luminaire samples|exterior lighting system|healthcare|'
 r'presentations?|closed.transition|delayed.transition|shunt.trip emergency|load.flow stud(?:y|ies))\b',re.I)
BAD=re.compile(r'[\[\]]|___|UNRESOLVED|\*{3}|NOTE:\s|(?:^| )\d+(?:\.\d+)?\s*(?:mm|cm|m²|kPa|MPa|deg C|°C|meters?|lux)\b|'
               r'\b(?:choose|insert value|delete this|select one|designer to|specifier|TBD|see note|reserved for|'
               r'indicate whether|not applicable to|specification writer|provide either|optional item)\b',re.I)
# Local performance articles replace defaults in conflicting families.
CUSTOM=re.compile(r'(?:\btemperature rise\b|\btraining duration\b|\b(?:one|two|three|four|five|ten|\d+)[ -]year\b|'
 r'resistance .{0,55}ohms|(?:\d+\s*(?:hours?|days?)\b.{0,30}train)|\d+ *[kK]\b.{0,48}(?:CRI|temperature)|'
 r'operat\w+ (?:for |at )?\d+ hours|\d+ percent voltage deviation|(?:3|5).{0,8}seconds .{0,20}recover|'
 r'utility monitoring|meter data management|specify|fuel (?:storage|supply|capacity) .{0,45}\d+|'
 r'ambient temperature of|line current rating|short.circuit .{0,35}\d+ (?:kA|amperes)|'
 r'photometric calculations?|range of \d+ to \d+ (?:kW|kVA)|remote annunciator and control system|'
 r'must be (?:a )?registered|additional (?:[A-Za-z]+ ){0,3}overload|arc.flash reduction|battery.backed luminaires)',re.I)
SECTION=re.compile(r'\bSection\s+(\d{2} \d{2} \d{2}(?:\.\d{2}(?: \d{2})?)?)',re.I)


def suitable(p,raw,title='',is_item=False):
    if OFFSCOPE.search(title+' '+raw) or BAD.search(raw):return False
    if not is_item and CUSTOM.search(raw):return False
    if any(n not in p.manual for n in SECTION.findall(raw)):return False
    if re.search(r'^(?:or |and |,|\.|;|:|to |of |with |at )',raw):return False
    if re.search(r'\b(?:to|as|and|or|for|in|by|the|of|per|with) *[.,;]$',raw,re.I):return False
    if re.search(r'\(\s*\)|[.]{2,}|[,;]\s*[,.]|--|\.com/|https?://',raw,re.I):return False
    return True


def section_text(p,node,title='',lead_in=False):
    raw=plain(xml_text(node))
    if not raw or any(n in raw.lower() for n in ('; g,', 'government approval is required for submittals')):return ''
    if '[' in raw and re.search(r'\b(?:volts?|amperes|months|kilowatts?|kW|kVA|Hz|percent|hours|degrees|years|'
              r'fuel|enclosure|submittals|training|panelboard|utility|transfer switch|bypass|warranty|seismic|trip unit|conductor size)\b',raw,re.I):
        return ''
    text=imperial(edit_choices(raw))
    if not suitable(p,text,title) or len(text)<12:return ''
    if spec_outline.prompt(text) and not lead_in:return ''
    text=re.sub(r'\s+([,.;])',r'\1',text)
    if SECTION.search(text):
        for number in SECTION.findall(text):
            title=p.manual[number]
            if title.upper() not in text.upper() and 'Section '+number in text:
                text=re.sub(r'Section '+re.escape(number)+r'(?![\d.]\d)',lambda m:'Section '+number+' '+title,text)
    return text


def submittals(p,section,spt):
    current=''
    entries=defaultdict(list)
    for n in spt.iter():
        if n.tag=='LST':current=plain(xml_text(n))
        if n.tag!='ITM' or not current:continue
        txt=plain(xml_text(n))
        raw=txt.split(';')[0]
        if raw.startswith('[') and raw.endswith(']'):raw=raw[1:-1]
        item=plain(edit_choices(raw)).strip('.,; ')
        if not item or not suitable(p,item,is_item=True):continue
        if re.search('samples|sustainability|photometric|control system panel|pyrometer|test cell|relay panel|load flow|central control',item,re.I):continue
        gov=re.search(r';\s*\[?G\b',txt)
        if gov:
            reviewer=next((c for match,c in p.reviewers if match in item.lower()),p.reviewers[-1][1])
            if 'STUDIES' in p.titles[section] and re.search('study|model file|analysis|setting',item,re.I):
                reviewer=p.reviewers[0][1]
            item+='; G, '+reviewer
        if item not in entries[current]:entries[current].append(item)
    result=[('text','Submit the following in accordance with Section 01 33 00 '+p.manual['01 33 00']+
          '. Government approval is required for submittals with a "G" classification. '
          'The reviewer code follows the classification. Other items require Contractor Quality Control approval.')]
    for group,items in entries.items():
        if not re.match(r'^SD-\d+',group):continue
        result.append(('sub',group))
        result.extend(('item',s) for s in items)
    return result


def outline_node(p,key,node,context,level=1):
    ttl=node.find('TTL')
    if ttl is None:return []
    title=imperial(edit_choices(plain(xml_text(ttl)))).rstrip('.')
    if (not title or BAD.search(title) or OFFSCOPE.search(title)
        or re.search(r'warranty|site conditions|training|special tools|hazardous|spare parts|fuel storage|'
                     r'sound limitations|load step|electronic meters?|radio frequency|photometric|'
                     r'seismic requirements|generator ratings|prior approval|surge protection devices|'
                     r'prime mover ratings|deductive|operating conditions|bypass.isolation.*medical',title,re.I)):
        return []
    if title=='REFERENCES':return []
    if title=='SUBMITTALS':return [('article',title,submittals(p,key,node))]
    content=[]
    for pos,n in enumerate(node):
        if n.tag=='TXT':
            follows=next((x for x in node[pos+1:] if x.tag not in ('BRK','NTE')),None)
            lead=follows is not None and follows.tag=='OLG'
            body=section_text(p,n,context+' '+title,lead_in=lead)
            if body and body.lower()!='not used.':content.append(('text',body))
        elif n.tag=='OLG':
            items=[(int(e.get('LEVEL','1')),section_text(p,e,title,lead_in=True)) for e in n.findall('OLI')]
            kept=spec_outline.edited_list(items)
            if not kept and content and content[-1][0]=='text' and spec_outline.prompt(content[-1][1]):
                content.pop()
            content.extend(kept)
        elif n.tag=='SPT':
            content.extend(outline_node(p,key,n,context+' '+title,level+1))
        elif n.tag=='TAI' and 'ARMY' in n.get('OPT','').split(','):
            for e in n.findall('SPT'):content.extend(outline_node(p,key,e,context+' '+title,level+1))
    return [('article',title,content)] if content else []


def paragraphs(nodes,prefix):
    out=[]
    j=0
    for node in spec_outline.limited(nodes):
        if node[0]=='article':
            j+=1
            no=prefix+f'.{j}'
            name=node[1].upper() if len(no.split('.'))==2 else spec_outline.heading(node[1])
            out.append(('heading' if no.count('.')==1 else 'lower',no+' '+name))
            out.extend(paragraphs(node[2],no))
        else:out.append(node)
    return out


def references(source,body):
    rows=[('text','The publications listed below form a part of this specification to the extent referenced. '
         'The publications are referred to within the text by the basic designation only.')]
    used=set()
    for ref in source.findall('.//REF'):
        org=ref.find('ORG')
        if org is None:continue
        group=[]
        for rid,desc in zip(ref.findall('RID'),ref.findall('RTL')):
            code=plain(xml_text(rid))
            label=plain(xml_text(desc))
            if code and code not in used and spec_outline.referenced(code,body) and not BAD.search(label):
                group.append(('item',code+'    '+label))
                used.add(code)
        if group:rows.extend([('sub',plain(xml_text(org))),*group])
    return rows


def article_part(name):
    if re.search('Training|Testing|Settings|Acceptance Testing',name):return 3
    if re.search('Seismic|Schedule|Scope|Warranty',name):return 1
    return 2


def articles(p,section):
    q=etree.fromstring(p.rec.raw('^'+section+r'\.SEC$'),etree.XMLParser(no_network=True,resolve_entities=False))
    result=[('number','SECTION '+section),('title',p.titles[section]),('date',plain(xml_text(q.find('DTE'))))]
    parts=[]
    for part in q.findall('PRT'):
        block=[]
        for s in part.findall('SPT'):
            block.extend(outline_node(p,section,s,''))
        parts.append(block)
    if len(parts)!=3:raise ValueError('guide format')
    if not any(n[1]=='SUBMITTALS' for n in parts[0]):raise ValueError('missing submittal classification')
    if 'STUDIES' not in p.keys[section]:
        parts[0].append(('article','RECORD DATA',[('text',p.common)]))
    for title,items in p.rules[section].items():
        part=article_part(title)
        parts[part-1].append(('article',title,[('text',v) for v in items]))
    body='\n'.join(x[1] for part in parts for x in paragraphs(part,''))
    parts[0].insert(0,('article','REFERENCES',references(q,body)))
    for i,(name,part) in enumerate(zip(('GENERAL','PRODUCTS','EXECUTION'),parts),1):
        result.append(('part',f'PART {i}   {name}'))
        result.extend(paragraphs(part,str(i)) or [('text','Not used.')])
    result.append(('end','-- End of Section --'))
    spec_outline.check(result)
    return result


def document(rows):
    from docx import Document
    from docx.shared import Inches,Pt
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    doc=Document()
    sec=doc.sections[0]
    sec.page_width,sec.page_height=Inches(8.5),Inches(11)
    sec.left_margin=sec.right_margin=sec.top_margin=sec.bottom_margin=Inches(1)
    style=doc.styles['Normal']
    style.font.name='Courier New'
    style.font.size=Pt(10)
    style.paragraph_format.line_spacing=1
    for kind,text in rows:
        para=doc.add_paragraph()
        fmt=para.paragraph_format
        fmt.space_after=Pt(9)
        fmt.widow_control=True
        if kind in ('number','title','date','end'):para.alignment=WD_ALIGN_PARAGRAPH.CENTER
        if kind in ('number','title','date','part','heading','lower','sub'):fmt.keep_with_next=True
        if kind in ('part','heading','lower'):fmt.space_before=Pt(7)
        if kind=='item':fmt.left_indent=Inches(.33)
        if kind.startswith('list'):
            fmt.left_indent=Inches(.28*int(kind[4:])+.12)
            fmt.first_line_indent=Inches(-.28)
        run=para.add_run(text)
        if kind in ('part','title','number'):run.bold=True
    footer=sec.footer.paragraphs[0]
    footer.alignment=WD_ALIGN_PARAGRAPH.RIGHT
    footer.add_run(rows[0][1]+'    Page ')
    field=OxmlElement('w:fldSimple')
    field.set(qn('w:instr'),'PAGE')
    footer._p.append(field)
    doc.core_properties.author='Proofline'
    out=io.BytesIO()
    doc.save(out)
    return out.getvalue()


def compute(rec):
    import power_study as power,illumination,spec_rules
    p=power.parse(rec)
    power.design_feeders(p)
    power.faults(p)
    power.steps(p)
    illumination.design(p)
    spec_rules.directives(p)
    p.documents={k:articles(p,k) for k in p.keys}
    for key,rows in p.documents.items():
        p.register.append([f'R-{len(p.register)+1:03d}','UFGS '+key,rows[2][1],
                           'Applicable Division 26 master',p.titles[key],key])
    return p


def compliance(p):
    rows=[[key,title,'Scope of Work 3.9. '+p.keys[key]] for key,title in p.titles.items()]
    feed=list(p.feed.values())
    def records(records):return (list(records[0]),records)
    register=p.register+[
        [f'R-{len(p.register)+idx+1:03d}','IES-26','11.6',area+' average and uniformity',
         f'{f:g} fc, maximum {u:g} to 1',next(k for k in p.keys if 'INTERIOR LIGHT' in p.keys[k])]
        for idx,(area,f,u) in enumerate(sorted(set((r['application'],r['target_fc'],r['uniformity_limit']) for r in p.lights)))]
    return workbook({
        'Sections':(['number','title','basis'],rows),
        'Feeders':records(feed),
        'ShortCircuit':records(p.fault),
        'Photometric':records([dict(row,whole_building_lpd_w_ft2=p.lpd,building_limit=p.allowance) for row in p.lights]),
        'StepLoad':records(p.steps),
        'Register':('req_id document clause requirement value applies_to'.split(),register),
        'Findings':('finding_id document location defect correction'.split(),
                    [[f'F-{i+1:02d}',*r] for i,r in enumerate(p.findings)])})


def output(p):
    prepared={'specs/'+k+'.docx':document(rows) for k,rows in p.documents.items()}
    prepared['design_basis.xlsx']=compliance(p)
    return bundle(prepared)


def replay(raw,p):
    import power_study
    z=reopen(raw)
    book=sheets(z['design_basis.xlsx'])
    sections=book['Sections'][1:]
    if len(sections)!=len(p.keys) or len(z)!=len(p.keys)+1:raise ValueError('section scope')
    words=0
    for k,title,_ in sections:
        actual=word(z['specs/'+k+'.docx'])
        if actual.splitlines()!=[s for _,s in p.documents[k]]:raise ValueError('paragraph changes')
        spec_outline.check(p.documents[k])
        if (not actual.startswith('SECTION '+k+'\n'+title) or not actual.endswith('-- End of Section --')
             or any(marker in actual for marker in ('[',']','___')) or
             not all('PART '+str(j)+'   ' in actual for j in (1,2,3))):
            raise ValueError('unresolved master choice')
        words+=len(actual.split())
    def get(tab):return [dict(zip(book[tab][0],r)) for r in book[tab][1:]]
    feed=get('Feeders')
    if len(feed)!=len(p.lines) or set(x['feeder'] for x in feed)!=set(p.lines):raise ValueError('missing feeder')
    by_id={x['feeder']:x for x in feed}
    def trace(key):
        chain=[]
        while key is not None:
            chain.append(key)
            key=p.parents.get(key)
        normal=sum(by_id[k]['vd_pct'] for k in chain)
        worst=normal
        for i,k in enumerate(chain):
            if k in p.backup:
                alternate=by_id[p.backup[k]]['vd_pct']+sum(by_id[tag]['vd_pct'] for tag in chain[:i])
                worst=max(worst,alternate)
        return normal,worst
    for r in feed:
        k=r['feeder']
        calc=power_study.check_feeder(p,p.lines[k],r['size'],int(r['sets']),r['raceway_in'])
        if max(abs(r[f]-calc[f]) for f in ('vd_pct','fill_pct','route_length_ft'))>1.e-5:raise ValueError('feeder replay')
        normal,worst=trace(k)
        if (r['vd_pct']>calc['limit_pct']+1e-10 or calc['fill_pct']>p.fill or
            calc['allowable_ampacity_a']<calc['design_a'] or
            not 1<=r['sets']<=p.lines[k].ducts or int(r['sets'])!=r['sets'] or
            worst>p.combined+1e-10 or abs(r['max_chain_pct']-worst)>1e-6 or
            abs(r['total_headroom_pct']+worst-p.combined)>1e-6 or
            (not p.lines[k].alternate and abs(normal-r['normal_chain_pct'])>1e-6)):
            raise ValueError('electrical violation')
    for r in get('ShortCircuit'):
        z=math.hypot(r['r_ohm'],r['x_ohm'])
        amps=r['voltage_v']/(math.sqrt(3)*1000*z)+r['motors_ka']
        if abs(amps-r['available_fault_ka'])>.001 or amps>r['specified_rating_ka']:
            raise ValueError('under-rated circuit')
    lights=get('Photometric')
    watts=sum(x['quantity']*p.lamps[x['luminaire_type']].watts for x in lights)
    lpd=watts/sum(x['floor_ft2'] for x in lights)
    if lpd>p.allowance or abs(lpd-p.lpd)>1.e-6:raise ValueError('lighting power')
    for r in lights:
        if (r['avg_maintained_fc']<(1-p.tol)*r['target_fc'] or r['uniformity']>r['uniformity_limit']*(1+p.tol)
            or abs(r['avg_maintained_fc']/r['min_fc']-r['uniformity'])>1.e-5):raise ValueError('lighting check')
    loads={x[0]:x for x in p.rec.book('M-601')['Generator transfer loads'][1:]}
    seen=set()
    running=0
    for step,row in enumerate(get('StepLoad'),1):
        tags=row['loads'].split(', ')
        if (row['step']!=step or len(set(tags))!=len(tags) or seen.intersection(tags) or
                (step!=1 and any(loads[k][2]==p.life for k in tags))):
            raise ValueError('transfer policy')
        start=sum(float(loads[t][5]) for t in tags)
        dip=100*start/(p.gen_kva/p.xd+start+running)
        if (abs(row['prior_running_kva']-running)>1.e-6 or
            abs(row['step_kva_start']-start)>1.e-6 or
            abs(row['recovery_s']-p.tc-p.slope*dip)>1.e-6 or
            abs(row['voltage_dip_pct']-dip)>1.e-5 or dip>p.dip+1e-10 or row['recovery_s']>p.recovery+1e-10):
            raise ValueError('load acceptance')
        running+=sum(float(loads[t][4]) for t in tags)
        if abs(row['total_running_kw']-p.gen_pf*running)>1.e-6:
            raise ValueError('steady power mismatch')
        seen.update(tags)
    if seen!=set(loads) or running*p.gen_pf>p.gen_kw+1e-9:raise ValueError('generator')
    return dict(sections=len(sections),words=words,feeders=len(feed),lighting_w_ft2=float(lpd),
                items=len(book['Register'])-1,findings=len(p.findings),transfers=len(get('StepLoad')))


def review_targets(p):
    # The model can ask for deletion of a redundant, optional master paragraph.
    # Exclude design criteria, mandatory submittals and numerical calculations.
    items=[]
    for key,rows in p.documents.items():
        locked={t for v in p.rules[key].values() for t in v}
        for j,(kind,s) in enumerate(rows):
            if (kind=='text' and s not in locked and 45<len(s)<670 and not SECTION.search(s)
                and not spec_outline.prompt(s) and not re.search(r'\b[A-Z]{2,}\s*-?\s*\d',s)
                and re.search(r'where|when|may|unless|optional|if |existing|owner|government.furnished|'
                              r'central|remote|motor|digital|lamp|fixture|controller|new equipment',s,re.I)
                and j>0 and (rows[j-1][0]=='text' or rows[j+1][0]=='text')):
                items.append((key,j,s))
    return items[:44]
