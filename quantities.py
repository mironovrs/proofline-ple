"""Small explicit unit registry. Reject ambiguous units and incompatible dimensions."""
from decimal import Decimal as D

GROUPS = [
    {"m":"1", "mm":".001", "cm":".01", "ft":".3048", "in":".0254"},
    {"N":"1", "kN":"1000", "lbf":"4.4482216152605", "kip":"4448.2216152605"},
    {"Pa":"1", "kPa":"1000", "MPa":"1000000", "psi":"6894.757293168"},
    {"W":"1", "kW":"1000", "MW":"1000000"},
    {"Wh":"1", "kWh":"1000", "MWh":"1000000"},
    {"V":"1", "kV":"1000", "mV":".001"},
    {"A":"1", "mA":".001", "kA":"1000"},
    {"m3/s":"1", "L/s":".001", "US_gpm":".0000630901964"},
    {"s":"1", "min":"60", "h":"3600"},
    {"kg":"1", "g":".001", "lbm":".45359237"},
]


def compare(source, source_unit, delivered, delivered_unit, tolerance, reference):
    if not isinstance(reference,str) or not reference.strip():
        raise ValueError("specify source sheet/cell and delivered field")
    units = next((g for g in GROUPS if source_unit in g and delivered_unit in g), None)
    if not units:
        raise ValueError("unsupported or incompatible units")
    a,b,t = [D(str(x)) for x in (source,delivered,tolerance)]
    if not all(x.is_finite() and (not x or abs(x.adjusted()) < 100) for x in (a,b,t)) or t < 0:
        raise ValueError("invalid quantities or tolerance")
    expected = a * D(units[source_unit]) / D(units[delivered_unit])
    error = b - expected
    return {"ok":abs(error)<=t, "expected":str(expected), "delta":str(error),
            "unit":delivered_unit, "reference":reference[:400]}
