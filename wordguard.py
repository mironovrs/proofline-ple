"""Bind prose, table headers, row order and record labels in the reopened document.

A flattened text match can find the right row under the wrong heading or
match one line twice. Match logical blocks in order. The template can add
its own content between expected blocks. An exact approval still says
nothing about the truth of a claim or the final printed pagination.
"""
import re
from collections import Counter


def clean(text):
    return ' '.join(re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]','',str(text)).replace('\xad','').split())


def table(values):
    rows=tuple(tuple(clean(x) for x in row) for row in values)
    return 'grid',rows


def scan(blocks):
    for block in blocks:
        if hasattr(block,'rows'):
            yield table([[cell.text for cell in row.cells] for row in block.rows])
        else:
            body=clean(block.text)
            if body:yield 'text',body


def ordered(memo,grid_class,source_lines,numbered=False,keep_lines=None):
    """Build the manifest from the input memo independently of the DOCX writer."""
    def paragraph(x):
        if clean(x):yield 'text',clean(x)
    yield from paragraph(memo.title)
    if numbered:
        purpose=memo.purpose or memo.subject
        if purpose!=memo.title:yield from paragraph(purpose)
        for text in source_lines:yield from paragraph(text)
        summary=memo.authority or next((p for h,a in memo.sections if h!='Determination'
                                          for p in a if type(p)==str),memo.title)
        yield from paragraph(summary)
    else:
        yield from paragraph(memo.subject)
    for name,blocks in memo.sections:
        if numbered:
            blocks=[b for b in blocks if isinstance(b,grid_class) or (b!=summary and b!=memo.decision)]
        if not blocks:continue
        yield from paragraph(name)
        for b in blocks:
            if isinstance(b,grid_class):yield table([b.columns,*b.rows])
            elif numbered or (keep_lines and keep_lines(b)):yield from paragraph(b)
            else:
                for line in str(b).split('\n'):yield from paragraph(line)
    if numbered:
        if memo.decision:yield from paragraph(memo.decision)
    elif source_lines:
        yield from paragraph('Records used')
        for line in source_lines:yield from paragraph(line)


def require(expected,actual,refs=()):
    """Require one occurrence per expected block in document order."""
    anchors=list(expected)
    values=list(actual)
    source_tags=list(refs)
    if len(set(source_tags))!=len(source_tags):raise ValueError('duplicate evidence key')
    used=set()
    for kind,body in anchors:
        words=body if kind=='text' else ' '.join(v for row in body for v in row)
        used.update(re.findall(r'\[(R[1-9]\d*)\]',words))
    if used-set(source_tags):raise ValueError('unknown source tag')
    pos=0
    for i,block in enumerate(anchors,1):
        while pos<len(values) and values[pos]!=block:pos+=1
        if pos==len(values):raise ValueError(f'check {block[0]} block {i} and preceding order')
        pos+=1
    want=Counter(v for k,v in anchors if k=='grid')
    found=Counter(v for k,v in values if k=='grid')
    if any(n!=found[v] for v,n in want.items()):raise ValueError('duplicate issued table')
    return len(anchors)
