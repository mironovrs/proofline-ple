"""Bind a schedule reference to active project records, keeping external codes distinct."""
from pathlib import PurePosixPath
import re
import csv


RETIRED=re.compile(r'(?i)(?:^|[/. _-])(?:archive[ds]?|retired|superseded|void|cancelled|obsolete|'
                   r'withdrawn|other_scope|rejected|for_record_only)(?=[/. _-]|$)')
ROW=re.compile(r'(?im)^[ \t]*(?:\d+[.)]?[ \t]+)?(?P<path>[^\s|]+\.[a-z][a-z0-9]{1,6})'
               r'[ \t|]+(?:[-–—]|rev(?:ision)?\.?\s*[\w-]+)?[ \t|]*'
               r'(?P<status>issued|approved|superseded|withdrawn|record\s+only|not\s+issued|'
               r'draft|void|pending|for\s+information|rejected|hold|on\s+hold|retired|'
               r'expired|replaced|cancelled|obsolete|rescinded)\b(?P<tail>[^\r\n]*)')
HOLD=re.compile(r'(?i)\b(?:not\s+(?:approved|issued|for|valid|accepted|current)|withdra\w*|only\s+for\s+record|'
                r'for\s+(?:record|information|review|comment)|superseded|void|hold|on\s+hold|pending|'
                r'unless|except|draft|obsolete|cancelled|rejected|record\s+only|voided|'
                r'conditionally|subject\s+to|pending|if|partial|limited|provisional|preliminary|'
                r'for\s+(?:pricing|coordination|reference)|approved\s+as\s+noted)\b')
PROSE=re.compile(r'(?im)^[ \t]*(?:the\s+)?(?:record|document|file|drawing)[ \t]+'
                 r'(?P<name>[^\r\n]{1,204}?\.[a-z][a-z0-9]{1,6})[ \t]+'
                 r'(?:has[ \t]+status|is[ \t]+(?:now[ \t]+|marked[ \t]+)?|status[ \t]*[=:])[ \t]*'
                 r'(?P<state>[^\r\n]+)')


def live(path):
    return not RETIRED.search(str(path).replace('\\','/'))


def disposition(status):
    """Keep unknown qualifications out of the positive set."""
    state=' '.join(status.strip().rstrip('.').split())
    return bool(not HOLD.search(state) and re.fullmatch(
        r'(?:approved|issued)(?: for (?:construction|use|fabrication|installation|'
        r'(?:delegated |detailed )?design))?',state,re.I))


def votes(rows,qualified=False):
    seen={}
    for path,status in rows:
        path=path.replace('\\','/').strip()
        name=(path if qualified else PurePosixPath(path).name).casefold()
        ok=live(path) and disposition(status)
        seen.setdefault(name,[]).append((path,bool(ok)))
    return {name:(pairs[0][0] if all(x==pairs[0] for x in pairs) and pairs[0][1] else None)
            for name,pairs in seen.items()}


def transmittal(text,qualified=False):
    """Match literal schedule rows only. A second conflicting row blocks that basename."""
    pairs=[(m['path'],m['status']+m['tail']) for m in ROW.finditer(text)]
    if qualified:pairs.extend((m['name'],m['state']) for m in PROSE.finditer(text))
    return votes(pairs,qualified)


def current_revisions(text):
    """Resolve document numbers in a bounded issue schedule, including wrapped titles.

    A trailing sentence such as 'supersedes Rev B' is never itself a new row.
    A title is allowed to continue on the next line but not across another key.
    No ordering of the revision codes is assumed.
    """
    start=re.compile(r'(?im)^[ \t]*(?:\d+[.)]?[ \t]+)?current revisions?(?:[ \t]+transmitted)?[ \t]*\r?$')
    stop=re.compile(r'(?im)^[ \t]*(?:\d+[.)]?[ \t]+)?(?:superseded|withdrawn|retired)\b')
    heads=list(start.finditer(text))
    if len(heads)!=1:raise ValueError('missing or ambiguous current revision table')
    part=text[heads[0].end():]
    end=stop.search(part)
    if end is None:raise ValueError('open-ended revision table')
    lines=part[:end.start()].splitlines()
    key=re.compile(r'([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)(?=\s|$)')
    version=re.compile(r'(?i:\brev(?:ision)?\.?)\s+([A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*)\b')
    candidates={}
    for i,line in enumerate(lines):
        k=key.match(line.strip())
        if not k:continue
        joined=line.strip()[k.end():].strip()
        for extra in lines[i+1:i+3]:
            if version.search(joined) or key.match(extra.strip()):break
            joined+=' '+extra.strip()
        first=version.search(joined)
        if not first or HOLD.search(joined[:first.start()]):continue
        values=candidates.setdefault(k[1],set())
        values.add(first[1])
        if len(values)>1:raise ValueError('competing current revisions')
    if not candidates:raise ValueError('no active revision labels')
    return {k:next(iter(v)) for k,v in candidates.items()}


def _read_table(text,qualified=False):
    """Read an explicit file and disposition column. Unknown states stay unresolved."""
    data=text.splitlines()
    if not data:return None
    glossary={}
    while data:
        legend=re.fullmatch(r'(?i)(?:legend|key|status code)\s*:\s*([a-z0-9]{2,8})\s*=\s*([^|;,\t]+)',data[0])
        if not legend:break
        token=legend[1].casefold()
        if token in glossary:return {}
        glossary[token]=legend[2].strip()
        data.pop(0)
    if not data:return {}
    for sep in ('|',',','\t',';'):
        if sep not in data[0]:continue
        try:
            rows=csv.reader(data,delimiter=sep,strict=True,skipinitialspace=True)
            fields=[x.strip().lower().replace('_',' ') for x in next(rows)]
            names=[i for i,v in enumerate(fields) if v in ('file','filename','file name','path','document',
                                                           'document path','record key','relative path','file path')]
            states=[i for i,v in enumerate(fields) if v in ('issue status','status','disposition','approval',
                                                            'lifecycle','approval status','release status')]
            # A file list with no authority field is not an issue declaration.
            if not names:continue
            if len(names)!=1 or len(states)!=1:return {}
            pairs=[]
            for row in rows:
                if not any(x.strip() for x in row):continue
                if len(row)!=len(fields):return {}
                name=row[names[0]].strip()
                if not re.search(r'\.[A-Za-z][A-Za-z0-9]{1,6}$',name):continue
                state=row[states[0]].strip()
                state=glossary.get(state.casefold(),state)
                if any(HOLD.search(x) for i,x in enumerate(row) if i not in names and i not in states):
                    state='review'
                pairs.append((name,state))
            return votes(pairs,qualified)
        except csv.Error:return {}
    return None


def table(text,qualified=False):
    return _read_table(text,qualified) or {}


def listing(text):
    """Choose one grammar per index. Avoid reading adjacent cells as new prose."""
    data=_read_table(text,True)
    if data is None:return transmittal(text,True)
    return data


def hints(cards,inventory=()):
    """Advisory joins on a partial inventory. Preserve disputed sources as context.

    Never infer that a record is current because no later version was found.
    Pin every consulted issue list when a joined card is subsequently read.
    """
    listings={}
    available={}
    for path in [*inventory,*(x['file'] for x in cards)]:
        available.setdefault(PurePosixPath(path).name.casefold(),set()).add(path)
    for c in cards:
        name=c['file']
        if not re.search(r'(?i)transmittal|issue[ _-]?(?:log|index|register|sheet)|'
                         r'(?:document|revision|file)[ _-]?(?:index|register|log)',name):continue
        listings.setdefault((name,c['sha256']),[]).append(c['text'])
    links={}
    for key,parts in listings.items():
        value='\n'.join(parts)
        for name,path in listing(value).items():
            label=PurePosixPath(name).name
            paths={q for q in available.get(label,()) if ('/'+q.casefold()).endswith('/'+name)}
            for q in (paths or available.get(label,())):
                links.setdefault(q,[]).append((path is not None and paths=={q},key))
    result=[]
    for c in cards:
        matches=links.get(c['file'],[])
        if not matches:
            result.append(c)
            continue
        votes_here=[ok for ok,_ in matches]
        pins=sorted({key for _,key in matches})
        ok=all(votes_here) and len(pins)<=4
        status='Listed as issued or approved. Confirm scope.' if ok else 'Check conflicting, ambiguous or held issue status before use.'
        result.append(dict(c,issue_hint=status,issue_lists=[x[0] for x in pins[:4]],
                           _issue_stamps=pins[:4],_check_issue=not ok))
    return result


def identify(items,pattern,index,require_listed=True):
    """Caller supplies a trusted anchored selector, never a document-supplied regexp."""
    matches=[]
    for item in items:
        if not re.search(pattern,item.name,re.I) or not live(item.path):continue
        key=item.name.casefold()
        if key in index:
            location=index[key]
            if location is None:continue
            path='/'+item.path.replace('\\','/').lstrip('/')
            if not path.casefold().endswith('/'+location.casefold().lstrip('/')):continue
        elif require_listed:continue
        matches.append(item)
    if len(matches)!=1:raise ValueError('unresolved project record '+pattern[:70])
    return matches[0]


def select(rec,index,listed,separate):
    """Scope subsequent analysis to the same editions quoted in the register.

    Only selector families specifically supplied by the caller are narrowed.
    Preserve the archive inventory, cached objects and analysis of other roles.
    """
    from copy import copy
    records={}
    avoid=set()
    for role,pattern in {**listed,**separate}.items():
        q=identify(rec.items,pattern,index,role in listed)
        records[role]=q
        avoid.update(x.path for x in rec.items if re.search(pattern,x.name,re.I) and x.path!=q.path)
    if any(x.path in avoid for x in records.values()):
        raise ValueError('conflict between selectors')
    local=copy(rec)
    local.items=[x for x in rec.items if x.path not in avoid and live(x.path)]
    return local,{k:v.name for k,v in records.items()}


def bind(rows,aliases,column=1,external=()):
    """Translate a document key. Preserve the number, order and scope of requirements."""
    out=[]
    for row in rows:
        key=row[column]
        if key in aliases:
            value=aliases[key]
            if not live(value) or not value.strip():raise ValueError('retired or missing reference')
        elif key in external:
            value=key
        else:raise ValueError('unbound requirement source '+str(key)[:70])
        out.append((*row[:column],value,*row[column+1:]))
    return out
