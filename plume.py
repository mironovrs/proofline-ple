"""Audit an LES study from checkMesh, solver summaries, met data and a project QA rule."""
import math
import csv
import re
from types import SimpleNamespace
from office import Grid,Memo
from recordset import plain,numeric,number,lookup
import sampling_grid
from iteration_review import effort,loosened,profiles
from printed_scale import compare_printed


def diameter(q_watts,rho,cp,temp,g):
    if min(q_watts,rho,cp,temp,g)<=0:raise ValueError('require positive SI quantities')
    return (q_watts/(rho*cp*temp*math.sqrt(g)))**.4


def timing(width,coefficient,startup,min_periods,samples):
    """Quantize conservatively in the two directions required by a control dictionary."""
    clock=sampling_grid.choose(width,coefficient,startup,min_periods,samples)
    return 1/clock.period,clock.period,float(clock.interval),float(clock.end)


def duration(seconds):
    m=round(seconds/60)
    return f'{m//60} h {m%60:02d} min'


def fields(text):
    return dict(re.findall(r'(?m)^(\w+)\s+([^;\n]+);',text))


def count(text,pattern):
    return int(lookup(pattern,text).replace(' ','').replace(',',''))


def read(rec,m):
    def take(pat):
        f=rec.one(pat)
        m.cite(f.name)
        return rec.text(f)
    a=SimpleNamespace(take=take)
    a.study=take('three.grid.study')
    a.report=take('Phase.*report.rev')
    a.qa=take('QA_Verification_Standard')
    a.scope=take('scoping.memo')
    a.build=plain(take('^log.snappy').replace('//',''))
    a.list=take('peer.review.checklist')
    a.rule=take('Modeling.Standards.Fire')
    a.grid=lookup(r'the (\w+) grid \([^)]*\) is retained as the reporting grid',plain(a.report))
    a.grid=a.grid.upper()
    a.identity=lookup(r'Project number *\| *(\S+)',a.list)
    a.item=lookup(r'(\d+) *\| *Resolution basis',a.list)
    a.owner=lookup(r'Reviewer *\| *([^\n|]+)',a.list)
    a.engineer=lookup(r'Originating engineer *\| *([^\n|]+)',a.list)
    a.letter=plain(a.rule.split('|')[0])
    a.stamp=lookup(r'stamp block reads ["“]([^"”]+)',a.list)
    blocks=re.split(r'(?=// GRID [0-9]+ of [0-9]+\s*:)',a.study)
    block=next(b for b in blocks if re.search(r'Solver summary\s*:\s*'+a.grid+r'\s+grid',b,re.I))
    fine=block[block.index('Solver summary'):].split('// ====')[0]
    a.fine=fine
    a.ext=lookup(r'Source geometry *: *(\S+)',fine)
    a.dx=numeric(r'background dx = ([\d.]+) m',fine)
    a.width=numeric(r'Fire source *: *([\d.]+) m front segment',fine)
    a.q=numeric(r'front segment, ([\d.]+) MW',fine)*1.e6
    a.dxlevel=lookup(r'carries (\w+) additional snappy refinement levels',plain(a.study))
    a.level=int(a.dxlevel) if a.dxlevel.isdigit() else ('zero','one','two','three','four','five','six').index(a.dxlevel)
    a.local=a.dx/2**a.level
    a.rho=numeric(r'rho_inf = ([\d.]+) kg',a.study)
    a.cp=numeric(r'cp = ([\d.]+) J',a.study)
    a.temp=numeric(r'T_inf = ([\d.]+) K',a.study)
    a.g=numeric(r'g = ([\d.]+) m/s',a.study)
    a.ref=numeric(r'Characteristic plume diameter D\* = ([\d.]+) m',a.study)
    a.check=diameter(a.q,a.rho,a.cp,a.temp,a.g)
    a.step=numeric(r'Time.step average *: *([0-9.e+-]+) s',fine)
    a.co=numeric(r'Max Courant number *: *([\d.]+)',fine)
    a.mean=numeric(r'Mean Courant number *: *([\d.]+)',fine)
    a.limit=numeric(r'maxCo +([\d.]+)',a.rule)
    a.sample=numeric(r'Sample time *: t = ([\d.]+) s',fine)
    a.start=numeric(r'transient cleared by t ~ *([\d.]+) s',a.study)
    a.puff=numeric(r'Puffing period recovered *: *([\d.]+)',fine)
    a.frac=numeric(r'k_sgs\) = ([\d.]+)',fine)
    a.threshold=numeric(r'kinetic energy shall be at least ([\d.]+)%',a.qa)/100
    a.cells=count(fine,r'\n +Cells +: *([\d ,]+)')
    a.site=count(a.build,r'production mesh \(([\d ,]+) cells')
    a.zones=count(block,r'fireRefinementZone size *: *(\d+)')
    a.minvol=numeric(r'Min volume = ([\d.e+-]+)',block.rstrip().replace('. Max volume',' Max volume'))
    a.h=numeric(r'z = ([\d.]+) D\*',fine)
    a.wall=3600*numeric(r'Wall-clock [^:]+: *(\d+)h',fine)+60*numeric(r'Wall-clock [^:]+: *\d+h +(\d+)m',fine)
    a.prodtop=numeric(r'production mesh \([\d ,]+ cells, domain top z = ([\d.]+) m',a.build)
    a.top=numeric(r'Overall domain bounding box \([^)]+\) \([^ )]+ [^ )]+ ([\d.]+)\)',block)
    a.low,a.high=map(float,re.search(r'fall in the band ([\d.]+) to ([\d.]+)\.',plain(a.qa)).groups())
    a.loC,a.hiC=map(float,re.search(r'Ambient temperature *\| *(\d+)[–-](\d+) *°C',a.scope).groups())
    if not re.search('either alone is acceptable',plain(a.qa),re.I):raise ValueError('different QA logic')
    return a


def label(x,lo,hi):
    return 'Below band' if x<lo else 'Above band' if x>hi else 'In band'


def site_check(m,a):
    e=a.take('windload.basis')
    height=numeric(r'site.s ~([\d.]+) m ground elevation',e)
    # Illustrate both constant-pressure and altitude effects. No use of a code wind factor as air density.
    p0=a.rho*287.05*a.temp
    p=101325*(1-.0065*height/288.15)**5.25588
    table=[]
    met=a.take('site_met')
    observations=list(csv.DictReader(row for row in met.splitlines() if row.strip() and not row.startswith('#')))
    temperatures=[float(row['T_amb_C']) for row in observations]
    hot=sum(t>=a.loC for t in temperatures)
    humidity=lookup(r'Relative humidity \(design\): ([\d–%-]+)',met)
    for c in (a.loC,a.hiC):
        t=c+273.15
        density=p/(287.05*t)
        alt=diameter(a.q,density,a.cp,t,a.g)
        iso=diameter(a.q,a.rho*a.temp/t,a.cp,t,a.g)
        one=diameter(a.q,a.rho,a.cp,t,a.g)
        table.append((f'{c:g} °C',f'{t:.2f}',f'{one:.3f}',f'{iso:.3f}',f'{density:.3f}',f'{alt:.3f}',f'{alt/a.local:.2f}'))
    m.add('Ambient sensitivity  /  consistent pressure and density',
          f'The reference atmosphere in [R4] is {a.temp-273.15:g} °C. It does not represent hot design hours. '
          f'[R9] gives {a.loC:g}–{a.hiC:g} °C and {humidity} relative humidity. '
          f'{hot} of {len(temperatures)} sampled hours reach {a.loC:g} °C. These are selected days. '
          'Holding ρ fixed alone gives D* proportional to T raised to −0.4. '
          'For dry ideal air, ρT = p/R instead. The temperature effect cancels at fixed pressure '
          f'({p0/1000:.2f} kPa implied), with constant cₚ. [R8] describes about {height:g} m elevation. '
          f'An illustrative standard-atmosphere pressure there is {p/1000:.2f} kPa. Lower pressure increases D*.',
          Grid(['Site','T, K','Fixed ρ\nD*, m','Fixed p\nD*, m','At site\nkg/m³','At site\nD*, m','Local\nD*/dx'],
               table,numeric=(1,2,3,4,5,6)),
          f'The site estimate changes D* by {(alt/a.check-1):+.2%} and background D*/dx to {alt/a.dx:.2f}. '
          'Neither classification changes. Use coincident station pressure, '
          'moisture, temperature and mixture cₚ for a project correction. A structural design elevation factor '
          'is not a measured thermodynamic pressure.')


def check_study(m,a):
    """Keep the original scale visible even if the arithmetic exposes a discrepancy."""
    try:
        audit=compare_printed(a.study,a.fine)
    except ValueError:
        return
    left,right=map(float,audit.decimal_bounds())
    written=tuple(map(float,audit.printed))
    txt=(f'Allow every reported input half a unit in its last printed place, including source power. '
         f'For D*⁵ = Q̇² / ((ρ cₚ T)² g), increase Q̇ and decrease the other four inputs for the high '
         f'endpoint. Reverse them for the low endpoint. This encloses D* in {left:.4f} to {right:.4f} m. '
         f'The filed figure represents {written[0]:.4f} to {written[1]:.4f} m. ')
    txt+=('The intervals overlap.' if audit.overlaps() else
          'Rounding alone cannot reconcile these figures. Retrieve the actual inputs before revising the stated scale.')
    lo,hi=left/a.local,right/a.local
    same=label(lo,a.low,a.high)==label(hi,a.low,a.high)==label(a.ref/a.local,a.low,a.high)
    m.add('Can the printed precision explain the difference?',txt+
          f' At the nominal local spacing this gives D*/dx from {lo:.2f} to {hi:.2f}. '+
          ('The classification holds throughout.' if same else 'Check the classification at both limits.')+
          ' This tests decimal precision alone. It leaves physical uncertainty open.')


def grid_history(m,a):
    pattern=r'Solver summary\s*:\s*(\w+)\s+grid\s+\(background dx = ([\d.]+) m\)'
    groups=list(re.finditer(pattern,a.study,re.I))
    if len(groups)!=3:return
    rows=[]
    for i,group in enumerate(groups):
        body=a.study[group.end():groups[i+1].start() if i+1<len(groups) else len(a.study)]
        hit=re.search(r'T_peak\s*=\s*([\d.]+) K.*?U_z_peak\s*=\s*([\d.]+) m/s',body,re.S)
        if not hit:return
        rows.append((float(group[2]),float(hit[1]),float(hit[2])))
    rows.sort(reverse=True)
    if len(set(r[0] for r in rows))<3:return
    dt,turn_t=profiles([r[1] for r in rows])
    dv,turn_v=profiles([r[2] for r in rows])
    m.add('Mesh sensitivity for the appendix',Grid(
          ['Background edge','Peak temperature','Peak vertical speed'],
          [(f'{h:g} m',f'{t:g} K',f'{v:g} m/s') for h,t,v in rows],numeric=(0,1,2)),
          f'[R1] Successive changes towards smaller spacing are {dt[0]:+g} K and {dt[1]:+g} K, '
          f'then {dv[0]:+g} m/s and {dv[1]:+g} m/s for speed. '+
          ('Both monitors reverse direction. ' if turn_t and turn_v else '')+
          'The LES filter changes with the mesh. Use the three grids for sensitivity only, outside the formal verification.')


def resolution(m,a):
    z=a.ref*a.h
    r=a.ref/a.local
    zone=a.zones*a.local**3
    crit=(zone/(math.pi*z))**.5
    k=a.frac>=a.threshold
    front=numeric(r'Byram fireline intensity I = ([\d,]+) kW/m',a.scope)
    probe=re.search(r'plumeSource.eMesh points.{1,95}?\) \(\S+ \S+ ([\d.]+)\)',a.build)
    region=re.search(r'plumeSource.eMesh : level (\d+) within ([\d.]+) m',a.build)
    prod=re.search(r'(L\d+) \(dx = ([\d.]+) m\) : [\d ]+cells \(fine grid target, plume core\)',a.build)
    temp=numeric(r'T_peak += ([\d.]+) K',a.fine)
    vel=numeric(r'U_z_peak += ([\d.]+) m/s',a.fine)
    m.add('Verification  /  what the published result samples',
          f'The {a.grid.lower()} grid retained in [R2] is the fluid study in [R1] on {a.ext}, '
          f'{a.cells:,} cells. It underpins the {temp:g} K and {vel:g} m/s peaks. '
          f'[R4] {front:,.0f} kW/m × {a.width:g} m = {front*a.width/1000:.2f} MW. '
          f'Use the applied total {a.q/1e6:g} MW, never the line intensity or a flame length. '
          f'Use D* = (Q̇/(ρ∞ cₚ T∞ √g))²⁄⁵ with Q̇ = {a.q:,.0f} W, ρ∞ = {a.rho:g} kg/m³, '
          f'cₚ = {a.cp:g} J/(kg K), T∞ = {a.temp:g} K and g = {a.g:g} m/s². '
          f'[R1, R4] carry {a.ref:.2f} m. Direct substitution yields {a.check:.4f} m '
          f'({(a.check/a.ref-1)*100:+.2f}%). Keep both values traceable.',
          Grid(['Scale','Cell edge','Filed D*/dx','Checked D*/dx','§5.1'],
               [(kind,f'{dx:g} m',f'{a.ref/dx:.2f}',f'{a.check/dx:.2f}',label(a.ref/dx,a.low,a.high))
                for kind,dx in [('Background',a.dx),('Fire cylinder',a.local)]],
               widths=(1.07,.75,1,1.12,.94),numeric=(1,2,3)),
          f'Each of {a.level} extra octree levels halves the edge in the fire zone. '
          f'The minimum volume {a.minvol:g} m³ corresponds to an edge of {a.minvol**(1/3):.4f} m. '
          f'QA §5.1 [R3] specifies representative fire-region dx. The filed appendix calculation uses the background. '
          f'The local value {r:.2f} is {label(r,a.low,a.high).lower()} ({a.low:g}–{a.high:g}). '+
          ('That denotes excess spatial resolution and compute expense, not under-resolution. ' if r>a.high else '')+
          f'With the filed scale a band-compliant edge would be {a.ref/a.high:.3f}–{a.ref/a.low:.3f} m.')
    check_study(m,a)
    m.add('Admissibility of the energy evidence',
          f'[R1] reports k_res/(k_res + k_sgs) = {100*a.frac:g}% at the centreline probe, '
          f'{a.h:g}D* or {z:.2f} m above the source top. This {"meets" if k else "misses"} '
          f'QA §5.2 ({100*a.threshold:g}%) by {abs(100*(a.frac-a.threshold)):g} percentage points. '
          f'The {a.sample:.2f} s sample time gives no averaging-window length. Ten cycles need {10*a.puff:.2f} s. '
          f'Using the earlier block’s approximate {a.start:.2f} s startup gives at most '
          f'{a.sample-a.start:.2f} s or {(a.sample-a.start)/a.puff:.1f} cycles at {a.puff:.2f} s per cycle. '
          'This bounds possible exposure. Require actual start/stop times and stationarity of the averaged '
          'energies over at least the usual ten puffing cycles, or equivalent integral scales.',
          f'The paired probe is on axis. Neither its axial coordinate nor {a.zones:,} fire-zone cells '
          f'proves zone membership. A uniform right cylinder of nominal volume N dx³ ≈ {zone:,.1f} m³ starting '
          f'at source top would reach the probe only for radius ≤ {crit:.2f} m. The refinement extents, '
          'clipping and local coordinates must come from the study. Match the probe cell to fireRefinementZone '
          'and confirm the buoyant core in the averaged, wind-tilted flow. A geometric centreline alone is insufficient.',
          f'[R5] uses {a.site:,} cells to {a.prodtop:g} m with conjugate walls and ties. '
          f'That mesh cannot locate a probe in the {a.top:g} m fluid-only study or inherit its energy ratio.')
    if probe and region and prod:
        m.add('Why the production log does not settle probe location',
              f'[R5] lists the plume core as {prod[1]}, {prod[2]} m (D*/dx = {a.ref/float(prod[2]):.2f}), '
              f'but also calls for level {region[1]} within {region[2]} m of source edges. '
              f'Mapping the probe to this geometry would give z ≈ {float(probe[1])+z:.2f} m. '
              'Vertical separation is only a lower bound on edge distance. A production feature rule '
              'cannot establish the study cylinder height or the local cell containing the measurement.')
    site_check(m,a)
    m.add('Peer review  /  open',
          f'Keep item {a.item} [R6] open with {a.owner}. QA §5 accepts either route, with both the default '
          'for life safety and authority submissions. Ask for explicit acceptance of energy alone, record the '
          'local over-refinement and resolve the diameter discrepancy. Obtain the archived probe map, averaging '
          'window and convergence evidence. If unavailable, escalate the evidence gap and withhold the claim.',
          f'{a.engineer} should revise [R2] §6 and Appendix C. Move Verification ahead of Results and '
          'Validation under [R3] §§3 and 6. Put the actual LES subgrid closure, power, D*, local edge, cell count, '
          'local index, energy fraction, location, window and exceptions in that body. Move the three-grid '
          'table to a sensitivity appendix. Omit Richardson GCI. Record the single-criterion margin and obtain the specific '
          'reviewer tick under §7. A clerical edit alone cannot establish the missing physical evidence.')
    grid_history(m,a)



def residual_bands(text):
    """Reduce an iteration log to numerical envelopes. Do not equate iterations with time."""
    windows=list(re.finditer(r'\bIter\s+(\d+)\s*[-–]\s*(\d+)\s*:',text,re.I))
    val=r'(\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)'
    frames=[]
    for j,w in enumerate(windows):
        body=text[w.end():(windows[j+1].start() if j+1<len(windows) else w.end()+500)]
        if int(w[1])>=int(w[2]):continue
        bands={}
        for a,b,k in re.findall(val+r'\s+to\s+'+val+r'\s*\((Ux|p)\s+initial\s+residual\)',body,re.I):
            low,high=map(float,(a,b))
            if not (0<low<=high and math.isfinite(high/low)):raise ValueError('invalid residual band')
            key=k.lower()
            if key in bands:raise ValueError('ambiguous residual band')
            bands[key]=(low,high)
        if set(bands)=={'ux','p'}:
            frames.append((int(w[1]),int(w[2]),bands))
    if not frames:return 'No paired initial residual bounds could be verified in the iteration record'
    first,last,bands=frames[-1]
    widths=[]
    for k in ('Ux','p'):
        lo,hi=bands[k.lower()]
        widths.append(f'{k} {lo:.3g}–{hi:.3g} (max/min {hi/lo:.2f}×)')
    try:changes=loosened(text,first,last,bands)
    except ValueError:changes=[]
    for change in changes:
        low,high=change.multiples
        widths.append(f'{change.name} changed from {change.old:g} to {change.new:g} at iteration {change.step}. '
                      f'The envelope spans {low:.2f}–{high:.2f} times the relaxed threshold')
    return (f'[R8] Iterations {first}–{last} give these initial residual ranges after startup. '
            +'. '.join(widths)+'. These ranges cannot establish a period')


def time_record(a):
    s=a.take('^log.solve')
    a.s=s
    a.d=fields(a.take('^controlDict$'))
    a.template=fields(a.take('transient.controlDict'))
    a.sow=a.take(r'^[A-Z]+-\d+-\d+_SOW_signed')
    a.cases=re.findall(r'(?m)^(\d+\.\d+-\w+) +(\d+) deg +([\d.]+) m/s',a.sow)
    a.u=numeric(r'Uref +([\d.]+) m/s',s)
    a.z=numeric(r'Zref +([\d.]+) m',s)
    a.z0=numeric(r'z0 +([\d.]+) m',s)
    a.disp=numeric(r'\bd +([\d.]+) m ',s)
    a.dir=numeric(r'flowDir *\(cos\(([\d.]+)',s)
    a.case=next(k for k,w,v in a.cases if float(w)==a.dir and float(v)==a.u)
    a.c=numeric(r'f = ([\d.]+) · D\^',a.rule)
    a.pts=numeric(r'at least (\d+) samples per puffing',a.rule)
    a.nmin=numeric(r'minimum of (\d+) puffing periods',a.rule)
    a.observed=numeric(r'matching period of ~([\d.]+) s',s)
    a.tempamp=numeric(r'~([\d.]+) K peak-to-peak',s)
    a.velamp=numeric(r'~([\d.]+) m/s on Uz',s)
    a.pp=residual_bands(plain(s.replace('//','')))
    a.ac=re.search(r'autocorrelation of the last (\d+) residual samples at ~(\d+) outer iterations',
                   plain(s.replace('//','')),re.I)
    a.probe=lookup(r'(probe \d+ \([^)]*\)) oscillate',plain(s.replace('//','')))
    a.cpu=numeric(r'Cores +: *(\d+)',s)
    a.hrs=numeric(r'Wall clock *: *(\d+)h',s)*3600+numeric(r'Wall clock *: *\d+h +(\d+)m',s)*60
    a.ran=count(s,r'Mesh statistics\s+cells +([\d ,]+)')
    a.enditer=numeric(r'Reached endTime = (\d+) ',s)
    a.ras=lookup(r'Selecting turbulence model type +(\w+)',s)
    a.closure=lookup(r'Selecting \w+ turbulence model +(\w+)',s)
    a.rad=lookup(r'Selecting radiationModel +(\w+)',s)
    a.fuel=lookup(r'Selecting combustion model +(\w+)',s)
    a.rays=numeric(r'Allocated +(\d+) rays',s)
    a.angles=numeric(r'(\d+) angular directions',a.rule)
    a.bands=numeric(r'(\d+) wavelength bands',a.rule)
    a.split=numeric(r'split at ([\d.]+) micrometers',a.rule)
    a.cpu_hours=numeric(r'User CPU-hours *: *([\d.]+)',s)
    a.chem=numeric(r'solved every (\d+) outer iterations',s.replace('//',''))
    a.sgs=lookup(r'(WALE) *\(Wall.Adapting',a.rule)
    a.therm=lookup(r'\bthermo +(\w+);',s)
    a.solver=lookup(r'• application (\w+);',a.rule)
    a.co=number(a.template['maxCo']) if math.isclose(a.co,number(a.template['maxCo'])) else a.co
    a.controls=dict(re.findall(r'• (\w+) +(\w+);',a.rule))
    a.controls.update({'maxCo':str(a.limit),'maxDeltaT':a.template['maxDeltaT'],
                       'deltaT':a.template['deltaT'],'writePrecision':a.template['writePrecision']})
    a.freq,a.t,a.interval,a.stop=timing(a.width,a.c,a.start,a.nmin,a.pts)
    a.controls.update(writeInterval=f'{a.interval:.4f}',endTime=f'{a.stop:.2f}')
    a.regular=sampling_grid.choose(a.width,a.c,a.start,a.nmin,a.pts)


def disposition(m,a):
    time_record(a)
    err=lambda x,y:abs(100*(x/y-1))
    fr=a.u/math.sqrt(a.width*a.g)
    m.add('Disposition  /  stop the steady sequence',
          f'{a.case} on {a.ext}. {a.pp}. [R8] gives {a.probe} at about '
          f'{a.tempamp:g} K and {a.velamp:g} m/s peak-to-peak. '
          f'The §4 [R7] puffing law uses source width D = {a.width:g} m, distinct from D* = {a.ref:.2f} m. '
          f'At {a.u:g} m/s, Fr = U/√(gD) = {fr:.2f} (mixed convection).',
          Grid(['Trace','Frequency, Hz','Period, s','Difference vs law'],
               [(f'f = {a.c:g}/√D',f'{a.freq:.2f}',f'{a.t:.2f}','Reference'),
                ('Operator estimate',f'{1/a.observed:.2f}',f'{a.observed:.2f}',
                 f'{err(1/a.observed,a.freq):.2f}% in f\n{err(a.observed,a.t):.2f}% in T')],
               widths=(1.1,1,.8,1.3),numeric=(1,2,3)),
          'Deviations use the unrounded law. The match is consistent with the physical plume instability '
          'and the independent LES period in [R1]. SIMPLE increments are iteration counts. They do not form '
          'a physical time axis from which to validate a frequency. Reject this as a resolved history. '
          'The shedding plume has no stationary instantaneous solution. Even a converged steady mean '
          'would omit its peaks. Further under-relaxation, pressure sweeps or relaxed tolerances cannot '
          'supply the missing time dynamics. Do not start another steady attempt.')
    if a.ac and int(a.ac[1])<=int(a.ac[2]):
        window,lag=map(int,a.ac.groups())
        m.add('Can the reported period be reproduced?',
            f'[R8] claims a lag near {lag:,} outer iterations from the last {window} residual samples. '
            f'With one sample per iteration the longest non-empty autocorrelation lag is {window-1}. '
            f'The run itself ended at {a.enditer:g} iterations. The quoted period is internal pseudo-time. '
            'Treat the percentage match as diagnostic, without claiming physical frequency measurement. '
            'Keep the independent transient study as corroboration. Validate spectra using time-stamped '
            'physical samples. Exit status zero means the iteration limit was reached.')
    m.add('Configuration retained and required changes  /  [R7] §§2–6',
          f'[R8–R10] retain {a.d["application"]} as the executable if from the supported library. Remove the '
          f'forced outer SIMPLE override. Use transient PIMPLE pressure coupling and LES in place of {a.ras} '
          f'{a.closure}. Select {a.sgs} at the heat-transfer surfaces or documented dynamic Smagorinsky. '
          'Check wall functions and y+ after startup. Restore coupled chemistry at physical steps and resolve '
          'thermal exchange across both leaves, radiating cavity and individual metallic ties.',
          f'Keep {a.fuel} finite-rate combustion with subgrid strain coupling. Replace the one-in-'
          f'{a.chem:g} outer-iteration chemistry cadence with chemistry coupled to each physical step. '
          f'Retain {a.rad} for participating radiation. The {a.rays:g} logged rays do not document '
          f'the specified quadrature of {a.angles:g} directions and {a.bands:g} bands split at {a.split:g} μm. '
          'Set the reference quadrature and banding, with absorption and emission for the actual combustion products. '
          f'Keep {a.therm} with the firm JANAF/NASA gas tables. Enter temperature-dependent k, ρ and cₚ for '
          'each solid under §3.5. Refer the conflicting constant-property appendix to the reviewer. '
          'Case evidence must cover coupled interfaces. Preserve the atmospheric boundary layer profile '
          f'atmBoundaryLayerInletVelocity, Uref {a.u:g} m/s, Zref {a.z:g} m, z₀ {a.z0:g} m, '
          f'd {a.disp:g} m and flowDir (cos {a.dir:g}°, sin {a.dir:g}°, 0). Match turbulence fields '
          'to the LES inlet. Pair the k and dissipation fields with the corresponding atmospheric profile '
          'conditions. Check meteorological from-direction against solver axes with a vector test. '
          'Change speed and direction as required for each contract case.')
    settings=list(dict.fromkeys(['application','startFrom','startTime','stopAt','endTime','deltaT','adjustTimeStep','maxCo',
              'maxDeltaT','writeControl','writeInterval',*a.d,*a.template]))
    def format_value(k,params):
        v=params.get(k,'absent')
        if v=='absent':return v
        if k=='endTime' and params is a.d:return v+' iterations'
        if k in ('startTime','deltaT','maxDeltaT','endTime'):
            return (f'{float(v):.2f}' if abs(float(v))>=.01 or not float(v) else v)+' s'
        if k=='writeInterval':return v+(' steps' if params.get('writeControl')=='timeStep' else ' s')
        return v
    result={**a.d,**a.controls}
    if not all(k in result for k in settings):raise ValueError('incomplete controls')
    dictionary=sampling_grid.block(result,a.regular)
    storage=a.regular.history(result['maxDeltaT'])
    rows=[(k,format_value(k,a.d),format_value(k,result),'Keep' if a.d.get(k)==result[k] else 'Change') for k in settings]
    m.add('Fresh transient  /  time-control dictionary',
          f'Use the reference ceiling from [R10] and its conservative initial step. Restart from the '
          f'clean initial directory, never latestTime from the failed job. [R8] stopped after '
          f'{a.enditer:g} outer iterations despite the endTime entry in [R9].',
          'Time entries for controlDict, with physical seconds implicit. Keep the remaining output entries '
          'as specified in the comparison. Residual controls belong in the solution dictionary.',
          dictionary,
          Grid(['Entry','As supplied [R9]','Set for run','Action'],rows,widths=(1.28,.97,1.21,.56)),
          'The required time controls in §4 and the reference maxDeltaT govern. Match reference '
          'write precision as an additional housekeeping choice. Treat the delivered initial increment '
          'as a dictionary entry only. The steady loop never advanced the physical clock.',
          f'Largest uniform physical write interval at four decimals = floor(T/{a.pts:g} × 10⁴)/10⁴. '
          f'This gives {a.t/a.interval:.3f} samples/cycle. Increasing to {a.interval+.0001:.4f} s '
          f'would give only {a.t/(a.interval+.0001):.4f}. Earliest end at two decimals = '
          f'ceil(({a.start:.2f} s + {a.nmin:g}T) × 100)/100 = {a.stop:.2f} s. '
          f'Use {a.start:.2f} s from the earlier study summary [R1] as a provisional startup. '
          f'Confirm decay on this case and extend to keep at least {a.nmin*a.t:.2f} s of stationary sampling '
          'after actual clearance. Do not copy the reference example’s write interval or end time blindly.')
    m.add('Transfer limits',
          f'The attempt logged {a.ran:,} cells. This {"matches" if a.site==a.ran else "differs from"} the '
          f'{a.site:,}-cell production mesh [R5] at {a.prodtop:g} m domain top. Confirm the geometry revision '
          'against the approved transmittal and retain acceptable mesh and dictionaries after correction. '
          f'[R1] studied {a.cells:,} fluid cells to {a.top:g} m without the conjugate regions. '
          f'Shared background dx {a.dx:g} m gives nominal D*/dx {a.ref/a.dx:.2f}. With {a.level} study '
          f'refinements the source edge is {a.local:g} m and local index {a.ref/a.local:.2f}. Check '
          f'the production region itself and the Pope fraction anew. The study value {100*a.frac:g}% '
          'does not establish performance on this mesh, the coupled wall or a steady RAS run.')
    m.add('Recorded history  /  check before fitting spectra',
          f'Assume regular writes from time zero with no restart. At and after provisional clearance, '
          f'write indices {storage.start_index} through {storage.end_index} supply {storage.count} samples. '
          f'The first and last are only {float(storage.span):.2f} s apart. '+
          (f'This also spans the required {a.nmin:g} cycles.'
           if storage.covers else
           f'The continuous run meets the duration requirement. The stored endpoints alone span less than '
           f'{a.nmin:g} periods. Capture exact window boundaries with the monitors or extend through write '
           f'{int(storage.first_complete/a.regular.interval)} if full-span field snapshots are needed. '
           'Recompute the indices if startup persists.'),
          f'Landing on every write under the step cap requires at least {storage.aligned_steps:,} steps '
          f'including the final partial interval. A calculation using only the duration and cap would require '
          f'at least {storage.free_steps:,}. Neither count predicts solver cost.')
    rate=a.wall/a.sample
    per,matrix=effort(a.wall,a.sample,a.stop,len(a.cases))
    delta=number(a.controls['maxDeltaT'])
    m.add('Solver wall clock  /  planning only',
          f'Use [R1] {a.grid.lower()} timing of {duration(a.wall)} over {a.sample:.2f} s of simulated time, '
          f'{rate/60:.3f} wall min per simulated second, as a conditional projection. [R11] §3.1 contains '
          f'{len(a.cases)} cases, {", ".join(q[0] for q in a.cases)}. Exclude the separate wind load, '
          'meshing, queue, validation and reporting. Scale before rounding.',
          Grid(['Work','Solver wall time','Basis'],
               [('One transient',duration(per),f'{a.stop:.2f} s simulated'),
                ('Matrix, serial',duration(matrix),f'{len(a.cases)} × unrounded time'),
                ('Rejected attempt',duration(a.hrs),f'{a.hrs/per:.2f} × one projection ({100*a.hrs/per:.1f}%)')],
               widths=(1,.95,1.3)),
          f'Attempt accounting is wall time on {a.cpu:g} cores [R8]. This represents '
          f'{a.cpu*a.hrs/3600:.1f} allocated core-hours and {a.cpu_hours:g} recorded user CPU-hours. '
          f'The difference in elapsed time from one nominal case is {duration(abs(a.hrs-per))} '
          f'({"more" if a.hrs>per else "less"}). The study used cluster plus burst. '
          'The same allocation, mesh scope, chemistry, coupling, solver effort, write load and step distribution '
          'are unconfirmed. The full wall and ties change work per step and the limiting Courant cell. '
          f'The study mean Δt was {a.step:g} s ({100*a.step/delta:.1f}% of the {delta:g} s cap), '
          f'about {a.stop/a.step:,.0f} steps here versus a ceiling-only lower bound of '
          f'{math.ceil(a.stop/delta):,}. Mean Co {a.mean:.2f}, maximum {a.co:.2f}, '
          f'margin to {a.limit:g} of {a.limit-a.co:.2f}. A larger speed or smaller cell can reduce Δt. '
          'Calibrate a representative production segment on the actual allocation before promising wall time. '
          'Retain the diagnostic record only. No steady fields, cycle averages, restart credit, transient '
          'statistics, thermal exposure or validation result carry forward.')


def compute(rec,ins):
    steady=bool(re.search('residual plateau',ins,re.I))
    m=Memo('Transient solve disposition' if steady else 'LES resolution basis')
    a=read(rec,m)
    m.subject=a.identity+'   /   '+a.ext
    m.meta=[('Organization',a.letter),('Reviewer',a.owner)]
    if steady:
        disposition(m,a)
        dates=re.findall(r'\d\d?/\d\d?/\d{4}',ins)
        if dates:m.meta.append(('Date',dates[0]))
        m.subject=a.identity+'   /   '+a.case+'   /   Steady solve, attempt 3   /   Rev A'
        m.decision=(f'Reject the steady result. Do not start a fourth steady solve. The operator’s estimate of '
            f'{a.observed:.2f} s is compared below with the expected {a.t:.2f} s plume oscillation. '
            'Authorize only the corrected transient LES configuration below, subject to reviewer release.')
        m.fixed_review=True
        if rec.matches('runtime.projection.*eml'):
            basis=a.take('runtime.projection.*eml')
            if all(x in plain(basis).lower() for x in ('fixed mesh','fixed solver stack','fixed core count')):
                allocation=lookup(r'Wall-clock \(([^)]+)\)',a.fine)
                fluid=lookup(r'Solver\s*:\s*([^\n]+)',a.fine)
                m.add('Can the projection be met?',
                    f'No. The [R12] linear basis fixes mesh, solver stack and core count together. '
                    f'The reference throughput is {3600*a.sample/a.wall:.3f} simulated s per solver h. '
                    'Divide simulated duration by that throughput, or multiply by its reciprocal. '
                    'Do not average grids or charge for queue time.',
                    Grid(['Condition','Evidence for this case','Finding'],[
                        ('Same mesh',f'{a.ran-a.cells:+,} cells versus the fluid study, different top and coupled regions. '
                         'The same background spacing is insufficient.','Fails'),
                        ('Same stack',f'[R1] {fluid}. The nominal reacting-flow components agree after repair. '
                         'Solid energy and interface coupling add work.','Partial'),
                        ('Same core count',f'[R1] {allocation}, no fixed count documented. [R8] gives '
                         f'{a.cpu:g} on the rejected case only.','Unverified')],(1,3.8,1)),
                    f'The limit divided by the observed mean step is {number(a.controls["maxDeltaT"])/a.step:.2f}. '
                    f'The step is Courant-controlled. Peak Co has {100*(1-a.co/a.limit):.1f}% headroom. '
                    'The measured throughput includes adaptive stepping. A separate correction by step '
                    'count would double-count it. Treat the estimate as a planning analogue with a '
                    'material risk of understatement, without asserting a bound or a delivery date.')
            else:
                m.review_questions.append(('Projection conditions',basis+'\n'+a.fine+'\n'+a.s[-1600:],
                    'Apply each condition in the runtime-projection message to the proposed run. '
                    'Identify the reference job, denominator and conditional nature of the cost.'))
        if rec.matches('geometry_rev.*eml'):
            mail=a.take('geometry_rev.*eml')
            key=re.search(r'X-Attachment: ([^.\s]+)\.',mail,re.I)
            mesh=re.search(r'Geometry of record: ([\w-]+)',a.build)
            if key and mesh and key[1]!=mesh[1]:
                m.add('Geometry hold',
                    f'[R5] records {mesh[1]}. The later transmittal {key[1]} changes the wall profile. '
                    'The logged mesh can carry forward only for the documented configuration. '
                    'Confirm the contract revision with the project engineer. For the changed geometry '
                    'regenerate the mesh, repeat checks and establish a new timing basis. '
                    'A clean mesh topology check cannot establish solution accuracy or LES resolution.')
        m.add('Issue block  /  review before signature',
              f'{a.letter}   /   {a.identity}   /   {dates[0] if dates else "Date pending"}',
              'Originator of record   '+a.engineer+'   |   Signature ___________________',
              'Reviewer   '+a.owner+'   |   Signature ___________________',
              'PE seal reserved for the responsible engineer.  '+a.stamp)
    else:
        resolution(m,a)
        m.fixed_review=True
        m.decision=(f'Keep item {a.item} open. The local index is {a.ref/a.local:.2f} against '
            f'{a.low:g}–{a.high:g}. The {100*a.frac:g}% resolved-energy value could support the '
            'alternative route after verification of probe placement and averaging. The reviewer must '
            'accept the single-route basis and the corrected report before closure.')
    return m
