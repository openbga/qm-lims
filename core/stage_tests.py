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
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

SCHEMA = "oq.stage-table/1"
KEYS = {"schema", "name", "stages"}
STAGE_KEYS = {"units", "criteria"}
CRITERION_KEYS = {"of", "lower", "upper", "outside"}
MEAN, UNITS = "mean", "units"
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
PRESETS = {
    IMMEDIATE: "Quantity Q: immediate release, or the buffer stage of delayed release",
    EXTENDED: "Stated range at one time point: extended release",
    ACID: "Acid stage: delayed release",
}

MET, NOT_MET, IN_PROGRESS, NOT_REACHED = "met", "not_met", "in_progress", "not_reached"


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

    def within(self, value):
        if self.lower is not None and value < self.lower:
            return False
        return self.upper is None or value <= self.upper

    def met(self, units, mean):
        """Whether the criterion holds for these units (rounded) and their mean (rounded)."""
        if self.of == MEAN:
            return self.within(mean)
        return sum(1 for value in units if not self.within(value)) <= self.outside

    def text(self, unit, tested, negative=False):
        """The criterion in words for ``tested`` units, e.g. "mean of 12 units ≥ 80 %". A
        criterion that every unit meets reads "each unit ..." or, beside a criterion on the mean
        (``negative``), "no unit ..." as the harmonised tables word it."""
        if self.of == MEAN:
            return f"mean of {tested} units {_bounds_text(self.lower, self.upper, unit)}"
        if self.outside == 0:
            if negative:
                return f"no unit {_outside_text(self.lower, self.upper, unit)}"
            return f"each unit {_bounds_text(self.lower, self.upper, unit)}"
        return (
            f"at most {self.outside} of {tested} units "
            f"{_outside_text(self.lower, self.upper, unit)}"
        )

    def data(self):
        return {
            "of": self.of,
            "lower": None if self.lower is None else plain(self.lower),
            "upper": None if self.upper is None else plain(self.upper),
            "outside": self.outside,
        }


@dataclass(frozen=True)
class Stage:
    units: int
    criteria: tuple

    def data(self):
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


@dataclass(frozen=True)
class Progress:
    """What the units recorded so far show.

    ``due`` is the number of units the test needs before it can be submitted; ``complete`` is
    True when it can be submitted (a stage is met, or the last stage is judged); ``conforms`` is
    whether it meets the table then (None until complete); ``reached`` is the number of the
    stage the units recorded belong to; ``optional`` is True when a stage is met and units of a
    next stage may still be recorded."""

    recorded: int
    reached: int
    due: int
    complete: bool
    conforms: bool | None
    optional: bool
    mean: Decimal | None
    stages: tuple


@dataclass(frozen=True)
class Table:
    name: str
    stages: tuple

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
    def final_mean(self):
        """The mean criterion of the last stage: the line's limits."""
        return next(c for c in self.stages[-1].criteria if c.of == MEAN)

    def data(self):
        return {
            "schema": SCHEMA,
            "name": self.name,
            "stages": [stage.data() for stage in self.stages],
        }

    def lines(self, unit):
        """Each stage in words: [(label, text)]."""
        rows = []
        for number, (stage, total) in enumerate(
            zip(self.stages, self.totals, strict=True), start=1
        ):
            added = f"{stage.units} units" if number == 1 else f"{stage.units} more units"
            rows.append(
                (
                    f"Stage {number}",
                    f"{added}: " + "; ".join(stage.texts(unit, total)),
                )
            )
        return rows

    def text(self, unit):
        """The whole table in one line, for an acceptance criterion."""
        stages = ". ".join(f"{label}, {text}" for label, text in self.lines(unit))
        return f"{self.name}. {stages}."

    def progress(self, values, decimals, unit=""):
        """Judge the units recorded (Decimals, in the order recorded) against the table."""
        values = list(values)
        count = len(values)
        totals = self.totals
        if count > totals[-1]:
            raise StageTableError(
                f"The table tests at most {totals[-1]} units; {count} are recorded."
            )
        rounded = [_rounded(v, decimals) for v in values]
        judged = {}
        for index, (stage, total) in enumerate(zip(self.stages, totals, strict=True)):
            if count >= total:
                mean = _rounded(sum(values[:total], Decimal(0)) / total, decimals)
                held = tuple(c.met(rounded[:total], mean) for c in stage.criteria)
                judged[index] = (held, all(held), mean)
        current = next(i for i, total in enumerate(totals) if total >= count)
        complete, conforms, optional, mean = False, None, False, None
        if count == totals[current] and current in judged:
            _, met, stage_mean = judged[current]
            last = current == len(totals) - 1
            if met or last:
                reached, due, complete, conforms = current + 1, count, True, met
                mean, optional = stage_mean, met and not last
            else:
                reached, due = current + 2, totals[current + 1]
        else:
            reached, due = current + 1, totals[current]
        results = []
        for index, (stage, total) in enumerate(zip(self.stages, totals, strict=True)):
            texts = stage.texts(unit, total)
            if index in judged:
                held, met, _ = judged[index]
                status, criteria = (MET if met else NOT_MET), tuple(zip(texts, held, strict=True))
            else:
                status = IN_PROGRESS if index + 1 == reached else NOT_REACHED
                criteria = tuple((text, None) for text in texts)
            results.append(StageResult(index + 1, stage.units, total, status, criteria))
        return Progress(
            recorded=count,
            reached=reached,
            due=due,
            complete=complete,
            conforms=conforms,
            optional=optional,
            mean=mean,
            stages=tuple(results),
        )

    def cannot_conform(self, values, decimals):
        """Whether the units recorded already show that no stage still open to them can be met:
        at every stage that judges them all (its units reach as far as those recorded), a
        criterion on the units has more of them outside its bounds than it allows. Units tested
        later only add to those counts; a mean can still move, so it proves nothing here."""
        count = len(values)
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

    def fails_alone(self, value, decimals):
        """Whether one unit shows a failure on its own: at every stage it lies outside bounds
        no unit may lie outside, so no stage can be met with it."""
        value = _rounded(value, decimals)
        for stage in self.stages:
            if not any(
                c.of == UNITS and c.outside == 0 and not c.within(value) for c in stage.criteria
            ):
                return False
        return True


def _criterion(data, label):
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


def parse(data):
    """A table as frozen, checked; raises StageTableError when it cannot be judged exactly."""
    if not isinstance(data, dict) or set(data) != KEYS or data.get("schema") != SCHEMA:
        raise StageTableError("The acceptance table is not one this product can judge.")
    name = data["name"]
    if not isinstance(name, str) or not name.strip() or len(name) > MAX_NAME:
        raise StageTableError("The acceptance table needs a name.")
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
            _criterion(c, f"{label} criterion {i}") for i, c in enumerate(criteria, start=1)
        )
        stages.append(Stage(units, parsed))
    table = Table(name.strip(), tuple(stages))
    if table.total > MAX_TOTAL:
        raise StageTableError(f"A table tests at most {MAX_TOTAL} units.")
    last = [c for c in table.stages[-1].criteria if c.of == MEAN]
    if len(last) != 1:
        raise StageTableError("The last stage states one criterion on the mean.")
    return table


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


def preset(kind, lower, upper, unit):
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
    """
    if kind not in PRESETS:
        raise StageTableError("Choose an acceptance table.")
    if unit not in PERCENT_UNITS:
        raise StageTableError(
            "The tables in stages are stated in percent of the labelled content; use the unit "
            + " or ".join(PERCENT_UNITS)
            + "."
        )
    ten, twenty, five, fifteen = Decimal(10), Decimal(20), Decimal(5), Decimal(15)
    unit_text = f" {unit}"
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
