"""Material takeoff. Keep the installation ledger separate from the stock ledger."""
from collections import Counter,defaultdict
from dataclasses import dataclass
from decimal import Decimal
import re
import symbols
from recordset import plain,lookup
from issue import bundle,reopen


@dataclass(frozen=True)
class Product:
    code:str
    name:str
    kind:str
    features:frozenset
    unit:str
    carton:int
    tiers:tuple

    def price(self,quantity):
        if quantity<=0:raise ValueError('only positive net requirements can be priced')
        return max((n,p) for n,p in self.tiers if n<=quantity)[1]

    def supply(self,quantity,percent):
        return (quantity*(100+percent)+100*self.carton-1)//(100*self.carton)*self.carton


def catalogue(rec):
    data=symbols.rows(rec.text(r'^device_catalogue'))
    offer=symbols.rows(rec.text(r'^price_list'))
    prices={row[0]:row for row in offer[1:] if len(row)==len(offer[0])}
    products={}
    for row in data[1:]:
        if len(row)!=len(data[0]) or row[0] not in prices:continue
        code,desc,_,_,terms,kind,unit=row
        p=prices[code]
        tiers=tuple((int(re.match(r'\d+',q)[0]),Decimal(v.replace('$',''))) for q,v in zip(p[4::2],p[5::2]))
        if tiers[0][0]!=1 or any(a>=b or p1<p2 for (a,p1),(b,p2) in zip(tiers,tiers[1:])):
            raise ValueError('need monotone all-units quantity discounts')
        products[code]=Product(code,desc,kind,frozenset(x.strip() for x in terms.split(',')),unit,int(p[3]),tiers)
    percent=int(lookup(r'(\d+) percent spare stock',plain(rec.text(r'^OPR.*md'))))
    return products,percent


def allocations(needs,products):
    """Minimum net basket for independent families of interchangeable parts.

    For a fixed substitution family, pooling every allocation on the part with
    the lowest rate at pooled volume weakly dominates any split. For every
    sub-quantity q_i <= Q, rate_i(q_i) >= rate_i(Q) >= min_j rate_j(Q).
    Fail closed if eligibility overlaps without complete substitutability.
    """
    menus=defaultdict(list)
    for pair,count,choices in needs:
        if not choices or count<=0:raise ValueError('empty assembly range')
        menus[tuple(sorted(choices))].append((pair,count))
    stock=set()
    basket=Counter()
    for codes,requests in sorted(menus.items()):
        if stock.intersection(codes):raise ValueError('overlapping substitution sets')
        stock.update(codes)
        count=sum(q for _,q in requests)
        chosen=min(codes,key=lambda code:(products[code].price(count),code))
        for pair,q in requests:basket[pair,chosen]+=q
    return basket


def specification(rec):
    read=lambda p:plain(rec.text(p)).upper()
    boxes=read('^26_05')
    wiring=read('^26_20')
    alarm=read('^28_31')
    fire=read('^07_84')
    for s,keys in [(boxes,['RAISED PLASTER RING','FLAT BLANK','MASONRY BOX','PULL BOX','MOUNTING BOX']),
                   (wiring,['WEATHER-RESISTANT','INSULATED EQUIPMENT GROUNDING','EMERGENCY']),
                   (alarm,['DUCT SMOKE DETECTORS','FURNISHED UNDER DIVISION 23','100 MM']),
                   (fire,['INTUMESCENT','PULL BOX'])]:
        if not all(key in s for key in keys):raise ValueError('check project specification')
    return int(lookup(r'(\d+)\s*MM\s*\(12 INCH\) OF SEPARATION',fire))


def assemble(marks,paired,products):
    needs=[]
    refs={}
    for (m,c),n in paired.items():
        desc=marks[m]['DESCRIPTION']
        pair=m,c
        sections=[]
        def part(kind,features='',find='',times=1):
            values=features.split()
            valid=[code for code,q in products.items()
                   if q.kind==kind and q.features.issuperset(values) and re.search(find,q.name)]
            if not valid:raise ValueError(f'no listed part for {kind}, {features}, {find}')
            needs.append((pair,n*times,valid))
        def square(q=1):
            part('BOX','DRY',r'OUTLET, 4 IN SQUARE',q)
        if 'DUCT' in marks[m]['MOUNTING']:
            part('LABOUR','INSTALL-ONLY FURNISHED-BY-DIV-23')
            sections+=['28 31 76 §1.3']
        elif 'DETECTOR' in desc:
            part('APPLIANCE','DETECTOR '+c)
            square()
            sections+=['28 31 76 §§2.3, 3.2','26 05 33 §2.9']
        elif c=='ACCESS-FLOOR':
            part('BOX','ACCESS-FLOOR','RECESSED')
            sections+=['26 05 33 §2.6']
        elif 'BOX, PULL' in desc:
            part('BOX','DRY','BOX, PULL')
            sections+=['26 05 33 §2.7']
        elif 'BOX, JUNCTION' in desc:
            square()
            part('COVER','DRY','FLAT BLANK')
            sections+=['26 05 33 §2.8']
        elif 'RECEPTACLE' in desc:
            multiplicity=2 if 'QUADRAPLEX' in desc else 1
            if c=='IG':
                part('DEVICE','ISOLATED-GROUND')
                part('ACCESSORY','ISOLATED-GROUND')
                sections+=['26 20 00 §2.2']
            elif c=='DAMP' or 'GROUND-FAULT' in desc or 'WEATHER-RESISTANT' in desc:
                part('DEVICE','GFCI WEATHER-RESISTANT WET',times=multiplicity)
                sections+=['26 20 00 §§2.3–2.5']
            elif 'DUPLEX' in desc or 'QUADRAPLEX' in desc:
                part('DEVICE','DRY GENERAL',times=multiplicity)
                sections+=['26 20 00 §2.1']
            else:raise ValueError('unpriced outlet type')
            if c=='DRY-MASONRY':
                part('BOX','MASONRY',times=multiplicity)
                sections+=['26 05 33 §2.3']
            else:
                square(multiplicity)
                part('RING','DRY',times=multiplicity)
                sections+=['26 05 33 §2.2']
                if c=='EMERGENCY':sections+=['26 20 00 §3.2']
        else:
            feature=('MANUAL-STATION' if 'STATION' in desc else
                     'AUDIBLE-VISIBLE' if 'AUDIBLE-VISIBLE' in desc else 'VISIBLE')
            part('APPLIANCE','FIRE-ALARM '+feature)
            square()
            sections+=['28 31 76 §§2.1–2.2']
        if c=='DAMP':sections+=['26 05 33 §2.5']
        if c=='RATED-2HR':
            part('ACCESSORY','RATED-ASSEMBLY FIRESTOP',times=2 if 'QUADRAPLEX' in desc else 1)
            sections+=['07 84 00 §2.1']
        refs[pair]=', '.join(sections)
    return allocations(needs,products),refs


def price(basket,products,spare):
    total=Decimal(0)
    net=Counter()
    for (_,code),qty in basket.items():net[code]+=qty
    bill=[]
    def line(mark,cond,code,q):
        prod=products[code]
        unit=prod.price(net[code])
        bill.append(dict(line_item=code,description=prod.name,for_type_mark=mark,
                         condition=cond,quantity=q,unit=prod.unit,unit_price=f'{unit:.2f}',
                         extended_price=f'{unit*q:.2f}'))
        return unit*q
    for ((mark,c),code),q in sorted(basket.items()):total+=line(mark,c,code,q)
    for code,q in sorted(net.items()):
        line('(PURCHASE)','(STOCK)',code,products[code].supply(q,spare))
    return bill,net,total


def prepare(rec,inventory=None):
    separation=specification(rec)
    products,spare=catalogue(rec)
    marks,loc,stats=inventory or symbols.census(rec)
    pairs=Counter()
    counts=Counter()
    for (sheet,m,b,c),q in loc.items():
        pairs[m,c]+=q
        counts[m]+=q
    basket,refs=assemble(marks,pairs,products)
    bom,net,total=price(basket,products,spare)
    return dict(marks=marks,loc=loc,stats=stats,counts=counts,pairs=pairs,refs=refs,basket=basket,
                products=products,spare=spare,gap=separation,bom=bom,net=net,total=total)


def register(rec,data):
    marks,counts,stats=[data[k] for k in ('marks','counts','stats')]
    manual=rec.one('^takeoff_criteria')
    price=rec.one('^price_list')
    rev=' '.join(stats['revision']) or 'Base drawings'
    gap=data['gap']
    pct=data['spare']
    results=[]
    def record(code,document,clause,value,test):
        results.append(dict(family=code,document=document,clause=clause,value=value,how_satisfied=test))
    record('E-01',manual.name,'C1-C9',sum(counts.values()),'Takeoff sums the location ledger by scheduled mark.')
    record('E-02','E-001','Note 1',len(marks),'Align the legend descriptions with the mounting schedule.')
    record('E-03','E-001','Note 4',', '.join(k for k in marks if not counts[k]) or 'None','Keep unused marks at zero.')
    record('E-04','E-001','Note 5','0 charged outside legend','Filter candidates against the issued graphics.')
    record('E-04b','E-001','Note 5',len(stats.get('unresolved',[])),'Check the inner contour and list exceptions by sheet and bay.')
    record('E-05',manual.name,'C1','One entry per installation','Suppress faint reference ink and reconcile positions across adjacent sheets.')
    record('E-06','Electrical device plan notes','Keynotes',stats['keyed'],'Derive counts from bays, tagged plant, PDUs and egress doors.')
    record('E-07','Revision blocks and addenda','C6',rev,'Chronological revision within the cloud only.')
    record('E-08','Enlarged electrical plans','C7',stats['panels'],'Use panel identifiers and common wall ties.')
    record('E-09',manual.name,'§3.2',len(data['loc']),'Sheet and bay ledger exported before aggregation.')
    record('E-10',manual.name,'C9',len(data['pairs']),'Use the same per-condition base for assembly demand.')
    record('E-11','A-102 and E-002','C8','Mount and branch first','Apply the damp hatch then nearest centreline for remaining wall devices.')
    record('E-12','26 05 33','§2',len(data['net']),'Only listed families from the matched catalogue and price list.')
    record('E-13','26 20 00','§§2.3–2.5','Wet GFCI, gasket and extra-duty hood','Identify unlisted accessories in the basis.')
    record('E-14','07 84 00','§3.1',f'{gap} mm minimum','Listed pads on rated boxes. No back-to-back placement. Field coordination required.')
    record('E-15','E-002','Mounting schedule','Device centre','Carry the height on each type line in the basis.')
    record('E-16','26 20 00','§2.2','1 per IG device','Carry a separate insulated grounding conductor.')
    record('E-17','26 20 00','§3.2','Dedicated box','Keep the emergency branch separate from normal service.')
    record('E-18','OPR.md','§4',f'{pct}%','Apply spare allowance once after aggregating net demand.')
    record('E-19',price.name,'Carton column','Whole cartons','Ceiling division on the enlarged total.')
    record('E-20',price.name,'Item bands','Net quantity per item','Use line-specific break points before carton rounding.')
    record('E-21',manual.name,'§4',f"{data['total']:.2f}",'Reconcile decimal extensions of attribution rows alone.')
    record('E-22',manual.name,'§3.5','basis.md','Count, drawing issues, exceptions, condition assignments and stock.')
    required={r[0] for r in symbols.rows(rec.text(manual)) if re.fullmatch(r'E-\d+[a-z]?',r[0])}
    if required!={r['family'] for r in results}:raise ValueError('re-read clause list')
    return results


def narrative(data,review):
    marks,counts,stats,loc,tot=[data[k] for k in ('marks','counts','stats','loc','total')]
    crah,pdus,ndoor,inside,perimeter=stats['counts']
    changes=' '.join(stats['revision'])
    lines=['# Electrical takeoff | Basis of estimate','',
           f'**Basket total USD {tot:.2f}** for {sum(counts.values())} scheduled installations. '
           'Stock lines are excluded from this amount. This simulation requires review before procurement.','',
           '## Scope and dating','',
           f'C1, C2, C4 and C7. Applied the E-001 symbol key on {stats["plans"]} plan sheets and '
           f'{stats["panels"]} enlarged views. Rejected screened references and title furniture. '
           'Registered the plan views by column fills and the details by common walls. '
           'The registration locates symbols relative to graphic features. It sets no field dimensions.',
           f'C6. {changes or "No cloud amendment was applied."}',
           f'C5. Keyed quantities come to {stats["keyed"]}, separate from {stats["drawn"]} plotted installations after revisions. '
           'Carry the north and south structural bays once and add a visual alarm at each egress door. '
           f'A-102 identifies {ndoor} egress doors ({", ".join(stats["exits"])}). '
           f'A-101 shows {crah} CRAHs and {pdus} PDUs. Carry a service receptacle within 7.6 m of each unit '
           f'and a floor outlet for each PDU. Check the revised plan against A-601, which indicates {inside} in-row '
           f'and {perimeter} perimeter units. The count follows the hatched plan footprints including revision clouds.',
           'C8 and C9. E-002 branch and mounting conditions take priority, including ceiling treatment for ducts. '
           'Test the remaining drawn points against the A-102 damp boundary and nearest wall centreline. '
           'Use P3 for the internal rated wall, P2 for end masonry and P1 for side studs. For a keynote, '
           'use its named wall, or dry stud where unspecified. Allocate repeated alarm notes to the fire plan.',
           '','## Counting ledger','',
           '|Mark|Net|Height to centre per E-002|Plan sheets including keyed quantities|',
           '|---|---:|---|---|']
    for mark,row in marks.items():
        sheets=sorted({k for k,m,_,_ in loc if m==mark})
        lines.append(f'|{mark}|{counts[mark]}|{row["MOUNTING HEIGHT"]}|{", ".join(sheets) or "No instance"}|')
    lines+=['','## Assembly schedule','',
            '|Mark|Condition|Count|Items per installation|Contract reference|','|---|---|---:|---|---|']
    for pair,n in sorted(data['pairs'].items()):
        parts=', '.join(f'{q//n} × {code}' for (k,code),q in data['basket'].items() if k==pair)
        lines.append(f'|{pair[0]}|{pair[1]}|{n}|{parts}|{data["refs"][pair]}|')
    entries=stats.get('unresolved',[])
    lines+=['','## Reconciliation and exclusions','',
            'C3. Unresolved symbols outside the legend. No purchase or installed quantity is assigned.',
            *[f'- {sheet}, grid bay {bay}. Unresolved {shape}. Refer to the designer before procurement.'
                for sheet,bay,shape in entries],
            '' if entries else 'No positive unmatched closed contour found by this screen.',
            'Inspect symbols near hatching or overlapping linework before release. Lower correlation checks by sheet follow.',
            ', '.join(f'{k} {m} ({v:.2f})' for k,m,v in stats['ambiguous']) or 'None below the reporting threshold.',
            'At a quad outlet allow two duplex units with separate single-device assemblies. '
            'Treat junction covers and pull enclosures as dedicated assemblies. Confirm the fit, supply voltage '
            'and listing of each box and alarm before order, especially in damp or masonry construction.',
            f'Provide listed intumescent pads on rated boxes and keep opposite faces offset at least {data["gap"]} mm. '
            'Do not mount back-to-back. Field coordination and substrate details remain open.',
            'Wet service requires integral GFCI protection, a listed cast enclosure, gasketed wet-location '
            'plate and a hinged, lockable, weather-resistant EXTRA-DUTY while-in-use hood. '
            'These accessories lack matching catalogue lines. Carry the available box as a budget allowance '
            'pending a listed substitution. The hood has no priced line. Duct detection is installation only, '
            'with hardware by Division 23. Maintain separate emergency boxes and insulated IG conductors.',
            f'Price each line using the band earned by installed demand for that item. Add {data["spare"]}% '
            'once per pooled item and round up to the carton multiple. The purchase ledger carries the same '
            'net rate, including an allowance for installation units. Its extensions are excluded from the basket.',
            'For fully interchangeable parts the cheapest all-units rate at pooled volume is a lower bound '
            'on every split purchase. Apply that choice only inside a single approved product family.']
    if review:lines+=['','## Question for review','',review]
    return '\n'.join(lines)+'\n'


def issue(rec,data,review=''):
    takeoff=[dict(type_mark=m,description=row['DESCRIPTION'],quantity=data['counts'][m])
             for m,row in data['marks'].items()]
    place=[dict(sheet=sheet,type_mark=m,grid_bay=bay,condition=c,count=n)
           for (sheet,m,bay,c),n in sorted(data['loc'].items())]
    raw=bundle({'takeoff.csv':takeoff,'locations.csv':place,'bom.csv':data['bom'],
                'register.csv':register(rec,data),'basis.md':narrative(data,review)})
    return raw,replay(raw,data)


def replay(raw,data):
    """Reconstruct counts, unit prices, physical stock and net bill from exported rows."""
    from balance import reconcile
    # Each priced assembly has a unique type, condition and catalogue line.
    def field(product):
        return dict(file='purchase.zip',member='bom.csv',by=['for_type_mark','condition','line_item'],
                    product=product)
    pricing=dict(left=field({'quantity':'ea','unit_price':'USD/ea'}),
                 right=field({'extended_price':'USD'}),unit='USD',tolerance=0)
    if not reconcile(pricing,{'purchase.zip':raw})['ok']:
        raise ValueError('price extensions differ from serialized line quantities')
    values=reopen(raw)
    expected=Counter()
    for r in values['locations.csv']:
        expected[r['type_mark']]+=int(r['count'])
    if expected!=Counter({r['type_mark']:int(r['quantity']) for r in values['takeoff.csv']}):
        raise ValueError('inconsistent installed quantities')
    net=Counter()
    stock={}
    items=Counter()
    price_sum=Decimal(0)
    for r in values['bom.csv']:
        code,m,c=r['line_item'],r['for_type_mark'],r['condition']
        n=int(r['quantity'])
        if n<=0 or n*Decimal(r['unit_price'])!=Decimal(r['extended_price']):
            raise ValueError('wrong extension')
        if m=='(PURCHASE)':
            if c!='(STOCK)' or code in stock:raise ValueError('stock duplicated')
            stock[code]=n
        else:
            net[code]+=n
            items[(m,c),code]+=n
            price_sum+=Decimal(r['extended_price'])
    if items!=data['basket'] or price_sum!=data['total'] or set(net)!=set(stock):
        raise ValueError('allocation error')
    for r in values['bom.csv']:
        code=r['line_item']
        product=data['products'][code]
        if (product.price(net[code])!=Decimal(r['unit_price']) or stock[code]%product.carton or
            stock[code]*100<(100+data['spare'])*net[code]):
            raise ValueError('tier or stock error')
    return dict(installed=sum(expected.values()),pairs=len(data['pairs']),products=len(net),
                total=str(price_sum),drawn=data['stats']['drawn'],keyed=data['stats']['keyed'])
