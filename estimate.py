"""Material takeoff. Keep the installation ledger separate from the stock ledger."""
from collections import Counter,defaultdict
from dataclasses import dataclass
from decimal import Decimal
import re
from recordset import plain,lookup
from issue import bundle,reopen
import listings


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
    import symbols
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
    from tiered import assign
    return assign(needs,products)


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


def assemble(marks,paired,products,holds=None):
    needs=[]
    refs={}
    for (m,c),n in paired.items():
        desc=marks[m]['DESCRIPTION']
        pair=m,c
        sections=[]
        exposed=listings.requirements(desc,c)
        for role,per in exposed.items():
            options=[k for k,p in products.items() if listings.permits(p,role)]
            if options:needs.append((pair,n*per,options))
            elif holds is not None:holds[pair,role]+=n*per
            else:raise ValueError('unpriced required component '+role)
        if exposed:sections+=['26 05 33 §2.5']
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
            if not exposed:part('BOX','DRY','BOX, PULL')
            sections+=['26 05 33 §2.7']
        elif 'BOX, JUNCTION' in desc:
            if not exposed:
                square()
                part('COVER','DRY','FLAT BLANK')
            sections+=['26 05 33 §2.8']
        elif 'RECEPTACLE' in desc:
            multiplicity=2 if 'QUADRAPLEX' in desc else 1
            if c=='IG':
                part('DEVICE','ISOLATED-GROUND')
                part('ACCESSORY','ISOLATED-GROUND')
                sections+=['26 20 00 §2.2']
            elif exposed or 'GROUND-FAULT' in desc:
                part('DEVICE','GFCI WEATHER-RESISTANT WET',times=multiplicity)
                sections+=['26 20 00 §§2.3–2.5']
            elif 'DUPLEX' in desc or 'QUADRAPLEX' in desc:
                part('DEVICE','DRY GENERAL',times=multiplicity)
                sections+=['26 20 00 §2.1']
            else:raise ValueError('unpriced outlet type')
            if exposed:
                if 'wet_box' not in exposed:raise ValueError('unrecognized outdoor receptacle')
            elif c=='DRY-MASONRY':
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
            if not exposed:
                if c=='DRY-MASONRY' and 'STATION' in desc:
                    part('BOX','MASONRY')
                    sections+=['26 05 33 §2.3']
                else:square()
            sections+=['28 31 76 §§2.1–2.2']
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


def prepare(rec,inventory=None,*,basis_name='basis.md'):
    import symbols
    separation=specification(rec)
    products,spare=catalogue(rec)
    marks,loc,stats=inventory or symbols.census(rec)
    pairs=Counter()
    counts=Counter()
    for (sheet,m,b,c),q in loc.items():
        pairs[m,c]+=q
        counts[m]+=q
    holds=Counter()
    basket,refs=assemble(marks,pairs,products,holds)
    bom,net,total=price(basket,products,spare)
    data=dict(marks=marks,loc=loc,stats=stats,counts=counts,pairs=pairs,refs=refs,basket=basket,
              products=products,spare=spare,gap=separation,bom=bom,net=net,total=total,holds=holds)
    data['clauses']=register(rec,data,basis_name)
    return data


def references(rec):
    """Resolve the actual issued filenames rather than printing descriptive aliases."""
    single={key:rec.one(pat).name for key,pat in {
        'legend':r'^E-.*_symbol_legend.*\.png$', 'schedule':r'^E-.*device.*schedule.*\.md$',
        'walls':r'^A-.*partition.*\.png$', 'wiring':r'^26_20', 'boxes':r'^26_05',
        'fire':r'^07_84', 'alarm':r'^28_31','catalogue':r'^device_catalogue'}.items()}
    for role,pattern in [('keynotes',r'^E-.*device_plan.*\.png$'),
                         ('large',r'^E-.*enlarged.*\.png$'),('change',r'^ADD-.*\.md$')]:
        files=sorted(q.name for q in rec.matches(pattern))
        if not files and role!='change':raise ValueError('missing plan titles')
        if len(set(files))!=len(files):raise ValueError('unclear source title')
        single[role]=', '.join(files)
    return single


def register(rec,data,basis_name='basis.md'):
    import symbols
    marks,counts,stats=[data[k] for k in ('marks','counts','stats')]
    manual=rec.one('^takeoff_criteria')
    price=rec.one('^price_list')
    names=references(rec)
    rev=' '.join(stats['revision']) or 'Base drawings'
    gap=data['gap']
    pct=data['spare']
    results=[]
    def record(code,document,clause,value,test):
        results.append(dict(family=code,document=document,clause=clause,value=value,how_satisfied=test))
    record('E-01',manual.name,'C1-C9',sum(counts.values()),'Takeoff sums the location ledger by scheduled mark.')
    record('E-02',names['legend'],'Note 1',len(marks),'Align the legend with '+names['schedule']+'.')
    record('E-03',names['legend'],'Note 4',', '.join(k for k in marks if not counts[k]) or 'None','Keep unused marks at zero.')
    record('E-04',names['legend'],'Note 5','0 charged outside legend','Filter candidates against the issued graphics.')
    record('E-04b',names['legend'],'Note 5',len(stats.get('unresolved',[])),'Check the inner contour and list exceptions by sheet and bay.')
    record('E-05',manual.name,'C1','One entry per installation',
           f"Suppress screened references. Reconcile adjacent views. Removed {stats.get('dropped',0)} duplicate sightings.")
    record('E-06',manual.name,'C5',stats['keyed'],'Count bays, plant, PDUs and egress doors per the keynotes on '+names['keynotes']+'.')
    record('E-07',manual.name,'C6',rev,'Check date and scope against '+(names['change'] or 'the applicable issue blocks')+'.')
    record('E-08',manual.name,'C7',stats['panels'],'Use panel identifiers and common wall ties in '+names['large']+'.')
    record('E-09',manual.name,'§3.2',len(data['loc']),'Sheet and bay ledger exported before aggregation.')
    record('E-10',manual.name,'C9',len(data['pairs']),'Use the same per-condition base for assembly demand.')
    record('E-11',manual.name,'C8','Mount and branch first','Read '+names['schedule']+
           '. Apply the damp hatch then nearest centreline for other wall devices in '+names['walls']+'.')
    holds=data['holds']
    record('E-12',names['boxes'],'§3.2',f"{len(data['net'])} items priced, {len(holds)} open selections",
           'Filter '+names['catalogue']+' against '+names['wiring']+' and '+names['alarm']+
           '. Resolve unavailable assemblies before release.')
    wet=sum(q for (pair,role),q in holds.items() if role=='hood')
    record('E-13',names['wiring'],'§§2.3–2.5',f'{wet} extra-duty hoods pending',
           'Wet GFCI, listed cast enclosure, gasketed plate and hood. Exclude dry-only substitutions.')
    record('E-14',names['fire'],'§3.1',f'{gap} mm minimum','Listed pads on rated boxes. No back-to-back placement. Field separation remains unverified.')
    heights=', '.join(f"{m} {row['MOUNTING HEIGHT']}" for m,row in marks.items())
    record('E-15',names['schedule'],'Mounting height',heights,'Read to device centre where a height is given.')
    record('E-16',names['wiring'],'§2.2','1 per IG device','Carry a separate insulated grounding conductor.')
    record('E-17',names['wiring'],'§3.2','Dedicated box','Keep the emergency branch separate from normal service.')
    record('E-18',rec.one(r'^OPR.*\.md$').name,'§4',f'{pct}%','Apply spare allowance once after aggregating net demand.')
    record('E-19',price.name,'Carton column','Whole cartons','Ceiling division on the enlarged total.')
    record('E-20',price.name,'Item bands','Net quantity per item','Use line-specific break points before carton rounding.')
    record('E-21',manual.name,'§4',f"{data['total']:.2f}",'Reconcile decimal extensions of attribution rows alone.')
    record('E-22',manual.name,'§3.5',basis_name,'Count, drawing issues, exceptions, condition assignments and stock.')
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
           (f'Match lines. Merged {stats["dropped"]} repeated sights within six reference pixels. '
            'Each group uses one sight per view at most. Require all distances within the group to pass, '
            'then minimize group count and squared position errors. Assign power overlaps by grid quadrant '
            'where available, then use the observed point nearest the centre. '
            f'Largest paired gap {stats["largest_overlap"]:.2f} pixels. '
            f'Review {stats["ambiguous_grouping"]} regions with more than one minimum-count partition, '
            f'including {stats["tied_grouping"]} ties on position. '
            f'Check sheet ownership in {stats["disputed"]} groups without a matching quadrant.'
            if 'largest_overlap' in stats else 'Check all match lines for duplicate symbols before release.'),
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
        lines.append(f'|{pair[0]}|{pair[1]}|{n}|{parts or "Hold for listed selection"}|{data["refs"][pair]}|')
    if data['holds']:
        lines+=['','## Unpriced requirements','',
                '**Procurement hold.** The installed basket excludes the following required components. '
                'Obtain listed products, manufacturer evidence and rates before authorizing an order. '
                'Counts below are net requirements before spare stock and carton rounding. '
                'Where an outlet is explicitly weather-resistant, apply its enclosure requirement even if '
                'the wall itself is dry. Keep the assigned location code.','',
                '|Mark|Condition|Missing listed component|Net units|','|---|---|---|---:|',
                *listings.rows(data['holds'])]
    if 'registration' in stats:
        few,many,exact,changed=stats['registration']
        compare=', '.join(f'{k} ({lo} to {hi})' for k,lo,hi in changed)
        lines+=['','## Registration sensitivity','',
                'Stress each plotted centre by up to one reference pixel in any direction. '
                'Each pair can change separation by at most two pixels. '
                +('Repeat the merge at eight and four pixels. ' if exact else
                  'Use conservative view counts where the overlap exceeds the search limit. ')+
                f'The minimum grouped count stays between {few} and {many} for these detections. '
                'The actual installation count still needs a field check. Nearby distinct devices '
                'may merge even with a unique grouping. Confirm owners and match lines before purchase.',
                ('Check these marks first. '+compare+'.' if changed else
                 'All mark counts were stable under this displacement test.')]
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
            'Check product and substrate compatibility before purchase. Duct detection is installation only, '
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
                'register.csv':data['clauses'],'basis.md':narrative(data,review)})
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
    locations={}
    expected=Counter()
    for r in values['locations.csv']:
        key=tuple(r[k] for k in ('sheet','type_mark','grid_bay','condition'))
        qty=int(r['count'])
        if key in locations or qty<=0 or not all(key):
            raise ValueError('each location needs one positive count')
        locations[key]=qty
        expected[r['type_mark']]+=qty
    if locations!=dict(data['loc']) or sum(expected.values())!=data['stats']['drawn']+data['stats']['keyed']:
        raise ValueError('changed location, condition or scope')
    marks={}
    for r in values['takeoff.csv']:
        m=r['type_mark']
        spec=data['marks'].get(m)
        if m in marks or not spec or r['description']!=spec['DESCRIPTION']:
            raise ValueError('duplicate or incorrect schedule entry')
        marks[m]=int(r['quantity'])
    if marks!={k:expected[k] for k in data['marks']} or set(expected)-marks.keys():
        raise ValueError('inconsistent installed quantities')
    if sorted(values['register.csv'],key=lambda x:x['family'])!=sorted(
            ({k:str(v) for k,v in row.items()} for row in data['clauses']),key=lambda x:x['family']):
        raise ValueError('requirement or source changed after planning')
    net=Counter()
    stock={}
    items=Counter()
    price_sum=Decimal(0)
    for r in values['bom.csv']:
        code,m,c=r['line_item'],r['for_type_mark'],r['condition']
        record=data['products'].get(code)
        if not record or (r['description'],r['unit'])!=(record.name,record.unit):
            raise ValueError('incorrect catalogue label or unit')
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
    if 'holds' in data:
        listings.check(data['marks'],data['pairs'],data['products'],items,data['holds'],
                       values['basis.md'].decode('utf-8'))
    for r in values['bom.csv']:
        code=r['line_item']
        product=data['products'][code]
        # The unique smallest multiple which covers demand plus spares.
        required=(100+data['spare'])*net[code]
        if (product.price(net[code])!=Decimal(r['unit_price']) or stock[code]%product.carton or
            not (stock[code]-product.carton)*100<required<=stock[code]*100):
            raise ValueError('tier or stock error')
    return dict(installed=sum(expected.values()),pairs=len(data['pairs']),products=len(net),
                total=str(price_sum),drawn=data['stats']['drawn'],keyed=data['stats']['keyed'])
