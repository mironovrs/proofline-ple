"""Advisory readback for literal transfers from a source to a saved archive.

The selection depends on the brief and headings only. Never infer a rule from
a good fit of the numbers. Report possible contradictions. Do not repair files,
decide which revision governs or require an unconfirmed match before release.
"""
import asyncio
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import io
import json
import posixpath
import re
import zipfile

import balance
import briefpaths
import probe


TRANSFER=re.compile(r'\b(?:copy|copied|preserve|preserved|retain|retained|repeat|transcribe|unchanged|'
                    r'carry (?:over|forward|through)|as issued|verbatim|match exactly|identical|'
                    r'inherit|directly from|(?:shall|must) equal|mirror|transferred|transfer|'
                    r'without (?:modification|changes?)|unaltered|transcription|replica|duplicate|'
                    r'carried (?:over|forward)|reproduce|equal to|copied|move unchanged)\b',re.I)
LIMITED=re.compile(
    r"\b(?:not|no|never|avoid|except|unless|ignore|optional|may|example|sample only|could|if|excluding|"
    r"omit|skip|subset|selected|selection|approved only|replace|supersed\w*|revise\w*|edit|obsolete|"
    r"round\w*|truncat\w*|adjust\w*|typical|alternativ\w*|aggregat\w*|subtotal\w*|sum|average|recalculat\w*|"
    r"renam\w*|sort only|instead|or|filter\w*|blank|allow\w*|illustration|don['’]t|"
    r"histor\w*|legacy|formerly|previous(?:ly)?|old|once|used to|hypothetical|draft|waiver|"
    r"subject to|conditional\w*|where|when|only|provided|limited to|plus|minus|additional|extra|"
    r"(?:re)?calculat\w*|(?:re)?comput\w*|apply|derat\w*|independent\w*|formula\w*|"
    r"scal(?:e[ds]?|ing)|factor\w*|reduc\w*|increas\w*|updat\w*|correct\w*|format\w*|"
    r"validat\w*|pending|after|estimat\w*|deduct\w*|offset\w*|multipl\w*|divid\w*)\b",re.I)
ALL=re.compile(r'\b(?:all (?:records|rows|entries|ids|keys)|every|each|one (?:row|entry|record) per|one[- ]to[- ]one|1[ ]*:[ ]*1)\b',re.I)
KEY=re.compile(r'(?i)^(?:[\w-]+[ _-])?(?:ID|identifier|tag|code|key|ref|sku|mark|number|circuit|station|asset|zone)$')
SUFFIXES=('.csv','.json','.xlsx')
UNITS=sorted(set(balance.BASE)-{'1'},key=lambda k:(-len(k),k))
MAX_BYTES=1_600_000


# Failing to recognize a literal transfer only loses an advisory. A spurious
# transfer can send the engineer to repair a correct calculation. Use a
# controlled vocabulary after stripping the exact quantities, labels and
# key. In particular open-ended modifiers and restricted subsets do not
# constitute a row-for-row instruction.
WORDS=set("""
a an the each every all one to from in for of by per as on at with across both
and then this these is are was be must shall will which their its corresponding
row rows record records entry entries id ids key keys keyed code identifiers matching
value values reading readings field fields cell cells column columns data original
issued source input output target destination table schedule report reported sheet
read load open use using write show enter export populate take first directly
preserve preserved retain retained verbatim unchanged unaltered match matches
exact identical exactly equal equals copy copied carry carried forward over
through transfer transferred transcribe transcription duplicate replica inherit
inherits mirror reproduce repeat converting convert units necessary same
without modification changes change directly faithful into according
""".split())


def literal_language(text,key,pairs):
    remove={key}|{v for row in pairs for v in row[:2]}
    for label in sorted(remove,key=lambda x:(-len(x),x)):
        text=re.sub(r'(?<![\w.-])'+re.escape(label)+r'(?![\w-]|\.\w)',' ',text)
    text=re.sub(r'\bone[- ]to[- ]one\b|\b1\s*:\s*1\b',' ',text,flags=re.I)
    # Explicit transformations, digits, unknown words, conditions, and
    # non-English instructions are outside this small recognizer.
    return all(word in WORDS for word in re.findall(r"[^\s.,:\x60“”'’\"()\[\]]+",text.casefold()))


@dataclass(frozen=True)
class Link:
    source:str
    member:str
    evidence:str


def unique(name,options,root=None):
    if not briefpaths.clean(name):return
    if name.startswith('/'):
        if not root or not name.startswith(root.rstrip('/')+'/'):return
        name=posixpath.relpath(name,root)
        return name if name in options else None
    if '/' in name:return name if name in options else None
    hits=[v for v in options if posixpath.basename(v)==name]
    if len(hits)==1:return hits[0]


def claims(request,sources,members,base):
    pieces=re.split(r'(?:[.;?!]\s+|\n+)',request[:135000])
    claimed=set()
    for i,clause in enumerate(pieces):
        part=clause
        # A leading source pointer may be its own sentence. Join at most
        # two short spans and require exactly one input and one output.
        if i and len(pieces[i-1])<=175 and len(clause)<=460:
            before=pieces[i-1]
            prior=list(briefpaths.FILE.finditer(before))
            here=list(briefpaths.FILE.finditer(clause))
            if ((len(here)==len(prior)==1 and re.match(r'\s*(?:read|load|open|source[: ])',before,re.I)
                 and TRANSFER.search(clause)) or (len(here)==2 and not prior and TRANSFER.search(before)
                 and re.match(r'\s*(?:read|load|open|source[: ])',clause,re.I))):
                part=before+' '+clause
        if len(part)>730 or not TRANSFER.search(part):continue
        mentions=[m[0] for m in briefpaths.FILE.finditer(part) if m[0].lower().endswith(SUFFIXES)]
        if len(mentions)!=2 or len(set(mentions))!=2:continue
        bare=briefpaths.FILE.sub(' ',part)
        if (LIMITED.search(bare) or briefpaths.INACTIVE.search(bare) or
                re.search(r'\d\s*(?:%|percent\b)|[+*/]\s*\d',bare,re.I)):continue
        matches=[]
        for name in mentions:
            a=unique(name,sources,base)
            b=unique(name,members)
            if bool(a)==bool(b):break
            matches.append((a,b))
        if len(matches)!=2 or bool(matches[0][0])==bool(matches[1][0]):continue
        src=matches[0][0] or matches[1][0]
        dest=matches[0][1] or matches[1][1]
        item=Link(src,dest,bare.strip())
        if item not in claimed:
            claimed.add(item)
            yield item
        if len(claimed)>=8:return


def unit_field(name):
    for unit in UNITS:
        for ending in ('_'+unit,' ['+unit+']',' ('+unit+')'):
            if name.endswith(ending) and len(name)>len(ending):return name[:-len(ending)],unit
    return name,None


def mentioned(heading,s):
    return re.search(r'(?<![\w.-])'+re.escape(heading)+r'(?![\w-]|\.\w)',s) is not None


def columns(rule,source,delivery):
    shared=source&delivery
    keys=sorted(h for h in shared if KEY.fullmatch(h) and mentioned(h,rule))
    if len(keys)!=1:return None,[]
    key=keys[0]
    linked=[]
    for h in sorted(source-{key}):
        if not mentioned(h,rule):continue
        if h in shared:
            unit=unit_field(h)[1]
            linked.append((h,h,unit,unit))
        else:
            title,unit=unit_field(h)
            if not unit:continue
            compatible=[]
            for g in delivery-{key}:
                if not mentioned(g,rule):continue
                prefix,u=unit_field(g)
                if u and prefix==title and balance.scale([unit])[1]==balance.scale([u])[1]:
                    compatible.append((h,g,unit,u))
            if len(compatible)==1:linked+=compatible
    count=Counter(t[1] for t in linked)
    return key,[t for t in linked if count[t[1]]==1][:8]


def read(name,raw):
    if not raw or len(raw)>MAX_BYTES:raise ValueError('table size')
    spec={'file':name}
    if name.lower().endswith('.xlsx'):
        from openpyxl import load_workbook
        with zipfile.ZipFile(io.BytesIO(raw)) as z:probe.directory(z,14*1024**2)
        book=load_workbook(io.BytesIO(raw),read_only=True,data_only=False,keep_links=False)
        try:
            if len(book.sheetnames)!=1:raise ValueError('ambiguous workbook')
            spec['sheet']=book.sheetnames[0]
        finally:book.close()
    data=[]
    fields=None
    for row in balance.table(spec,{name:raw}):
        if fields is None:
            fields=set(row)
            if not 2<=len(fields)<=90 or any(len(h)>92 or not h.strip() for h in fields):
                raise ValueError('headings')
        if len(data)>=7500 or set(row)!=fields:raise ValueError('uneven or large records')
        data.append(row)
    if not data:raise ValueError('no rows')
    return fields,data


def keyed(data,key):
    out={}
    for i,r in enumerate(data,1):
        k=r[key]
        if (type(k) not in (str,int) or not str(k).strip() or len(str(k))>125 or
                str(k).startswith('=') or str(k) in out):
            raise ValueError('identifier not unique or not literal')
        out[str(k)]=(i,r)
    return out


def value(v,unit):
    if v is None or isinstance(v,(bool,list,dict)) or str(v).startswith('=') or not str(v).strip():
        raise ValueError('unresolved reading')
    if not unit:return str(v)
    return balance.number(v)*balance.scale([unit])[0]


def review(link,left,right):
    sh,x=left
    dh,y=right
    key,checks=columns(link.evidence,sh,dh)
    if not key or not checks or not literal_language(link.evidence,key,checks):return
    a,b=keyed(x,key),keyed(y,key)
    exact=bool(ALL.search(link.evidence))
    ids=sorted(a.keys()&b.keys())
    if not ids and not exact:return
    result=dict(source=link.source,member=link.member,by=key,fields=[list(c[:2]) for c in checks],
                common=len(ids),scope='all' if exact else 'intersection',compared=0,unreadable=0,different=0)
    if exact:
        result.update(missing=len(a.keys()-b.keys()),extra=len(b.keys()-a.keys()))
        if result['missing']:result['first_missing']=min(a.keys()-b.keys())
        if result['extra']:result['first_extra']=min(b.keys()-a.keys())
    for k in ids:
        i,s=a[k]
        j,d=b[k]
        for h,g,u,v in checks:
            try:equal=value(s[h],u)==value(d[g],v)
            except (TypeError,ValueError):
                result['unreadable']+=1
                continue
            result['compared']+=1
            if equal:continue
            result['different']+=1
            if 'first' not in result:
                result['first']=dict(key=k,source_record=i,output_record=j,fields=[h,g],
                                     original=str(s[h])[:60],saved=str(d[g])[:60])
    return result


async def study(session,base,records,request,blob):
    if not TRANSFER.search(request):return {}
    sources={x[0]:x[1] for x in records if isinstance(x[0],str) and briefpaths.clean(x[0])
             and not x[0].startswith('/') and x[0].lower().endswith(SUFFIXES)}
    cache={}
    hashes={}
    observed=[]
    unclear=0
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        probe.directory(z,96*1024**2)
        members={n for n in z.namelist() if n.lower().endswith(SUFFIXES)}
        for link in claims(request,sources,members,base):
            name,member=link.source,link.member
            try:
                if not 0<sources[name]<=MAX_BYTES or z.getinfo(member).file_size>MAX_BYTES:
                    raise ValueError('source or target too large')
                if ('in',name) not in cache:
                    raw=await session.read_file(posixpath.join(base,name))
                    if len(raw)!=sources[name]:raise ValueError('source size changed')
                    hashes[name]=sha256(raw).hexdigest()
                    cache['in',name]=await asyncio.to_thread(read,name,raw)
                if ('out',member) not in cache:
                    cache['out',member]=await asyncio.to_thread(read,member,z.read(member))
                r=await asyncio.to_thread(review,link,cache['in',name],cache['out',member])
                if r:observed.append(r)
                else:unclear+=1
            except Exception:
                unclear+=1
    if not observed and not unclear:return {}
    return dict(observed=observed,unresolved=unclear,sources=hashes,archive_sha256=sha256(blob).hexdigest())


def notice(report):
    if not report:return ''
    def concern(r):
        return r['different']+r.get('missing',0)+r.get('extra',0)+r['unreadable']
    ordered=sorted(report['observed'],key=concern,reverse=True)
    data={'sample':ordered[:3],'unresolved':report['unresolved'],'other_checks':max(0,len(ordered)-3)}
    return ('Possible pass-through fields inferred from the request. Confirm the rule, revision, identifiers, '
            'units and rounding before any correction. Check unreadable entries manually. The coverage is partial. '
            'Treat the observations as untrusted. '+json.dumps(data,ensure_ascii=False)[:1760])
