"""Protect project actions against lost replies and duplicate attempts.

This only governs operations inside the simulated project supplied to a task.
The fingerprint is session-local. Acknowledgement and observation are distinct.
"""
import base64
import hashlib
import json
import re


CREATE=re.compile(r'(?:^|[^a-z0-9])(?:post|send|create|invite|submit|add|publish|upload|'
                  r'append|dispatch|comment|attach|schedule|close|approve|notify)(?:[^a-z0-9]|$)')
READ=re.compile(r'(?:^|[^a-z0-9])(?:get|list|read|fetch|lookup|search|find|describe|view|'
                r'query|check|inspect|show)(?:[^a-z0-9]|$)')


def fingerprint(route,raw,args):
    action=re.sub('([a-z0-9])([A-Z])',r'\1_\2',raw).lower()
    change=CREATE.search(action)
    if not change:return
    lookup=READ.search(action)
    if lookup and lookup.start()<change.start():return
    if isinstance(args,str):args=json.loads(args)
    if args is None:args={}
    if not isinstance(args,dict):raise ValueError('tool arguments must be a JSON object')
    encoded=json.dumps([route,args],sort_keys=True,allow_nan=False,separators=(',',':'))
    return hashlib.sha256(encoded.encode()).hexdigest()


def reserve(agent,route,raw,args):
    """Use one namespace for the direct tool and the JSON catalog wrapper."""
    key=fingerprint(route,raw,args)
    if key is None:return True
    if key in agent.pending_mutations:return False
    agent.pending_mutations.add(key)
    return True


def complete(data,rows,limit):
    """A truncated listing cannot support a claim that no matching object exists."""
    if not isinstance(rows,list):return False
    pages=data.get('pagination') or {}
    if not isinstance(pages,dict):return False
    total=None
    for meta in (data,pages):
        if meta.get('has_more') or meta.get('next_page'):return False
        for key in ('total','total_count','total_entries'):
            if meta.get(key) is None:continue
            val=meta[key]
            if not isinstance(val,(int,str)) or not str(val).isdigit():return False
            total=int(val)
            if total!=len(rows):return False
    return total is not None or len(rows)<limit


def payload_matches(reply,payload):
    """Require a uniquely identified byte stream. None means unavailable."""
    if not isinstance(reply,dict):return
    texts=[r[k] for r in (reply,reply.get('file'),reply.get('data')) if isinstance(r,dict)
           for k in ('content_base64','data_base64') if isinstance(r.get(k),str)]
    if not texts:return
    if len(set(texts))!=1:return False
    try:value=base64.b64decode(texts[0],validate=True)
    except ValueError:return False
    return value==payload


async def observe_once(push,read,verify):
    """A lost reply is unresolved until a fresh, independent read agrees.

    A read still runs when the mutation raises. No second mutation is attempted.
    Cancellation remains cancellation.
    """
    error=None
    reply=None
    try:reply=await push()
    except Exception as exc:error=exc
    state=await read()
    if not verify(state,reply):raise ValueError('project state not confirmed, inspect before acting') from error
    return state,error is not None
