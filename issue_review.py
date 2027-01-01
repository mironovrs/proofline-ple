"""Verify the decisions a reviewer can recover from a released package."""
import math
import re


def same_register(rows, derived):
    """Compare by natural key so sorting cannot hide a missing or duplicated row."""
    def index(field):
        result={}
        labels=set()
        columns={'id','document','clause','requirement','value','items_bound'}
        for row in field:
            if set(row)!=columns or any(not v.strip() for v in row.values()):
                raise ValueError('incomplete register')
            key=tuple(row[k] for k in ('document','clause','requirement','items_bound'))
            if key in result or row['id'] in labels:
                raise ValueError('ambiguous register')
            labels.add(row['id'])
            result[key]=row['value']
        if not result:raise ValueError('no authority cited')
        return result
    found=index(rows)
    expected=index(derived)
    if found!=expected:raise ValueError('authority or value changed after export')
    return len(found)


def decisions(markdown, authority, margin):
    """Match one governing line per item to the margins recalculated after export."""
    lines=[x.strip() for x in markdown.splitlines()]
    history=[x for x in lines if x.upper().startswith('CONFLICT ')]
    if not authority or sorted(history)!=sorted(authority):
        raise ValueError('unresolved document conflict')
    announced={}
    for text in lines:
        if not text.upper().startswith('GOVERNING CONSTRAINT '):continue
        finding=re.fullmatch(r'GOVERNING CONSTRAINT ([^:]+): (.+) \(relative margin (-?\d+\.\d+)\)',text)
        if not finding:raise ValueError('incomplete controlling margin')
        key,name,number=finding.groups()
        if key in announced:raise ValueError('duplicate controlling margin')
        announced[key]=(name,float(number))
    if not margin or set(announced)!=set(margin):
        raise ValueError('missing or extraneous controlling margin')
    for key,limits in margin.items():
        name,value=announced[key]
        if not limits or not all(math.isfinite(x) for x in limits.values()):
            raise ValueError('unverified reserve')
        # Tolerance covers the printed seven-place decimal and the DXF round trip.
        # It is much smaller than a tolerance suitable for a field measurement.
        if (name not in limits or not math.isfinite(value) or
                abs(value-limits[name])>1.e-6 or limits[name]-min(limits.values())>1.e-6):
            raise ValueError('wrong controlling constraint or reserve')
    return len(announced)
