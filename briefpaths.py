"""Resolve an explicit output without touching the working directory.

Treat relative spelling as an alias only when it names the same suffix of
exactly one absolute request. Keep the requested case and revision throughout.
"""
import posixpath
import re

FILE=re.compile(r'(?<![\w./:\\-])(?P<name>/?(?:[\w.-]+/)*[\w.-]+\.'
                r'(?:tsv|csv|docx|dxf|ifc|xlsx|py|zip|json|md|pdf|eml|pptx|txt))'
                r'(?![\w/-]|\.\w)',re.I)
OUT={'output','submission','deliverables'}
INACTIVE=re.compile(r'\b(?:obsolete|superseded|retired|withdrawn|deprecated|discarded|outdated|'
                    r'reference only|for illustration only|not (?:a |an |the )?(?:deliverable|output)|'
                    r'do not (?:produce|deliver|submit|create|generate|use)|must not (?:submit|deliver|use)|'
                    r'ignore (?:the )?(?:old|file|former|example))\b',re.I)
REV=re.compile(r'(?i)[_.-](?:rev|r|v)[_.-]?\d+$')


def inert(text,m):
    """High-precision local cue, advisory only. Do not mask an entire paragraph."""
    lo=max(0,m.start()-120)
    hi=min(len(text),m.end()+110)
    left=re.split(r'(?:[.;!?]\s+|\n|,?\s+(?:but|however|then)\s+)',text[lo:m.start()],flags=re.I)[-1]
    right=re.split(r'(?:[.;!?](?:\s+|$)|\n|,?\s+(?:but|however|then)\s+)',text[m.end():hi],flags=re.I)[0]
    follow=re.split(r'[,;:]|\b(?:use|submit|deliver|provide|create|is now)\b',right,1,flags=re.I)[0]
    if re.search(r'\b(?:not|never)\s+(?:obsolete|deprecated|retired|superseded)\b',left+' '+follow,re.I):
        return False
    if not FILE.search(follow) and INACTIVE.search(follow):return True
    lead=re.split(r'\b(?:instead use|now use|then use|instead submit|is replaced by)\b',left,flags=re.I)[-1]
    if INACTIVE.search(lead) and not re.search(r'[,;]\s*(?:use|write|provide|create|submit|deliver)\b',lead,re.I):
        return True
    if re.search(r'\b(?:replaces|supersedes|instead of|in place of|rather than)\s+[\x60"\'(]*$',left,re.I):
        return True
    return False


def active(text):
    """Hide only expressly retired file mentions from the dispatcher."""
    return FILE.sub(lambda m:' '*(m.end()-m.start()) if inert(text,m) else m[0],text)


def clean(path):
    if not path or '\\' in path or '\x00' in path or ':' in path or '//' in path:return False
    return all(k and k not in {'.','..'} and not k.startswith('.') for k in path.lstrip('/').split('/'))


def anchored(name,wd):
    """Bind a single leading ./ to the project root, never to a suffix alias."""
    if not name.startswith('./'):return name
    local=name[2:]
    if (not wd.startswith('/') or not clean(wd.rstrip('/')) or not clean(local)
            or local.split('/',1)[0].lower() not in OUT or '/' not in local):
        return ''
    return posixpath.join(wd,local)


def explicit(text,wd):
    """List deliverable paths, collapsing a short, relative restatement."""
    found=[]
    for m in FILE.finditer(active(text)):
        name=anchored(m['name'],wd)
        if not clean(name) or not any(p.lower() in OUT for p in name.split('/')[:-1]):continue
        if name.startswith('/') and not name.startswith(('/filesystem/','/workspace/','/app/files/')):continue
        if name not in found:found.append(name)
    absolute=[p for p in found if p.startswith('/')]
    result=[]
    for name in found:
        if not name.startswith('/'):
            hits=[v for v in absolute if v.endswith('/'+name)]
            if len(hits)==1:name=hits[0]
            else:name=posixpath.normpath(posixpath.join(wd,name))
        if name not in result:result.append(name)
    return result


def target(text,wd):
    """Require one unambiguous ZIP in an explicit output directory."""
    paths=explicit(text,wd)
    if len(paths)!=1:return None
    path=paths[0]
    parent,leaf=posixpath.split(path)
    if not path.startswith(('/workspace/','/filesystem/','/app/files/')):return None
    if posixpath.basename(parent).lower() not in OUT or not leaf.lower().endswith('.zip'):return None
    if not clean(path) or len(path)>420:return None
    if re.search(r'\b(?:do not|never|must not|no need to)\s+(?:create|prepare|make|submit|generate|use|deliver|zip|write)\s+(?:an? |the )?(?:zip|archive)\b',text,re.I):
        return None
    if re.search(r'\b(?:read[- ]only (?:review|audit)|(?:do not|never|must not) (?:create|write|change|modify) (?:any )?files)\b',text,re.I):
        return None
    return path


def family(name):
    stem,extension=posixpath.splitext(posixpath.basename(name))
    return REV.sub('',stem)+extension.lower()
