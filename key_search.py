"""Literal engineering identifiers on top of lexical retrieval.

An equipment ID, drawing ID or clause number is often lost by tokenization.
Rank complete matched keys first, prefer explicitly issued records over held
records at the same coverage, and quote the original lines near the match.
Never substitute a near miss for a missing ID. The caller reports misses
alongside contextual excerpts. This does not constitute a revision check.
"""
from collections import Counter,defaultdict
from pathlib import PurePosixPath
import asyncio
import hashlib
import re
import time
import document_status
import evidence


FOLD=str.maketrans({ch:'-' for ch in '‐‑‒–—−'}|{'\xa0':' '})
CODE=re.compile(
    r'(?<![A-Za-z0-9])(?:'
    r'(?:[A-Za-z]{1,6}(?:[ \t]{0,3}-[ \t]{0,3}|#)?|[A-Z]{1,6}[ \t]{1,3})'
    r'\d{1,6}[A-Za-z]{0,2}(?:[-.]\d{1,5}[A-Za-z]?){0,3}'
    r'|\d{1,4}(?:\.\d{1,4}){2,6}[A-Za-z]?'
    r')(?![A-Za-z0-9]|[-.]\d)')
LIST=re.compile(r'(?i)transmittal|(?:document|issue|revision|file)[ _-]?(?:index|sheet|log|register)')


def spans(text):
    """Fold typographical dashes only. Preserve padding, suffixes and separators."""
    for match in CODE.finditer(text.translate(FOLD)):
        name=re.sub(r'[ \t]*-[ \t]*','-',match[0])
        yield ' '.join(name.upper().split()),match.start(),match.end()


def labels(question):
    return tuple(dict.fromkeys(k for k,_,_ in spans(question[:2000])))[:10]


def statuses(index,inventory=(),complete=None):
    # Accept a compact, single-block issue list. Never interpret a segment torn
    # out of a longer index as a complete list. Unknown sources stay in view.
    by_ref=defaultdict(list)
    for p in index.items:
        if LIST.search(p.title):by_ref[p.ref].append(p.data)
    names=Counter(index.titles.values())
    cards=[]
    for ref,name in index.titles.items():
        if names[name]>1:continue
        texts=by_ref.get(ref,())
        body=texts[0] if len(texts)==1 and len(texts[0])<1440 else ''
        if complete is not None:body=complete.get(name,'')
        # A digest of the excerpt is only for matching this retrieval.
        # Do not reuse it in a delivery or revision certificate.
        cards.append(dict(file=name,text=body,sha256=hashlib.sha256(body.encode()).hexdigest(),ref=ref))
    if not by_ref:return {}
    result={}
    refs={v:k for k,v in index.titles.items()}
    for card in document_status.hints(cards,inventory):
        if not card.get('issue_lists'):continue
        sources=', '.join(refs[name] for name,_ in card['_issue_stamps'])
        state=-1 if card.get('_check_issue') else 1
        note=('Held or ambiguous' if state<0 else 'Listed as issued or approved')
        result[card['ref']]=state,note+' in '+sources+'. Confirm scope.'
    return result


def excerpt(data,positions,width):
    """Select a bounded span covering the most distinct keys, then preserve whole lines."""
    if len(data)<=width:return data
    if width<8:return ''
    width-=4
    if not positions:return data[:width].rstrip()+' …'
    best=None
    unique=Counter()
    left=0
    for i,(key,x,y) in enumerate(positions):
        unique[key]+=1
        while left<i and positions[left][1]<y-width:
            first=positions[left][0]
            unique[first]-=1
            if not unique[first]:del unique[first]
            left+=1
        a=positions[left][1]
        cand=(len(unique),-(y-a),-a,a,y)
        if best is None or cand>best:best=cand
    _,_,_,a,b=best
    start=max(0,min(a-(width-b+a)//3,len(data)-width))
    end=start+width
    line=data.find('\n',start,a)
    if line!=-1 and start:start=line+1
    line=data.rfind('\n',b,end)
    if line!=-1 and end<len(data):end=line
    return ('… ' if start else '')+data[start:end].strip()+(' …' if end<len(data) else '')


def search(index,question,limit=11800,hints=None):
    """Return bounded text and missing literal keys from this cached subset."""
    wanted=labels(question)
    if not wanted:return index.search(question,limit),()
    docs=index.items
    hints=hints or {}
    pages=[p.title+' '+p.location for p in docs]
    lexical=evidence.rank(question,[t+' '+p.data for t,p in zip(pages,docs)])
    wanted_set=set(wanted)
    seen=set()
    ranked=[]
    for p,title,bm in zip(docs,pages,lexical):
        positions=[x for x in spans(p.data) if x[0] in wanted_set]
        body={k for k,_,_ in positions}
        hits=body|{k for k,_,_ in spans(title) if k in wanted_set}
        if not hits:continue
        state,note=hints.get(p.ref,(0,''))
        seen.update(hits)
        ranked.append((p,positions,hits,state,note,bm,len(body)))
    missing=tuple(k for k in wanted if k not in seen)
    if not ranked:
        return index.search(question,limit),missing
    # Select a short prefix greedily. A tag missing from selected evidence
    # receives priority over repeated material from a long schedule.
    result=[]
    left=limit
    shown=set()
    counts=Counter()
    while ranked and left>90 and len(result)<32:
        def score(t):
            p,_,hits,state,_,bm,body=t
            return len(hits-shown),len(hits),state,body,bm/(1+.55*counts[p.ref]),-p.pos
        pos=max(range(len(ranked)),key=lambda i:score(ranked[i]))
        p,positions,hits,_,note,_,_=ranked.pop(pos)
        header=f'[{p.ref}] {p.title} · {p.location}\n'+(note+'\n' if note else '')
        width=min(1500,left-len(header))
        if width<58:continue
        passage=excerpt(p.data,positions,width)
        if not passage:continue
        result.append(header+passage)
        shown.update(hits)
        counts[p.ref]+=1
        left-=len(result[-1])+2
    return '\n\n'.join(result),missing


def report(index,query,limit,hints=None):
    text,absent=search(index,query,limit,hints)
    if not text:return 'No supported text. Try visual inspection or task tools.'
    if absent:
        return ('No exact match for '+', '.join(absent)[:300]+
                ' in the indexed text. Check the original spelling, table or drawing. '
                'Other excerpts below are context only.\n'+text)
    return text


class Shelf:
    """Append records to one read-only inventory. Never renumber earlier citations."""
    def __init__(self,records,base):
        self.base=base
        self.records=records
        self.index=evidence.Index()
        self.seen=set()
        self.images=0
        self.complete={}
        self.files=[self.title(f) for f in records.items]

    def title(self,f):
        return PurePosixPath(f.path).relative_to(self.base).as_posix()

    def candidates(self,query,prompt):
        files=evidence.selection(self.records,prompt)
        needles=set(labels(query))
        def key(f):
            title=self.title(f)
            exact=f.name.casefold() in query.casefold()
            overlap=len(needles.intersection(k for k,_,_ in spans(title)))
            listing=bool(LIST.search(title))
            return -int(exact),-overlap,-int(listing)
        return sorted([f for f in files if f.path not in self.seen],key=key)

    async def lookup(self,session,query):
        cold=not self.seen
        prompt=(query+' '+session.instruction) if cold else query
        cap=45000000 if cold else 62000000
        deadline=time.monotonic()+(75 if cold else 20)
        quota=min(30 if cold else 8,55-len(self.seen))
        if quota>0:
            candidates=self.candidates(query,prompt)
            for f in candidates:
                if quota<=0 or time.monotonic()>=deadline:break
                if self.index.bytes+f.size>cap:continue
                if re.search(r'\.(?:jpg|jpeg|png)$',f.name,re.I):
                    if self.images>=7:continue
                    self.images+=1
                self.seen.add(f.path)
                quota-=1
                title=self.title(f)
                try:
                    raw=await session.read_file(f.path)
                    if len(raw)!=f.size:raise ValueError('incomplete')
                    self.index.bytes+=len(raw)
                    ref=await asyncio.to_thread(self.index.read,f,raw,title)
                    if (ref and LIST.search(title) and f.size<=100000
                            and PurePosixPath(title).suffix.lower() in {'.csv','.tsv','.txt','.md'}):
                        try:self.complete[title]=raw.decode('utf-8-sig')
                        except UnicodeDecodeError:pass
                except Exception as exc:self.index.errors.append((title,type(exc).__name__))
        idx=self.index
        hints=statuses(idx,self.files,self.complete)
        result=await asyncio.to_thread(report,idx,query,11800,hints)
        return (f'Indexed {len(idx.titles)} readable records from {len(self.files)} inventory entries. '
                'Partial cached text. A new search can add records. Verify scope, status and any edits '
                'from the original. Tags refer only to this folder.\n'+idx.catalog(2700)+
                '\n'+result+'\nIssues '+str(idx.errors[:6])[:380])
