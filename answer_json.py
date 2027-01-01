"""Accept one JSON document, plain or in a single Markdown code block."""
import json
import re
from probe import finite,unambiguous

FENCE=re.compile(r'\x60{3}[ \t]*(?:json)?[ \t]*\r?\n(.*?)\r?\n[ \t]*\x60{3}',re.S|re.I)


def object_only(text,fields=None):
    if not isinstance(text,str) or not text.strip() or len(text)>200000:raise ValueError('JSON document required')
    source=text.strip()
    m=FENCE.fullmatch(source)
    if m:source=m[1]
    result=json.loads(source,object_pairs_hook=unambiguous)
    if not isinstance(result,dict):raise ValueError('expected JSON object')
    if fields is not None and set(result)!=set(fields):raise ValueError('unexpected JSON fields')
    finite(result)
    return result
