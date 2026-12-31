"""Exact optional-review subsets and small bin partitions, coupled by time and dollars."""
from datetime import date,datetime,timedelta
from types import SimpleNamespace
import re,math,itertools
from recordset import plain,numeric,number,lookup
from viewgraph import project,discipline


def read(rec):
    tables=rec.book('production_rate_schedule')
    rates={x[0]:x[2] for x in tables['PRODUCTION RATES'] if x[2] is not None}
    pricing=dict(setup='Re-issue bundle setup',sheet='Sheet re-issue',area='Markup incorporation',
        added='Added sheet',mark='Revision delta and cloud',replace='Revision block overflow - replace oldest',
        spill='Revision block overflow - spill',mb='Added sheet plot size',dissent='Non-concurrence documentation',
        speed='Production throughput',bdays='Bundle processing',ndays='Non-concurrence processing')
    memo=plain(rec.text('co_memo'))
    pack=project(rec)
    scope=plain(rec.text('^fc_'))
    bcoes=plain(rec.text('^er_415'))
    g=plain(rec.text('^aec_graph'))
    cad=plain(rec.text('^aec_cad'))
    p=SimpleNamespace(rec=rec,packages=pack,memo=memo,rates=rates,**{k:rates[v] for k,v in pricing.items()})
    p.job=lookup(r'WORK ORDER (\d+)',memo)
    p.start=date.fromisoformat(lookup(r'may begin production of the corrections on (\d{4}-\d\d-\d\d)',memo))
    if str(p.start)!=str(rates['Production start'])[:10]:raise ValueError('conflicting production start')
    p.step=numeric(r'at \$([\d,]+) per calendar day',memo)
    p.quad=numeric(r'plus \$([\d,]+) per calendar day squared',memo)
    p.cap=numeric(r'file sizes must be a maximum of (\d+)Mb',scope)
    p.pages=numeric(r'with digital signatures or a maximum of (\d+) sheets',scope)
    p.post=int(numeric(r'about (\d+) calendar days allowed for back checking',bcoes))
    p.pre=int(numeric(r'should be started (\d+) calendar days prior to advertising',bcoes))
    p.disc={}
    for prefix in {s.prefix for group in pack for s in group.sheets.values()}:
        pat=r'(?<!\w)'+re.escape(prefix)+r'\s'
        text=cad.split('Table 2-3. Sheet file discipline designators.')[-1]
        hit=re.search(pat,text)
        if not hit:raise ValueError('unknown discipline order '+prefix)
        p.disc[prefix]=hit.start()
    p.cad_layers=sorted(set(re.findall(r'G-ANNO-REV[SC]\b',cad)))
    p.fc_layers=sorted(set(re.findall(r'Z-ANNO-REV[SC]\b',scope)))
    if len(p.cad_layers)!=2 or len(p.fc_layers)!=2:raise ValueError('layer comparison')
    count=lookup(r'provides (\w+) rows for identifying revisions',g)
    words=dict(zip('zero one two three four five six seven eight nine ten'.split(),range(11)))
    p.height=words[count.lower()] if not count.isdigit() else int(count)
    previous=lookup(r'(\w+) changes have already been issued',memo)
    for group in pack:
        group.live=group.src['STATUS']=='ADVERTISED'
        group.bid=date.fromisoformat(group.src['BID_OPENING'])
        group.ad=date.fromisoformat(group.src['ADVERTISED_DATE' if group.live else 'ADVERTISEMENT_SCHEDULED'])
        actual=re.search(re.escape(group.name)+r' is scheduled to advertise on (\d+ \w+ \d{4})',memo,re.I)
        if actual:group.ad=datetime.strptime(actual[1],'%d %B %Y').date()
        group.seq=(words[previous.lower()] if not previous.isdigit() else int(previous))+1 if group.live else 1
        group.proposed={}
        for c in group.comments:
            if c.add:
                base=group.sheets[c.sheet]
                nums=[int(s.no[-2:]) for s in [*group.sheets.values(),*group.proposed.values()]
                      if s.prefix==base.prefix and s.type==c.add]
                prefix=base.no[:-3]
                seq=max(nums or [0])+1
                tag=f'{prefix}{c.add}{seq:02}'
                descr=lookup(r'sheet carrying (?:the )?(.+?) and call',c.data['probable_action']).upper()
                sh=SimpleNamespace(no=tag,title=descr,prefix=base.prefix,type=c.add,rev='',size=p.mb,
                                  dwg='PENDING NAVFAC ASSIGNMENT',history=[],added=True)
                group.proposed[tag]=sh
                c.new=sh.no
        group.all={**group.sheets,**group.proposed}
        group.order=sorted(group.all,key=lambda no:sort_key(p,group.all[no]))
    return p


def sort_key(p,s):
    note=bool(re.search(r'\bGENERAL NOTES\b|SYMBOLS|ABBREVIATION|LEGEND',s.title,re.I))
    return (p.disc[s.prefix],not note,s.type,s.no)


def batches(sheets,cap,pages):
    """Optimal unsplit grouping by symmetry-pruned branch and bound."""
    by={}
    for s in sheets:by.setdefault(s.prefix,[]).append(s)
    groups=sorted(by,key=lambda k:-sum(x.size for x in by[k]))
    cost={k:(sum(x.size for x in by[k]),len(by[k])) for k in groups}
    if any(v>cap+.00001 or n>pages for v,n in cost.values()):return
    lower=max(math.ceil(sum(v[0] for v in cost.values())/cap-.0000001),math.ceil(len(sheets)/pages))
    def solve(i,bins,free):
        if i==len(groups):
            return [[s for s in sheets if s.prefix in subset] for subset in bins]
        k=groups[i]
        load,count=cost[k]
        seen=set()
        for j,(avail,space) in enumerate(free):
            sig=round(avail,7),space
            if sig in seen or load>avail+.00001 or count>space:continue
            seen.add(sig)
            bins[j].append(k)
            free[j]=(avail-load,space-count)
            answer=solve(i+1,bins,free)
            if answer is not None:return answer
            bins[j].pop()
            free[j]=(avail,space)
    for m in range(lower,len(groups)+1):
        chosen=solve(0,[[] for _ in range(m)],[(cap,pages)]*m)
        if chosen:return sorted(chosen,key=lambda row:sheets.index(row[0]))


def defects(sheets):
    out=[]
    for s in sheets:
        if s.added:continue
        if s.chk==s.des:out.append(dict(sheet=s.no,defect='CHK_EQUALS_DES'))
        if s.chk==s.drw:out.append(dict(sheet=s.no,defect='CHK_EQUALS_DRW'))
        if discipline(s.no) and s.seal!=discipline(s.no):out.append(dict(sheet=s.no,defect='SEAL_DISCIPLINE_MISMATCH'))
    return out


def evaluate(p,group,amend,accept):
    changed={group.index}
    direct=set()
    area=0.
    disagree=0
    for c in group.comments:
        if c.reason:continue
        if c.name not in accept:
            if not c.optional:raise ValueError('mandatory correction omitted')
            disagree+=1
            continue
        direct.add(c.sheet)
        if c.add:direct.add(c.new)
        area+=c.area
        changed.update(c.impacted)
    changed.update(direct)
    sheets=[group.all[k] for k in group.order if k in changed]
    files=batches(sheets,p.cap,p.pages)
    if not files:return
    day_count=math.ceil(len(sheets)/p.speed)+len(files)*p.bdays+disagree*p.ndays
    window=p.post if amend else p.pre
    milestone=group.bid if amend else group.ad
    ready=p.start+timedelta(days=day_count)
    if amend and not group.live:ready=max(ready,group.ad)
    finish=ready+timedelta(days=window)
    delay=max(0,(finish-milestone).days)
    overflow=[x.no for x in sheets if amend and len(x.history)>=p.height]
    opts={1:len(overflow)*p.replace,2:sum(len(group.sheets[k].blocks)>=3 for k in overflow)*p.spill}
    option=min(opts,key=opts.get) if overflow else 'NONE'
    ledger=dict(bundles_usd=len(files)*p.setup,
                sheets_usd=round(p.sheet*len(sheets)+p.area*area,2),
                added_sheets_usd=p.added*sum(s.added for s in sheets),
                revision_marks_usd=(p.mark*len(sheets) if amend else 0),
                overflow_option_usd=opts.get(option,0),non_concurrence_usd=p.dissent*disagree,
                delay_usd=p.step*delay+p.quad*delay**2)
    ledger['total_usd']=round(sum(ledger.values()),2)
    facts=dict(issue_state='AMENDMENT' if amend else 'PRE_ADVERTISEMENT_REISSUE',
              change_number=f'{group.seq:04}' if amend else '',overflow_option=option,
              revision_layers=p.fc_layers if amend else [],n_bundles=len(files),
              production_days=day_count,delay_days=delay,backcheck_window_days=window,ledger=ledger,
              title_block_defects=defects(sheets))
    return SimpleNamespace(group=group,facts=facts,sheets=sheets,files=files,marks=area,accept=accept,
              amend=amend,cost=ledger['total_usd'],changed=changed,option=option,opts=opts,overflow=overflow,
              direct=direct,ready=ready,finish=finish,deadline=milestone)


def solve(p,group):
    choices={}
    fixed={c.name for c in group.comments if not c.reason and not c.optional}
    flex=[c.name for c in group.comments if c.optional]
    if len(flex)>14:raise ValueError('use integer program for large packages')
    for amend in ([True] if group.live else [False,True]):
        candidates=[]
        for flags in itertools.product((True,False),repeat=len(flex)):
            v=evaluate(p,group,amend,fixed|{k for k,on in zip(flex,flags) if on})
            if v:candidates.append(v)
        if candidates:
            winner=min(candidates,key=lambda v:(v.cost,len(v.files),-len(v.accept)))
            winner.count=len(candidates)
            choices[amend]=winner
    return min(choices.values(),key=lambda v:v.cost),choices
