"""The decision rule of a numeric specification line, with the laboratory's expanded uncertainty.

Shared by the catalog, which checks the rule of a line before its version is approved, and by
testing, which judges results by it. A line that states none is judged as it always was: a result
conforms when it lies within the specification's limits.

A line may state the expanded measurement uncertainty U that the laboratory evaluated for the
test at the specification limits, in the line's unit, with its coverage factor k and the record
where it was evaluated (``basis``). It is frozen with the line as ``decision_rule``:
``{"rule", "uncertainty", "coverage_factor", "basis"}``, the numbers as exact decimal strings.
Two rules are offered, as ILAC-G8:09/2019 (4.2.1, 4.2.2) and JCGM 106:2012 name them:

- ``simple``, simple acceptance: the acceptance limits are the specification's limits (no guard
  band). U is stated beside the limits and does not move them.
- ``guarded``, guarded acceptance with a guard band of U (w = U): each limit is moved inside the
  specification by U, so a result conforms only when it lies at least U inside every limit. Each
  acceptance limit includes its boundary when the specification's limit does.

The software evaluates no uncertainty: U is entered from the laboratory's own evaluation. Choices
of this product, not of the sources: the acceptance limits apply wherever the line's limits do
(the reportable value after its rounding half up and, where the line judges every replicate,
each replicate, and a result recorded as less than a value), a guarded rule that leaves no result
that could be accepted is refused (in the catalog also when no value at the precision results are
rounded to could be accepted, as for a line without a guard band), only a numeric line that is
not judged in stages and not counted on plates or in tubes states a rule, and under guarded
acceptance U has no more decimals than the results are rounded to. Non-binary statements
(conditional pass or fail) and guarded rejection are not offered.
"""

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, InvalidOperation

SIMPLE, GUARDED = "simple", "guarded"
RULES = {SIMPLE: "Simple acceptance", GUARDED: "Guarded acceptance"}
KEYS = frozenset({"rule", "uncertainty", "coverage_factor", "basis"})
MAX_BASIS = 200
LOWEST_K, HIGHEST_K = Decimal(1), Decimal(10)
DECIMAL_PLACES, MAX_DIGITS = 8, 20
K_DECIMAL_PLACES = 3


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


@dataclass(frozen=True)
class DecisionRule:
    rule: str
    uncertainty: Decimal
    coverage_factor: Decimal
    basis: str

    @property
    def guarded(self):
        return self.rule == GUARDED

    @property
    def label(self):
        return RULES[self.rule]

    def limits(self, lower, upper):
        """The acceptance limits of a line with these specification limits: the same limits
        for simple acceptance, each moved inside by U for guarded acceptance."""
        if not self.guarded:
            return lower, upper
        return (
            None if lower is None else lower + self.uncertainty,
            None if upper is None else upper - self.uncertainty,
        )

    def content(self):
        """The rule as frozen with the line."""
        return {
            "rule": self.rule,
            "uncertainty": plain(self.uncertainty),
            "coverage_factor": plain(self.coverage_factor),
            "basis": self.basis,
        }

    def uncertainty_text(self, unit):
        """U with its unit and coverage factor, e.g. "U = 0.8 % (k = 2)"."""
        unit = f" {unit}" if unit else ""
        return f"U = {plain(self.uncertainty)}{unit} (k = {plain(self.coverage_factor)})"

    def text(self, lower, upper, lower_inclusive, upper_inclusive, unit):
        """The rule in words after the limits, e.g. "guarded acceptance, U = 0.8 % (k = 2):
        accepted from 95.8 to 104.2 %" or "simple acceptance, U = 0.8 % (k = 2)"."""
        words = f"{self.label.lower()}, {self.uncertainty_text(unit)}"
        if not self.guarded:
            return words
        low, high = self.limits(lower, upper)
        accepted = accepted_text(low, high, lower_inclusive, upper_inclusive, unit)
        return f"{words}: accepted {accepted}"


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
    """A frozen ``decision_rule``, or DecisionRuleError."""
    if not isinstance(data, dict) or set(data) != KEYS:
        raise DecisionRuleError(
            "A decision rule states the rule, the expanded uncertainty, its coverage factor and "
            "where it was evaluated, and nothing else."
        )
    return make(data["rule"], data["uncertainty"], data["coverage_factor"], data["basis"])


def make(rule, uncertainty, coverage_factor, basis):
    """A decision rule from its parts (decimals or decimal strings), checked."""
    if rule not in RULES:
        raise DecisionRuleError("Choose simple or guarded acceptance.")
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
    return DecisionRule(rule, uncertainty, coverage_factor, basis)


def precision_problem(rule, reporting_decimals):
    """Why a guarded rule's U is finer than the precision results are rounded to, or "": an
    acceptance limit a rounded result can never equal would widen the guard band by up to a
    rounding step. A line compared exactly (no rounding) takes any U."""
    if not rule.guarded or reporting_decimals is None:
        return ""
    if -rule.uncertainty.normalize().as_tuple().exponent <= reporting_decimals:
        return ""
    return (
        f"Under guarded acceptance, state U to at most the {reporting_decimals} decimal "
        f"place{'' if reporting_decimals == 1 else 's'} results are rounded to, so that the "
        "acceptance limits are values a rounded result can take."
    )


def zone_problem(rule, lower, upper, lower_inclusive, upper_inclusive):
    """Why a guarded rule leaves no result that could be accepted between the limits, or ""."""
    if not rule.guarded or lower is None or upper is None:
        return ""
    low, high = rule.limits(lower, upper)
    if low < high or (low == high and lower_inclusive and upper_inclusive):
        return ""
    return (
        f"A guard band of U = {plain(rule.uncertainty)} inside both limits leaves no result "
        f"that could be accepted (from {plain(low)} to {plain(high)})."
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
    (or, under guarded acceptance, between its acceptance limits), or "". The limits themselves
    may leave room for a value that no rounded result can take, e.g. more than 95.0 and less than
    95.1 at one decimal place."""
    if rule is not None and rule.guarded:
        low, high = rule.limits(lower, upper)
        if rounded_values_between(low, high, lower_inclusive, upper_inclusive, decimals):
            return ""
        accepted = accepted_text(low, high, lower_inclusive, upper_inclusive, "")
        return (
            f"A guard band of U = {plain(rule.uncertainty)} inside both limits leaves no result "
            f"rounded to {_places(decimals)} that could be accepted ({accepted})."
        )
    if rounded_values_between(lower, upper, lower_inclusive, upper_inclusive, decimals):
        return ""
    limits = accepted_text(lower, upper, lower_inclusive, upper_inclusive, "")
    return (
        f"No result rounded to {_places(decimals)} lies within these limits ({limits}): widen "
        "the limits or round the results to more places."
    )
