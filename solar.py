"""Connect interconnection decisions to the as-of date and the controlling evidence."""
from datetime import datetime,timedelta
from types import SimpleNamespace
import re
import collections
from office import Memo,Grid
from recordset import plain,lookup,numeric,number,workbook


def cutoff(ins):
    match=re.search(r'(?:as (?:they |it )?stands? at|as of|as at|on the record at)\s+(\d\d/\d\d/\d{4})',ins,re.I)
    if not match:match=re.search(r'(\d\d/\d\d/\d{4})',ins)
    return datetime.strptime(match[1],'%m/%d/%Y')


def profile(raw,asof,feeder,lo,hi):
    import loadwindow
    w=workbook(raw)
    try:
        candidates=[s for s in w if re.search('Interval',s.title,re.I)]
        if len(candidates)!=1:raise ValueError('ambiguous interval table')
        table=candidates[0]
        if (table.max_row or 0)>200000 or (table.max_column or 0)>18:raise ValueError('unsupported interval matrix')
        return loadwindow.profile(table.iter_rows(values_only=True),asof,feeder,lo,hi)
    finally:w.close()


def supplemental(rec,ins):
    import loadwindow,math
    prior=rec.one(r'Screening_Memo.*\.docx')
    raw=plain(rec.text(prior))
    standard=rec.one('^SRP-')
    rules=plain(rec.text(standard))
    date=cutoff(ins)
    signature=date.strftime('%m/%d/%Y')
    project=lookup(r'Project \| (.*?) Requested capacity',raw)
    company=lookup(r'Applicant \| (.*?) Project \|',raw)
    mw=numeric(r'Requested capacity \| ([\d.]+)\s*MW',raw)
    feeder=lookup(r'Point of interconnection \| Feeder ([\w-]+)',raw)
    ami=rec.one(feeder+'_AMI_')
    ref=lookup(r'Doc no\. \| Rev \| Date \| Owner (\S+)',raw)
    revision=lookup(re.escape(ref)+r' \| (v\d+) \|',raw)
    old=numeric(r'Feeder minimum load identified \| ([\d.]+) MW',raw)
    name=lookup(r'To: (.+?) From:',raw)
    window=lookup(r'Data window \| (\d\d/\d\d/\d{4}\s*[-–—]\s*\d\d/\d\d/\d{4})',raw)
    cadence=lookup(r'Interval cadence \| (?:[A-Za-z-]+ )?\(?(\d+)\)?\s*min',raw)
    hours=re.search(r'daytime window (\d+):(\d+)\s*[-–—]\s*(\d+):(\d+)',rules,re.I)
    a,b,c,d=map(int,hours.groups())
    r=profile(rec.raw(ami),date,feeder,60*a+b,60*c+d)
    kw,t,i=r.day
    other,u,o=r.all_hours
    passed,headroom,ratio=loadwindow.decision(mw,kw)
    m=Memo('Supplemental review • revised determination',project+'   /   '+feeder,
       [('To',name),('From','Interconnection Studies • reviewing engineer'),
        ('Record date',signature),('Applicant',company),('Application',project+' • '+feeder+f' • {mw:g} MW solar'),
        ('Control',ref+' • v'+str(int(revision[1:])+1)+' • supersedes '+ref+' '+revision)])
    a1=m.cite(standard.name)
    a2=m.cite(prior.name)
    a3=m.cite(ami.name)
    mapdoc=rec.one('Hosting_Capacity')
    a4=m.cite(mapdoc.name)
    mapline=next((x for x in rec.text(mapdoc).splitlines() if x.startswith(feeder+'|') and 'kV' in x),'')
    statutory=lookup(r'\b(SRP-\d+ Rev \d+)\b',rules)
    if not all(re.search(s,rules,re.I) for s in (
            r'fifteen.minute intervals',r'twelve \(12\) calendar months',r'100%.of.minimum.load',
            r'five \(5\) business days',r'87[.]5%',r'twenty.four \(24\) months',r'DPS-07')):
        raise ValueError('recheck screening revision and thresholds')
    status='PASS' if passed else 'FAIL'
    app_ids=set(re.findall(r'\bPXA-\d{4}-\d+\b',raw))
    entries=[]
    for pattern in ['Active_Queue_Report','On_Hold_Queue_Report','Existing_DER_Register','SIS_Backlog']:
        q=rec.one(pattern)
        text=rec.text(q)
        lines=[s for s in text.splitlines() if project.casefold() in s.casefold() or feeder in s]
        for s in lines:
            if project.casefold() in s.casefold():app_ids.update(re.findall(r'\bPXA-\d{4}-\d+\b',s))
        entries.append((m.cite(q.name),len(lines)))
    if len(app_ids)==1:m.meta.append(('Application ID',next(iter(app_ids))))
    else:m.meta.append(('Application ID','No unique PXA number in the linked records. Confirm against intake before filing.'))
    action=('Advance without a Study Agreement on Screen D. Withdraw any study referral or hold based solely '
            'on this comparison. Return to Interconnection Studies to verify the remaining screens before '
            'applicant correspondence.' if passed else
            'Advance to a Study Agreement on Screen D. Scope the low-load limitation explicitly.')
    m.decision=(f'Screen D {status}. {mw:g} MW requested versus {kw/1000:g} MW daytime minimum '
                f'({headroom/1000:+.3f} MW margin). '+action)
    outside=not (60*a+b<=60*u.hour+u.minute<60*c+d)
    compare=('This matches the minimum in the earlier memo. ' if math.isclose(old*1000,other) else
             'This differs from the minimum cited in the earlier memo. ')
    exclusion=(', '.join(f'{k} {v}' for k,v in sorted(r.within.items())) if r.within else 'none recorded')
    report=(f'Operational flags in the entire reviewed period cover {sum(r.events.values()):,} starts.'
            if r.event_column else
            'The export contains no separate active event flags. Confirm against operations records at release.')
    window_text=('Use the latest twelve complete calendar months' if r.latest_year else
                 'The annual export is incomplete. Use the longest contiguous run of complete local days provided')
    ratio_text=(f'{mw*1000:,.0f} kW / {kw:,.0f} kW = {ratio:.2f}%, against 100%.' if ratio is not None
                else 'The denominator is nonpositive. Compare capacities directly and investigate possible reverse flow.')
    m.add('Correction of the countersigned record',
        f'{statutory} §§4–6 {a1} requires recomputation and supersession where the determinations differ. '
        f'The countersignature on {ref} {revision} {a2} does not preserve an inconsistent screen. '
        f'Its parameter table used {window}, {cadence}-minute intervals and {old:g} MW. '
        f'Compare its cadence and calendar endpoints with the required period below. '
        f'The lowest eligible all-hours reading is {other/1000:g} MW at {u:%Y-%m-%d %H:%M} local, row {o}. '
        +compare+('This start is outside the solar window. ' if outside else 'This start is in the solar window. ')+
        'The available series alone cannot establish how the earlier reviewer computed that value. '
        'Preserve the original fast-track record.')
    m.add('Independent interval worksheet',
        f'Use the warehouse feeder aggregate for {feeder} {a3}, AMI Interval Load, source column B in kW. '
        f'{window_text}, {r.start:%m/%d/%Y} through {r.end-timedelta(days=1):%m/%d/%Y} '
        f'({(r.end-r.start).days} days). All {r.full:,} starts are unique, continuous and aligned to 15 minutes. '
        f'Select local interval starts in [{hours[1]}:{hours[2]}, {hours[3]}:{hours[4]}). '
        f'Evaluate {r.count:,} observations covering {r.day_count} operating days. '
        f'Excluded {r.excluded} in-window observations for outage, transfer or planned switching ({exclusion}). '+report,
        Grid(['Statistic','kW','Local start','Source row'],
            [['Daytime minimum',kw,f'{t:%Y-%m-%d %H:%M}',i],['All hours, diagnostic',other,f'{u:%Y-%m-%d %H:%M}',o]],
            (1.85,.85,2.18,1.14),(1,3)),
        f'Screen D uses the daytime interval minimum. {ratio_text} '
        f'The minimum occurs {r.ties} time'+('s' if r.ties!=1 else '')+'. '
        'Recomputing the minimum day by day reproduces the governing timestamp, value and row. '
        f'Including the start at {hours[3]}:{hours[4]} would give {r.inclusive:,} observations '
        f'and a minimum of {r.closed[0]:,.0f} kW. This sensitivity would '
        +('preserve' if loadwindow.decision(mw,r.closed[0])[0]==passed else 'reverse')+' the determination.',
        Grid(['Calendar month','Included starts','Minimum kW'],r.month,(2.3,1.86,1.86),(1,2)))
    track=' '.join(k for k,n in entries)
    mapped=(f'The published {mapline.split("|")[3]} MW hosting value {a4} is an older planning snapshot, '
            if mapline else f'The hosting map {a4} is historical, ')
    m.add('Scope boundary and disposition controls',
       f'{statutory} §3 orders A through E {a1}. This replaces the specific D determination. '
       'No inference of an A, B, C or E pass or failure follows from D. '
       +mapped+'and cannot substitute for interval demand or a current queue calculation.',
       Grid(['Check','Disposition','Evidence still required'],
           [['A • penetration','Unresolved',f'Existing, queued and requested capacity plus feeder threshold. '
              f'Queue, existing DER and study extracts {track} return {sum(n for _,n in entries)} direct feeder or project matches. Missing data cannot establish zero.'],
            ['B • voltage and flicker','Unresolved','Planning study within 24 months or impedance-based rise calculation.'],
            ['C • fault duty','Unresolved','Device duty at or below 87.5% and DPS-07 coordination margins.'],
            ['D • solar',status,f'{kw:,.0f} kW minimum. See interval worksheet.'],
            ['E • reverse power','Unresolved','Transformer reverse capability, aggregate injection and in-service settings.']],
           (1.37,1.02,3.83)),
       'Interconnection Studies must flag the prior signed memo as superseded, preserve it and add the '
       f'cross-reference to this revision on its cover. File this replacement against the verified '
       'application within five business days of completion under §6. Confirm the current equipment '
       'list and remaining protection and telemetry requirements. This correction grants no permission to operate.',
       'Reviewing engineer signature  __________________________    Date  ____________')
    # This is a closed numerical correction. A second unstructured explanation
    # can reverse the meaning of the all-hours and required window statistics.
    m.fixed_review=True
    return m


def cel(rec,date):
    editions=[]
    for f in rec.matches(r'^CEL-\d+.*xlsx'):
        book=rec.book(f)
        front=plain(str(book.get('Front Matter',[])[:6]))
        edition=lookup(r'(CEL-\d{4}-Q\d)',f.name)
        found=re.search(r'(?:Published|Effective date).{1,8}?(\d\d/\d\d/\d{4})',front,re.I)
        if found:entry=datetime.strptime(found[1],'%m/%d/%Y')
        else:
            year,quarter=map(int,re.search(r'(\d{4})-Q(\d)',edition).groups())
            entry=datetime(year,quarter*3-2,1)
        if entry>date:continue
        rows={}
        for sheet in ('Inverters','Power Control Systems'):
            for i,r in enumerate(book.get(sheet,[])[1:],2):
                if len(r)>1 and r[1]:rows[r[1]]=(sheet,i,r[0],r[1])
        editions.append(SimpleNamespace(date=entry,edition=edition,rows=rows,name=f.name,front=front))
    return sorted(editions,key=lambda e:e.date,reverse=True)


def site_data(rec,ins):
    today=cutoff(ins)
    current,*old=cel(rec,today)
    sites=[]
    for q in rec.matches('^Checklist_'):
        s=plain(rec.text(q))
        title=lookup(r'(?:Site name:?|Facility:) ([A-Z][\w ’-]{2,68}? Array)\b',s)
        model=lookup(r'Inverter model(?: \([^)]*\))?:? (.+? [A-Z]{2,6}-[\d\w-]+)\b',s)
        code=model.split()[-1]
        ids=re.findall(r'PXA-\d{4}-\d+',s)
        tele_pending=bool(re.search(r'RTU.{0,63}(?:pending|awaiting|not allocated|not yet|allocation)|'
                                     r'pending.{0,40}RTU|telemetry.{0,115}pending',s,re.I))
        live=not tele_pending and bool(re.search(r'live telemetry.{0,66}pass|verified end.to.end with SOC',s,re.I))
        sites.append(SimpleNamespace(name=title,path=q.name,cover=model,code=code,text=s,
              application=ids[0] if ids else '',live=live,scope=True,note='',source=''))
    return sites,current,old


def listed(site,current):
    row=current.rows.get(site.code)
    if row and row[2].casefold() not in site.cover.casefold():return
    return row


def test_scope(rec,ins,sites,current,old,control=''):
    m=Memo('Municipal generation • commissioning decision',
        'Test scope, scheduling and operations release',
        [('To','Standards Engineering and Commissioning'),('From','DER Program Office'),
         ('As of',cutoff(ins).strftime('%m/%d/%Y')),('Control',current.edition+f' • published {current.date:%m/%d/%Y}')])
    rule=m.cite(rec.one('^Witness_Test').name)
    celref=m.cite(current.name)
    dis=m.cite(rec.one('^DIS-01').name)
    tele=m.cite(rec.one('^TCS-02').name)
    included=[q for q in sites if q.scope]
    unlisted=[q for q in included if not listed(q,current)]
    m.decision=(f'{len(included)} of {len(sites)} checklists remain under consideration. '
       f'{len(unlisted)} require an on-site witness test on the installed-model record. '
       'No array can be put on the SOC release list on checklist marks alone.')
    m.add('Control of the batch',control or 'Provisional checklist register. Reconcile against current case and commissioning wiki before issue.',
        f'ENG-PRC-014 Rev 3 §§3 and 4.1 {rule} requires the CEL body at the actual waiver date. '
        f'Use {current.edition} {celref}, which supersedes {old[0].edition if old else "the previous list"}. '
        'Front matter and cross-references have no listing effect. A tick, a UL reference or a '
        'pre-marked batch disposition cannot establish eligibility. Recheck for republication at signature. '
        'Confirm the exact make, model, firmware family and every protective device. '
        'Only Standards Engineering may decide and sign a waiver.')
    grid=[]
    for q in sites:
        src=m.cite(q.path)
        entry=listed(q,current)
        q.ref=src
        if entry:
            status=f'Carried • {entry[0]} row {entry[1]}'
        else:
            prior=[e.edition+' '+e.rows[q.code][0]+' row '+str(e.rows[q.code][1])+' '+m.cite(e.name)
                   for e in old if q.code in e.rows]
            status='Not carried • '+(', '.join(prior)+' only' if prior else 'no matching body row')
        grid.append([q.name+' '+q.application+' '+src,q.cover,status if q.scope else 'Outside batch',
            ('Witness required' if not entry else 'Refer for signed disposition') if q.scope else 'No scheduling item'])
    m.add('Installed equipment against the operative body',
          Grid(['Facility and record','Installed model','Current CEL','Action'],grid,(1.89,1.31,1.63,1.36)))
    for q in sites:
        if q.note:m.add(q.name+' • evidence priority',q.note+' '+q.source)
    for q in unlisted:
        m.add(q.name+' • on-site test required',
         f'{q.cover} {q.ref} is absent from {current.edition} {celref}. Correct the checklist and '
         f'schedule with the customer or commissioning agent at the earliest mutually available '
         f'construction-complete date with a utility witness. No pre-marked exemption. ENG-PRC-014 '
         f'§§3, 4.1–4.3 {rule} requires the following minimum IEEE 1547.1 tests before operation.',
         Grid(['Work','Evidence to retain'],
            [['Protective functions','Apply over/under voltage and frequency deviations. Record actual pickup, trip time, cessation, reset and reconnect against approved settings.'],
             ['Anti-islanding','Simulate loss of grid under the approved test plan. Verify cessation time and inhibit unintended re-energization.'],
             ['Ride-through','Verify voltage and frequency ride-through for the approved profile. Record applied levels, durations and response.']],
            (1.65,4.52)),
         f'§4.2 invokes DIS-01 Rev 4 §6 {dis}. That section addresses monitoring, so obtain the approved '
         'test settings and ride-through profile from Standards Engineering before testing. Do not '
         'infer trip limits from the monitoring section or accept prior checklist marks in lieu of observation.',
         'The customer or qualified commissioning agent provides the plan, qualified operators and '
         'calibrated instruments. The utility witness engineer observes, records, and dispositions each point. '
         'The commissioning coordinator must file the completed checklist with exact CEL references or absence, '
         'conformance or factory evidence, correspondence, plan, instrument IDs and calibration evidence, actual '
         'measurements, point-by-point pass/fail, witness signature and date in the interconnection record. '
         'A missed slot leaves PTO on hold. No conditional or post-PTO witnessing.')
    m.add('Operations release control',
         f'DIS-01 §6 {dis} and TCS-02 §5 {tele} require live telemetry to the System Operations Center. '
         f'ENG-PRC-014 §4.3 {rule} also requires a signed witness disposition or a signed, supported '
         'Standards Engineering waiver in the commissioning record. First obtain both the applicable '
         'disposition and telemetry confirmation, then request SOC release.',
         Grid(['Site','Live telemetry on checklist','Release decision'],
           [[q.name+' '+q.ref,'Shown • reconfirm with SOC' if q.live else 'Pending or unverified',
             'Hold for signed witness result' if not listed(q,current) else 'Hold for signed waiver or witnessed result']
             for q in included],(2.04,1.82,2.38)))
    return m


def amount_mw(s):
    v,u=re.search(r'([\d.,]+)\s*(kW|MW)',str(s),re.I).groups()
    return number(v)*(.001 if u.lower()=='kw' else 1.)


def request(rec,ins):
    today=cutoff(ins)
    request=rec.one('PreApp_Request')
    msg=plain(rec.text(request))
    map_ref=rec.one('Hosting_Capacity_Map')
    queue=rec.one('Active_Queue_Report')
    feeder=lookup(r'Feeder ([A-Z]+-\d+)',msg)
    study=rec.one(feeder+'_Planning_Study')
    maptext=plain(rec.text(map_ref))
    book=rec.book(map_ref)
    memo=plain(rec.text(study))
    pub=datetime.strptime(lookup(r'Published\|(\d\d/\d\d/\d{4})',maptext),'%m/%d/%Y')
    study_ref=lookup(r'Doc no\. ([\w-]+)',memo)
    studied=datetime.strptime(lookup(r'Rev \d+ · Date (\d\d/\d\d/\d{4})',memo),'%m/%d/%Y')
    if not pub<studied<today:raise ValueError('publication cutoff')
    prior=numeric(r'Interim available capacity:.+?= ([\d.]+) MW',memo)
    company=lookup(r'From: (.+?) Subject:',msg)
    signed=lookup(r'Date signed: (\S+)',msg)
    title=lookup(r'Project name \(working\) (.+?) Nameplate',msg)
    project=numeric(r'Nameplate AC \(interconnection request\) ([\d.]+) MW',msg)
    row=next(row for row in book['Feeder Capacity'] if row[0]==feeder and isinstance(row[3],(int,float)))
    _,substation,kv,published,cat,month=row
    dates=[]
    for r in rec.book(queue)['Active Queue']:
        if len(r)<7 or r[4]!=feeder or not isinstance(r[5],datetime):continue
        if r[5]<=today:dates.append((r[5],r[0],amount_mw(r[3]),r[6]))
    active=sorted(entry for entry in dates if entry[0]>pub)
    earlier=[entry for entry in dates if entry[0]<=pub]
    check=published-sum(v for d,k,v,h in active if d<=studied)
    if abs(check-prior)>.0001:raise ValueError('interim study and register differ')
    balance=published
    ledger=[]
    for date,identifier,rate,status in active:
        balance-=rate
        ledger.append([date.strftime('%m/%d/%Y'),f'{rate:.3f}',f'{balance:.3f}',
                        'In interim study' if date<=studied else 'After interim study'])
    delta=project-balance
    m=Memo('Pre-application capacity response',f'{title}   /   {feeder}   /   {project:g} MW AC',
           [('To',company),('From','DER Program Office • Alleniom Utilities'),
            ('Date',today.strftime('%m/%d/%Y')),('Re',signed+' pre-application request')])
    a=m.cite(request.name)
    b=m.cite(map_ref.name)
    c=m.cite(study.name)
    d=m.cite(queue.name)
    m.decision=((f'We cannot confirm {project:g} MW on {feeder}. ' if delta>0 else
        f'The requested {project:g} MW fits the arithmetic screen on {feeder}, subject to study. ')+
        f'Our working estimate as of {today:%m/%d/%Y} is {balance:.1f} MW. '+
        (f'The request exceeds that indication by {delta:.1f} MW. ' if delta>0 else '')+
        'This preliminary figure reserves no capacity and cannot be used as approval or as a firm project size.')
    m.add('Which figure applies',
        f'Thank you for your letter of {signed} {a}. We used the {project:g} MW AC, full-export request '
        f'for {title}, rather than the module DC rating. The {pub:%m/%d/%Y} hosting map {b} '
        f'shows {published:.1f} MW for {feeder}, {substation}, {kv}, {cat}, using its {month} study. '
        f'That remains the published value of record until republication. The map’s applicability note '
        'requires adjustment for subsequent queue additions before a pre-application response.',
        Grid(['Queue date','Added MW','Balance MW','Coverage'],ledger,(1.24,1.14,1.23,2.52),(1,2)),
        f'Distribution Planning’s {studied:%m/%d/%Y} update {study_ref}, §§3–5 {c}, '
        f'gave a working {prior:.1f} MW and explicitly required reassessment after later activity. '
        f'The {today:%m/%d/%Y} Active Queue, filtered to {feeder} {d}, yields '
        f'{published:.1f} − '+ ' − '.join(f'{v:.1f}' for _,_,v,_ in active)+f' = {balance:.1f} MW. '
        f'We counted each addition once. The {len(earlier)} earlier entries '
        +('('+', '.join(f'{date:%m/%d/%Y}, {v:.2f} MW' for date,_,v,_ in sorted(earlier))+') ' if earlier else '')+
        'precede map publication and are outside the adjustment.')
    m.add('What we can establish now',
        'The queue consumes the published headroom on a straight nameplate basis, subject to later '
        'withdrawals, changes and reassignments. A fresh feeder study must evaluate thermal loading, '
        'voltage and protection under current operating conditions. We have no project-specific finding '
        'that rules an upgrade in or out, identifies a required restriction, or establishes a cost. '
        'The arithmetic shortfall is not an upgrade prescription.',
        f'Please provide your earliest meeting windows, proposed point of interconnection, one-line, inverter '
        f'and export-control details, and target date. The DER Program Office should convene the requested '
        f'pre-application dialogue with Distribution Planning at the first mutually available time. '
        f'Obtain its written confirmation before fixing the size or filing on the strength of the map.',
        f'The planning follow-up is to reassess {feeder}, reissue or supersede {study_ref}, and prioritize a '
        'full study for the next quarterly map refresh using application date, relative request size and the '
        'pure-generation weighting. A formal request will still need the normal interconnection review.',
        'Sincerely,   DER Program Office   /   Alleniom Utilities')
    m.queue_note=(m.decision+' '+study_ref+f' gives {prior:.1f} MW at {studied:%Y-%m-%d}. '
          +'Subsequent to map publication: '+', '.join(f'{k} ({date:%Y-%m-%d}, {v:g} MW)' for date,k,v,_ in active)+
          '. Distribution Planning to reassess, supersede the interim update and prioritize feeder study '
          'before the next quarterly refresh. Arrange dialogue with applicant and Planning before sizing.')
    return m
