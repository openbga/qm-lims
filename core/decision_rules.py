"""The decision rule of a numeric specification line, with the laboratory's expanded uncertainty.

Shared by the catalog, which checks the rule of a line before its version is approved, and by
testing, which judges results by it. A line that states none is judged as it always was: a result
conforms when it lies within the specification's limits.

A line may state the expanded measurement uncertainty U that the laboratory evaluated for the
test at the specification limits, in the line's unit, with its coverage factor k and the record
where it was evaluated (``basis``). It is frozen with the line as ``decision_rule``:
``{"rule", "uncertainty", "coverage_factor", "basis"}``, the numbers as exact decimal strings,
and, for a rule whose guard band is not U itself, also ``multiplier`` (r) and ``guard_band`` (w).
Three rules are offered, as ILAC-G8:09/2019 (4.2.1 to 4.2.3, 5.2) and JCGM 106:2012 (8.3.2) name
them:

- ``simple``, simple acceptance: the acceptance limits are the specification's limits (no guard
  band). U is stated beside the limits and does not move them.
- ``guarded``, guarded acceptance (a binary statement with a guard band): each limit is moved
  inside the specification by the guard band w, so a result conforms only when it lies at least w
  inside every limit. Each acceptance limit includes its boundary when the specification's limit
  does.
- ``non_binary``, a non-binary statement with a guard band: a result conforms as the
  specification's limits state, as under simple acceptance, and is stated as a pass (at least w
  inside every limit), a conditional pass (within the limits, less than w inside one), a
  conditional fail (outside a limit by at most w) or a fail (outside a limit by more than w).

The guard band is w = r U, with the multiplier r stated on the line (1 when it states none;
greater than 0 and at most 3, to two decimal places). On a line whose results are rounded, w is
r U rounded up to that precision, so that the limits it draws are values a rounded result can
take and the band is never narrower than r U; a line compared exactly takes r U exactly.

The software evaluates no uncertainty: U is entered from the laboratory's own evaluation. Choices
of this product, not of the sources: the acceptance limits and the statement apply wherever the
line's limits do (the reportable value after its rounding half up and, where the line judges
every replicate, each replicate, and a result recorded as less than a value), a rule with a guard
band that leaves no result that could pass between two limits is refused (in the catalog also
when no value at the precision results are rounded to could pass, as for a line without a guard
band), only a numeric line that is not judged in stages and not counted on plates or in tubes
states a rule, and under a rule with a guard band U has no more decimals than the results are
rounded to. Guarded rejection (a guard band outside the limits, which accepts results beyond
them) is not offered: a result outside the specification never conforms.
"""

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, InvalidOperation

SIMPLE, GUARDED, NON_BINARY = "simple", "guarded", "non_binary"
RULES = {
    SIMPLE: "Simple acceptance",
    GUARDED: "Guarded acceptance",
    NON_BINARY: "Non-binary statement",
}
KEYS = frozenset({"rule", "uncertainty", "coverage_factor", "basis"})
BAND_KEYS = KEYS | {"multiplier", "guard_band"}
MAX_BASIS = 200
LOWEST_K, HIGHEST_K = Decimal(1), Decimal(10)
HIGHEST_R = Decimal(3)
DECIMAL_PLACES, MAX_DIGITS = 8, 20
K_DECIMAL_PLACES = 3
R_DECIMAL_PLACES = 2
ONE = Decimal(1)

# Statements of conformity under a non-binary rule (ILAC-G8:09/2019 4.2.3), best first.
PASS, CONDITIONAL_PASS, CONDITIONAL_FAIL, FAIL = (
    "pass",
    "conditional_pass",
    "conditional_fail",
    "fail",
)
STATEMENTS = {
    PASS: "Pass",
    CONDITIONAL_PASS: "Conditional pass",
    CONDITIONAL_FAIL: "Conditional fail",
    FAIL: "Fail",
}
STATEMENT_TONES = {
    PASS: "success",
    CONDITIONAL_PASS: "warning",
    CONDITIONAL_FAIL: "danger",
    FAIL: "danger",
}
ORDER = (PASS, CONDITIONAL_PASS, CONDITIONAL_FAIL, FAIL)
CONFORMING = frozenset({PASS, CONDITIONAL_PASS})


class DecisionRuleError(ValueError):
    """A decision rule this product cannot apply exactly."""


def plain(value):
    text = format(value.normalize(), "f")
    return "0" if text in {"-0", ""} else text


def _number(value, label, places=DECIMAL_PLACES):
    if isinstance(value, Decimal):
        number = value
    elif isinstance(value, str):
        try:
            number = Decimal(value)
        except InvalidOperation as exc:
            raise DecisionRuleError(f"{label} is not a decimal.") from exc
    else:
        raise DecisionRuleError(f"{label} must be a decimal.")
    if not number.is_finite():
        raise DecisionRuleError(f"{label} must be finite.")
    _, digits, exponent = number.normalize().as_tuple()
    if -exponent > places:
        raise DecisionRuleError(f"{label} has more than {places} decimal places.")
    if len(digits) > MAX_DIGITS:
        raise DecisionRuleError(f"{label} has more than {MAX_DIGITS} digits.")
    return number


def guard_band(uncertainty, multiplier, decimals):
    """w = r U, rounded up to ``decimals`` places when results are rounded (exact otherwise)."""
    product = multiplier * uncertainty
    if decimals is None:
        return product
    step = Decimal(1).scaleb(-decimals)
    return product.quantize(step, rounding=ROUND_CEILING)


def worst(statements):
    """The least favourable of several statements (a pass when there are none)."""
    return max(statements, key=ORDER.index, default=PASS)


@dataclass(frozen=True)
class DecisionRule:
    rule: str
    uncertainty: Decimal
    coverage_factor: Decimal
    basis: str
    multiplier: Decimal = ONE
    # The guard band w; None for simple acceptance, U itself unless stated otherwise.
    band: Decimal | None = None

    def __post_init__(self):
        if self.rule != SIMPLE and self.band is None:
            object.__setattr__(self, "band", self.multiplier * self.uncertainty)
        if self.rule == SIMPLE:
            object.__setattr__(self, "band", None)

    @property
    def guarded(self):
        return self.rule == GUARDED

    @property
    def non_binary(self):
        return self.rule == NON_BINARY

    @property
    def banded(self):
        """Whether the rule draws a guard band inside the limits."""
        return self.rule != SIMPLE

    @property
    def label(self):
        return RULES[self.rule]

    @property
    def band_is_u(self):
        """Whether the guard band is U itself (r = 1, nothing rounded)."""
        return self.multiplier == ONE and self.band == self.uncertainty

    def pass_limits(self, lower, upper):
        """The limits a result passes within: each limit moved inside by the guard band (the
        specification's limits under simple acceptance)."""
        if not self.banded:
            return lower, upper
        return (
            None if lower is None else lower + self.band,
            None if upper is None else upper - self.band,
        )

    def limits(self, lower, upper):
        """The acceptance limits of a line with these specification limits: moved inside by the
        guard band under guarded acceptance, the same limits under simple acceptance and under
        a non-binary statement (which states, beside conformity, how close to a limit it is)."""
        if not self.guarded:
            return lower, upper
        return self.pass_limits(lower, upper)

    def statement(self, value, lower, upper, lower_inclusive, upper_inclusive):
        """The statement of one value under a non-binary rule (``PASS`` ... ``FAIL``). At the
        boundary of the pass zone a value passes when the specification's limit includes its
        boundary; one beyond a limit by exactly w is a conditional fail (ILAC-G8 4.2.3)."""
        band = self.band or Decimal(0)
        found = [PASS]
        if upper is not None:
            if value > upper + band:
                found.append(FAIL)
            elif value > upper or (value == upper and not upper_inclusive):
                found.append(CONDITIONAL_FAIL)
            elif value > upper - band or (value == upper - band and not upper_inclusive):
                found.append(CONDITIONAL_PASS)
        if lower is not None:
            if value < lower - band:
                found.append(FAIL)
            elif value < lower or (value == lower and not lower_inclusive):
                found.append(CONDITIONAL_FAIL)
            elif value < lower + band or (value == lower + band and not lower_inclusive):
                found.append(CONDITIONAL_PASS)
        return worst(found)

    def content(self):
        """The rule as frozen with the line: the four keys, and r and w where the guard band is
        not U itself or the statement is non-binary."""
        content = {
            "rule": self.rule,
            "uncertainty": plain(self.uncertainty),
            "coverage_factor": plain(self.coverage_factor),
            "basis": self.basis,
        }
        if self.non_binary or (self.guarded and not self.band_is_u):
            content["multiplier"] = plain(self.multiplier)
            content["guard_band"] = plain(self.band)
        return content

    def uncertainty_text(self, unit):
        """U with its unit and coverage factor, e.g. "U = 0.8 % (k = 2)"."""
        unit = f" {unit}" if unit else ""
        return f"U = {plain(self.uncertainty)}{unit} (k = {plain(self.coverage_factor)})"

    def band_text(self, unit):
        """The guard band in words, e.g. "guard band w = 1.5 U = 1.2 %", or "" under simple
        acceptance."""
        if not self.banded:
            return ""
        unit = f" {unit}" if unit else ""
        times = "U" if self.multiplier == ONE else f"{plain(self.multiplier)} U"
        exact = self.band == self.multiplier * self.uncertainty
        rounded = "" if exact else ", rounded up to the precision of the results"
        return f"guard band w = {times} = {plain(self.band)}{unit}{rounded}"

    def text(self, lower, upper, lower_inclusive, upper_inclusive, unit):
        """The rule in words after the limits, e.g. "guarded acceptance, U = 0.8 % (k = 2):
        accepted from 95.8 to 104.2 %" or "simple acceptance, U = 0.8 % (k = 2)"."""
        words = f"{self.label.lower()}, {self.uncertainty_text(unit)}"
        if not self.banded:
            return words
        if not self.band_is_u or self.non_binary:
            words = f"{words}, {self.band_text(unit)}"
        low, high = self.pass_limits(lower, upper)
        between = accepted_text(low, high, lower_inclusive, upper_inclusive, unit)
        if self.guarded:
            return f"{words}: accepted {between}"
        band = f"{plain(self.band)}{' ' + unit if unit else ''}"
        return (
            f"{words}: pass {between}; conditional pass up to the limits, conditional fail up "
            f"to {band} beyond them, fail further out"
        )


def accepted_text(lower, upper, lower_inclusive, upper_inclusive, unit):
    """Acceptance limits in words, e.g. "from 95.8 to 104.2 %" or "at most 0.42 %"."""
    unit = f" {unit}" if unit else ""
    if lower is not None and upper is not None and lower_inclusive and upper_inclusive:
        return f"from {plain(lower)} to {plain(upper)}{unit}"
    parts = []
    if lower is not None:
        parts.append(f"{'at least' if lower_inclusive else 'more than'} {plain(lower)}")
    if upper is not None:
        parts.append(f"{'at most' if upper_inclusive else 'less than'} {plain(upper)}")
    return f"{' and '.join(parts)}{unit}"


def parse(data):
    """A frozen ``decision_rule``, or DecisionRuleError. The guard band frozen with it is taken
    as frozen; ``band_problem`` checks it against the line's precision."""
    if not isinstance(data, dict) or set(data) not in (KEYS, BAND_KEYS):
        raise DecisionRuleError(
            "A decision rule states the rule, the expanded uncertainty, its coverage factor, "
            "where it was evaluated and, with a guard band other than U, its multiplier and "
            "width, and nothing else."
        )
    if set(data) == KEYS:
        if data["rule"] == NON_BINARY:
            raise DecisionRuleError("A non-binary statement states its guard band.")
        return make(data["rule"], data["uncertainty"], data["coverage_factor"], data["basis"])
    if data["rule"] not in (GUARDED, NON_BINARY):
        raise DecisionRuleError("Only a rule with a guard band states its multiplier and width.")
    # Checked at the finest precision a line rounds to: the frozen w is checked against the
    # line's own precision by ``band_problem``.
    rule = make(
        data["rule"],
        data["uncertainty"],
        data["coverage_factor"],
        data["basis"],
        data["multiplier"],
        DECIMAL_PLACES,
    )
    band = _number(data["guard_band"], "The guard band w")
    if band < rule.multiplier * rule.uncertainty:
        raise DecisionRuleError("The guard band w is narrower than r U.")
    for key, number in (("multiplier", rule.multiplier), ("guard_band", band)):
        if data[key] != plain(number):
            raise DecisionRuleError(f"The {key} is not written as {plain(number)}.")
    parsed = DecisionRule(
        rule.rule, rule.uncertainty, rule.coverage_factor, rule.basis, rule.multiplier, band
    )
    if parsed.guarded and parsed.band_is_u:
        # One rule, one frozen form: guarded acceptance with w = U states the four keys only.
        raise DecisionRuleError("Guarded acceptance with a guard band of U states no r or w.")
    return parsed


def make(rule, uncertainty, coverage_factor, basis, multiplier=None, decimals=None):
    """A decision rule from its parts (decimals or decimal strings), checked. ``multiplier`` is
    r (1 when None); ``decimals`` the precision results are rounded to, which w is rounded up
    to (None compares exactly)."""
    if rule not in RULES:
        raise DecisionRuleError(
            "Choose simple acceptance, guarded acceptance or a non-binary statement."
        )
    if uncertainty is None or uncertainty == "":
        raise DecisionRuleError("Enter the expanded uncertainty U.")
    uncertainty = _number(uncertainty, "The expanded uncertainty U")
    if uncertainty <= 0:
        raise DecisionRuleError("The expanded uncertainty U must be greater than zero.")
    if coverage_factor is None or coverage_factor == "":
        raise DecisionRuleError("Enter the coverage factor k.")
    coverage_factor = _number(coverage_factor, "The coverage factor k", K_DECIMAL_PLACES)
    if not LOWEST_K <= coverage_factor <= HIGHEST_K:
        raise DecisionRuleError(
            f"The coverage factor k is from {plain(LOWEST_K)} to {plain(HIGHEST_K)}."
        )
    if not isinstance(basis, str) or not basis.strip():
        raise DecisionRuleError("Name the record where the laboratory evaluated U.")
    if len(basis) > MAX_BASIS or basis != basis.strip():
        raise DecisionRuleError(
            f"The record where U was evaluated is at most {MAX_BASIS} characters, without "
            "leading or trailing spaces."
        )
    if multiplier is None or multiplier == "":
        multiplier = ONE
    elif rule == SIMPLE:
        raise DecisionRuleError(
            "The multiplier r of the guard band applies only to guarded acceptance and a "
            "non-binary statement; simple acceptance has no guard band."
        )
    else:
        multiplier = _number(multiplier, "The multiplier r of the guard band", R_DECIMAL_PLACES)
        if not 0 < multiplier <= HIGHEST_R:
            raise DecisionRuleError(
                f"The multiplier r of the guard band is greater than 0 and at most "
                f"{plain(HIGHEST_R)}."
            )
    if rule == SIMPLE:
        return DecisionRule(rule, uncertainty, coverage_factor, basis)
    band = guard_band(uncertainty, multiplier, decimals)
    _number(band, "The guard band w = r U")
    return DecisionRule(rule, uncertainty, coverage_factor, basis, multiplier, band)


def band_problem(rule, reporting_decimals):
    """Why a frozen guard band is not r U rounded up to the precision results are rounded to
    (exact when they are not), or ""."""
    if not rule.banded:
        return ""
    expected = guard_band(rule.uncertainty, rule.multiplier, reporting_decimals)
    if rule.band == expected:
        return ""
    return (
        f"The guard band w = {plain(rule.band)} is not r U = {plain(rule.multiplier)} × "
        f"{plain(rule.uncertainty)} rounded up to the precision of the results "
        f"({plain(expected)})."
    )


def precision_problem(rule, reporting_decimals):
    """Why the U of a rule with a guard band is finer than the precision results are rounded to,
    or "": a limit a rounded result can never equal would widen the guard band by up to a
    rounding step. A line compared exactly (no rounding) takes any U."""
    if not rule.banded or reporting_decimals is None:
        return ""
    if -rule.uncertainty.normalize().as_tuple().exponent <= reporting_decimals:
        return ""
    name = "guarded acceptance" if rule.guarded else "a non-binary statement"
    return (
        f"Under {name}, state U to at most the {reporting_decimals} decimal "
        f"place{'' if reporting_decimals == 1 else 's'} results are rounded to, so that the "
        f"{'acceptance' if rule.guarded else 'statement'} limits are values a rounded result "
        "can take."
    )


def _band_words(rule):
    if rule.band_is_u:
        return f"U = {plain(rule.uncertainty)}"
    return f"w = {plain(rule.band)}"


def _pass_words(rule):
    return "be accepted" if rule.guarded else "pass"


def zone_problem(rule, lower, upper, lower_inclusive, upper_inclusive):
    """Why a rule with a guard band leaves no result that could pass between the limits, or
    ""."""
    if not rule.banded or lower is None or upper is None:
        return ""
    low, high = rule.pass_limits(lower, upper)
    if low < high or (low == high and lower_inclusive and upper_inclusive):
        return ""
    return (
        f"A guard band of {_band_words(rule)} inside both limits leaves no result that could "
        f"{_pass_words(rule)} (from {plain(low)} to {plain(high)})."
    )


def rounded_values_between(lower, upper, lower_inclusive, upper_inclusive, decimals):
    """Whether a value rounded to ``decimals`` places can lie between the two limits. A line
    compared exactly (no rounding) or open at one end always has one."""
    if decimals is None or lower is None or upper is None:
        return True
    step = Decimal(1).scaleb(-decimals)
    smallest = lower.quantize(step, rounding=ROUND_CEILING)
    if smallest == lower and not lower_inclusive:
        smallest += step
    largest = upper.quantize(step, rounding=ROUND_FLOOR)
    if largest == upper and not upper_inclusive:
        largest -= step
    return smallest <= largest


def _places(decimals):
    return f"{decimals} decimal place{'' if decimals == 1 else 's'}"


def rounding_problem(lower, upper, lower_inclusive, upper_inclusive, decimals, rule=None):
    """Why no result rounded to ``decimals`` places can be accepted between the line's limits
    (or, under a rule with a guard band, pass between its pass limits), or "". The limits
    themselves may leave room for a value that no rounded result can take, e.g. more than 95.0
    and less than 95.1 at one decimal place."""
    if rule is not None and rule.banded:
        low, high = rule.pass_limits(lower, upper)
        if rounded_values_between(low, high, lower_inclusive, upper_inclusive, decimals):
            return ""
        between = accepted_text(low, high, lower_inclusive, upper_inclusive, "")
        return (
            f"A guard band of {_band_words(rule)} inside both limits leaves no result rounded "
            f"to {_places(decimals)} that could {_pass_words(rule)} ({between})."
        )
    if rounded_values_between(lower, upper, lower_inclusive, upper_inclusive, decimals):
        return ""
    limits = accepted_text(lower, upper, lower_inclusive, upper_inclusive, "")
    return (
        f"No result rounded to {_places(decimals)} lies within these limits ({limits}): widen "
        "the limits or round the results to more places."
    )
