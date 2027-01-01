"""Resolve dated instructions and select explicitly named positions in plan space."""
from collections import Counter
from datetime import date
import math
import re


_WORDS = 'first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth'.split()
_RANK = {word: i+1 for i,word in enumerate(_WORDS)}


def chronology(records, sheet_date):
    """Only dated revisions after the drawing issue. Equal dates need a human order."""
    cutoff = date.fromisoformat(sheet_date)
    dated = []
    for name, body in records:
        text = ' '.join(body.upper().replace('**','').split())
        days = re.findall(r'\bDATE OF THIS ADDENDUM:\s*(\d{4}-\d\d-\d\d)\b',text)
        if len(days) != 1:
            raise ValueError(f'no unique issue date for {name}')
        issued = date.fromisoformat(days[0])
        if issued > cutoff:
            dated.append((issued.isoformat(),name,text))
    if any(n > 1 for n in Counter(t[0] for t in dated).values()):
        raise ValueError('clarify same-day revision order')
    return sorted(dated)


def _rank(word):
    if word in _RANK:
        return _RANK[word]
    match = re.fullmatch(r'([1-9]\d*)(st|nd|rd|th)',word)
    if not match:
        raise ValueError('unrecognized ordinal')
    value = int(match[1])
    end = 'th' if 11 <= value%100 <= 13 else {1:'st',2:'nd',3:'rd'}.get(value%10,'th')
    if end != match[2]:
        raise ValueError('ordinal suffix')
    return value


def position_list(text):
    """Parse enumerated positions. An inclusive range must be explicit."""
    parts = re.split(r'\s*(?:,\s*(?:and\b)?|\band\b|&)\s*',text.casefold().strip())
    ranks = []
    for part in parts:
        pair = re.split(r'\s+(?:through|to)\s+',part.strip())
        if len(pair) == 1:
            ranks.append(_rank(pair[0]))
        elif len(pair) == 2:
            lo,hi = map(_rank,pair)
            if not lo < hi <= lo+1000:
                raise ValueError('ambiguous position range')
            ranks.extend(range(lo,hi+1))
        else:
            raise ValueError('ambiguous position list')
    if len(set(ranks)) != len(ranks):
        raise ValueError('duplicate replacement position')
    return tuple(ranks)


def select(points, ranks, instruction):
    """The drawing origin is at top left. A tie across a selected boundary is ambiguous."""
    origin = re.findall(r'\bfrom\s+(?:the\s+)?(south|north|west|east)\b',instruction.casefold())
    if len(set(origin)) != 1 or not ranks or min(ranks) < 1 or max(ranks) > len(points):
        raise ValueError('revision requires manual interpretation')
    direction = origin[0]
    distance = {'south':lambda p:-p.y, 'north':lambda p:p.y, 'east':lambda p:-p.x,
                'west':lambda p:p.x}[direction]
    if not all(math.isfinite(distance(p)) for p in points):
        raise ValueError('invalid drawing coordinate')
    ordered = sorted(points,key=distance)
    for i, (p,q) in enumerate(zip(ordered, ordered[1:]),1):
        if (i in ranks) != (i+1 in ranks) and math.isclose(distance(p),distance(q),abs_tol=1e-6):
            raise ValueError('tied replacement position')
    return [ordered[i-1] for i in ranks], direction
