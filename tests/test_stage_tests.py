"""Acceptance tables in stages (core.stage_tests).

Pure rules, no database: the harmonised dissolution tables built from a line's limits, the stage
a test reaches and when it may be submitted, inclusive bounds, half-up rounding of each unit and
of the mean, units recorded after a stage is met, a unit that fails every stage on its own, and
the tables this product refuses to judge.
"""

from decimal import Decimal

import pytest

from core import stage_tests as st

D = Decimal
Q80 = st.parse(st.preset(st.IMMEDIATE, D("80"), None, "%"))
RANGE = st.parse(st.preset(st.EXTENDED, D("20"), D("40"), "% of label claim"))
ACID = st.parse(st.preset(st.ACID, None, D("10"), "%"))


def values(*items):
    return [D(str(v)) for v in items]


def test_the_q_table_follows_the_harmonised_wording():
    assert Q80.totals == (6, 12, 24)
    assert Q80.name == "Quantity Q = 80 %"
    assert Q80.lines("%") == [
        ("Stage 1", "6 units: each unit ≥ 85 %"),
        ("Stage 2", "6 more units: mean of 12 units ≥ 80 %; no unit < 65 %"),
        (
            "Stage 3",
            "12 more units: mean of 24 units ≥ 80 %; at most 2 of 24 units < 65 %; no unit < 55 %",
        ),
    ]
    assert Q80.final_mean.lower == D("80") and Q80.final_mean.upper is None


def test_the_range_and_acid_tables():
    assert RANGE.lines("%")[1] == (
        "Stage 2",
        "6 more units: mean of 12 units 20 – 40 %; no unit outside 10 – 50 %",
    )
    assert RANGE.lines("%")[2][1].endswith(
        "at most 2 of 24 units outside 10 – 50 %; no unit outside 0 – 60 %"
    )
    assert ACID.lines("%") == [
        ("Stage 1", "6 units: each unit ≤ 10 %"),
        ("Stage 2", "6 more units: mean of 12 units ≤ 10 %; no unit > 25 %"),
        ("Stage 3", "12 more units: mean of 24 units ≤ 10 %; no unit > 25 %"),
    ]
    final = st.parse(st.preset(st.EXTENDED, D("75"), None, "%"))
    assert final.lines("%")[0] == ("Stage 1", "6 units: each unit ≥ 75 %")


def test_the_table_round_trips_as_stored():
    data = st.preset(st.IMMEDIATE, D("75.5"), None, "%")
    assert st.parse(data).data() == data
    assert data["stages"][0] == {
        "units": 6,
        "criteria": [{"of": "units", "lower": "80.5", "upper": None, "outside": 0}],
    }


@pytest.mark.parametrize(
    ("kind", "lower", "upper", "unit", "message"),
    [
        (st.IMMEDIATE, D("80"), None, "mg", "percent of the labelled content"),
        (st.IMMEDIATE, None, D("80"), "%", "Q as the lower limit"),
        (st.IMMEDIATE, D("80"), D("100"), "%", "Q as the lower limit"),
        (st.EXTENDED, None, None, "%", "range as the limits"),
        (st.ACID, D("1"), D("10"), "%", "upper limit, with no lower"),
        (st.ACID, None, D("25"), "%", "below 25"),
        ("other", D("80"), None, "%", "Choose an acceptance table"),
    ],
)
def test_presets_refuse_limits_they_cannot_read(kind, lower, upper, unit, message):
    with pytest.raises(st.StageTableError, match=message):
        st.preset(kind, lower, upper, unit)


def test_stage_one_met_conforms_with_six_units():
    progress = Q80.progress(values(85, 90, 88, 91, 86, 87), 0, "%")
    assert progress.complete and progress.conforms is True
    assert (progress.reached, progress.due, progress.mean) == (1, 6, D("88"))
    assert progress.optional  # units of stage 2 may still be recorded
    assert [s.status for s in progress.stages] == [st.MET, st.NOT_REACHED, st.NOT_REACHED]
    assert progress.stages[0].criteria == (("each unit ≥ 85 %", True),)


def test_bounds_include_the_boundary_and_units_are_rounded_half_up():
    # 84.5 rounds to 85: it meets "each unit >= Q + 5" at Q = 80, rounded to whole numbers.
    assert Q80.progress(values(84.5, 90, 90, 90, 90, 90), 0).conforms is True
    # Without rounding the exact value is compared.
    progress = Q80.progress(values(84.5, 90, 90, 90, 90, 90), None)
    assert not progress.complete and progress.due == 12 and progress.reached == 2
    assert Q80.progress(values(84.4, 90, 90, 90, 90, 90), 0).due == 12


def test_stage_one_not_met_asks_for_the_units_of_stage_two():
    first = values(84, 90, 88, 91, 86, 87)
    progress = Q80.progress(first, 0)
    assert not progress.complete and progress.conforms is None
    assert (progress.reached, progress.due, progress.optional) == (2, 12, False)
    assert [s.status for s in progress.stages] == [st.NOT_MET, st.IN_PROGRESS, st.NOT_REACHED]
    part = Q80.progress(first + values(80, 80), 0)
    assert (part.reached, part.due, part.complete) == (2, 12, False)
    met = Q80.progress(first + values(70, 78, 80, 82, 81, 79), 0)
    # Mean of 12: 996 / 12 = 83; no unit below 65.
    assert met.complete and met.conforms is True and met.mean == D("83") and met.reached == 2


def test_the_mean_is_calculated_from_the_values_then_rounded():
    # 12 units: mean 958.6 / 12 = 79.883.. rounds to 80 at whole numbers, 79.9 at one place.
    units = values(84, 80, 80, 80, 80, 80, 80, 80, 79.6, 79, 78, 78)
    assert Q80.progress(units, 0).conforms is True
    third = Q80.progress(units, 1)
    assert third.due == 24 and not third.complete


def test_stage_three_decides_and_its_failure_is_final():
    first = values(84, 90, 88, 91, 86, 87)
    second = values(60, 78, 80, 82, 81, 79)  # a unit below Q - 15: stage 2 is not met
    assert Q80.progress(first + second, 0).due == 24
    third_ok = values(80, 81, 82, 83, 84, 85, 64, 80, 80, 80, 80, 80)
    done = Q80.progress(first + second + third_ok, 0)
    # Two units below 65 (60 and 64) are allowed at stage 3; none below 55.
    assert done.complete and done.conforms is True and done.reached == 3 and not done.optional
    third_bad = values(80, 81, 82, 83, 84, 85, 64, 63, 80, 80, 80, 80)
    failed = Q80.progress(first + second + third_bad, 0)
    assert failed.complete and failed.conforms is False
    assert failed.stages[2].status == st.NOT_MET
    assert failed.stages[2].criteria[1] == ("at most 2 of 24 units < 65", False)


def test_units_recorded_after_a_met_stage_are_judged_by_the_next_stage():
    first = values(85, 90, 88, 91, 86, 87)
    part = Q80.progress(first + values(90), 0)
    assert (part.reached, part.due, part.complete) == (2, 12, False)
    assert part.stages[0].status == st.MET
    worse = Q80.progress(first + values(90, 90, 90, 60, 90, 90), 0)
    assert worse.due == 24 and not worse.complete  # stage 2 not met: stage 3 is due


def test_no_more_units_than_the_table_tests():
    with pytest.raises(st.StageTableError, match="at most 24 units"):
        Q80.progress([D(90)] * 25, 0)
    assert Q80.progress([], 0).due == 6
    assert Q80.progress([], 0).stages[0].status == st.IN_PROGRESS


def test_a_unit_fails_alone_only_when_no_stage_can_be_met_with_it():
    assert Q80.fails_alone(D("54"), 0)
    assert Q80.fails_alone(D("54.4"), 0)
    assert not Q80.fails_alone(D("54.5"), 0)  # rounds to 55
    assert not Q80.fails_alone(D("70"), 0)
    assert ACID.fails_alone(D("26"), 0) and not ACID.fails_alone(D("25"), 0)
    assert RANGE.fails_alone(D("61"), 0) and RANGE.fails_alone(D("-1"), 0)
    assert not RANGE.fails_alone(D("60"), 0)


def test_the_range_table_judges_both_sides():
    first = values(20, 40, 30, 30, 30, 30)
    assert RANGE.progress(first, 0).conforms is True
    high = values(20, 41, 30, 30, 30, 30)
    assert RANGE.progress(high, 0).due == 12
    second = values(50, 30, 30, 30, 30, 30)  # 50 is 10 outside: allowed at stage 2
    assert RANGE.progress(high + second, 0).conforms is True
    second_bad = values(51, 30, 30, 30, 30, 30)
    assert RANGE.progress(high + second_bad, 0).due == 24


def test_the_acid_stage():
    assert ACID.progress(values(10, 0, 2, 3, 4, 5), 0).conforms is True
    progress = ACID.progress(values(11, 0, 2, 3, 4, 5, 25, 0, 0, 0, 0, 0), 0)
    assert progress.conforms is True and progress.mean == D("4")
    assert ACID.progress(values(11, 0, 2, 3, 4, 5, 26, 0, 0, 0, 0, 0), 0).due == 24


def _table(**changes):
    data = st.preset(st.IMMEDIATE, D("80"), None, "%")
    data.update(changes)
    return data


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (None, "not one this product can judge"),
        ({**_table(), "extra": 1}, "not one this product can judge"),
        (_table(schema="oq.stage-table/9"), "not one this product can judge"),
        (_table(name=" "), "needs a name"),
        (_table(stages=[]), "2 or 3 stages"),
        (_table(stages=[{"units": 6, "criteria": [{"of": "mean"}]}] * 2), "incomplete"),
        (
            _table(
                stages=[
                    {
                        "units": 11,
                        "criteria": [{"of": "units", "lower": "1", "upper": None, "outside": 0}],
                    },
                    {
                        "units": 6,
                        "criteria": [{"of": "mean", "lower": "1", "upper": None, "outside": 0}],
                    },
                ]
            ),
            "Stage 1 units must be a whole number from 1 to 10",
        ),
        (
            _table(
                stages=[
                    {
                        "units": 6,
                        "criteria": [{"of": "units", "lower": "1", "upper": None, "outside": 0}],
                    },
                    {
                        "units": 6,
                        "criteria": [{"of": "units", "lower": "1", "upper": None, "outside": 1}],
                    },
                ]
            ),
            "last stage states one criterion on the mean",
        ),
        (
            _table(
                stages=[
                    {
                        "units": 6,
                        "criteria": [{"of": "units", "lower": "1e2", "upper": "1", "outside": 0}],
                    },
                    {
                        "units": 6,
                        "criteria": [{"of": "mean", "lower": "1", "upper": None, "outside": 0}],
                    },
                ]
            ),
            "lower bound above its upper bound",
        ),
        (
            _table(
                stages=[
                    {
                        "units": 6,
                        "criteria": [{"of": "units", "lower": 1, "upper": None, "outside": 0}],
                    },
                    {
                        "units": 6,
                        "criteria": [{"of": "mean", "lower": "1", "upper": None, "outside": 0}],
                    },
                ]
            ),
            "decimal string",
        ),
        (
            _table(
                stages=[
                    {
                        "units": 6,
                        "criteria": [{"of": "units", "lower": "NaN", "upper": None, "outside": 0}],
                    },
                    {
                        "units": 6,
                        "criteria": [{"of": "mean", "lower": "1", "upper": None, "outside": 2}],
                    },
                ]
            ),
            "finite",
        ),
        (
            _table(
                stages=[
                    {
                        "units": 10,
                        "criteria": [{"of": "units", "lower": "1", "upper": None, "outside": 0}],
                    },
                    {
                        "units": 24,
                        "criteria": [{"of": "mean", "lower": "1", "upper": None, "outside": 0}],
                    },
                ]
            ),
            "at most 30 units",
        ),
        (
            _table(
                stages=[
                    {
                        "units": 6,
                        "criteria": [{"of": "units", "lower": None, "upper": None, "outside": 0}],
                    },
                    {
                        "units": 6,
                        "criteria": [{"of": "mean", "lower": "1", "upper": None, "outside": 0}],
                    },
                ]
            ),
            "needs a lower or an upper bound",
        ),
        (
            _table(
                stages=[
                    {
                        "units": 6,
                        "criteria": [{"of": "units", "lower": "1", "upper": None, "outside": True}],
                    },
                    {
                        "units": 6,
                        "criteria": [{"of": "mean", "lower": "1", "upper": None, "outside": 0}],
                    },
                ]
            ),
            "units outside must be a whole number",
        ),
    ],
)
def test_tables_that_cannot_be_judged_are_refused(data, message):
    with pytest.raises(st.StageTableError, match=message):
        st.parse(data)
    assert st.problems(data)


def test_units_that_no_open_stage_can_accept_cannot_conform():
    # Three of six units below Q - 15: stage 2 allows none, stage 3 at most two.
    assert Q80.cannot_conform(values(60, 60, 60, 90, 90, 90), 0)
    assert not Q80.cannot_conform(values(60, 60, 90, 90, 90, 90), 0)
    # A unit below Q - 25 fails stage 3 with any count.
    assert Q80.cannot_conform(values(54), 0)
    # Stage 1 not met is not a failure: stages 2 and 3 can still accept these units.
    assert not Q80.cannot_conform(values(84, 90, 88, 91, 86, 87), 0)
    # Once 12 units are recorded, only stage 3 is still open to them.
    twelve = values(84, 90, 88, 91, 86, 87, 60, 64, 80, 80, 80, 80)
    assert not Q80.cannot_conform(twelve, 0)
    assert Q80.cannot_conform(twelve[:-1] + values(63), 0)
    assert RANGE.cannot_conform(values(5, 5, 5), 0)
    assert not RANGE.cannot_conform(values(5, 5), 0)
    assert not ACID.cannot_conform(values(20, 20, 20), 0)
    assert ACID.cannot_conform(values(26), 0)
