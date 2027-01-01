"""Freeze a logical record, then verify text fields and identity after serialization.

A byte check proves the transport copied the package. This checker asks a
separate question about the cells inside it. The source must be chosen by
the caller. Agreement with a mistaken upstream record can still pass.
"""
from numbers import Real
import math


def key(v):
    if type(v) not in (int,str) or not str(v).strip() or str(v).lstrip().startswith('='):
        raise ValueError('expected literal text or integer identifier')
    return str(v)


def labels(rows,by,fields):
    """Use a literal composite key and an ordered set of non-empty label values."""
    if not (isinstance(by,list) and isinstance(fields,list) and
            1<=len(by)<=8 and 1<=len(fields)<=24 and
            all(isinstance(k,str) and k.strip() for k in by+fields) and
            len(set(by+fields))==len(by+fields)):
        raise ValueError('provide distinct literal names for keys and labels')
    out={}
    for row in rows:
        try:
            k=tuple(key(row[c]) for c in by)
            values=tuple(key(row[c]) for c in fields)
        except KeyError as exc:
            raise ValueError('missing named column') from exc
        if k in out:raise ValueError('duplicate identifier')
        out[k]=values
    if not out:raise ValueError('empty record')
    return out


def compare(a,b):
    if not a or not b:raise ValueError('empty comparison')
    missing=a.keys()-b.keys()
    extra=b.keys()-a.keys()
    shared=a.keys()&b.keys()
    different=sorted(k for k in shared if a[k]!=b[k])
    result=dict(ok=not (missing or extra or different),matched=len(shared),
                only_left=len(missing),only_right=len(extra),label_mismatches=len(different))
    if missing:result['unmatched_left']=min(missing)
    if extra:result['unmatched_right']=min(extra)
    if different:
        k=different[0]
        result.update(first_changed=k,changed_positions=[
            i for i,(l,r) in enumerate(zip(a[k],b[k],strict=True),start=1) if l!=r])
    return result


def same_cell(a,b):
    # The workbook writer stores numbers to seven decimal places. Restrict
    # that tolerance to numeric cells. Do not equate text, blanks or booleans
    # with a number. The default XLSX reader represents an empty string as None.
    if a is None or a=='':return b is None or b==''
    if type(a)==bool or type(b)==bool:return type(a)==type(b) and a==b
    if isinstance(a,Real):
        if not isinstance(b,Real) or not math.isfinite(a) or not math.isfinite(b):return False
        if isinstance(a,int):return a==b
        return math.isclose(a,b,abs_tol=5.01e-8,rel_tol=0)
    return type(a)==str and type(b)==str and a==b


def registry(rows):
    by_id={}
    for r in rows:
        if len(r)!=9:raise ValueError('register row width')
        k=key(r[0])
        if k in by_id:raise ValueError('duplicate requirement')
        by_id[k]=tuple(r[1:])
    if not by_id:raise ValueError('empty register')
    return by_id


def original_table(label,header,rows,saved):
    """Audit the stored header and every requested row, including duplicate clauses.

    An identifier may appear in several legitimately different requirements.
    Comparing a dict indexed by document and clause would lose such entries.
    """
    stream=iter(saved)
    if not header or tuple(next(stream,()))!=tuple(header):
        raise ValueError('reopened header differs on '+label)
    if any(type(h)!=str or not h.strip() for h in header) or len(set(header))!=len(header):
        raise ValueError('blank or duplicate register heading')
    count=0
    for i,planned in enumerate(rows,2):
        actual=next(stream,())
        if len(planned)!=len(header) or len(actual)!=len(header):
            raise ValueError('reopened row missing or ragged on '+label+' '+str(i))
        for field,x,y in zip(header,planned,actual):
            if not same_cell(x,y):
                raise ValueError(f'changed register cell on {label}, row {i}, {field}')
        count+=1
    if not count or any(any(c is not None for c in r) for r in stream):
        raise ValueError('empty register or extra rows on '+label)
    return count


def cable_reference(project,planned):
    # Source circuit records are independent of the schedule writer. The
    # register is the planned set, not a proof of complete clause selection.
    return ({(key(k),):(key(c.label),key(c.install)) for k,c in project.lines.items()},
            registry(planned))


def check_cables(ref,data):
    from issue import reopen
    from recordset import sheets
    parts=reopen(data)
    circuit,obligation=ref
    got=labels(parts['wire_schedule.csv'],['circuit'],['description','install_class'])
    if not compare(circuit,got)['ok']:raise ValueError('schedule description or installation mismatch')
    saved=sheets(parts['constraint_register.xlsx'])['Register']
    found=registry(saved[1:])
    if found.keys()!=obligation.keys():raise ValueError('register coverage changed during export')
    for k,row in obligation.items():
        if not all(same_cell(a,b) for a,b in zip(row,found[k],strict=True)):
            raise ValueError('register content changed during export')
    return len(got),len(found)
