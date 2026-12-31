"""Cooling plant schedules with a schedule-to-simulation replay and independent annual sums."""
import csv
import math
import io
import re
import numpy as np
from types import SimpleNamespace as NS
from shapely import Polygon
from exports import canvas,caption,drawing,outline
from issue import bundle,reopen
from recordset import plain,lookup,sheets,dxf
import cooling as c
import lifecycle as l


def cell_tag(p,a):
    x=a.cell
    return dict(MODEL=x.name,GPM=a.Q[0]/a.n,FANHP=x.hp,MOTOREFF=x.eff,MOTORPOLES=x.poles,
                MOTORENCL=x.enclosure,ELIMINATOR=a.cls,DRIFT=p.elim[a.cls],MATERIAL=a.mat,
                OPWEIGHT=x.weight,SOUNDLW=x.sound)


def plant_tag(p,a):
    return dict(CELLS=a.n,GPMTOTAL=a.Q[0],WBDESIGN=p.design,CWSDESIGN=a.cws,
                RANGEDESIGN=a.dp.spread[0],APPROACHDESIGN=a.cws-p.design,CWSMIN=a.F[0],
                CWSOFFSET=a.O[0],COC=a.cycles[0],BASINCLR=p.under,EVAPMETHOD=a.method,
                BASINHEATER='YES' if p.winter<=32 else 'NO',BLOWDOWNCTRL='YES',EQUALIZING='YES')


def tower_plan(p,q,a):
    d,m=canvas(2,{'M-CTWR-SCHD':7,'M-CTWR-PLAN':4,'M-ZONE':8,'M-FRAME':3,'M-ANNO':2,'G-TBLK':7})
    g=q.zone
    x,y,X,Y=g.bounds
    def mark(layer,s,t,u,sz=1.1,centre=False):caption(m,layer,s,t,u,sz,centre)
    outline(m,'M-ZONE',*g.bounds)
    for frame,limit in q.frames:
        left,bot,right,top=g.intersection(frame).bounds
        outline(m,'M-FRAME',left,bot,right,top)
        mark('M-FRAME',f'{limit:g} PSF',.5*(left+right),top-2,1.1,True)
    for pt in p.intake:
        if pt.distance(g)>2*p.space:continue
        m.add_circle((pt.x,pt.y),p.space,dxfattribs={'layer':'M-ZONE'})
        mark('M-ANNO',f'INTAKE / {p.space:g} FT',pt.x,pt.y,1.,True)
    def row(tag,values,x0,y0):
        for i,(k,v) in enumerate(values.items()):
            val=v if isinstance(v,str) else f'{v:.10g}'
            mark('M-CTWR-SCHD',tag+' '+k+' '+val,x0,y0-2.55*i,1.02)
    for i,(geom,lim) in enumerate(a.loc):
        tag='CT-'+str(i+1)
        outline(m,'M-CTWR-PLAN',*geom.bounds)
        mark('M-ANNO',tag,geom.centroid.x,geom.centroid.y,1.4,True)
        row(tag,cell_tag(p,a),x+34*(i%4),y-13-34*(i//4))
    row('PLANT',plant_tag(p,a),x+139,Y-1)
    H=Y+13
    B=y-16-34*math.ceil(a.n/4)
    outline(m,'G-TBLK',x-6,B,x+180,H)
    mark('G-TBLK',q.name+'   /   COOLING TOWER REPLACEMENT    •    REV C',x,Y+6,2.1)
    mark('G-TBLK','ROOF PLAN    /    FT    /    NORTH UP',x+111,Y+6,1.32)
    mark('G-TBLK',f'M-401 C   /   S-401 C    |    CLEARANCE {a.cell.gap:g} FT ON ALL FACES     |    MATCH BASINS, VFD + ISOLATION PER CELL',
         x,y-6,1.22)
    mark('G-TBLK','SCHEDULE   /   GPM, HP, PERCENT, LB, dBA    |    FLOW AT DESIGN WITH ALL MACHINES',x,B+4,1.12)
    return drawing(d)


def worktables(p,q,a):
    d,z=a.dp,a.z
    result={}
    result['DesignPoint']=[p.design,q.duty,d.heat[0],a.Q[0],d.spread[0],d.approach[0],d.cws[0],d.cwr[0],
        d.frac[0],int(d.cells[0]),p.failure,a.loss.cap[0],p.winter]
    result['OffDesign']=np.column_stack([p.wet,p.dry,p.hours,q.load,z.chillers[0],z.cells[0],z.vol[0],
        z.air[0],z.plr[0],z.spread[0],z.cws[0],z.cwr[0],z.chiller[0],z.fan[0],z.pump[0],z.kw[0],
        a.record[0,:,3]])
    result['WaterBalance']=[a.method.lower(),*a.annual[0],a.day[0,3],a.cycles[0],a.lim[0],a.index[0]]
    result['Energy']=[*a.energy[0],a.demand[0],q.spare]
    s=a.cost
    result['LifeCycleCost']=[p.rate,p.end,p.erect,p.upv_e,p.upv_w,p.upv_non,s.inv,s.en[0],
        s.water[0],s.routine[0],s.pve[0],s.pvw[0],s.pvo[0],s.replace,s.salvage,s.lcc[0],
        a.baseline.cost.lcc[0],a.saved]
    return result


def headings(p,key):
    line=next(x for x in p.dc.splitlines() if x.startswith(key+' | '))
    return line.split(' | ',1)[1].split(' - ')[0].split(', ')


def book(p,q,a):
    import xlsxwriter
    buf=io.BytesIO()
    wb=xlsxwriter.Workbook(buf,{'in_memory':True,'strings_to_formulas':False,'strings_to_urls':False})
    wb.set_properties(dict(title=q.name+' / cooling plant selection',author='Proofline'))
    title=wb.add_format(dict(bold=True,font_color='white',bg_color='#163C52',align='center',valign='vcenter',
                              text_wrap=True,font_size=10))
    def fmt(bg,color,number=None):
        spec=dict(bg_color=bg,font_color=color,font_size=10,align='right' if number else 'left',
                  valign='vcenter',indent=1)
        if number:spec['num_format']=number
        return wb.add_format(spec)
    keys=[fmt(bg,'#C9FFF0') for bg in ('#19394D','#21475D')]
    normal=[fmt(bg,'#162C3A') for bg in ('#F3F8F9','#E0F0EE')]
    nums=[[fmt(bg,'#162C3A',mask) for bg in ('#F3F8F9','#E0F0EE')]
          for mask in ('#,##0.00000','#,##0.00;[Red](#,##0.00)','0','0.0000%')]
    for name,rows in worktables(p,q,a).items():
        sheet=wb.add_worksheet(name)
        sheet.hide_gridlines(2)
        sheet.set_tab_color('#118270' if name!='LifeCycleCost' else '#204B6C')
        sheet.set_footer('&L'+q.name+'    /    '+name+'&R&P of &N')
        sheet.fit_to_pages(1,0)
        cols=headings(p,name)
        if name=='OffDesign':
            sheet.set_landscape()
            sheet.freeze_panes(1,3)
            sheet.repeat_rows(0)
            sheet.set_row(0,39)
            for j,text in enumerate(cols):
                sheet.set_column(j,j,max(14,len(text)+3))
                sheet.write_string(0,j,text,title)
            if rows.shape[1]!=len(cols):raise ValueError('bin columns')
            for i,r in enumerate(rows):
                for j,v in enumerate(r):
                    sheet.write_number(i+1,j,float(v),nums[2 if j in (4,5) else 0][i%2])
            sheet.autofilter(0,0,len(rows),len(cols)-1)
        else:
            sheet.set_column(0,0,44)
            sheet.set_column(1,1,29)
            for j,(k,v) in enumerate(zip(cols,rows,strict=True)):
                sheet.set_row(j,25)
                sheet.write_string(j,0,k,keys[j%2])
                if isinstance(v,str):sheet.write_string(j,1,v,normal[j%2])
                else:
                    idx=1 if k.endswith('_USD') else 2 if k.endswith('_yr') or k=='CellsInService' else 3 if k=='DiscountRate' else 0
                    sheet.write_number(j,1,float(v),nums[idx][j%2])
    wb.close()
    return buf.getvalue()


def register(p,plans):
    out=[]
    def add(source,clause,req,value,bound='package'):
        out.append(dict(id=f'R{len(out)+1:03d}',document=source,clause=clause,
                        requirement=req,value=str(value),items_bound=bound))
    for doc,lines in [
        ('DC-02',[('2','Scope and precedence','Rev 3'),('3','Design loads and chilled-water temperatures','M-601 and M-603'),
             ('4','Selection','Highest compliant life-cycle net savings'),
             ('5.1','Airport FM-15 and FM-16 observations',p.station),('5.2','Adjusted annual 1% wet bulb F',p.design),
             ('5.2','Failure wet bulb F',p.failure),('5.3','2 F wet / 5 F dry joint bins',len(p.hours)),
             ('5.3','Annual hours',sum(p.hours)),('5.4','99.6 percent dry bulb F',p.winter),
             ('5.5','Pressure Pa',p.pressure),('5.5','Heat rejection','500 gpm times range'),
             ('6.1','Matched cells','Integer multiple of machines, VFD'),('6.2','Water flow','Dedicated constant-speed pumps'),
             ('6.3','Redundancy','One cell down, design flow retained'),('6.4','Pump model','Static and quadratic head'),
             ('6.5','Chiller staging','Smallest available count'),('6.6','Cell staging','Wet every active cell'),
             ('6.7','Reset','Floor and wet bulb plus offset'),('6.8','Bounds','Cap wet bulb only in correlation'),
             ('6.9','Rated performance','Full fan, all machines'),('6.10','Coincident demand','Maximum bin'),
             ('7','Reported evaporation formulation',next(iter(plans.values())).method),('7','Cost formulation','SATURATED-EXIT'),
             ('8','Issue package','Schedule and workbook per plant'),('9','Binding constraint','Minimum relative margin'),
             ('9.1','Resolve competing editions','Conflicts recorded in basis'),('Appendix A','DXF and workbook','A.1 and A.2')]),
        ('UFC 3-410-01',[('2-4.2.4','Tower wet bulb adder F',p.adder)]),
        ('PBS-P100',[('5.1.3','Evaporation percentile under failure',p.exception),
             ('5.3.2.3','Basin underside clearance ft',p.under),('5.3.2.3','Cooling tower controls','VFD, equalization and isolation'),
             ('Table 5.2','Air intake minimum ft',p.space),('5.3.3.11','Water contact','Exclude galvanized steel')]),
        ('RFI-031',[('Response 1','Distinct sizing and failure bases','Both adjusted'),
             ('Response 2','Setpoint policy','Wet bulb reset'),('Response 3','Adopted editions','UFM 2026 and M-401 Rev C')]),
        ('RFI-034',[('Response 1','Coincident exhaust motors','Deduct from affected MCC'),
                    ('Response 2','Other panels','Retain field schedule')]),
        ('23 65 00',[('1.2','Certification','CTI STD-201'),('2.1','Acceptable range','CTX Series C'),
            ('2.2','Contact surfaces','Stainless steel'),('2.3','Maximum drift percent',p.driftmax),
            ('2.4','Blowdown','Automatic conductivity controller and chemical feed'),
            ('2.5','Fan motor','TEFC, VFD and energy conservation'),('2.6','Sound power dBA',p.sound),
            ('2.7','Equalizers and valves','Required'),('3.1','Supports','Within issued zone')]),
        ('VD-01',[('1','Nominal point F','95/85/78'),('2','Frame load','Operating weight'),
                  ('3','Hydraulic limits','Check with model limits'),('4','Drive data','VD-02'),
                  ('5','Material','Non-galvanized wetted surfaces'),('6','Fill','VD-04'),('7','Inlet spacing','Per model, all faces')]),
        ('VD-02',[('FanData','Fan performance','Cube with air flow'),('MotorData','Efficiency','Premium TEFC'),
                  ('Drives','Input power','Include motor and VFD losses')]),
        ('VD-03',[('1','Procured performance objects','M-601'),('2','Entering temperatures','Warranty window'),
                  ('3','Tube velocity','Per chiller, equal flow')]),
        ('VD-04',[('1','Drift','Design cell flow times air fraction'),('2','Fill','F-VF')]),
        ('VD-05',[('BudgetPricing','Cell price','Base construction'),('Options','Material and accessory adders','Installed per cell'),
                  ('Installation','Lift, connections, plant controls',str(p.fix)),
                  ('ServiceLife','Controls excluded from replacement','Service life by material')]),
        ('10 CFR 431',[('431.25(h) Table 5','60 Hz enclosed six pole','NEMA B')]),
        ('M-401',[('Rev C','Zone and outside air intake locations','Current plan coordinates')]),
        ('S-401',[('Note 1','Superimposed loading','Service loads'),('Note 2','Frame placement','One zone per support'),
                  ('Note 3','Roof pressure','Operating lb / support ft²')]),
        ('UFM 3-230-13',[('5-2.1.3','Loss factor per degree F',.001),('5-3.5.7','Silica limit in cycles',p.silica_limit),
             ('A-1.1','Practical scaling index','2 pHs less equilibrium pH'),('A-2.1','Saturation pH','A, B, C and D'),
             ('Table A-2','Factor B','Linear interpolation'),('A-2.2','Equilibrium pH',p.ph_eq)]),
        ('WT-01',[('1','Supply','Class A+ reclaimed'),('2','Latest complete dissolved sample',p.date),
             ('2','Calcium hardness as CaCO3',p.ca),('2','Measured residue mg/L',p.tds),
             ('3','Fixed alkalinity ppm',p.alk),('4','Minimum PSI at design CWR',p.psi_min),
             ('4.1','Factors','A, C, D from concentrations'),('5','Sewer limit','Peak day'),
             ('6','Treatment USD per kgal',p.treat)]),
        ('PW-LTR-014',[('1','Firm plant limits','No transfers'),('2','Peak day','24 hours at design, controls active'),
             ('3','Sewer','Blowdown only'),('4','Metering','Each plant'),('5','Water and sewer USD/kgal',f'{p.water_price}, {p.sewer}')]),
        ('PW-LTR-019',[('1','Allocation amendment','Use amended annual volume'),('2','Other terms','Unchanged')]),
        ('UT-01',[('1','Energy USD/kWh',p.kwh),('1','Demand USD/kW/month',p.demand),('2','Ratchet','12 months at peak')]),
        ('EC-01',[('1','Net savings','Mutually exclusive alternatives'),('2','Base date','FY '+str(p.year+1)),
             ('3','Construction years',p.erect),('4','FEMP release',p.year),('5','Reference','Basic equipment per plant'),
             ('6','Water priced on','Saturated exit for both'),('7','Study period years',p.end),('8','Reporting','LifeCycleCost')]),
        ('10 CFR 436',[('436.18(e)','Mutually exclusive investment comparison','Select highest positive net savings'),
             ('436.20','Net savings','Basic life-cycle cost less proposed life-cycle cost'),
             ('436.14(a)','Real discount rate',p.rate),('436.14(b)','Fuel escalation','DOE commercial'),
             ('436.14(d)(2)(i)','Longest service life',p.end-p.erect),('436.14(f)','Investment','Base date'),
             ('436.14(g)','Annual service','After construction'),('436.16(c)','Electricity factor',p.upv_e),
             ('436.17(b)','Nonfuel factor',p.upv_non),('436.17(d)','Water factor',p.upv_w)]),
        ('NIST IR 85-3273-40',[('DiscountRateMemo','Implied inflation',p.inflation),('State by Census Division','Division',p.division),
             ('UPV - DOE','Electricity commercial',p.upv_e),('Indices - Non-Energy','UPV',p.upv_non)]),
        ('EnergyPlus_datasets_PerfCurves.idf',[('CoolingTowerPerformance:YorkCalc','Ratio limits',str(list(map(float,p.yr))))]),
        ('CondenserLoopTowers.cc',[('calculateVariableSpeedApproach','Counterflow polynomial','YorkCalc'),
                                     ('calculateVariableTowerOutletTemp','Full-fan water balance','Solve for range')])]:
        for clause,req,v in lines:add(doc,clause,req,v)
    for k,a in plans.items():
        q=p.plants[k]
        for doc,section,field,val in [('M-601','ChillerSchedule','Fleet',q.unit),('M-603',k,'Design tons',q.duty),
             ('E-601',q.mcc,'Adjusted spare kW',q.spare),('RFI-034','Response 1' if q.retained else 'Response 2','Deduction kW',q.retained),
             ('PW-LTR-019' if q.name in p.amend.split('1. Amended allocation')[-1].split('2. Unchanged')[0] else 'PW-LTR-014',
              '1','Annual allocation kgal',q.allocation),('PW-LTR-014','2','Daily gallons',q.peak_water),
             ('PW-LTR-014','3','Daily sewer gallons',q.peak_waste),('VD-01','2','Selected cell',a.cell.name),
             ('VD-01','7','Clearance ft',a.cell.gap),('VD-03','2','Water temperature F',f'{q.min_t} to {q.max_t}'),
             ('VD-03','3','Per pump gpm',f'{q.qmin} to {q.qmax}'),
             ('10 CFR 431','431.25(h) Table 5','Full-load motor efficiency floor',p.emp[a.cell.hp]),
             ('VD-02','MotorData','Premium offering',a.cell.eff),('VD-04','1','Drift percent',p.elim[a.cls]),
             ('DC-02','6.4','Pump coefficients',str(q.pump)),('EC-01','5','Basic LCC',a.baseline.cost.lcc[0])]:
            add(doc,section,field,val,k)
    return out



def basis(p,plans,question=''):
    methods={a.method for a in plans.values()}
    if len(methods)!=1:raise ValueError('inconsistent water basis')
    method=methods.pop()
    evaporation=('Use SATURATED-EXIT for the water balance and allocation tests, DC-02 §7. '
                 'This uses the same physical estimate for the permit and for operating expenditure. '
                 if method=='SATURATED-EXIT' else
                 'LOSS-FACTOR is the metered design basis, UFM 3-230-13 §5-2.1.3, 1% per 10 °F drop. ')
    out=['# Cooling tower selection | 95% design review',
         '', '## Authority and version control','',
         'CONFLICT 1: ADOPTED UFC 3-410-01 2-4.2.4 | SET ASIDE PBS-P100 5.3.1',
         'CONFLICT 2: ADOPTED UFM 3-230-13 2026 | SET ASIDE UFC 3-230-13 2023',
         'CONFLICT 3: ADOPTED M-401 Rev C | SET ASIDE M-401 Rev B',
         '', 'DC-02 §2 and RFI-031 allocate tower sizing to the HVAC criteria. P100 §5.1.3 still controls '
         'the single-cell outage. Use current intake positions. Reject the cancelled weather summary, the '
         'out-of-area station, legacy economic tables, field-only water samples, pre-amendment annual limit '
         'and the closed-loop glycol rule. Use WT-01 on the reclaimed side. The current source water itself '
         'exceeds the ordinary P100 TDS ceiling. Siting and material protections continue to apply.',
         '', '## Operating and cost basis','',
         f'NCEI station {p.station}, {min(p.years)}–{max(p.years)}. Keep FM-15 and FM-16 observations with '
         f'paired temperatures ({p.count:,}). Mean measured station pressure {p.pressure:.1f} Pa. '
         f'UFC 3-410-01 §2-4.2.4 gives {p.design-p.adder:.1f} + {p.adder:g} = {p.design:.1f} °F at 1% exceedance. '
         f'At {p.exception:g}% exceedance the adjusted wet bulb is {p.failure:.1f} °F. The 99.6% dry bulb is '
         f'{p.winter:.1f} °F. Basin heat and trace are '+('required.' if p.winter<=32 else 'omitted above the 32 °F threshold.'),
         '',f'{len(p.wet)} joint bins (2 °F wet by 5 °F dry), midpoint loads from M-603, paired totals normalized '
         'to 8,760 hours. Evaluate the named ElectricEIR capacity and power curves with bounded arguments. '
         'Select the smallest fleet able to meet load without borrowing the maximum part-load multiplier. '
         'Stage pumps with chillers, use static plus quadratic head, and shed a cell only to preserve the minimum '
         'wetted flow. Iterate rejection with the YorkCalc counterflow surface. Clip the correlation wet bulb '
         'to the published range. Low-speed cycling interpolates between free and minimum-fan rejection. '
         'The bypass enforces the greater of machine minimum, floor and wet bulb plus offset.',
         '',evaporation+
         f'Drift follows installed design flow per active cell times the mean air ratio. Blowdown is E/(COC − 1) '
         f'less drift, bounded at zero. Check 24 h at design load under scheduled control. Dissolved sample '
         f'{p.date} gives {p.ca:.3f} ppm calcium hardness, {p.tds:g} ppm measured TDS and {p.water["Silica"]:g} ppm '
         f'silica. Acid holds alkalinity at {p.alk:g} ppm. Interpolate Table A-2 at full-fan CWR and solve '
         f'2 pHs − {p.ph_eq:.5f} ≥ {p.psi_min:.2f} in log cycles. Respect the lower silica threshold. '
         'Use F-VF fill, metered chemical treatment, accessible wetted components and automated conductivity control.',
         '',f'Price both options with SATURATED-EXIT per EC-01 §6. Invert saturated enthalpy '
         f'after adding heat per unit air mass, difference specific humidities and apply water density at mean '
         f'film temperature. {p.year} DOE release, {p.division} commercial electricity, {p.rate:.2%} real discount. '
         f'Use the year {p.end} cumulative factor less year {p.erect}. Restate {p.escalation:.2%} nominal '
         f'water growth at {p.inflation:.2%} inflation. Price twelve months at peak demand. Service starts after '
         f'construction, spans {p.end-p.erect} years, and ends with straight-line residual credit. '
         'Install controls once. Apply 10 CFR 436.18(e) and 436.20 to compare mutually exclusive investments '
         'against the EC-01 reference even when that reference is infeasible.',
         '', '## Selection record','']
    for k,a in plans.items():
        q=p.plants[k]
        bind=min(a.margin,key=a.margin.get)
        out+=[f'### {k}', '',f'GOVERNING CONSTRAINT {k}: {bind} (relative margin {a.margin[bind]:.7f})',
              '',f'{a.n} × {a.cell.name}, {a.Q[0]:,.2f} gpm, floor {a.F[0]:.2f} °F, offset {a.O[0]:.2f} °F. '
              f'Design supply {a.dp.cws[0]:.3f} °F against {a.cws:.2f} °F scheduled. Loss of one cell leaves '
              f'{a.loss.cap[0]:.2f} tons available at {a.loss.cws[0]:.2f} °F against {q.duty:g} tons. '
              f'Remaining cell flow {a.Q[0]/(a.n-1):.2f} gpm. Selected {a.mat}, {a.cls}, VFD and premium motor.',
              '',f'Metered makeup {a.annual[0,3]:,.2f} / {q.allocation:,.0f} kgal per year. Peak makeup '
              f'{a.day[0,3]:,.1f} / {q.peak_water:,.0f} and blowdown {a.day[0,2]:,.1f} / {q.peak_waste:,.0f} gal/day. '
              f'Priced makeup {a.billed[0,3]:,.2f} kgal. Verify seasonal consumption against the annual permit. '
              f'{q.mcc} after retained load correction ({q.retained:.3f} kW) leaves {q.spare:.3f} kW. '
              f'Peak combined demand {a.demand[0]:.3f} kW. Confirm controls and full-load panel demand before release.',
              '',f'{a.ok:,} / {a.tries:,} evaluated settings met the implemented limits. '
              f'Selected present cost USD {a.cost.lcc[0]:,.2f}. Net savings USD {a.saved:,.2f}. '+
              ('The compliant design carries a premium against the unconstrained reference.' if a.saved<0 else
               'The premium against base equipment is recovered in operating value.'),
              '', '|Constraint|Relative margin|','|---|---:|']+[f'|{n}|{v:.6f}|' for n,v in a.margin.items()]+['']
        if a.worst[0]>1+1e-8:out.append('**Hold.** Review '+', '.join(z for z,v in a.exceed.items() if v[0]>1+1.e-8))
        out+=['|Control sensitivity|Annual water left (kgal)|Panel reserve (kW)|PSI above floor|Exceeded|',
              '|---|---:|---:|---:|---|']
        out+=[f'|{n}|{v:.2f}|{w:.3f}|{x:.5f}|{r}|' for n,v,w,x,r in l.sensitivity(p,q,a)]
        out+=['','Only the scheduled row is proposed. Other rows perturb one input without redesign.','']
    out+=['The search enumerates cell counts and catalogue options with discrete placement, then refines a '
          'flow and reset grid. Assembly cost and life select the casing. Margin reserves guard close water '
          'and electrical decisions. This is a finite search. Rerun the balance if the vendor or source analysis changes.']
    if question:out+=['','## Review question','',question]
    return '\n'.join(out)+'\n'


def issue(p,plans,question=''):
    data={'constraint_register.csv':register(p,plans),'design_basis.md':basis(p,plans,question)}
    for k,a in plans.items():
        data['CT_SCHEDULE_'+k+'.dxf']=tower_plan(p,p.plants[k],a)
        data['CT_CALC_'+k+'.xlsx']=book(p,p.plants[k],a)
    return bundle(data)


def replay(data,p):
    """Treat the DXF as a new decision. Recompute the cash flow and re-integrate the delivered bins."""
    pkg=reopen(data)
    if len(pkg)!=2+2*len(p.plants):raise ValueError('release count')
    total=0.
    for k,q in p.plants.items():
        m=dxf(pkg['CT_SCHEDULE_'+k+'.dxf']).modelspace()
        tags={}
        for text in m.query('TEXT[layer=="M-CTWR-SCHD"]'):
            tag,field,value=text.dxf.text.split()
            if field in tags.setdefault(tag,{}):raise ValueError('duplicate tag')
            tags[tag][field]=value
        a=tags['PLANT']
        n=int(a['CELLS'])
        first=tags['CT-1']
        cell=p.cells[first['MODEL']]
        shapes=[Polygon(poly.get_points('xy')) for poly in m.query('LWPOLYLINE[layer=="M-CTWR-PLAN"]') if poly.closed]
        if len(tags)!=n+1 or len(shapes)!=n or n%q.count:raise ValueError('matching')
        for i,g in enumerate(shapes):
            if tags['CT-'+str(i+1)]!=first:raise ValueError('cell equality')
            if not math.isclose(g.area,cell.w*cell.h) or not q.zone.covers(g):raise ValueError('support size')
            if q.zone.boundary.distance(g)<cell.gap-1.e-6:raise ValueError('face clearance')
            if any(g.distance(h)<cell.gap-1e-6 for h in shapes[:i]):raise ValueError('access')
            if any(g.distance(t)<p.space-1e-6 for t in p.intake):raise ValueError('intake separation')
            if not any(frame.covers(g) and cap>=cell.weight/g.area for frame,cap in q.frames):
                raise ValueError('frame')
        z=l.evaluate(p,q,cell,n,float(a['GPMTOTAL']),float(a['CWSMIN']),float(a['CWSOFFSET']),
                     float(a['COC']),first['ELIMINATOR'],first['MATERIAL'],a['EVAPMETHOD'])
        z.baseline=l.basic(p,q)
        z.saved=z.baseline.cost.lcc[0]-z.cost.lcc[0]
        z.cws=float(a['CWSDESIGN'])
        for original,r in [(first,cell_tag(p,z)),(a,plant_tag(p,z))]:
            if set(original)!=set(r):raise ValueError('schedule fields')
            for name,v in r.items():
                if isinstance(v,str):
                    if v!=original[name]:raise ValueError('member change')
                elif not math.isclose(float(original[name]),v,abs_tol=1.e-6):raise ValueError('schedule readback')
        tabs=sheets(pkg['CT_CALC_'+k+'.xlsx'])
        for name,expected in worktables(p,q,z).items():
            values=tabs[name]
            if name=='OffDesign':
                bins=np.array(values[1:],dtype=float)
                if values[0]!=headings(p,name) or not np.allclose(bins,expected):raise ValueError('bin reports')
                if abs(bins[:,2].sum()-8760)>.0001 or not np.allclose(bins[:,12:15].sum(1),bins[:,15]):
                    raise ValueError('hour or power balance')
                if not np.isclose(bins[:,2]@bins[:,15],z.energy[0,3]):raise ValueError('energy replay')
                if not np.isclose(bins[:,2]@bins[:,16]*.06,z.annual[0,3]):raise ValueError('water replay')
            else:
                if [row[0] for row in values]!=headings(p,name):raise ValueError('keys')
                for row,value in zip(values,expected,strict=True):
                    if row[1]!=value and (isinstance(value,str) or not np.isclose(row[1],value)):
                        raise ValueError('design report')
        total+=z.saved
    return total
