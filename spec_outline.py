"""Literal numbering for section articles and nested edited lists.

Preserve hierarchy across editorial deletions. A rejected parent cannot
donate clauses to a different configuration. A lead-in whose entire selection
disappears must also disappear. Number only after those decisions.
"""
import re


def marker(depth, n):
    if not (1<=depth<=4 and n>=1):
        raise ValueError('unsupported list level or position')
    if depth in (1,3):
        if n>26:
            raise ValueError('split the list into separate articles')
        label = chr(96+n)
    else:
        label = str(n)
    return '('+label+')' if depth in (2,3) else label+'.'


def prompt(text):
    return text.rstrip().lower().endswith((':','as follows.','including.','listed below.'))


def edited_list(items):
    """items contains (original depth, approved text or empty), in document order."""
    tree = []
    stack = [tree]
    for depth, text in items:
        if not 1<=depth<=min(4,len(stack)):
            raise ValueError('list hierarchy skips an ancestor')
        stack = stack[:depth]
        branches = []
        stack[-1].append((text,branches))
        stack.append(branches)

    def visit(nodes,d):
        rows = []
        accepted = 0
        for line,children in nodes:
            if not line:
                continue
            nested = visit(children,d+1)
            if prompt(line) and not nested:
                continue
            accepted += 1
            rows.append(('list'+str(d),marker(d,accepted)+' '+line))
            rows.extend(nested)
        return rows
    return visit(tree,1)


def limited(nodes):
    """Keep up to two untitled paragraphs in any one numbered subpart."""
    count = sum(x[0]=='text' for x in nodes)
    if count<=2:
        return nodes
    result = []
    n = 0
    for row in nodes:
        if row[0]=='text':
            n+=1
            result.append(('list1',marker(1,n)+' '+row[1]))
        else:
            result.append(row)
            n = 0
    return result


def referenced(code, body):
    # A title ending in .1 or -A is not the base publication.
    expr = r'(?<![\w./-])'+re.escape(code)+r'(?![\w/-]|\.\d)'
    return re.search(expr,body) is not None


def heading(title):
    """Title case for ordinary words. Keep mixed technical notation."""
    return re.sub(r"\b[A-Za-z][A-Za-z']*\b",
                  lambda m:m[0] if any(c.isupper() for c in m[0][1:]) else m[0].capitalize(),title)


def check(lines):
    """Independent check of number progression, text blocks and literal markers."""
    section = 0
    counter = []
    paragraphs = 0
    listing = []
    for kind,body in lines:
        if not body.strip():
            raise ValueError('empty section paragraph')
        if kind=='part':
            section += 1
            if not body.startswith('PART '+str(section)+'   '):
                raise ValueError('part number')
            counter,paragraphs = [section],0
        if kind in ('heading','lower'):
            name,title = body.split(' ',1)
            digits = list(map(int,name.split('.')))
            if not (2<=len(digits)<=min(7,len(counter)+1)):
                raise ValueError('subpart depth')
            expected = (counter+[0])[:len(digits)]
            expected[-1] += 1
            if expected!=digits or (len(digits)==2)!=(kind=='heading') or not title.strip():
                raise ValueError('subpart number or title')
            if kind=='heading' and title!=title.upper():
                raise ValueError('article case')
            counter,paragraphs = expected,0
        if kind=='text' and len(counter)>=2:
            paragraphs += 1
            if paragraphs>2:
                raise ValueError('too many untitled paragraphs')
        if kind.startswith('list'):
            d = int(kind[4:])
            if not 1<=d<=min(4,len(listing)+1):
                raise ValueError('orphan item')
            idx = (listing+[0])[d-1]+1
            if d==1 and body.startswith('a. '):
                idx = 1
            if not body.startswith(marker(d,idx)+' '):
                raise ValueError('ordered list marker')
            listing = listing[:d-1]+[idx]
        else:
            listing = []
    if section!=3:
        raise ValueError('expected three parts')
