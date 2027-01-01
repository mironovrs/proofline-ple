"""Bind a read-only check to explicitly chosen supporting files as well as outputs.

A content hash answers a narrow version question. It does not show that the
program used the source or that this is the controlling document. No model
text or project file is evaluated by this module.
"""
import json
import posixpath
import re
import shlex

import briefpaths

SKIP=re.compile(r'(?i)(?:^|[/._-])(?:tokens?|keys?|credentials?|private|secret[s]?|passwords?|'
                r'graders?|evaluators?|verifiers?|reference_answers?|solutions?|tests?)(?:[/._-]|$)')
FORMATS={'.csv','.tsv','.xlsx','.docx','.md','.txt','.dxf','.pdf','.json','.ifc',
         '.yaml','.yml','.xml','.dat','.png','.jpg','.jpeg','.ies','.idf','.zip'}


def resolve(agent,paths,names):
    if names is None:
        return []
    if not isinstance(names,list) or len(names)>8:
        raise ValueError('give up to eight project source paths')
    selected=[]
    root=posixpath.normpath(agent.session.workdir)
    for s in names:
        if (type(s)!=str or len(s)>400 or not briefpaths.clean(s) or any(ord(c)<32 for c in s)
                or posixpath.splitext(s)[1].lower() not in FORMATS):
            raise ValueError('use a literal project document path')
        p=agent.path(s)
        if (not root.startswith('/') or root=='/' or not p.startswith(root+'/') or
            not briefpaths.clean(p) or SKIP.search(p[len(root):]) or p in paths or p in selected):
            raise ValueError('sources must be distinct project inputs inside the work directory')
        selected.append(p)
    return selected


async def capture(agent,names,probe):
    if not names:
        return {}
    command='python3 -I -S -c '+shlex.quote('OPENING_ONLY=True\n'+probe)+' '+shlex.join(names)
    data=await agent.session.exec(command,15)
    if data.get('exit_code')!=0 or data.get('truncated') or data.get('timed_out'):
        raise ValueError('source snapshot unavailable')
    result=json.loads(data['output'])
    if (not isinstance(result,dict) or set(result)!=set(names)
            or any(not isinstance(v,dict) or not re.fullmatch('[a-f0-9]{64}',str(v.get('sha')))
                   for v in result.values())):
        raise ValueError('need readable single files under 8 MiB each, 24 MiB overall')
    return {p:r['sha'] for p,r in result.items()}


def warning(prior,current):
    changed=[p for p,sha in prior.items() if current.get(p)!=sha]
    if not changed:
        return ''
    return ('Supporting file changed after the check. Confirm the controlling revision and redo '
            'the calculation against the current source. '+', '.join(changed)[:670])


def linked(agent,paths):
    """Offer known sources only when the checked outputs match the tested version.

    The caller may have chosen the wrong relation. Require explicit permission
    in the check to track a source outside that relation.
    """
    extras={}
    for _,hashes,result in getattr(agent,'balances',{}).values():
        if not result.get('ok'):
            continue
        observed={agent.path(s):v for s,v in hashes.items()}
        present=observed.keys()&paths.keys()
        if not present or any(observed[f]!=paths[f].get('sha') for f in present):
            continue
        for f,sha in observed.items():
            if f in paths:
                continue
            try:
                resolve(agent,paths,[f])
            except (TypeError,ValueError):
                continue
            if f in extras and extras[f]!=sha:
                raise ValueError('participating checks disagree on a source version')
            extras[f]=sha
    return extras
