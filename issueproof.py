"""Rebuild revision dependencies from the plotted callouts and exported responses."""
from collections import defaultdict,deque


def source_links(group):
    graph=defaultdict(set)
    for sheet in group.sheets.values():
        for key,block in sheet.blocks.items():
            for tag,detail,_ in block.refs:
                if tag not in group.sheets or detail not in group.sheets[tag].blocks:
                    raise ValueError('orphaned plot reference')
                graph[tag,detail].add((sheet.no,key))
    return graph


def paths(graph,start):
    """One deterministic shortest path for each affected view. Loops are harmless."""
    routes={start:(start,)}
    queue=deque([start])
    while queue:
        v=queue.popleft()
        for w in sorted(graph.get(v,())):
            if w not in routes:
                routes[w]=routes[v]+(w,)
                queue.append(w)
    return routes


def chain(steps):
    return ' → '.join(f'{sheet}/{view}' for sheet,view in steps)


def witnesses(group,accepted):
    graph=source_links(group)
    examples=[]
    for c in group.comments:
        if c.name not in accepted:continue
        targets=paths(graph,(c.sheet,c.view))
        reached={}
        for (sheet,key),seq in targets.items():
            if sheet!=c.sheet:reached.setdefault(sheet,seq)
        if set(reached)!=c.impacted:raise ValueError('incomplete reverse callout set')
        route=max(reached.values(),key=len,default=())
        examples.append((c,len(reached),chain(route) if route else 'Direct only'))
    return examples


def check_review(group,rows):
    """Do not allow identical money totals to mask swapped comment IDs or views."""
    graph=source_links(group)
    index={c.name:c for c in group.comments}
    if len(index)!=len(group.comments) or len(rows)!=len(index):raise ValueError('review row count')
    required={group.index}
    for r in rows:
        c=index.pop(r['COMMENT_ID'],None)
        if not c:raise ValueError('invalid review ID')
        if (r['PRIMARY_SHEET'],r['PRIMARY_VIEW'],r['AUTHOR'],r['SIGNIFICANCE'])!=(
                c.sheet,c.view,c.author,c.significance):
            raise ValueError('lost provenance')
        active=r['RESPONSE']=='CONCUR'
        if c.reason:
            valid,reply,closure='VOID','NOT_APPLICABLE',('CLOSED_ELEVATED' if c.tombstone else 'VOID')
        elif active:
            valid,reply,closure='VALID','CONCUR','INCORPORATED'
        elif c.optional:
            valid,reply='VALID','NON_CONCUR'
            closure='NON_CONCUR_DOCUMENTED'
        else:raise ValueError('mandatory correction unresolved')
        if (r['VALIDITY'],r['RESPONSE'],r['CLOSURE'],r['VOID_REASON'])!=(valid,reply,closure,c.reason):
            raise ValueError('unsupported disposition')
        if r['CHANGE_KIND']!=(c.kind if active else 'NONE') or not r['RESOLUTION'].strip():
            raise ValueError('missing or inconsistent action')
        direct=set()
        indirect=set()
        if active:
            direct={c.sheet}
            if c.add:direct.add(c.new)
            indirect={tag for tag,key in paths(graph,(c.sheet,c.view))}-direct
        for field,items in [('SHEETS_CHANGED',direct),('SHEETS_IMPACTED',indirect)]:
            if r[field]!=';'.join(tag for tag in group.order if tag in items):
                raise ValueError('incorrect disposition footprint')
            required.update(items)
    return required


def check_index(group,complete,required,changes,plans,listed,job,height):
    planned=[k for k in group.order if k in required or not group.all[k].added]
    if [r['SHEET_NUMBER'] for r in complete]!=planned:raise ValueError('issued sheet order')
    log={r['SHEET_NUMBER']:r for r in changes}
    amend=listed['issue_state']=='AMENDMENT'
    for i,r in enumerate(complete,1):
        key=r['SHEET_NUMBER']
        sh=group.all[key]
        active=key in required
        op='ADD' if sh.added else 'REPLACE' if active else 'UNCHANGED'
        if (int(r['INDEX_ORDER']),r['IN_THIS_ISSUE'],r['ISSUE_ACTION'],r['SHEET_NAME'])!=(
                i,'YES' if active else 'NO',op,sh.title):
            raise ValueError('issued sheet action')
        mark=sh.rev
        if active:
            row=log[key]
            if amend:
                mark=str(1+max([int(v[0]) for v in sh.history if v[0].isdigit()] or [0]))
                pos=(1 if row['OVERFLOW_OPTION']=='1' and len(sh.history)>=height
                     else len(sh.history)+1)
                if (row['MARK'],int(row['ROW_POSITION']))!=(mark,pos):raise ValueError('wrong revision position')
            elif row['MARK'] or row['ROW_POSITION']:raise ValueError('spurious revision position')
        if r['CURRENT_REVISION']!=mark:raise ValueError('index revision')
    n=listed['n_bundles']
    if {int(r['BUNDLE_ID']) for r in plans}!=set(range(1,n+1)):raise ValueError('file numbering')
    prefix=str(job)+('Amend'+listed['change_number'] if amend else '')+'dwg'
    for row in plans:
        sh=group.all[row['SHEET_NUMBER']]
        suffix=str(row['BUNDLE_ID'])+'of'+str(n) if n>1 else ''
        if (row['BUNDLE_FILE']!=prefix+suffix+'.pdf' or float(row['PLOT_PDF_MB'])!=sh.size
                or row['DISCIPLINE_DESIGNATOR']!=sh.prefix):
            raise ValueError('plot inventory')
