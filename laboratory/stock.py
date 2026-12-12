"""Units of the quantity in stock of a reagent, reference standard or prepared solution lot.

A lot's stock is counted in one unit, set by its first entry: the quantity received or
prepared, or the first stock count of a lot recorded before its stock was counted. A quantity
given in another unit of the same kind (mass, volume or items) is converted exactly, by a power
of ten; units of different kinds are never converted (no density is assumed). Nothing is
rounded: a converted quantity that would need more than ``PLACES`` decimals is refused.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError

from catalog.units import plain

# Each unit's kind and its size as a power of ten of the smallest unit of that kind.
UNITS = {
    "µg": ("mass", 0),
    "mg": ("mass", 3),
    "g": ("mass", 6),
    "kg": ("mass", 9),
    "µL": ("volume", 0),
    "mL": ("volume", 3),
    "L": ("volume", 6),
    "units": ("items", 0),
}

# The units a lot's stock is counted in.
STOCK_UNITS = [
    ("mg", "mg"),
    ("g", "g"),
    ("kg", "kg"),
    ("µL", "µL"),
    ("mL", "mL"),
    ("L", "L"),
    ("units", "units (containers or items)"),
]

# Decimals kept in a balance: enough for a microgram counted in kilograms.
PLACES = 9
# Digits of a balance (``StockEntry.balance``), so 13 before the decimal point.
DIGITS = 22

# Ways a unit is typed, in lower case (the Greek mu is read as the micro sign).
ALIASES = {
    "µg": "µg",
    "ug": "µg",
    "mcg": "µg",
    "mg": "mg",
    "g": "g",
    "kg": "kg",
    "µl": "µL",
    "ul": "µL",
    "ml": "mL",
    "l": "L",
    "unit": "units",
    "units": "units",
}


def unit_of(text):
    """The unit ``text`` names (``µg``, ``mg``, ``g``, ``kg``, ``µL``, ``mL``, ``L`` or
    ``units``), or "" when it names none of them."""
    key = (text or "").strip().replace("μ", "µ").lower()
    return ALIASES.get(key, "")


def kind_of(unit):
    return UNITS[unit][0]


def units_like(unit):
    """The units a quantity of a lot counted in ``unit`` may be given in, smallest first."""
    kind = kind_of(unit)
    return [name for name, (other, _) in UNITS.items() if other == kind]


def either(names):
    """The names as a list in words, for example "µL, mL or L"."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"


def convert(quantity, unit, to):
    """``quantity`` given in ``unit`` (any way it is typed), in the unit ``to``, exactly; None
    when ``unit`` names no unit or one of another kind."""
    given = unit_of(unit)
    if not given or kind_of(given) != kind_of(to):
        return None
    return Decimal(quantity).scaleb(UNITS[given][1] - UNITS[to][1])


def in_stock_unit(quantity, unit, stock_unit, identifier):
    """``quantity`` in ``unit`` converted to the lot's ``stock_unit``, refused when it cannot be
    converted or needs more than ``PLACES`` decimals there."""
    value = convert(quantity, unit, stock_unit)
    if value is None:
        raise ValidationError(
            f"Lot {identifier} is counted in {stock_unit}: give the quantity in "
            f"{either(units_like(stock_unit))}."
        )
    if value.normalize().as_tuple().exponent < -PLACES:
        raise ValidationError(
            f"Lot {identifier} is counted in {stock_unit}: {plain(quantity)} {unit} is too small "
            "a quantity to count in it."
        )
    return value


def portion_units(counted):
    """The stock units a portion of sample is given in: those of the kind ``counted`` is (the
    unit what it is taken from is counted in), or every one when it is not counted ("")."""
    return [
        (unit, label)
        for unit, label in STOCK_UNITS
        if not counted or kind_of(unit) == kind_of(counted)
    ]


def portion_refusal(identifier, counted, left, quantity, unit):
    """{field: message} when ``quantity`` in ``unit`` cannot be taken from what ``identifier``
    names, counted in ``counted`` with ``left`` of it (None: not counted, nothing deducted);
    else {}. Shared by the portions of lot samples, aliquots, pulls and reassessment samples."""
    allowed = portion_units(counted)
    if unit not in dict(allowed):
        return {
            "quantity_unit": f"{identifier} is counted in {counted}: give the quantity in "
            f"{either([u for u, _ in allowed])}."
        }
    if left is not None and convert(quantity, unit, counted) > left:
        return {"quantity": f"Only {quantity_text(left, counted)} is left of {identifier}."}
    return {}


def quantity_text(value, unit):
    """A quantity with its unit, without padded decimals: "12.5 mL", "1 unit", "3 units"."""
    if value is None:
        return ""
    text = plain(value)
    if unit == "units":
        return f"{text} unit" if Decimal(value) == 1 else f"{text} units"
    return f"{text} {unit}"


def item_refusal(item, kind, unit=""):
    """Why a lot of ``kind`` counted in ``unit`` (empty while not counted) cannot name the stock
    item ``item``, or "" when it can: the lot is of the item's kind and counted in a unit of the
    same kind as the item's (mass, volume or units)."""
    if item is None:
        return ""
    if item.kind != kind:
        return (
            f"Stock item {item.code} is a {item.get_kind_display().lower()}: choose a stock item "
            "of the lot's own kind."
        )
    if unit and kind_of(unit) != kind_of(item.unit):
        return (
            f"Stock item {item.code} is added up in {item.unit}: count the lot's stock in "
            f"{either(units_like(item.unit))}."
        )
    return ""
