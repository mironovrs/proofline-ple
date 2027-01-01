"""Read local literal schema declarations in a single-archive request.

These checks are advisory. A statement may be an example or be superseded.
Only declared archive names and literal text are used. No files are opened.
"""
import re
import posixpath
from collections import defaultdict
import briefpaths

STOP=re.compile(r'(?<=[.!?;])(?:\s+|$)|\n+')
NONBINDING=re.compile(
    r'\b(?:examples?|illustrations?|optional|optionally|drafts?|samples?|inputs?|templates?|retired|superseded|'
    r'previous|prior|earlier|old|legacy|read|ignore|disregard|do not|must not|shall not|'
    r'not required|no longer|obsolete|former(?:ly)?|provided source|reference only|withdrawn|cancelled)\b',re.I)
TYPES={
    '.csv':r'(?:(?:column\s+)?(?:headers?|headings?|fields?|column labels?|columns?)(?:\s+row)?)',
    '.tsv':r'(?:(?:column\s+)?(?:headers?|headings?|fields?|column labels?|columns?)(?:\s+row)?)',
    '.xlsx':r'(?:(?:work)?sheet\s+(?:names?|tabs?)|(?:work)?sheets?|tab(?:\s+names?)?s?)',
    '.json':r'(?:(?:object|JSON|top[- ]level)\s+)?(?:keys?|fields?|properties)',
}
TOKEN=re.compile(r'[\w#%°][\w. #/()+%-]{0,88}\Z')
QUOTED=re.compile(r"""(['"\x60])([^'"\x60\n]+)\1""")
DISALLOWED=re.compile(r'\b(?:at least|for example|include|other|additional|extra|optional|such as|etc|'
                      r'must|should|shall|each|then|where|using|the following|see|with|or|if|and more)\b',re.I)


def fields(raw):
    s=raw.strip(' \t|:—–=')
    s=s.strip(' \t;,.')
    for a,b in [('(',')'),('[',']'),('{','}')]:
        if s.startswith(a) and s.endswith(b):
            s=s[1:-1].strip()
    if not s or len(s)>750:return None
    marks=QUOTED.findall(s)
    if marks:
        residual=QUOTED.sub(' ',s)
        if re.sub(r'(?:\band\b|[ \t,|])','',residual,flags=re.I):return None
        values=[q.strip() for _,q in marks]
    else:
        if DISALLOWED.search(s):return None
        values=re.split(r'\s*(?:[,|]\s*(?:and\s+)?|\s+and\s+)\s*',s,flags=re.I)
        if any(' ' in v for v in values):return None
    if not 1<=len(values)<=45 or len(set(values))!=len(values):return None
    if not all(TOKEN.fullmatch(k) and k in raw and k.count('(')==k.count(')') for k in values):return None
    return values


def declaration(kind,left,right):
    # A role can be specified before the name or after it. Keep the span
    # local to the same sentence, or a single following schema sentence.
    noun=TYPES[kind]
    right=right.lstrip(' \t—–-:|*\x60').rstrip(' \t')
    if right.startswith('(') and right.endswith(')') and ')' not in right[1:-1]:
        right=right[1:-1].strip()
    if re.search(r'\b'+noun+r'\s+(?:of|for|in)\s*[\x60"\']?$',left,re.I):
        match=re.sub(r'^(?:shall be|must be|should be|are|is|include|as)\s+','',right,flags=re.I)
        return fields(match)
    match=re.search(r'\b'+noun+r'\b',right,re.I)
    if match is None or match.start()>85:return None
    before=right[:match.start()].strip()
    if kind=='.json' and re.search(r'\bas\s*$',before,re.I):
        start=re.search(r'\bwith\s+(.+)\s+as\s*$',before,re.I)
        return fields(start[1]) if start else None
    tail=right[match.end():].strip(' \t|:=—–')
    tail=re.sub(r'^,\s*(?:from|per|as (?:given|listed) in|according to)\b[^,;]{1,64},\s*'
                r'(?=(?:shall be|must be|are|is)\b)','',tail,flags=re.I)
    tail=re.sub(r'^(?:(?:in (?:this )?order|must be|shall be|should be|are|is|include|follow|named|of|as)\b\s*[:|=]?\s*)+',
                '',tail,flags=re.I)
    tail=re.sub(r'\s+at (?:the )?top level\s*$','',tail,flags=re.I)
    return fields(tail)


def inspect(text,expected):
    """Return literal claims, excluded or contradictory members and reasons."""
    if len(expected)!=1 or not expected[0].lower().endswith('.zip') or len(text)>160000:return {},set(),{}
    found=list(briefpaths.FILE.finditer(text))
    if len(found)>440:return {},set(),{}
    outer=expected[0]
    zips={m[0] for m in found if m[0].lower().endswith('.zip') and not briefpaths.inert(text,m)}
    if not zips or not any(z==outer or outer.endswith('/'+z) for z in zips):
        return {},set(),{}
    if any((z.startswith('/') or any(p in briefpaths.OUT for p in z.split('/'))) and
           not (outer==z or outer.endswith('/'+z)) for z in zips):return {},set(),{}
    issued=defaultdict(set)
    muted=set()
    live=set()
    reasons={}
    for i,m in enumerate(found):
        member=m[0]
        if member.startswith('/') or len(member)>210 or not briefpaths.clean(member):continue
        kind=posixpath.splitext(member)[1].lower()
        if kind=='.zip':continue
        lead=text[max(0,m.start()-250):m.start()]
        prev=STOP.split(lead)[-1]
        # "Replace the retired form with X" identifies X as the live form.
        # Keep any negation or subject before the replacement verb in scope.
        prev=re.sub(r'\breplace\s+(?:the\s+)?(?:old|previous|example|prior|legacy|retired)\b'
                    r'[^;,\n]{0,80}\bwith\s+([ \x60]*)$',r'replace with \1',prev,flags=re.I)
        following=text[m.end():min(m.end()+850,found[i+1].start() if i+1<len(found) else len(text))]
        parts=STOP.split(following,maxsplit=2)
        right=parts[0].rstrip(' \t.;,')
        if i+1<len(found) and len(parts)==1:
            right=re.sub(r'\s+(?:and|plus)\s*$', '',right,flags=re.I)
        next_part=parts[1].rstrip(' \t.;,') if len(parts)>1 else ''
        if (briefpaths.inert(text,m) or NONBINDING.search(prev) or NONBINDING.search(right)
                or re.match(r'\s*(?:these|that|this)\b.{0,70}\b(?:cancelled|obsolete|withdrawn|retired)\b',next_part,re.I)
                or any(k.lower() in {'input','inputs','sources','templates','examples'} for k in member.split('/')[:-1])):
            muted.add(member)
            continue
        live.add(member)
        if kind not in TYPES:continue
        labels=declaration(kind,prev,right)
        if not labels and next_part and len(right)<28 and not NONBINDING.search(next_part):
            labels=declaration(kind,'',next_part)
        if labels:issued[member].add(tuple(labels))
    rejected=muted-live
    facts={}
    for name,pairs in issued.items():
        if len(pairs)==1:facts[name]=list(next(iter(pairs)))
        else:
            rejected.add(name)
            reasons[name]='conflicting schema declarations'
    # A closed list can specify only names. Keep any already recovered
    # schema. Require the whole clause to consist of file names and separators.
    for sentence in STOP.split(text):
        lead=re.search(r'\b(?:include|contain|deliver|submit|enclose)\s+(?:only|exactly)\s+',sentence,re.I)
        if not lead:continue
        tail=sentence[lead.end():].strip(' \t.;')
        residual=briefpaths.FILE.sub('',tail)
        if re.sub(r'(?:\band\b|[ \t,\x60\x22\x27])','',residual,flags=re.I):continue
        for match in briefpaths.FILE.finditer(tail):
            name=match[0]
            if name in live-rejected:facts.setdefault(name,[])
    return facts,rejected,reasons


def merge(text,expected,proposal):
    facts,rejected,reasons=inspect(text,expected)
    if not facts and not rejected:return proposal,reasons
    path=expected[0]
    rows={k:v for k,v in proposal.get(path,{}).items() if k not in rejected}
    # A JSON key can also be a literal filename. Keep a bare-word key as
    # a separate archive member only with evidence of a separate file.
    labels={v for names in facts.values() for v in names}
    for key in list(rows):
        if key in labels and re.fullmatch(r'[\w-]+',key):
            token=re.escape(key)
            if not re.search(r'\b(?:file|member|document)\s+(?:(?:named|called)\s+)?'
                             r'[\x60"\x27]?'+token+r'(?![\w./-])|(?<![\w./-])'+token+
                             r'[\x60"\x27]?\s+(?:file|document|member)\b',text,re.I):
                del rows[key]
                reasons[key]='field label without a separate file declaration'
    for name,labels in facts.items():
        if not labels and name in rows:continue
        if name in rows and set(labels)!=set(rows[name]):
            reasons[name]='direct wording differs from proposed field list'
        rows[name]=labels
    return ({path:rows} if rows else {}),reasons
