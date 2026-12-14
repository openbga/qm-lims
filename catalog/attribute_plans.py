"""Lot-size plans authored with a specification. No executable plan until a lot is bound."""

import re

from django.core.exceptions import ValidationError

from core import stage_tests

SCHEMA = "oq.attribute-scheme/1"
BY_LOT = "attribute_by_lot"
SEVERITIES = ("normal", "tightened", "reduced")
MAX_LOT = 9_999_999_999  # Whole items within LotReceipt.quantity.
MAX_BANDS = 100
FORMAT = (
    "Enter one row per severity with the smallest and largest lot size, severity, sample "
    "size, accept and reject numbers. For two samples add the second size and both final numbers."
)


def is_scheme(data):
    return isinstance(data, dict) and data.get("schema") == SCHEMA


def build(procedure, level, counts, text):
    """Read a plain table. Every threshold, including the last rejection, must be explicit."""
    rows = {}
    for number, row in enumerate(text.splitlines(), 1):
        if not row.strip():
            continue
        values = row.split()
        if len(values) not in (6, 9) or any(
            not re.fullmatch(r"[0-9]{1,10}", v) for i, v in enumerate(values) if i != 2
        ):
            raise ValidationError(f"Row {number}. {FORMAT}")
        low, high, severity = int(values[0]), int(values[1]), values[2].lower()
        if severity not in SEVERITIES:
            raise ValidationError(f"Row {number}. Use normal, tightened or reduced.")
        band = rows.setdefault((low, high), {"minimum": low, "maximum": high})
        if severity in band:
            raise ValidationError(f"Row {number} repeats {severity} for {low} to {high} items.")
        band[severity] = [int(value) for value in values[3:]]
    data = {
        "schema": SCHEMA,
        "procedure": procedure,
        "level": level,
        "counts": counts,
        "bands": [rows[key] for key in sorted(rows)],
    }
    validate(data)
    return data


def _plan(counts, band, severity):
    """Build the exact same table as a fixed specification line. Never infer a final gap."""
    numbers = band[severity]
    label = f"{severity.capitalize()} inspection, {band['minimum']} to {band['maximum']} items"
    if (
        not isinstance(numbers, list)
        or len(numbers) not in (3, 6)
        or any(type(v) is not int for v in numbers)
    ):
        raise ValidationError(f"{label}. {FORMAT}")
    last, accept, reject = numbers[-3:]
    first = numbers[:3] if len(numbers) == 6 else None
    if reject != accept + 1:
        raise ValidationError(
            f"{label}. The final reject number must equal the final accept number plus one."
        )
    try:
        table = stage_tests.attribute_plan(counts, last, accept, first)
    except stage_tests.StageTableError as exc:
        raise ValidationError(f"{label}. {exc}") from exc
    if last + (first[0] if first else 0) > band["minimum"]:
        raise ValidationError(f"{label}. The samples exceed the smallest lot in the band.")
    return table


def validate(data):
    """Check all rows on entry, approval and use. Leave populations outside coverage held."""
    if not is_scheme(data) or set(data) != {"schema", "procedure", "level", "counts", "bands"}:
        raise ValidationError("The inspection scheme is incomplete or unsupported.")
    for field, limit in [("procedure", 160), ("level", 80)]:
        value = data[field]
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValidationError(f"State the inspection {field} in at most {limit} characters.")
    if not isinstance(data["counts"], str) or data["counts"] not in stage_tests.COUNTED:
        raise ValidationError("Choose what the plan counts.")
    bands = data["bands"]
    if not isinstance(bands, list) or not 1 <= len(bands) <= MAX_BANDS:
        raise ValidationError(f"State 1 to {MAX_BANDS} lot-size bands.")
    previous = None
    for band in bands:
        if not isinstance(band, dict) or set(band) != {"minimum", "maximum", *SEVERITIES}:
            raise ValidationError("Every band needs normal, tightened and reduced inspection.")
        low, high = band["minimum"], band["maximum"]
        if type(low) is not int or type(high) is not int or not 1 <= low <= high <= MAX_LOT:
            raise ValidationError("State positive whole lot sizes in order, up to ten digits.")
        if previous is not None and low != previous + 1:
            raise ValidationError(f"The next band must begin at {previous + 1} items.")
        for severity in SEVERITIES:
            _plan(data["counts"], band, severity)
        previous = high


def band_for(data, population):
    validate(data)
    if type(population) is not int or not 1 <= population <= MAX_LOT:
        raise ValidationError("The lot size must be a positive whole number of items.")
    for band in data["bands"]:
        if band["minimum"] <= population <= band["maximum"]:
            return band
    raise ValidationError(f"No approved inspection band covers {population} items.")


def select(line, population, severity):
    """Replace a scheme with one ordinary count plan before comparing any scopes."""
    scheme = line["stages"]
    band = band_for(scheme, population)
    if severity not in SEVERITIES:
        raise ValidationError("Choose normal, tightened or reduced inspection.")
    return {
        **line,
        "stages": _plan(scheme["counts"], band, severity),
        "upper_limit": str(band[severity][-2]),
    }


def summaries(data, band):
    """Every alternative in one band, as seen both on approval and on the decision."""
    return {
        severity: stage_tests.parse(_plan(data["counts"], band, severity)).summary()
        for severity in SEVERITIES
    }


def lines(data):
    validate(data)
    return [
        (f"{band['minimum']} to {band['maximum']} items · {severity}", text)
        for band in data["bands"]
        for severity, text in summaries(data, band).items()
    ]
