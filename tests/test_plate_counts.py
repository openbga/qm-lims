"""The plate count of a method version and the count calculated from plates (core.plate_counts).

Pure rules, no database: the harmonised pharmacopoeial selection of the dilution showing the most
colonies below the limit, the arithmetic mean times the factor divided by the volume, half-up
rounding, and this product's choices for plates with no colony and plates that cannot be counted.
"""

from decimal import Decimal

import pytest

from core import plate_counts as pc

TAMC = {
    "schema": pc.SCHEMA,
    "medium": "Synthetic casein soya bean digest agar",
    "plates": 2,
    "count_limit": 250,
    "temperature_low": "30",
    "temperature_high": "35",
    "min_hours": 72,
    "max_hours": 120,
}
PROCEDURE = pc.parse(TAMC)
PLATED = [
    {"factor": "10", "volume": "1", "plates": 2},
    {"factor": "100", "volume": "1", "plates": 2},
]


def count(*counts, rows=PLATED, procedure=PROCEDURE):
    return pc.calculate(procedure, pc.read(pc.plated(procedure, rows), list(counts)))


def test_a_valid_plate_count_parses_and_round_trips():
    assert PROCEDURE.as_data() == TAMC
    assert PROCEDURE.temperature_text == "30 to 35 °C"
    assert PROCEDURE.hours_text == "72 to 120 hours"
    assert pc.problems(None) == []
    assert pc.problems(TAMC) == []


@pytest.mark.parametrize(
    "change, message",
    [
        ({"plates": 0}, "Plates at each dilution"),
        ({"count_limit": 0}, "Colony limit"),
        ({"temperature_low": "36"}, "temperature range"),
        ({"temperature_low": "30.25"}, "decimal places"),
        ({"min_hours": 130}, "latest reading cannot come before"),
        ({"max_hours": 721}, "Latest reading"),
        ({"medium": " agar"}, "surrounding spaces"),
        ({"medium": ""}, "Name the medium"),
        ({"extra": 1}, "not a valid"),
    ],
)
def test_an_invalid_plate_count_is_refused(change, message):
    data = {**TAMC, **change}
    with pytest.raises(pc.PlateCountError, match=message):
        pc.parse(data)
    assert pc.problems(data)


def test_temperatures_are_inclusive():
    PROCEDURE.check_temperature(Decimal("30.0"), "in")
    PROCEDURE.check_temperature(Decimal("35"), "in")
    with pytest.raises(pc.PlateCountError, match="29.9 °C as the plates went in"):
        PROCEDURE.check_temperature(Decimal("29.9"), "as the plates went in")


def test_plating_is_checked_against_the_method_and_sorted():
    rows = [
        {"factor": "100", "volume": "1", "plates": 2},
        {"factor": "10", "volume": "1", "plates": 3},
    ]
    plated = pc.plated(PROCEDURE, rows)
    assert [d.factor for d in plated] == [Decimal(10), Decimal(100)]
    for bad, message in [
        ([{"factor": "10", "volume": "1", "plates": 1}], "at least 2 plates"),
        ([{"factor": "0.5", "volume": "1", "plates": 2}], "factor is 1"),
        ([{"factor": "10", "volume": "0", "plates": 2}], "more than 0"),
        (PLATED + [{"factor": "10", "volume": "1", "plates": 2}], "same factor"),
        ([], "Plate 1 to"),
        ([{"factor": "1e3", "volume": "1", "plates": 2}], "plain number"),
    ]:
        with pytest.raises(pc.PlateCountError, match=message):
            pc.plated(PROCEDURE, bad)


def test_the_dilution_with_the_most_colonies_below_the_limit_is_used():
    # 1 in 10: 180 and 196 (mean 188); 1 in 100: 21 and 17 (mean 19). The 1 in 10 shows more.
    result = count([180, 196], [21, 17])
    assert (result.value, result.less_than, result.dilution.factor) == (
        Decimal(1880),
        False,
        Decimal(10),
    )
    assert result.text == "1880"
    assert "mean of 2 plates 188 × 10 ÷ 1 mL = 1880 CFU/g" in result.explanation("CFU/g")


def test_a_dilution_with_a_plate_at_the_limit_or_too_crowded_is_not_used():
    result = count([250, 240], [26, 31])
    assert (result.value, result.dilution.factor) == (Decimal(2850), Decimal(100))
    result = count(["TNTC", 240], [26, 31])
    assert result.dilution.factor == Decimal(100)


def test_the_mean_is_exact_and_the_count_is_rounded_half_up():
    # (23 + 26) / 2 * 10 = 245: exact. Three plates: (10 + 11 + 11) / 3 * 10 = 106.66... -> 107.
    assert count([23, 26], [2, 3]).value == Decimal(245)
    rows = [{"factor": "10", "volume": "1", "plates": 3}]
    result = count([10, 11, 11], rows=rows)
    assert result.value == Decimal(107)
    assert result.mean_text == "10.6667…"
    # 0.1 mL spread: (5 + 6) / 2 * 10 / 0.1 = 550. Half up: (1 + 2) / 2 * 1 / 1 = 1.5 -> 2.
    assert count([5, 6], rows=[{"factor": "10", "volume": "0.1", "plates": 2}]).value == 550
    assert count([1, 2], rows=[{"factor": "1", "volume": "1", "plates": 2}]).value == 2


def test_two_dilutions_showing_the_same_colonies_use_the_least_diluted():
    result = count([4, 4], [4, 4])
    assert (result.dilution.factor, result.value) == (Decimal(10), Decimal(40))


def test_no_colony_on_any_plate_is_less_than_one_colony_at_the_least_dilution():
    result = count([0, 0], [0, 0])
    assert (result.value, result.less_than, result.text) == (Decimal(10), True, "<10")
    assert "No colony on any plate" in result.explanation("CFU/g")
    # The bound is rounded up so that it stays true: 1 x 10 / 3 mL = 3.33... -> <4.
    result = count([0, 0], rows=[{"factor": "10", "volume": "3", "plates": 2}])
    assert result.text == "<4"


def test_plates_that_cannot_be_counted_give_no_count():
    with pytest.raises(pc.NotCountable, match="No dilution can be counted"):
        count([300, "TNTC"], [260, 270])
    # Countable plates showing nothing beside crowded ones are contradictory.
    with pytest.raises(pc.NotCountable, match="too crowded"):
        count(["TNTC", "TNTC"], [0, 0])


def test_counts_must_be_whole_and_complete():
    plated = pc.plated(PROCEDURE, PLATED)
    for counts, message in [
        ([[1, 2]], "every dilution"),
        ([[1], [2, 3]], "count each of its 2 plates"),
        ([[1.5, 2], [1, 1]], "whole number"),
        ([["-1", 2], [1, 1]], "whole number"),
        ([[100_001, 2], [1, 1]], "at most"),
    ]:
        with pytest.raises(pc.PlateCountError, match=message):
            pc.read(plated, counts)
    read = pc.read(plated, [["12", " tntc "], [0, 1]])
    assert read[0].counts == (12, None)


def test_stored_dilutions_round_trip_with_their_counts():
    read = pc.read(pc.plated(PROCEDURE, PLATED), [[12, "TNTC"], [0, 1]])
    data = [d.as_data() for d in read]
    assert data[0] == {"factor": "10", "volume": "1", "plates": 2, "counts": [12, "TNTC"]}
    assert pc.from_data(data) == read


def test_what_plates_that_cannot_be_counted_show_at_least():
    read = pc.read(pc.plated(PROCEDURE, PLATED), [["TNTC", "TNTC"], [260, "TNTC"]])
    # 1 in 100: least crowded 250 (TNTC read as the limit) x 100 = 25000.
    assert pc.lower_bound(PROCEDURE, read) == 25000
    read = pc.read(pc.plated(PROCEDURE, PLATED), [["TNTC", "TNTC"], [0, 0]])
    assert pc.lower_bound(PROCEDURE, read) == 2500
    read = pc.read(pc.plated(PROCEDURE, PLATED), [[10, 12], [1, 0]])
    assert pc.lower_bound(PROCEDURE, read) is None


def test_only_ascii_digits_are_colonies():
    plated = pc.plated(PROCEDURE, PLATED)
    for text in ("²", "٣", "1²"):
        with pytest.raises(pc.PlateCountError, match="whole number"):
            pc.read(plated, [[text, 1], [0, 0]])


def test_the_less_than_bound_uses_the_dilution_holding_the_most_product():
    # Undiluted at 0.1 mL holds 0.1 g a plate; 1 in 2 at 1 mL holds 0.5 g: the bound is <2.
    rows = [
        {"factor": "1", "volume": "0.1", "plates": 2},
        {"factor": "2", "volume": "1", "plates": 2},
    ]
    result = count([0, 0], [0, 0], rows=rows)
    assert (result.text, result.dilution.factor) == ("<2", Decimal(2))


def test_the_lower_bound_is_exact():
    rows = [{"factor": "10", "volume": "0.3", "plates": 2}]
    read = pc.read(pc.plated(PROCEDURE, rows), [["TNTC", "TNTC"]])
    bound = pc.lower_bound(PROCEDURE, read)
    assert bound == pc.Fraction(25000, 3)  # 8333.33..., not rounded before any comparison
