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
    assert Q80.final.lower == D("80") and Q80.final.upper is None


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


# Uniformity of dosage units by content uniformity (JP 6.02, harmonised): the acceptance value.

LABEL = "% of label claim"


def uniformity(**changes):
    return st.parse(st.preset(st.UNIFORMITY, None, D("15.0"), LABEL, **changes))


CU = uniformity()


def test_the_content_uniformity_table_follows_the_harmonised_text():
    data = st.preset(st.UNIFORMITY, None, D("15"), LABEL)
    assert data == {
        "schema": "oq.stage-table/2",
        "name": "Content uniformity: acceptance value L1 = 15.0, L2 = 25.0, T = 100.0 "
        "% of label claim",
        "reference": {"target": "100.0", "lower": "98.5", "upper": "101.5"},
        "stages": [
            {"units": 10, "criteria": [{"of": "acceptance_value", "k": "2.4", "upper": "15.0"}]},
            {
                "units": 20,
                "criteria": [
                    {"of": "acceptance_value", "k": "2.0", "upper": "15.0"},
                    {"of": "deviation", "percent": "25.0", "outside": 0},
                ],
            },
        ],
    }
    assert st.parse(data).data() == data
    assert CU.totals == (10, 30) and CU.by_acceptance_value and not CU.couples
    assert CU.quantity == "acceptance value"
    assert CU.final.upper == D("15.0") and CU.final.lower is None
    assert CU.lines(LABEL) == [
        ("Stage 1", "10 units: acceptance value of 10 units ≤ 15.0 (k = 2.4)"),
        (
            "Stage 2",
            "20 more units: acceptance value of 30 units ≤ 15.0 (k = 2.0); "
            "no unit below 0.75 M or above 1.25 M",
        ),
    ]
    assert Q80.quantity == "mean" and Q80.couples and not Q80.by_acceptance_value


def test_the_acceptance_value_of_ten_units():
    # Mean 100, s = sqrt(40 / 9) = 2.108..: AV = 2.4 s = 5.06 -> 5.1.
    progress = CU.progress(values(*[98] * 5, *[102] * 5), 1, LABEL)
    assert progress.complete and progress.conforms is True and progress.reached == 1
    assert (progress.value, progress.mean, progress.due) == (D("5.1"), D("100.0"), 10)
    assert progress.optional  # units of stage 2 may still be recorded, judged by it
    assert progress.stages[0].figures == (
        "mean 100.000, s 2.108, M 100.000: acceptance value |M − mean| + 2.4 s = 5.1",
    )
    assert progress.stages[0].criteria == (("acceptance value of 10 units ≤ 15.0 (k = 2.4)", True),)


@pytest.mark.parametrize(
    ("units", "changes", "reference", "value"),
    [
        # Mean below 98.5: M = 98.5.
        ([95] * 10, {}, "98.500", D("3.5")),
        # Mean above 101.5 with T = 100: M = 101.5.
        ([103] * 10, {}, "101.500", D("1.5")),
        # T above 101.5: M = mean while the mean is at most T, else T.
        ([103] * 10, {"target": D("103.0")}, "103.000", D("0.0")),
        ([103] * 10, {"target": D("102.0")}, "102.000", D("1.0")),
        ([97] * 10, {"target": D("103.0")}, "98.500", D("1.5")),
    ],
)
def test_the_reference_value_follows_the_mean_and_the_target(units, changes, reference, value):
    progress = uniformity(**changes).progress(values(*units), 1)
    assert progress.value == value and progress.conforms is True
    assert f"M {reference}:" in progress.stages[0].figures[0]


def test_an_acceptance_value_halfway_between_two_steps_is_rounded_up_exactly():
    # Mean 98.45 (M = 98.5) and s = 1/3 exactly: AV = 0.05 + 2.4 / 3 = 0.85, rounded to 0.9.
    # A square root to a fixed number of digits gives 0.8499.. and would round down.
    units = values(98.95, 97.95, 98.95, 97.95, *[98.45] * 6)
    assert CU.progress(units, 1).value == D("0.9")
    assert CU.progress(units, 2).value == D("0.85")


def test_stage_one_above_l1_asks_for_twenty_more_units():
    first = values(*[90] * 5, *[110] * 5)  # AV = 2.4 x 10.54 = 25.3
    progress = CU.progress(first, 1)
    assert not progress.complete and (progress.reached, progress.due) == (2, 30)
    assert [s.status for s in progress.stages] == [st.NOT_MET, st.IN_PROGRESS]
    assert progress.stages[0].figures[0].endswith("2.4 s = 25.3")
    done = CU.progress(first + values(*[100] * 20), 1)
    # 30 units: s = sqrt(1000 / 29) = 5.87, AV = 2.0 s = 11.7; every unit within 75 - 125.
    assert done.complete and done.conforms is True and done.value == D("11.7")
    assert done.stages[1].figures == (
        "mean 100.000, s 5.872, M 100.000: acceptance value |M − mean| + 2.0 s = 11.7",
        "each unit within 75.000 – 125.000",
    )


def test_a_unit_outside_the_l2_bounds_fails_the_last_stage():
    first = values(74, *[100] * 9)  # AV = 1.1 + 2.4 x 8.22 = 20.8
    assert CU.progress(first, 1).due == 30
    done = CU.progress(first + values(*[100] * 20), 1)
    # 30 units: AV 9.5 meets L1, but 74 is below 0.75 M = 74.35.
    assert done.complete and done.conforms is False and done.value == D("9.5")
    assert done.stages[1].criteria == (
        ("acceptance value of 30 units ≤ 15.0 (k = 2.0)", True),
        ("no unit below 0.75 M or above 1.25 M", False),
    )
    # A unit is rounded to the reporting precision, the bounds are exact: 74.35 is within them.
    assert CU.progress(values(74.35, *[100] * 29), 1).stages[1].criteria[1][1] is True
    assert CU.progress(values(74.34, *[100] * 29), 2).stages[1].criteria[1][1] is False


def test_an_acceptance_value_above_l1_at_the_last_stage_fails():
    units = values(*[80] * 15, *[120] * 15)  # s = 20.34: AV 40.7
    done = CU.progress(units, 1)
    assert done.complete and done.conforms is False and done.value == D("40.7")


def test_no_unit_fails_alone_against_the_acceptance_value():
    assert not CU.fails_alone(D("0"), 1) and not CU.fails_alone(D("500"), 1)
    assert not CU.cannot_conform(values(0, 0, 500), 1)


def test_the_acceptance_value_needs_a_reporting_precision():
    with pytest.raises(st.StageTableError, match="reporting precision"):
        CU.progress(values(*[100] * 10), None)


def test_units_after_a_met_first_stage_are_judged_by_the_second():
    progress = CU.progress(values(*[100] * 11), 1)
    assert (progress.reached, progress.due, progress.complete) == (2, 30, False)


@pytest.mark.parametrize(
    ("lower", "upper", "unit", "changes", "message"),
    [
        (D("85"), D("15.0"), LABEL, {}, "L1, the largest acceptance value allowed"),
        (None, None, LABEL, {}, "L1, the largest acceptance value allowed"),
        (None, D("0"), LABEL, {}, "L1 must be greater than 0 and at most 100"),
        (None, D("100.1"), LABEL, {}, "L1 must be greater than 0 and at most 100"),
        (None, D("15.0"), "mg", {}, "percent of the labelled content"),
        (None, D("15.0"), LABEL, {"target": D("0")}, "greater than 0 and at most 200"),
        (None, D("15.0"), LABEL, {"target": D("200.1")}, "greater than 0 and at most 200"),
        (None, D("15.0"), LABEL, {"deviation": D("100")}, "L2 must be greater than 0"),
    ],
)
def test_the_uniformity_preset_refuses_what_it_cannot_judge(lower, upper, unit, changes, message):
    with pytest.raises(st.StageTableError, match=message):
        st.preset(st.UNIFORMITY, lower, upper, unit, **changes)


def test_t_and_l2_belong_to_the_uniformity_table():
    with pytest.raises(st.StageTableError, match="belong to the table of uniformity"):
        st.preset(st.IMMEDIATE, D("80"), None, "%", target=D("100"))


def test_t_and_l2_as_stated():
    table = uniformity(target=D("102.5"), deviation=D("20"))
    assert table.name.endswith("L2 = 20.0, T = 102.5 % of label claim")
    assert table.lines(LABEL)[1][1].endswith("no unit below 0.8 M or above 1.2 M")


def _uniformity_data(**changes):
    data = st.preset(st.UNIFORMITY, None, D("15.0"), LABEL)
    data.update(changes)
    return data


AV_STAGE = {"units": 10, "criteria": [{"of": "acceptance_value", "k": "2.4", "upper": "15.0"}]}
MEAN_STAGE = {"units": 20, "criteria": [{"of": "mean", "lower": "1", "upper": None, "outside": 0}]}


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (_uniformity_data(reference=None), "states its reference value M"),
        ({**_uniformity_data(), "reference": {"target": "100"}}, "M is incomplete"),
        (
            _uniformity_data(reference={"target": "100", "lower": "101.5", "upper": "98.5"}),
            "lower not above the upper",
        ),
        (
            _uniformity_data(reference={"target": "0", "lower": "98.5", "upper": "101.5"}),
            "target content T must be greater than 0",
        ),
        (
            _uniformity_data(stages=[AV_STAGE, MEAN_STAGE]),
            "last stage of a table of the acceptance",
        ),
        (
            _uniformity_data(stages=[MEAN_STAGE | {"units": 10}, AV_STAGE | {"units": 20}]),
            "Stage 1 states one criterion on the acceptance value",
        ),
        (
            _uniformity_data(stages=[AV_STAGE | {"units": 1}, AV_STAGE | {"units": 20}]),
            "at least 2 units",
        ),
        (
            _uniformity_data(
                stages=[
                    {"units": 10, "criteria": [{"of": "acceptance_value", "k": "0", "upper": "1"}]},
                    AV_STAGE,
                ]
            ),
            "constant k greater than 0 and at most 10",
        ),
        (
            _uniformity_data(
                stages=[
                    AV_STAGE,
                    {
                        "units": 20,
                        "criteria": [
                            AV_STAGE["criteria"][0],
                            {"of": "deviation", "percent": "100", "outside": 0},
                        ],
                    },
                ]
            ),
            "L2 greater than 0 and less than 100",
        ),
        (
            _uniformity_data(
                stages=[{"units": 10, "criteria": [{"of": "acceptance_value", "k": "2.4"}]}] * 2
            ),
            "incomplete",
        ),
        # A table of the mean has no reference value, and is written in the first shape only.
        (
            {**st.preset(st.IMMEDIATE, D("80"), None, "%"), "schema": "oq.stage-table/2"},
            "not one this product can judge",
        ),
        (
            {
                **st.preset(st.IMMEDIATE, D("80"), None, "%"),
                "schema": "oq.stage-table/2",
                "reference": None,
            },
            "written as oq.stage-table/1",
        ),
        ({**_uniformity_data(), "schema": ["oq.stage-table/2"]}, "not one this product can judge"),
        (
            _uniformity_data(reference={"target": "100", "lower": "98.5", "upper": "1E+30"}),
            "at most 200",
        ),
        (
            _uniformity_data(
                stages=[
                    {
                        "units": 10,
                        "criteria": [{"of": "acceptance_value", "k": "2.4", "upper": "1E+30"}],
                    },
                    AV_STAGE,
                ]
            ),
            "L1 greater than 0 and at most 100",
        ),
        (
            {
                **st.preset(st.IMMEDIATE, D("80"), None, "%"),
                "schema": "oq.stage-table/2",
                "reference": {"target": "100", "lower": "98.5", "upper": "101.5"},
            },
            "belongs to a table of the acceptance value",
        ),
        # The first shape knows no acceptance value.
        (
            {"schema": "oq.stage-table/1", "name": "AV", "stages": [AV_STAGE, AV_STAGE]},
            "incomplete",
        ),
    ],
)
def test_tables_of_the_acceptance_value_that_cannot_be_judged_are_refused(data, message):
    with pytest.raises(st.StageTableError, match=message):
        st.parse(data)


def test_l1_states_the_decimals_the_acceptance_value_needs():
    assert CU.least_decimals == 1 and Q80.least_decimals == 0
    two = st.parse(st.preset(st.UNIFORMITY, None, D("15.00"), LABEL))
    assert two.least_decimals == 2 and two.final.upper == D("15.00")
    assert st.parse(st.preset(st.UNIFORMITY, None, D("15"), LABEL)).least_decimals == 1


def test_negative_terms_are_shown_rounded_away_from_zero():
    assert st._fraction_half_up(-st.Fraction(100005, 100000), 4) == D("-1.0001")
    assert st._fraction_half_up(st.Fraction(100005, 100000), 4) == D("1.0001")
    assert st._fraction_half_up(st.Fraction(-1, 3), 2) == D("-0.33")


# Uniformity of dosage units by mass variation (oq.stage-table/5) --------------------------------

MASS = st.parse(
    st.preset(st.MASS_VARIATION, None, D("15.0"), "% of label claim", mass_unit="mg", assay="assay")
)


def expected_av(masses, assay, k, places=1):
    """The acceptance value computed independently: contents w × A / W̄, M held in 98.5-101.5."""
    from decimal import ROUND_HALF_UP, localcontext
    from fractions import Fraction

    weights = [Fraction(m) for m in masses]
    mean_mass = sum(weights) / len(weights)
    contents = [w * Fraction(assay) / mean_mass for w in weights]
    mean = sum(contents) / len(contents)
    variance = sum((c - mean) ** 2 for c in contents) / (len(contents) - 1)
    reference = min(max(mean, Fraction("98.5")), Fraction("101.5"))
    with localcontext() as ctx:
        ctx.prec = 50
        spread = (D(variance.numerator) / D(variance.denominator)).sqrt()
        gap = abs(reference - mean)
        value = D(gap.numerator) / D(gap.denominator) + D(str(k)) * spread
    return value.quantize(D(1).scaleb(-places), ROUND_HALF_UP)


def test_the_mass_variation_table_is_content_uniformity_on_estimated_contents():
    assert MASS.by_mass and MASS.by_acceptance_value and not MASS.couples
    assert (MASS.mass.unit, MASS.mass.assay, MASS.totals) == ("mg", "assay", (10, 30))
    assert MASS.name == (
        "Mass variation: acceptance value L1 = 15.0, L2 = 25.0, T = 100.0 % of label claim; "
        "masses in mg, assay result A of test assay"
    )
    data = MASS.data()
    assert data["schema"] == st.SCHEMA_V5 and st.parse(data).data() == data
    # Masses that equal their contents (A 100.0, W̄ 100) give the content-uniformity value.
    masses = values(*([98] * 5 + [102] * 5))
    judged = MASS.progress(masses, 1, "% of label claim", D("100.0"))
    plain = st.parse(st.preset(st.UNIFORMITY, None, D("15.0"), "% of label claim"))
    assert judged.value == plain.progress(masses, 1).value == D("5.1")


def test_contents_are_estimated_from_the_mean_mass_and_a():
    masses = values(*(["196.0"] * 5 + ["204.0"] * 5))
    progress = MASS.progress(masses, 1, "% of label claim", D("99.0"))
    assert progress.complete and progress.conforms and progress.reached == 1
    # 196 × 99 / 200 = 97.02 and 204 × 99 / 200 = 100.98; their mean is A.
    assert progress.contents == (D("97.0"),) * 5 + (D("101.0"),) * 5
    assert progress.mean == D("99.0")
    assert progress.value == expected_av(masses, "99.0", "2.4") == D("5.0")
    assert progress.stages[0].figures == (
        "mean mass W̄ 200.00 mg, assay result A 99.0: each unit's content w × A / W̄",
        "mean 99.000, s 2.087, M 99.000: acceptance value |M − mean| + 2.4 s = 5.0",
    )


def test_twenty_more_units_recompute_the_mean_mass():
    first = values("295.0", "205.0", *(["250.0"] * 8))
    progress = MASS.progress(first, 1, "% of label claim", D("98.0"))
    # Mean 98.0 < 98.5, so M = 98.5: 0.5 + 2.4 s = 20.5 is above L1.
    assert progress.value is None and not progress.complete and progress.due == 30
    assert progress.stages[0].status == st.NOT_MET
    assert progress.stages[0].figures[1].endswith("= " + str(expected_av(first, "98.0", "2.4")))
    thirty = first + values(*(["250.0"] * 20))
    progress = MASS.progress(thirty, 1, "% of label claim", D("98.0"))
    assert progress.complete and progress.conforms and progress.reached == 2
    assert progress.value == expected_av(thirty, "98.0", "2.0") == D("9.8")
    assert progress.stages[1].figures[0].startswith("mean mass W̄ 250.00 mg")
    # A unit far from the others falls outside 0.75 M - 1.25 M at the last stage.
    heavy = values("360.0", *(["250.0"] * 29))
    failing = MASS.progress(heavy, 1, "% of label claim", D("100.0"))
    assert failing.complete and failing.conforms is False
    assert failing.stages[1].criteria[1][1] is False


def test_without_a_the_masses_are_recorded_but_not_judged():
    ten = values(*(["250.0"] * 10))
    progress = MASS.progress(ten, 1, "% of label claim")
    assert (progress.complete, progress.conforms, progress.value, progress.due) == (
        False,
        None,
        None,
        10,
    )
    assert [stage.status for stage in progress.stages] == [st.IN_PROGRESS, st.NOT_REACHED]
    later = MASS.progress(ten + values("250.0"), 1, "% of label claim")
    assert (later.reached, later.due) == (2, 30)


@pytest.mark.parametrize(
    ("masses", "assay", "message"),
    [
        (["250.0"] * 9 + ["0"], D("99.0"), "mass of a unit must be greater than zero"),
        (["250.0"] * 9 + ["-1"], None, "mass of a unit must be greater than zero"),
        (["250.0"] * 10, D("0"), "assay result A must be greater than zero"),
    ],
)
def test_masses_and_a_that_cannot_be_judged_are_refused(masses, assay, message):
    with pytest.raises(st.StageTableError, match=message):
        MASS.progress(values(*masses), 1, "% of label claim", assay)


def test_only_mass_variation_takes_an_assay_result():
    plain = st.parse(st.preset(st.UNIFORMITY, None, D("15.0"), "% of label claim"))
    with pytest.raises(st.StageTableError, match="Only a table of mass variation"):
        plain.progress(values(*(["100.0"] * 10)), 1, "% of label claim", D("99.0"))


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"mass_unit": None}, "Choose the unit the masses are weighed in"),
        ({"mass_unit": "kg"}, "Choose the unit the masses are weighed in"),
        ({"assay": None}, "Choose the assay line"),
        ({"assay": "two words"}, "Choose the assay line"),
    ],
)
def test_the_mass_variation_preset_needs_a_mass_unit_and_an_assay_line(changes, message):
    arguments = {"mass_unit": "mg", "assay": "assay"} | changes
    with pytest.raises(st.StageTableError, match=message):
        st.preset(st.MASS_VARIATION, None, D("15.0"), "% of label claim", **arguments)


def test_a_mass_unit_and_an_assay_line_belong_to_mass_variation():
    with pytest.raises(st.StageTableError, match="belong to the table of mass variation"):
        st.preset(st.UNIFORMITY, None, D("15.0"), "% of label claim", mass_unit="mg")
    with pytest.raises(st.StageTableError, match="belong to the table of mass variation"):
        st.preset(st.IMMEDIATE, D("80"), None, "%", assay="assay")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"mass": {"unit": "kg", "assay": "assay"}}, "weighed in mg or g"),
        ({"mass": {"unit": "mg"}}, "masses of mass variation are incomplete"),
        ({"mass": {"unit": "mg", "assay": ""}}, "names the test code of the assay line"),
        ({"mass": None}, "masses of mass variation are incomplete"),
    ],
)
def test_tables_of_mass_variation_that_cannot_be_judged_are_refused(change, message):
    data = MASS.data() | change
    with pytest.raises(st.StageTableError, match=message):
        st.parse(data)


def test_a_table_of_the_mean_cannot_carry_masses():
    data = st.preset(st.IMMEDIATE, D("80"), None, "%")
    data = data | {"schema": st.SCHEMA_V5, "reference": None, "mass": MASS.mass.data()}
    with pytest.raises(st.StageTableError, match="reports the acceptance value"):
        st.parse(data)
