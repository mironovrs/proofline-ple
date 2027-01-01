"""Read a pair of physical columns from the same labelled vector-PDF row.

Use the unit headings as anchors. Rows may be painted in column order. An
ambiguous match stays unresolved. Unit agreement can falsify a reading but
cannot by itself identify the correct row.
"""
from decimal import Decimal
from fractions import Fraction
import math
import re
from quantities import convert


def limits(text):
    """Closed display interval assuming rounding to the last printed place."""
    if not re.fullmatch(r'[+-]?(?:\d{1,12}|\d{1,3}(?:,\d{3}){1,3})(?:\.\d{1,8})?',text):
        raise ValueError('not one printed number')
    value=Decimal(text.replace(',',''))
    half=Fraction(1,2*10**-value.as_tuple().exponent)
    return Fraction(value)-half,Fraction(value)+half


def compare(left,unit,right,other):
    a,b=limits(left)
    c,d=limits(right)
    lo,hi=sorted((convert(a,unit,other),convert(b,unit,other)))
    if lo>d or hi<c:raise ValueError('incompatible displayed units')
    return max(lo,c),min(hi,d)


def centre(text,needle):
    """Require one horizontal label. Return a centre and the typographic height."""
    search=text.search(needle)
    try:
        hit=search.get_next()
        if not hit or search.get_next():raise ValueError('absent or competing anchors')
    finally:search.close()
    first,n=hit
    boxes=[text.get_charbox(i) for i in range(first,first+n)]
    em=max(v-b for _,b,_,v in boxes)
    if not em>0:raise ValueError('invisible anchor')
    left,bottom,right,top=zip(*(z for z in boxes if z[3]-z[1]>.22*em))
    h=max(top)-min(bottom)
    if (h>1.55*em or max(right)<=min(left) or max(top)-min(top)>h*.68
            or not all(math.isfinite(v) for box in boxes for v in box)):
        raise ValueError('anchor is not one line')
    return (min(left)+max(right))/2,(min(bottom)+max(top))/2,h


def columns(label,p,q):
    """Windows around both columns, relative to their spacing and row height."""
    x,y,h=label
    gap=abs(p[0]-q[0])
    if not (h>0 and gap>3*h and x<min(p[0],q[0])-gap*.4
            and min(p[1],q[1])>y+h and abs(p[1]-q[1])<=.5*h):
        raise ValueError('inconsistent table geometry')
    radius=min(gap*.41,h*4)
    return [(cx-radius,y-.63*h,cx+radius,y+.63*h) for cx,_,_ in (p,q)]


def read(raw,phrase,unit,other,heading,context,page_number=None):
    """Check page context, anchors, reading geometry and rounded equivalence."""
    from recordset import _PDF_LOCK,plain
    import pypdfium2 as pdf
    if not (isinstance(phrase,str) and 2<=len(phrase.strip())<=140
            and all(isinstance(s,str) and re.fullmatch(r'[A-Za-z0-9_°/]{1,14}',s) for s in (unit,other))
            and unit!=other):
        raise ValueError('name one row and two different printed units')
    if page_number is None and not (heading and context):raise ValueError('name the page or table context')
    found=[]
    with _PDF_LOCK:
        doc=pdf.PdfDocument(raw)
        try:
            if page_number is None:
                if len(doc)>480:raise ValueError('select a page in the long table')
                indices=range(len(doc))
            elif 1<=page_number<=len(doc):indices=[page_number-1]
            else:raise ValueError('page outside document')
            for n in indices:
                page=doc[n]
                try:
                    tp=page.get_textpage()
                    try:
                        body=plain(tp.get_text_bounded()).casefold()
                        if not all(s.casefold() in body for s in (phrase,heading,context)):continue
                        bounds=columns(centre(tp,phrase),centre(tp,'('+unit+')'),centre(tp,'('+other+')'))
                        left,right=[tp.get_text_bounded(*box).strip() for box in bounds]
                        for cell,(x0,y0,x1,y1) in zip((left,right),bounds):
                            # A wider window should neither complete a clipped value
                            # nor expose another reading in the same column.
                            dx=.065*(x1-x0)
                            dy=.12*(y1-y0)
                            wide=tp.get_text_bounded(x0-dx,y0-dy,x1+dx,y1+dy).strip()
                            if wide!=cell:raise ValueError('unstable table window')
                        compare(left,unit,right,other)
                        found.append((n+1,left,right))
                    finally:tp.close()
                finally:page.close()
        finally:doc.close()
    if len(found)!=1:raise ValueError('no unique pair of table readings')
    return found[0]
