"""Test-requirement contract consumed from approved specification/method revisions.

settings.ANALYTICAL_REQUIREMENT_PROVIDER names a class with ``requirements(lot)`` returning
``{test_code: payload | None}`` (or raising RequirementHold) and ``methods()`` returning approved
batch-method payloads. An optional ``requirements_by_lot(lots)``, defined on the provider class
itself, returns ``{lot id: {test_code: payload | None}}`` for the read-only decision queue, ``{}``
for a held lot; without it the queue reads ``requirements`` lot by lot. There is deliberately no
default: without a provider every lot is held.
``analytical.fixtures.FixtureProvider`` is synthetic and only for explicit test overrides.
Tests freeze the validated payload and its hash; later specification revisions never change them.

``oq.test-requirement/1`` (numeric, inclusive limits) is accepted forever because tests froze it.
A line marked for each sampled container uses ``oq.test-requirement/8``. ``per_container`` must
be true and ``result_schema`` names one of the original contracts. All its other fields,
limits and method checks apply unchanged.

``oq.test-requirement/2`` adds counts, qualitative results from a controlled outcome pair and
limits that exclude their boundary. ``oq.test-requirement/3`` has exactly the ``/2`` keys and rules
with a seven-key method (resource requirements and an optional calculation); ``/1`` and ``/2``
carry the four-key method they froze. ``oq.test-requirement/4`` is ``/3`` with an eight-key
method: the seven keys and the approved mapping its instrument's export file is read with
(``file_import``, see ``core.file_imports``), whose fields are the calculation's inputs or the
directly entered value. ``oq.test-requirement/6`` is ``/2`` with an acceptance table in stages
(``stages``, see ``core.stage_tests``) on a numeric line, with a four-, seven- or eight-key method
that counts no plates; the line's limits are those of the table's result at the last stage (the
mean, or the acceptance value of a content-uniformity table, rounded to at least as many decimals
as L1 states), its replicates the units of the first stage. A line of mass variation records
each unit's mass in the table's mass unit (a calculation, such as gross less shell, is in that
unit) and names the line of the same requirements whose result is A; a subject whose
requirements lack that line, or state it other than as a numeric, unstaged result in the same
unit, holds the line. Testing binds A to the requirement (``with_assay``). ``oq.test-requirement/7``
is ``/2`` with the line's ``decision_rule`` (``core.decision_rules``) on a numeric line not judged
in stages, with a four-, seven- or eight-key method that counts no plates: the laboratory's
expanded uncertainty U at the limits and the rule it is used with, simple acceptance, guarded
acceptance (each limit moved inside by the guard band w wherever the line's limits are applied)
or a non-binary statement (conformity as the limits state, and each result stated as a pass, a
conditional pass, a conditional fail or a fail by the guard band w). A non-binary statement,
and guarded acceptance whose guard band is not U itself, also freeze the multiplier r and the
band w, r U rounded up to the line's precision; a band that is not is a hold. Anything this
contract cannot represent exactly (unknown or missing keys, unsupported result types, inconsistent
limits, a qualitative line without an expected result, an invalid calculation or a calculated line
that is not numeric in the calculation's unit) is a hold, never coerced. Batch QC checks stay
numeric with inclusive limits; a calculation applies to test observations only.

settings.ANALYTICAL_BENCH names the bench class (``choices``, ``lock_actor``, ``authorize``,
``record_refusal``) that checks the analyst and the selected equipment and reagent lots for every
observation and batch QC entry. There is no default: without it those entries are held. Testing
passes ``choices`` and ``authorize`` the method code and the version (``method_revision``) the
test or batch is frozen to, so the bench can offer and accept only what that version lists as
suitable.

The same bench answers for results reported by a contract laboratory (``contract_choices``,
``authorize_contract``, ``record_contract_refusal``, ``contract_notice``): it checks that the
laboratory holds a signed approval for the method covering the date of its report, and returns
the evidence relied on. That evidence is frozen on each observation under ``CONTRACT``; an
observation that carries it was reported by the contract laboratory, not made at this bench.

settings.ANALYTICAL_SUPPLIER_RESULTS names the source (``lot``, ``standing``,
``standing_by_lot``) of supplier certificate results accepted in place of a test. Such a
result is never an observation: the lot gate counts a signed acceptance as the answer to its
requirement, and a test of that requirement takes no result while a proposal or an acceptance
stands. An optional ``lot_answers_by_lot`` supplies the same standing and accepted evidence in
bulk for the decision queue. Without the setting no supplier result answers a requirement.

settings.ANALYTICAL_STABILITY_PULLS names the source of stability pulls (``requirements``,
``refusal``, ``lock``). A test belongs to the testing of a lot or to a stability pull, and for
a pull's test that source stands where the lot stands otherwise: it states the requirements
(the acceptance criteria of the pull's protocol), says why a pull takes no more testing, and
locks the pulls a transition changes so that every evidence change advances their revision.
Without the setting no pull is tested here.

settings.ANALYTICAL_REASSESSMENTS names the source of reassessments of released lots, with the
same three doors: the requirements are those of the specifications in force for the lot, a
reassessment takes no more testing once concluded or withdrawn, and ``lock`` locks the
reassessments a transition changes.

Both sources also describe, through ``material``, what the tests of a pull or a reassessment take
their portions from (``Material``): the material pulled or the sample taken for the
reassessment, with its quantity as recorded. ``analytical.sample_use`` works out what is left of
it from the quantities its tests used.

settings.ANALYTICAL_REVIEWERS names the check (``check``) of who may review a test's results
beyond the reviewer role: given the reviewer and the method and version the test is frozen to,
it returns the evidence relied on (empty where that method version asks for no qualified
reviewer) or the reason the reviewer may not review or return the test. With ``lock`` it locks
what it relies on, inside the review's transaction. The system check analytical.E001 reports a
deployment without the setting (testing would then ignore the request, so any reviewer reviews).
"""

import dataclasses
import hashlib
import json
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.utils.module_loading import import_string

from core import decision_rules, file_imports, formulas, plate_counts, sample_units, stage_tests

SCHEMA = "oq.test-requirement/1"
SCHEMA_V2 = "oq.test-requirement/2"
SCHEMA_V3 = "oq.test-requirement/3"
SCHEMA_V4 = "oq.test-requirement/4"
SCHEMA_V5 = "oq.test-requirement/5"
SCHEMA_V6 = "oq.test-requirement/6"
SCHEMA_V7 = "oq.test-requirement/7"
SCHEMA_V8 = "oq.test-requirement/8"
SCHEMA_V9 = "oq.test-requirement/9"
REQUIREMENT_KEYS = {
    "schema",
    "source",
    "test_code",
    "name",
    "result_type",
    "bounds",
    "unit",
    "lower_limit",
    "upper_limit",
    "replicates",
    "reporting_decimals",
    "replicate_limits",
    "max_retests",
    "method",
}
REQUIREMENT_KEYS_V2 = (REQUIREMENT_KEYS - {"bounds"}) | {
    "lower_inclusive",
    "upper_inclusive",
    "expected_result",
    "criterion",
}
REQUIREMENT_KEYS_V6 = REQUIREMENT_KEYS_V2 | {"stages"}
REQUIREMENT_KEYS_V7 = REQUIREMENT_KEYS_V2 | {"decision_rule"}
METHOD_KEYS = {"code", "revision", "requires_batch", "qc_checks"}
METHOD_KEYS_V3 = METHOD_KEYS | {"requires_equipment", "requires_reagent", "calculation"}
METHOD_KEYS_V4 = METHOD_KEYS_V3 | {"file_import"}
METHOD_KEYS_V5 = METHOD_KEYS_V3 | {"plate_count"}
CALCULATION_KEYS = {"formula", "inputs", "unit", "decimals"}
INPUT_KEYS = {"code", "name", "unit"}
MAX_INPUTS = 12
QC_KEYS = {"code", "name", "unit", "lower_limit", "upper_limit"}

NUMERIC, COUNT, QUALITATIVE = "numeric", "count", "qualitative"
LESS_THAN = "<"
# Qualitative outcomes: code -> label. Each expected result admits exactly one deviating outcome.
OUTCOMES = {
    "conforms": "Conforms",
    "does_not_conform": "Does not conform",
    "absent": "Absent",
    "present": "Present",
}
OUTCOME_PAIRS = {
    "conforms": ("conforms", "does_not_conform"),
    "absent": ("absent", "present"),
    "present": ("absent", "present"),
}


class RequirementHold(Exception):
    """Raised by a provider when the lot's requirements cannot be resolved."""

    def __init__(self, reasons):
        super().__init__("; ".join(reasons))
        self.reasons = list(reasons)


MAX_DIGITS = 20
DECIMAL_PLACES = 8


def content_hash(payload):
    """Hash of what a requirement asks for, whatever document states it: the payload without
    its ``source``. Two requirements with the same content hash are answered by the same test,
    so a test carries over when the lot's requirements are replaced by identical ones."""
    return canonical_hash({key: value for key, value in payload.items() if key != "source"})


def canonical_hash(payload):
    data = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(data.encode()).hexdigest()


def _decimal(value, label, required=False):
    if value is None and not required:
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{label} must be a decimal string.")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise ValidationError(f"{label} is not a decimal.") from exc
    if not number.is_finite():
        raise ValidationError(f"{label} must be finite.")
    if -number.as_tuple().exponent > DECIMAL_PLACES or len(number.as_tuple().digits) > MAX_DIGITS:
        raise ValidationError(f"{label} exceeds the supported precision.")
    return number


def _fits(number):
    """Whether a value fits the stored decimal columns (20 digits, 8 decimal places)."""
    _, digits, exponent = number.as_tuple()
    places = max(-exponent, 0)
    whole = max(len(digits) + exponent, 0)
    return places <= DECIMAL_PLACES and whole <= MAX_DIGITS - DECIMAL_PLACES


def _input_value(value, label):
    """One calculation input as entered: (Decimal, text). Refuse anything not exact and finite."""
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValidationError(f"Enter {label}.")
    if isinstance(value, Decimal):
        number = value
        text = format(value, "f")
    elif isinstance(value, str):
        text = value.strip()
        try:
            number = Decimal(text)
        except InvalidOperation as exc:
            raise ValidationError(f"{label} is not a decimal number.") from exc
    else:
        raise ValidationError(f"{label} must be a decimal number.")
    if not number.is_finite():
        raise ValidationError(f"{label} must be a finite number.")
    _, digits, exponent = number.as_tuple()
    if -exponent > DECIMAL_PLACES:
        raise ValidationError(f"{label} has more than {DECIMAL_PLACES} decimal places.")
    if len(digits) > MAX_DIGITS or not _fits(number):
        raise ValidationError(f"{label} has more than {MAX_DIGITS} digits.")
    return number, text


def entered_number(value, label):
    """A number as entered or read from a file: (Decimal, text), refused unless it is exact,
    finite and fits the stored columns (20 digits, 8 decimal places)."""
    return _input_value(value, label)


def _text(data, key, label, max_length=160):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > max_length:
        raise ValidationError(f"{label} is required.")
    return value


def _limits(data, label):
    lower = _decimal(data.get("lower_limit"), f"{label} lower limit")
    upper = _decimal(data.get("upper_limit"), f"{label} upper limit")
    if lower is None and upper is None:
        raise ValidationError(f"{label} needs at least one limit.")
    if lower is not None and upper is not None and lower > upper:
        raise ValidationError(f"{label} lower limit exceeds its upper limit.")
    return lower, upper


def within(value, lower, upper, lower_inclusive=True, upper_inclusive=True):
    """True when value lies within the limits, honouring each bound's inclusivity."""
    if lower is not None and (value < lower if lower_inclusive else value <= lower):
        return False
    return upper is None or (value <= upper if upper_inclusive else value < upper)


def plain(value):
    """Exact decimal text without padded scale or exponent, e.g. 99.8 not 99.80000000."""
    text = format(value.normalize(), "f")
    return "0" if text in {"-0", ""} else text


def _whole(value):
    return value >= 0 and value == value.to_integral_value()


@dataclass(frozen=True)
class Material:
    """What the tests of a stability pull or a reassessment take their portions from, as its
    source describes it (``material`` of settings.ANALYTICAL_STABILITY_PULLS and of
    settings.ANALYTICAL_REASSESSMENTS): the material pulled, or the sample taken for the
    reassessment.

    ``quantity`` and ``unit`` are as recorded (a pull's unit is typed freely, so it may name no
    unit the laboratory counts in); ``since`` is the first moment a portion of it may have been
    used, described by ``since_words``; ``url`` is its page."""

    identifier: str
    title: str  # "Stability pull" or "Reassessment sample", for the cell under the identifier
    quantity: Decimal | None
    unit: str
    since: object  # an aware datetime, or None before the pull is pulled
    since_words: str
    url: str


@dataclass(frozen=True)
class Reading:
    """One replicate as recorded: a number, a number reported as less than it, or an outcome.

    ``text`` is the reading exactly as recorded ("99.80", "<10", "Conforms"); it never takes part
    in comparisons, so "<10" and "<10.0" are the same reading. ``estimated`` marks a count
    estimated from plates outside the counting range of its method ("est. 1200"); the value is
    judged as any other, and the reportable result of a test with one is marked the same way.
    """

    value: Decimal | None = None
    qualifier: str = ""
    outcome: str = ""
    text: str = field(default="", compare=False)
    estimated: bool = field(default=False, compare=False)

    def __str__(self):
        if self.text:
            return self.text
        if self.outcome:
            return OUTCOMES.get(self.outcome, self.outcome)
        return f"{self.qualifier}{self.value}"


def _as_reading(value):
    return value if isinstance(value, Reading) else Reading(value=value)


@dataclass(frozen=True)
class QCCheck:
    code: str
    name: str
    unit: str
    lower: Decimal | None
    upper: Decimal | None

    def conforms(self, value):
        return within(value, self.lower, self.upper)


@dataclass(frozen=True)
class CalculationInput:
    code: str
    name: str
    unit: str

    @property
    def label(self):
        return f"{self.name} ({self.unit})"


@dataclass(frozen=True)
class Calculation:
    """An approved calculation: the formula, its inputs in entry order, the unit and decimals."""

    formula: str
    inputs: tuple
    unit: str
    decimals: int

    def compute(self, values):
        """Validate the entered inputs and calculate the value; nothing is guessed.

        ``values`` maps each input code to its value (Decimal or text). Returns ``(value, entered)``
        where ``value`` is rounded half-up to the approved decimals and ``entered`` lists the
        inputs as entered, in input order, ready to store on the observation.
        """
        values = dict(values or {})
        unknown = sorted(set(values) - {i.code for i in self.inputs})
        if unknown:
            raise ValidationError(f"The calculation has no input {', '.join(unknown)}.")
        numbers, entered = {}, []
        for item in self.inputs:
            number, text = _input_value(values.get(item.code), item.label)
            numbers[item.code] = number
            entered.append({"code": item.code, "name": item.name, "unit": item.unit, "value": text})
        try:
            value = formulas.calculate(self.formula, numbers, self.decimals)
        except formulas.FormulaError as exc:
            raise ValidationError(f"The value cannot be calculated: {exc}") from exc
        if not _fits(value):
            raise ValidationError("The calculated result is too large to record.")
        return value, entered

    def record(self, method):
        """The calculation as applied, frozen on the observation and in its audit event."""
        return {
            "method": method.code,
            "revision": method.revision,
            "formula": self.formula,
            "unit": self.unit,
            "decimals": self.decimals,
        }


@dataclass(frozen=True)
class Method:
    code: str
    revision: int
    requires_batch: bool
    qc_checks: tuple
    requires_equipment: bool = False
    requires_reagent: bool = False
    calculation: Calculation | None = None
    file_import: file_imports.FileImport | None = None
    plate_count: plate_counts.PlateCount | None = None

    def check(self, code):
        for check in self.qc_checks:
            if check.code == code:
                return check
        raise ValidationError("This QC check is not defined by the batch method revision.")


@dataclass(frozen=True)
class Requirement:
    source: str
    test_code: str
    name: str
    unit: str
    lower: Decimal | None
    upper: Decimal | None
    replicates: int
    reporting_decimals: int | None
    replicate_limits: bool
    max_retests: int
    method: Method
    result_type: str = NUMERIC
    lower_inclusive: bool = True
    upper_inclusive: bool = True
    expected_result: str = ""  # qualitative only: conforms, absent or present
    criterion: str = ""  # qualitative only: the approved criterion wording
    # An acceptance table in stages: of a numeric result, or of a qualitative result expected to
    # conform whose units each conform or not (``stages.by_outcome``).
    stages: stage_tests.Table | None = None
    # The laboratory's expanded uncertainty with the decision rule it is used with, on a numeric
    # line that states it (``oq.test-requirement/7``); None judges against the limits as stated.
    decision: decision_rules.DecisionRule | None = None
    unit_plan: sample_units.Plan | None = None
    per_container: bool = False
    # Mass variation: the assay result A the units are judged with, bound by testing
    # (``with_assay``); never part of the frozen requirement.
    assay: Decimal | None = field(default=None, compare=False)

    @property
    def is_qualitative(self):
        return self.result_type == QUALITATIVE

    @property
    def is_guarded(self):
        """Whether results are judged against limits moved inside by a guard band."""
        return self.decision is not None and self.decision.guarded

    @property
    def is_non_binary(self):
        """Whether each result is also stated as a pass, a conditional pass, a conditional fail
        or a fail (``decision_rules.NON_BINARY``)."""
        return self.decision is not None and self.decision.non_binary

    @property
    def acceptance_limits(self):
        """(lower, upper) a result is judged against: the limits as stated or, for guarded
        acceptance, each moved inside by the guard band. Each includes its boundary as the limit
        does."""
        if self.decision is None:
            return self.lower, self.upper
        return self.decision.limits(self.lower, self.upper)

    def stated(self, reading):
        """The non-binary statement of one value or reading. A reading less than X is stated as
        X against an upper limit (its true value is lower, so the statement is never better
        than it could be); against a lower limit it cannot be shown to conform and is a fail."""
        reading = _as_reading(reading)
        if reading.qualifier == LESS_THAN:
            if self.lower is not None:
                return decision_rules.FAIL
            # As ``conforms`` judges it: "<X" lies below X, so X at an upper limit that excludes
            # its boundary still conforms.
            return self.decision.statement(reading.value, None, self.upper, True, True)
        return self.decision.statement(
            reading.value, self.lower, self.upper, self.lower_inclusive, self.upper_inclusive
        )

    def statement(self, readings):
        """Under a non-binary rule, the statement of the result these replicates give: the least
        favourable of the reportable value's and, where the line judges every replicate, each
        replicate's; with a replicate less than a value, of every replicate. A pass or a
        conditional pass exactly when ``evaluate`` finds the result conforms. None for any other
        line."""
        if not self.is_non_binary:
            return None
        readings = [_as_reading(r) for r in readings]
        if any(r.qualifier == LESS_THAN for r in readings):
            return decision_rules.worst(self.stated(r) for r in readings)
        _, reportable, _, _ = self.evaluate(readings)
        found = [self.stated(reportable)]
        if self.replicate_limits:
            found += [self.stated(r) for r in readings]
        return decision_rules.worst(found)

    @property
    def is_staged(self):
        return self.stages is not None

    @property
    def is_mass_variation(self):
        """Whether the units are masses judged with the assay result of another line."""
        return self.is_staged and self.stages.by_mass

    @property
    def assay_code(self):
        """Mass variation: the test code of the line whose result is A ("" otherwise)."""
        return self.stages.mass.assay if self.is_mass_variation else ""

    @property
    def reading_unit(self):
        """The unit each replicate is recorded in: the masses' unit for mass variation, the
        result's unit otherwise."""
        return self.stages.mass.unit if self.is_mass_variation else self.unit

    def with_assay(self, value):
        """This requirement with the assay result A bound (mass variation only)."""
        if not self.is_mass_variation:
            return self
        return dataclasses.replace(self, assay=value)

    def _judged(self, reading):
        """A unit as the acceptance table judges it: its value or, for a table of units that
        conform, whether it shows the expected outcome."""
        reading = _as_reading(reading)
        if self.stages.by_outcome:
            return reading.outcome == self.expected_result
        return reading.value

    def progress(self, readings):
        """What the units recorded show against the acceptance table (staged lines only)."""
        values = [self._judged(r) for r in readings]
        return self.stages.progress(values, self.reporting_decimals, self.unit, self.assay)

    def units_due(self, readings):
        """How many replicates the test needs before it can be submitted, given those recorded:
        the approved replicates, or for a line judged in stages the units of the stage reached."""
        if not self.is_staged:
            return self.replicates
        return self.progress(readings).due

    @property
    def most_units(self):
        """The most replicates the test can hold: every stage's units for a staged line."""
        return self.stages.total if self.is_staged else self.replicates

    def complete(self, readings):
        """Whether these replicates can be submitted: all of them recorded, or a stage that is
        met or the last stage judged."""
        readings = list(readings)
        if not self.is_staged:
            return len(readings) == self.replicates
        try:
            return self.progress(readings).complete
        except stage_tests.StageTableError:
            return False

    def cannot_conform(self, readings):
        """For a line judged in stages, whether the units recorded already show that the table
        cannot be met at any stage still open to them (False for any other line)."""
        if self.unit_plan:
            return self.unit_plan.outcome([_as_reading(r) for r in readings]) == "Unsatisfactory"
        if not self.is_staged:
            return False
        readings = [_as_reading(r) for r in readings]
        if self.stages.by_outcome:
            return self.stages.cannot_conform([self._judged(r) for r in readings], None)
        if any(r.value is None or r.qualifier for r in readings):
            return False
        return self.stages.cannot_conform([r.value for r in readings], self.reporting_decimals)

    @property
    def units_text(self):
        """The replicates in words, e.g. "2" or "6, up to 24 in stages"."""
        if self.unit_plan:
            return f"{self.unit_plan.n} sample units"
        if self.is_staged and self.stages.by_count:
            samples = len(self.stages.stages)
            return f"1 count for each sample, {samples} sample{'s' if samples != 1 else ''} at most"
        if self.is_staged:
            return f"{self.replicates}, up to {self.stages.total} in stages"
        return str(self.replicates)

    @property
    def calculation(self):
        """The method's approved calculation, or None when the value is entered directly."""
        return self.method.calculation

    @property
    def plate_count(self):
        """The method's approved plate count, or None when the result is not counted on plates."""
        return self.method.plate_count

    @property
    def outcomes(self):
        """The controlled (code, label) pair a qualitative reading is chosen from."""
        pair = OUTCOME_PAIRS.get(self.expected_result, ()) if self.is_qualitative else ()
        return tuple((code, OUTCOMES[code]) for code in pair)

    @property
    def expected_label(self):
        return OUTCOMES.get(self.expected_result, "")

    @property
    def acceptance(self):
        """Human-readable acceptance criterion, e.g. "95.0 to 105.0 %" or "less than 10 CFU/g"."""
        if self.unit_plan:
            return self.unit_plan.text(self.unit, self.criterion)
        if self.is_qualitative:
            expected = f"{self.criterion} (expected: {self.expected_label})"
            return f"{expected}. {self.stages.text(self.unit)}" if self.is_staged else expected
        if self.is_staged:
            return self.stages.text(self.unit)
        lower, upper = self.lower, self.upper
        inclusive = self.lower_inclusive and self.upper_inclusive
        if lower is not None and upper is not None and inclusive:
            text = f"{lower} to {upper} {self.unit}"
        else:
            parts = []
            if lower is not None:
                parts.append(f"{'at least' if self.lower_inclusive else 'more than'} {lower}")
            if upper is not None:
                parts.append(f"{'at most' if self.upper_inclusive else 'less than'} {upper}")
            text = f"{' and '.join(parts)} {self.unit}"
        if self.decision is not None:
            # e.g. "95.0 to 105.0 %; guarded acceptance, U = 0.8 % (k = 2): accepted from 95.8
            # to 104.2 %"
            decision = self.decision.text(
                lower, upper, self.lower_inclusive, self.upper_inclusive, self.unit
            )
            text = f"{text}; {decision}"
        return text

    def format_value(self, value):
        """A reportable value at the approved reporting precision (exact when there is none)."""
        if self.reporting_decimals is None:
            return plain(value)
        return str(value.quantize(Decimal(1).scaleb(-self.reporting_decimals)))

    def check_reading(self, reading):
        """Refuse a reading this requirement cannot evaluate exactly."""
        reading = _as_reading(reading)
        if self.is_qualitative:
            if reading.qualifier:
                raise ValidationError(
                    "A qualitative result cannot be reported as less than a value."
                )
            if reading.value is not None or reading.outcome not in dict(self.outcomes):
                choices = " or ".join(label for _, label in self.outcomes)
                raise ValidationError(f"Choose the observed result: {choices}.")
            return
        if reading.outcome or reading.value is None:
            raise ValidationError("Enter the observed value.")
        if reading.qualifier not in {"", LESS_THAN}:
            raise ValidationError("Unsupported result qualifier.")
        if not reading.value.is_finite():
            raise ValidationError("The observed value must be finite.")
        if reading.qualifier == LESS_THAN and reading.value <= 0:
            raise ValidationError("A less-than result needs a value greater than zero.")
        if reading.qualifier == LESS_THAN and self.is_staged:
            raise ValidationError(
                "A unit of a test judged in stages is a number; it cannot be reported as less "
                "than a value."
            )
        if self.result_type == COUNT and not _whole(reading.value):
            raise ValidationError("A count must be a whole number of zero or more.")
        if self.unit_plan and reading.value < 0:
            raise ValidationError("A sample-unit result must be zero or more.")
        if self.is_mass_variation and reading.value <= 0:
            raise ValidationError("The mass of a unit must be greater than zero.")

    def conforms(self, reading):
        """Whether one reading meets the acceptance criterion on its own.

        A less-than reading "<X" conforms only when there is no lower limit and X is within the
        upper limit; otherwise it cannot be shown to conform and is treated as not conforming.
        Under guarded acceptance the limits are the acceptance limits, each moved inside by U.
        """
        reading = _as_reading(reading)
        if self.is_qualitative:
            return reading.outcome == self.expected_result
        lower, upper = self.acceptance_limits
        if reading.qualifier == LESS_THAN:
            return lower is None and upper is not None and reading.value <= upper
        return within(reading.value, lower, upper, self.lower_inclusive, self.upper_inclusive)

    def fails_alone(self, reading, number=None):
        """Whether one reading that was never evaluated shows a failure on its own: it does not
        meet the criterion as recorded or, rounded half-up to the reporting precision as a
        reportable value is, it does not. Batch rejection, lot rejection and a test recorded as
        not completed judge unsubmitted readings with it, so rounding never hides a failure
        that submission would have found."""
        reading = _as_reading(reading)
        if self.unit_plan:
            return self.cannot_conform([reading])
        if self.is_staged and self.stages.by_outcome:
            return self.stages.fails_alone(self._judged(reading), None)
        if self.is_staged and not reading.qualifier and reading.value is not None:
            # ``number``: the replicate, which is the sample of a sampling plan.
            return self.stages.fails_alone(reading.value, self.reporting_decimals, number)
        if not self.conforms(reading):
            return True
        if self.is_qualitative or reading.qualifier == LESS_THAN or self.reporting_decimals is None:
            return False
        step = Decimal(1).scaleb(-self.reporting_decimals)
        return not self.conforms(reading.value.quantize(step, ROUND_HALF_UP))

    def _outcome_label(self, conforms):
        """The label of the expected outcome, or of the one deviating from it."""
        if conforms:
            return self.expected_label
        return OUTCOMES[next(code for code, _ in self.outcomes if code != self.expected_result)]

    def evaluate(self, readings):
        """Return (mean, reportable value, reportable text, conforms) for the current replicates.

        Numeric and count: with an approved reporting precision the mean is rounded half-up to it
        before comparison. Without one (null) the exact mean is compared; a mean that cannot be
        represented exactly in 8 decimal places is refused rather than silently rounded.
        If any replicate is a less-than reading there is no mean and no reportable value: the test
        conforms only if every replicate conforms on its own. Qualitative: no mean; conforms only
        if every replicate shows the expected outcome. A reportable value resting on an estimated
        count reads "est. " before the number.
        """
        readings = [_as_reading(r) for r in readings]
        if self.is_staged:
            return self._evaluate_stages(readings)
        if len(readings) != self.replicates:
            if self.unit_plan:
                raise ValidationError(
                    f"Record a result for each of the {self.replicates} sample units."
                )
            raise ValidationError(f"{self.replicates} replicate value(s) are required.")
        for reading in readings:
            self.check_reading(reading)
        if self.unit_plan:
            outcome = self.unit_plan.outcome(readings)
            return None, None, outcome, outcome != "Unsatisfactory"
        if self.is_qualitative:
            conforms = all(r.outcome == self.expected_result for r in readings)
            return None, None, self._outcome_label(conforms), conforms
        if any(r.qualifier == LESS_THAN for r in readings):
            conforms = all(self.conforms(r) for r in readings)
            first = readings[0]
            if all(r == first for r in readings):
                text = str(first)
            else:
                text = "; ".join(str(r) for r in readings)
            return None, None, text, conforms
        values = [r.value for r in readings]
        total = sum(values, Decimal(0))
        mean = total / len(values)
        if self.reporting_decimals is None:
            if mean * len(values) != total or -mean.as_tuple().exponent > DECIMAL_PLACES:
                raise ValidationError(
                    "The mean is not exact; an approved reporting precision is required."
                )
            reportable = mean
        else:
            reportable = mean.quantize(Decimal(1).scaleb(-self.reporting_decimals), ROUND_HALF_UP)
        conforms = self.conforms(reportable) and (
            not self.replicate_limits or all(self.conforms(v) for v in values)
        )
        stored_mean = mean.quantize(Decimal(1).scaleb(-DECIMAL_PLACES), ROUND_HALF_UP)
        text = self.format_value(reportable)
        if any(r.estimated for r in readings):
            text = plate_counts.ESTIMATED + text
        return stored_mean, reportable, text, conforms

    def _evaluate_stages(self, readings):
        """``evaluate`` for a line judged in stages: the units recorded must complete a stage that
        is met or the last stage; the reportable value is the table's result for that stage (the
        mean of its units or their acceptance value), rounded half up to the reporting precision,
        and conforms when that stage is met. A qualitative result has no value: it reads the
        expected outcome when that stage is met and the deviating one otherwise."""
        for reading in readings:
            self.check_reading(reading)
        try:
            progress = self.progress(readings)
        except stage_tests.StageTableError as exc:
            raise ValidationError(str(exc)) from exc
        if not progress.complete and self.is_mass_variation and self.assay is None:
            raise ValidationError(
                f"The content of each unit is estimated from the assay result A of "
                f"{self.assay_code}, which is not known yet."
            )
        if not progress.complete and self.stages.by_count:
            raise ValidationError(
                f"Sample {progress.reached - 1} of the sampling plan neither accepts nor rejects: "
                f"inspect sample {progress.reached} and record its count."
                if progress.recorded
                else "Record the count of the first sample."
            )
        if not progress.complete:
            stage = progress.reached
            raise ValidationError(
                f"{progress.due} units are required: stage {stage} of the acceptance table is not "
                "complete."
                if stage == 1 or progress.recorded > self.stages.totals[stage - 2]
                else f"Stage {stage - 1} of the acceptance table is not met: test the units of "
                f"stage {stage} ({progress.due} units in all)."
            )
        if self.stages.by_outcome:
            # The result is the line's outcome: the expected one when the stage decided is met.
            return None, None, self._outcome_label(progress.conforms), progress.conforms
        if self.stages.by_count:
            # The result is the count found in every sample inspected; there is no mean.
            found = progress.value
            return None, found, self.format_value(found), progress.conforms
        if self.is_mass_variation:
            # The mean of the contents estimated from the masses is A itself.
            stored_mean = self.assay.quantize(Decimal(1).scaleb(-DECIMAL_PLACES), ROUND_HALF_UP)
        else:
            values = [r.value for r in readings]
            mean = sum(values, Decimal(0)) / len(values)
            stored_mean = mean.quantize(Decimal(1).scaleb(-DECIMAL_PLACES), ROUND_HALF_UP)
        reportable = progress.value
        if not _fits(reportable):
            # An acceptance value can exceed its units (k s); it must still fit the stored column.
            raise ValidationError(
                f"The {self.stages.quantity} of these units is too large to be stored; check "
                "the values recorded."
            )
        return stored_mean, reportable, self.format_value(reportable), progress.conforms


def _exact_keys(data, keys, label):
    if set(data) != keys:
        unknown = sorted(set(data) - keys)
        missing = sorted(keys - set(data))
        raise ValidationError(f"{label} keys differ (unknown {unknown}, missing {missing}).")


def _calculation(data):
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValidationError("Method calculation is invalid.")
    _exact_keys(data, CALCULATION_KEYS, "Calculation")
    formula = data["formula"]
    if not isinstance(formula, str) or not 1 <= len(formula) <= formulas.MAX_LENGTH:
        raise ValidationError("Calculation formula is required.")
    try:
        parsed = formulas.parse(formula)
    except formulas.FormulaError as exc:
        raise ValidationError(f"Calculation formula is invalid: {exc}") from exc
    items = data["inputs"]
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_INPUTS:
        raise ValidationError(f"A calculation has 1 to {MAX_INPUTS} inputs.")
    inputs = []
    for item in items:
        if not isinstance(item, dict):
            raise ValidationError("Calculation input definition is invalid.")
        _exact_keys(item, INPUT_KEYS, "Calculation input")
        if not formulas.is_name(item["code"]):
            raise ValidationError("Calculation input code is invalid.")
        inputs.append(
            CalculationInput(
                item["code"],
                _text(item, "name", "Calculation input name", 160),
                _text(item, "unit", "Calculation input unit", 24),
            )
        )
    codes = [i.code for i in inputs]
    if len(set(codes)) != len(codes):
        raise ValidationError("Calculation input codes must be unique.")
    if parsed.names != set(codes):
        raise ValidationError("The calculation formula must use exactly its input codes.")
    decimals = data["decimals"]
    if not isinstance(decimals, int) or isinstance(decimals, bool) or not 0 <= decimals <= 8:
        raise ValidationError("Calculation decimals must be an integer from 0 to 8.")
    return Calculation(
        formula, tuple(inputs), _text(data, "unit", "Calculation unit", 40), decimals
    )


def _file_import(data, calculation):
    fields = [i.code for i in calculation.inputs] if calculation else [file_imports.VALUE]
    problems = file_imports.problems(data, fields)
    if problems:
        raise ValidationError("Method file import is invalid: " + " ".join(problems))
    return file_imports.parse(data)


def _plate_count(data, calculation):
    if calculation is not None:
        raise ValidationError("A method that counts plates has no calculation.")
    try:
        return plate_counts.parse(data)
    except plate_counts.PlateCountError as exc:
        raise ValidationError(f"Method plate count is invalid: {exc}") from exc


def parse_method(data):
    """Parse a four-key method (as frozen before resource checks), a seven-key method or an
    eight-key method (a seven-key method that reads an instrument file or counts plates)."""
    if not isinstance(data, dict):
        raise ValidationError("Method snapshot is missing.")
    reads_file = set(data) == METHOD_KEYS_V4
    counts_plates = set(data) == METHOD_KEYS_V5
    extended = reads_file or counts_plates or set(data) == METHOD_KEYS_V3
    if not extended:
        _exact_keys(data, METHOD_KEYS, "Method")
    revision = data.get("revision")
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        raise ValidationError("Method revision must be a positive integer.")
    checks = data.get("qc_checks", [])
    if not isinstance(checks, list) or not isinstance(data.get("requires_batch"), bool):
        raise ValidationError("Method QC definition is invalid.")
    parsed = []
    for item in checks:
        if not isinstance(item, dict):
            raise ValidationError("QC check definition is invalid.")
        _exact_keys(item, QC_KEYS, "QC check")
        code = _text(item, "code", "QC check code", 40)
        lower, upper = _limits(item, f"QC check {code}")
        parsed.append(
            QCCheck(
                code,
                _text(item, "name", "QC check name"),
                _text(item, "unit", "Unit", 40),
                lower,
                upper,
            )
        )
    if len({c.code for c in parsed}) != len(parsed):
        raise ValidationError("QC check codes must be unique.")
    if data["requires_batch"] and not parsed:
        raise ValidationError("A batch method needs at least one QC check.")
    extra = {}
    if extended:
        extra = {
            "requires_equipment": _bool(data, "requires_equipment"),
            "requires_reagent": _bool(data, "requires_reagent"),
            "calculation": _calculation(data["calculation"]),
        }
    if reads_file:
        extra["file_import"] = _file_import(data["file_import"], extra["calculation"])
    if counts_plates:
        extra["plate_count"] = _plate_count(data["plate_count"], extra["calculation"])
    return Method(
        _text(data, "code", "Method code", 80),
        revision,
        data["requires_batch"],
        tuple(parsed),
        **extra,
    )


def _bool(data, key):
    value = data.get(key)
    if not isinstance(value, bool):
        raise ValidationError(f"{key} must be true or false.")
    return value


def _shape_v1(data):
    _exact_keys(data, REQUIREMENT_KEYS, "Requirement")
    if data["result_type"] != NUMERIC:
        raise ValidationError("Only numeric results are supported by this testing contract.")
    if data["bounds"] != "inclusive":
        raise ValidationError("Only inclusive specification limits are supported.")
    lower, upper = _limits(data, "Specification")
    return {"result_type": NUMERIC, "lower": lower, "upper": upper}


def _shape_v2(data, staged=False):
    """The result type, limits and expected outcome of a requirement. ``staged``: the line is
    judged by an acceptance table, which judges its replicates (``_stages``)."""
    _exact_keys(data, REQUIREMENT_KEYS_V2, "Requirement")
    result_type = data["result_type"]
    lower_inclusive = _bool(data, "lower_inclusive")
    upper_inclusive = _bool(data, "upper_inclusive")
    expected, criterion = data["expected_result"], data["criterion"]
    if result_type in (NUMERIC, COUNT):
        lower, upper = _limits(data, "Specification")
        if lower is not None and lower == upper and not (lower_inclusive and upper_inclusive):
            raise ValidationError("Equal specification limits must both be inclusive.")
        if result_type == COUNT and any(
            limit is not None and not _whole(limit) for limit in (lower, upper)
        ):
            raise ValidationError("Count limits must be whole numbers of zero or more.")
        if expected is not None or criterion != "":
            raise ValidationError(
                "A numeric or count requirement has no expected result or criterion."
            )
    elif result_type == QUALITATIVE:
        if data["unit"] != "":
            raise ValidationError("A qualitative requirement has no unit.")
        if data["lower_limit"] is not None or data["upper_limit"] is not None:
            raise ValidationError("A qualitative requirement has no numeric limits.")
        if not (lower_inclusive and upper_inclusive):
            raise ValidationError("A qualitative requirement has no exclusive limits.")
        if not isinstance(expected, str) or expected not in OUTCOME_PAIRS:
            raise ValidationError("A qualitative requirement needs an approved expected result.")
        if data["reporting_decimals"] is not None or (
            data["replicate_limits"] is not True and not staged
        ):
            raise ValidationError(
                "A qualitative requirement has no rounding and judges every replicate."
            )
        lower = upper = None
        criterion = _text(data, "criterion", "Acceptance criterion")
    else:
        raise ValidationError("Unsupported result type.")
    return {
        "result_type": result_type,
        "lower": lower,
        "upper": upper,
        "lower_inclusive": lower_inclusive,
        "upper_inclusive": upper_inclusive,
        "expected_result": expected or "",
        "criterion": criterion,
    }


def _stages(data, shape):
    """The acceptance table of an ``oq.test-requirement/6`` line, checked against the line."""
    try:
        table = stage_tests.parse(data["stages"])
    except stage_tests.StageTableError as exc:
        raise ValidationError(f"The acceptance table is invalid: {exc}") from exc
    if table.by_outcome:
        if shape["result_type"] != QUALITATIVE or shape["expected_result"] != "conforms":
            raise ValidationError(
                "A table of units that conform judges a qualitative result expected to conform."
            )
        if data["replicates"] != table.stages[0].units or data["replicate_limits"] is not False:
            raise ValidationError(
                "A result judged in stages takes the units of its first stage as its "
                "replicates, judged by the table only."
            )
        return table
    if table.by_count:
        if shape["result_type"] != COUNT or data["unit"] != stage_tests.COUNT_UNIT:
            raise ValidationError(
                "A plan of sampling by attributes judges a count in the unit "
                f"{stage_tests.COUNT_UNIT}."
            )
        if data["reporting_decimals"] is not None:
            raise ValidationError("A count judged by a sampling plan is not rounded.")
        if data["replicates"] != 1 or data["replicate_limits"] is not False:
            raise ValidationError(
                "A count judged by a sampling plan is recorded once for each sample, judged by "
                "the plan only."
            )
        final = table.final
        if (
            shape["lower"] is not None
            or shape["upper"] != final.outside
            or not shape["upper_inclusive"]
        ):
            raise ValidationError(
                "The upper limit of a count judged by a sampling plan is the accept number of "
                "its last sample, with no lower limit."
            )
        return table
    if shape["result_type"] != NUMERIC:
        raise ValidationError("Only a numeric result is judged in stages by this table.")
    if data["reporting_decimals"] is None:
        raise ValidationError("A result judged in stages needs a reporting precision.")
    if data["replicates"] != table.stages[0].units or data["replicate_limits"] is not False:
        raise ValidationError(
            "A result judged in stages takes the units of its first stage as its replicates, "
            "judged by the table only."
        )
    if table.by_mass:
        if data["unit"] not in stage_tests.PERCENT_UNITS:
            raise ValidationError(
                "The acceptance value of mass variation is in "
                + " or ".join(stage_tests.PERCENT_UNITS)
                + "."
            )
        if table.mass.assay == data["test_code"]:
            raise ValidationError("The assay result A comes from another line.")
    if data["reporting_decimals"] < table.least_decimals:
        raise ValidationError(
            f"The acceptance value is rounded to at least {table.least_decimals} decimal "
            f"place{'s' if table.least_decimals != 1 else ''}, as L1 states it."
        )
    final = table.final
    if not (shape["lower_inclusive"] and shape["upper_inclusive"]) or (
        shape["lower"],
        shape["upper"],
    ) != (final.lower, final.upper):
        raise ValidationError(
            f"The limits of a result judged in stages are those of the {table.quantity} at its "
            "last stage."
        )
    return table


def _decision(data, shape):
    """The decision rule of an ``oq.test-requirement/7`` line, checked against the line."""
    if shape["result_type"] != NUMERIC:
        raise ValidationError(
            "Only a numeric result states a measurement uncertainty and a decision rule."
        )
    try:
        rule = decision_rules.parse(data["decision_rule"])
    except decision_rules.DecisionRuleError as exc:
        raise ValidationError(f"The decision rule is invalid: {exc}") from exc
    if (
        problem := decision_rules.zone_problem(
            rule, shape["lower"], shape["upper"], shape["lower_inclusive"], shape["upper_inclusive"]
        )
        or decision_rules.precision_problem(rule, data["reporting_decimals"])
        or decision_rules.band_problem(rule, data["reporting_decimals"])
    ):
        raise ValidationError(problem)
    return rule


def parse_requirement(data):
    schema = data.get("schema") if isinstance(data, dict) else None
    planned = schema == SCHEMA_V9
    if planned:
        data = data.copy()
        plan_data = data.pop("unit_plan", None)
        schema = data["schema"] = data.pop("result_schema", None)
        if schema not in (SCHEMA_V2, SCHEMA_V3, SCHEMA_V4, SCHEMA_V5):
            raise ValidationError("Unsupported sample-unit result schema.")
    per_container = schema == SCHEMA_V8
    if per_container:
        # Unwrap once, then validate the entire original result shape with all its exact keys.
        data = data.copy()
        if data.pop("per_container", None) is not True:
            raise ValidationError(
                "Unsupported test-requirement payload. "
                "A container requirement must set per_container to true."
            )
        schema = data["schema"] = data.pop("result_schema", None)
    stages = None
    if schema == SCHEMA:
        shape = _shape_v1(data)
    elif schema in (SCHEMA_V2, SCHEMA_V3, SCHEMA_V4, SCHEMA_V5):
        shape = _shape_v2(data)
    elif schema == SCHEMA_V6:
        _exact_keys(data, REQUIREMENT_KEYS_V6, "Requirement")
        shape = _shape_v2(
            {key: value for key, value in data.items() if key != "stages"}, staged=True
        )
    elif schema == SCHEMA_V7:
        _exact_keys(data, REQUIREMENT_KEYS_V7, "Requirement")
        shape = _shape_v2({key: value for key, value in data.items() if key != "decision_rule"})
    else:
        raise ValidationError("Unsupported test-requirement payload.")
    method_keys = {
        SCHEMA_V3: METHOD_KEYS_V3,
        SCHEMA_V4: METHOD_KEYS_V4,
        SCHEMA_V5: METHOD_KEYS_V5,
    }.get(schema, METHOD_KEYS)
    if isinstance(data.get("method"), dict):
        if schema == SCHEMA_V6:
            # A line judged in stages takes any method shape but one that counts plates.
            if set(data["method"]) not in (METHOD_KEYS, METHOD_KEYS_V3, METHOD_KEYS_V4):
                raise ValidationError(
                    "A result judged in stages is not counted on plates or in tubes."
                )
        elif schema == SCHEMA_V7:
            # So does a line that states its measurement uncertainty.
            if set(data["method"]) not in (METHOD_KEYS, METHOD_KEYS_V3, METHOD_KEYS_V4):
                raise ValidationError(
                    "A result counted on plates or in tubes states no measurement uncertainty "
                    "or decision rule."
                )
        else:
            _exact_keys(data["method"], method_keys, f"Method of {schema}")
    integers = {}
    for key, low, high in [
        ("replicates", 1, 10),
        ("reporting_decimals", 0, 8),
        ("max_retests", 0, 3),
    ]:
        value = data.get(key)
        if key == "reporting_decimals" and value is None:
            integers[key] = None  # approved "no rounding": compare the exact value
            continue
        if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
            raise ValidationError(f"{key} must be an integer from {low} to {high}.")
        integers[key] = value
    replicate_limits = _bool(data, "replicate_limits")
    unit = "" if shape["result_type"] == QUALITATIVE else _text(data, "unit", "Unit", 40)
    method = parse_method(data.get("method"))
    if schema == SCHEMA_V6:
        stages = _stages(data, shape)
    decision = _decision(data, shape) if schema == SCHEMA_V7 else None
    calculation = method.calculation
    # Mass variation calculates each unit's mass (gross less shell), not its result.
    recorded = stages.mass.unit if stages is not None and stages.by_mass else unit
    if calculation is not None and (
        shape["result_type"] != NUMERIC or recorded != calculation.unit
    ):
        raise ValidationError(
            f"A calculated result must be numeric in the calculation's unit ({calculation.unit})."
            if stages is None or not stages.by_mass
            else f"The masses of mass variation are in {recorded}; the method calculates in "
            f"{calculation.unit}."
        )
    procedure = method.plate_count
    if procedure is not None and procedure.mpn:
        if shape["result_type"] != NUMERIC or unit not in plate_counts.MPN_UNITS:
            raise ValidationError(
                "A most probable number must be numeric in "
                + " or ".join(plate_counts.MPN_UNITS)
                + "."
            )
    elif procedure is not None and (
        shape["result_type"] != COUNT or unit not in plate_counts.UNITS
    ):
        raise ValidationError(
            "A result counted on plates must be a count in " + " or ".join(plate_counts.UNITS) + "."
        )
    plan = None
    if planned:
        plan = sample_units.validate(
            plan_data,
            kind=shape["result_type"],
            expected=shape["expected_result"],
            unit=unit,
            lower=shape["lower"],
            upper=shape["upper"],
            inclusive=shape["lower_inclusive"] and shape["upper_inclusive"],
            replicates=integers["replicates"],
            rounding=integers["reporting_decimals"],
            incompatible=not replicate_limits
            or (shape["result_type"] == NUMERIC and not (procedure and procedure.mpn)),
        )
        # The existing immutable observation slots number units, one reading per slot.
        integers["replicates"] = plan.n
    return Requirement(
        unit_plan=plan,
        stages=stages,
        per_container=per_container,
        decision=decision,
        source=_text(data, "source", "Specification source", 160),
        test_code=_text(data, "test_code", "Test code", 80),
        name=_text(data, "name", "Test name"),
        unit=unit,
        replicate_limits=replicate_limits,
        method=method,
        **shape,
        **integers,
    )


def provider():
    path = getattr(settings, "ANALYTICAL_REQUIREMENT_PROVIDER", "")
    if not path:
        raise ImproperlyConfigured("No approved test-requirement provider is configured.")
    return import_string(path)()


def require_additional_rules(lot):
    """Raise unless every rule set version that applies to the lot in addition to its own is
    still in force. The requirement provider knows them (``require_additional_rules(lot)``);
    a provider without that door applies none."""
    try:
        check = getattr(provider(), "require_additional_rules", None)
    except ImproperlyConfigured:
        return
    if check is not None:
        check(lot)


def inspection_refusal(test):
    """A count chosen by lot size stops if its provider reports a changed receipt."""
    stages = test.requirement.get("stages") if isinstance(test.requirement, dict) else None
    if (
        not test.lot_id
        or not isinstance(stages, dict)
        or stages.get("schema") != stage_tests.SCHEMA_V4
    ):
        return None
    try:
        check = getattr(provider(), "inspection_refusal", None)
    except ImproperlyConfigured:
        return None
    return check(test.lot_id) if check is not None else None


def sample_refusal(sample, tested):
    """Why this lot sample takes no tests now, or None. The requirement provider knows its
    receipt (``sample_refusal(sample, tested)``); a provider without that door refuses none.
    Call it under the lock on the sample's lot."""
    try:
        check = getattr(provider(), "sample_refusal", None)
    except ImproperlyConfigured:
        return None
    return check(sample, tested) if check is not None else None


def marked_assignment():
    """An optional SQL filter to avoid reading sampling records for ordinary lots."""
    from django.db.models import Value

    try:
        indicator = _batch_method(provider(), "marked_assignment")
    except ImproperlyConfigured:
        indicator = None
    return indicator() if indicator else Value(True)


def container_records(lot_ids):
    """Current individual sampling records, keyed by lot id. A marked line needs these."""
    try:
        read = getattr(provider(), "container_records", None)
    except ImproperlyConfigured:
        return {}
    return read(lot_ids) if read else {}


def sample_refusals(lot, samples, tested):
    """Same checks as sample_refusal, batched by the provider where available."""
    try:
        batch = _batch_method(provider(), "sample_refusals")
    except ImproperlyConfigured:
        batch = None
    if batch:
        return batch(lot, samples, tested)
    return {s.pk: sample_refusal(s, s.pk in tested) for s in samples}


def samples_out_of_testing(lot):
    """Ids of the lot's samples that answer for nothing in its testing (rejected on receipt)."""
    try:
        found = getattr(provider(), "samples_out_of_testing", None)
    except ImproperlyConfigured:
        return set()
    return set(found(lot)) if found is not None else set()


def resolve(lot):
    """Return ({test_code: payload}, hold reasons). Missing or unsupported requirements hold."""
    try:
        raw = provider().requirements(lot)
    except ImproperlyConfigured as exc:
        return {}, [str(exc)]
    except RequirementHold as hold:
        return {}, hold.reasons
    return _accepted(raw)


def _batch_method(adapter, name):
    # Opt in on the concrete class. An existing subclass may override the single-lot read.
    if name in vars(type(adapter)):
        method = getattr(adapter, name, None)
        if callable(method):
            return method
    return None


def resolve_by_lot(lots):
    """The accepted payloads from ``resolve``, keyed by lot ID, for the read-only queue."""
    try:
        batch = _batch_method(provider(), "requirements_by_lot")
    except ImproperlyConfigured:
        return {lot.pk: {} for lot in lots}
    if batch is None:
        return {lot.pk: resolve(lot)[0] for lot in lots}
    raw = batch(lots)
    return {lot.pk: _accepted(raw[lot.pk])[0] for lot in lots}


def stability_pulls():
    """The configured source of stability pulls (settings.ANALYTICAL_STABILITY_PULLS); without
    one, no pull is tested here."""
    path = getattr(settings, "ANALYTICAL_STABILITY_PULLS", "")
    if not path:
        raise ValidationError("Stability testing is not configured; pulls are not tested here.")
    return import_string(path)()


def reassessments():
    """The configured source of reassessments of released lots
    (settings.ANALYTICAL_REASSESSMENTS); without one, no reassessment is tested here."""
    path = getattr(settings, "ANALYTICAL_REASSESSMENTS", "")
    if not path:
        raise ValidationError(
            "Reassessment testing is not configured; reassessments are not tested here."
        )
    return import_string(path)()


def cleaning_samples():
    """The configured source of cleaning verification samples
    (settings.ANALYTICAL_CLEANING_SAMPLES); without one, no cleaning sample is tested here."""
    path = getattr(settings, "ANALYTICAL_CLEANING_SAMPLES", "")
    if not path:
        raise ValidationError(
            "Cleaning verification is not configured; cleaning samples are not tested here."
        )
    return import_string(path)()


def detached_source(field):
    """The source of what a test names instead of a lot (``AnalyticalTest.subject_field``)."""
    return {
        "pull": stability_pulls,
        "reassessment": reassessments,
        "cleaning_sample": cleaning_samples,
    }[field]()


INDIVIDUAL_ONLY = (
    "This test requires a result for each sampled container. A single pull or reassessment "
    "sample cannot supply individual container evidence."
)


def _resolve_detached(source, subject):
    try:
        raw = source().requirements(subject)
    except ValidationError as exc:
        return {}, list(exc.messages)
    except RequirementHold as hold:
        return {}, hold.reasons
    accepted, problems = _accepted(raw)
    marked = [code for code, payload in accepted.items() if payload.get("per_container")]
    if marked:
        return {}, [*problems, *(f"{code}: {INDIVIDUAL_ONLY}" for code in marked)]
    return accepted, problems


def resolve_pull(pull):
    """``resolve`` for a stability pull: ({test_code: payload}, hold reasons) for the tests of
    its time point, each with the acceptance criterion of the protocol's specification."""
    return _resolve_detached(stability_pulls, pull)


def resolve_reassessment(reassessment):
    """``resolve`` for the reassessment of a released lot: ({test_code: payload}, hold
    reasons) for the required tests of the specifications in force for the lot."""
    return _resolve_detached(reassessments, reassessment)


def resolve_cleaning_sample(sample):
    """``resolve`` for a sample taken after cleaning: ({test_code: payload}, hold reasons) for
    the residues of its location, each with the method version and limit of the approved plan
    version."""
    return _resolve_detached(cleaning_samples, sample)


def assay_problem(spec, specs):
    """Why a line of mass variation cannot be tested with these requirements ({code:
    Requirement}), or "": the line its result A comes from must be among them, numeric, not
    judged in stages, in the same unit."""
    if not spec.is_mass_variation:
        return ""
    code = spec.assay_code
    assay = specs.get(code)
    if assay is None:
        return f"its assay result A comes from {code}, which is not among the requirements."
    if assay.per_container != spec.per_container:
        return f"this line and its assay {code} must use the same sample."
    if assay.result_type != NUMERIC or assay.is_staged or assay.unit != spec.unit:
        return (
            f"its assay result A comes from {code}, which is not a numeric result in "
            f"{spec.unit} judged on its replicates."
        )
    return ""


def _accepted(raw):
    """Split provider payloads into the ones testing can execute and the reasons for the rest.
    A line of mass variation whose assay line is not accepted with it is held too."""
    accepted, reasons = {}, []
    for code, payload in raw.items():
        if payload is None:
            reasons.append(f"No approved specification is available for {code}.")
            continue
        try:
            spec = parse_requirement(payload)
        except ValidationError as exc:
            reasons.append(f"Requirement for {code} is held: {' '.join(exc.messages)}")
            continue
        if spec.test_code != code:
            reasons.append(f"Requirement for {code} is held: test code mismatch.")
            continue
        accepted[code] = payload
    specs = {code: parse_requirement(payload) for code, payload in accepted.items()}
    for code, spec in specs.items():
        if problem := assay_problem(spec, specs):
            reasons.append(f"Requirement for {code} is held: {problem}")
            del accepted[code]
    return accepted, reasons


def batch_methods():
    """Approved batch-method payloads by code; invalid or unavailable methods are omitted."""
    try:
        methods = provider().methods()
    except ImproperlyConfigured:
        return {}
    accepted = {}
    for payload in methods:
        try:
            method = parse_method(payload)
        except ValidationError:
            continue
        if method.requires_batch:
            accepted[method.code] = payload
    return accepted


class WorkRefused(ValidationError):
    """The bench refused the analyst or a selected resource.

    ``refusals`` is ``[{"subject": str, "reasons": [str, ...]}, ...]``; the messages are
    ``"<subject>: <reason>"``.
    """

    def __init__(self, refusals):
        self.refusals = [
            {"subject": str(item["subject"]), "reasons": [str(r) for r in item["reasons"]]}
            for item in refusals
        ]
        messages = [f"{r['subject']}: {reason}" for r in self.refusals for reason in r["reasons"]]
        super().__init__(messages or ["The bench refused this work."])


def bench():
    """The configured bench (settings.ANALYTICAL_BENCH); without one, entries are held."""
    path = getattr(settings, "ANALYTICAL_BENCH", "")
    if not path:
        raise ValidationError("No bench check is configured; results are held.")
    return import_string(path)()


def reviewers():
    """The configured reviewer check (settings.ANALYTICAL_REVIEWERS), or None."""
    path = getattr(settings, "ANALYTICAL_REVIEWERS", "")
    return import_string(path)() if path else None


CONTRACT = "contract"
CONTRACT_KEYS = {"laboratory", "approval", "report"}


def contract_source(evidence):
    """The contract laboratory evidence frozen on an observation, or None for bench work.

    ``{"laboratory": {...}, "approval": {...}, "report": {"number", "date"}, ...}``.
    """
    source = evidence.get(CONTRACT) if isinstance(evidence, dict) else None
    if not isinstance(source, dict) or not CONTRACT_KEYS <= set(source):
        return None
    if not all(isinstance(source[key], dict) for key in CONTRACT_KEYS):
        return None
    return source


def reported_source(observations):
    """The contract laboratory evidence when every one of a test's current observations was
    reported by a contract laboratory, otherwise None. A test never mixes the two origins."""
    sources = [contract_source(o.eligibility) for o in observations]
    if not sources or any(source is None for source in sources):
        return None
    return sources[0]


NO_RELIANCE = {"standing": {}, "accepted": {}, "blockers": [], "author_ids": []}


def _supplier_source():
    path = getattr(settings, "ANALYTICAL_SUPPLIER_RESULTS", "")
    return import_string(path)() if path else None


def supplier_results(lot):
    """Supplier certificate results accepted in place of a test of the lot.

    ``{"standing": {test_code: label}, "accepted": {test_code: evidence}, "blockers": [...],
    "author_ids": [...]}`` from settings.ANALYTICAL_SUPPLIER_RESULTS. ``accepted`` holds signed
    acceptances that still stand; ``standing`` also names proposals awaiting a signature.
    Without a configured source nothing is relied on.
    """
    source = _supplier_source()
    if source is None:
        return {key: type(value)() for key, value in NO_RELIANCE.items()}
    return source.lot(lot)


def supplier_standing(lot):
    """{test_code: label} of the lot's requirements a supplier's result is proposed or accepted
    for; a test of such a requirement takes no result until that is withdrawn."""
    source = _supplier_source()
    return {} if source is None else source.standing(lot)


def supplier_standing_by_lot(lot_ids):
    """{(lot id, test_code): label} for a page of tests."""
    source = _supplier_source()
    return {} if source is None else source.standing_by_lot(lot_ids)


def supplier_results_by_lot(lots, current):
    """Standing codes and accepted evidence from ``supplier_results`` keyed by lot ID.

    The optional bulk reader receives the current requirement hashes by lot and test code.
    Other sources keep supplying the same evidence through ``lot``.
    """
    batch = _batch_method(_supplier_source(), "lot_answers_by_lot")
    if batch is not None:
        return batch(lots, current)
    return {lot.pk: supplier_results(lot) for lot in lots}


def bench_resources(evidence):
    """(equipment, reagents) labels recorded in frozen bench evidence; tolerant of older rows."""
    evidence = evidence if isinstance(evidence, dict) else {}

    def labels(key, name):
        items = evidence.get(key)
        if not isinstance(items, list):
            return []
        found = []
        for item in items:
            if isinstance(item, dict):
                found.append(str(item.get(name) or f"#{item.get('id', '?')}"))
        return found

    return labels("equipment", "asset_id"), labels("reagents", "identifier")
