"""Literal revision bindings for supported engineering interfaces.

Ignore only an explicit supersession. Two live editions of the same role
cannot be resolved by picking the biggest number. Keep case and the exact
receipt path. Refuse cross-directory moves and unrequested side effects.
"""
from collections import defaultdict
import hashlib
import io
import posixpath
import re
import zipfile

import briefpaths

# Declared interfaces, not task identifiers. Every solver must also parse its
# actual project records before issuing any design.
ARCHIVES={
    'plan_foundations': (('foundation_geometry.json','foundation_schedule.xlsx','ground_improvement_plan.json'),()),
    'plan_revision': (('disposition_register.csv','sheet_index.csv','issue_plan.csv','revision_log.csv'),()),
    'plan_distribution': (('conveyance_study.xlsx',),('Segments','Markups','Takeoff')),
    'plan_masters': (('design_basis.xlsx',),('Photometric','StepLoad','Division 26')),
    'plan_cables': (('wire_schedule.csv','calc_book.xlsx'),('duct_assignment',)),
    'plan_roof': (('deck_design.xlsx','roof_deck_plan.dxf'),('Diaphragm','sidelap_per_span')),
    'plan_wind': (('lateral_schedule.xlsx','diaphragm_plan.dxf'),('DeckZones','Piers')),
    'plan_seismic': (('seismic_calculations.xlsx','design_record.json','diaphragm_plan.dxf'),()),
    'plan_cooling': ((),('M-CTWR-SCHD','CWSDESIGN','OffDesign','LifeCycleCost','CT_CALC_')),
    'plan_takeoff': (('takeoff.csv','locations.csv','bom.csv','register.csv'),()),
    'plan_loops': (('flush_plan.csv','chemistry_plan.csv','acceptance_matrix.csv','MOP.md'),()),
    'plan_frame': (('temporary_works.json','construction_sequence.csv'),('zone_lifts',)),
}
INPUT=re.compile(r'\b(?:read|provided|reference|original|prior|source|existing|input|template|example|sample|from|compare)\b',re.I)
OUTPUT=re.compile(r'\b(?:create|emit|write|output|provide|submit|deliver|produce|members?|contents?|include|required|return|supply|generate|save)\b',re.I)


def as_input(name,text,m):
    """Filter clear input-only mentions. Weak evidence stays provisional."""
    if '/' in name and any(t.casefold() in ('input','inputs','examples','sources','references','templates')
                           for t in name.split('/')[:-1]):return True
    lead=re.split(r'[.;?!\n]',text[max(0,m.start()-105):m.start()])[-1]
    cues=[(v.start(),True) for v in INPUT.finditer(lead)]+[(v.start(),False) for v in OUTPUT.finditer(lead)]
    if not cues:return False
    return max(cues)[1]


def canonical(leaf):
    name=briefpaths.family(leaf)
    stem,ext=posixpath.splitext(name)
    return re.sub(r'(?i)[_.-]final$','',stem)+ext


class Names:
    def __init__(self,text,wd='/workspace'):
        self.text=briefpaths.active(text)
        self.wd=wd
        self.outer=briefpaths.target(text,wd)
        self.paths=briefpaths.explicit(text,wd)
        self.names=defaultdict(set)
        self.member=defaultdict(set)
        self.relative=defaultdict(set)
        for match in briefpaths.FILE.finditer(self.text):
            name=briefpaths.anchored(match[0],wd)
            if not briefpaths.clean(name):continue
            leaf=posixpath.basename(name)
            slot=canonical(leaf)
            self.names[slot].add(leaf)
            if '/' not in name and not as_input(name,self.text,match):
                self.member[slot].add(leaf)
            if not name.startswith('/'):self.relative[slot].add(name)

    def unique(self,role):
        opts=self.names.get(role,())
        if len(opts)>1:raise ValueError('conflicting live file revisions for '+role)
        return next(iter(opts)) if opts else role

    def input_name(self,path):
        directory,leaf=posixpath.split(path)
        mapped=self.unique(leaf)
        return posixpath.join(directory,mapped)

    def output_name(self,path):
        directory,leaf=posixpath.split(path)
        mapped=self.unique(leaf)
        actual=posixpath.join(directory,mapped)
        full=posixpath.normpath(posixpath.join(self.wd,actual))
        destinations={p for p in self.paths if canonical(p)==leaf}
        if destinations!={full}:
            raise ValueError('unsupported destination')
        return actual

    def member_name(self,name):
        prefix,leaf=posixpath.split(name)
        mapped=self.unique(leaf)
        if mapped==leaf:return name
        if prefix or self.member.get(leaf)!={mapped}:raise ValueError('unconfirmed output alias '+leaf)
        return mapped

    def route(self):
        text=self.text
        if self.outer:
            matches=[]
            for key,(files,words) in ARCHIVES.items():
                if not all(s in text for s in words):continue
                if any(len(self.names.get(f,()))!=1 or not self.member.get(f) for f in files):continue
                matches.append(key)
            return matches[0] if len(matches)==1 else None
        # A ZIP commission that is ambiguous, unsupported or multi-output
        # must not accidentally turn into a single memo.
        if any(p.lower().endswith('.zip') for p in self.paths):return None
        if any(len(v)>1 for k,v in self.names.items()
               if k in ('solution.py','model.ifc','reconciliation.json','agent_view.json','ifc_contract.md')):
            return None
        if 'street tree' in text.lower() and 'resubmittal' in text.lower() and 'output/' in text and 'memo' in text.lower():
            return 'street_review'
        if ('solution.py' in self.names and any(canonical(p)=='solution.py' for p in self.paths)
                and all(part in text for part in ('Pset_DCM_','A-601','CRAH'))):
            return 'plan_services'
        if all(key in self.names for key in ('agent_view.json','ifc_contract.md','model.ifc')) and any(
                canonical(p)=='model.ifc' and '/submission/' in p for p in self.paths):
            return 'site'
        if '.docx' in text.lower() or re.search(r'\bWord\b',text):return 'office_job'
        return None


def stale_mentions(payload,changed):
    """Find old literal basenames in text and contiguous Office XML.

    An advisory stop on this automatic path. Never rewrite a source citation,
    a drawing, or a revision label based on a string substitution. PDF text,
    fragmented character runs and formula semantics need a separate review.
    """
    if not changed:return []
    import probe
    names=b'|'.join(re.escape(s.encode()) for s in sorted(changed))
    find=re.compile(rb'(?<![\w.-])(?:'+names+rb')(?![\w/-]|\.\w)')
    def parts(name,data):
        ext=posixpath.splitext(name)[1].lower()
        if ext in ('.csv','.tsv','.md','.txt','.dxf','.json','.xml','.html','.ifc'):
            yield data
        if ext in ('.xlsx','.docx','.pptx'):
            with zipfile.ZipFile(io.BytesIO(data)) as book:
                for item in probe.directory(book,48*1024**2):
                    if item.filename.lower().endswith(('.xml','.rels')):
                        yield book.read(item)
    missed=[]
    for leaf,blob in payload.items():
        for paragraph in parts(leaf,blob):
            found=find.search(paragraph)
            if found:
                missed.append((leaf,found[0].decode()))
                break
    return missed


def adapt_zip(raw,plan):
    """Translate only unambiguous archive labels. Never rewrite a member's content.

    Verify individual payload digests after delivery using the inverse index.
    Unsupported path moves remain a task for the general solver.
    """
    import issue
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        if len(names)!=len(set(names)):raise ValueError('duplicate internal name')
        rename={k:plan.member_name(k) for k in names}
        if len({v.casefold() for v in rename.values()})!=len(rename):
            raise ValueError('conflicting outputs')
        if all(v==k for k,v in rename.items()):return raw,None
        records={rename[k]:z.read(k) for k in names}
        stale=stale_mentions(records,{k for k,v in rename.items() if k!=v})
        if stale:raise ValueError('review a cross-reference before renaming '+str(stale[0])[:95])
    return issue.bundle(records),{v:(k,hashlib.sha256(records[v]).digest()) for k,v in rename.items()}


def checked_view(saved,index):
    """Return original field labels for the engineering replay, after a literal name check."""
    import issue
    if index is None:return saved
    restored={}
    with zipfile.ZipFile(io.BytesIO(saved)) as z:
        if sorted(z.namelist())!=sorted(index):raise ValueError('delivered labels changed')
        for label,(role,digest) in index.items():
            data=z.read(label)
            if hashlib.sha256(data).digest()!=digest:raise ValueError('delivered record changed')
            restored[role]=data
    return issue.bundle(restored)
