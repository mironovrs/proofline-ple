"""Trace site requirements to in-force source paragraphs.

The crosswalk uses paragraph identifiers of the cited public CFR standards.
The numerals in a project parameter register are not interchangeable with
thresholds from CFR. Unit-bearing project criteria remain separate rows.
"""
import re


def sections(text):
    return {m[1]:' '.join(m[2].replace('*','').split()) for m in re.finditer(
        r'(?ms)^(\d+\.\d+)\s+(.+?)(?=^\d+\.\d+ |^## |\Z)',text)}


def standard_refs(body):
    pattern=r'29 CFR (1926\.\d+)((?:\([a-z0-9]+\))+)(?:\s*(?:and|or)\s*((?:\([a-z0-9]+\))+))?'
    for m in re.finditer(pattern,body):
        yield m[1],m[2]
        if m[3]:
            yield m[1],m[3]


# Public legal locators identify the concept. Values come from issued records.
CROSSWALK={
    '1926.451':{
        '(a)(1)':('scaffold_capacity_factor',),
        '(a)(6)':'Qualified designer review and design load conformance',
        '(b)(1)':'Full decking subject to the narrow gap and necessary clearance provisions',
        '(b)(2)':('platform_min_width_in',),
        '(b)(3)':('platform_front_edge_max_in',),
        '(b)(4)':'Secure platform ends against displacement or meet support projection',
        '(b)(5)(i)':'Guard projecting short plank ends from access',
        '(b)(7)':'Locate secured overlaps over supports',
        '(c)(1)':'Restrain supported scaffolds against tipping',
        '(c)(1)(ii)':('height_to_base_ratio_limit','tie_interval_narrow_ft','tie_interval_wide_ft',
                      'tie_horizontal_interval_max_ft'),
        '(c)(2)':'Use base plates and a firm bearing surface on mud sills',
        '(e)(1)':'Provide safe means of access to each work deck',
        '(e)(2)(iii)':'Rest platforms for hook-on and attachable ladders',
        '(e)(4)':'Accessible stair towers with protected landings and handrails',
        '(g)(1)':('fall_protection_height_ft',),
        '(g)(4)(i)':'Protect all open platform edges and ends',
        '(g)(4)(ii)':('guardrail_min_height_in','guardrail_max_height_in')},
    '1926.703':{
        '(a)(1)':'Formwork must support all anticipated vertical and lateral loads',
        '(a)(2)':'Keep drawings and revisions on site',
        '(b)(10)':'Progressive reshoring while stripping before strength recovery',
        '(e)(1)':'Verify capacity for own weight and superimposed loads before striking',
        '(e)(1)(i)':'Observe specified removal conditions on project plans',
        '(e)(2)':'Retain reshores until concrete can carry imposed loads'},
    '1926.34':{'(a)':'Maintain unobstructed egress','(c)':'Keep exit routes free for immediate use'},
    '1926.250':{'(a)(2)(i)':'Respect posted floor loads','(b)(1)':'Keep staged materials away from openings'},
    '1926.1408':{
        '(a)(1)':'Identify the work zone',
        '(a)(2)':'Determine possible encroachment and select a clearance option',
        '(a)(2)(iii)':'Apply the Table A approach limit for verified line voltage',
        '(a)(2)(iii)(A)':'Confirm voltage and applicable minimum approach distance',
        '(a)(2)(iii)(B)':'Evaluate closest approach at maximum operating radius',
        '(b)':'Prevention measures for operations near power lines',
        'Table A':('table_a_min_approach_ft',)}}


def inventory(frame,standards):
    rows=[]
    all_lifts=';'.join(frame.jobs)
    def record(requirement,doc,clause,value='',unit='',scope=all_lifts):
        if scope:
            rows.append(dict(requirement=requirement,document=doc,clause=clause,
                             value=value,unit=unit,items_bound=scope))
    params={r['parameter']:r for r in frame.rows['parameters']}
    def param(key,doc,clause):
        r=params[key]
        scope=all_lifts
        if key=='protective_deck_psf':scope=';'.join(sorted(frame.occupied))
        if key.startswith('live_load'):
            scope=';'.join(k for k,l in frame.jobs.items() if
                    ('bucket' in key)==('bucket' in frame.slabs[l['level'],l['zone']]['placement_method'].lower()))
        record(key.replace('_',' '),doc,clause,r['value'],r['unit'],scope)
    clauses=sections(frame.procedure)
    for key,r in params.items():
        if r['clause'] not in clauses:
            raise ValueError('missing source for '+key)
        param(key,frame.doc,r['clause'])
    refs=set()
    for clause,body in clauses.items():
        refs.update(standard_refs(body))
        topics=('precedence duration scaffold formwork guardrail approach platform shoring strike '
                'shore crane occupation sequence depend designer zone stock clearance programme '
                'power ground load strength tie bracing lateral duty concrete egress plank bay '
                'workspace drawing storage access floor stair completion deadline cost pricing').split()
        tags=[w for w in topics if w in body.lower()]
        if not any(r['clause']==clause for r in rows) and tags:
            record(' / '.join(tags[:4])+' constraint',frame.doc,clause)
    # Check implementing paragraphs for the system actually used: stairs,
    # full platforms, specified stripping and Table A approach.
    for section,extra in [
        ('1926.451',['(b)(1)','(e)(4)','(c)(1)']),
        ('1926.703',['(e)(1)(i)']),
        ('1926.1408',['(a)(1)','(a)(2)(iii)','(a)(2)(iii)(A)','(a)(2)(iii)(B)','(b)','Table A'])]:
        if section in standards and any(s==section for s,_ in refs):
            refs.update((section,c) for c in extra)
    for section,article in sorted(refs):
        doc='29 CFR '+section
        item=CROSSWALK.get(section,{}).get(article)
        if section not in standards or not item or doc not in standards[section]:
            continue
        if isinstance(item,tuple):
            for key in item:
                if key in params:param(key,doc,article)
        elif article=='(e)(2)(iii)' and section=='1926.451':
            # Project imposes a rest level interval even with a stair tower.
            continue
        else:
            record(item,doc,article)
    return rows
