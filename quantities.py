"""Small explicit unit registry. Reject ambiguous units and incompatible dimensions."""
from decimal import Decimal as D
from fractions import Fraction as F
from balance import scale

# Absolute temperatures have an offset. Temperature differences live in balance.BASE.
TEMPERATURE={"K":(F(1),F(0)),"degC":(F(1),F("273.15")),"degF":(F(5,9),F("459.67"))}
MOMENT={"N_m":F(1),"kN_m":F(1000),"lbf_ft":scale(["lbf","ft"])[0],
        "kip_ft":scale(["kip","ft"])[0],"kip_in":scale(["kip","in"])[0]}


def convert(value,src,dst):
    if not (isinstance(src,str) and isinstance(dst,str)):raise ValueError("use explicit units")
    if src in TEMPERATURE or dst in TEMPERATURE:
        if src not in TEMPERATURE or dst not in TEMPERATURE:raise ValueError("absolute or difference?")
        a,b=TEMPERATURE[src]
        c,d=TEMPERATURE[dst]
        k=(value+b)*a
        if k<0:raise ValueError("below absolute zero")
        return k/c-d
    if src in MOMENT or dst in MOMENT:
        if src not in MOMENT or dst not in MOMENT:raise ValueError("moment units required")
        return value*MOMENT[src]/MOMENT[dst]
    a,d=scale([src])
    b,e=scale([dst])
    if d!=e:raise ValueError("incompatible dimensions")
    return value*a/b


def display(value):
    return str(D(value.numerator)/D(value.denominator))


def compare(source, source_unit, delivered, delivered_unit, tolerance, reference):
    if not isinstance(reference,str) or not reference.strip():
        raise ValueError("specify source sheet/cell and delivered field")
    if any(len(str(x))>128 for x in (source,delivered,tolerance)):raise ValueError("large number")
    a,b,t = [D(str(x)) for x in (source,delivered,tolerance)]
    if not all(x.is_finite() and (not x or abs(x.adjusted()) < 100) for x in (a,b,t)) or t < 0:
        raise ValueError("invalid quantities or tolerance")
    expected = convert(F(a),source_unit,delivered_unit)
    if delivered_unit in TEMPERATURE:convert(F(b),delivered_unit,"K")
    error = F(b) - expected
    return {"ok":abs(error)<=F(t), "expected":display(expected), "delta":display(error),
            "unit":delivered_unit, "reference":reference[:400]}
