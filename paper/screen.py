"""Offline audit of the team's OWN exports. Does not execute a file or load application state.

Provide the authorized dev task directory only for the twelve Word filenames.
Use a trusted local results.json and our own agent trace. Never point at a grader
or use the analysis as part of the serving harness. Only counts go to stdout.
"""
from pathlib import Path
import collections, json, zipfile, re, sys, ast, io, csv
from xml.etree import ElementTree as ET
import argparse

DOCS={
 'footing-settlement-verification','fill-compaction-acceptance','shoring-design-verification',
 'engineers-estimate-check','emergency-spillway-check','fire-solve-convergence','les-mesh-resolution',
 'solar-supplemental-review','solar-witness-test-package','permission-to-operate-memo',
 'pre-application-capacity-response','backfeed-energization-reply'
}
FLEX={'landscape-sheet-revision','fire-test-validation-memo'}
ZIP={
 'data-hall-device-takeoff':'takeoff.csv locations.csv bom.csv register.csv basis.md',
 'cooling-water-flush-plan':'flush_plan.csv chemistry_plan.csv acceptance_matrix.csv schedule.csv resources.json constraint_register.csv MOP.md',
 'frame-extension-method':'construction_sequence.csv stability_check.csv occupancy_report.csv temporary_works.json constraint_register.csv method_note.md',
 'foundation-strategy':'foundation_geometry.json ground_improvement_plan.json foundation_schedule.xlsx foundation_feasibility_matrix.md constraint_register.xlsx design_basis.md',
 'division-26-specifications':'design_basis.xlsx',
 'heat-rejection-life-cycle-cost':'constraint_register.csv design_basis.md',
 'eor-review-corrections':'disposition_register.csv sheet_index.csv revision_log.csv issue_plan.csv continuation_sheet.md constraint_register.xlsx design_basis.md',
 'lv-cable-sizing':'wire_schedule.csv E-621_wire_schedule.dxf calc_book.xlsx design_basis.md constraint_register.xlsx',
 'wind-diaphragm-shear':'lateral_schedule.xlsx diaphragm_plan.dxf constraint_register.xlsx calculations.pdf design_basis.md',
 'seismic-diaphragm-shear':'design_record.json diaphragm_plan.dxf seismic_calculations.xlsx constraint_register.xlsx design_basis.md',
 'roof-deck-design':'deck_design.xlsx roof_deck_plan.dxf constraint_register.xlsx design_basis.md',
 'mv-conveyance-study':'conveyance_study.xlsx',
}
def raw(path):
    if path.is_symlink() or path.stat().st_size>99*1024**2:raise ValueError('input bound')
    return path.read_bytes()
def valid(n,b):
    if not b.strip():return False
    suffix=Path(n).suffix.lower()
    try:
        if suffix in ('.docx','.xlsx'):
            with zipfile.ZipFile(io.BytesIO(b)) as z:
                part='word/document.xml' if suffix=='.docx' else 'xl/workbook.xml'
                if z.getinfo(part).file_size>24_000_000:return False
                txt=z.read(part)
                if b'<!DOCTYPE' in txt:return False
                tree=ET.fromstring(txt)
                if suffix=='.docx':return bool(''.join(tree.itertext()).strip())
                return bool(tree.findall('.//{*}sheet')) and any(x.startswith('xl/worksheets/') for x in z.namelist())
        if suffix=='.ifc':return b'ISO-10303-21;' in b and b'END-ISO-10303-21;' in b and b'IFCPROJECT(' in b.upper()
        if suffix=='.json':return bool(json.loads(b))
        if suffix=='.csv':
            reader=csv.reader(io.StringIO(b.decode('utf-8-sig')))
            return bool(next(reader)) and bool(next(reader))
        if suffix=='.py':
            return bool(ast.parse(b.decode('utf-8-sig')).body)
        if suffix=='.dxf':return b'SECTION' in b[:1500] and b'EOF' in b[-1024:]
        if suffix=='.pdf':return b'%PDF-' in b[:60] and b'%%EOF' in b[-1024:]
        if suffix in ('.txt','.md'):return bool(b.decode('utf-8-sig').strip())
    except Exception:return False
    return False

def container_test(task,b):
    try:
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            names=[n for n in z.namelist() if not n.endswith('/')]
            if len(names)!=len(set(names)) or sum(n.file_size for n in z.infolist())>180_000_000 or z.testzip():
                return 'parse'
            req=ZIP[task].split()
            if task=='division-26-specifications':
                specs=[n for n in names if n.startswith('specs/') and n.endswith('.docx')]
                if not specs:return 'parts'
                req+=specs
            if task=='heat-rejection-life-cycle-cost':
                graphs=[n for n in names if re.fullmatch('CT_SCHEDULE_[^/]+\\.dxf',n)]
                books=[n.replace('CT_SCHEDULE_','CT_CALC_')[:-4]+'.xlsx' for n in graphs]
                if not graphs:return 'parts'
                req+=graphs+books
            if task=='mv-conveyance-study':
                report=[n for n in names if re.fullmatch('conveyance_study_report\\.(md|pdf|docx)',n)]
                if not report:return 'parts'
                req+=report
            if not set(names).issuperset(req):return 'parts'
            if not all(valid(name,z.read(name)) for name in req):return 'content'
        return 'open'
    except Exception:return 'parse'

def inspect(task,folder,tasks):
    files=[f for f in folder.rglob('*') if '.apps_data' not in f.parts
           and f.is_file() and not f.is_symlink()]
    if task in FLEX:
        possible=[f for f in files if 'output' in f.parts and f.suffix.lower() in ('.docx','.pdf','.md','.txt')]
        if not possible:return 'no-file'
        return 'open' if any(valid(p.name,raw(p)) for p in possible) else 'parse'
    if task in DOCS:
        # In this dev revision the last named Word file in each such request
        # is the requested draft. This was checked against the written brief.
        request=(tasks/task/'instruction.md').read_text(encoding='utf-8-sig')
        names=re.findall(r'(?<![\w.-])[\w.-]+\.docx\b',request,re.I)
        if not names:raise ValueError('confirm requested document naming')
        name=names[-1]
    elif task.startswith('data-hall-mep-routing'):name='solution.py'
    elif task=='data-center-site-model':name='model.ifc'
    elif task in ZIP:name='submission.zip'
    else:raise ValueError('unrecognized identity')
    candidates=[f for f in files if f.name==name]
    if not candidates:return 'no-file'
    if len(candidates)>1:return 'multiple'
    b=raw(candidates[0])
    if task in ZIP:return container_test(task,b)
    return 'open' if valid(name,b) else 'parse'

def trace(trial):
    log=trial/'agent'/'proofline.txt'
    if not log.is_file():return {}
    counts=collections.Counter()
    writes={}
    preads=set()
    for line in log.read_text(encoding='utf-8',errors='ignore').splitlines():
        if line.startswith('harness: context:'):counts['context_events']+=1
        if line.startswith('harness: Specialized'):counts['inconclusive']+=1
        if line.startswith('harness: tool invoked'):counts['tool_events']+=1
        if line.startswith('exec {'):counts['command_events']+=1
        if line.startswith(('write_file {','read_file {')):
            try:params,_=json.JSONDecoder().raw_decode(line.split(' ',1)[1])
            except Exception:continue
            k=params.get('path')
            if not isinstance(k,str):continue
            if line.startswith('write_file '):
                if k in writes and k in preads:counts['write_after_read']+=1
                preads.discard(k)
                writes[k]=line
                counts['write_events']+=1
            if line.startswith('read_file '):
                counts['read_events']+=1
                if k in writes:
                    counts['postwrite_reads']+=1
                    preads.add(k)
    counts['readback_paths']=len(preads)
    counts['written_paths']=len(writes)
    return dict(counts)

def measure(root,tasks):
    result=json.loads((root/'results.json').read_text(encoding='utf-8'))
    data={}
    for row in result['tasks']:
        if not row['measured']:continue
        key=row['id']
        if not re.fullmatch('[a-z0-9-]+',key):raise ValueError('task id')
        files=(root/'artifacts'/key/'files').resolve()
        trial=(root/row['trial']).resolve()
        if root.resolve() not in files.parents or root.resolve() not in trial.parents:
            raise ValueError('expect a local evaluator report with relative paths')
        data[key]=dict(structure=inspect(key,files,tasks),trace=trace(trial))
    return data


if __name__=='__main__':
    arg=argparse.ArgumentParser()
    arg.add_argument('--run',type=Path,required=True)
    arg.add_argument('--tasks',type=Path,required=True)
    arg.add_argument('--out',type=Path,required=True)
    args=arg.parse_args()
    counts=measure(args.run,args.tasks)
    print(collections.Counter(r['structure'] for r in counts.values()))
    with args.out.open('x',encoding='utf-8') as f:
        json.dump(counts,f,indent=2)
