"""The most probable number of a serial dilution test (core.mpn) and the plate count that gives it
(core.plate_counts, rule mpn).

Pure rules, no database. The MPNs are checked against the tables of the FDA Bacteriological
Analytical Manual, Appendix 2 (August 2023), whose Table 1 gives the same MPNs as the harmonised
Table 4.05-I-3 of the Japanese Pharmacopoeia XVIII, and the rarity indexes against Jarvis,
Wilrich and Wilrich (J. Appl. Microbiol. 109:1660, 2010), Table 1. The confidence limits are this
product's normal approximation to log MPN (the manual's formula), not the manual's tabled limits.
"""

import math
from decimal import Decimal
from fractions import Fraction

import pytest

from core import mpn
from core import plate_counts as pc

TABLE_AMOUNTS = (Fraction(1, 10), Fraction(1, 100), Fraction(1, 1000))


def outcome(tubes, positives, amounts=TABLE_AMOUNTS):
    return [mpn.Tubes(a, tubes, g) for a, g in zip(amounts, positives, strict=True)]


def table_mpn(tubes, positives, amounts=TABLE_AMOUNTS):
    return mpn.two_figures(mpn.estimate(outcome(tubes, positives, amounts)))


# BAM Appendix 2, Table 1 (3 tubes at 0.1, 0.01 and 0.001 g): MPN per g.
TABLE_1 = {
    (0, 0, 1): "3.0",
    (0, 1, 0): "3.0",
    (0, 1, 1): "6.1",
    (0, 2, 0): "6.2",
    (0, 3, 0): "9.4",
    (1, 0, 0): "3.6",
    (1, 0, 1): "7.2",
    (1, 0, 2): "11",
    (1, 1, 0): "7.4",
    (1, 1, 1): "11",
    (1, 2, 0): "11",
    (1, 2, 1): "15",
    (1, 3, 0): "16",
    (2, 0, 0): "9.2",
    (2, 0, 1): "14",
    (2, 0, 2): "20",
    (2, 1, 0): "15",
    (2, 1, 1): "20",
    (2, 1, 2): "27",
    (2, 2, 0): "21",
    (2, 2, 1): "28",
    (2, 2, 2): "35",
    (2, 3, 0): "29",
    (2, 3, 1): "36",
    (3, 0, 0): "23",
    (3, 0, 1): "38",
    (3, 0, 2): "64",
    (3, 1, 0): "43",
    (3, 1, 1): "75",
    (3, 1, 2): "120",
    (3, 1, 3): "160",
    (3, 2, 0): "93",
    (3, 2, 1): "150",
    (3, 2, 2): "210",
    (3, 2, 3): "290",
    (3, 3, 0): "240",
    (3, 3, 1): "460",
    (3, 3, 2): "1100",
}

# BAM Appendix 2, Table 2 (5 tubes at the same amounts), a sample across its range.
TABLE_2 = {
    (0, 0, 1): "1.8",
    (1, 0, 0): "2.0",
    (2, 1, 1): "9.2",
    (3, 2, 1): "17",
    (4, 2, 1): "26",
    (4, 5, 1): "48",
    (5, 0, 0): "23",
    (5, 2, 4): "150",
    (5, 4, 5): "430",
    (5, 5, 3): "920",
    (5, 5, 4): "1600",
}


@pytest.mark.parametrize("positives, expected", TABLE_1.items())
def test_the_mpn_of_each_outcome_of_the_manual_s_three_tube_table(positives, expected):
    assert format(table_mpn(3, positives), "f") == expected


@pytest.mark.parametrize("positives, expected", TABLE_2.items())
def test_the_mpn_of_outcomes_of_the_manual_s_five_tube_table(positives, expected):
    assert format(table_mpn(5, positives), "f") == expected


def test_the_bounds_of_outcomes_with_no_positive_or_no_negative_tube():
    # Table 1: <3.0 and >1100; Table 2: <1.8 and >1600.
    assert mpn.less_than(outcome(3, (0, 0, 0))) == Decimal("3.0")
    assert mpn.more_than(outcome(3, (3, 3, 3))) == Decimal("1100")
    assert mpn.less_than(outcome(5, (0, 0, 0))) == Decimal("1.8")
    assert mpn.more_than(outcome(5, (5, 5, 5))) == Decimal("1600")
    with pytest.raises(mpn.MpnError):
        mpn.estimate(outcome(3, (0, 0, 0)))
    with pytest.raises(mpn.MpnError):
        mpn.estimate(outcome(3, (3, 3, 3)))
    with pytest.raises(mpn.MpnError, match="two tubes"):
        mpn.less_than([mpn.Tubes(Fraction(1), 1, 0)])


def test_other_amounts_scale_the_table_as_the_manual_converts_it():
    # "if the inocula were 0.01, 0.001 and 0.0001 ... (3, 1, 0) ... 43/g by 10 ... 430/g".
    amounts = (Fraction(1, 100), Fraction(1, 1000), Fraction(1, 10000))
    assert table_mpn(3, (3, 1, 0), amounts) == Decimal(430)


@pytest.mark.parametrize(
    "positive, per_100_ml",
    [(1, "1.1"), (2, "2.2"), (5, "6.9"), (7, "12"), (9, "23")],
)
def test_a_single_dilution_of_ten_tubes_of_10_ml_matches_table_5(positive, per_100_ml):
    # Table 5 gives MPN per 100 mL; one dilution has the closed form (1/m)·ln(t/(t − g)).
    levels = [mpn.Tubes(Fraction(10), 10, positive)]
    per_ml = mpn.estimate(levels)
    assert abs(float(per_ml) - math.log(10 / (10 - positive)) / 10) < 1e-12
    assert mpn.two_figures(per_ml * 100) == Decimal(per_100_ml)
    assert mpn.more_than([mpn.Tubes(Fraction(10), 10, 10)]) * 100 == Decimal("23.0")


@pytest.mark.parametrize(
    "positives, index, category",
    [
        ((0, 1, 0), "0.087", 1),
        ((1, 0, 0), "1.000", 1),
        ((1, 0, 1), "0.021", 2),
        ((1, 1, 0), "0.211", 1),
        ((2, 1, 1), "0.019", 2),
        ((3, 1, 2), "0.021", 2),
        ((3, 2, 1), "0.420", 1),
        ((3, 2, 2), "0.068", 1),
    ],
)
def test_the_rarity_index_and_category_of_jarvis_table_1(positives, index, category):
    levels = outcome(3, positives, (Fraction(1), Fraction(1, 10), Fraction(1, 100)))
    value = mpn.rarity(levels, mpn.estimate(levels))
    assert value.quantize(Decimal("0.001")) == Decimal(index)
    assert mpn.category(value) == category


def test_an_outcome_against_the_dilution_series_is_extremely_rare():
    # Jarvis et al.: 0-5-10 of ten tubes strongly contradicts the dilutions.
    levels = outcome(10, (0, 5, 10), (Fraction(1), Fraction(1, 10), Fraction(1, 100)))
    value = mpn.rarity(levels, mpn.estimate(levels))
    assert value < Decimal("1e-10")
    assert mpn.category(value) == 3
    assert (mpn.category(Decimal("0.05")), mpn.category(Decimal("0.0499"))) == (1, 2)
    assert (mpn.category(Decimal("0.01")), mpn.category(Decimal("0.0099"))) == (2, 3)


def test_the_approximate_limits_follow_the_manual_s_formula():
    levels = outcome(3, (3, 1, 0))
    estimate = mpn.estimate(levels)
    lam = float(estimate)
    # B = Σ g·m²·T/(T − 1)²; standard error of log10 MPN = 1/(ln 10 · MPN · √B).
    b = sum(
        g * float(m) ** 2 * math.exp(-lam * float(m)) / (math.exp(-lam * float(m)) - 1) ** 2
        for m, g in zip(TABLE_AMOUNTS, (3, 1, 0), strict=True)
    )
    se = 1 / (math.log(10) * lam * math.sqrt(b))
    low, high = mpn.limits(levels, estimate)
    assert float(low) == pytest.approx(10 ** (math.log10(lam) - 1.96 * se), rel=0.05)
    assert float(high) == pytest.approx(10 ** (math.log10(lam) + 1.96 * se), rel=0.05)
    assert (low, high) == (Decimal("9.8"), Decimal("190"))


@pytest.mark.parametrize(
    "value, rounded",
    [
        ("3.008", "3.0"),
        ("0.9405", "0.94"),
        ("42.73", "43"),
        ("9.96", "10"),
        ("99.5", "100"),
        ("1098.4", "1100"),
        ("0.000017349", "0.000017"),
        ("245", "250"),
    ],
)
def test_two_significant_figures_round_half_up(value, rounded):
    assert format(mpn.two_figures(Decimal(value)), "f") == rounded


def test_the_estimate_is_the_same_on_every_run():
    levels = outcome(5, (4, 2, 1))
    assert len({mpn.estimate(levels) for _ in range(3)}) == 1
    assert mpn.estimate(levels).adjusted() == 1  # about 26


# The plate count that gives a most probable number ------------------------------------------

MPN_COUNT = {
    "schema": pc.SCHEMA_V2,
    "rule": pc.MPN,
    "medium": "Synthetic lauryl sulfate tryptose broth",
    "plates": 3,
    "temperature_low": "34",
    "temperature_high": "36",
    "min_hours": 46,
    "max_hours": 50,
}
PROCEDURE = pc.parse(MPN_COUNT)
INOCULATED = [
    {"factor": "100", "volume": "1", "tubes": 3},
    {"factor": "10", "volume": "1", "tubes": 3},
    {"factor": "1000", "volume": "1", "tubes": 3},
]


def mpn_count(*positives, rows=INOCULATED):
    return pc.calculate(PROCEDURE, pc.read(pc.plated(PROCEDURE, rows), list(positives)))


def test_an_mpn_plate_count_parses_and_round_trips():
    assert PROCEDURE.as_data() == MPN_COUNT
    assert (PROCEDURE.mpn, PROCEDURE.weighted, PROCEDURE.count_limit) == (True, False, None)
    assert PROCEDURE.vessels == "tubes"
    assert PROCEDURE.units == ("MPN/g", "MPN/mL")
    assert "most likely" in PROCEDURE.method_text
    assert pc.problems(MPN_COUNT) == []


@pytest.mark.parametrize(
    "change, message",
    [
        ({"plates": 0}, "Tubes at each dilution"),
        ({"rule": "weighted"}, "Choose how the count is calculated"),
        ({"count_limit": 250}, "not a valid"),
        ({"count_low": 15, "count_high": 300}, "Choose how the count is calculated"),
    ],
)
def test_an_invalid_mpn_plate_count_is_refused(change, message):
    with pytest.raises(pc.PlateCountError, match=message):
        pc.parse({**MPN_COUNT, **change})


def test_tubes_are_checked_against_the_method_and_sorted():
    inoculated = pc.plated(PROCEDURE, INOCULATED)
    assert [d.factor for d in inoculated] == [10, 100, 1000]
    assert all(d.tubes and d.plates == 3 for d in inoculated)
    assert [d.amount for d in inoculated] == list(TABLE_AMOUNTS)
    with pytest.raises(pc.PlateCountError, match="inoculates at least 3 tubes"):
        pc.plated(PROCEDURE, [{"factor": "10", "volume": "1", "tubes": 2}])
    with pytest.raises(pc.PlateCountError, match="number of tubes"):
        pc.plated(PROCEDURE, [{"factor": "10", "volume": "1", "plates": 3}])
    with pytest.raises(pc.PlateCountError, match="volume in each tube"):
        pc.plated(PROCEDURE, [{"factor": "10", "volume": "0", "tubes": 3}])
    with pytest.raises(pc.PlateCountError, match="inoculated once"):
        pc.plated(PROCEDURE, [{"factor": "10", "volume": "1", "tubes": 3}] * 2)
    single = pc.parse({**MPN_COUNT, "plates": 1})
    with pytest.raises(pc.PlateCountError, match="at least two tubes"):
        pc.plated(single, [{"factor": "10", "volume": "1", "tubes": 1}])


def test_positive_tubes_are_whole_and_at_most_the_tubes():
    inoculated = pc.plated(PROCEDURE, INOCULATED)
    with pytest.raises(pc.PlateCountError, match="0 to 3 tubes are positive"):
        pc.read(inoculated, [4, 0, 0])
    with pytest.raises(pc.PlateCountError, match="number of positive tubes"):
        pc.read(inoculated, ["two", 0, 0])
    with pytest.raises(pc.PlateCountError, match="number of positive tubes"):
        pc.read(inoculated, [True, 0, 0])
    with pytest.raises(pc.PlateCountError, match="every dilution"):
        pc.read(inoculated, [1, 0])
    assert [d.positive for d in pc.read(inoculated, ["3", 1, 0])] == [3, 1, 0]


def test_the_count_is_the_mpn_with_its_limits_and_rarity():
    count = mpn_count(3, 1, 0)
    assert (count.value, count.text, count.less_than) == (Decimal(43), "43", False)
    record = count.record()
    assert record == {
        "rule": "mpn",
        "tubes": [
            {"factor": "10", "volume": "1", "tubes": 3, "positive": 3},
            {"factor": "100", "volume": "1", "tubes": 3, "positive": 1},
            {"factor": "1000", "volume": "1", "tubes": 3, "positive": 0},
        ],
        "mpn": "42.7288…",
        "limits": ["9.8", "190"],
        "rarity": "1.0",
        "category": 1,
        "less_than": False,
    }
    text = count.explanation("MPN/g")
    assert "1 in 100 (0.01 g in each tube): 1 of 3" in text
    assert "42.7288… MPN/g, rounded to two significant figures: 43 MPN/g" in text
    assert "limits 9.8 to 190 MPN/g" in text
    assert "category 1" in text


def test_a_rare_outcome_is_counted_and_marked():
    count = mpn_count(1, 1, 1)
    assert (count.text, count.category) == ("11", 3)
    assert "expected extremely rarely" in count.explanation("MPN/mL")
    assert "mL in each tube" in count.explanation("MPN/mL")


def test_no_positive_tube_is_less_than_the_mpn_of_one():
    count = mpn_count(0, 0, 0)
    assert (count.value, count.text, count.less_than) == (Decimal("3.0"), "<3.0", True)
    assert count.record()["mpn"] is None and count.record()["category"] is None
    assert "No tube is positive" in count.explanation("MPN/g")
    assert pc.lower_bound(PROCEDURE, count.dilutions) is None


def test_every_tube_positive_gives_no_count_and_shows_more_than():
    read = pc.read(pc.plated(PROCEDURE, INOCULATED), [3, 3, 3])
    with pytest.raises(pc.NotCountable, match="more than 1100 per g or mL"):
        pc.calculate(PROCEDURE, read)
    bound = pc.lower_bound(PROCEDURE, read)  # unrounded, reported as >1100
    assert Fraction(1098) < bound < Fraction(1100)
    assert pc.lower_bound(PROCEDURE, pc.read(pc.plated(PROCEDURE, INOCULATED), [3, 3, 2])) is None


def test_stored_tubes_round_trip_with_their_positive_tubes():
    read = pc.read(pc.plated(PROCEDURE, INOCULATED), [3, 2, 0])
    stored = [d.as_data() for d in read]
    assert stored[1] == {"factor": "100", "volume": "1", "tubes": 3, "positive": 2}
    assert pc.from_data(stored) == read
    assert pc.readings(read) == [3, 2, 0]
    unread = [d.as_data() for d in pc.plated(PROCEDURE, INOCULATED)]
    assert "positive" not in unread[0]
    assert pc.from_data(unread)[0].counts == ()


def test_tubes_and_plates_are_not_mixed():
    plates = pc.parse(
        {
            "schema": pc.SCHEMA,
            "medium": "Synthetic agar",
            "plates": 2,
            "count_limit": 250,
            "temperature_low": "30",
            "temperature_high": "35",
            "min_hours": 72,
            "max_hours": 120,
        }
    )
    tubes = pc.read(pc.plated(PROCEDURE, INOCULATED), [1, 0, 0])
    with pytest.raises(pc.PlateCountError, match="Count the plates"):
        pc.calculate(plates, tubes)
    dishes = pc.read(pc.plated(plates, [{"factor": "10", "volume": "1", "plates": 2}]), [[1, 2]])
    with pytest.raises(pc.PlateCountError, match="Read the tubes"):
        pc.calculate(PROCEDURE, dishes)


def test_dilutions_too_far_apart_are_refused():
    # 1 in 1 and 1 in 10^8 leave the MPN between them undecided: refused when inoculated.
    with pytest.raises(pc.PlateCountError, match="at most 1000 times"):
        pc.plated(
            PROCEDURE,
            [
                {"factor": "1", "volume": "1", "tubes": 3},
                {"factor": "100000000", "volume": "1", "tubes": 3},
            ],
        )
    # 1000-fold apart is still a design.
    wide = pc.plated(
        PROCEDURE,
        [{"factor": "1", "volume": "1", "tubes": 3}, {"factor": "1000", "volume": "1", "tubes": 3}],
    )
    count = pc.calculate(PROCEDURE, pc.read(wide, [3, 0]))
    assert count.limits[0] < count.value < count.limits[1]


def test_extreme_arithmetic_is_a_refusal_never_a_crash():
    # Beyond what the design guard allows, the arithmetic still never escapes as an error.
    levels = [mpn.Tubes(Fraction(1), 3, 3), mpn.Tubes(Fraction(1, 10**8), 3, 0)]
    estimate = mpn.estimate(levels)
    low, high = mpn.limits(levels, estimate)  # an upper limit of 40 digits and more
    assert high > Decimal(10) ** 30 and format(high, "f").isdigit()
    assert mpn.rarity(levels, estimate) > 0
    # A probability that underflows to 0 at its most likely count is 0 to the power 0, 1.
    assert mpn._power(Decimal(0), 0) == 1
    assert mpn.two_figures(Decimal("123456789012345678901234567890123456789012345")) == Decimal(
        "120000000000000000000000000000000000000000000"
    )
    assert mpn.figures(Decimal("42.72881")) == "42.7288…"
    assert mpn.figures(Decimal("93.0")) == "93.0000"


def test_every_tube_positive_shows_more_than_the_unrounded_bound():
    five = pc.parse({**MPN_COUNT, "plates": 5})
    rows = [{**row, "tubes": 5} for row in INOCULATED]
    read = pc.read(pc.plated(five, rows), [5, 5, 5])
    bound = pc.lower_bound(five, read)
    # Reported as >1600, the tubes show more than 1609.4…: a limit of 1605 is not met.
    assert mpn.two_figures(Decimal(bound.numerator) / bound.denominator) == Decimal(1600)
    assert Fraction(1605) < bound < Fraction(1610)
