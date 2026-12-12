"""Microbial counts on agar plates: the approved plate count of a method version, and the count
calculated from the colonies of each plate.

Shared by the catalog, which checks a plate count before a method version is approved, and by
testing, which records the plates of each replicate, checks the incubation against the plate
count frozen on the test and calculates the replicate from the colonies counted.

A plate count, frozen as the method's ``plate_count``, names the medium, the fewest plates poured
or spread at each dilution, how the count is calculated and the incubation: a temperature range in
°C and the earliest and latest hour after the plates go in at which they are read. There are two
calculations.

The harmonised rule (``oq.plate-count/1``, with the colony count from which a plate is too crowded
to be counted) follows the pharmacopoeial plate-count rule (Ph. Eur. 2.6.12, USP <61>, JP 4.05):
of the dilutions whose plates can all be counted, the one showing the most colonies is used, and
the arithmetic mean of its plates is multiplied by its dilution factor and divided by the volume
plated, giving colony-forming units per gram or millilitre of product. The result is rounded half
up to a whole number. Choices of this product, not of the sources: a dilution is used only when
every one of its plates shows fewer colonies than the limit; when no plate of any dilution shows a
colony, the result is reported as less than what one colony on a plate of the dilution holding the
most product (the smallest factor per volume plated) would give, rounded up; no result is
calculated when no dilution can be counted, or when the plates that can be counted show no colony
while others are too crowded to count. A count below what a more crowded dilution shows at least
(``lower_bound``) is kept, as the rule selects it, and said beside the count.

The weighted mean of food methods (``oq.plate-count/2``, rule ``weighted``, with a counting range
of colonies on a plate, both ends included) follows the aerobic plate count of the FDA
Bacteriological Analytical Manual, chapter 3 (January 2026): the colonies of every plate in the
counting range, of any dilution, are added and divided by the product those plates received (the
volume on each plate divided by its factor), which weights each plate by the product it holds;
the result is rounded to two significant figures by the third digit (6 to 9 up, 1 to 4 down, 5 up
when the second digit is odd and down when it is even). Choices of this product: plates outside
the range are kept on record and not used while any plate is in it; when none is, the plates below
the range give the count, marked as estimated; when every plate shows no colony the result is less
than one colony on a plate of the dilution holding the most product, as above; no result is
calculated when no plate is in the range and any plate is above it or too crowded to count (the
manual estimates those through maximum likelihood software). A count is whole: below 100 the
rounding stops at units, and plates that show colonies give at least 1.

The most probable number (``oq.plate-count/2``, rule ``mpn``) counts tubes instead of plates: the
tubes inoculated at each dilution are incubated and each is read as positive or negative, and the
count is the most probable number of the outcome (``core.mpn``), per g or mL, to two significant
figures. With no positive tube it is reported as less than the lowest MPN of an outcome with one
positive tube; with every tube positive no result is calculated, and the highest MPN of an outcome
with one negative tube is what the tubes show at least. The record keeps approximate 95 %
confidence limits and the rarity index of the outcome.
"""

import itertools
import math
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction

from core import mpn

SCHEMA = "oq.plate-count/1"  # the harmonised rule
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
SCHEMA_V2 = "oq.plate-count/2"  # a named rule with a counting range
KEYS_V2 = (KEYS - {"count_limit"}) | {"rule", "count_low", "count_high"}
KEYS_MPN = (KEYS - {"count_limit"}) | {"rule"}
HARMONISED = "harmonised"
WEIGHTED = "weighted"
MPN = "mpn"
RULES = {
    HARMONISED: "Harmonised pharmacopoeial rule",
    WEIGHTED: "Weighted mean of the plates in a counting range",
    MPN: "Most probable number from tubes at serial dilutions",
}
ESTIMATED = "est. "  # written before a count estimated from plates outside the counting range
MAX_MEDIUM = 120
MAX_PLATES = 10  # plates at one dilution
MAX_DILUTIONS = 6
MAX_COUNT_LIMIT = 1000
MAX_HOURS = 720  # 30 days
MAX_COUNT = 100_000  # colonies on one plate
TEMPERATURE_RANGE = (Decimal(-20), Decimal(100))
MAX_FACTOR = Decimal(10) ** 12
MAX_VOLUME = Decimal(1000)
MAX_TUBE_GAP = 1000  # product per tube, from one dilution of a most probable number to the next
TOO_MANY = "TNTC"  # a plate too numerous to count
DIGITS = re.compile(r"[0-9]{1,6}")  # ASCII digits only: "²" or "٣" is not a count
UNITS = ("CFU/g", "CFU/mL")
MPN_UNITS = ("MPN/g", "MPN/mL")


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
    plates (or tubes) are recorded as going into the incubator. ``count_limit`` is the colony
    count from which a plate is too crowded to be counted under either rule on plates: under the
    weighted mean it is one more than the top of the counting range (``count_low`` to
    ``count_high``). The most probable number counts tubes: ``plates`` is then the fewest tubes
    inoculated at each dilution and ``count_limit`` is None."""

    medium: str
    plates: int
    count_limit: int | None
    temperature_low: Decimal
    temperature_high: Decimal
    min_hours: int
    max_hours: int
    rule: str = HARMONISED
    count_low: int | None = None

    @property
    def weighted(self):
        return self.rule == WEIGHTED

    @property
    def mpn(self):
        return self.rule == MPN

    @property
    def vessels(self):
        """What the method incubates and reads: "plates", or "tubes" for a most probable
        number."""
        return "tubes" if self.mpn else "plates"

    @property
    def units(self):
        """The units a test of this method reports its count in."""
        return MPN_UNITS if self.mpn else UNITS

    @property
    def count_high(self):
        """The most colonies of a plate in the counting range of the weighted mean, or None."""
        return self.count_limit - 1 if self.weighted else None

    @property
    def rule_text(self):
        return RULES[self.rule]

    @property
    def range_text(self):
        """ "15 to 300 colonies" under the weighted mean; "" under the harmonised rule."""
        return f"{self.count_low} to {self.count_high} colonies" if self.weighted else ""

    @property
    def counted_text(self):
        """Which plates count, as a clause: "a plate is counted with fewer than 250 colonies"."""
        if self.mpn:
            return "each tube is read as positive or negative"
        if self.weighted:
            return f"plates with {self.range_text} are counted"
        return f"a plate is counted with fewer than {self.count_limit} colonies"

    @property
    def method_text(self):
        """How the count is calculated, in one sentence."""
        if self.mpn:
            return (
                "The most probable number: the concentration that makes the positive tubes seen "
                "at each dilution most likely, rounded to two significant figures. With no "
                "positive tube, less than the MPN of one positive tube; with every tube positive, "
                "no count is calculated."
            )
        if self.weighted:
            return (
                f"The colonies of every plate with {self.range_text}, of any dilution, divided "
                "by the product those plates received (the volume on each plate divided by its "
                "factor); rounded to two significant figures by the third digit, 5 rounding to "
                "an even second digit. Without a plate in that range, the plates below it give "
                "an estimated count, unless other plates are too crowded to count."
            )
        return (
            f"The dilution whose plates all show fewer than {self.count_limit} colonies and the "
            "most colonies is used: the mean of its plates × its factor ÷ its volume, rounded "
            "half up to a whole number."
        )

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
        """The plate count as frozen: the harmonised rule keeps ``oq.plate-count/1`` exactly, so
        what earlier versions froze reads back unchanged."""
        data = {
            "schema": SCHEMA,
            "medium": self.medium,
            "plates": self.plates,
            "count_limit": self.count_limit,
            "temperature_low": plain(self.temperature_low),
            "temperature_high": plain(self.temperature_high),
            "min_hours": self.min_hours,
            "max_hours": self.max_hours,
        }
        if self.mpn:
            del data["count_limit"]
            data.update(schema=SCHEMA_V2, rule=self.rule)
        elif self.weighted:
            del data["count_limit"]
            data.update(
                schema=SCHEMA_V2,
                rule=self.rule,
                count_low=self.count_low,
                count_high=self.count_high,
            )
        return data


def _rule(data):
    """(rule, count_low, count_limit) of a version 1 or 2 plate count."""
    if isinstance(data, dict) and data.get("schema") == SCHEMA_V2 and set(data) == KEYS_MPN:
        if data["rule"] != MPN:
            raise PlateCountError("Choose how the count is calculated.")
        return MPN, None, None
    if isinstance(data, dict) and data.get("schema") == SCHEMA and set(data) == KEYS:
        limit = _integer(data, "count_limit", "Colony limit of a plate", 1, MAX_COUNT_LIMIT)
        return HARMONISED, None, limit
    if isinstance(data, dict) and data.get("schema") == SCHEMA_V2 and set(data) == KEYS_V2:
        if data["rule"] != WEIGHTED:
            raise PlateCountError("Choose how the count is calculated.")
        low = _integer(data, "count_low", "Fewest colonies of the counting range", 1, 999)
        high = _integer(
            data, "count_high", "Most colonies of the counting range", 2, MAX_COUNT_LIMIT
        )
        if high <= low:
            raise PlateCountError(
                "The counting range runs from its fewest to its most colonies, the most being "
                "higher."
            )
        return WEIGHTED, low, high + 1
    raise PlateCountError("The plate count is not a valid oq.plate-count/1 or /2 definition.")


def parse(data):
    """The PlateCount of a frozen or proposed plate count; PlateCountError if it is not one."""
    rule, count_low, limit = _rule(data)
    medium = data["medium"]
    if not isinstance(medium, str) or not medium.strip() or len(medium) > MAX_MEDIUM:
        raise PlateCountError(f"Name the medium in at most {MAX_MEDIUM} characters.")
    if medium != medium.strip():
        raise PlateCountError("The medium is written without surrounding spaces.")
    label = "Tubes at each dilution" if rule == MPN else "Plates at each dilution"
    plates = _integer(data, "plates", label, 1, MAX_PLATES)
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
    return PlateCount(medium, plates, limit, low, high, min_hours, max_hours, rule, count_low)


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
    (``None`` for a plate too numerous to count). For a most probable number (``tubes``) it is
    the dilution as inoculated into tubes: ``plates`` is the number of tubes, the volume is in
    each tube and, once read, ``counts`` holds one entry, the number of positive tubes."""

    factor: Decimal
    volume: Decimal
    plates: int
    counts: tuple = ()
    tubes: bool = False

    @property
    def amount(self):
        """The product on each plate or in each tube, in g or mL: volume ÷ factor, exact."""
        return Fraction(self.volume) / Fraction(self.factor)

    @property
    def positive(self):
        """Positive tubes once read, or None."""
        return self.counts[0] if self.tubes and self.counts else None

    @property
    def countable(self):
        return bool(self.counts) and all(c is not None for c in self.counts)

    @property
    def mean(self):
        return Fraction(sum(self.counts), len(self.counts))

    def as_data(self):
        if self.tubes:
            data = {
                "factor": plain(self.factor),
                "volume": plain(self.volume),
                "tubes": self.plates,
            }
            if self.counts:
                data["positive"] = self.counts[0]
            return data
        data = {"factor": plain(self.factor), "volume": plain(self.volume), "plates": self.plates}
        if self.counts:
            data["counts"] = [TOO_MANY if c is None else c for c in self.counts]
        return data

    @property
    def label(self):
        return f"1 in {plain(self.factor)}" if self.factor != 1 else "undiluted"


def plated(procedure, rows):
    """Dilutions as plated, from ``[{"factor", "volume", "plates"}]`` (``"tubes"`` in place of
    ``"plates"`` for a most probable number): checked against the plate count and sorted from the
    least to the most diluted. PlateCountError if not valid."""
    tubes = procedure.mpn
    key, vessel = ("tubes", "tube") if tubes else ("plates", "plate")
    if not isinstance(rows, list | tuple) or not 1 <= len(rows) <= MAX_DILUTIONS:
        verb = "Inoculate" if tubes else "Plate"
        raise PlateCountError(f"{verb} 1 to {MAX_DILUTIONS} dilutions.")
    dilutions = []
    for row in rows:
        if not isinstance(row, dict):
            raise PlateCountError("A dilution is not valid.")
        factor = number(row.get("factor"), "Dilution factor", places=6)
        if not 1 <= factor <= MAX_FACTOR:
            raise PlateCountError(
                "A dilution factor is 1 (the product itself) or more, such as 10 for 1 in 10."
            )
        where = "in each tube" if tubes else "on each plate"
        volume = number(row.get("volume"), f"Volume {where}", places=4)
        if not 0 < volume <= MAX_VOLUME:
            raise PlateCountError(f"The volume {where} is more than 0 and at most {MAX_VOLUME} mL.")
        plates = row.get(key)
        if not isinstance(plates, int) or isinstance(plates, bool):
            raise PlateCountError(f"Give the number of {key} of each dilution.")
        if not procedure.plates <= plates <= MAX_PLATES:
            verb = "inoculates" if tubes else "plates"
            raise PlateCountError(
                f"The method {verb} at least {procedure.plates} {vessel}"
                f"{'s' if procedure.plates != 1 else ''} at each dilution "
                f"(at most {MAX_PLATES})."
            )
        dilutions.append(Dilution(factor, volume, plates, tubes=tubes))
    factors = [d.factor for d in dilutions]
    if len(set(factors)) != len(factors):
        verb = "inoculated" if tubes else "plated"
        raise PlateCountError(f"Each dilution is {verb} once; two have the same factor.")
    if tubes and sum(d.plates for d in dilutions) < 2:
        raise PlateCountError("Inoculate at least two tubes in all: one tube gives no MPN.")
    if tubes:
        amounts = sorted(d.amount for d in dilutions)
        if any(more > less * MAX_TUBE_GAP for less, more in itertools.pairwise(amounts)):
            raise PlateCountError(
                f"The product in the tubes of one dilution is at most {MAX_TUBE_GAP} times that "
                "of the next: a wider gap leaves the most probable number between them undecided."
            )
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


def _positive(value, dilution):
    label = f"Dilution {dilution.label}"
    if isinstance(value, int) and not isinstance(value, bool):
        positive = value
    elif isinstance(value, str) and DIGITS.fullmatch(value.strip()):
        positive = int(value.strip())
    else:
        raise PlateCountError(f"{label}: enter the number of positive tubes.")
    if not 0 <= positive <= dilution.plates:
        raise PlateCountError(f"{label}: 0 to {dilution.plates} tubes are positive.")
    return positive


def read(dilutions, counts):
    """The dilutions with each plate's colonies: ``counts`` lists, for each dilution in order,
    one entry per plate (a whole number, or TNTC / None when too crowded to count). Dilutions
    inoculated into tubes take, for each dilution, the number of positive tubes instead."""
    if not isinstance(counts, list | tuple) or len(counts) != len(dilutions):
        if dilutions and dilutions[0].tubes:
            raise PlateCountError("Read the tubes of every dilution.")
        raise PlateCountError("Count the plates of every dilution.")
    if dilutions and all(d.tubes for d in dilutions):
        return [
            Dilution(d.factor, d.volume, d.plates, counts=(_positive(value, d),), tubes=True)
            for d, value in zip(dilutions, counts, strict=True)
        ]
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


def two_figures(value):
    """A non-negative Fraction rounded to two significant figures by its third digit, as the
    Bacteriological Analytical Manual rounds an aerobic plate count: 6 to 9 raise the second
    digit, 0 to 4 leave it, and 5 raises it when it is odd and leaves it when it is even; the
    digits after the third are not looked at. A count stays whole: below 100 the second figure is
    the units (or the only figure below 10) and the third is the first decimal."""
    whole = value.numerator // value.denominator
    step = 10 ** max(len(str(whole)) - 2, 0)
    kept = whole // step
    if step > 1:
        third = (whole // (step // 10)) % 10
    else:
        third = (value.numerator * 10 // value.denominator) % 10
    if third >= 6 or (third == 5 and kept % 2 == 1):
        kept += 1
    return kept * step


def _decimal_text(value):
    """A Fraction as a decimal: exact when it ends, else six significant figures (at least one
    decimal place) and "…"."""
    quotient = Decimal(value.numerator) / Decimal(value.denominator)
    if Fraction(quotient) == value:
        return plain(quotient)
    shown = quotient.quantize(Decimal(1).scaleb(min(quotient.adjusted() - 5, -1)))
    return f"{plain(shown)}…"


@dataclass(frozen=True)
class WeightedCount:
    """A count by the weighted mean of food methods: the value (whole, CFU per g or mL), whether
    it is reported as less than the value or estimated from plates below the counting range, the
    plates used with their colonies by dilution, the colonies added and the product those plates
    received (g or mL), and the counting range."""

    value: Decimal
    less_than: bool
    estimated: bool
    used: tuple  # ((Dilution, (colonies of each plate used, ...)), ...)
    colonies: int
    product: Fraction
    low: int
    high: int

    @property
    def text(self):
        return f"{'<' if self.less_than else ''}{ESTIMATED if self.estimated else ''}{self.value}"

    @property
    def exact(self):
        return Fraction(self.colonies) / self.product

    def explanation(self, unit):
        if self.less_than:
            d = self.used[0][0]
            return (
                f"No colony on any plate. Less than one colony on a plate of the {d.label} "
                f"dilution: 1 × {plain(d.factor)} ÷ {plain(d.volume)} mL, rounded up: "
                f"{self.text} {unit}."
            )
        per = unit.partition("/")[2] or "g"
        plates = "; ".join(
            f"{d.label}: {', '.join(str(c) for c in counts)}" for d, counts in self.used
        )
        lead = (
            f"No plate shows {self.low} to {self.high} colonies, so the count is estimated from "
            f"the plates below that range ({plates})"
            if self.estimated
            else f"Plates with {self.low} to {self.high} colonies used ({plates})"
        )
        return (
            f"{lead}. {self.colonies} colon{'y' if self.colonies == 1 else 'ies'} ÷ "
            f"{_decimal_text(self.product)} {per} of product on those plates = "
            f"{_decimal_text(self.exact)} {unit}, rounded to two significant figures: "
            f"{self.text} {unit}."
        )

    def record(self):
        """What the calculation used, as frozen on the replicate."""
        return {
            "rule": WEIGHTED,
            "plates": [
                {"dilution": plain(d.factor), "volume": plain(d.volume), "counts": list(counts)}
                for d, counts in self.used
            ],
            "colonies": self.colonies,
            "product": f"{self.product.numerator}/{self.product.denominator}",
            "estimated": self.estimated,
            "less_than": self.less_than,
        }


RARITY = {
    1: "an outcome expected often at this MPN",
    2: "an outcome expected only rarely at this MPN",
    3: "an outcome expected extremely rarely at this MPN: check the dilutions and the reading",
}


@dataclass(frozen=True)
class MpnCount:
    """A most probable number (``core.mpn``): the value per g or mL to two significant figures,
    whether it is reported as less than the value, the dilutions as read (tubes and positive
    tubes), and, when a tube is positive, the unrounded MPN, approximate 95 % confidence limits
    and the rarity index of the outcome with its category."""

    value: Decimal
    less_than: bool
    dilutions: tuple
    estimate: Decimal | None = None
    limits: tuple | None = None
    rarity: Decimal | None = None
    category: int | None = None

    @property
    def text(self):
        return f"{'<' if self.less_than else ''}{format(self.value, 'f')}"

    def explanation(self, unit):
        per = unit.partition("/")[2] or "g"
        tubes = "; ".join(
            f"{d.label} ({_decimal_text(d.amount)} {per} in each tube): {d.positive} of {d.plates}"
            for d in self.dilutions
        )
        if self.less_than:
            return (
                f"No tube is positive ({tubes}). Less than the most probable number of one "
                f"positive tube: {self.text} {unit}."
            )
        low, high = self.limits
        return (
            f"Positive tubes: {tubes}. The most probable number, the concentration that makes "
            f"this outcome most likely, is {mpn.figures(self.estimate)} {unit}, rounded to two "
            f"significant figures: {self.text} {unit}. Approximate 95 % confidence limits "
            f"{format(low, 'f')} to {format(high, 'f')} {unit}. Rarity index "
            f"{format(mpn.two_figures(self.rarity), 'f')}, category {self.category}: "
            f"{RARITY[self.category]}."
        )

    def record(self):
        """What the calculation used, as frozen on the replicate."""
        return {
            "rule": MPN,
            "tubes": [d.as_data() for d in self.dilutions],
            "mpn": None if self.estimate is None else mpn.figures(self.estimate),
            "limits": None if self.limits is None else [format(v, "f") for v in self.limits],
            "rarity": None if self.rarity is None else format(mpn.two_figures(self.rarity), "f"),
            "category": self.category,
            "less_than": self.less_than,
        }


def _levels(dilutions):
    return [mpn.Tubes(d.amount, d.plates, d.positive) for d in dilutions]


def _mpn(dilutions):
    levels = _levels(dilutions)
    try:
        if not any(level.positive for level in levels):
            return MpnCount(mpn.less_than(levels), True, tuple(dilutions))
        if all(level.positive == level.tubes for level in levels):
            raise NotCountable(
                "Every tube is positive, so the most probable number has no upper bound: the "
                f"tubes show more than {format(mpn.more_than(levels), 'f')} per g or mL, the "
                "MPN with one tube negative. Inoculate further dilutions."
            )
        estimate = mpn.estimate(levels)
        rarity = mpn.rarity(levels, estimate)
        return MpnCount(
            mpn.two_figures(estimate),
            False,
            tuple(dilutions),
            estimate,
            mpn.limits(levels, estimate),
            rarity,
            mpn.category(rarity),
        )
    except mpn.MpnError as exc:
        raise PlateCountError(str(exc)) from exc
    except ArithmeticError as exc:  # beyond what the tubes can tell: a refusal, never a crash
        raise PlateCountError(
            "These tubes give no most probable number that can be calculated; check the "
            "dilutions and the reading."
        ) from exc


def _holding_most(dilutions):
    """The dilution holding the most product on a plate: the smallest factor per volume."""
    return min(dilutions, key=lambda d: (Fraction(d.factor) / Fraction(d.volume), d.factor))


def _weighted(procedure, dilutions):
    low, high = procedure.count_low, procedure.count_high

    def plates(keep):
        found = []
        for d in dilutions:
            counts = tuple(c for c in d.counts if c is not None and keep(c))
            if counts:
                found.append((d, counts))
        return tuple(found)

    used, estimated = plates(lambda c: low <= c <= high), False
    if not used:
        below = plates(lambda c: c < low)
        if not below:
            raise NotCountable(
                f"No plate can be counted: each shows more than {high} colonies or is too "
                "numerous to count."
            )
        if any(c is None or c > high for d in dilutions for c in d.counts):
            # Plates too crowded to count say the count is higher than the plates below the
            # range show: the manual then estimates by maximum likelihood, not by their mean.
            raise NotCountable(
                f"No plate shows {low} to {high} colonies and some are too crowded to count, so "
                "the plates below the counting range cannot estimate the count."
            )
        if not any(sum(counts) for _, counts in below):
            least = _holding_most(dilutions)
            product = Fraction(least.volume) / Fraction(least.factor)
            return WeightedCount(
                Decimal(math.ceil(1 / product)), True, False, ((least, ()),), 0, product, low, high
            )
        used, estimated = below, True
    colonies = sum(sum(counts) for _, counts in used)
    product = sum(
        (len(counts) * Fraction(d.volume) / Fraction(d.factor) for d, counts in used), Fraction(0)
    )
    # Plates that show colonies never give a count of 0: at least 1.
    value = max(two_figures(Fraction(colonies) / product), 1)
    return WeightedCount(Decimal(value), False, estimated, used, colonies, product, low, high)


def calculate(procedure, dilutions):
    """The count of read dilutions (from ``read``) under the procedure's rule, or NotCountable
    with the reason.

    Harmonised rule (a Count): a dilution can be counted when each of its plates shows fewer
    colonies than the limit. Of those, the one whose plates show the most colonies is used (the
    least diluted when two show the same); its mean is multiplied by its factor and divided by
    its volume. Weighted mean (a WeightedCount) and most probable number (an MpnCount): see the
    module's description."""
    if procedure.mpn:
        if not dilutions or any(not d.tubes or not d.counts for d in dilutions):
            raise PlateCountError("Read the tubes of every dilution.")
        return _mpn(dilutions)
    if not dilutions or any(not d.counts or d.tubes for d in dilutions):
        raise PlateCountError("Count the plates of every dilution.")
    if procedure.weighted:
        return _weighted(procedure, dilutions)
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
        least = _holding_most(dilutions)
        bound = Fraction(least.factor) / Fraction(least.volume)
        return Count(Decimal(math.ceil(bound)), True, least, Fraction(0))
    value = best.mean * Fraction(best.factor) / Fraction(best.volume)
    return Count(Decimal(_half_up(value)), False, best, best.mean)


def from_data(rows):
    """Dilutions as stored (``Dilution.as_data``), with their counts when read."""
    dilutions = []
    for row in rows:
        if "tubes" in row:
            positive = (row["positive"],) if "positive" in row else ()
            dilutions.append(
                Dilution(
                    Decimal(row["factor"]), Decimal(row["volume"]), row["tubes"], positive, True
                )
            )
            continue
        counts = tuple(None if c == TOO_MANY else c for c in row.get("counts", ()))
        dilutions.append(
            Dilution(Decimal(row["factor"]), Decimal(row["volume"]), row["plates"], counts)
        )
    return dilutions


def readings(dilutions):
    """What the reading recorded for each dilution, as plate sets keep it: each plate's colonies
    (TNTC when too crowded) or, for tubes, the number of positive tubes."""
    return [d.positive if d.tubes else d.as_data()["counts"] for d in dilutions]


def lower_bound(procedure, dilutions):
    """What plates that could not be counted show at least, in CFU per g or mL, as an exact
    Fraction (round it down to show it), or None: for each dilution with no plate below the
    limit, its least crowded plate (a plate too numerous to count read as the limit) times its
    factor divided by its volume; the highest of these. Plates that cannot be counted still show
    a failure when this exceeds a limit.

    For a most probable number: when every tube is positive, the highest MPN of an outcome with
    one tube negative, which the tubes show more than, unrounded (an exact Fraction of its 40
    digits), so that rounding never hides a failure; otherwise None."""
    if procedure.mpn:
        if dilutions and all(d.counts and d.positive == d.plates for d in dilutions):
            return Fraction(mpn.highest(_levels(dilutions)))
        return None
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
