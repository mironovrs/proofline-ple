"""Bind performance articles to the current dated clauses and computed design tables."""
import re
from lxml import etree
from recordset import plain,numeric,lookup
from power_study import active_revision
from collections import defaultdict


def declarations(p):
    delivered=p.scope.split('following sections:')[-1].split('. The following')[0]
    p.keys={s:plain(title) for s,title in re.findall(r'(\d\d \d\d \d\d) ([^;\n]+)',delivered)}
    if not p.keys:raise ValueError('empty scope')
    all_text=next(x for x in p.scope.splitlines() if x.startswith('3.9 '))
    p.manual={s:title for s,title in re.findall(r'(?m)^(\d\d \d\d \d\d(?:\.\d+(?: \d\d)?)?) \| (.+)$',p.scope)}
    p.manual.update({s:title for s,title in re.findall(r'(\d\d \d\d \d\d) ([A-Z][A-Z ,()/-]*)(?=[;.])',all_text)})
    p.manual.update(p.keys)
    p.titles={}
    for s in p.keys:
        xml=etree.fromstring(p.rec.raw('^'+s+r'\.SEC$'),etree.XMLParser(no_network=True,resolve_entities=False))
        p.titles[s]=plain(''.join(xml.find('STL').itertext()))
    p.reviewers=[]
    for a,b in re.findall(r'(?m)^([^|\n]+?) \| G \| ([A-Z]+)$',p.scope):
        p.reviewers.append((a.split(' (')[0].lower(),b))


def clauses(src):
    src=re.sub(r'IES-\d+ Rev \d+ .{0,55}?Page \d+ ','',plain(src))
    parts=list(re.finditer(r'(?<!\S)(\d{1,2}\.\d+)\s+(?=[A-Z])',src))
    result={}
    for j,m in enumerate(parts):
        piece=src[m.end():parts[j+1].start() if j+1<len(parts) else len(src)]
        text=re.split(r'(?<=\.) \d{1,2} [A-Z]',piece)[0].strip()
        if m[1] not in result:result[m[1]]=text
    return result


def efficiency(p):
    raw=p.rec.raw('^10CFR431')
    doc=etree.fromstring(raw,etree.XMLParser(no_network=True,resolve_entities=False))
    text=plain(' '.join(doc.itertext()))
    matches=re.findall(r'after (.+? \d+, \d{4}),',p.owner)
    date=matches[0] if matches else lookup(r'after ([A-Z][a-z]+ \d+, \d{4})',p.owner)
    selected=text.split('manufactured on or after '+date+', shall be no less')[1]
    row=lookup(r'Three-phase kVA Efficiency \(%\) kVA Efficiency \(%\) ([\d. ]+) Note',selected)
    values=list(map(float,row.split()))
    loading=numeric(r'efficiency values are at (\d+) percent',selected)
    tables=dict(zip(values[2::4],values[3::4]))
    ratings={tag:float(num) for tag,num in re.findall(r'(?m)^(T-\w+) ([\d.]+) ',p.rec.text('^SCB-'))}
    data={t:(v,tables[v]) for t,v in ratings.items()}
    return loading,date,data


def directives(p):
    declarations(p)
    sections=list(p.keys)
    def tag(pat):
        return next(key for key,val in p.keys.items() if re.search(pat,val))
    study,distribution,msb,gen,transfer,lights=map(tag,('POWER SYSTEM','DISTRIBUTION','SWITCHBOARD',
                                                        'ENGINE-GENERATOR','TRANSFER SWITCH','INTERIOR LIGHT'))
    group=[distribution,msb,gen,transfer]
    p.rules=defaultdict(lambda:defaultdict(list))
    p.register=[]
    def record(doc,clause,req,value,targets):
        if isinstance(targets,str):targets=[targets]
        p.register.append([f'R-{len(p.register)+1:03d}',doc,clause,req,value,', '.join(targets)])
    def insert(targets,title,text):
        if isinstance(targets,str):targets=[targets]
        for target in targets:p.rules[target][title].append(text)
    own=clauses(p.owner)
    ies=clauses(p.installation)
    owner=active_revision(p.rec,'OPR').name.replace('_',' ').replace('.docx','')
    local=p.rec.one('^IES-').name.replace('_',' ').replace('.pdf','')
    fed='UFC 3-520-01 Change 1'
    sow=p.rec.one('^SOW').name.replace('_',' ').replace('.docx','')
    code=plain(p.rec.text('G-001'))
    p.construction=lookup(r'Construction type ([\w-]+)',code)
    utility=lookup(r'(UP-\d+ Rev \d+)',p.utility)
    transformer=numeric(r'([\d.]+) kVA, \d+Y/',p.utility)
    source=numeric(r'primary ([\d.]+) MVA',p.utility)
    years=numeric(r'with (\d+) years of power system study',p.scope)
    for k,target in [('1.5',sections),('2.1',sections),('2.2',sections),('3.1',sections),('3.2',lights),
                      ('3.3',sections),('3.4',group),('3.5',study),('3.6',sections),('3.7',sections),('3.8',sections)]:
        line=next(t for t in p.scope.splitlines() if t.startswith(k+' '))[len(k)+1:]
        record(sow,k,line.split('.')[0],line.split('. ',1)[-1][:230],target)
    for k,targets in [('4.3',group),('5.1',distribution),('5.2',msb),('5.3',distribution),('5.4',[distribution,msb]),
                      ('5.5',[gen,transfer]),('5.6',lights),('5.7',[distribution,msb]),('6.1',group),('6.2',group+[lights]),
                      ('6.3',group+[lights])]:
        v=own[k]
        for sentence in re.split(r'\.\s+(?=[A-Z])|; ',v):
            record(owner,k,plain(v.split(':')[0])[:72],sentence[:360],targets)
    for k,targets in [('1.4',group),('1.5',sections),('4.1',distribution),('4.2',distribution),('4.3',distribution),
        ('4.4',distribution),('4.5',distribution),('4.6',distribution),('4.7',distribution),
        ('5.1',distribution),('5.2',[msb,distribution]),('5.4',group),('6.1',group),('7.2',group),
        ('8.1',msb),('9.1',group),('9.2',study),('10.1',gen),('10.2',gen),('10.3',gen),('10.4',gen),
        ('10.5',gen),('10.6',transfer),('10.7',gen),('11.1',lights),('11.2',lights),('11.3',lights),
        ('11.5',lights),('11.6',lights),('11.7',lights),('12.2',distribution)]:
        v=ies[k]
        for sentence in re.split(r'; |\. (?=[A-Z])',v[:600]):
            if len(sentence)>10:record(local,k,v.split(':')[0][:78],sentence[:290],targets)
    for k in ('3-1.1','3-2.1','3-4.1','3-4.1.1','3-4.1.2','3-6.3.1','3-12.1.1','3-12.1.2'):
        excerpt=p.code.split(k+' ')[-1]
        record(fed,k,excerpt.split('. ')[0][:84],excerpt[:275],distribution if k.startswith(('3-1','3-6')) else [distribution,msb])
    record('UFC 3-501-01','3-2.7.1','Feeder, branch, total voltage drop',
           f'{p.ordinary:g}%, {p.ordinary:g}%, {p.combined:g}% total',distribution)
    record(local,'4.7','Maximum emergency feeder voltage drop',p.emergency,distribution)
    record(local,'4.7','Total path limit including downstream branch, percent',p.combined,distribution)
    for k,item in p.feed.items():
        record('FDB-01 Rev 1','Table 1','Design current in A for '+k,item['design_a'],distribution)
        record('FDB-01 Rev 1','3','Remaining path drop after '+k+' in percent',
               round(item['total_headroom_pct'],6),distribution)
    record('SCB-01 Rev 1','3','Interrupting rating basis','Next listed rating subject to code floor',[distribution,msb])
    record('SCB-01 Rev 1','4','Motor contribution factor at 480 V',
           numeric(r'Add (\d+) times the full-load',p.sc),study)
    standard=plain(p.rec.text('^UFS_1-300'))
    if not ('UFS 1-300-02' in p.scope and 'sixth level' in standard and
            'two untitled text paragraphs' in standard and 'four levels' in standard):
        raise ValueError('check section format authority before applying list rules')
    for ref,term,value in [('2-3.3','Maximum subpart depth',6),('2-3.4','Upper-case articles','title case below articles'),
                          ('2-3.5','Maximum untitled paragraphs',2),('2-3.7','Project measurement system','inch-pound'),
                          ('2-3.8','Reconcile publications','cited references'),('A-2','Ordered listing levels',4)]:
        if ref not in standard:raise ValueError('check format clause '+ref)
        record('UFS 1-300-02',ref,term,value,sections)
    record(local,'4.6','Maximum raceway area fill in percent',p.fill,distribution)
    record(utility,'Service transformer','Use current service transformer, kVA',transformer,[study,msb])
    record(utility,'Utility availability','Primary short-circuit MVA',source,[study,msb])
    record('DD-03','2','Utility data supersede preliminary results',utility,[msb,distribution,study])
    record(sow,'3.5','Sealed study engineer experience in years',years,study)
    record('NFPA 70','Article 700','Emergency branch',p.life,[transfer,gen,lights])
    record('S-001','Structural notes','Seismic Design Category',lookup(r'Seismic Design Category (\w+)',p.ambient),group)
    record('48 CFR 11.002','(a)(1)(ii)','Performance requirements','Limit restrictions to actual need',sections)

    def manual(num):return 'Section '+num+' '+p.manual[num]
    p.common=(f'Submit operation and maintenance data under {manual("01 78 23")} and Army facility '
              f'data under {manual("01 78 24.00 10")}. Provide marked record drawings at closeout.')
    insert(study,'Scope of Studies',f'Perform short-circuit, protective device coordination and arc flash studies '
      f'on as-built data from the utility transformer secondary through each normal and standby bus, '
      f'including {", ".join(r["bus"] for r in p.fault)}. Analyze utility and generator sources in each '
      f'applicable operating mode. Use {utility}, {source:g} MVA primary and {transformer:g} kVA transformer. '
      f'The System Analyzer must be a registered professional electrical engineer with at least {years:g} years '
      'of relevant power system study experience. Seal the studies and submit for Designer of Record review.')
    insert(study,'Analysis and Settings',ies['9.2']+' Submit coordination curves and electronic trip settings '
           'for selective coordination. Apply the accepted settings and verify field operation. Deliver '
           'the incident energy analysis, labels, supporting calculations and editable model with the final report.')
    for sec in group:
        insert(sec,'Protection and Coordination',f'Comply with {manual(study)}. Coordinate electronic trip '
          'settings with both sources. Provide fully rated equipment without reliance on series combinations.')
    record('SCB-01 Rev 1','2','Three-phase fault method','Complex impedance and arithmetic motor contribution',
           [study,msb,distribution,transfer])
    for row in p.fault:
        panel=transfer if 'ATS' in row['bus'] else msb if row['bus']==next(iter(p.feed)) else distribution
        value=row['specified_rating_ka']
        insert(panel,'Short-Circuit Ratings',f'{row["bus"]}, {row["voltage_v"]} V. Minimum short-circuit '
          f'current rating {value:g} kA rms symmetrical. Available fault current {row["available_fault_ka"]:.3f} kA.')
        record('SCB-01 Rev 1','3',row['bus']+' minimum symmetrical kA',value,panel)
    insert(distribution,'Conductors',ies['4.1']+' '+ies['4.2']+' '+ies['4.3']+' '+ies['4.4']+
           ' Use insulated green copper equipment grounding conductors in each raceway.')
    insert(distribution,'Raceways',ies['4.5']+f' Limit raceway fill to {p.fill:g} percent. Include three phases, '
           'a full-size neutral and a grounding conductor per set. Use the same grounding size below 250 kcmil '
           'and one catalogue step smaller at and above 250 kcmil. Each parallel set requires a separate raceway.')
    insert(distribution,'Feeder Schedule',f'Keep each ordinary feeder within {p.ordinary:g}% voltage drop, '
           f'emergency feeders within {p.emergency:g}% and the complete path within {p.combined:g}%. '
           'Use the coordinated routes and correct the raceways identified below before installation.')
    for k,b in p.feed.items():
        insert(distribution,'Feeder Schedule',f'{k}. {b["sets"]} set(s) of four size {b["size"]} copper '
               f'conductors with size {b["egc_size"]} ground, each set in {b["raceway_in"]:g} in {b["material"]}. '
               'Conductor sizes are AWG below 250 and kcmil thereafter.')
        if b['raceway_in']!=b['model_raceway_in']:
            insert(distribution,'Feeder Schedule',f'{k} requires a model correction from '
                   f'{b["model_raceway_in"]:g} in to {b["raceway_in"]:g} in. Notify the Contracting Officer.')
    insert(distribution,'Panelboards',ies['5.1']+' '+ies['5.4']+
           ' Provide electronic trip breakers where required for selective coordination.')
    loading,date,transformers=efficiency(p)
    special=lookup(r'communications transformer (T-\w+)',p.owner)
    insert(distribution,'Dry-Type Transformers',f'Provide NEMA ST 20 transformers with 428 degrees F insulation. '
           f'Apply 10 CFR 431.196(a)(3), effective {date}, at {loading:g}% nameplate load regardless of '
           'manufacture date. Provide overload capacity at 104 degrees F ambient as scheduled.')
    low=numeric(r'(\d+) degrees C temperature rise capable',p.code)
    regular=numeric(r'\((\d+) degree C\) rise capable of carrying continuously 115',p.code)
    for t,(va,eff) in transformers.items():
        rated=t==special
        rise=low if rated else regular
        overload=numeric(fr'{rise:g} degrees? C\)? (?:temperature )?rise capable of carrying continuously (\d+)',p.code)
        insert(distribution,'Dry-Type Transformers',f'{t}. {va:g} kVA, minimum efficiency {eff:g} percent, '
           f'maximum temperature rise {rise*1.8:g} degrees F, continuous {overload:g} percent of nameplate.'+
           (' K-13 rated. Sound level at least 3 dB below NEMA ST 20.' if rated else ''))
        record('10 CFR 431.196','(a)(3), Table 3',f'{t} three-phase efficiency at {loading:g}% load',eff,distribution)
        record(fed,'3-1.1',t+' maximum temperature rise, deg F',rise*1.8,distribution)
        record(fed,'3-1.1',t+' continuous overload in percent',overload,distribution)
    service=next(iter(p.feed))
    bus=numeric(re.escape(service)+r' SWITCHBOARD .*? (\d+)A BUS',p.one)
    main=numeric(re.escape(service)+r' SWITCHBOARD .*? MAIN (\d+)A',p.one)
    insert(msb,'Service Entrance',f'{service} service entrance switchboard. {bus:g} A bus, {main:g} A '
       f'main, {p.lines[service].volts:g} V, three-phase, four-wire, solidly grounded. Provide electronic '
       'trip, ground-fault protection of equipment and ground-fault test provision. '+own['5.2']+' '+ies['5.4'])
    insert(msb,'Metering',ies['8.1'])
    record('E-601','Main switchboard','Service bus, A',bus,msb)
    record('E-601','Main switchboard','Service main, A',main,msb)
    for sec,sub,volts in [(msb,'3-4.1.1','480/277'),(distribution,'3-4.1.2','208/120')]:
        text=p.code.split(sub+' ')[-1]
        vpr=lookup(re.escape(volts)+r'(?: or 240/120)? L-N L-G N-G L-L ([\d,]+(?: [\d,]+){3})',text)
        surge=lookup(r'L-N (\d+kA L-G \d+kA N-G \d+kA L-L \d+kA)',text)
        loc=service if sec==msb else lookup(r'cascaded surge protection at panelboard (\w+)',p.owner)
        mcov=numeric(r'(\d+)% of nominal voltage '+('above' if sec==msb else 'for'),text)
        insert(sec,'Surge Protective Devices',f'Provide coordinated, cascaded surge protection at {loc}, '
          f'{volts} V. {ies["5.2"]} Provide Type 1 or Type 2 SPD on a dedicated breaker, complete '
          'assembly listed to UL 1449 and UL 1283. Include thermal and overcurrent protection and visual '
          f'status. VPR maxima in V for L-N, L-G, N-G and L-L respectively are {plain(vpr)}. '
          f'Single-pulse minima per mode, L-N {surge}. Provide MCOV of {mcov:g}% nominal, '
          'with the stricter NFPA 780 protection level where applicable. Include unlimited replacement '
          'of units destroyed by transients during warranty.')
        record(fed,sub,loc+' maximum VPR, V',plain(vpr),sec)
        record(fed,sub,loc+' minimum mode surge, kA',surge,sec)
    insert([msb,distribution,gen],'Grounding and Bonding',ies['6.1']+' '+ies['12.2']+
           ' Coordinate with '+manual('26 41 00')+'. Use exothermic welds or listed high compression '
           'connections below grade.')
    insert(group,'Seismic Restraints',f'Delegate anchorage and bracing to a registered professional engineer. '
        f'Submit sealed calculations to the Designer of Record for review. Seismic Design Category '
        f'{lookup(r"Seismic Design Category (\w+)",p.ambient)}. '+ies['7.2']+' See '+manual('26 05 48')+'.')
    insert(group,'Acceptance Testing',ies['9.1']+' Comply with '+manual('26 08 00')+'.')
    machines(p,own,ies,gen,transfer,lights,msb,distribution,insert,record,local)
    return p


def machines(p,own,ies,gen,transfer,lights,msb,distribution,insert,record,local):
    owner=active_revision(p.rec,'OPR').name.replace('_',' ').replace('.docx','')
    fuel=max(numeric(r'(\d+) hours at full load',own['5.5']),numeric(r'(\d+) hours at full load',ies['10.2']))
    p.fuel=fuel
    gen_data=plain(p.rec.text('^GEN-'))
    speed=numeric(r'(\d+) rpm',gen_data)
    frequency=numeric(r'/ speed (\d+) Hz',gen_data)
    insert(gen,'Standby Rating',f'Provide one stationary standby diesel engine-generator rated {p.gen_kw:g} kW / '
           f'{p.gen_kva:g} kVA at {p.gen_pf:g} power factor, {frequency:g} Hz, {speed:g} rpm, '
           '480Y/277 V three-phase four-wire with solidly grounded neutral. Provide brushless synchronous '
           'alternator, permanent magnet excitation, digital regulation and electronic isochronous governor. '
           'Use electric start with two batteries and a float charger. Use integral isolators and seismic snubbers.')
    insert(gen,'Fuel and Enclosure',f'{ies["10.1"].split("NFPA")[0].strip()} Provide NFPA 110 Class {fuel:g}, '
           f'Type 10, Level 1. Provide usable fuel for {fuel:g} hours at full load in a UL 142 '
           'double-wall sub-base tank with leak detection. Provide outdoor sound-attenuated aluminum enclosure. '
           +ies['10.3']+' '+ies['10.4'])
    freq=numeric(r'frequency deviation must not exceed (\d+)',ies['10.7'])
    band=numeric(r'recover to within (\d+) percent',ies['10.7'])
    insert(gen,'Load Acceptance',f'ISO 8528 class G2. On application and rejection of each step, limit '
           f'transient voltage dip to {p.dip:g} percent and frequency deviation to {freq:g} percent. '
           f'Recover to within {band:g} percent of rated voltage within {p.recovery:g} seconds. '
           'Demonstrate the scheduled step sequence under witnessed field testing.')
    for r in p.steps:
        insert(gen,'Load Acceptance',f'Step {r["step"]}. {r["loads"]}. Start {r["step_kva_start"]:.2f} kVA '
             f'after {r["prior_running_kva"]:.2f} kVA running. Calculated dip {r["voltage_dip_pct"]:.3f} percent '
             f'and recovery {r["recovery_s"]:.3f} seconds.')
    insert(gen,'Performance Testing',ies['10.5']+' Verify run time from certified full-load consumption and usable volume.')
    record(owner,'5.5','Fuel capacity at full load, hours',fuel,gen)
    record('GEN-1','Standby rating','Standby output in kW',p.gen_kw,gen)
    record('GEN-1','Subtransient reactance','Saturated Xd" per unit',p.xd,gen)
    record('GSB-01 Rev 1','5','All emergency loads required at first pickup',
           ', '.join(q[0] for q in p.rec.book('M-601')['Generator transfer loads'][1:] if q[2]==p.life),gen)
    record('GSB-01 Rev 1','6','Minimum stages at specified dip and recovery limits',len(p.steps),gen)
    for k,v in [('Transient dip, percent',p.dip),('Recovery, seconds',p.recovery),
                ('Recovery band, percent',band),('Frequency deviation, percent',freq)]:
        record(local,'10.7',k,v,gen)
    announce=lookup(r'remote annunciator at the ([^.;]+)',own['5.5'])
    insert([gen,transfer],'Annunciation',f'Provide remote annunciator at the {announce}. '
           'Coordinate alarms, wiring and indications between set and transfer switches.')
    insert(transfer,'Transfer Duty',ies['10.6']+' Switch the neutral. Use UL 1008 listed switches on '
           '480Y/277 V three-phase four-wire systems. Provide a mechanical and electrical interlock to '
           'prevent paralleling the two sources. Use the following continuous ratings.')
    for t,amps in re.findall(r'([\w-]+) AUTOMATIC TRANSFER SWITCH [^:]{1,39}? (\d+)A BUS',p.one):
        duty=('NFPA 70 Article 700 emergency life safety. Restore power within 10 seconds. '
              'Provide bypass-isolation for maintenance without interruption.' if t==p.life else
              'NFPA 70 Article 702 optional standby. Standard transfer switch without bypass-isolation.')
        insert(transfer,'Transfer Duty',f'{t}, {amps} A. '+duty)
        record('E-601','Transfer equipment',t+' continuous rating, A',int(amps),transfer)
    insert(transfer,'Performance Testing','Verify phase sequence, neutral transfer, source failure, time delays, '
           'retransfer, remote annunciation and bypass-isolation operation at the life-safety switch.')
    cct=numeric(r'interior (\d+) K',own['5.6'])
    cri=numeric(r'CRI (\d+)',ies['11.1'])
    troffer=numeric(r'troffers (\d+)',ies['11.2'])
    linear=numeric(r'linear ambient (\d+)',ies['11.2'])
    down=numeric(r'downlights (\d+)',ies['11.2'])
    insert(lights,'Interior Sources',f'Provide catalogue LED luminaires, {cct:g} K, CRI {cri:g} minimum. '
           f'Minimum luminaire efficacy, in lumens per watt, is {troffer:g} for troffers, {linear:g} for linear '
           f'ambient and {down:g} for downlights. Use integral 0-10 V dimming drivers to 10 percent output. '
           'Base light output on tested luminaire photometry.')
    insert(lights,'Lighting Operation',ies['11.3']+' Provide daylight-responsive dimming for south and east offices. '
           'Use the standard dimming range in training rooms. Supply exit signs and egress lighting from the '
           'life-safety generator branch through '+p.life+'. '+ies['11.5']+' Provide UL 924 relays to force '
           'full output of controlled egress luminaires upon loss of normal power.')
    insert(lights,'Illumination Criteria',f'The Designer of Record provides the photometric plan. Use the coordinated '
           f'fixture quantities in the design analysis. Limit building interior lighting density to {p.allowance:g} W/ft². '
           f'The issued calculation yields {p.lpd:.5f} W/ft². Use a one-foot grid, 2.5 ft work plane and '
           f'0.81 light loss factor with {100*p.tol:g} percent target tolerance. Uniformity is average over minimum.')
    groups=defaultdict(list)
    for s in p.lights:groups[s['target_fc'],s['uniformity_limit']].append(s['space'])
    for (fc,u),ids in groups.items():
        insert(lights,'Illumination Criteria',f'Rooms {", ".join(ids)}. Minimum Average {fc:g} footcandles. '
               f'Uniformity {u:g} to 1 maximum.')
    for k,v in [('Interior CCT, K',cct),('Minimum CRI',cri),('Minimum troffer lm/W',troffer),
                ('Minimum linear lm/W',linear),('Minimum downlight lm/W',down)]:
        record(owner if 'CCT' in k else local,'5.6' if 'CCT' in k else '11.1' if 'CRI' in k else '11.2',k,v,lights)
    record(local,'11.7','Maximum building lighting power density, W/ft2',p.allowance,lights)
    record('PCB-01 Rev 1','4','Grid pitch, ft',1,lights)
    record('PCB-01 Rev 1','1','LED light loss factor',.81,lights)
    record('E-501','Note 6','Emergency override relay','UL 924',lights)
    for target,label in [(gen,'engine-generator set'),(transfer,'automatic transfer switch'),
                         (lights,'LED luminaires'),([distribution,msb],'surge protective devices')]:
        v=numeric(label+r' (\d+) years',own['6.2'])
        insert(target,'Warranty Requirements',f'Provide a {v:g}-year warranty on {label}.')
        record(owner,'6.2',label+' warranty, years',v,target)
    for target,label in [(gen,'engine-generator set'),(transfer,'transfer switch'),(lights,'lighting controls'),(msb,'switchboard')]:
        v=numeric(label+r' (\d+) hours',own['6.3'])
        insert(target,'Operations Training',f'Provide {v:g} hours of hands-on {label} training for facility personnel. '
               'Demonstrate normal operation, adjustments, test procedures and fault recovery.')
        record(owner,'6.3',label+' training, hours',v,target)
