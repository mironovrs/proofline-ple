"""Reconcile a public-works street tree count with the water ledger and the board calendar."""
import re
import math
import datetime as dt
from types import SimpleNamespace
from office import Grid,Memo
from recordset import plain,numeric,number,lookup


def date(s):
    return dt.datetime.strptime(s,'%m/%d/%Y').date()


def display(d):
    return d.strftime('%m/%d/%Y')


def read(rec,ins):
    def item(data,pattern):return next(r for r in data if re.search(pattern,' '.join(str(v) for v in r),re.I))
    p=SimpleNamespace(rec=rec)
    p.today=date(lookup(r'dated (\d+/\d+/\d+)',ins))
    p.track=rec.book('Resubmittal_Tracker')
    p.work=item(p.track['Comment Response Log'],r'\bLandscape L-4\b')
    p.owner=p.work[3]
    p.check=date(p.work[4])
    milestones=p.track['Milestones']
    p.target=date(next(r[0] for r in milestones if re.search('resubmittal target',str(r[1]),re.I)))
    p.record=date(item(milestones,r'Target.*final map recordation')[0])
    p.convert=date(item(milestones,r'nonfunctional turf compliance deadline')[0])
    p.funding=item(p.track['Budget'],'Landscape resubmittal')
    p.direction=item(p.track['Outstanding Items'],'park amenities')[3]
    p.route=item(p.track['Outstanding Items'],'materially changes')[3]
    p.review=item(p.track['Outstanding Items'],'compliance note')[3]
    p.client=lookup(r'Client[^\w]+([A-Z][A-Za-z ]+) Location',plain(rec.text('Ph3_Landscape')))
    week=rec.text('Weekly_Meeting')
    p.from_line=lookup(r'Notes prepared by:[ \t]*([^\r\n]+)',week)
    p.organization=p.from_line.split(',')[-1].strip()
    p.to=lookup(r'Attn: (.+?)\n',rec.text('WillServe_Water')+'\n')
    p.sender=p.from_line.split(',')[0].strip()
    p.reader=lookup(r'Respectfully, (.+?, PE) Civil Plans Examiner',plain(rec.text('1stReview_Comments')))
    p.delivery=lookup(r'deliver final revised L-1 through L-4.{0,33}due (\d\d/\d\d(?:/\d+)?)',plain(week))
    p.response=lookup(r'finalize comment response matrix draft.{0,20}due (\d\d/\d\d(?:/\d+)?)',plain(week))
    p.co=plain(rec.text('Conditions_of_Approval'))
    p.memo=plain(rec.text('Shade_Canopy'))
    p.sheet=plain(rec.text('Ph3_Landscape'))
    p.application=lookup(r'Applications[^A-Z]+(TM-[\d-]+.*?FM-[\d-]+)',p.sheet)
    p.job=lookup(r'Job No\. ([\d-]+)',p.sheet)
    p.freq=int(numeric(r'medium canopy class, so 1 tree per (\d+) linear feet',p.memo))
    p.goal=numeric(r'target of (\d+)% of the streetscape',p.memo)
    p.years=numeric(r'streetscape area at (\d+)-year canopy',p.memo)
    p.baseline=rec.book('Turf_Planting')['Frontage & Trees']
    p.front=[(r[1],int(r[2]),int(r[3]),math.ceil(r[2]/p.freq)) for r in p.baseline
        if isinstance(r[2],(int,float)) and isinstance(r[3],(int,float)) and r[1] not in ('—',None)]
    p.length=sum(r[1] for r in p.front)
    p.old=sum(r[2] for r in p.front)
    p.required=sum(r[3] for r in p.front)
    p.delta=p.required-p.old
    summary=p.sheet.split('Streetscape Frontage Summary')[-1].split('Species assignment')[0]
    matches=[(int(number(x)),int(y)) for x,y in re.findall(r'([\d,]+) lf (\d+)',summary)]
    if not matches or matches[-1]!=(p.length,p.old) or matches[:-1]!=[v[1:3] for v in p.front]:
        raise ValueError('frontage sheet mismatch')
    comments=plain(rec.text('1stReview_Comments'))
    check=tuple(int(number(q)) for q in re.search(r'Based on ([\d,]+) linear feet of frontage, (\d+) trees are required.? (\d+) trees are shown',comments).groups())
    if check!=(p.length,p.required,p.old):raise ValueError('comment and schedule disagree')
    p.period=int(numeric(r'generally completed within .{1,20}\((\d+)\) business days',comments))
    p.cal=plain(rec.text('EnterpriseTAB'))
    p.notice=int(numeric(r'no later than (\d+) days prior',p.cal))
    calendar=[tuple(map(date,x)) for x in re.findall(r'(\d\d/\d\d/\d{4}) \w+ \d+:\d+ PM (\d\d/\d\d/\d{4}) (\d\d/\d\d/\d{4})',p.cal)]
    p.next=next(row for row in calendar if row[0]>p.today)
    p.available=next(row for row in calendar if row[2]>=p.today)
    if (p.next[0]-p.next[2]).days!=p.notice:raise ValueError('board filing period changed')
    if 'significant change' not in p.co or 'prior to staff-level action' not in p.co:raise ValueError('unknown hearing criteria')
    p.irrigation=rec.book('Irrigation_Demand')
    p.water=rec.book('Water_Budget')
    basis=plain(rec.text('Irrigation_Demand').replace('|',' '))
    p.cf=numeric(r'1 acre-foot = ([\d,]+) cubic feet',basis)
    p.gal=numeric(r'1 acre-foot = ([\d,]+) gallons',basis)
    def entries(sheet):
        return [r[1:] for r in p.irrigation[sheet] if len(r)>3 and str(r[1]).isdigit()]
    rows=entries('Trees')
    if len(set(r[3] for r in rows))!=1 or rows[0][2]!=p.old:raise ValueError('tree allowance')
    p.rate=rows[0][3]
    p.accent=rows[1][2]
    p.park=rows[2][2]
    p.other=p.park+p.accent
    p.drip=sum(r[2] for r in entries('Drip Planting'))
    p.spray,p.turfdepth=entries('Spray Turf')[0][2:4]
    p.dripdepth=entries('Drip Planting')[0][3]
    p.reported=next(r[1] for r in p.water['Totals'] if r[0]=='Total Applied Water')
    p.cost=lookup(r'(?m)^([0-9.]+)\|Tree, 24-inch box',rec.text('Engineers_Estimate'))
    r=next(s.split('|') for s in rec.text('Engineers_Estimate').splitlines() if s.startswith(p.cost+'|'))
    p.shown=int(r[2]);p.unit=number(r[4])
    if p.shown!=p.old+p.accent:raise ValueError('non-frontage trees in estimate')
    p.recorded=dt.datetime.strptime(lookup(r'INSTRUMENT NO\.\s*(\d{8})-',plain(rec.text('Ph1-2_FinalMap'))),'%Y%m%d').date()
    if 'each successive final map' not in p.co or 'two (2) years' not in p.co:raise ValueError('map term')
    p.deadline=p.recorded.replace(year=p.recorded.year+2)
    return p


def irrigation(p):
    def calculate(turf,drip,street):
        trees=street+p.other
        line=(turf*p.turfdepth+drip*p.dripdepth)/p.cf
        return line+trees*p.rate/p.gal
    return {'original':calculate(p.spray,p.drip,p.old),'tree only':calculate(p.spray,p.drip,p.required),
            'all drip':calculate(0,p.drip+p.spray,p.required),'unplanted':calculate(0,p.drip,p.required)}


def calendar(p):
    weekdays=sum((p.target+dt.timedelta(days=i)).weekday()<5 for i in range(1,(p.record-p.target).days+1))
    first=p.next
    later=p.available
    if first==later or later[0]<=p.target:raise ValueError('different meeting route applies')
    if (first[0]-first[2]).days!=p.notice:raise ValueError('notice term')
    return weekdays


def response(rec,ins):
    p=read(rec,ins)
    value=irrigation(p)
    days=calendar(p)
    m=Memo('Decision memorandum','Street trees and resubmittal • '+p.application,
        [('Organization',p.organization),('To',p.to+' • '+p.client),('From',p.from_line),
         ('Date',display(p.today)),('Job',p.job)])
    def ref(pattern):return m.cite(rec.one(pattern).name)
    staff=ref('1stReview_Comments')
    sheet=ref('Ph3_Landscape')
    tracker=ref('Resubmittal_Tracker')
    co=ref('Conditions_of_Approval')
    guide=ref('Shade_Canopy')
    tab=ref('EnterpriseTAB')
    ledger=ref('Turf_Planting')
    raw=ref('Irrigation_Demand')
    budget=ref('Water_Budget')
    turf=ref('FunctionalTurf')
    utility=ref('WillServe_Water')
    weekly=ref('Weekly_Meeting')
    estimate=ref('Engineers_Estimate')
    plat=ref('Ph1-2_FinalMap')
    ext=ref('ExtensionOfTime')
    articles=plain(rec.text('FunctionalTurf'))
    alias=lookup(r'Common-Area Parcel "([A-Z])"',p.sheet)
    letter=lookup(r'Parcel ([A-Z]), common-area park',p.sheet)
    m.decision=(f'Do not commit to {display(p.target)} on the present revision. Authorize the count correction '
        f'and water comparison now. Keep that date as a conditional delivery target to {p.reader} only if '
        'Comprehensive Planning confirms a staff route in writing, the utilities clear the layout, and the '
        'landscape architect can issue a coordinated, sealed package. If public design review applies, '
        f'the next available board date is {display(p.available[0])}, after the target.')
    m.add('What has to change on the drawings',
        f'The binding L-4 is the review comment {staff}, distinct from drawing L-4, the entry monument. '
        f'Tracker Comment Response Log item {p.work[0]}, status {p.work[5]} {tracker}, puts the revision with '
        f'{p.owner} by {display(p.check)}. Title 30 §30.64.030(k) and the County shade guidance §2 {guide} '
        f'give one medium-canopy tree per {p.freq} linear feet. Round up by frontage and check actual geometry '
        f'against the final map. Sheet L-2 and the Frontage & Trees tab {sheet} {ledger} give the following quantities.',
        Grid(['Frontage','Length, ft','Shown','Required','Add'],
             [[s,f'{lf:,}',str(n),str(r),f'+{r-n}'] for s,lf,n,r in p.front]+
             [['Street total',f'{p.length:,}',str(p.old),str(p.required),f'+{p.delta}']],(1.84,1.08,.88,1.15,.85),(1,2,3,4)),
        f'The spacing note does not prove a count. Redraw symbols on L-2, revise the L-1 plant schedule '
        f'and tabulation, and tie quantities back to the graphics on L-2 and L-3. Keep {p.accent} entry accent '
        f'and {p.park} park interior trees separate. They buy no frontage credit. The new total is '
        f'{p.required+p.other} trees. Keep private local-lot planting outside this calculation. Resolve the street-side '
        'label against the survey, dimension the curb offsets and keep turf out of the street strips and ten-foot setback.',
        f'Before counting locations, overlay the joint trench and dedicated easements. Obtain written utility '
        f'permission for any encroachment or relocate the trees (L-1 note 12 and L-2). Check sight lines and root '
        f'barriers. Demonstrate the separate {p.goal:g}% shade target with a scaled {p.years:g}-year canopy exhibit '
        f'and area ratio {guide}. Additional planting may be necessary. Any equivalent alternative needs a written '
        '§30.64.050 request, supporting geometry and discretionary Planning approval. It cannot waive the turf rule.')
    gallons=p.delta*p.rate
    tree_total=(p.required+p.other)*p.rate
    m.add('Water comparison to accompany the revised plan',
        f'Use the rates and conversion factors from Inputs & Rates {raw} and reconcile Hydrozones and Totals {budget}. '
        f'At {p.rate:,.0f} gal/tree/year, {p.delta} more trees add {gallons:,.0f} gal/year or {gallons/p.gal:.4f} '
        f'ac-ft/year. The street component goes from {p.old*p.rate:,.0f} to {p.required*p.rate:,.0f} gal/year. '
        f'All trees go from {(p.old+p.other)*p.rate:,.0f} to {tree_total:,.0f} gal/year ({tree_total/p.gal:.4f} ac-ft/year).',
        Grid(['Scenario','Spray sf','Drip sf','Trees','ac-ft/yr'],
             [['Filed geometry',f'{p.spray:,}',f'{p.drip:,}',str(p.old+p.other),f'{value["original"]:.4f}'],
              ['Street change only',f'{p.spray:,}',f'{p.drip:,}',str(p.required+p.other),f'{value["tree only"]:.4f}'],
              ['All lawn to drip','0',f'{p.drip+p.spray:,}',str(p.required+p.other),f'{value["all drip"]:.4f}'],
              ['No lawn irrigation','0',f'{p.drip:,}',str(p.required+p.other),f'{value["unplanted"]:.4f}']],
              (1.87,1.01,1.10,.81,.97),(1,2,3,4)),
        f'Multiply spray and drip areas by {p.turfdepth:g} and {p.dripdepth:g} ft/year respectively, divide by '
        f'{p.cf:,.0f} and add tree gallons divided by {p.gal:,.0f}. The filed {p.reported:.2f} sums rounded '
        f'components. The full-precision tree-only result rounds to {value["tree only"]:.2f} ac-ft/year '
        f'({p.reported+gallons/p.gal:.2f} if adding to the filed headline). The last two rows illustrate different '
        'uses of the whole lawn footprint. Neither is an approved design. Recalculate from the signed planting plan '
        f'and get District confirmation of the changed irrigation scope. The water commitment {utility} describes '
        'the submitted demand. Check meter and emitter capacity separately.',
        f'Cost check {estimate}, item {p.cost}. The {p.shown} smaller trees include the accents. Revise to '
        f'{p.required+p.accent} at USD {p.unit:,.2f}, a USD {p.unit*p.delta:,.2f} direct increase before irrigation, '
        f'other work and security adjustments. Reprice the estimate and bond. Tracker {p.funding[0]} '
        f'(USD {p.funding[2]:,.0f}) covers landscape design revisions.')
    if 'passive-use' not in p.sheet or 'lot-based' not in articles:raise ValueError('revisit park program')
    m.add('Client decision before release',
        f'Confirm the park program by {p.direction} {tracker}. Landscape Parcel {letter} is civil Parcel {alias}. '
        f'The {p.spray:,} sf lawn on L-3 serves passive gathering, with paths and benches. The broad L-1 '
        f'single-family exemption does not cover this HOA tract. Under the supplied bulletin §§2–4 {turf} '
        'the carve-out follows each individual lot. No equipped designated play area, documented organized sport '
        'or approved special use is shown. Size alone cannot qualify it. A permissive park location under '
        '§30.64.030(j) and the earlier phase provide no independent exemption.',
        f'Treat the lawn as nonfunctional on this record. Direct a low-water redesign now or document any genuinely '
        'qualifying area separately. Replace the exemption note with counsel and the PLA, show area, category and '
        'configuration by hydrozone and the conversion plan, then reconcile both water files. Address the '
        f'{display(p.convert)} compliance deadline separately. A pending waiver is no release. '
        f'Clear the related L-1 through L-6 comments and obtain the PLA seal on all four sheets {staff}.')
    first,posting,cut=p.next
    later,_,last=p.available
    m.add('Schedule decision and owner actions',
        f'Condition 14 of the approved tentative map {co} covers significant common-area landscape and streetscape changes. '
        f'The jump from {p.old} to {p.required} street trees combined with a park palette or use change warrants '
        'a written significance determination now, even if a routine count correction alone might be handled by staff. '
        'Yeoman’s A-3 reminder is advisory. The condition itself is binding. A significant change requires public '
        'design review before the Enterprise Town Advisory Board and Planning Commission ahead of staff action. '
        'The TAB recommendation by itself is insufficient.',
        f'Calendar {tab}. A complete filing with Comprehensive Planning was due {display(cut)} for {display(first)} '
        f'({p.notice} days). The {display(posting)} agenda posting is a different deadline. With no timely referral '
        f'established, file by {display(last)} for {display(later)} and secure the subsequent Commission date. '
        'Ask Planning whether an interim transmittal will be received. Do not equate delivery with approval.',
        f'{weekly} and {tracker}. Request the PLA package on {p.delivery} and draft the matrix by {p.response}. '
        f'Treat those as working copies until client direction, the {p.route} process check and {p.review} '
        f'counsel review. By {display(p.check)} reconcile revised plan, demand, compliance note and tabulation. '
        'Allow QC, independent count check and sealing. File the annotated response, redlines, clean set, water '
        'comparison and revised support through ePlans and the Development Review counter with both application IDs.',
        f'Even if complete on {display(p.target)}, only {days} weekdays before or on {display(p.record)} remain '
        f'prior to holiday deductions. The letter allows a typical {p.period} business days for second review '
        f'before signatures {staff}. Reforecast recordation with the client. Separately confirm presentation '
        f'with Planning immediately. The preceding recording {display(p.recorded)} {plat} gives a working '
        f'successive-map date of {display(p.deadline)} under the approved conditions {co}. '
        f'The premature extension request {ext} provides no extension. Escalate promptly if the series is at risk.',
        f'Signature  ______________________________    {p.sender}')
    m.review_questions=[('Release check',p.memo[:3400]+'\n'+p.sheet[-3000:],
         'Identify a specific drawing-level verification that could increase the tree total beyond the minimum. '
         'State the check and its evidence. Do not imply an approval. Keep it under 55 words.')]
    return m
