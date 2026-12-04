"""Plans of sampling by attributes (core.stage_tests, oq.stage-table/4), as ISO 2859-1 and
ANSI/ASQ Z1.4 judge a sample: accept with at most the accept number counted, reject with the
reject number or more and, in double sampling, inspect a second sample when the first count lies
in between, judging the count found in both. Pure rules, no database: the plan builder and its
wording, each decision, the count a sample can hold, a count recorded after a correction, a count
that rejects on its own, and the plans this product refuses to judge."""

from decimal import Decimal

import pytest

from core import stage_tests as st

# A double plan with the shape of the tables: n1 = n2, a gap between Ac1 and Re1, Re2 = Ac2 + 1.
DOUBLE = st.parse(st.attribute_plan(st.ITEMS, 50, 3, first=(50, 0, 3)))
SINGLE = st.parse(st.attribute_plan(st.ITEMS, 80, 2))


def counts(*values):
    return [Decimal(v) for v in values]


def decision(table, *values):
    progress = table.progress(counts(*values), None)
    return progress.reached, progress.due, progress.complete, progress.conforms, progress.value


def test_a_single_plan_is_stored_with_its_accept_and_reject_numbers():
    data = st.attribute_plan(st.ITEMS, 80, 2)
    assert data == {
        "schema": "oq.stage-table/4",
        "name": "Single sampling: 80 units",
        "counts": "items",
        "stages": [{"sample": 80, "criteria": [{"of": "nonconforming", "accept": 2, "reject": 3}]}],
    }
    assert (
        SINGLE.by_count and SINGLE.quantity == "count" and SINGLE.counted == ("nonconforming units")
    )
    assert not SINGLE.couples and not SINGLE.by_outcome and SINGLE.least_decimals == 0
    assert SINGLE.totals == (1,) and SINGLE.inspected == (80,) and SINGLE.final.outside == 2
    assert SINGLE.lines("count") == [
        (
            "Sample 1",
            "80 units: accept with at most 2 nonconforming units in the 80 units inspected, "
            "reject with 3 or more",
        )
    ]
    assert st.parse(SINGLE.data()).data() == data


def test_a_double_plan_judges_the_second_sample_on_the_count_in_both():
    data = DOUBLE.data()
    assert data["name"] == "Double sampling: 50 units, then 50 more"
    assert [s["criteria"][0] for s in data["stages"]] == [
        {"of": "nonconforming", "accept": 0, "reject": 3},
        {"of": "nonconforming", "accept": 3, "reject": 4},
    ]
    assert DOUBLE.totals == (1, 2) and DOUBLE.inspected == (50, 100)
    assert DOUBLE.lines("count")[1] == (
        "Sample 2",
        "50 more units: accept with at most 3 nonconforming units in the 100 units inspected, "
        "reject with 4 or more",
    )
    assert DOUBLE.text("count").startswith("Double sampling: 50 units, then 50 more. Sample 1, ")


def test_nonconformities_can_outnumber_the_units_inspected():
    plan = st.parse(st.attribute_plan(st.NONCONFORMITIES, 5, 6))
    assert plan.counted == "nonconformities"
    assert decision(plan, 6) == (1, 1, True, True, Decimal(6))
    assert decision(plan, 9) == (1, 1, True, False, Decimal(9))


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ((0,), (1, 1, True, True, Decimal(0))),
        ((2,), (1, 1, True, True, Decimal(2))),
        ((3,), (1, 1, True, False, Decimal(3))),
    ],
)
def test_a_single_sample_accepts_at_most_its_accept_number(values, expected):
    assert decision(SINGLE, *values) == expected


def test_nothing_recorded_waits_for_the_first_sample():
    assert decision(DOUBLE, *()) == (1, 1, False, None, None)
    assert DOUBLE.progress([], None).stages[0].status == st.IN_PROGRESS


def test_the_first_sample_decides_when_it_accepts_or_rejects():
    assert decision(DOUBLE, 0) == (1, 1, True, True, Decimal(0))
    rejected = DOUBLE.progress(counts(3), None)
    assert (rejected.complete, rejected.conforms, rejected.reached) == (True, False, 1)
    assert [s.status for s in rejected.stages] == [st.NOT_MET, st.NOT_REACHED]
    # Neither accepted nor going on: no further sample is optional.
    assert not rejected.optional and not DOUBLE.progress(counts(0), None).optional


@pytest.mark.parametrize("first", [1, 2])
def test_a_count_in_between_asks_for_the_second_sample(first):
    progress = DOUBLE.progress(counts(first), None)
    assert (progress.reached, progress.due, progress.complete, progress.conforms) == (
        2,
        2,
        False,
        None,
    )
    assert [s.status for s in progress.stages] == [st.UNDECIDED, st.IN_PROGRESS]
    assert progress.stages[0].figures == (f"{first} nonconforming units found in 50 units",)
    assert not DOUBLE.cannot_conform(counts(first), None)


@pytest.mark.parametrize(
    ("values", "conforms", "found"),
    [((1, 2), True, 3), ((2, 1), True, 3), ((2, 2), False, 4), ((1, 0), True, 1)],
)
def test_the_second_sample_always_decides(values, conforms, found):
    assert decision(DOUBLE, *values) == (2, 2, True, conforms, Decimal(found))
    assert DOUBLE.cannot_conform(counts(*values), None) is not conforms


def test_a_count_recorded_is_never_left_out_and_a_rejection_stands():
    # A second sample inspected for a first count later corrected to 0 is still judged.
    assert decision(DOUBLE, 0, 5) == (2, 2, True, False, Decimal(5))
    assert decision(DOUBLE, 0, 1) == (2, 2, True, True, Decimal(1))
    # A first count corrected up to its reject number rejects, whatever the second shows: the
    # first sample decides, and the result still counts both samples.
    progress = DOUBLE.progress(counts(3, 0), None)
    assert (progress.complete, progress.conforms, progress.reached) == (True, False, 1)
    assert progress.value == Decimal(3)
    assert [s.status for s in progress.stages] == [st.NOT_MET, st.MET]
    assert DOUBLE.cannot_conform(counts(3, 0), None)


def test_a_sample_cannot_hold_more_nonconforming_units_than_its_units():
    with pytest.raises(st.StageTableError, match="Sample 1 has 50 units"):
        DOUBLE.progress(counts(51), None)
    with pytest.raises(st.StageTableError, match="whole number"):
        DOUBLE.check_count(1, Decimal("1.5"))
    with pytest.raises(st.StageTableError, match="whole number"):
        DOUBLE.check_count(1, Decimal(-1))
    with pytest.raises(st.StageTableError, match="at most 2 samples"):
        DOUBLE.progress(counts(1, 1, 0), None)
    DOUBLE.check_count(2, Decimal(50))


@pytest.mark.parametrize(
    ("table", "value", "number", "fails"),
    [
        (SINGLE, 2, 1, False),
        (SINGLE, 3, 1, True),
        (DOUBLE, 2, 1, False),
        (DOUBLE, 3, 1, True),
        # A second count rejects alone only at its own reject number: the first can be 0.
        (DOUBLE, 3, 2, False),
        (DOUBLE, 4, 2, True),
        # A sample the plan does not have never fails alone.
        (SINGLE, 5, 2, False),
    ],
)
def test_a_count_fails_alone_at_the_reject_number_of_its_sample(table, value, number, fails):
    assert table.fails_alone(Decimal(value), None, number) is fails


def test_a_count_of_no_known_sample_fails_alone_at_every_reject_number():
    # Ac1 0, Re1 2, Ac2 5: 2 rejects as the first sample, not as the second.
    plan = st.parse(st.attribute_plan(st.ITEMS, 32, 5, first=(32, 0, 2)))
    assert plan.fails_alone(Decimal(2), None, 1)
    assert not plan.fails_alone(Decimal(2), None, 2)
    assert not plan.fails_alone(Decimal(2), None)
    assert plan.fails_alone(Decimal(6), None)


def test_the_plan_summary_names_each_sample():
    assert SINGLE.summary() == "Single sampling: 80 units, accept 2, reject 3"
    assert DOUBLE.summary() == (
        "Double sampling: 50 units, accept 0, reject 3; then 50 more, accept 3, reject 4"
    )


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ((st.ITEMS, 5, 5), "more than the 5 units inspected"),
        ((st.ITEMS, 50, 1, (50, 0, 3)), "could never be accepted"),
        ((st.ITEMS, 50, 3, (50, 0, 1)), "plus two"),
        ((st.ITEMS, 50, 3, (50, 2, 1)), "plus two"),
        (("defects", 50, 1), "nonconforming units or nonconformities"),
        ((st.ITEMS, None, 1), "sample size"),
        ((st.ITEMS, 50, 3, (None, 0, 3)), "first sample"),
        ((st.ITEMS, 0, 0), "from 1 to"),
        ((st.ITEMS, st.MAX_SAMPLE + 1, 0), "from 1 to"),
    ],
)
def test_plans_this_product_cannot_judge_are_refused(args, message):
    with pytest.raises(st.StageTableError, match=message):
        st.attribute_plan(*args)


def _plan(**changes):
    data = st.attribute_plan(st.ITEMS, 50, 3, first=(50, 0, 3))
    data.update(changes)
    return data


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({**_plan(), "counts": None}, "nonconforming units or nonconformities"),
        ({k: v for k, v in _plan().items() if k != "counts"}, "not one this product"),
        ({**_plan(), "stages": []}, "one sample or two"),
        ({**_plan(), "stages": _plan()["stages"] * 2}, "one sample or two"),
        (
            {**_plan(), "stages": [{"units": 1, "criteria": _plan()["stages"][0]["criteria"]}]},
            "incomplete",
        ),
        (
            {
                **_plan(),
                "stages": [{"sample": 5, "criteria": [{"of": "outcome", "outside": 0}]}],
            },
            "one accept number and one reject number",
        ),
        (
            {
                **_plan(),
                "stages": [
                    {"sample": 5, "criteria": [{"of": "nonconforming", "accept": 1, "reject": 3}]}
                ],
            },
            "accept number plus one",
        ),
        (
            {
                **_plan(),
                "stages": [
                    {
                        "sample": 5,
                        "criteria": [{"of": "nonconforming", "accept": True, "reject": 2}],
                    }
                ],
            },
            "accept number must be a whole number",
        ),
        ({**_plan(), "name": " "}, "needs a name"),
    ],
)
def test_stored_plans_that_cannot_be_judged_are_refused(data, message):
    with pytest.raises(st.StageTableError, match=message):
        st.parse(data)
    assert st.problems(data)
