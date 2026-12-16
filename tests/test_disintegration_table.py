"""The table of units that conform (core.stage_tests, oq.stage-table/3), as the harmonised
disintegration test judges it: 6 units each conforming, else 12 more with at least 16 of the 18
conforming. Pure rules, no database: the preset and its wording, the stage reached and when the
test may be submitted, units recorded after a met stage, a failure shown before the last stage,
a unit that never fails on its own, and the tables this product refuses to judge."""

import pytest

from core import stage_tests as st

DT = st.parse(st.preset(st.DISINTEGRATION, None, None, ""))
OK, NO = True, False


def test_the_preset_follows_the_harmonised_wording():
    data = st.preset(st.DISINTEGRATION, None, None, "")
    assert data == {
        "schema": "oq.stage-table/3",
        "name": "Disintegration: 6 units, then 12 more",
        "stages": [
            {"units": 6, "criteria": [{"of": "outcome", "outside": 0}]},
            {"units": 12, "criteria": [{"of": "outcome", "outside": 2}]},
        ],
    }
    assert DT.totals == (6, 18) and DT.by_outcome and DT.quantity == "outcome"
    assert not DT.couples and not DT.by_acceptance_value and DT.least_decimals == 0
    assert DT.lines("") == [
        ("Stage 1", "6 units: each unit conforms"),
        ("Stage 2", "12 more units: at least 16 of 18 units conform"),
    ]
    assert DT.text("") == (
        "Disintegration: 6 units, then 12 more. Stage 1, 6 units: each unit conforms. "
        "Stage 2, 12 more units: at least 16 of 18 units conform."
    )
    # The stored table parses back to itself.
    assert st.parse(DT.data()).data() == data


@pytest.mark.parametrize(
    ("lower", "upper", "unit"),
    [(1, None, ""), (None, 15, ""), (None, None, "min"), (None, None, "%")],
)
def test_the_preset_is_for_a_qualitative_line_without_unit_or_limits(lower, upper, unit):
    with pytest.raises(st.StageTableError, match="qualitative test"):
        st.preset(st.DISINTEGRATION, lower, upper, unit)


def test_t_and_l2_do_not_belong_to_the_disintegration_table():
    with pytest.raises(st.StageTableError, match="table of uniformity"):
        st.preset(st.DISINTEGRATION, None, None, "", target=st.TARGET)


def test_six_units_that_conform_meet_the_first_stage():
    progress = DT.progress([OK] * 6, None)
    assert (progress.reached, progress.due, progress.complete, progress.conforms) == (
        1,
        6,
        True,
        True,
    )
    assert progress.optional and progress.mean is None and progress.value is None
    assert [s.status for s in progress.stages] == [st.MET, st.NOT_REACHED]
    assert progress.stages[0].criteria == (("each unit conforms", True),)
    assert progress.stages[0].figures == ()


@pytest.mark.parametrize("failing", [1, 2])
def test_one_or_two_units_that_do_not_conform_ask_for_twelve_more(failing):
    units = [OK] * (6 - failing) + [NO] * failing
    progress = DT.progress(units, None)
    assert (progress.reached, progress.due, progress.complete) == (2, 18, False)
    assert [s.status for s in progress.stages] == [st.NOT_MET, st.IN_PROGRESS]
    assert not DT.cannot_conform(units, None)
    # Twelve more that conform: at least 16 of 18.
    progress = DT.progress(units + [OK] * 12, None)
    assert (progress.reached, progress.complete, progress.conforms) == (2, True, True)
    assert progress.stages[1].criteria == (("at least 16 of 18 units conform", True),)


def test_the_eighteen_units_are_judged_together():
    # Two of the first six and none of the next twelve: 16 of 18.
    assert DT.progress([NO, NO] + [OK] * 16, None).conforms is True
    # One of the first six and two of the next twelve: 15 of 18.
    progress = DT.progress([NO] + [OK] * 5 + [NO, NO] + [OK] * 10, None)
    assert (progress.complete, progress.conforms) == (True, False)
    assert progress.stages[1].criteria == (("at least 16 of 18 units conform", False),)
    assert progress.stages[1].status == st.NOT_MET


def test_part_of_a_stage_is_never_complete():
    for count in (1, 5, 7, 17):
        progress = DT.progress([OK] * count, None)
        assert not progress.complete and progress.conforms is None
    assert DT.progress([OK] * 7, None).due == 18


def test_units_recorded_after_a_met_stage_are_judged_by_the_next():
    progress = DT.progress([OK] * 6 + [NO], None)
    assert (progress.reached, progress.due, progress.complete) == (2, 18, False)
    progress = DT.progress([OK] * 6 + [NO] * 3 + [OK] * 9, None)
    assert (progress.complete, progress.conforms) == (True, False)
    with pytest.raises(st.StageTableError, match="at most 18 units"):
        DT.progress([OK] * 19, None)


def test_three_units_that_do_not_conform_fail_before_the_last_stage():
    assert DT.cannot_conform([NO, NO, NO], None)
    assert DT.cannot_conform([OK] * 3 + [NO] * 3, None)
    assert not DT.cannot_conform([OK, NO, NO], None)
    assert not DT.cannot_conform([], None)
    # Twelve more are asked for only when one or two of the first six fail: three decide stage 1.
    progress = DT.progress([OK] * 3 + [NO] * 3, None)
    assert (progress.reached, progress.due, progress.complete, progress.conforms) == (
        1,
        6,
        True,
        False,
    )
    assert not progress.optional
    assert [s.status for s in progress.stages] == [st.NOT_MET, st.NOT_REACHED]
    # Part way through a stage nothing is decided, and a third failure in stage 2 waits for the
    # twelve units the text asks for.
    assert not DT.progress([NO] * 3, None).complete
    progress = DT.progress([OK] * 4 + [NO] * 2 + [NO] + [OK] * 5, None)
    assert (progress.complete, progress.due) == (False, 18)
    assert DT.progress([OK] * 4 + [NO] * 3 + [OK] * 11, None).conforms is False


def test_a_unit_that_does_not_conform_never_fails_on_its_own():
    assert not DT.fails_alone(NO, None) and not DT.fails_alone(OK, None)
    strict = st.parse(
        {
            "schema": "oq.stage-table/3",
            "name": "Every unit",
            "stages": [
                {"units": 6, "criteria": [{"of": "outcome", "outside": 0}]},
                {"units": 6, "criteria": [{"of": "outcome", "outside": 0}]},
            ],
        }
    )
    assert strict.fails_alone(NO, None) and not strict.fails_alone(OK, None)


def outcome_table(*stages, name="Units that conform"):
    return {
        "schema": "oq.stage-table/3",
        "name": name,
        "stages": [
            {"units": units, "criteria": criteria if isinstance(criteria, list) else [criteria]}
            for units, criteria in stages
        ],
    }


def outside(count):
    return {"of": "outcome", "outside": count}


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (outcome_table((6, outside(0))), "2 or 3 stages"),
        (outcome_table((6, outside(0)), (12, [outside(2), outside(1)])), "one criterion"),
        (outcome_table((6, outside(6)), (12, outside(2))), "as many units"),
        (outcome_table((6, outside(2)), (12, outside(1))), "fewer units that do not conform"),
        (outcome_table((6, outside(0)), (12, {"of": "outcome"})), "incomplete"),
        (outcome_table((6, outside(0)), (12, {"of": "mean", "outside": 2})), "do not conform"),
        (outcome_table((6, outside(0)), (12, outside(True))), "whole number"),
        (outcome_table((6, outside(0)), (12, outside(-1))), "whole number"),
        (outcome_table((11, outside(0)), (12, outside(2))), "Stage 1 units"),
        (outcome_table((6, outside(0)), (12, outside(2)), name=" "), "needs a name"),
        (
            {**outcome_table((6, outside(0)), (12, outside(2))), "reference": None},
            "not one this product can judge",
        ),
        (
            {
                "schema": "oq.stage-table/1",
                "name": "Mixed",
                "stages": [
                    {"units": 6, "criteria": [outside(0)]},
                    {"units": 12, "criteria": [outside(2)]},
                ],
            },
            "incomplete",
        ),
    ],
)
def test_tables_of_units_that_conform_that_cannot_be_judged_are_refused(data, message):
    with pytest.raises(st.StageTableError, match=message):
        st.parse(data)


def test_large_units_have_a_distinct_frozen_preset_and_two_groups_in_one_stage():
    # The name is part of the v3 snapshot. A pre-existing order must keep its own table.
    large = st.parse(st.preset(st.DISINTEGRATION_B, None, None, ""))
    assert large.data() == {
        **DT.data(),
        "name": "Large-unit disintegration (Test B, PDG Q-02 Rev 2)",
    }
    assert large != DT and st.parse(large.data()) == large
    assert large.lines("") == [
        ("Stage 1", "6 units in two groups of 3: each unit conforms"),
        ("Stage 2", "12 more units: at least 16 of 18 units conform"),
    ]
    assert [large.recording_group(i) for i in range(1, 8)] == [1, 1, 1, 2, 2, 2, None]
    assert all(DT.recording_group(i) is None for i in range(1, 19))
    # The historical parser accepts other tables. A matching name alone never adds labels.
    different = st.parse(outcome_table((3, outside(0)), (12, outside(2)), name=st.TEST_B_NAME))
    assert different.recording_group(1) is None and different.totals == (3, 15)
    assert large.totals == (6, 18) and not large.couples
    with pytest.raises(st.StageTableError, match="qualitative test"):
        st.preset(st.DISINTEGRATION_B, None, 18, "mm")


@pytest.mark.parametrize(
    ("units", "reached", "due", "verdict"),
    [
        ([OK] * 3, 1, 6, None),
        ([NO] * 3, 1, 6, None),
        ([OK] * 6, 1, 6, True),
        ([NO] + [OK] * 5, 2, 18, None),
        ([NO] * 2 + [OK] * 4, 2, 18, None),
        ([NO] * 3 + [OK] * 3, 1, 6, False),
        ([NO] * 2 + [OK] * 15, 2, 18, None),
        ([NO] * 2 + [OK] * 16, 2, 18, True),
        ([NO] + [OK] * 15 + [NO] * 2, 2, 18, False),
    ],
)
def test_large_unit_decisions_are_cumulative_across_groups(units, reached, due, verdict):
    large = st.parse(st.preset(st.DISINTEGRATION_B, None, None, ""))
    progress = large.progress(units, None)
    assert (progress.reached, progress.due) == (reached, due)
    assert progress.complete is (verdict is not None)
    assert progress.conforms is verdict
    assert progress == DT.progress(units, None)
