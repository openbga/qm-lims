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

Beside those, the performance tests that food and water microbiology describes (ISO 11133,
whose criteria are in the licensed text and in the specific standards, and whose second edition
is being published): the medium and a reference medium named on the check (a non-selective
reference medium or an approved lot of the medium) are inoculated alongside, and

- ``productivity``: the productivity ratio PR = Ns / No, the total colonies on the medium's plates
  over those on as many plates of the reference medium, rounded half up to two decimal places
  and judged against the minimum the laboratory's procedure states;
- ``selectivity``: the selectivity factor SF = DO - DS in log10 units, DO the highest dilution of
  the non-target organism showing growth on the reference medium and DS the highest showing
  comparable growth on the medium, both powers of ten; with no growth on the medium at any
  dilution, from the lowest tested (L), the factor is at least DO - L + 1 in a tenfold series;
  judged against the minimum the procedure states;
- ``scored_growth`` and ``scored_inhibition``: growth scored 0 (none), 1 (weak) or 2 (good);
  a target organism passes on 2, a non-target organism on 0 or 1 (partly or completely
  inhibited);
- ``specificity``: the colonies of a non-target organism are not typical of the target.

and the tests of liquid media, diluents and liquid transport media of ISO 11133:2014 (clauses 8
and 9):

- ``liquid_growth``: a selective liquid medium inoculated with not more than 100 CFU of the
  target organism, alone or with non-target organisms in the same tube (named as typed), and
  one 10 µl loopful subcultured to a plate (8.3): it passes when the plate shows at least the
  colonies the procedure states (8.3.3 states 10) or a line of confluent growth;
- ``liquid_inhibition``: the same medium inoculated with at least 10 000 CFU of a non-target
  organism and subcultured (8.3.2 as Amendment 1:2018 replaced it): it passes when the plate
  shows fewer colonies than the procedure states (8.3.3 as amended: fewer than 10 or fewer than
  100 as the medium's criteria specify, 1 for no growth); confluent growth fails;
- ``turbidity``: a clear liquid medium scored 0 (no turbidity), 1 (slight) or 2 (good); the
  target organism passes on 2 (8.4.3);
- ``survival``: a diluent or a liquid transport medium inoculated and plated at once (t0) and
  again after it was held as in use (t1, usually 45 min for a diluent): it passes when the
  colonies at t1 are within ±30 % of those at t0 (9.2.1.3 and 9.3.2.2), judged exactly; no
  colonies at t0 makes the test not valid.

the semi-quantitative ecometric technique (Mossel, Int J Food Microbiol 2 (1985) 27-32): a solid
medium streaked in its quadrants and centre, the absolute growth index (AGI) n when the streaks
of quadrant n and below show full growth and those beyond virtually none, n - 1/2 when about
half of quadrant n grew, from 0 to 5:

- ``ecometric_growth``: a target organism; it passes at or above the index the procedure
  states;
- ``ecometric_inhibition``: a non-target organism, inoculated with at least 100 CFU; it passes at
  or below the index the procedure states;

and the sterility of the uninoculated medium (``sterility``): units of the batch (plates or
tubes) incubated without inoculation, as the procedure states; it passes when no more of them
show growth than the procedure allows (the pharmacopoeial media for the test for sterility: no
growth after 14 days, JP 4.06 3.1). It names no organism, strain or inoculum. It is not a
check of growth promotion: a culture medium is released only on a check in force with a result
of a test organism (``tests_growth``).

The minimum of a ratio, factor or index, the maximum of an index, the units with growth a
sterility check allows and the colonies a subcultured liquid medium is judged against are never
a default of the software: the laboratory states them from its procedure with
each result (a new check carries the minimums of the laboratory's own
latest check of the medium, to be checked against the procedure). An inoculum of a non-target
organism (inhibition, selectivity, specificity) is at least 100 CFU, as the pharmacopoeial
inhibition is, and at least 10 000 CFU in a liquid medium (8.3.2 as amended); productivity,
scored growth, turbidity and survival take the inoculum the procedure sets.

The check passes when every result does. Which organisms a medium is checked with, the
incubation, the minimum of each ratio or factor and whether a lot may be released are the
laboratory's procedure; nothing here chooses them.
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

# A ratio's minimum, a factor's minimum and a dilution: typing guards, not criteria.
RATIO_MINIMUM_MAX = Decimal(2)
FACTOR_MINIMUM_MAX = Decimal(10)
DILUTION_MAX = 10
# The colonies a subcultured liquid medium is judged against: a typing guard, not a criterion.
SUBCULTURE_LIMIT_MAX = 1000
# A non-target organism in a selective liquid medium: at least 10^4 CFU (ISO 11133 8.3.2, as
# Amendment 1:2018 replaced it; the 2014 text said more than 1 000).
INOCULUM_LIQUID_CHALLENGE = Decimal(10000)
# Survival in a diluent or a liquid transport medium: t1 within ±30 % of t0 (9.2.1.3, 9.3.2.2).
SURVIVAL_PERCENT = 30
# The ecometric absolute growth index runs from 0 to 5 (four quadrants and the centre).
INDEX_MAX = Decimal(5)
# Units of a medium incubated for sterility: a typing guard, not a sampling plan.
UNITS_MAX = 10_000

COUNTED, GROWTH, INHIBITION, INDICATION = "counted", "growth", "inhibition", "indication"
PRODUCTIVITY, SELECTIVITY = "productivity", "selectivity"
SCORED_GROWTH, SCORED_INHIBITION, SPECIFICITY = "scored_growth", "scored_inhibition", "specificity"
LIQUID_GROWTH, LIQUID_INHIBITION = "liquid_growth", "liquid_inhibition"
TURBIDITY, SURVIVAL = "turbidity", "survival"
ECOMETRIC_GROWTH, ECOMETRIC_INHIBITION = "ecometric_growth", "ecometric_inhibition"
STERILITY = "sterility"
PROPERTIES = [
    (COUNTED, "Growth on a solid medium, counted"),
    (GROWTH, "Growth in a liquid medium"),
    (INHIBITION, "Inhibition"),
    (INDICATION, "Indicative reactions"),
    (PRODUCTIVITY, "Productivity ratio against the reference medium"),
    (SELECTIVITY, "Selectivity factor against the reference medium"),
    (SCORED_GROWTH, "Growth scored 0 to 2 (2 passes)"),
    (SCORED_INHIBITION, "Inhibition scored 0 to 2 (0 or 1 passes)"),
    (SPECIFICITY, "Specificity (colonies not typical of the target)"),
    (LIQUID_GROWTH, "Growth in a liquid medium, subcultured (at least the colonies stated)"),
    (LIQUID_INHIBITION, "Inhibition in a liquid medium, subcultured (fewer colonies than stated)"),
    (TURBIDITY, "Turbidity scored 0 to 2 (2 passes)"),
    (SURVIVAL, "Survival in a diluent or transport medium (within ±30 % of the start)"),
    (ECOMETRIC_GROWTH, "Ecometric growth index (at least the index stated)"),
    (ECOMETRIC_INHIBITION, "Ecometric growth index of a non-target organism (at most stated)"),
    (STERILITY, "Sterility of the uninoculated medium (no organism)"),
]
PROPERTY_LABELS = dict(PROPERTIES)
# The pharmacopoeial checks of growth take not more than 100 CFU; a non-target organism is
# challenged with at least 100 CFU.
SMALL_INOCULUM = {COUNTED, GROWTH, INDICATION, LIQUID_GROWTH}
CHALLENGE = {INHIBITION, SELECTIVITY, SCORED_INHIBITION, SPECIFICITY, ECOMETRIC_INHIBITION}
# A non-target organism in a selective liquid medium takes at least 10 000 CFU.
LIQUID_CHALLENGE = {LIQUID_INHIBITION}
# Judged on the colonies of one subculture plate, or on confluent growth.
SUBCULTURED = {LIQUID_GROWTH, LIQUID_INHIBITION}
# Compared with the reference medium the check names.
AGAINST_REFERENCE = {PRODUCTIVITY, SELECTIVITY}
# Judged on the ecometric absolute growth index.
ECOMETRIC = {ECOMETRIC_GROWTH, ECOMETRIC_INHIBITION}
# Without a test organism: not a check of growth promotion.
UNINOCULATED = {STERILITY}

SEEN_GROWTH, NO_GROWTH, AS_APPROVED, DIFFERENT = "growth", "no_growth", "as_approved", "different"
SCORE_0, SCORE_1, SCORE_2 = "score_0", "score_1", "score_2"
TYPICAL, NOT_TYPICAL = "typical", "not_typical"
CONFLUENT = "confluent"
TURBIDITY_0, TURBIDITY_1, TURBIDITY_2 = "turbidity_0", "turbidity_1", "turbidity_2"
OBSERVATIONS = [
    (SEEN_GROWTH, "Clearly visible growth"),
    (NO_GROWTH, "No growth"),
    (AS_APPROVED, "Comparable to an approved lot"),
    (DIFFERENT, "Not comparable to an approved lot"),
    (SCORE_0, "Score 0, no growth"),
    (SCORE_1, "Score 1, weak growth"),
    (SCORE_2, "Score 2, good growth"),
    (TYPICAL, "Colonies typical of the target"),
    (NOT_TYPICAL, "Colonies not typical of the target"),
    (CONFLUENT, "Confluent growth on the subculture"),
    (TURBIDITY_0, "Turbidity 0, none"),
    (TURBIDITY_1, "Turbidity 1, slight"),
    (TURBIDITY_2, "Turbidity 2, good"),
]
OBSERVATION_LABELS = dict(OBSERVATIONS)
SCORES = (SCORE_0, SCORE_1, SCORE_2)
# The observations each qualitative property takes, and those that pass.
OBSERVED = {
    GROWTH: ((SEEN_GROWTH, NO_GROWTH), {SEEN_GROWTH}),
    INHIBITION: ((SEEN_GROWTH, NO_GROWTH), {NO_GROWTH}),
    INDICATION: ((AS_APPROVED, DIFFERENT), {AS_APPROVED}),
    SCORED_GROWTH: (SCORES, {SCORE_2}),
    SCORED_INHIBITION: (SCORES, {SCORE_0, SCORE_1}),
    SPECIFICITY: ((TYPICAL, NOT_TYPICAL), {NOT_TYPICAL}),
    TURBIDITY: ((TURBIDITY_0, TURBIDITY_1, TURBIDITY_2), {TURBIDITY_2}),
}
# What each property records beside the organism, strain, incubation and inoculum. Anything else
# given for it is refused, so a value typed in the wrong row's field is never silently dropped.
FIELDS = {
    COUNTED: {"colonies", "reference"},
    PRODUCTIVITY: {"colonies", "reference_colonies", "minimum"},
    SELECTIVITY: {"reference_dilution", "medium_dilution", "lowest_dilution", "minimum"},
    **{kind: {"observation"} for kind in OBSERVED},
    LIQUID_GROWTH: {"colonies", "observation", "minimum", "mixed_with"},
    LIQUID_INHIBITION: {"colonies", "observation", "fewer_than"},
    SURVIVAL: {"initial_colonies", "colonies"},
    ECOMETRIC_GROWTH: {"index", "minimum"},
    ECOMETRIC_INHIBITION: {"index", "maximum"},
    STERILITY: {"units", "units_grown", "maximum"},
}
FIELD_LABELS = {
    "colonies": "colonies on the medium",
    "reference": "count on the approved lot",
    "reference_colonies": "colonies on the reference medium",
    "minimum": "minimum",
    "reference_dilution": "dilution on the reference medium",
    "medium_dilution": "dilution on the medium",
    "lowest_dilution": "lowest dilution tested",
    "observation": "observation",
    "fewer_than": "colonies it passes below",
    "mixed_with": "organisms in the same tube",
    "initial_colonies": "colonies at the start",
    "index": "growth index",
    "maximum": "maximum",
    "units": "units incubated",
    "units_grown": "units with growth",
}
MIXED_WITH_MAX = 200
NO_DILUTION = "none"  # the form's value for "no growth on the medium at any dilution"
SUPERSCRIPT = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


def power_of_ten(exponent):
    """A dilution as written: 0 gives "10⁰", 4 gives "10⁻⁴"."""
    return "10" + (f"-{exponent}" if exponent else "0").translate(SUPERSCRIPT)


DILUTIONS = [
    (str(n), power_of_ten(n) + (" (undiluted)" if n == 0 else "")) for n in range(DILUTION_MAX + 1)
]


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
    # Digits 0-9 only: int() alone would also read "1_000" or other scripts' digits.
    if not all(part.isascii() and part.isdigit() for part in parts):
        raise ValidationError(
            "Type the colonies on each plate as whole numbers, separated by commas."
        )
    return [int(part) for part in parts]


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


def _minimum(value, prefix, places, maximum, what):
    """The minimum the procedure states for a ratio or a factor: above zero, at most ``places``
    decimal places and not more than ``maximum``."""
    if value is None or value == "":
        raise ValidationError(f"{prefix}give the minimum {what} your procedure states.")
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation as exc:
        raise ValidationError(f"{prefix}the minimum {what} is a number.") from exc
    if not number.is_finite() or number <= 0 or number > maximum:
        raise ValidationError(
            f"{prefix}the minimum {what} is above zero and not more than {plain(maximum)}."
        )
    if number != number.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP):
        raise ValidationError(
            f"{prefix}the minimum {what} has at most {places} decimal place"
            f"{'s' if places > 1 else ''}."
        )
    return number


def _dilution(value, prefix, what, required=True):
    """A dilution as the power of ten it is: 0 (undiluted) to ``DILUTION_MAX``."""
    if value is None or value == "":
        if required:
            raise ValidationError(f"{prefix}give {what}.")
        return None
    try:
        number = int(str(value).strip())
    except ValueError as exc:
        raise ValidationError(
            f"{prefix}{what} is a power of ten from 0 to {DILUTION_MAX}."
        ) from exc
    if not 0 <= number <= DILUTION_MAX:
        raise ValidationError(f"{prefix}{what} is a power of ten from 0 to {DILUTION_MAX}.")
    return number


def _plates(colonies, prefix, where=""):
    if not 1 <= len(colonies) <= PLATES_MAX:
        raise ValidationError(
            f"{prefix}give the colonies on each plate{where}, from 1 to {PLATES_MAX} plates."
        )
    if any(
        not isinstance(c, int) or isinstance(c, bool) or c < 0 or c > COLONIES_MAX for c in colonies
    ):
        raise ValidationError(
            f"{prefix}the colonies on a plate are a whole number from 0 to {COLONIES_MAX:,}."
        )
    return list(colonies)


def _given(row, key):
    value = row.get(key)
    return value not in (None, "", [])


def ratio(medium, reference):
    """The productivity ratio of two lists of colonies, rounded half up to two decimal places:
    the total on the medium's plates over the total on the reference medium's."""
    exact = Fraction(sum(medium), sum(reference))
    value = Decimal(exact.numerator) / Decimal(exact.denominator)
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _productivity(row, prefix):
    colonies = _plates(row.get("colonies") or [], prefix, " of the medium")
    reference = _plates(row.get("reference_colonies") or [], prefix, " of the reference medium")
    if len(colonies) != len(reference):
        raise ValidationError(
            f"{prefix}count as many plates of the reference medium as of the medium."
        )
    if not sum(reference):
        raise ValidationError(
            f"{prefix}the reference medium shows no colonies, so no ratio can be calculated: "
            "the test is not valid. Repeat it."
        )
    minimum = _minimum(row.get("minimum"), prefix, 2, RATIO_MINIMUM_MAX, "ratio")
    value = ratio(colonies, reference)
    return {
        "colonies": colonies,
        "reference_colonies": reference,
        "ratio": plain(value),
        "minimum": plain(minimum),
        "passed": value >= minimum,
    }


def _selectivity(row, prefix):
    reference = _dilution(
        row.get("reference_dilution"),
        prefix,
        "the highest dilution with growth on the reference medium",
    )
    grown = row.get("medium_dilution")
    if grown in (None, ""):
        raise ValidationError(
            f"{prefix}give the highest dilution with comparable growth on the medium, or that "
            "none grew."
        )
    lowest = row.get("lowest_dilution")
    if grown == NO_DILUTION:
        lowest = _dilution(lowest, prefix, "the lowest dilution tested on the medium")
        if lowest > reference:
            raise ValidationError(
                f"{prefix}the medium was not tested at the dilutions that grew on the reference "
                "medium, so no factor can be given: the test is not valid. Repeat it."
            )
        medium = None
        # In a tenfold series, no growth from 10^-L on means growth, if any, at 10^-(L-1) or
        # less diluted: the factor is at least DO - L + 1.
        factor = reference - lowest + 1
    else:
        if lowest not in (None, ""):
            raise ValidationError(
                f"{prefix}the lowest dilution tested is given only when no dilution grew on the "
                "medium."
            )
        medium = _dilution(grown, prefix, "the highest dilution with growth on the medium")
        lowest = None
        factor = reference - medium
    minimum = _minimum(row.get("minimum"), prefix, 1, FACTOR_MINIMUM_MAX, "factor")
    return {
        "reference_dilution": reference,
        "medium_dilution": medium,
        "lowest_dilution": lowest,
        "factor": str(factor),
        "at_least": medium is None,
        "minimum": plain(minimum),
        "passed": factor >= minimum,
    }


def _subculture_limit(value, prefix, what):
    """A number of colonies the procedure states for a subcultured liquid medium: a whole number
    from 1 to ``SUBCULTURE_LIMIT_MAX``."""
    if value is None or value == "":
        raise ValidationError(f"{prefix}give {what} your procedure states.")
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation as exc:
        raise ValidationError(f"{prefix}{what} is a whole number.") from exc
    if (
        not number.is_finite()
        or number != number.to_integral_value()
        or not 1 <= number <= SUBCULTURE_LIMIT_MAX
    ):
        raise ValidationError(
            f"{prefix}{what} is a whole number from 1 to {SUBCULTURE_LIMIT_MAX:,}."
        )
    return int(number)


def _subcultured(row, prefix, kind):
    """A liquid medium subcultured to one plate (ISO 11133 8.3): the colonies on that plate, or
    confluent growth, against the colonies the procedure states."""
    colonies = row.get("colonies") or []
    observation = row.get("observation") or ""
    if observation not in ("", CONFLUENT):
        raise ValidationError(
            f"{prefix}record the colonies on the subculture plate, or confluent growth."
        )
    confluent = observation == CONFLUENT
    if confluent and colonies:
        raise ValidationError(
            f"{prefix}give either the colonies on the subculture plate or confluent growth, "
            "not both."
        )
    if not confluent:
        if len(colonies) != 1:
            raise ValidationError(
                f"{prefix}give the colonies on the one subculture plate, or record confluent "
                "growth."
            )
        _plates(colonies, prefix)
    found = {"colonies": list(colonies), "observation": observation}
    if kind == LIQUID_GROWTH:
        minimum = _subculture_limit(row.get("minimum"), prefix, "the least colonies")
        mixed = (row.get("mixed_with") or "").strip()
        if len(mixed) > MIXED_WITH_MAX:
            raise ValidationError(
                f"{prefix}the organisms in the same tube take at most {MIXED_WITH_MAX} characters."
            )
        return {
            **found,
            "minimum": str(minimum),
            "mixed_with": mixed,
            "passed": confluent or colonies[0] >= minimum,
        }
    fewer = _subculture_limit(row.get("fewer_than"), prefix, "the colonies it passes below")
    return {
        **found,
        "fewer_than": str(fewer),
        "passed": not confluent and colonies[0] < fewer,
    }


def survival_change(result):
    """The change in colonies from the start (t0) to after holding (t1), as a percentage of the
    start with one decimal place, rounded half up and signed (display only: the result is
    judged on the exact counts)."""
    start, end = sum(result["initial_colonies"]), sum(result["colonies"])
    text = _one_place(Fraction(end - start, start) * 100)
    return text if text.startswith("-") or end == start else f"+{text}"


def _survival(row, prefix):
    """A diluent or a liquid transport medium (ISO 11133 9.2.1 and 9.3.2): the colonies at the
    start (t0) and after it was held (t1), on as many plates; t1 within ±30 % of t0."""
    initial = _plates(row.get("initial_colonies") or [], prefix, " at the start (t0)")
    held = _plates(row.get("colonies") or [], prefix, " after holding (t1)")
    if len(initial) != len(held):
        raise ValidationError(f"{prefix}count as many plates after holding as at the start.")
    start, end = sum(initial), sum(held)
    if not start:
        raise ValidationError(
            f"{prefix}no colonies grew from the start (t0), so no change can be judged: the "
            "test is not valid. Repeat it."
        )
    return {
        "initial_colonies": initial,
        "colonies": held,
        "passed": abs(end - start) * 100 <= SURVIVAL_PERCENT * start,
    }


def _index(value, prefix, what, low):
    """An ecometric growth index, or the minimum or maximum the procedure states for one: from
    ``low`` to 5 with at most one decimal place."""
    if value is None or value == "":
        raise ValidationError(f"{prefix}give {what}.")
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation as exc:
        raise ValidationError(f"{prefix}{what} is a number.") from exc
    if not number.is_finite() or not low <= number <= INDEX_MAX:
        raise ValidationError(f"{prefix}{what} is from {plain(low)} to {plain(INDEX_MAX)}.")
    if number != number.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP):
        raise ValidationError(f"{prefix}{what} has at most one decimal place.")
    return number


def _ecometric(row, prefix, kind):
    """A medium streaked by the ecometric technique: its absolute growth index against the
    minimum (a target organism) or the maximum (a non-target organism) the procedure states. A
    minimum of 0 or a maximum of 5 would pass every index, so neither is taken."""
    index = _index(row.get("index"), prefix, "the absolute growth index", Decimal(0))
    if kind == ECOMETRIC_GROWTH:
        minimum = _index(
            row.get("minimum"), prefix, "the least index your procedure states", Decimal("0.1")
        )
        return {"index": plain(index), "minimum": plain(minimum), "passed": index >= minimum}
    maximum = _index(
        row.get("maximum"), prefix, "the highest index your procedure states", Decimal(0)
    )
    if maximum >= INDEX_MAX:
        raise ValidationError(
            f"{prefix}the highest index your procedure states is below {plain(INDEX_MAX)}: every "
            "index passes at 5."
        )
    return {"index": plain(index), "maximum": plain(maximum), "passed": index <= maximum}


def _whole(value, prefix, what, low, high):
    """A whole number from ``low`` to ``high``."""
    if value is None or value == "":
        raise ValidationError(f"{prefix}give {what}.")
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation as exc:
        raise ValidationError(f"{prefix}{what} is a whole number.") from exc
    if not number.is_finite() or number != number.to_integral_value() or not low <= number <= high:
        raise ValidationError(f"{prefix}{what} is a whole number from {low} to {high:,}.")
    return int(number)


def _sterility(row, prefix):
    """The uninoculated medium: the units incubated, those that showed growth and the most with
    growth the procedure allows (fewer than those incubated, or every result would pass)."""
    units = _whole(row.get("units"), prefix, "the units incubated", 1, UNITS_MAX)
    grown = _whole(row.get("units_grown"), prefix, "the units with growth", 0, UNITS_MAX)
    if grown > units:
        raise ValidationError(f"{prefix}no more units show growth than were incubated.")
    allowed = _whole(
        row.get("maximum"),
        prefix,
        "the most units with growth your procedure allows",
        0,
        UNITS_MAX,
    )
    if allowed >= units:
        raise ValidationError(
            f"{prefix}the most units with growth your procedure allows is fewer than the units "
            "incubated."
        )
    return {
        "units": units,
        "units_grown": grown,
        "maximum": str(allowed),
        "passed": grown <= allowed,
    }


def tests_growth(results):
    """Whether stored results include one of a test organism: a check of sterility alone does
    not show the medium's growth promotion."""
    return any(result["property"] not in UNINOCULATED for result in results)


def subject(result):
    """What a stored result was found on: the organism and strain, or the uninoculated
    medium."""
    if result["property"] in UNINOCULATED:
        return "Uninoculated medium"
    return f"{result['organism']} {result['strain']}"


def _uninoculated(row, prefix, kind, incubation):
    """A result with no organism: the organism, strain and inoculum stay empty."""
    if any(_given(row, key) for key in ("organism", "strain", "inoculum")):
        raise ValidationError(
            f'{prefix}"{PROPERTY_LABELS[kind]}" names no organism, strain or inoculum: clear them.'
        )
    for key in sorted(set(FIELD_LABELS) - FIELDS[kind]):
        if _given(row, key):
            raise ValidationError(
                f'{prefix}"{PROPERTY_LABELS[kind]}" takes no {FIELD_LABELS[key]}: clear it.'
            )
    return {
        "property": kind,
        "organism": "",
        "strain": "",
        "incubation": incubation,
        "inoculum": None,
        **_sterility(row, prefix),
    }


def evaluate(row, position, compared_with=None, reference_medium=None):
    """Check one result as typed and return it as stored: its fields, what was calculated and
    whether it passed. ``row`` holds ``property``, ``organism``, ``strain``, ``incubation``,
    ``inoculum`` and, as the property needs (``FIELDS``), the ``colonies`` on each plate (a list
    of whole numbers) and the ``reference`` count on the approved lot, the
    ``reference_colonies`` and the ``minimum`` ratio, the dilutions and the ``minimum`` factor,
    the ecometric ``index`` with its ``minimum`` or ``maximum``, the ``units`` incubated for
    sterility with the ``units_grown`` and the ``maximum`` allowed (no organism, strain or
    inoculum), or the ``observation``. ``compared_with`` and ``reference_medium`` are the lots
    the check names. Raises ValidationError naming the result."""
    prefix = f"Result {position}: "
    kind = row.get("property")
    if kind not in PROPERTY_LABELS:
        raise ValidationError(f"{prefix}choose what the organism checks.")
    organism = (row.get("organism") or "").strip()
    strain = (row.get("strain") or "").strip()
    incubation = (row.get("incubation") or "").strip()
    if kind in UNINOCULATED:
        if not incubation:
            raise ValidationError(f"{prefix}state the incubation, temperature and time.")
        if len(incubation) > 120:
            raise ValidationError(f"{prefix}the incubation is too long.")
        return _uninoculated(row, prefix, kind, incubation)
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
    if kind in CHALLENGE and inoculum < INOCULUM_SMALL:
        raise ValidationError(
            f"{prefix}a non-target organism (inhibition, selectivity or specificity) is "
            "inoculated with at least 100 CFU."
        )
    if kind in LIQUID_CHALLENGE and inoculum < INOCULUM_LIQUID_CHALLENGE:
        raise ValidationError(
            f"{prefix}a non-target organism in a liquid medium is inoculated with at least "
            "10 000 CFU."
        )
    if kind in SMALL_INOCULUM and inoculum > INOCULUM_SMALL:
        raise ValidationError(
            f"{prefix}a check of growth or of indicative reactions is inoculated with not "
            "more than 100 CFU."
        )
    for key in sorted(set(FIELD_LABELS) - FIELDS[kind]):
        if _given(row, key):
            raise ValidationError(
                f'{prefix}"{PROPERTY_LABELS[kind]}" takes no {FIELD_LABELS[key]}: clear it.'
            )
    if kind in AGAINST_REFERENCE and reference_medium is None:
        raise ValidationError(
            f"{prefix}name the reference medium inoculated alongside to give a "
            f"{'ratio' if kind == PRODUCTIVITY else 'factor'}."
        )
    result = {
        "property": kind,
        "organism": organism,
        "strain": strain,
        "incubation": incubation,
        "inoculum": plain(inoculum),
    }
    if kind == PRODUCTIVITY:
        return {**result, **_productivity(row, prefix)}
    if kind == SELECTIVITY:
        return {**result, **_selectivity(row, prefix)}
    if kind in SUBCULTURED:
        return {**result, **_subcultured(row, prefix, kind)}
    if kind == SURVIVAL:
        return {**result, **_survival(row, prefix)}
    if kind in ECOMETRIC:
        return {**result, **_ecometric(row, prefix, kind)}
    colonies = row.get("colonies") or []
    reference = _decimal(row.get("reference"), "The count on the approved lot", prefix)
    observation = row.get("observation") or ""
    if kind == COUNTED:
        _plates(colonies, prefix)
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
    allowed, passing = OBSERVED[kind]
    if observation not in allowed:
        raise ValidationError(f"{prefix}record what was observed.")
    result.update(observation=observation, passed=observation in passing)
    return result


def evaluate_all(rows, compared_with=None, reference_medium=None):
    """Every result of a check, evaluated; and whether the check passed."""
    if not rows:
        raise ValidationError("Record at least one result.")
    if len(rows) > RESULTS_MAX:
        raise ValidationError(f"A check has at most {RESULTS_MAX} results.")
    results = [
        evaluate(row, n, compared_with, reference_medium) for n, row in enumerate(rows, start=1)
    ]
    keys = [
        (r["property"], r["organism"].casefold(), r["strain"].casefold())
        for r in results
        if r["property"] not in UNINOCULATED
    ]
    if len(keys) != len(set(keys)):
        raise ValidationError("Each organism and strain is checked once for each property.")
    incubations = [r["incubation"].casefold() for r in results if r["property"] in UNINOCULATED]
    if len(incubations) != len(set(incubations)):
        raise ValidationError("The sterility of the medium is checked once for each incubation.")
    return results, all(r["passed"] for r in results)


def _plates_text(colonies):
    return ("plates " if len(colonies) > 1 else "plate ") + ", ".join(str(c) for c in colonies)


def result_text(result):
    """What a stored result found, in words."""
    kind = result["property"]
    if kind == COUNTED:
        basis = "the approved lot's count" if result.get("reference") else "the inoculum"
        return (
            f"{result['mean']} CFU ({_plates_text(result['colonies'])}), "
            f"{recovery_percent(result)} % of {basis} ({result['expected']} CFU)"
        )
    if kind == PRODUCTIVITY:
        return (
            f"Ratio {result['ratio']}: {sum(result['colonies'])} colonies on the medium "
            f"({_plates_text(result['colonies'])}), {sum(result['reference_colonies'])} on the "
            f"reference medium ({_plates_text(result['reference_colonies'])}); minimum "
            f"{result['minimum']}"
        )
    if kind == SELECTIVITY:
        reference = power_of_ten(result["reference_dilution"])
        if result["at_least"]:
            medium = f"no growth on the medium from {power_of_ten(result['lowest_dilution'])}"
            factor = f"at least {result['factor']}"
        else:
            medium = f"growth on the medium to {power_of_ten(result['medium_dilution'])}"
            factor = result["factor"]
        return (
            f"Factor {factor}: growth on the reference medium to {reference}, {medium}; "
            f"minimum {result['minimum']}"
        )
    if kind in SUBCULTURED:
        if result["observation"] == CONFLUENT:
            found = "Confluent growth on the subculture"
        else:
            count = result["colonies"][0]
            found = f"{count} colon{'y' if count == 1 else 'ies'} on the subculture"
        if kind == LIQUID_INHIBITION:
            return f"{found}; fewer than {result['fewer_than']} pass"
        text = f"{found}; at least {result['minimum']} pass"
        if result.get("mixed_with"):
            text += f"; in the same tube: {result['mixed_with']}"
        return text
    if kind == SURVIVAL:
        return (
            f"{sum(result['colonies'])} colonies after holding "
            f"({_plates_text(result['colonies'])}) against {sum(result['initial_colonies'])} "
            f"at the start ({_plates_text(result['initial_colonies'])}): "
            f"{survival_change(result)} %; within ±{SURVIVAL_PERCENT} % passes"
        )
    if kind in ECOMETRIC:
        if kind == ECOMETRIC_GROWTH:
            return f"Absolute growth index {result['index']}; at least {result['minimum']} passes"
        return f"Absolute growth index {result['index']}; at most {result['maximum']} passes"
    if kind == STERILITY:
        grown, units, allowed = result["units_grown"], result["units"], result["maximum"]
        passes = "none" if allowed == "0" else f"{allowed} or fewer"
        return (
            f"{grown} of {units} unit{'' if units == 1 else 's'} with growth; passes with {passes}"
        )
    return OBSERVATION_LABELS[result["observation"]]
