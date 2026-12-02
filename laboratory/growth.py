"""The growth-promotion check of a culture medium: each result, evaluated against the criteria
of the harmonised pharmacopoeial texts (JP 4.05 I 3.3 and II 2.3, interchangeable with
Ph. Eur. 2.6.12/2.6.13 and USP <61>/<62>), with exact arithmetic.

A result is one test organism on the medium for one property:

- ``counted``: growth on a solid medium, inoculated with not more than 100 CFU. The mean of the
  colonies on its plates does not differ by a factor greater than 2 from the expected count:
  the calculated value of a standardized inoculum or, for a freshly prepared inoculum, the
  count on an approved lot inoculated alongside (reading "comparable" as within the same factor
  is the product's choice).
- ``growth``: growth in a liquid medium, inoculated with not more than 100 CFU: clearly visible
  growth.
- ``inhibition``: inoculated with at least 100 CFU: no growth of the organism.
- ``indication``: inoculated with not more than 100 CFU: colonies comparable in appearance and
  indication reactions to those on an approved lot.

The texts also ask that the growth in a liquid medium and the reactions be comparable to those
on a previously approved batch: that comparison is the analyst's observation, and naming the
approved lot in the system is optional (the first lots of a medium have none). An inoculum of
less than 1 CFU is refused as a typing guard; the texts set no lower bound.

The check passes when every result does. Which organisms a medium is checked with, the
incubation and whether a lot may be released are the laboratory's procedure; nothing here
chooses them. Other conventions (productivity ratios against a reference medium, selectivity
factors) are not implemented.
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from fractions import Fraction

from django.core.exceptions import ValidationError

from catalog.units import plain

# Typing guards only: one check lists at most this many results, one result this many plates.
RESULTS_MAX = 8
PLATES_MAX = 4
COLONIES_MAX = 100_000
INOCULUM_SMALL = Decimal(100)
INOCULUM_MIN = Decimal(1)
INOCULUM_MAX_DIGITS = 12
FACTOR = 2

COUNTED, GROWTH, INHIBITION, INDICATION = "counted", "growth", "inhibition", "indication"
PROPERTIES = [
    (COUNTED, "Growth on a solid medium, counted"),
    (GROWTH, "Growth in a liquid medium"),
    (INHIBITION, "Inhibition"),
    (INDICATION, "Indicative reactions"),
]
PROPERTY_LABELS = dict(PROPERTIES)

SEEN_GROWTH, NO_GROWTH, AS_APPROVED, DIFFERENT = "growth", "no_growth", "as_approved", "different"
OBSERVATIONS = [
    (SEEN_GROWTH, "Clearly visible growth"),
    (NO_GROWTH, "No growth"),
    (AS_APPROVED, "Comparable to an approved lot"),
    (DIFFERENT, "Not comparable to an approved lot"),
]
OBSERVATION_LABELS = dict(OBSERVATIONS)
# The observations each qualitative property takes, and the one that passes.
OBSERVED = {
    GROWTH: ((SEEN_GROWTH, NO_GROWTH), SEEN_GROWTH),
    INHIBITION: ((SEEN_GROWTH, NO_GROWTH), NO_GROWTH),
    INDICATION: ((AS_APPROVED, DIFFERENT), AS_APPROVED),
}


def _decimal(value, label, prefix):
    if value is None or value == "":
        return None
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation as exc:
        raise ValidationError(f"{prefix}{label} is a number.") from exc
    if not number.is_finite():
        raise ValidationError(f"{prefix}{label} is a number.")
    _, digits, exponent = number.as_tuple()
    if exponent < -1 and any(digits[exponent + 1 :]):
        raise ValidationError(f"{prefix}{label} has at most one decimal place.")
    if len(digits) + exponent > INOCULUM_MAX_DIGITS - 1:
        raise ValidationError(f"{prefix}{label} is too large.")
    return number.quantize(Decimal("0.1"))


def colonies_from_text(text):
    """The colonies on each plate, typed as whole numbers separated by commas or spaces."""
    parts = [part for part in str(text or "").replace(",", " ").split() if part]
    try:
        return [int(part) for part in parts]
    except ValueError as exc:
        raise ValidationError(
            "Type the colonies on each plate as whole numbers, separated by commas."
        ) from exc


def _mean(colonies):
    return Fraction(sum(colonies), len(colonies))


def _one_place(fraction):
    """A Fraction shown with one decimal place, rounded half up (display only)."""
    value = Decimal(fraction.numerator) / Decimal(fraction.denominator)
    return plain(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def recovery_percent(result):
    """The mean colonies as a whole percentage of the expected count, rounded half up."""
    mean = _mean(result["colonies"])
    expected = Fraction(Decimal(result["expected"]))
    value = mean / expected * 100
    return plain(
        (Decimal(value.numerator) / Decimal(value.denominator)).quantize(
            Decimal(1), rounding=ROUND_HALF_UP
        )
    )


def evaluate(row, position, compared_with=None):
    """Check one result as typed and return it as stored: its fields, the mean and the
    expected count of a counted result, and whether it passed. ``row`` holds ``property``,
    ``organism``, ``strain``, ``incubation``, ``inoculum`` and, as the property needs, the
    ``colonies`` on each plate (a list of whole numbers) and the ``reference`` count on the
    approved lot, or the ``observation``. Raises ValidationError naming the result."""
    prefix = f"Result {position}: "
    kind = row.get("property")
    if kind not in PROPERTY_LABELS:
        raise ValidationError(f"{prefix}choose what the organism checks.")
    organism = (row.get("organism") or "").strip()
    strain = (row.get("strain") or "").strip()
    incubation = (row.get("incubation") or "").strip()
    if not organism:
        raise ValidationError(f"{prefix}name the test organism.")
    if not strain:
        raise ValidationError(f"{prefix}give the strain's culture collection number.")
    if not incubation:
        raise ValidationError(f"{prefix}state the incubation, temperature and time.")
    if len(organism) > 120 or len(strain) > 60 or len(incubation) > 120:
        raise ValidationError(f"{prefix}the organism, strain or incubation is too long.")
    inoculum = _decimal(row.get("inoculum"), "The inoculum", prefix)
    if inoculum is None or inoculum <= 0:
        raise ValidationError(f"{prefix}give the inoculum in CFU, above zero.")
    if inoculum < INOCULUM_MIN:
        raise ValidationError(f"{prefix}the inoculum is at least 1 CFU.")
    if kind == INHIBITION and inoculum < INOCULUM_SMALL:
        raise ValidationError(f"{prefix}a check of inhibition is inoculated with at least 100 CFU.")
    if kind != INHIBITION and inoculum > INOCULUM_SMALL:
        raise ValidationError(
            f"{prefix}a check of growth or of indicative reactions is inoculated with not "
            "more than 100 CFU."
        )
    result = {
        "property": kind,
        "organism": organism,
        "strain": strain,
        "incubation": incubation,
        "inoculum": plain(inoculum),
    }
    colonies = row.get("colonies") or []
    reference = _decimal(row.get("reference"), "The count on the approved lot", prefix)
    observation = row.get("observation") or ""
    if kind == COUNTED:
        if observation:
            raise ValidationError(f"{prefix}a counted result has colonies, not an observation.")
        if not 1 <= len(colonies) <= PLATES_MAX:
            raise ValidationError(
                f"{prefix}give the colonies on each plate, from 1 to {PLATES_MAX} plates."
            )
        if any(not isinstance(c, int) or c < 0 or c > COLONIES_MAX for c in colonies):
            raise ValidationError(
                f"{prefix}the colonies on a plate are a whole number from 0 to {COLONIES_MAX:,}."
            )
        if reference is not None:
            if reference <= 0:
                raise ValidationError(f"{prefix}the count on the approved lot is above zero.")
            if compared_with is None:
                raise ValidationError(
                    f"{prefix}name the approved lot compared with to give its count."
                )
        mean = _mean(colonies)
        expected = reference if reference is not None else inoculum
        exact = Fraction(expected)
        passed = mean * FACTOR >= exact and mean <= exact * FACTOR
        result.update(
            colonies=list(colonies),
            mean=_one_place(mean),
            reference=plain(reference) if reference is not None else None,
            expected=plain(expected),
            observation="",
            passed=passed,
        )
        return result
    if colonies or reference is not None:
        raise ValidationError(
            f"{prefix}only a counted result has colonies and a count on the approved lot."
        )
    allowed, passing = OBSERVED[kind]
    if observation not in allowed:
        raise ValidationError(f"{prefix}record what was observed.")
    result.update(observation=observation, passed=observation == passing)
    return result


def evaluate_all(rows, compared_with=None):
    """Every result of a check, evaluated; and whether the check passed."""
    if not rows:
        raise ValidationError("Record at least one result.")
    if len(rows) > RESULTS_MAX:
        raise ValidationError(f"A check has at most {RESULTS_MAX} results.")
    results = [evaluate(row, n, compared_with) for n, row in enumerate(rows, start=1)]
    keys = [(r["property"], r["organism"].casefold(), r["strain"].casefold()) for r in results]
    if len(keys) != len(set(keys)):
        raise ValidationError("Each organism and strain is checked once for each property.")
    return results, all(r["passed"] for r in results)


def result_text(result):
    """What a stored result found, in words."""
    if result["property"] == COUNTED:
        plates = ", ".join(str(c) for c in result["colonies"])
        noun = "plates" if len(result["colonies"]) > 1 else "plate"
        basis = "the approved lot's count" if result.get("reference") else "the inoculum"
        return (
            f"{result['mean']} CFU ({noun} {plates}), {recovery_percent(result)} % of "
            f"{basis} ({result['expected']} CFU)"
        )
    return OBSERVATION_LABELS[result["observation"]]
