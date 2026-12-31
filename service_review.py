"""Time and topology checks for commissioning. No switching orders or automatic releases."""
import re
import math
from datetime import datetime,timedelta
from types import SimpleNamespace
from office import Grid,Memo
from solar import cutoff,cel
from recordset import plain,numeric,number,lookup


def dossier(rec,ins,request):
    asset=lookup(r'\b(PXA-\d{4}-\d+)\b',ins)
    f=rec.one(request)
    msg=plain(rec.text(f))
    if asset not in msg:raise ValueError('request does not match')
    key='^'+asset+'_'
    checklist=rec.one(key+'.*Commissioning_Checklist')
    status=plain(rec.text(checklist))
    project=lookup(r'Site name (.+?) Application ',status)
    client=lookup(r'Customer (.+?) Site address ',status)
    firm=lookup(r'Contractor (.+?) \(permit ',status)
    permit=lookup(r'\(permit ([-\w]+)\)',status)
    tag=lookup(r'Agreement (ISA-[-\w]+?)Executed ',status)
    contract=rec.one(re.escape(tag)+r'_Executed_Summary')
    if asset not in plain(rec.text(contract)):raise ValueError('incorrect agreement')
    sheet=rec.one(key+'.*Equipment_Schedule')
    eq=rec.book(sheet)
    data={r[0]:plain(' '.join(str(v) for v in r[1:])) for r in eq['Equipment'][1:]}
    line=lookup(r'\b(ALN-\d+)\b',msg)
    if line not in status:raise ValueError('POI feeder change')
    return SimpleNamespace(asset=asset,request=f,check=checklist,msg=msg,status=status,key=key,site=project,
        client=client,firm=firm,permit=permit,tag=tag,contract=contract,sheet=sheet,eq=eq,plant=data,
        feeder=line,today=cutoff(ins))


def reading(when):
    return datetime.strptime(when,'%m/%d/%Y')


def hold(rec,ins):
    a=dossier(rec,ins,'_PTO_Request.pdf')
    target=lookup(r'from (\d\d/\d\d/\d{4})',a.msg)
    person=lookup(r'([A-Z][\w-]+ [A-Z][\w-]+) in the System Operations Center',ins)
    agreement=rec.one(a.tag+'_Executed_Agreement')
    isa=plain(rec.text(agreement))
    instrument=rec.one(a.key+'.*Witness_Test_Record')
    report=plain(rec.text(instrument))
    witness=lookup(r'Doc no\. (WT-\S+)',report)
    day=lookup(r'Date (\d\d/\d\d/\d{4})',report)
    order=lookup(r'order (DO-\d+-\d+)',report)
    closed=lookup(r'opened at (\d\d:\d\d) locally',report)
    test_end=datetime.strptime(day+' '+closed,'%m/%d/%Y %H:%M')
    ceiling=reading(target)-test_end
    proper=rec.one('Final_Approval_'+a.permit)
    approv=plain(rec.text(proper))
    inspection=lookup(r'(\d\d/\d\d/\d{4}) Final Approved',approv)
    certificate=rec.one(a.key+'.*Certificate_of_Conformance')
    attestation=plain(rec.text(certificate))
    ident=lookup(r'Certificate no\. (\S+)',attestation)
    model=lookup(r'Product (\S+)',attestation)
    rev=lookup(r'Firmware family ([\d.]+)',attestation)
    serials=set(re.findall(r'\b[A-Z]+\d+[A-Z]+-\d+-\d+\b',report))
    if not serials or not all(v in attestation for v in serials) or 'firmware family '+rev not in report:
        raise ValueError('inverter identity not reconciled')
    samples=re.findall(r'([OU][FV]\d)\).*?clearing ([\d.]+) s \(limit ([\d.]+) s',report)
    if any(float(t)>float(u) for name,t,u in samples) or len(samples)!=8*len(serials):
        raise ValueError('trip test record mismatch')
    stop=max(map(float,re.findall(r'[\d.]+',lookup(r'fell to zero in (.+?) s \(limit',report))))
    start=min(map(float,re.findall(r'[\d.]+',lookup(r'resumed export after (.+?) s \(minimum',report))))
    if stop>numeric(r'zero in .+?s \(limit ([\d.]+) s',report) or start<numeric(r's \(minimum ([\d.]+) s',report):
        raise ValueError('facility sequence')
    guide=rec.one('^TCS-02')
    standard=plain(rec.text(guide))
    minimum=numeric(r'minimum \w+ \((\d+)\) hour outage',standard)
    analog=numeric(r'intervals no longer than \w+ \((\d+)\) seconds',standard)
    clock=numeric(r'integrity poll no less frequently than (?:every )?\w+ \((\d+)\)',standard)
    monitor=rec.one(a.key+'.*Monitoring_and_Communications')
    path=next(r for r in rec.book(monitor)['Links'] if 'Utility RTU' in str(r))
    equip=a.plant
    pp=next(tag for tag,v in equip.items() if 'dedicated' in v and 'RTU' in v)
    branch=numeric(r'Circuit (\d+): dedicated',equip[pp])
    life=numeric(r'\(([\d.]+) h at the RTU load',equip[pp])
    up=numeric(r'the ([\d.]+) kVA online UPS',equip[pp])
    secondary=next(k for k,v in equip.items() if pp+' main breaker' in v)
    bus=lookup(r'breaker in ([\w-]+)',equip[secondary])
    primary=next(k for k,v in equip.items() if ('to '+bus) in v and 'secondary cable' in v)
    isol=next(k for k,v in equip.items() if primary+' primary switch' in v)
    if not all(v in isa for v in (bus,primary,isol,'recloser is kept open','solely for the witness test')):
        raise ValueError('unverified service topology')
    inverter=next(k for k in equip if model in equip[k])
    if 'own ac output terminals' not in equip[inverter] or 'DAS-1' not in isa:
        raise ValueError('confirm control source')
    timeout=test_end+timedelta(hours=life)
    current=cel(rec,a.today)[0]
    row=current.rows[model]
    if life<minimum or timeout>=reading(target):raise ValueError('review battery autonomy')
    m=Memo('Permission to operate • release review',a.site+'   /   '+a.asset+'   /   '+a.feeder,
       [('To',person+', System Operations Center'),('From','DER Program Office • reviewing engineer'),
        ('Record date',a.today.strftime('%m/%d/%Y')),('Customer',a.client),('Requested start',target)])
    request=m.cite(a.request.name)
    ag=m.cite(agreement.name)
    rule=m.cite(guide.name)
    eq=m.cite(a.sheet.name)
    check=m.cite(a.check.name)
    wt=m.cite(instrument.name)
    link=m.cite(monitor.name)
    m.decision=(f'HOLD. Do not issue PTO on {target} on the present record {request}. '
        f'The test-day telemetry confirmation does not demonstrate live data at release. '
        f'{a.client} must resolve the loss of station service and inverter data with the utility, '
        'then demonstrate valid live points with the POI open. Obtain and file a fresh SOC confirmation. '
        'Reconsider the requested date only if the release conditions are actually met before issue.')
    m.add('Which state was verified',
       f'The executed agreement {a.tag} §§4.1–4.2, 6.1–6.3 and 7.2 {ag} incorporates current standards '
       f'and requires live telemetry when permission is issued. TCS-02 §§3.4, 5 and 6 {rule} and DIS-01 §6 '
       f'{m.cite(rec.one("^DIS-01").name)} apply. The test exception allowed parallel operation only '
       f'for witnessing. Under {order} the recloser was opened locally at {closed} on {day} {wt}. '
       f'The point and SOC acceptance dated {day} {check} proves the energized test state. '
       'Outside the witness exception the recloser stays open before permission. Closing first to '
       'create the evidence for permission reverses the sequence and has no support here.',
       Grid(['Time or state','Supply and evidence'],
           [[f'{day} {closed}',f'Open POI interrupts the normal path via {isol} → {primary} → {bus} → '
             f'{secondary} → {pp} circuit {branch:g} to the utility RTU {eq}, Exhibit A {ag}.'],
            [f'{timeout:%m/%d/%Y %H:%M}',f'Nominal autonomy ends assuming full charge and constant load. '
             f'{up:g} kVA UPS supports {life:g} h against the {minimum:g} h minimum. No alternate source shown.'],
            [f'{target} 00:00',f'At least {ceiling.total_seconds()/3600:,.2f} h since opening. '
             'Compliant short-outage reserve cannot carry this interval. Verify actual state in the field.']],
           (1.65,4.51)))
    m.add('Two separate loss mechanisms',
        f'The RTU needs customer station AC. Even restoring that supply alone does not establish valid '
        f'per-inverter gross kW and run, standby or fault status. {inverter} controls take power internally '
        f'from their own AC terminals {eq}. With the collector dead, the scheduled {path[0]} multi-drop '
        f'link on port 2 {link} can lose its source devices. A missing poll is not measured zero. '
        'The separately powered DAS-1 customer gateway on port 1 supplies private monitoring only '
        '(Exhibit B.3). It cannot replace the utility link or revive unpowered controls. '
        'No independent sustained source or valid alternate point scheme is documented.',
        f'At release the on-shift SOC Shift Supervisor must verify the commissioned utility RTU, approved '
        f'transport, individual and aggregate points, heartbeat and time quality on the SCADA display. '
        f'Check analog refresh ≤{analog:g} s and integrity polling ≤{clock:g} s, status by exception. '
        'Reject stale, forced, missing or bad values. Record confirmation in the interconnection file '
        'at the actual instant of issue. Acceptance of the equipment remains undisturbed.')
    m.add('Other release evidence',
        Grid(['Control','Record and disposition'],
         [['Facilities and meter',f'{check} shows accepted Company facilities, including tested bidirectional revenue metering. '
                                  'No repeat of the separately accepted protection and RTU review.'],
          ['AHJ',f'{a.permit} final approval {inspection} {m.cite(proper.name)}. Local approval leaves utility permission outstanding.'],
          ['Equipment',f'{len(serials)} matching serials, {model} firmware {rev}, certificate {ident} '
             f'{m.cite(certificate.name)}, {current.edition} {row[0]} row {row[1]} {m.cite(current.name)}. '
             'Unlisted switchboard protective devices require witnessing, not a blanket waiver.'],
          ['Witness',f'{witness} {wt} signed {day}. {len(samples)} trip times within stated limits. '
             f'Worst cease-to-energize {stop:g} s, earliest return {start:g} s. Restored settings and ride-through '
             f'review documented. Witness route under ENG-PRC-014 §§4.2–4.3 {m.cite(rec.one("^Witness_Test").name)}.']],
          (1.48,4.68)))
    gap=(reading(target)-a.today).days
    m.add('Release sequence and time available',
       f'{a.client}, with {a.firm}, must submit a supportable independent station-service and '
       'inverter-point solution for the isolated pre-PTO state. Document source, isolation,'
       ' controls supply, signal origin and continuity. Obtain utility design review and necessary '
       'inspection of any altered work. Keep customer power and utility facilities responsibilities '
       'separate under §§5.1–5.2 and 7.2.',
       'The Program Office and Contracts must secure written consent before equipment or setting changes '
       'under §8.7. Use a written change order signed by both authorized parties under §§12.1–12.2 for '
       'other facility changes. Any departure from §6.1 needs that formal route, with no implied waiver '
       'of higher standards. Capacity or POI changes take the DIS §7 path. Do not treat an informal '
       'backfeed or a repeated test as authorization. Revalidate affected functions after modifications.',
       f'There are {gap} calendar days to the target. An approved remedy and live demonstration might '
       'fit, but no committed design, authorization, lead time or retest slot substantiates completion. '
       'A fresh display check is possible at issuance only after the supply and data dependencies are resolved. '
       'Until then defer. Once written PTO exists, first parallel operation requires SOC observation '
       'with the recloser under SCADA supervision under §6.3.',
       'Reviewing engineer, P.E.  __________________________    Date  ____________')
    m.site=a.site
    m.queue_note=(m.decision+f' {pp} through {secondary} is downstream of the open POI. '
            f'{life:g} h UPS, inverter AC control power and {path[0]} data require separate attention. '
            'Customer to document, obtain approvals and demonstrate both supplies. Contracts to process '
            'changes under §§8.7/12. Commissioning to revalidate affected functions. SOC Shift Supervisor '
            'to check fresh, valid per-block and site points at issue under TCS-02 §§5–6 and file acceptance.')
    return m


def energization(rec,ins):
    a=dossier(rec,ins,'_Backfeed_Request.pdf')
    who=lookup(r'([A-Z][\w-]+ [A-Z][\w-]+) of ',ins)
    target=lookup(r'from feeder [\w-]+ on (\d\d/\d\d/\d{4})',a.msg)
    inspection=lookup(r'booked for (\d\d/\d\d/\d{4})',a.msg)
    permit=rec.one('Electrical_Permit_'+a.permit)
    p=plain(rec.text(permit))
    if not all(q in p for q in (a.firm,'before final approval',a.permit)):raise ValueError('check AHJ permit conditions')
    edition=lookup(r'National Electrical Code, (\d+) edition',p)
    assessor=lookup(r'Issued by: (.+?)\.$',p)
    submitted=lookup(r'(\d\d/\d\d/\d{4}) To:',a.msg)
    agreement=plain(rec.text(a.contract))
    if 'written request' not in agreement or 'disabled' not in agreement:raise ValueError('check backfeed terms')
    skid=rec.one(a.key+'.*Inverter_Skid')
    detail=rec.book(skid)
    skids=detail['Skids'][1:]
    current=sum(r[4] for r in skids)
    kw=sum(r[2] for r in skids)
    wire=detail['Inverter Circuits'][1:]
    model_count={r[1]:sum(int(numeric(r'(\d+) x '+re.escape(r[1]),s[1])) for s in skids) for r in wire}
    count=sum(model_count.values())
    if not all('USE-2' in r[4] and 'skid frame' in r[6] for r in wire):raise ValueError('check inverter raceway')
    bar=a.plant['CSB-1']
    volts=numeric(r'(\d+) V, 3-phase',bar)
    bus=numeric(r'([\d,]+) A bus',bar)
    main=numeric(r'([\d,]+) A main breaker',bar)
    protection=numeric(r'(\d+) A feeder breakers',bar)
    auxiliary=numeric(r'(\d+) A auxiliary breaker',bar)
    fault=numeric(r'available fault current at [\w-]+ ([\d.]+) kA',bar)
    rating=numeric(r'(\d+) kA rated',bar)
    demand=1.25*current
    clear=(reading(target)-reading(inspection)).days
    if main>=demand:raise ValueError('review main duty assumptions')
    m=Memo('Response to the construction power request',a.site+'   /   '+a.asset+'   /   '+a.feeder,
           [('To',who+', Project Manager, '+a.client),('From','Commissioning • DER Program Office'),
            ('Date',a.today.strftime('%m/%d/%Y')),('Re',submitted+' request • pre-PTO backfeed')])
    req=m.cite(a.request.name)
    isa=m.cite(a.contract.name)
    permit_ref=m.cite(permit.name)
    check=m.cite(a.check.name)
    eq=m.cite(a.sheet.name)
    ss=m.cite(skid.name)
    m.decision=(f'Dear {who.split()[-1]}, we cannot confirm energization on {target}. '
        f'Please treat the date as uncommitted. {a.client} must obtain and furnish written final '
        f'approval under {a.permit} covering the work to be energized and resolve the construction '
        'discrepancies below. We can reassess the date after documented clearance. This letter does '
        'not release any equipment.')
    m.add('Permission and the inspection date',
        f'Your letter of {submitted} {req} supplies the written request under {a.tag}, pre-PTO '
        f'backfeed term {isa}. That permits the Company to consider construction and commissioning '
        f'power to the transformer and {volts:g} V AC collection system for pre-start checks at its '
        'discretion. Inverters must remain disabled and out of parallel. Generation requires a '
        'different written permission. Distribution Operations retains switching authority.',
        f'{a.permit} {permit_ref} covers the skids, AC collection, step-up transformer and primary '
        f'interconnection. Its condition bars energizing permitted work before final approval. '
        f'{a.firm}, the permit holder, has an inspection booked for {inspection} {check}. '
        'Neither reported completion, a paid fee nor a booking is approval. '
        f'Have the contractor resolve corrections and obtain reinspection if directed. '
        f'Authority of record: {assessor}. Send the written release and corrected records to '
        f'Commissioning before {target}. Only {clear} calendar days separate inspection and target. '
        'The sequence is possible but approval, corrective work and review are not assured. '
        'Without clearance in hand, defer the backfeed.')
    m.add('Customer-side construction review',
        f'The permit adopts NFPA 70 ({edition}). Have your design professional and contractor take '
        'the following to the inspector before final approval. The review distinguishes the wiring '
        'being energized from generation duty. These are document checks, not a finding about unseen markings.',
        f'**AC wiring.** {ss} identifies {count} inverter-to-ACP circuits in rigid steel conduit '
        'on the skid frames with only a Type USE-2 designation. These are aboveground AC runs. '
        'NEC 338.12(B)(2) restricts aboveground USE, with a specific emergence and termination exception. '
        'The schedule does not show that configuration. Raceway protection alone does not establish a '
        'permitted conductor type and the PV DC wiring provision of 690.31 does not establish an AC use. '
        'Disabled conversion does not establish an isolated AC circuit. Verify actual jacket markings, '
        'listing, voltage and wet-location suitability for every affected run. Supply evidence of an '
        'appropriate additional rating or replace unsuitable wiring, update the schedule and obtain AHJ acceptance.',
        Grid(['Model','Circuits','Current A','Breaker A','Scheduled phase wire'],
             [[r[1],model_count[r[1]],r[2],r[3],r[4]] for r in wire],
             (1.24,.7,.84,.83,2.52),(1,2,3)),
        f'**Export rating.** {ss} and {eq} give {len(skids)} skids, {kw:g} kW AC total and '
        f'{current:g} A combined scheduled output. Under the ordinary continuous-source basis of '
        f'NEC 705.28 and 705.30, 125% gives {demand:,.0f} A against the {main:,.0f} A CSB-1 main. '
        'Obtain the engineer’s documented protection basis including any applicable 100%-rated assembly '
        'and breaker listing, or submit a compliant correction for review. Nameplate duty is a parallel-'
        'operation issue. Do not equate it to backfeed load. Confirm with the AHJ what must be settled '
        'for its final release before energization.',
        f'At CSB-1 the non-main breaker sum is {len(skids)} × {protection:g} + {auxiliary:g} = '
        f'{len(skids)*protection+auxiliary:,.0f} A against {bus:,.0f} A bus. If relying on that '
        'NEC 705.12(B) route, verify the required multiple-source warning and bus loading marking '
        'as well as the source directory under 705.10. The scheduled arc-flash and fault labels '
        f'{eq} do not document those markings. The listed {rating:g} kA breaker rating exceeds '
        f'the scheduled {fault:g} kA available fault current. Submit the label record with the field check.')
    m.add('Backfeed scope only',
        f'The accepted utility work and meter entry are recorded in {check}. The witness determination '
        f'under ENG-PRC-014 {m.cite(rec.one("^Witness_Test").name)} and live SOC telemetry under '
        f'TCS-02 §5 {m.cite(rec.one("^TCS-02").name)} remain PTO controls. We are not requesting a '
        'waiver or treating them as prior permission to run in parallel. After customer and AHJ closeout '
        'the utility will review the isolated commissioning request separately. Please send any change '
        'in scope or timing for review.',
        'Sincerely,   Commissioning   /   DER Program Office')
    m.site=a.site
    m.queue_note=(f'Hold {target} pre-PTO backfeed for {a.site}. {a.client} and {a.firm} to resolve '
         f'aboveground AC USE-2 on {count} INV-to-ACP runs (338.12), document suitability or remedy, '
         f'confirm CSB-1 labeling and protection basis ({demand:g} A export check versus {main:g} A) '
         f'with the inspector. Obtain, resolve any corrections to, and deliver written final approval '
         f'under {a.permit}. {inspection} is a booking only. Inverters disabled and nonparallel. '
         f'No date commitment or operating permission. Commissioning to re-evaluate on documented clearance.')
    return m
