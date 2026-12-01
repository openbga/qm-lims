"""Microbial counts on agar plates: the approved plate count of a method version, and the count
calculated from the colonies of each plate.

Shared by the catalog, which checks a plate count before a method version is approved, and by
testing, which records the plates of each replicate, checks the incubation against the plate
count frozen on the test and calculates the replicate from the colonies counted.

A plate count (``oq.plate-count/1``, frozen as the method's ``plate_count``) names the medium,
the fewest plates poured or spread at each dilution, the colony count from which a plate is too
crowded to be counted, and the incubation: a temperature range in °C and the earliest and latest
hour after the plates go in at which they are read.

The count follows the harmonised pharmacopoeial plate-count rule (Ph. Eur. 2.6.12, USP <61>,
JP 4.05): of the dilutions whose plates can all be counted, the one showing the most colonies is
used, and the arithmetic mean of its plates is multiplied by its dilution factor and divided by
the volume plated, giving colony-forming units per gram or millilitre of product. The result is
rounded half up to a whole number. Choices of this product, not of the sources: a dilution is used
only when every one of its plates shows fewer colonies than the limit; when no plate of any
dilution shows a colony, the result is reported as less than what one colony on a plate of the
dilution holding the most product (the smallest factor per volume plated) would give, rounded up;
no result is calculated when no dilution can be counted, or when the plates that can be counted
show no colony while others are too crowded to count. A count below what a more crowded dilution
shows at least (``lower_bound``) is kept, as the rule selects it, and said beside the count.
"""

import math
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction

SCHEMA = "oq.plate-count/1"
KEYS = {
    "schema",
    "medium",
    "plates",
    "count_limit",
    "temperature_low",
    "temperature_high",
    "min_hours",
    "max_hours",
}
MAX_MEDIUM = 120
MAX_PLATES = 10  # plates at one dilution
MAX_DILUTIONS = 6
MAX_COUNT_LIMIT = 1000
MAX_HOURS = 720  # 30 days
MAX_COUNT = 100_000  # colonies on one plate
TEMPERATURE_RANGE = (Decimal(-20), Decimal(100))
MAX_FACTOR = Decimal(10) ** 12
MAX_VOLUME = Decimal(1000)
TOO_MANY = "TNTC"  # a plate too numerous to count
DIGITS = re.compile(r"[0-9]{1,6}")  # ASCII digits only: "²" or "٣" is not a count
UNITS = ("CFU/g", "CFU/mL")


class PlateCountError(ValueError):
    """The plate count is not valid, or the plates cannot be counted with it."""


def number(value, label, *, places=8):
    """An exact decimal from text or a Decimal: finite, at most ``places`` decimal places."""
    if isinstance(value, Decimal):
        text = format(value, "f")
    elif isinstance(value, str):
        text = value.strip()
    else:
        raise PlateCountError(f"{label} must be a number.")
    try:
        parsed = Decimal(text)
    except (InvalidOperation, ValueError) as exc:
        raise PlateCountError(f"{label} must be a number.") from exc
    if not parsed.is_finite() or "e" in text.lower():
        raise PlateCountError(f"{label} must be a plain number.")
    if -parsed.as_tuple().exponent > places:
        raise PlateCountError(f"{label} has more than {places} decimal places.")
    return parsed


def _integer(data, key, label, low, high):
    value = data.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise PlateCountError(f"{label} must be a whole number from {low} to {high}.")
    return value


def plain(value):
    """A decimal as written without exponent or trailing zeros: 30, 32.5, 0.1."""
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


@dataclass(frozen=True)
class PlateCount:
    """An approved plate count. Temperatures are inclusive; the hours count from the moment the
    plates are recorded as going into the incubator."""

    medium: str
    plates: int
    count_limit: int
    temperature_low: Decimal
    temperature_high: Decimal
    min_hours: int
    max_hours: int

    @property
    def temperature_text(self):
        return f"{plain(self.temperature_low)} to {plain(self.temperature_high)} °C"

    @property
    def hours_text(self):
        return f"{self.min_hours} to {self.max_hours} hours"

    def check_temperature(self, value, when):
        """Refuse an incubator temperature outside the approved range."""
        if not self.temperature_low <= value <= self.temperature_high:
            raise PlateCountError(
                f"The incubator read {plain(value)} °C {when}; the method incubates at "
                f"{self.temperature_text}."
            )

    def as_data(self):
        return {
            "schema": SCHEMA,
            "medium": self.medium,
            "plates": self.plates,
            "count_limit": self.count_limit,
            "temperature_low": plain(self.temperature_low),
            "temperature_high": plain(self.temperature_high),
            "min_hours": self.min_hours,
            "max_hours": self.max_hours,
        }


def parse(data):
    """The PlateCount of a frozen or proposed plate count; PlateCountError if it is not one."""
    if not isinstance(data, dict) or set(data) != KEYS or data.get("schema") != SCHEMA:
        raise PlateCountError("The plate count is not a valid oq.plate-count/1 definition.")
    medium = data["medium"]
    if not isinstance(medium, str) or not medium.strip() or len(medium) > MAX_MEDIUM:
        raise PlateCountError(f"Name the medium in at most {MAX_MEDIUM} characters.")
    if medium != medium.strip():
        raise PlateCountError("The medium is written without surrounding spaces.")
    plates = _integer(data, "plates", "Plates at each dilution", 1, MAX_PLATES)
    limit = _integer(data, "count_limit", "Colony limit of a plate", 1, MAX_COUNT_LIMIT)
    low = number(data["temperature_low"], "Lowest temperature", places=1)
    high = number(data["temperature_high"], "Highest temperature", places=1)
    lowest, highest = TEMPERATURE_RANGE
    if not (lowest <= low <= high <= highest):
        raise PlateCountError(
            f"The temperature range runs from its lowest to its highest value, within "
            f"{plain(lowest)} to {plain(highest)} °C."
        )
    min_hours = _integer(data, "min_hours", "Earliest reading", 1, MAX_HOURS)
    max_hours = _integer(data, "max_hours", "Latest reading", 1, MAX_HOURS)
    if max_hours < min_hours:
        raise PlateCountError("The latest reading cannot come before the earliest.")
    return PlateCount(medium, plates, limit, low, high, min_hours, max_hours)


def problems(data):
    """What to fix before a plate count can be approved; empty when absent or valid."""
    if data is None:
        return []
    try:
        parse(data)
    except PlateCountError as exc:
        return [str(exc)]
    return []


# Plates and the count -------------------------------------------------------------------------


@dataclass(frozen=True)
class Dilution:
    """One dilution of the product as plated: its factor (10 for a 1 in 10 dilution, 1 for the
    product itself), the volume of it on each plate in mL and, once read, each plate's colonies
    (``None`` for a plate too numerous to count)."""

    factor: Decimal
    volume: Decimal
    plates: int
    counts: tuple = ()

    @property
    def countable(self):
        return bool(self.counts) and all(c is not None for c in self.counts)

    @property
    def mean(self):
        return Fraction(sum(self.counts), len(self.counts))

    def as_data(self):
        data = {"factor": plain(self.factor), "volume": plain(self.volume), "plates": self.plates}
        if self.counts:
            data["counts"] = [TOO_MANY if c is None else c for c in self.counts]
        return data

    @property
    def label(self):
        return f"1 in {plain(self.factor)}" if self.factor != 1 else "undiluted"


def plated(procedure, rows):
    """Dilutions as plated, from ``[{"factor", "volume", "plates"}]``: checked against the plate
    count and sorted from the least to the most diluted. PlateCountError if not valid."""
    if not isinstance(rows, list | tuple) or not 1 <= len(rows) <= MAX_DILUTIONS:
        raise PlateCountError(f"Plate 1 to {MAX_DILUTIONS} dilutions.")
    dilutions = []
    for row in rows:
        if not isinstance(row, dict):
            raise PlateCountError("A dilution is not valid.")
        factor = number(row.get("factor"), "Dilution factor", places=6)
        if not 1 <= factor <= MAX_FACTOR:
            raise PlateCountError(
                "A dilution factor is 1 (the product itself) or more, such as 10 for 1 in 10."
            )
        volume = number(row.get("volume"), "Volume on each plate", places=4)
        if not 0 < volume <= MAX_VOLUME:
            raise PlateCountError(
                f"The volume on each plate is more than 0 and at most {MAX_VOLUME} mL."
            )
        plates = row.get("plates")
        if not isinstance(plates, int) or isinstance(plates, bool):
            raise PlateCountError("Give the number of plates of each dilution.")
        if not procedure.plates <= plates <= MAX_PLATES:
            raise PlateCountError(
                f"The method plates at least {procedure.plates} plate"
                f"{'s' if procedure.plates != 1 else ''} at each dilution "
                f"(at most {MAX_PLATES})."
            )
        dilutions.append(Dilution(factor, volume, plates))
    factors = [d.factor for d in dilutions]
    if len(set(factors)) != len(factors):
        raise PlateCountError("Each dilution is plated once; two have the same factor.")
    return sorted(dilutions, key=lambda d: d.factor)


def _colonies(value, label):
    if value is None or (isinstance(value, str) and value.strip().upper() == TOO_MANY):
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        count = value
    elif isinstance(value, str) and DIGITS.fullmatch(value.strip()):
        count = int(value.strip())
    else:
        raise PlateCountError(
            f"{label}: enter the colonies counted as a whole number, or {TOO_MANY} when the "
            "plate is too crowded to count."
        )
    if not 0 <= count <= MAX_COUNT:
        raise PlateCountError(f"{label}: at most {MAX_COUNT} colonies.")
    return count


def read(dilutions, counts):
    """The dilutions with each plate's colonies: ``counts`` lists, for each dilution in order,
    one entry per plate (a whole number, or TNTC / None when too crowded to count)."""
    if not isinstance(counts, list | tuple) or len(counts) != len(dilutions):
        raise PlateCountError("Count the plates of every dilution.")
    read_ = []
    for dilution, plate_counts in zip(dilutions, counts, strict=True):
        if not isinstance(plate_counts, list | tuple) or len(plate_counts) != dilution.plates:
            raise PlateCountError(
                f"Dilution {dilution.label}: count each of its {dilution.plates} plates."
            )
        values = tuple(
            _colonies(value, f"Dilution {dilution.label}, plate {n}")
            for n, value in enumerate(plate_counts, start=1)
        )
        read_.append(Dilution(dilution.factor, dilution.volume, dilution.plates, counts=values))
    return read_


@dataclass(frozen=True)
class Count:
    """A calculated count: the value (whole, CFU per g or mL), whether it is reported as less
    than the value, the dilution used and the exact mean of its plates."""

    value: Decimal
    less_than: bool
    dilution: Dilution
    mean: Fraction

    @property
    def text(self):
        return f"{'<' if self.less_than else ''}{self.value}"

    @property
    def mean_text(self):
        """The mean of the plates, exact or to four decimal places."""
        quotient = Decimal(self.mean.numerator) / Decimal(self.mean.denominator)
        shown = quotient.quantize(Decimal("0.0001"))
        if Fraction(shown) == self.mean:
            return plain(shown)
        return f"{shown}…"

    def explanation(self, unit):
        d = self.dilution
        if self.less_than:
            return (
                f"No colony on any plate. Less than one colony on a plate of the {d.label} "
                f"dilution: 1 × {plain(d.factor)} ÷ {plain(d.volume)} mL, rounded up: "
                f"{self.text} {unit}."
            )
        return (
            f"Dilution {d.label} used: mean of {len(d.counts)} plates {self.mean_text} × "
            f"{plain(d.factor)} ÷ {plain(d.volume)} mL = {self.text} {unit}, rounded half up "
            "to a whole number."
        )

    def record(self):
        """What the calculation used, as frozen on the replicate."""
        return {
            "dilution": plain(self.dilution.factor),
            "volume": plain(self.dilution.volume),
            "mean": f"{self.mean.numerator}/{self.mean.denominator}",
            "less_than": self.less_than,
        }


class NotCountable(PlateCountError):
    """No dilution gives a count: the plates stay on record and no result is calculated."""


def _half_up(value):
    """A non-negative Fraction rounded half up to a whole number."""
    whole, rest = divmod(value.numerator, value.denominator)
    return whole + (1 if 2 * rest >= value.denominator else 0)


def calculate(procedure, dilutions):
    """The Count of read dilutions (from ``read``), or NotCountable with the reason.

    A dilution can be counted when each of its plates shows fewer colonies than the limit. Of
    those, the one whose plates show the most colonies is used (the least diluted when two show
    the same); its mean is multiplied by its factor and divided by its volume."""
    if not dilutions or any(not d.counts for d in dilutions):
        raise PlateCountError("Count the plates of every dilution.")
    limit = procedure.count_limit
    countable = [d for d in dilutions if d.countable and all(c < limit for c in d.counts)]
    if not countable:
        raise NotCountable(
            f"No dilution can be counted: each has a plate with {limit} colonies or more, or "
            "too numerous to count."
        )
    best = max(countable, key=lambda d: (d.mean, -d.factor))
    if best.mean == 0:
        if len(countable) != len(dilutions):
            raise NotCountable(
                "The plates that can be counted show no colony while plates of another "
                "dilution are too crowded to count; the count cannot be calculated."
            )
        # Less than one colony on a plate of the dilution that holds the most product (the
        # smallest factor per volume plated), rounded up so that the bound stays true.
        least = min(dilutions, key=lambda d: (Fraction(d.factor) / Fraction(d.volume), d.factor))
        bound = Fraction(least.factor) / Fraction(least.volume)
        return Count(Decimal(math.ceil(bound)), True, least, Fraction(0))
    value = best.mean * Fraction(best.factor) / Fraction(best.volume)
    return Count(Decimal(_half_up(value)), False, best, best.mean)


def from_data(rows):
    """Dilutions as stored (``Dilution.as_data``), with their counts when read."""
    dilutions = []
    for row in rows:
        counts = tuple(None if c == TOO_MANY else c for c in row.get("counts", ()))
        dilutions.append(
            Dilution(Decimal(row["factor"]), Decimal(row["volume"]), row["plates"], counts)
        )
    return dilutions


def lower_bound(procedure, dilutions):
    """What plates that could not be counted show at least, in CFU per g or mL, as an exact
    Fraction (round it down to show it), or None: for each dilution with no plate below the
    limit, its least crowded plate (a plate too numerous to count read as the limit) times its
    factor divided by its volume; the highest of these. Plates that cannot be counted still show
    a failure when this exceeds a limit."""
    limit = procedure.count_limit
    bounds = []
    for d in dilutions:
        if not d.counts:
            continue
        seen = [limit if c is None else c for c in d.counts]
        if all(c >= limit for c in seen):
            bounds.append(Fraction(min(seen)) * Fraction(d.factor) / Fraction(d.volume))
    if not bounds:
        return None
    return max(bounds)
