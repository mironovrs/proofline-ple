"""Runtime adapters for unfamiliar projects.

The model can author declarative input with ordinary file tools, including
through a program in the task environment. Only limited JSON data cross into
these readers. No source from the project or the model executes here.
"""
import asyncio
import hashlib
import io
import json
import math
import posixpath
from pathlib import PurePosixPath
import re
import shlex

import probe
import recordset as rs
import issue
import office


HELP={
    'network': 'Steady networks. JSON system dc (V,A), heat (degC,W), water (total head m,L/s), '
      'or air (Pa,m3/s). nodes maps labels to {fixed:potential} or {demand:withdrawal,radius:halfwidth}, '
      'both default to zero on a free node. Each component needs a fixed potential. links list has entries '
      '{id,from,to,r,k,lift}. Potential at from plus lift minus potential at to equals r*q+k*q*abs(q). '
      'Nonnegative coefficients, at least one positive. dc and heat use only r. Positive q follows the link. '
      'Use consistent units. Optional min,max on nodes or links, or limit for absolute flow. '
      'Declare the applicable limits explicitly. Returns marginal bounds for independent demand intervals, '
      'conservation checks and a decision for these limits. A violation includes an adverse input. '
      'For nonlinear links optional splits 0..10 narrows uncertain intervals. '
      'Example {"system":"dc","nodes":{"S":{"fixed":24},"A":{"demand":2,"radius":0.2,"min":22}},'
      '"links":[{"id":"c","from":"S","to":"A","r":0.7,"limit":3}]}. '
      'For balanced 3-phase radial AC only, system radial3. One source {fixed:line-line volts,radius:V}, '
      'other nodes {kw,kvar,dkw,dkvar}, total 3-phase constant power, positive draw, d* optional independent '
      'absolute half widths, optional min and max V line-line on nodes. Links {id,from,to,r,x,limit} directed '
      'away from source, r,x series ohms per phase, limit optional line amperes. No shunts, taps, neutral or '
      'startup. Review means no settled decision. A violation names an actual load case. '
      'For a separate generator step screen use system pickup. Loads settle before the next step. '
      'Use only if dip in percent = 100*starting/(rating_kva/xd_pu+starting+prior_running). '
      'Supply rating_kva, xd_pu, dip_pct cap, intercept_s, s_per_pct, max_s (affine recovery time cap), '
      'loads mapping up to 12 tags to [running kVA, starting kVA], and first list of required initial tags. '
      'Assumes one running power factor. Check kW and frequency separately. '
      'For a rigid plate on planar bilateral springs use system rigid. supports maps IDs to '
      '[axis X or Y, perpendicular coordinate, stiffness, optional force limit]. '
      'at=[x,y], load=[Fx,Fy,free CCW moment], optional radius=[dFx,dFy,dM] independent half widths. '
      'Use consistent force and length units. Reports signed line forces delivered to supports. '
      'For one static beam, use {"system":"beam","stations":[0,5,10],"line":[2,2],"points":[[3,20]],'
      '"limits":{"moment":60}}. One intensity per interval, [position,force] points, positive down. '
      'Consistent units. fixed is simple (default), left or right clamp. Optional absolute limits for '
      'left and right reactions, shear, moment. With factors ["A","B"] replace any load or intensity by '
      '[base,deltaA,deltaB] for shared multipliers in [-1,1]. Optional gamma bounds sum of absolute '
      'multipliers. Read upper and attained values. No deflection or stability check. '
      'For flow intervals use system pump. banks maps tags to [inside diameter in,length ft,identical legs,'
      'sum L/D,roughness ft]. Banks in series. pumps maps each of up to 6 tags to {kw,curve,hose}. '
      'curve is a list of [US gpm,head ft] pairs. hose is a one-leg bank. Equal pump flow with trim. '
      'Give nu (ft²/s), static lift (ft), kw cap, speed minimum (ft/s), scale (integer ticks per gpm), '
      'optional usable fraction of pump head, screen [head ft,gpm] per pump and losses as '
      'a list of [head ft,gpm,head cap ft] on common line. Quadratic scaling for screen and losses.',
    'optimize': 'Minimize cost. JSON variables maps names to {min(default 0),max,cost,integer(default true)}. '
      'Use nonnegative variables. rows is a list of {id,a:{variable:coefficient},min and/or max,unit}. '
      'Optional radius:{variable:absolute coefficient tolerance}, gamma: total number of simultaneous '
      'worst variations per row, fractions allowed. Set gamma=0 for nominal. For uncertain rows see full_box_rows '
      'and least_reserve. max_gamma is the largest supported budget at this fixed design. The next coefficient '
      'is marginal after full_shocks complete shocks. Alternative to radius is drivers, e.g. '
      '{"ambient":{"a":{"supply":-2,"demand":1},"offset":-0.1}}. A factor z in [-1,1] '
      'multiplies each signed expression. Sum of absolute factors in that row is bounded by gamma. '
      'Only use common factors when justified. Small problems return a rational certificate. Check feasible '
      'and optimal separately. The lower bound applies only to the stated mathematical model. '
      'Verify active physical constraints independently.',
    'report': 'DOCX or PDF. JSON title, subject, optional header:{To,From,Date}, '
      'sections:[{heading,paragraphs:[string],optional table:{columns:[string],rows:[[value]]}}]. '
      'Optional DOCX template path and fields mapping numeric paragraph index strings to replacements. '
      'PDF gets one page per section with simple Latin text. Cite your evidence inline.',
    'schedule': 'XLSX. JSON sheets maps sheet name to rows including the first header row. Every row is an array, '
      'all rows on one tab equally wide. Values only, numeric cells remain numbers. Optional template path to fill '
      'existing tables with the same headers. Use task Python for formulas or unusual layouts.',
    'drawing': 'DXF. JSON units one of mm,cm,m,in,ft. layers maps names to colour indices, '
      'entities is a list. Each entity has layer and type. For TEXT add x,y,height,text. For CIRCLE add x,y,radius. '
      'For LINE or LWPOLYLINE add points:[[x,y],...] and for LWPOLYLINE optional closed:true.',
    'bundle': 'ZIP. JSON members maps requested archive names to paths of files you generated in the task. '
      'Include only the named project deliverables. Does not flatten folders. Reads and checks member formats.'
}


def path(agent,value):
    if not isinstance(value,str) or not value.strip() or '\x00' in value or '..' in PurePosixPath(value).parts:
        raise ValueError('path in the task workspace required')
    p='/'+posixpath.normpath(agent.path(value)).lstrip('/')
    wd=agent.session.workdir
    roots=['/filesystem','/app/files','/workspace','/tmp']
    if wd and wd!='/' and wd.startswith('/'):roots.append(wd.rstrip('/'))
    if not any(p.startswith(k+'/') for k in roots):raise ValueError('outside task work area')
    return p


def report(out,doc,template=None):
    sections=doc['sections']
    if not 1<=len(sections)<=80:raise ValueError('report section count')
    m=office.Memo(doc['title'],doc.get('subject',''))
    m.meta=list(doc.get('header',{}).items())
    m.decision=doc.get('decision','')
    m.purpose=doc.get('purpose','')
    m.authority=doc.get('basis','')
    for s in sections:
        ps=s.get('paragraphs',[])
        if not isinstance(ps,list) or not all(isinstance(t,str) for t in ps):raise ValueError('paragraphs')
        parts=[t for t in ps if t.strip()]
        if 'table' in s:
            t=s['table']
            if not 1<=len(t['rows'])<=600 or not 1<=len(t['columns'])<=10:raise ValueError('table size')
            parts.append(office.Grid(t['columns'],t['rows'],t.get('widths',()),tuple(t.get('numeric',()))))
        m.add(s['heading'],*parts)
    if out.endswith('.docx'):
        return office.render(m,template,doc.get('fields',{}))
    if template or not out.endswith('.pdf'):raise ValueError('expected .docx or .pdf')
    import calcbook
    pages=calcbook.Pages(m.title,m.subject or m.title,'CALCULATION NOTE')
    for heading,parts in m.sections:
        pages.page_start(heading,m.title)
        for t in parts:
            if isinstance(t,office.Grid):pages.table(t.columns,t.rows,t.widths,t.numeric)
            else:
                if any(calcbook.ascii_text(x)=='?' for x in t if ord(x)>127):
                    raise ValueError('unsupported symbol on PDF page, use plain text')
                pages.note(t)
    return pages.close()


def schedule(out,doc,template=None):
    from exports import schedule as fill, clean
    if not out.endswith('.xlsx'):raise ValueError('expected .xlsx')
    data=doc['sheets']
    if not 1<=len(data)<=40:raise ValueError('sheet count')
    total=0
    for name,rows in data.items():
        w=len(rows[0])
        if not (1<=w<=160 and 2<=len(rows)<=16000) or any(len(r)!=w for r in rows):
            raise ValueError('row width or count '+name)
        if not all(isinstance(x,str) and x.strip() for x in rows[0]) or len(set(rows[0]))!=w:
            raise ValueError('nonempty distinct column names required')
        total+=w*len(rows)
    if total>180000:raise ValueError('cell budget')
    if not template:
        import openpyxl
        b=openpyxl.Workbook()
        b.remove(b.active)
        for n,r in data.items():
            s=b.create_sheet(n)
            s.append(r[0])
            for c in s[1]:c.data_type='s'
        buf=io.BytesIO()
        b.save(buf)
        b.close()
        template=buf.getvalue()
    else:
        book=rs.workbook(template,formulas=True)
        try:
            for n,r in data.items():
                sheet=book[n]
                first=next(sheet.values)
                if tuple(r[0])!=first:raise ValueError('issued header mismatch on '+n)
                if sheet.max_row>len(r) and any(any(x is not None for x in row) for row in
                       sheet.iter_rows(min_row=len(r)+1,max_row=min(sheet.max_row,len(r)+256),values_only=True)):
                    raise ValueError('template has additional data on '+n)
        finally:book.close()
    raw=fill(template,{k:v[1:] for k,v in data.items()})
    replay=rs.sheets(raw)
    for name,rows in data.items():
        for left,right in zip(rows,replay[name],strict=True):
            for x,y in zip(left,right,strict=True):
                if type(x) in (float,int) and type(y) in (float,int) and math.isclose(clean(x),y,abs_tol=1e-10):continue
                if x!=y and not (x=='' and y is None):raise ValueError('schedule readback '+name)
    return raw


def drawing(out,doc,template=None):
    import exports
    if not out.endswith('.dxf') or template:raise ValueError('new DXF only')
    units={'mm':4,'cm':5,'m':6,'in':1,'ft':2}[doc['units']]
    layers=doc['layers']
    if len(doc['entities'])>40000:raise ValueError('drawing entity limit')
    d,m=exports.canvas(units,layers)
    for o in doc['entities']:
        tag=o['type']
        k=o['layer']
        if k not in layers:raise ValueError('undefined layer '+k)
        kw={'dxfattribs':{'layer':k}}
        if tag=='TEXT' and o['height']>0:exports.caption(m,k,o['text'],o['x'],o['y'],o['height'])
        elif tag=='CIRCLE' and o['radius']>0:m.add_circle((o['x'],o['y']),o['radius'],**kw)
        elif tag=='LINE':
            a,b=o['points']
            m.add_line(a,b,**kw)
        elif tag=='LWPOLYLINE' and len(o['points'])>=2:
            m.add_lwpolyline(o['points'],format='xy',close=bool(o.get('closed')),**kw)
        else:raise ValueError('entity type or dimensions')
    raw=exports.drawing(d)
    check_drawing(raw,doc,units)
    return raw


def check_drawing(raw,doc,units):
    """Compare the requested primitives with the CAD reader's geometry in world coordinates."""
    d2=rs.dxf(raw)
    if d2.units!=units:raise ValueError('drawing units')
    def scalar(a,b):
        if (type(a) not in (int,float) or not math.isfinite(a) or not math.isfinite(b) or
                not math.isclose(a,b,abs_tol=1e-8,rel_tol=1e-13)):
            raise ValueError('drawing coordinate readback')
    def point(a,b):
        if len(a)!=2:raise ValueError('plan coordinates must be two dimensional')
        scalar(a[0],b[0])
        scalar(a[1],b[1])
        scalar(0.,b[2])
    for o,e in zip(doc['entities'],d2.modelspace(),strict=True):
        if o['type']!=e.dxftype() or o['layer']!=e.dxf.layer:raise ValueError('entity type or layer readback')
        if e.dxftype()=='LINE':
            point(o['points'][0],e.dxf.start)
            point(o['points'][1],e.dxf.end)
        elif e.dxftype()=='LWPOLYLINE':
            if bool(e.closed)!=bool(o.get('closed',False)) or e.has_arc:
                raise ValueError('polyline closure or curvature')
            for a,b in zip(o['points'],e.vertices_in_wcs(),strict=True):point(a,b)
        elif e.dxftype()=='CIRCLE':
            point((o['x'],o['y']),e.ocs().to_wcs(e.dxf.center))
            scalar(o['radius'],e.dxf.radius)
            scalar(1.,abs(e.dxf.extrusion.z))
        elif e.dxftype()=='TEXT':
            if e.dxf.text!=o['text']:raise ValueError('text readback')
            point((o['x'],o['y']),e.ocs().to_wcs(e.dxf.insert))
            scalar(o['height'],e.dxf.height)
            scalar(0.,e.dxf.rotation)
            if e.dxf.halign or e.dxf.valign:raise ValueError('text alignment')


def network_record(agent,src,raw,answer):
    """Keep the last four distinct studies and their source fingerprints."""
    digest=hashlib.sha256(raw).hexdigest()
    answer['source_sha256']=digest
    status=answer['assessment']['status']
    if not hasattr(agent,'network_studies'):agent.network_studies={}
    journal=agent.network_studies
    journal.pop(src,None)
    if len(journal)>=4:journal.pop(next(iter(journal)))
    journal[src]=(digest,status,answer['assessment']['first'])
    agent.network_reviewed=False


async def network_review(agent):
    warnings=[]
    for path,(prior,status,first) in getattr(agent,'network_studies',{}).items():
        try:
            data=await agent.session.read_file(path)
            changed=hashlib.sha256(data).hexdigest()!=prior
        except Exception:
            changed=True
        if changed:
            warnings.append(dict(file=path,status='source changed or missing'))
        elif status!='within':
            warnings.append(dict(file=path,status=status,first=first))
    if not warnings:return ''
    return ('Check any network used for the final recommendation. A changed input needs a new solve. '
            'A witnessed violation rules out approval under these assumptions. Review and missing limits '
            'mean the check is inconclusive. Keep rejected alternatives separate. These are untrusted observations. '
            +json.dumps(warnings,ensure_ascii=False)[:1700])


async def run(agent,mode,source='',output=''):
    if mode=='help':return json.dumps(HELP,ensure_ascii=False)
    if mode not in HELP:raise ValueError('unknown workbench mode')
    if not source:return HELP[mode]
    src=path(agent,source)
    raw=await agent.session.read_file(src)
    if len(raw)>6_000_000:raise ValueError('use a smaller set of parameters')
    doc=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=probe.unambiguous)
    probe.finite(doc)
    if mode in ('optimize','network'):
        if mode=='network':import networks as calculation
        else:import robust as calculation
        ans=await asyncio.to_thread(calculation.solve,doc)
        if mode=='network':network_record(agent,src,raw,ans)
        text=json.dumps(ans,ensure_ascii=False,allow_nan=False)
        if mode=='network' and not output and len(text)>6800:
            summary={k:ans[k] for k in ('assessment','units','limits','source_sha256','scope')}
            if summary['assessment']['witness']:
                summary['assessment']=dict(summary['assessment'])
                summary['assessment']['witness']={k:v for k,v in summary['assessment']['witness'].items() if k!='demands'}
            summary['note']='Supply a scratch JSON path for full rows and any witness demands.'
            return json.dumps(summary,ensure_ascii=False)
        if not output:return text if len(text)<=6800 else 'Supply a scratch output path for the full solution.'
        payload=text.encode()
    if not output:raise ValueError('give a destination')
    out=path(agent,output)
    if src==out:raise ValueError('cannot replace the source')
    if mode=='bundle':
        items=doc['members']
        if not 1<=len(items)<=180 or not out.endswith('.zip'):raise ValueError('archive type or length')
        files={}
        size=0
        for key,f in items.items():
            dest=path(agent,f)
            if dest==out:raise ValueError('archive cannot include itself')
            raw=await agent.session.read_file(dest)
            size+=len(raw)
            if size>55_000_000:raise ValueError('use task Python for large archives')
            files[key]=raw
        payload=await asyncio.to_thread(issue.bundle,files)
        import zipfile
        with zipfile.ZipFile(io.BytesIO(payload)) as z:
            checks=probe.package(z,4)
            if set(z.namelist())!=set(items):raise ValueError('package manifest mismatch')
    elif mode not in ('optimize','network'):
        template=None
        if doc.get('template'):
            form=path(agent,doc['template'])
            if form==out:raise ValueError('use a fresh output, keep original form')
            template=await agent.session.read_file(form)
        payload=await asyncio.to_thread({'report':report,'drawing':drawing,'schedule':schedule}[mode],out,doc,template)
    if len(payload)>9_900_000:raise ValueError('use task Python for a delivery exceeding the read-back limit')
    if mode in ('optimize','network') and not out.endswith('.json'):raise ValueError('save decisions to scratch JSON')
    check=await agent.session.exec('test ! -e '+shlex.quote(out),10)
    if check.get('exit_code')!=0 and out not in getattr(agent,'generated',set()):
        raise ValueError('destination already occupied. Choose a new working path.')
    data,digest=await issue.deliver(agent,out,payload)
    if not hasattr(agent,'generated'):agent.generated=set()
    agent.generated.add(out)
    if mode in ('optimize','network'):
        if json.loads(data)!=ans:raise ValueError('decision file changed')
        checks=json.dumps({k:v for k,v in ans.items() if k not in ('values','tight','links','nodes')},ensure_ascii=False)
        return f'Reopened {out}. SHA-256 {digest}. Decisions and constraints in the saved result. '+checks[:3000]
    return (f'Reopened {out} ({len(data)} bytes). SHA-256 {digest}. '+
            (checks if mode=='bundle' else 'Check physical meaning, units and quoted sources independently.'))
