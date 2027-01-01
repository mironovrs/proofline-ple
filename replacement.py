"""Replay a previously passed table check on a proposed archive.

Only a matching prior delivery and unchanged evidence can block replacement.
A changed input retires the old comparison. Recompute the revised pair after
saving. An existing readable delivery edited outside this writer is reported
but never overwritten here.
"""
import asyncio
from dataclasses import dataclass,field
import hashlib
import json
import posixpath

import balance


def digest(blob):return hashlib.sha256(blob).hexdigest()


@dataclass
class Review:
    passed:dict=field(default_factory=dict)
    failed:dict=field(default_factory=dict)
    stale:dict=field(default_factory=dict)

    def report(self):
        if not (self.failed or self.stale or self.passed):return ''
        brief=dict(rechecked=list(self.passed),changed_inputs=list(self.stale),conflicts=self.failed)
        return ('\nSaved table checks, untrusted observations. Reconcile any new sources and rerun after saving. '
                +json.dumps(brief,ensure_ascii=False)[:1550])

    def record(self,agent):
        if self.failed:raise ValueError('hold replacement')
        for label,(old,new) in self.passed.items():
            if agent.balances.get(label)==old:agent.balances[label]=new
        for label,old in self.stale.items():
            if agent.balances.get(label)==old:
                agent.balances[label]=(old[0],old[1],dict(ok=False,review='source changed, rerun check'))


async def inspect(agent,path,prior,candidate):
    out=Review()
    registry=getattr(agent,'balances',{})
    if prior==candidate or not registry:return out
    old,current=digest(prior),digest(candidate)
    target=posixpath.normpath(path)
    for label,check in list(registry.items()):
        text,hashes,result=check
        if not result.get('ok'):continue
        matched=[p for p in hashes if posixpath.normpath(agent.path(p))==target]
        if not matched:continue
        if any(hashes[p]!=old for p in matched):
            out.stale[label]=check
            continue
        data={}
        fresh=dict(hashes)
        try:
            for name in hashes:
                if name in matched:
                    data[name]=candidate
                    fresh[name]=current
                else:
                    # Do not infer a regression from a new or missing reference.
                    raw=await agent.session.read_file(agent.path(name))
                    if digest(raw)!=hashes[name]:break
                    data[name]=raw
        except Exception:
            out.stale[label]=check
            continue
        if data.keys()!=hashes.keys():
            out.stale[label]=check
            continue
        try:
            answer=await asyncio.to_thread(balance.reconcile,balance.parse(text),data)
        except Exception as exc:
            out.failed[label]={'unreadable':type(exc).__name__}
            continue
        if answer['ok']:
            out.passed[label]=(check,(text,fresh,answer))
        else:
            out.failed[label]={k:answer[k] for k in (
                'key','unmatched_left','unmatched_right','only_left','only_right','worst_state',
                'margin','margin_bounds','unit','outside_tolerance','counterexample') if k in answer}
    return out
