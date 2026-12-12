"""Controlled unit vocabulary and exact Decimal helpers.

Units are stored as the exact symbol shown to users. Adding a unit is a code change reviewed with
its consumers; a free-text unit would let two spellings of one unit defeat comparison.
"""

from decimal import ROUND_HALF_UP, Decimal

RESULT_UNITS = [
    ("%", "% (percent)"),
    ("% w/w", "% w/w"),
    ("% w/v", "% w/v"),
    ("% v/v", "% v/v"),
    ("% of label claim", "% of label claim"),
    ("mg/g", "mg/g"),
    ("mg/kg", "mg/kg"),
    ("µg/g", "µg/g"),
    ("µg/kg", "µg/kg"),
    ("ppm", "ppm"),
    ("ppb", "ppb"),
    ("mg/mL", "mg/mL"),
    ("g/mL", "g/mL"),
    ("CFU/g", "CFU/g"),
    ("CFU/mL", "CFU/mL"),
    ("MPN/g", "MPN/g"),
    ("MPN/mL", "MPN/mL"),
    ("EU/mL", "EU/mL"),
    ("pH", "pH"),
    ("°C", "°C"),
    ("mPa·s", "mPa·s"),
    ("mm", "mm"),
    ("µm", "µm"),
    ("N", "N (newton)"),
    ("min", "min"),
    ("count", "count"),
]

# Units a method's calculation may give its result in: a result unit or, for uniformity of
# dosage units by mass variation, the mass of a unit (a capsule's gross mass less its shell).
CALCULATION_UNITS = RESULT_UNITS + [("mg", "mg (mass of a unit)"), ("g", "g (mass of a unit)")]

QUANTITY_UNITS = [
    ("mg", "mg"),
    ("g", "g"),
    ("kg", "kg"),
    ("mL", "mL"),
    ("L", "L"),
    ("units", "units (items)"),
]

# Units of the raw measurements a calculation starts from: every result and quantity unit plus
# the few that only occur before a calculation (volumes, amounts, instrument responses).
INPUT_EXTRA_UNITS = [
    ("µL", "µL"),
    ("µg", "µg"),
    ("mmol/L", "mmol/L"),
    ("mol/L", "mol/L"),
    ("peak area", "peak area"),
    ("AU", "AU (absorbance units)"),
    ("factor", "factor (dimensionless)"),
]
INPUT_UNITS = RESULT_UNITS + QUANTITY_UNITS + INPUT_EXTRA_UNITS


def plain(value):
    """Exact Decimal as a plain string without exponent or padded scale; None stays None."""
    if value is None:
        return None
    text = format(Decimal(value).normalize(), "f")
    return "0" if text in {"-0", ""} else text


def rounded(value, decimals):
    """Round half up to the stated number of decimals, used only when a test specifies it."""
    if decimals is None:
        return Decimal(value)
    return Decimal(value).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
