"""Conservative delivery checks for a declared archive prepared during this run.

Recover an accidental *extra* wrapper only if the request supplies a positive
placement instruction and a complete one-to-one mapping. Do not invent missing
outputs or rewrite file bodies. Keep task input and existing deliveries out.
"""
import hashlib
import io
import posixpath
import re
import zipfile

import briefpaths
import fieldnotes
import issue
import obligations
import typed_bundle

ROOT=re.compile(r'\b(?:at (?:its |the )?(?:archive |zip )?root|'
                r'(?:root|top level) of (?:the |this |your )?(?:archive|zip)|'
                r'(?:zip|archive) root|root[- ]level (?:entries|files|members)|'
                r'no (?:subdirectories|subfolders|enclosing directory)|flat (?:zip|archive))\b',re.I)
CONFLICT=re.compile(r'\b(?:not|never|avoid|except)\b.{0,58}\b(?:root|top level|flat archive)\b|'
                    r'\b(?:arbitrary|optional|any|different|preserve|retain|keep|own) '
                    r'(?:the )?(?:directory structure|folders?|subfolders?|subdirectories)\b',re.I)
NESTED=re.compile(r'\b(?:preserve|retain|keep|include|use|under)\b.{0,45}\b'
                  r'(?:directories|folders|paths|subdirectories|subfolders)\b',re.I)
BODIES={'.md','.txt','.csv','.tsv','.json','.xlsx','.docx','.dxf'}
LINK=re.compile(rb'(?:\.\.[\\/]|file:/{1,3}|TargetMode\s*=\s*["\x27]External|'
                rb'IMAGEDEF|UNDERLAYDEFINITION|ACAD_XDICTIONARY|\\XREF\\|HYPERLINK\s*\()',re.I)


def declarations(text,target,contract):
    facts,muted,issues=fieldnotes.inspect(text,[target])
    if issues:return {},False
    visible=briefpaths.active(text)
    flat=bool(ROOT.search(visible))
    nested=bool(NESTED.search(visible))
    if (not flat and not nested) or (flat and nested) or CONFLICT.search(visible):return {},False
    expected={}
    for m in briefpaths.FILE.finditer(visible):
        path=m[0]
        if path.startswith('/') or path in muted or path.lower().endswith('.zip'):continue
        if not briefpaths.clean(path):return {},False
        if any(q.lower() in {'input','inputs','template','sources','references','source'}
                for q in path.split('/')[:-1]):continue
        if path not in facts and path not in contract:return {},False
        if flat and '/' in path:return {},False
        if nested and '/' not in path:return {},False
        if posixpath.splitext(path)[1].lower() not in BODIES:return {},False
        expected[path]=facts.get(path,[])
    if not expected or len(expected)>48 or any(k not in expected for k in contract):return {},False
    if len({posixpath.basename(k).casefold() for k in expected})!=len(expected):return {},False
    if len({p.casefold() for p in expected})!=len(expected):return {},False
    return expected,flat


def deficits(blob,facts):
    """Return high-confidence missing members and fields only, never invent values."""
    if not facts:return {}
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names=set(z.namelist())
        result={member:'missing member' for member in facts.keys()-names}
        for member in sorted(names&facts.keys()):
            if not facts[member] or z.getinfo(member).file_size>5_000_000:continue
            try:keys=obligations.labels_of(member,z.read(member))
            except Exception:continue
            if keys is None:continue
            missing=[name for name in facts[member] if keys.count(name)!=1]
            if missing:result[member]={'missing_or_duplicated':missing,'observed':keys[:40]}
    return dict(sorted(result.items()))


def revise(program,old,new):
    """A local edit addresses the agent's previous program, never project code."""
    if not program:raise ValueError('no previous calculation')
    if not isinstance(old,str) or not old.strip() or not isinstance(new,str) or old==new:
        raise ValueError('give exact old and new program text')
    if program.count(old)!=1:
        raise ValueError('old text must identify exactly one place in the previous program')
    updated=program.replace(old,new,1)
    if len(updated.encode())>85000:raise ValueError('program length')
    return updated


def observed(blob,facts):
    """The subset of explicit fields present in the actual file. Model-only requests are advisory."""
    if not facts:return set()
    seen=set()
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names=set(z.namelist())
        for member,claims in facts.items():
            if member not in names or not claims:continue
            if z.getinfo(member).file_size>5_000_000:continue
            try:keys=obligations.labels_of(member,z.read(member))
            except Exception:continue
            if keys is None:continue
            seen.update((member,k) for k in claims if keys.count(k)==1)
    return seen


def standalone(name,value,before):
    """Only self-contained tables and drawings can be moved without link resolution."""
    ext=posixpath.splitext(name)[1].lower()
    if ext not in BODIES or not value or len(value)>4_000_000:return False
    def references(raw):
        if LINK.search(raw):return True
        lower=raw.replace(b'\\',b'/').lower()
        return any(token in lower for token in before)
    if ext in {'.xlsx','.docx'}:
        with zipfile.ZipFile(io.BytesIO(value)) as book:
            files=book.infolist()
            if sum(e.file_size for e in files)>15_000_000:return False
            for e in files:
                k=e.filename.lower()
                if any(s in k for s in ('_xmlsignatures','externallinks','embeddings/','vbaproject')):return False
                if k.endswith(('.xml','.rels')) and references(book.read(e)):return False
    elif (b'\0' in value or references(value)
          or ext=='.dxf' and re.search(rb'\b(?:XREF|IMAGE|INSERT|ACAD_REACTORS)\b',value,re.I)):
        return False
    return True


def packed(files):
    blob=issue.bundle(files)
    checks,note=typed_bundle.inspect_bytes(blob)
    actual={k:hashlib.sha256(v).hexdigest() for k,v in files.items()}
    if checks!=actual:raise ValueError('repack changed a member')
    return blob,checks,note


def remove_wrapper(blob,checks,expected,flat):
    """Return a corrected archive, or None to leave the proposal untouched."""
    if not expected or len(expected)!=len(checks) or set(expected)==set(checks):return
    if len({posixpath.basename(k) for k in checks})!=len(checks):return
    mapping={}
    prefixes=set()
    for path in checks:
        if path.startswith('/') or not briefpaths.clean(path):return
        matches=[name for name in expected if path==name or path.endswith('/'+name)]
        if len(matches)!=1:return
        mapping[path]=matches[0]
        prefix=path[:-len(matches[0])]
        if prefix:prefixes.add(prefix)
    if set(mapping.values())!=set(expected) or len(prefixes)!=1:return
    if not flat and any(k==v for k,v in mapping.items()):return
    prefix=next(iter(prefixes))
    if (prefix.count('/')!=1 or not re.fullmatch(r'[\w.-]+/',prefix)
            or prefix[:-1].lower() in {'source','sources','input','inputs','template','templates','private','draft','old'}):
        return
    before=tuple(k.encode().lower() for k in mapping if k!=mapping[k])
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        entries=z.infolist()
        if z.comment or any(e.comment or e.extra or e.flag_bits&1 for e in entries):return
        if any(e.is_dir() and not any(k.startswith(e.filename) for k in checks) for e in entries):return
        if sum(e.file_size for e in entries)>12_000_000:return
        files={mapping[k]:z.read(k) for k in mapping}
    if not all(standalone(name,v,before) for name,v in files.items()):return
    # A moved file may refer to a sibling left in place. A partial move is
    # restricted to data without any explicit references to project files.
    if any(k==v for k,v in mapping.items()):
        names=tuple(n.encode().lower() for n in files)
        if not all(standalone(k,v,names) for k,v in files.items()):return
    result=packed(files)
    required={(name,k) for name,keys in expected.items() for k in keys}
    if observed(result[0],expected)!=required:return
    return result
