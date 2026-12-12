"""The arithmetic of trend charts, in exact ``Decimal``: limits computed from a baseline, and the
rules a result is judged by. No database access.

Computed limits follow the individuals chart: the center line is the mean of the baseline
results, σ is estimated from the average moving range (the mean absolute difference between
consecutive results) divided by 1.128, the d2 constant for ranges of two, and the limits are the
center line ± 3σ. The center line and σ are rounded half-up to two decimals more than the test's
reporting precision (six when the test reports exact values); the limits are worked out from
those rounded figures exactly, so anyone can recompute them from what the page shows.

The rules are the run rules of the Western Electric handbook as the NIST/SEMATECH e-Handbook
lists them, with a steady trend; a laboratory chooses which apply. A result is judged with the
results before it; a rule is broken at the result that completes the pattern, and that result
is the one flagged. The rules of stability results are worked out in ``trending.studies``; their
settings are checked and their findings put in words here.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, localcontext
from itertools import pairwise

from django.core.exceptions import ValidationError

from .models import CONFIDENCE_LEVELS, RELEASE_RULES, STABILITY_RULES, Rule

D2 = Decimal("1.128")
MIN_BASELINE = 8  # the fewest results computed limits are worked out from
# The fewest results of a chart of media performance: ISO 11133:2014 Annex G sets up a chart from
# at least 10 tests on different batches (20 preferred, ``ADVISED_BASELINE``). The product counts
# results in force, so two checks of one lot count twice: the rationale of the limits says which.
MEDIA_MIN_BASELINE = 10
ADVISED_BASELINE = 20  # fewer results give limits that are shown as uncertain
MAX_DECIMALS = 8  # the precision of the stored figures
EXACT_DECIMALS = 6  # computed figures of a test that reports exact values

NEEDS_CENTER = {Rule.RUN, Rule.TWO_OF_THREE, Rule.FOUR_OF_FIVE}
NEEDS_SIGMA = {Rule.TWO_OF_THREE, Rule.FOUR_OF_FIVE}


def figure_places(decimals):
    """Decimal places of computed figures for a test reported to ``decimals`` places."""
    if decimals is None:
        return EXACT_DECIMALS
    return min(decimals + 2, MAX_DECIMALS)


def _rounded(value, places):
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Baseline:
    count: int
    center: Decimal
    sigma: Decimal
    lower: Decimal
    upper: Decimal
    moving_range: Decimal


def baseline(values, decimals, minimum=MIN_BASELINE):
    """The computed limits of ``values`` (in the order they were reviewed), from at least
    ``minimum`` of them."""
    values = [Decimal(value) for value in values]
    if len(values) < minimum:
        raise ValidationError(
            f"The baseline holds {len(values)} result{'s' if len(values) != 1 else ''}; computed "
            f"limits need at least {minimum}. Choose a longer period or enter the limits."
        )
    places = figure_places(decimals)
    with localcontext() as context:
        context.prec = 50
        mean = sum(values) / len(values)
        moving = sum(abs(b - a) for a, b in pairwise(values)) / (len(values) - 1)
        sigma = moving / D2
    center, sigma = _rounded(mean, places), _rounded(sigma, places)
    if sigma <= 0:
        raise ValidationError(
            "The baseline results do not vary, so no limits can be computed from them. Enter "
            "the limits instead."
        )
    return Baseline(
        count=len(values),
        center=center,
        sigma=sigma,
        lower=center - 3 * sigma,
        upper=center + 3 * sigma,
        moving_range=_rounded(moving, places),
    )


@dataclass(frozen=True)
class Judge:
    """What a limits version judges a result by."""

    rules: frozenset
    lower: Decimal | None = None
    upper: Decimal | None = None
    center: Decimal | None = None
    sigma: Decimal | None = None
    run_length: int = 8
    trend_length: int = 6

    @classmethod
    def of(cls, limits):
        return cls(
            rules=frozenset(limits.rules),
            lower=limits.lower,
            upper=limits.upper,
            center=limits.center,
            sigma=limits.sigma,
            run_length=limits.run_length,
            trend_length=limits.trend_length,
        )


def rule_problems(rules, *, center, sigma):
    """Why the chosen rules cannot apply to these figures, as {field: message}; empty when they
    can."""
    problems = {}
    rules = set(rules)
    if Rule.BEYOND not in rules:
        problems["rules"] = "A result outside the limits is always a rule."
    unknown = rules - set(RELEASE_RULES)
    if unknown:
        problems["rules"] = f"Unknown rules: {', '.join(sorted(unknown))}."
    if center is None and rules & NEEDS_CENTER:
        problems["center"] = "The rules chosen need a center line."
    if sigma is None and rules & NEEDS_SIGMA:
        problems["sigma"] = "The 2 of 3 and 4 of 5 rules need σ."
    return problems


def _side(value, center, distance):
    """+1 above center + distance, -1 below center - distance, 0 otherwise."""
    if value > center + distance:
        return 1
    if value < center - distance:
        return -1
    return 0


def _zone(values, index, judge, *, multiple, needed, window):
    side = _side(values[index], judge.center, multiple * judge.sigma)
    if side == 0:
        return False
    recent = values[max(0, index - window + 1) : index + 1]
    count = sum(1 for value in recent if _side(value, judge.center, multiple * judge.sigma) == side)
    return count >= needed


def broken(values, index, judge):
    """The rules the result at ``index`` breaks, judged with the results before it, in the order
    of ``Rule``."""
    value = values[index]
    found = []
    rules = judge.rules
    if Rule.BEYOND in rules and (
        (judge.lower is not None and value < judge.lower)
        or (judge.upper is not None and value > judge.upper)
    ):
        found.append(Rule.BEYOND)
    if Rule.RUN in rules and judge.center is not None and index + 1 >= judge.run_length:
        run = values[index - judge.run_length + 1 : index + 1]
        if all(v > judge.center for v in run) or all(v < judge.center for v in run):
            found.append(Rule.RUN)
    if Rule.TREND in rules and index + 1 >= judge.trend_length:
        trend = values[index - judge.trend_length + 1 : index + 1]
        steps = list(pairwise(trend))
        if all(b > a for a, b in steps) or all(b < a for a, b in steps):
            found.append(Rule.TREND)
    if judge.center is not None and judge.sigma is not None:
        if Rule.TWO_OF_THREE in rules and _zone(
            values, index, judge, multiple=2, needed=2, window=3
        ):
            found.append(Rule.TWO_OF_THREE)
        if Rule.FOUR_OF_FIVE in rules and _zone(
            values, index, judge, multiple=1, needed=4, window=5
        ):
            found.append(Rule.FOUR_OF_FIVE)
    return [str(rule) for rule in found]


def describe(rule, *, run_length=8, trend_length=6):
    """A rule in words, with the lengths of the version it belongs to."""
    match rule:
        case Rule.RUN:
            return f"{run_length} results in a row on the same side of the center line"
        case Rule.TREND:
            return (
                f"{trend_length} results in a row each higher, or each lower, than the one before"
            )
    return Rule(rule).label


# Rules of stability results -------------------------------------------------------------------

MIN_TIMES = (3, 8)  # earlier time points the prediction rule can ask for
MIN_STUDIES = (3, 10)  # other studies the time-point rule can ask for
MAX_SHELF_LIFE = 120  # months


def stability_problems(*, rules, confidence, min_times, min_studies, change_amount, shelf_life):
    """Why these settings cannot be the rules of a chart of stability results, as
    {field: message}; empty when they can."""
    problems = {}
    rules = set(rules)
    if unknown := rules - set(STABILITY_RULES):
        problems["rules"] = f"Unknown rules: {', '.join(sorted(unknown))}."
    elif not rules:
        problems["rules"] = "Choose at least one rule."
    if confidence not in CONFIDENCE_LEVELS:
        problems["confidence"] = "Choose 95 or 99 %."
    for name, value, (low, high) in (
        ("min_times", min_times, MIN_TIMES),
        ("min_studies", min_studies, MIN_STUDIES),
    ):
        if value is None or not low <= value <= high:
            problems[name] = f"Choose between {low} and {high}."
    if Rule.CHANGE in rules and (change_amount is None or change_amount <= 0):
        problems["change_amount"] = "The change rule needs an amount above zero."
    if Rule.PROJECTION in rules and (shelf_life is None or not 1 <= shelf_life <= MAX_SHELF_LIFE):
        problems["shelf_life_months"] = (
            f"The projection rule needs a shelf life of 1 to {MAX_SHELF_LIFE} months."
        )
    return problems


def describe_stability(rule, limits):
    """A rule of stability results in words, with the settings of ``limits``."""
    unit = limits.chart.unit
    match rule:
        case Rule.PREDICTION:
            return (
                f"A result outside the {limits.confidence} % prediction interval of its study's "
                f"results at earlier time points, once they cover {limits.min_times}"
            )
        case Rule.TIME_POINT:
            return (
                f"A result outside the {limits.confidence} % prediction interval of the other "
                f"studies at its time point, once there are {limits.min_studies}"
            )
        case Rule.CHANGE:
            amount = (
                f"{_plain(limits.change_amount)} % of the initial result"
                if limits.change_percent
                else f"{_plain(limits.change_amount)} {unit}"
            )
            return f"A change from the study's initial result of {amount} or more, either way"
        case Rule.PROJECTION:
            return (
                "The study's line outside the acceptance criterion at "
                f"{limits.shelf_life_months} months"
            )
    return Rule(rule).label


def _plain(value):
    from catalog.units import plain

    return plain(value)


def describe_finding(rule, found, unit):
    """What a rule of stability results found of one result, in words with its figures."""
    if found.get("note") or "broken" not in found:
        return found.get("note") or Rule(rule).label
    match rule:
        case Rule.PREDICTION:
            return (
                f"Outside the {found['confidence']} % prediction interval {found['lower']} to "
                f"{found['upper']} {unit} of the study's {found['results']} results at "
                f"{found['times']} earlier time points (expected {found['expected']} {unit})"
            )
        case Rule.TIME_POINT:
            return (
                f"Outside the {found['confidence']} % prediction interval {found['lower']} to "
                f"{found['upper']} {unit} of {found['studies']} other studies at this time point "
                f"(their mean {found['expected']} {unit})"
            )
        case Rule.CHANGE:
            change = f"{found['change']} {unit}"
            if found.get("percent"):
                change += f" ({found['change_percent']} %)"
            limit = f"{found['amount']} {'%' if found.get('percent') else unit}"
            return (
                f"A change of {change} from the initial result {found['initial']} {unit} "
                f"(the rule: {limit} or more)"
            )
        case Rule.PROJECTION:
            lower, upper = found.get("lower") or "", found.get("upper") or ""
            if lower and upper:
                criterion = f"{lower} to {upper} {unit}"
            elif lower:
                criterion = f"of at least {lower} {unit}"
            else:
                criterion = f"of at most {upper} {unit}"
            return (
                f"The study's line projects {found['projected']} {unit} at {found['months']} "
                f"months, outside the criterion {criterion}"
            )
    return Rule(rule).label
