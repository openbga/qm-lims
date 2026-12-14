"""Tests judged in stages by an acceptance table, such as dissolution.

Shared by the catalog, which builds and checks the table of a specification line before the
version is approved, and by testing, which records the units of each stage and judges them.

A table (``oq.stage-table/1``) is frozen with the specification line as its ``stages``: a name and
two or three stages, each adding a number of units and stating criteria on every unit tested so
far. A criterion is on the mean of those units (``of: mean``: the mean lies within the bounds) or
on the units themselves (``of: units``: at most ``outside`` of them lie outside the bounds; 0 means
every unit lies within them). Every bound includes its boundary. Each unit and the mean are rounded
half up to the line's reporting precision before they are compared, as a reportable value is.

The first stage is tested; when its criteria are not all met and another stage follows, the units
of the next stage are tested and the criteria of that stage are judged on all the units tested so
far; the test fails only when the last stage is not met. Going on to the next stage is part of the
test, not a retest. Choices of this product: the stage reached is the stage whose units have all
been recorded, so a unit recorded is never left out; units of the next stage may also be recorded
after a stage is met (the units of another time point of the same dosage units may require it), and
they are then judged by that stage's criteria; a test cannot be submitted part way through a stage.

The three tables offered (``preset``) are those of the harmonised dissolution test (JP 6.10,
Ph. Eur. 2.9.3, USP <711>), in percent of the labelled content: the table of a quantity Q
(immediate-release dosage forms, and the buffer stage of delayed-release forms), the table of a
stated range at one time point (extended-release forms; each time point is its own line, and
testing holds the lines of the same units to one stage) and the table of the acid stage
(delayed-release forms). The line's limits are those of the mean at the last
stage.

A second shape (``oq.stage-table/2``) adds a ``reference`` and two criteria for uniformity of
dosage units by content uniformity (JP 6.02, Ph. Eur. 2.9.40, USP <905>): the acceptance value of
the units tested (``of: acceptance_value``: |M - mean| + k s is at most ``upper``, L1) and their
deviation from the reference value (``of: deviation``: at most ``outside`` units lie below
(1 - L2 x 0.01) M or above (1 + L2 x 0.01) M, ``percent`` being L2). M is the mean of the units
held between the reference's ``lower`` and the greater of its ``upper`` and its ``target`` T. Such
a table reports the acceptance value: each stage states one criterion on it, and the line's
limits are those of the acceptance value at the last stage. The mean, the standard deviation s and
M are not rounded (exact rational arithmetic; s is the exact square root, compared without a
floating point); the acceptance value is rounded half up to the line's reporting precision and each
unit too before its deviation is compared with the exact bounds. A table of the acceptance value
is judged on its own: lines tested on the same units (several drug substances) are not held to
one stage, though units of the next stage recorded after a met stage are judged by it, as for a
table of the mean.

A third shape (``oq.stage-table/3``) judges a qualitative result whose units each conform or not
to the line's criterion, as the harmonised disintegration test does (JP 6.09, Ph. Eur. 2.9.1,
USP <701>): each stage states one criterion on the units that do not conform (``of: outcome``: at
most ``outside`` of the units tested so far do not conform). The units judged are booleans (the
unit conforms), nothing is rounded, and the result is the line's outcome: it conforms when the
stage decided is met. Such a table is also decided at the end of a stage whose units leave no later
stage open (three of the first six units that do not conform fail without twelve more, as the
harmonised text asks for twelve more only when one or two fail). It is judged on its own: the
harmonised text has no lines of the same units held to one stage. The separately selected
large-unit preset (PDG Q-02 Revision 2, Test B) groups the first six observations for entry.
Both groups count towards the same first-stage decision.

A fourth shape (``oq.stage-table/4``) is a plan of acceptance sampling by attributes, as ISO 2859-1
and ANSI/ASQ Z1.4 describe it: one sample (single sampling) or two (double sampling), each of a
stated number of units (``sample``) and judged by an accept number and a reject number on the
count found in every sample inspected so far (``of: nonconforming``, ``accept``, ``reject``).
What is counted (``counts``) is the nonconforming units, at most as many as were inspected, or the
nonconformities, which can be more. One count is recorded for each sample, so the "units" of a
stage are its one count. A sample whose count is at most its accept number accepts; one at its
reject number or more rejects; a count in between asks for the next sample, whose reject number
is its accept number plus one so it always decides. The plan is decided as soon as a sample
accepts or rejects, and no further sample is then inspected. Choices of this product: a count is
never left out, so a later sample recorded after a correction of an earlier count is judged too,
and the test conforms only when no sample recorded rejects and the last one accepts; the sample
size of a plan is stated on the line, not chosen by lot size, and switching between normal,
tightened and reduced inspection is the laboratory's own procedure. The line is a count in the
unit "count" whose upper limit is the accept number of the last sample, and the result is the
count found in every sample inspected.

A fifth shape (``oq.stage-table/5``) is the second with ``mass``: uniformity of dosage units by
mass variation (JP 6.02, Ph. Eur. 2.9.40, USP <905>). Each unit is recorded as its mass in
``mass.unit`` (the net mass of its contents for a capsule, the mass removed for a liquid), and
the content of each unit is estimated from it and the assay result A of the same material, in
percent of the label claim: x = w × A / W̄, W̄ being the mean of the masses of the units tested
(10, then all 30). ``mass.assay`` is the test code of the line whose result is A; testing finds
the result and passes it as ``assay``. The acceptance value, M and the deviation of each unit
are then those of content uniformity, on the estimated contents; their mean equals A, which is
what the Japanese Pharmacopoeia's own text (replacing the mean by A) gives. Without A the units
are not judged.
"""

import re
from dataclasses import dataclass, field
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
from fractions import Fraction

SCHEMA = "oq.stage-table/1"
SCHEMA_V2 = "oq.stage-table/2"
SCHEMA_V3 = "oq.stage-table/3"
SCHEMA_V4 = "oq.stage-table/4"
SCHEMA_V5 = "oq.stage-table/5"
KEYS = {"schema", "name", "stages"}
KEYS_V4 = KEYS | {"counts"}
SAMPLE_KEYS = {"sample", "criteria"}
COUNT_KEYS = {"of", "accept", "reject"}
KEYS_V2 = KEYS | {"reference"}
KEYS_V5 = KEYS_V2 | {"mass"}
MASS_KEYS = {"unit", "assay"}
# The units a mass is weighed in, and the test code of the assay line (a catalog test code).
MASS_UNITS = ("mg", "g")
CODE = re.compile(r"[-a-zA-Z0-9_]{1,80}")
REFERENCE_KEYS = {"target", "lower", "upper"}
STAGE_KEYS = {"units", "criteria"}
CRITERION_KEYS = {"of", "lower", "upper", "outside"}
AV_KEYS = {"of", "k", "upper"}
DEVIATION_KEYS = {"of", "percent", "outside"}
OUTCOME_KEYS = {"of", "outside"}
MEAN, UNITS = "mean", "units"
AV, DEVIATION = "acceptance_value", "deviation"
OUTCOME = "outcome"
NONCONFORMING = "nonconforming"
# What a stage's result is: the mean of its units, their acceptance value, whether as many of
# them conform as it asks, or the count found in the samples of a plan of sampling by attributes.
REPORTED = (MEAN, AV, OUTCOME, NONCONFORMING)
# What a plan of sampling by attributes counts, and its name in the text of the plan.
ITEMS, NONCONFORMITIES = "items", "nonconformities"
COUNTED = {ITEMS: "nonconforming units", NONCONFORMITIES: "nonconformities"}
MAX_SAMPLES = 2  # single or double sampling; multiple sampling is not offered
MAX_SAMPLE = 10000  # units in one sample
MAX_COUNT = 100000  # an accept or reject number
MIN_STAGES, MAX_STAGES = 2, 3
MAX_FIRST = 10  # the units of the first stage are the line's replicates
MAX_UNITS = 24  # units added by one stage
MAX_TOTAL = 30
MAX_CRITERIA = 4
MAX_NAME = 160
DECIMAL_PLACES = 8
MAX_DIGITS = 20

# What a unit is called in the text of a table, and the units a table preset is offered for.
PERCENT_UNITS = ("%", "% of label claim")

IMMEDIATE, EXTENDED, ACID = "immediate", "extended", "acid"
UNIFORMITY = "uniformity"
MASS_VARIATION = "mass_variation"
DISINTEGRATION = "disintegration"
DISINTEGRATION_B = "disintegration_b"
# The v3 name is part of the frozen requirement. Keep it stable even if menu wording changes.
TEST_B_NAME = "Large-unit disintegration (Test B, PDG Q-02 Rev 2)"
SINGLE, DOUBLE = "attribute_single", "attribute_double"
PRESETS = {
    IMMEDIATE: "Quantity Q: immediate release, or the buffer stage of delayed release",
    EXTENDED: "Stated range at one time point: extended release",
    ACID: "Acid stage: delayed release",
    UNIFORMITY: "Uniformity of dosage units by content uniformity: acceptance value",
    MASS_VARIATION: "Uniformity of dosage units by mass variation: masses and the assay result",
    DISINTEGRATION: "Disintegration: 6 units, then 12 more, at least 16 of 18 conforming",
    DISINTEGRATION_B: TEST_B_NAME,
    SINGLE: "Sampling by attributes, single: one sample, accept and reject numbers",
    DOUBLE: "Sampling by attributes, double: a second sample when the first does not decide",
}
# The presets judged on a qualitative result (whether each unit conforms), and those judged on a
# count in the unit "count" (plans of sampling by attributes); the others on a number.
QUALITATIVE_PRESETS = (DISINTEGRATION, DISINTEGRATION_B)
COUNT_PRESETS = (SINGLE, DOUBLE)
COUNT_UNIT = "count"
# The tables of the acceptance value, which take a target content T and an L2.
ACCEPTANCE_VALUE_PRESETS = (UNIFORMITY, MASS_VARIATION)
# The harmonised content-uniformity values, applied unless the specification states others.
TARGET, L2, REFERENCE_LOW, REFERENCE_HIGH = (
    Decimal("100.0"),
    Decimal("25.0"),
    Decimal("98.5"),
    Decimal("101.5"),
)
MAX_TARGET = Decimal(200)
MAX_L1, MAX_K = Decimal(100), Decimal(10)
ROOT_PRECISION = 60  # significant digits of the first estimate of a square root

MET, NOT_MET, IN_PROGRESS, NOT_REACHED = "met", "not_met", "in_progress", "not_reached"
# A sample of a plan of sampling by attributes that neither accepts nor rejects (its NOT_MET
# rejects).
UNDECIDED = "undecided"


class StageTableError(ValueError):
    """A table this product cannot judge exactly."""


def _number(value, label):
    if not isinstance(value, str):
        raise StageTableError(f"{label} must be a decimal string.")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise StageTableError(f"{label} is not a decimal.") from exc
    if not number.is_finite():
        raise StageTableError(f"{label} must be finite.")
    _, digits, exponent = number.as_tuple()
    if -exponent > DECIMAL_PLACES or len(digits) > MAX_DIGITS:
        raise StageTableError(f"{label} exceeds the supported precision.")
    return number


def _integer(value, label, low, high):
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise StageTableError(f"{label} must be a whole number from {low} to {high}.")
    return value


def plain(value):
    text = format(value.normalize(), "f")
    return "0" if text in {"-0", ""} else text


def _rounded(value, decimals):
    if decimals is None:
        return value
    return value.quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)


def _stated(value):
    """A value as it is written in the text of a table of the acceptance value: as stated, with
    at least one decimal place (L1 = 15.0)."""
    if value.as_tuple().exponent > -1:
        value = value.quantize(Decimal("0.1"))
    return format(value, "f")


def _fraction_half_up(value, places):
    """A Fraction rounded half up (away from zero) to ``places`` decimals, as an exact Decimal."""
    scaled = abs(value) * 10**places
    whole, rest = divmod(scaled.numerator, scaled.denominator)
    whole += 1 if 2 * rest >= scaled.denominator else 0
    return Decimal(-whole if value < 0 else whole).scaleb(-places)


def _at_most_root(c, b, v):
    """Whether c <= b * sqrt(v), exactly (b and v not negative)."""
    return c <= 0 or c * c <= b * b * v


def _root_half_up(a, b, v, places):
    """a + b * sqrt(v) rounded half up to ``places`` decimals, exactly: a, b and v are
    non-negative Fractions. The square root is estimated with a Decimal, then the whole number
    of steps is confirmed by comparing squares, so a value that lies exactly halfway is rounded up
    whatever the estimate."""
    scale = Fraction(10) ** places
    shifted, factor = a * scale + Fraction(1, 2), b * scale

    def number(value):
        return Decimal(value.numerator) / Decimal(value.denominator)

    with localcontext() as ctx:
        ctx.prec = ROOT_PRECISION
        estimate = number(shifted) + number(factor) * number(v).sqrt()
        steps = int(estimate.to_integral_value(rounding=ROUND_FLOOR))
    # floor(shifted + factor * sqrt(v)) is the largest n with n - shifted <= factor * sqrt(v).
    while not _at_most_root(steps - shifted, factor, v):
        steps -= 1
    while _at_most_root(steps + 1 - shifted, factor, v):
        steps += 1
    return Decimal(steps).scaleb(-places)


def _bounds_text(lower, upper, unit):
    unit = f" {unit}" if unit else ""
    if lower is not None and upper is not None:
        return f"{plain(lower)} – {plain(upper)}{unit}"
    if lower is not None:
        return f"≥ {plain(lower)}{unit}"
    return f"≤ {plain(upper)}{unit}"


def _outside_text(lower, upper, unit):
    unit = f" {unit}" if unit else ""
    if lower is not None and upper is not None:
        return f"outside {plain(lower)} – {plain(upper)}{unit}"
    if lower is not None:
        return f"< {plain(lower)}{unit}"
    return f"> {plain(upper)}{unit}"


@dataclass(frozen=True)
class Criterion:
    of: str
    lower: Decimal | None
    upper: Decimal | None
    outside: int = 0
    k: Decimal | None = None  # acceptance value: the acceptability constant
    percent: Decimal | None = None  # deviation: L2
    # Sampling by attributes: ``outside`` is the accept number, ``reject`` the reject number and
    # ``counts`` what is counted (ITEMS or NONCONFORMITIES).
    reject: int | None = None
    counts: str | None = None

    @property
    def reported(self):
        """Whether the criterion is on the stage's result (its mean or its acceptance value)."""
        return self.of in REPORTED

    def within(self, value):
        if self.lower is not None and value < self.lower:
            return False
        return self.upper is None or value <= self.upper

    def met(self, sample):
        """Whether the criterion holds for these units (``_Sample`` or ``_Outcomes``)."""
        if self.of == OUTCOME:
            return sample.deviating <= self.outside
        if self.of == MEAN:
            return self.within(sample.mean)
        if self.of == AV:
            return sample.acceptance_value(self.k) <= self.upper
        if self.of == DEVIATION:
            low, high = sample.deviation_bounds(self.percent)
            return (
                sum(1 for value in sample.rounded if not low <= Fraction(value) <= high)
                <= self.outside
            )
        return sum(1 for value in sample.rounded if not self.within(value)) <= self.outside

    def text(self, unit, tested, negative=False):
        """The criterion in words for ``tested`` units, e.g. "mean of 12 units ≥ 80 %". A
        criterion that every unit meets reads "each unit ..." or, beside a criterion on the mean
        (``negative``), "no unit ..." as the harmonised tables word it."""
        if self.of == MEAN:
            return f"mean of {tested} units {_bounds_text(self.lower, self.upper, unit)}"
        if self.of == OUTCOME:
            if self.outside == 0:
                return "each unit conforms"
            return f"at least {tested - self.outside} of {tested} units conform"
        if self.of == NONCONFORMING:
            return (
                f"accept with at most {self.outside} {COUNTED[self.counts]} in the {tested} units "
                f"inspected, reject with {self.reject} or more"
            )
        if self.of == AV:
            limit, k = _stated(self.upper), _stated(self.k)
            return f"acceptance value of {tested} units ≤ {limit} (k = {k})"
        if self.of == DEVIATION:
            share = self.percent / 100
            bounds = f"below {plain(1 - share)} M or above {plain(1 + share)} M"
            if self.outside == 0:
                return f"no unit {bounds}"
            return f"at most {self.outside} of {tested} units {bounds}"
        if self.outside == 0:
            if negative:
                return f"no unit {_outside_text(self.lower, self.upper, unit)}"
            return f"each unit {_bounds_text(self.lower, self.upper, unit)}"
        return (
            f"at most {self.outside} of {tested} units "
            f"{_outside_text(self.lower, self.upper, unit)}"
        )

    def data(self):
        if self.of == OUTCOME:
            return {"of": OUTCOME, "outside": self.outside}
        if self.of == NONCONFORMING:
            return {"of": NONCONFORMING, "accept": self.outside, "reject": self.reject}
        if self.of == AV:
            return {"of": AV, "k": _stated(self.k), "upper": _stated(self.upper)}
        if self.of == DEVIATION:
            return {"of": DEVIATION, "percent": _stated(self.percent), "outside": self.outside}
        return {
            "of": self.of,
            "lower": None if self.lower is None else plain(self.lower),
            "upper": None if self.upper is None else plain(self.upper),
            "outside": self.outside,
        }


@dataclass(frozen=True)
class Reference:
    """How the reference value M of the acceptance value is found: the mean of the units, held
    between ``lower`` and the greater of ``upper`` and the ``target`` content T."""

    target: Decimal
    lower: Decimal
    upper: Decimal

    def value(self, mean):
        high = Fraction(max(self.upper, self.target))
        return min(max(mean, Fraction(self.lower)), high)

    def data(self):
        return {
            "target": _stated(self.target),
            "lower": _stated(self.lower),
            "upper": _stated(self.upper),
        }


@dataclass(frozen=True)
class Mass:
    """Mass variation: the unit the masses are weighed in and the test code of the assay line
    whose result is A."""

    unit: str
    assay: str

    def data(self):
        return {"unit": self.unit, "assay": self.assay}


class _Sample:
    """The units tested so far, as a stage judges them: ``values`` as recorded (Decimals),
    ``decimals`` the line's reporting precision. With ``assay`` (mass variation) the values are
    masses and each unit's content is estimated from its mass and the assay result A:
    w × A / W̄, exactly."""

    def __init__(self, values, decimals, reference=None, assay=None):
        self.values = values
        self.decimals = decimals
        self.reference = reference
        self.assay = assay
        if assay is None:
            self.contents = [Fraction(v) for v in values]
            self.rounded = [_rounded(v, decimals) for v in values]
            self.mean = _rounded(sum(values, Decimal(0)) / len(values), decimals)
        else:
            masses = [Fraction(v) for v in values]
            self.mean_mass = sum(masses, Fraction(0)) / len(masses)
            self.contents = [mass * Fraction(assay) / self.mean_mass for mass in masses]
            self.rounded = [_fraction_half_up(c, decimals) for c in self.contents]
            self.mean = _fraction_half_up(self.exact_mean, decimals)

    @property
    def exact_mean(self):
        return sum(self.contents, Fraction(0)) / len(self.contents)

    @property
    def variance(self):
        """The sample variance s², exactly."""
        mean, count = self.exact_mean, len(self.contents)
        return sum((c - mean) ** 2 for c in self.contents) / (count - 1)

    @property
    def reference_value(self):
        return self.reference.value(self.exact_mean)

    def acceptance_value(self, k):
        """|M - mean| + k s, rounded half up to the reporting precision."""
        mean = self.exact_mean
        return _root_half_up(
            abs(self.reference_value - mean), Fraction(k), self.variance, self.decimals
        )

    def deviation_bounds(self, percent):
        share = Fraction(percent) / 100
        reference = self.reference_value
        return (1 - share) * reference, (1 + share) * reference

    def figures(self, criteria, mass=None):
        """The terms of the acceptance value, in words, for a stage that has been judged: the
        mean, s and M to two decimal places more than the result, the acceptance value at the
        reporting precision and the bounds of the deviation of each unit. For mass variation
        (``mass``) the mean mass and A come first, the mean mass to two decimal places more than
        the most significant decimals of any mass."""
        places = self.decimals + 2
        mean = self.exact_mean

        def shown(value):
            return format(_fraction_half_up(value, places), "f")

        texts = []
        if mass is not None and self.assay is not None:
            weighed = max(max(-v.normalize().as_tuple().exponent, 0) for v in self.values) + 2
            texts.append(
                f"mean mass W̄ {format(_fraction_half_up(self.mean_mass, weighed), 'f')} "
                f"{mass.unit}, assay result A {format(self.assay, 'f')}: each unit's content "
                "w × A / W̄"
            )
        for criterion in criteria:
            if criterion.of == AV:
                spread = format(_root_half_up(Fraction(0), Fraction(1), self.variance, places), "f")
                texts.append(
                    f"mean {shown(mean)}, s {spread}, M {shown(self.reference_value)}: "
                    f"acceptance value |M − mean| + {_stated(criterion.k)} s = "
                    f"{self.acceptance_value(criterion.k)}"
                )
            elif criterion.of == DEVIATION:
                low, high = self.deviation_bounds(criterion.percent)
                texts.append(f"each unit within {shown(low)} – {shown(high)}")
        return tuple(texts)


class _Outcomes:
    """The units tested so far by a table of units that conform: ``values`` are booleans (the
    unit conforms). There is no mean and nothing is rounded."""

    mean = None

    def __init__(self, values):
        self.values = values
        self.deviating = sum(1 for value in values if not value)

    def figures(self, criteria):
        return ()


@dataclass(frozen=True)
class Stage:
    units: int
    criteria: tuple
    sample: int | None = None  # sampling by attributes: the units inspected in this sample

    def data(self):
        if self.sample is not None:
            return {"sample": self.sample, "criteria": [c.data() for c in self.criteria]}
        return {"units": self.units, "criteria": [c.data() for c in self.criteria]}

    def texts(self, unit, tested):
        negative = any(c.of == MEAN for c in self.criteria)
        return tuple(c.text(unit, tested, negative) for c in self.criteria)


@dataclass(frozen=True)
class StageResult:
    """One stage as the recorded units show it: ``status`` is met, not met, in progress or not
    reached; ``criteria`` pairs each criterion's text with whether it holds (None until every
    unit of the stage is recorded)."""

    number: int
    units: int
    total: int
    status: str
    criteria: tuple
    figures: tuple = ()  # the terms of the acceptance value of a judged stage, in words
    # Sampling by attributes: the units inspected in this sample and in every sample to it.
    sample: int | None = None
    inspected: int | None = None


@dataclass(frozen=True)
class Progress:
    """What the units recorded so far show.

    ``due`` is the number of units the test needs before it can be submitted; ``complete`` is
    True when it can be submitted (a stage is met, the last stage is judged or, for a table of
    units that conform, a stage leaves no later stage open); ``conforms`` is
    whether it meets the table then (None until complete); ``reached`` is the number of the
    stage the units recorded belong to; ``optional`` is True when a stage is met and units of a
    next stage may still be recorded; ``mean`` is the
    rounded mean of the units of the stage decided and ``value`` its result: the mean, or the
    acceptance value."""

    recorded: int
    reached: int
    due: int
    complete: bool
    conforms: bool | None
    optional: bool
    mean: Decimal | None
    stages: tuple
    value: Decimal | None = None
    # Mass variation: each unit's estimated content, rounded to the reporting precision, as the
    # latest stage judged estimated it (W̄ is the mean mass of that stage's units).
    contents: tuple = ()


@dataclass(frozen=True)
class Table:
    name: str
    stages: tuple
    reference: Reference | None = field(default=None)
    counts: str | None = None  # sampling by attributes: what is counted (ITEMS, NONCONFORMITIES)
    mass: Mass | None = None  # mass variation: the masses' unit and the assay line

    @property
    def by_mass(self):
        """Whether the units are masses whose contents are estimated with an assay result."""
        return self.mass is not None

    @property
    def totals(self):
        """The units tested by the end of each stage."""
        totals, running = [], 0
        for stage in self.stages:
            running += stage.units
            totals.append(running)
        return tuple(totals)

    @property
    def total(self):
        return self.totals[-1]

    @property
    def final(self):
        """The criterion of the last stage on its result (the mean, or the acceptance value):
        the line's limits."""
        return next(c for c in self.stages[-1].criteria if c.reported)

    @property
    def reports(self):
        """What the result of the test is: MEAN or AV."""
        return self.final.of

    @property
    def by_acceptance_value(self):
        return self.reports == AV

    @property
    def by_outcome(self):
        """Whether the table judges a qualitative result: the units that conform."""
        return self.reports == OUTCOME

    @property
    def by_count(self):
        """Whether the table is a plan of sampling by attributes: a count for each sample."""
        return self.reports == NONCONFORMING

    @property
    def inspected(self):
        """Sampling by attributes: the units inspected by the end of each sample."""
        totals, running = [], 0
        for stage in self.stages:
            running += stage.sample or 0
            totals.append(running)
        return tuple(totals)

    @property
    def counted(self):
        """Sampling by attributes: what is counted, in words ("nonconforming units")."""
        return COUNTED.get(self.counts, "")

    @property
    def quantity(self):
        """The result in words: "mean", "acceptance value", "outcome" or "count"."""
        return {AV: "acceptance value", OUTCOME: "outcome", NONCONFORMING: "count"}.get(
            self.reports, "mean"
        )

    @property
    def least_decimals(self):
        """The fewest decimal places the line may round to: for the acceptance value as many as
        L1 states, and at least one (L1 = 15.0); any for a mean."""
        if not self.by_acceptance_value:
            return 0
        return max(1, -self.final.upper.as_tuple().exponent)

    @property
    def couples(self):
        """Whether the lines tested on the same dosage units with the same method are held to
        one stage, as the time points of a dissolution test are. A table of the acceptance value
        or of units that conform is judged on its own."""
        return self.reports == MEAN

    def data(self):
        if self.by_count:
            return {
                "schema": SCHEMA_V4,
                "name": self.name,
                "counts": self.counts,
                "stages": [stage.data() for stage in self.stages],
            }
        if self.by_outcome:
            return {
                "schema": SCHEMA_V3,
                "name": self.name,
                "stages": [stage.data() for stage in self.stages],
            }
        if self.reference is None and not self.by_acceptance_value:
            return {
                "schema": SCHEMA,
                "name": self.name,
                "stages": [stage.data() for stage in self.stages],
            }
        data = {
            "schema": SCHEMA_V5 if self.by_mass else SCHEMA_V2,
            "name": self.name,
            "reference": None if self.reference is None else self.reference.data(),
            "stages": [stage.data() for stage in self.stages],
        }
        if self.by_mass:
            data["mass"] = self.mass.data()
        return data

    def recording_group(self, number):
        """A display guide for the first six large units, never a separate decision."""
        if self == TEST_B_TABLE and 1 <= number <= 6:
            return 1 if number <= 3 else 2
        return None

    def lines(self, unit):
        """Each stage in words: [(label, text)]."""
        if self.by_count:
            rows = []
            for number, (stage, total) in enumerate(
                zip(self.stages, self.inspected, strict=True), start=1
            ):
                added = f"{stage.sample} units" if number == 1 else f"{stage.sample} more units"
                rows.append(
                    (f"Sample {number}", f"{added}: " + stage.criteria[0].text(unit, total))
                )
            return rows
        rows = []
        for number, (stage, total) in enumerate(
            zip(self.stages, self.totals, strict=True), start=1
        ):
            added = f"{stage.units} units" if number == 1 else f"{stage.units} more units"
            if number == 1 and self == TEST_B_TABLE:
                added += " in two groups of 3"
            rows.append(
                (
                    f"Stage {number}",
                    f"{added}: " + "; ".join(stage.texts(unit, total)),
                )
            )
        return rows

    def summary(self):
        """A sampling plan in one line, each sample with its accept and reject numbers on the
        count in every sample to it, e.g. "Double sampling: 50 units, accept 0, reject 3; then
        50 more, accept 3, reject 4"."""
        parts = []
        for number, stage in enumerate(self.stages, start=1):
            criterion = stage.criteria[0]
            size = f"{stage.sample} units" if number == 1 else f"then {stage.sample} more"
            parts.append(f"{size}, accept {criterion.outside}, reject {criterion.reject}")
        kind = "Single sampling" if len(self.stages) == 1 else "Double sampling"
        return f"{kind}: " + "; ".join(parts)

    def text(self, unit):
        """The whole table in one line, for an acceptance criterion."""
        stages = ". ".join(f"{label}, {text}" for label, text in self.lines(unit))
        return f"{self.name}. {stages}."

    def progress(self, values, decimals, unit="", assay=None):
        """Judge the units recorded (in the order recorded) against the table: Decimals, or for
        a table of units that conform booleans (the unit conforms) and no ``decimals``. For mass
        variation the values are masses and ``assay`` is the assay result A; without it the
        units are not judged (``_unjudged``)."""
        values = list(values)
        if self.by_count:
            return self._count_progress(values)
        count = len(values)
        totals = self.totals
        if count > totals[-1]:
            raise StageTableError(
                f"The table tests at most {totals[-1]} units; {count} are recorded."
            )
        if self.by_acceptance_value and decimals is None:
            raise StageTableError("The acceptance value needs a reporting precision.")
        if self.by_mass:
            if any(value is None or value <= 0 for value in values):
                raise StageTableError("The mass of a unit must be greater than zero.")
            if assay is None:
                return self._unjudged(count, unit)
            if not assay.is_finite() or assay <= 0:
                raise StageTableError("The assay result A must be greater than zero.")
        elif assay is not None:
            raise StageTableError("Only a table of mass variation takes an assay result.")
        judged, contents = {}, ()
        for index, (stage, total) in enumerate(zip(self.stages, totals, strict=True)):
            if count >= total:
                sample = (
                    _Outcomes(values[:total])
                    if self.by_outcome
                    else _Sample(values[:total], decimals, self.reference, assay)
                )
                if self.by_mass:
                    contents = tuple(sample.rounded)
                held = tuple(c.met(sample) for c in stage.criteria)
                reported = next((c for c in stage.criteria if c.reported), None)
                value = (
                    sample.acceptance_value(reported.k)
                    if reported is not None and reported.of == AV
                    else sample.mean
                )
                figures = (
                    sample.figures(stage.criteria, self.mass) if self.by_acceptance_value else ()
                )
                judged[index] = (held, all(held), sample.mean, value, figures)
        current = next(i for i, total in enumerate(totals) if total >= count)
        complete, conforms, optional, mean, value = False, None, False, None, None
        if count == totals[current] and current in judged:
            _, met, stage_mean, stage_value, _ = judged[current]
            last = current == len(totals) - 1
            # Units that conform: a stage whose units leave no later stage open decides the test.
            early = (
                not met and not last and self.by_outcome and self.cannot_conform(values, decimals)
            )
            if met or last or early:
                reached, due, complete, conforms = current + 1, count, True, met
                mean, value = stage_mean, stage_value
                optional = met and not last
            else:
                reached, due = current + 2, totals[current + 1]
        else:
            reached, due = current + 1, totals[current]
        results = []
        for index, (stage, total) in enumerate(zip(self.stages, totals, strict=True)):
            texts = stage.texts(unit, total)
            figures = ()
            if index in judged:
                held, met, _, _, figures = judged[index]
                status, criteria = (MET if met else NOT_MET), tuple(zip(texts, held, strict=True))
            else:
                status = IN_PROGRESS if index + 1 == reached else NOT_REACHED
                criteria = tuple((text, None) for text in texts)
            results.append(StageResult(index + 1, stage.units, total, status, criteria, figures))
        return Progress(
            recorded=count,
            reached=reached,
            due=due,
            complete=complete,
            conforms=conforms,
            optional=optional,
            mean=mean,
            stages=tuple(results),
            value=value,
            contents=contents,
        )

    def _unjudged(self, count, unit):
        """``progress`` of mass variation before the assay result A is known: no stage is
        judged; the units asked for are those of the stage the units recorded reach."""
        current = next(i for i, total in enumerate(self.totals) if total >= count)
        results = tuple(
            StageResult(
                index + 1,
                stage.units,
                total,
                IN_PROGRESS if index == current else NOT_REACHED,
                tuple((text, None) for text in stage.texts(unit, total)),
            )
            for index, (stage, total) in enumerate(zip(self.stages, self.totals, strict=True))
        )
        return Progress(
            recorded=count,
            reached=current + 1,
            due=self.totals[current],
            complete=False,
            conforms=None,
            optional=False,
            mean=None,
            stages=results,
        )

    def check_count(self, number, value):
        """Refuse a count this plan cannot judge as the count of sample ``number`` (from 1): a
        whole number of zero or more and, for nonconforming units, at most the units of the
        sample."""
        if number > len(self.stages):
            raise StageTableError(
                f"The plan inspects at most {len(self.stages)} "
                f"sample{'s' if len(self.stages) != 1 else ''}."
            )
        if value < 0 or value != value.to_integral_value():
            raise StageTableError("A count must be a whole number of zero or more.")
        sample = self.stages[number - 1].sample
        if self.counts == ITEMS and value > sample:
            raise StageTableError(
                f"Sample {number} has {sample} units: it cannot hold {plain(value)} nonconforming "
                "units."
            )

    def _count_progress(self, values):
        """``progress`` of a plan of sampling by attributes: ``values`` are the counts of the
        samples recorded, in order. Each sample is judged on the count found in every sample to
        it. The first sample that rejects decides the plan (a rejection stands); otherwise the
        last sample recorded decides it when it accepts, or when it is the last of the plan. The
        result is the count found in every sample recorded, so a count is never left out;
        ``reached`` is the sample that decided."""
        count = len(values)
        for number, value in enumerate(values, start=1):
            self.check_count(number, value)
        judged, found = [], Decimal(0)
        for stage, value in zip(self.stages, values, strict=False):
            found += value
            criterion = stage.criteria[0]
            judged.append((found <= criterion.outside, found >= criterion.reject, found))
        rejecting = next((i for i, (_, reject, _) in enumerate(judged) if reject), None)
        if rejecting is not None:
            reached, due, conforms, value, complete = rejecting + 1, count, False, found, True
        elif judged and (judged[-1][0] or count == len(self.stages)):
            reached, due, conforms, value, complete = count, count, judged[-1][0], found, True
        else:
            reached, due, conforms, value, complete = count + 1, count + 1, None, None, False
        results = []
        for index, (stage, total) in enumerate(
            zip(self.stages, self.inspected, strict=True), start=1
        ):
            text = stage.criteria[0].text("", total)
            if index <= count:
                accepted, rejects, cumulative = judged[index - 1]
                status = MET if accepted else NOT_MET if rejects else UNDECIDED
                criteria = ((text, accepted),)
                figures = (f"{plain(cumulative)} {self.counted} found in {total} units",)
            else:
                status = IN_PROGRESS if index == count + 1 and not complete else NOT_REACHED
                criteria, figures = ((text, None),), ()
            results.append(
                StageResult(index, 1, index, status, criteria, figures, stage.sample, total)
            )
        return Progress(
            recorded=count,
            reached=reached,
            due=due,
            complete=complete,
            conforms=conforms,
            optional=False,
            mean=None,
            stages=tuple(results),
            value=value,
        )

    def cannot_conform(self, values, decimals):
        """Whether the units recorded already show that no stage still open to them can be met:
        at every stage that judges them all (its units reach as far as those recorded), a
        criterion on the units has more of them outside its bounds than it allows. Units tested
        later only add to those counts; a mean can still move, so it proves nothing here. A plan
        of sampling by attributes cannot conform once a sample recorded rejects."""
        count = len(values)
        if self.by_count:
            found = Decimal(0)
            for stage, value in zip(self.stages, values, strict=False):
                found += value
                if found >= stage.criteria[0].reject:
                    return True
            return False
        if self.by_outcome:
            deviating = sum(1 for v in values if not v)
            return all(
                any(c.of == OUTCOME and deviating > c.outside for c in stage.criteria)
                for stage, total in zip(self.stages, self.totals, strict=True)
                if total >= count
            )
        rounded = [_rounded(v, decimals) for v in values]
        for stage, total in zip(self.stages, self.totals, strict=True):
            if total < count:
                continue
            if not any(
                c.of == UNITS and sum(1 for v in rounded if not c.within(v)) > c.outside
                for c in stage.criteria
            ):
                return False
        return True

    def fails_alone(self, value, decimals, number=None):
        """Whether one unit shows a failure on its own: at every stage it lies outside bounds
        no unit may lie outside, so no stage can be met with it. For a table of units that
        conform ``value`` is whether the unit conforms: one that does not fails alone when no
        stage allows a unit that does not. For a plan of sampling by attributes ``value`` is the
        count of sample ``number``: it fails alone when it reaches that sample's reject number,
        since earlier counts only add to it and a rejection stands (with no ``number``, when it
        reaches the reject number of every sample)."""
        if self.by_count:
            rejects = [stage.criteria[0].reject for stage in self.stages]
            if number is None:
                return value >= max(rejects)
            return number <= len(rejects) and value >= rejects[number - 1]
        if self.by_outcome:
            return not value and all(
                any(c.of == OUTCOME and c.outside == 0 for c in stage.criteria)
                for stage in self.stages
            )
        value = _rounded(value, decimals)
        for stage in self.stages:
            if not any(
                c.of == UNITS and c.outside == 0 and not c.within(value) for c in stage.criteria
            ):
                return False
        return True


def _criterion(data, label, schema=SCHEMA):
    if schema == SCHEMA_V3:
        return _outcome_criterion(data, label)
    if (
        isinstance(data, dict)
        and schema in (SCHEMA_V2, SCHEMA_V5)
        and data.get("of") in (AV, DEVIATION)
    ):
        return _uniformity_criterion(data, label)
    if not isinstance(data, dict) or set(data) != CRITERION_KEYS:
        raise StageTableError(f"{label} is incomplete.")
    of = data["of"]
    if of not in (MEAN, UNITS):
        raise StageTableError(f"{label} applies to the mean or to the units.")
    lower = None if data["lower"] is None else _number(data["lower"], f"{label} lower bound")
    upper = None if data["upper"] is None else _number(data["upper"], f"{label} upper bound")
    if lower is None and upper is None:
        raise StageTableError(f"{label} needs a lower or an upper bound.")
    if lower is not None and upper is not None and lower > upper:
        raise StageTableError(f"{label} has a lower bound above its upper bound.")
    if of == MEAN:
        if data["outside"] != 0 or isinstance(data["outside"], bool):
            raise StageTableError(f"{label} on the mean allows no unit outside.")
        outside = 0
    else:
        outside = _integer(data["outside"], f"{label} units outside", 0, MAX_TOTAL - 1)
    return Criterion(of, lower, upper, outside)


def _outcome_criterion(data, label):
    """A criterion on the units that do not conform (a table of units that conform)."""
    if not isinstance(data, dict) or set(data) != OUTCOME_KEYS:
        raise StageTableError(f"{label} is incomplete.")
    if data["of"] != OUTCOME:
        raise StageTableError(f"{label} applies to the units that do not conform.")
    outside = _integer(data["outside"], f"{label} units that do not conform", 0, MAX_TOTAL - 1)
    return Criterion(OUTCOME, None, None, outside)


def _uniformity_criterion(data, label):
    """A criterion on the acceptance value or on the deviation of each unit from M."""
    if data["of"] == AV:
        if set(data) != AV_KEYS:
            raise StageTableError(f"{label} is incomplete.")
        k = _number(data["k"], f"{label} constant k")
        upper = _number(data["upper"], f"{label} L1")
        if not (0 < k <= MAX_K and 0 < upper <= MAX_L1):
            raise StageTableError(
                f"{label} needs a constant k greater than 0 and at most {plain(MAX_K)}, and an L1 "
                f"greater than 0 and at most {plain(MAX_L1)}."
            )
        return Criterion(AV, None, upper, 0, k=k)
    if set(data) != DEVIATION_KEYS:
        raise StageTableError(f"{label} is incomplete.")
    percent = _number(data["percent"], f"{label} L2")
    if not 0 < percent < 100:
        raise StageTableError(f"{label} needs an L2 greater than 0 and less than 100.")
    outside = _integer(data["outside"], f"{label} units outside", 0, MAX_TOTAL - 1)
    return Criterion(DEVIATION, None, None, outside, percent=percent)


def _reference(data):
    if data is None:
        return None
    if not isinstance(data, dict) or set(data) != REFERENCE_KEYS:
        raise StageTableError("The reference value M is incomplete.")
    target = _number(data["target"], "The target content T")
    lower = _number(data["lower"], "The lower bound of M")
    upper = _number(data["upper"], "The upper bound of M")
    if not 0 < target <= MAX_TARGET:
        raise StageTableError(
            f"The target content T must be greater than 0 and at most {plain(MAX_TARGET)}."
        )
    if not 0 < lower <= upper <= MAX_TARGET:
        raise StageTableError(
            f"The bounds of M must be greater than 0 and at most {plain(MAX_TARGET)}, the lower "
            "not above the upper."
        )
    return Reference(target, lower, upper)


def _mass(data):
    if not isinstance(data, dict) or set(data) != MASS_KEYS:
        raise StageTableError("The masses of mass variation are incomplete.")
    if data["unit"] not in MASS_UNITS:
        raise StageTableError("The masses are weighed in " + " or ".join(MASS_UNITS) + ".")
    assay = data["assay"]
    if not isinstance(assay, str) or not CODE.fullmatch(assay):
        raise StageTableError("Mass variation names the test code of the assay line.")
    return Mass(data["unit"], assay)


def _parse_plan(data):
    """A plan of sampling by attributes (``oq.stage-table/4``), checked."""
    if set(data) != KEYS_V4:
        raise StageTableError("The acceptance table is not one this product can judge.")
    name = data["name"]
    if not isinstance(name, str) or not name.strip() or len(name) > MAX_NAME:
        raise StageTableError("The acceptance table needs a name.")
    counts = data["counts"]
    if counts not in COUNTED:
        raise StageTableError("A sampling plan counts nonconforming units or nonconformities.")
    items = data["stages"]
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_SAMPLES:
        raise StageTableError("A sampling plan inspects one sample or two.")
    stages = []
    for number, item in enumerate(items, start=1):
        label = f"Sample {number}"
        if not isinstance(item, dict) or set(item) != SAMPLE_KEYS:
            raise StageTableError(f"{label} is incomplete.")
        sample = _integer(item["sample"], f"{label} size", 1, MAX_SAMPLE)
        criteria = item["criteria"]
        if (
            not isinstance(criteria, list)
            or len(criteria) != 1
            or not isinstance(criteria[0], dict)
            or set(criteria[0]) != COUNT_KEYS
            or criteria[0]["of"] != NONCONFORMING
        ):
            raise StageTableError(f"{label} states one accept number and one reject number.")
        accept = _integer(criteria[0]["accept"], f"{label} accept number", 0, MAX_COUNT)
        reject = _integer(criteria[0]["reject"], f"{label} reject number", 1, MAX_COUNT)
        criterion = Criterion(NONCONFORMING, None, None, accept, reject=reject, counts=counts)
        stages.append(Stage(1, (criterion,), sample=sample))
    table = Table(name.strip(), tuple(stages), counts=counts)
    _check_plan(table)
    return table


def _check_plan(table):
    """A plan whose samples decide as ISO 2859-1 describes them: each reject number above its
    accept number; the last sample's reject number its accept number plus one, so it always
    decides; a first sample of two that leaves a count in between (its reject number at least
    two above its accept number), whose counts sent on can still be accepted by the second; and
    no more nonconforming units asked for than the units inspected."""
    samples = len(table.stages)
    for number, (stage, inspected) in enumerate(
        zip(table.stages, table.inspected, strict=True), start=1
    ):
        criterion = stage.criteria[0]
        accept, reject = criterion.outside, criterion.reject
        if number == samples and reject != accept + 1:
            raise StageTableError(
                f"Sample {number} is the last: its reject number is its accept number plus one."
            )
        if number < samples and reject < accept + 2:
            raise StageTableError(
                f"Sample {number} is followed by another: its reject number is at least its "
                "accept number plus two, or the next sample is never inspected."
            )
        if table.counts == ITEMS and reject > inspected:
            raise StageTableError(
                f"Sample {number}: a reject number of {reject} nonconforming units is more than "
                f"the {inspected} units inspected."
            )
        if number > 1:
            before = table.stages[number - 2].criteria[0]
            if accept < before.reject - 1:
                raise StageTableError(
                    f"Sample {number} accepts with at most {accept}: a count of "
                    f"{before.reject - 1} sent on by sample {number - 1} could never be "
                    "accepted. Its accept number is at least the reject number of sample "
                    f"{number - 1} less one."
                )


def parse(data):
    """A table as frozen, checked; raises StageTableError when it cannot be judged exactly."""
    schema = data.get("schema") if isinstance(data, dict) else None
    if schema == SCHEMA_V4:
        return _parse_plan(data)
    keys = (
        {SCHEMA: KEYS, SCHEMA_V2: KEYS_V2, SCHEMA_V3: KEYS, SCHEMA_V5: KEYS_V5}.get(schema)
        if isinstance(schema, str)
        else None
    )
    if keys is None or set(data) != keys:
        raise StageTableError("The acceptance table is not one this product can judge.")
    name = data["name"]
    if not isinstance(name, str) or not name.strip() or len(name) > MAX_NAME:
        raise StageTableError("The acceptance table needs a name.")
    reference = _reference(data["reference"]) if schema in (SCHEMA_V2, SCHEMA_V5) else None
    mass = _mass(data["mass"]) if schema == SCHEMA_V5 else None
    items = data["stages"]
    if not isinstance(items, list) or not MIN_STAGES <= len(items) <= MAX_STAGES:
        raise StageTableError(f"A table has {MIN_STAGES} or {MAX_STAGES} stages.")
    stages = []
    for number, item in enumerate(items, start=1):
        label = f"Stage {number}"
        if not isinstance(item, dict) or set(item) != STAGE_KEYS:
            raise StageTableError(f"{label} is incomplete.")
        most = MAX_FIRST if number == 1 else MAX_UNITS
        units = _integer(item["units"], f"{label} units", 1, most)
        criteria = item["criteria"]
        if not isinstance(criteria, list) or not 1 <= len(criteria) <= MAX_CRITERIA:
            raise StageTableError(f"{label} has 1 to {MAX_CRITERIA} criteria.")
        parsed = tuple(
            _criterion(c, f"{label} criterion {i}", schema) for i, c in enumerate(criteria, start=1)
        )
        stages.append(Stage(units, parsed))
    table = Table(name.strip(), tuple(stages), reference, mass=mass)
    if table.total > MAX_TOTAL:
        raise StageTableError(f"A table tests at most {MAX_TOTAL} units.")
    if schema == SCHEMA_V3:
        _check_outcomes(table)
        return table
    last = [c for c in table.stages[-1].criteria if c.reported]
    if len(last) != 1:
        raise StageTableError(
            "The last stage states one criterion on the mean."
            if schema == SCHEMA
            else "The last stage states one criterion on its result: the mean or the acceptance "
            "value."
        )
    if mass is not None and not table.by_acceptance_value:
        raise StageTableError("A table of mass variation reports the acceptance value.")
    if table.by_acceptance_value:
        _check_acceptance_value(table)
    elif any(c.of == AV for stage in table.stages for c in stage.criteria):
        raise StageTableError(
            "The last stage of a table of the acceptance value states one criterion on it."
        )
    elif reference is not None or any(
        c.of == DEVIATION for stage in table.stages for c in stage.criteria
    ):
        raise StageTableError("A reference value M belongs to a table of the acceptance value.")
    elif schema == SCHEMA_V2:
        # One table, one shape: a table of the mean is written as the first shape.
        raise StageTableError("A table of the mean is written as oq.stage-table/1.")
    return table


def _check_outcomes(table):
    """A table of units that conform states one criterion on every stage, allowing fewer units
    that do not conform than the units tested by then, and never fewer than an earlier stage."""
    allowed = -1
    for number, (stage, total) in enumerate(zip(table.stages, table.totals, strict=True), 1):
        if len(stage.criteria) != 1:
            raise StageTableError(
                f"Stage {number} states one criterion on the units that do not conform."
            )
        outside = stage.criteria[0].outside
        if outside >= total:
            raise StageTableError(
                f"Stage {number} allows as many units that do not conform as it tests."
            )
        if outside < allowed:
            raise StageTableError(
                f"Stage {number} allows fewer units that do not conform than the stage before."
            )
        allowed = outside


def _check_acceptance_value(table):
    """A table of the acceptance value states one on every stage, none on the mean, and the
    reference value M it is calculated from."""
    if table.reference is None:
        raise StageTableError("A table of the acceptance value states its reference value M.")
    for number, stage in enumerate(table.stages, start=1):
        kinds = [c.of for c in stage.criteria]
        if kinds.count(AV) != 1 or MEAN in kinds:
            raise StageTableError(
                f"Stage {number} states one criterion on the acceptance value and none on the mean."
            )
    if table.stages[0].units < 2:
        raise StageTableError("The acceptance value needs at least 2 units at the first stage.")


def problems(data):
    """Why a table cannot be approved, as a list of sentences (empty when it can)."""
    try:
        parse(data)
    except StageTableError as exc:
        return [str(exc)]
    return []


def _mean(lower=None, upper=None):
    return {
        "of": MEAN,
        "lower": None if lower is None else plain(lower),
        "upper": None if upper is None else plain(upper),
        "outside": 0,
    }


def _units(lower=None, upper=None, outside=0):
    return {
        "of": UNITS,
        "lower": None if lower is None else plain(lower),
        "upper": None if upper is None else plain(upper),
        "outside": outside,
    }


# Both presets have identical criteria. Only large-unit disintegration shows recording groups.
# Match the complete frozen table so neither a name nor a set of counts alone can select it.
_DISINTEGRATION_STAGES = (
    Stage(6, (Criterion(OUTCOME, None, None, 0),)),
    Stage(12, (Criterion(OUTCOME, None, None, 2),)),
)
TEST_B_TABLE = Table(TEST_B_NAME, _DISINTEGRATION_STAGES)


def preset(kind, lower, upper, unit, target=None, deviation=None, mass_unit=None, assay=None):
    """The harmonised table of this kind for a line with these limits, as data to store.

    Quantity Q: the line states Q as its lower limit only. Stage 1, 6 units, each at least
    Q + 5; stage 2, 6 more, the mean of 12 at least Q and no unit below Q - 15; stage 3, 12 more,
    the mean of 24 at least Q, at most 2 units below Q - 15 and no unit below Q - 25.

    Stated range: the line states the range at the time point (a lower limit, an upper limit or
    both). Stage 1, 6 units, each within the range; stage 2, 6 more, the mean of 12 within it
    and no unit more than 10 outside it; stage 3, 12 more, the mean of 24 within it, at most 2
    units more than 10 outside it and none more than 20 outside it.

    Acid stage: the line states the acid-stage limit (10 % in the harmonised table) as its upper
    limit only. Stage 1, 6 units, none above it; stage 2, 6 more, the mean of 12 not above it
    and no unit above 25; stage 3, 12 more, the mean of 24 not above it and no unit above 25.

    Content uniformity: the line states L1 (15.0 in the harmonised text) as its upper limit
    only; ``target`` is T (100.0 unless stated) and ``deviation`` L2 (25.0 unless stated), both
    in percent of the label claim. Stage 1, 10 units, their acceptance value at most L1 with
    k = 2.4; stage 2, 20 more, the acceptance value of 30 at most L1 with k = 2.0 and no unit
    below (1 - L2 x 0.01) M or above (1 + L2 x 0.01) M. M is the mean held between 98.5 and the
    greater of 101.5 and T.

    Mass variation: as content uniformity, with ``mass_unit`` (mg or g), the unit each unit's
    mass is recorded in, and ``assay``, the test code of the line whose result is A.

    Disintegration: a qualitative line (no unit, no limits) whose criterion states the time,
    the medium and what a unit that conforms shows. Stage 1, 6 units, each conforming; stage 2,
    12 more, at least 16 of the 18 conforming.
    """
    if kind not in PRESETS:
        raise StageTableError("Choose an acceptance table.")
    if kind not in ACCEPTANCE_VALUE_PRESETS and (target is not None or deviation is not None):
        raise StageTableError(
            "A target content T and an L2 belong to the table of uniformity of dosage units."
        )
    if kind != MASS_VARIATION and (mass_unit is not None or assay is not None):
        raise StageTableError(
            "A mass unit and an assay line belong to the table of mass variation."
        )
    if kind in QUALITATIVE_PRESETS:
        if lower is not None or upper is not None or unit:
            raise StageTableError(
                "The disintegration table judges a qualitative test whose units each conform or "
                "not: it has no unit and no limits."
            )
        table = (
            TEST_B_TABLE
            if kind == DISINTEGRATION_B
            else Table("Disintegration: 6 units, then 12 more", _DISINTEGRATION_STAGES)
        )
        data = table.data()
        parse(data)
        return data
    if unit not in PERCENT_UNITS:
        raise StageTableError(
            "The tables in stages are stated in percent of the labelled content; use the unit "
            + " or ".join(PERCENT_UNITS)
            + "."
        )
    ten, twenty, five, fifteen = Decimal(10), Decimal(20), Decimal(5), Decimal(15)
    unit_text = f" {unit}"
    if kind in ACCEPTANCE_VALUE_PRESETS:
        mass = None
        if kind == MASS_VARIATION:
            if mass_unit not in MASS_UNITS:
                raise StageTableError(
                    "Choose the unit the masses are weighed in: " + " or ".join(MASS_UNITS) + "."
                )
            if not isinstance(assay, str) or not CODE.fullmatch(assay):
                raise StageTableError("Choose the assay line whose result is A.")
            mass = Mass(mass_unit, assay)
        return _uniformity(upper, lower, unit, target, deviation, mass)
    if kind == IMMEDIATE:
        if lower is None or upper is not None:
            raise StageTableError("State Q as the lower limit, with no upper limit.")
        q = lower
        stages = [
            {"units": 6, "criteria": [_units(lower=q + five)]},
            {"units": 6, "criteria": [_mean(lower=q), _units(lower=q - fifteen)]},
            {
                "units": 12,
                "criteria": [
                    _mean(lower=q),
                    _units(lower=q - fifteen, outside=2),
                    _units(lower=q - Decimal(25)),
                ],
            },
        ]
        name = f"Quantity Q = {plain(q)}{unit_text}"
    elif kind == EXTENDED:
        if lower is None and upper is None:
            raise StageTableError("State the range as the limits.")

        def widened(by):
            return (
                None if lower is None else lower - by,
                None if upper is None else upper + by,
            )

        stages = [
            {"units": 6, "criteria": [_units(lower, upper)]},
            {"units": 6, "criteria": [_mean(lower, upper), _units(*widened(ten))]},
            {
                "units": 12,
                "criteria": [
                    _mean(lower, upper),
                    _units(*widened(ten), outside=2),
                    _units(*widened(twenty)),
                ],
            },
        ]
        name = f"Stated range {_bounds_text(lower, upper, unit)}"
    else:
        if upper is None or lower is not None:
            raise StageTableError(
                "State the acid-stage limit as the upper limit, with no lower limit."
            )
        limit = Decimal(25)
        if upper >= limit:
            raise StageTableError("The acid-stage limit must be below 25 %.")
        stages = [
            {"units": 6, "criteria": [_units(upper=upper)]},
            {"units": 6, "criteria": [_mean(upper=upper), _units(upper=limit)]},
            {"units": 12, "criteria": [_mean(upper=upper), _units(upper=limit)]},
        ]
        name = f"Acid stage, not more than {plain(upper)}{unit_text}"
    data = {"schema": SCHEMA, "name": name, "stages": stages}
    parse(data)
    return data


def _uniformity(limit, lower, unit, target, deviation, mass=None):
    """The harmonised content-uniformity table (``preset``), or with ``mass`` the table of
    mass variation, which has the same stages and criteria."""
    if limit is None or lower is not None:
        raise StageTableError(
            "State L1, the largest acceptance value allowed (15.0 unless stated otherwise), as "
            "the upper limit, with no lower limit."
        )
    if not 0 < limit <= MAX_L1:
        raise StageTableError(f"L1 must be greater than 0 and at most {plain(MAX_L1)}.")
    target = TARGET if target is None else target
    deviation = L2 if deviation is None else deviation
    if not 0 < target <= MAX_TARGET:
        raise StageTableError(
            f"The target content T must be greater than 0 and at most {plain(MAX_TARGET)}."
        )
    if not 0 < deviation < 100:
        raise StageTableError("L2 must be greater than 0 and less than 100.")
    reference = Reference(target, REFERENCE_LOW, REFERENCE_HIGH)
    stages = [
        Stage(10, (Criterion(AV, None, limit, 0, k=Decimal("2.4")),)),
        Stage(
            20,
            (
                Criterion(AV, None, limit, 0, k=Decimal("2.0")),
                Criterion(DEVIATION, None, None, 0, percent=deviation),
            ),
        ),
    ]
    terms = f"acceptance value L1 = {_stated(limit)}, L2 = {_stated(deviation)}, T = " + (
        f"{_stated(target)} {unit}"
    )
    if mass is None:
        name = f"Content uniformity: {terms}"
    else:
        name = (
            f"Mass variation: {terms}; masses in {mass.unit}, assay result A of test {mass.assay}"
        )
    data = Table(name, tuple(stages), reference, mass=mass).data()
    parse(data)
    return data


def attribute_plan(counts, sample, accept, first=None):
    """A plan of sampling by attributes as data to store (``oq.stage-table/4``).

    Single sampling: ``sample`` units, accepted with at most ``accept`` counted and rejected with
    ``accept`` + 1 or more. Double sampling: ``first`` is (first sample size, its accept number,
    its reject number); ``sample`` is then the second sample's size and ``accept`` the accept
    number of the count found in both samples, which is rejected with ``accept`` + 1 or more.
    ``accept`` is the line's upper limit. The values are the laboratory's, from its approved
    plan; the product holds no table of sample sizes or acceptance quality limits."""
    if counts not in COUNTED:
        raise StageTableError(
            "Choose what the plan counts: nonconforming units or nonconformities."
        )
    for label, value in (("The sample size", sample), ("The accept number", accept)):
        if value is None:
            raise StageTableError(f"{label} is required.")
    stages = []
    if first is not None:
        size, first_accept, first_reject = first
        if size is None or first_accept is None or first_reject is None:
            raise StageTableError(
                "Double sampling states the first sample's size, accept number and reject number."
            )
        stages.append(
            {
                "sample": size,
                "criteria": [{"of": NONCONFORMING, "accept": first_accept, "reject": first_reject}],
            }
        )
    stages.append(
        {
            "sample": sample,
            "criteria": [{"of": NONCONFORMING, "accept": accept, "reject": accept + 1}],
        }
    )
    if first is None:
        name = f"Single sampling: {sample} units"
    else:
        name = f"Double sampling: {first[0]} units, then {sample} more"
    data = {"schema": SCHEMA_V4, "name": name, "counts": counts, "stages": stages}
    parse(data)
    return data
