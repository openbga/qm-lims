"""Disintegration judged in stages (a table of units that conform, oq.stage-table/3) on
PostgreSQL: six units that conform decide the test, one or two that do not ask for twelve more,
at least 16 of 18 conform at the last stage, fewer open an investigation, three of the first six
that do not conform decide the test without twelve more, lines of one method are judged on their
own, corrections decide the stage again, the frozen evidence and the test's pages."""

import copy

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from analytical import gates, imports, services
from analytical.contracts import parse_requirement
from analytical.fixtures import requirement_payload
from analytical.models import AnalyticalTest, Investigation

from .conftest import PIN, fresh, login, review, submit

pytestmark = pytest.mark.django_db(transaction=True)

OK, NO = "conforms", "does_not_conform"
SEEN = {OK: "No residue on the mesh at 15 min", NO: "A firm core remains at 15 min"}


def units(people, test, *outcomes, who="analyst"):
    for outcome in outcomes:
        services.record_observation(
            actor=people[who],
            test=test,
            outcome=outcome,
            observed_text=SEEN.get(outcome, "Seen"),
            raw_reference="NB-DT-1 p1",
        )
    return fresh(test)


@pytest.fixture
def disintegration(people, make_lot):
    lot, sample = make_lot("SYN-DT-1", tests=("disintegration",))
    (test,), holds = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    return lot, test


def test_the_payload_parses_and_is_held_when_the_line_does_not_fit_its_table():
    payload = requirement_payload("disintegration")
    spec = parse_requirement(payload)
    assert spec.is_staged and spec.is_qualitative and spec.stages.by_outcome
    assert (spec.most_units, spec.units_due([]), spec.units_text) == (
        18,
        6,
        "6, up to 18 in stages",
    )
    assert spec.acceptance == (
        "Disintegrates within 15 minutes in water at 37 °C (expected: Conforms). "
        "Disintegration: 6 units, then 12 more. Stage 1, 6 units: each unit conforms. "
        "Stage 2, 12 more units: at least 16 of 18 units conform."
    )
    assert spec.outcomes == (("conforms", "Conforms"), ("does_not_conform", "Does not conform"))
    for changes, message in [
        ({"replicates": 1}, "units of its first stage"),
        ({"replicate_limits": True}, "units of its first stage"),
        ({"expected_result": "absent"}, "qualitative result expected to conform"),
        ({"reporting_decimals": 0}, "no rounding"),
        (
            {"result_type": "numeric", "unit": "%", "lower_limit": "80", "expected_result": None},
            "no expected result",
        ),
        (
            {
                "result_type": "numeric",
                "unit": "%",
                "lower_limit": "80",
                "expected_result": None,
                "criterion": "",
                "reporting_decimals": 0,
            },
            "qualitative result expected to conform",
        ),
    ]:
        with pytest.raises(ValidationError, match=message):
            parse_requirement({**copy.deepcopy(payload), **changes})
    # A qualitative line without a table still judges every replicate.
    plain = {**copy.deepcopy(payload), "schema": "oq.test-requirement/2"}
    del plain["stages"]
    with pytest.raises(ValidationError, match="judges every replicate"):
        parse_requirement(plain)


def test_six_units_that_conform_are_submitted_reviewed_and_frozen(people, disintegration):
    lot, test = disintegration
    test = units(people, test, *[OK] * 6)
    assert test.units_due() == 6
    submitted, investigation = submit(people, test)
    assert investigation is None
    assert (submitted.reportable_value, submitted.reportable_text, submitted.conforms) == (
        None,
        "Conforms",
        True,
    )
    assert submitted.mean_value is None
    assert submitted.stage_record() == {
        "reached": 1,
        "of": 2,
        "units": 6,
        "quantity": "outcome",
        "conforming": 6,
    }
    review(people, test)
    (result,) = [
        r for r in gates.lot_evidence(lot)["results"] if r["test_code"] == "disintegration"
    ]
    assert result["stage"] == {
        "reached": 1,
        "of": 2,
        "units": 6,
        "quantity": "outcome",
        "conforming": 6,
    }
    assert result["reportable"] == "Conforms"


def test_one_unit_that_does_not_conform_asks_for_twelve_more(client, people, disintegration):
    _, test = disintegration
    test = units(people, test, *[OK] * 5, NO)
    assert test.units_due() == 18
    with pytest.raises(ValidationError, match="Stage 1 of the acceptance table is not met"):
        submit(people, test)
    # Going on to the next stage is part of the test: nothing is outside the limits yet.
    assert not Investigation.objects.exists()
    assert services.outside_limits(fresh(test)) == []
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "units 7 to 18" in page and "6 of 18" in page
    assert "Disintegration: 6 units, then 12 more" in page
    assert "Disintegrates within 15 minutes in water at 37 °C (expected: Conforms)" in page
    assert "each unit reads Conforms or not against the criterion" in page
    assert "Fails every stage" not in page
    form = client.get(reverse("analytical:observation_new", args=[test.pk])).content.decode()
    assert "Record unit 7" in form and "2 of 2: 12 more units" in form
    assert "Does not conform" in form
    test = units(people, test, *[OK] * 11, NO)
    with pytest.raises(ValidationError, match="Every unit of the acceptance table"):
        units(people, test, OK)
    submitted, investigation = submit(people, test)
    assert investigation is None and submitted.conforms is True
    assert submitted.reportable_text == "Conforms"
    assert submitted.stage_record() == {
        "reached": 2,
        "of": 2,
        "units": 18,
        "quantity": "outcome",
        "conforming": 16,
    }
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "decided at stage 2" in page and "at least 16 of 18 units conform" in page


def test_fewer_than_sixteen_of_eighteen_is_out_of_specification(people, disintegration):
    lot, test = disintegration
    test = units(people, test, *[OK] * 4, NO, NO)
    test = units(people, test, *[OK] * 11, NO)
    submitted, investigation = submit(people, test)
    assert (submitted.conforms, submitted.reportable_text) == (False, "Does not conform")
    assert investigation.trigger == (
        "Out-of-specification disintegration: stage 2 of the acceptance table not met (at "
        "least 16 of 18 units conform); 3 of 18 units do not conform"
    )
    assert submitted.stage_record()["conforming"] == 15
    assert investigation.lot_id == lot.pk and investigation.test_id == test.pk


def test_three_of_the_first_six_fail_without_twelve_more(client, people, disintegration):
    _, test = disintegration
    test = units(people, test, OK, NO, NO)
    # Two units that do not conform fail no stage on their own: stage 2 allows them.
    assert services.outside_limits(fresh(test)) == []
    test = units(people, test, NO)
    assert services.outside_limits(fresh(test)) == ["Conforms"] + ["Does not conform"] * 3
    with pytest.raises(ValidationError, match="6 units are required: stage 1"):
        submit(people, test)
    test = units(people, test, OK, OK)
    assert test.units_due() == 6
    # Decided at stage 1: no seventh unit, by the service or the page.
    with pytest.raises(ValidationError, match="decided this test at stage 1"):
        units(people, test, OK)
    login(client, people["analyst"])
    response = client.get(reverse("analytical:observation_new", args=[test.pk]), follow=True)
    assert "decided this test at stage 1" in response.content.decode()
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "decided at stage 1" in page and "Next stage" not in page
    assert fresh(test).current_observations().count() == 6
    submitted, investigation = submit(people, test)
    assert (submitted.conforms, submitted.reportable_text) == (False, "Does not conform")
    assert investigation.trigger == (
        "Out-of-specification disintegration: stage 1 of the acceptance table not met (each "
        "unit conforms); 3 of 6 units do not conform"
    )
    assert submitted.stage_record() == {
        "reached": 1,
        "of": 2,
        "units": 6,
        "quantity": "outcome",
        "conforming": 3,
    }


def test_three_units_that_do_not_conform_show_a_failure_when_not_completed(people, disintegration):
    _, test = disintegration
    test = units(people, test, NO, NO, NO)
    recorded = services.record_not_completed(
        actor=people["quality2"],
        pin=PIN,
        test=fresh(test),
        expected_revision=fresh(test).revision,
        cause="equipment",
        reason="Synthetic: the bath temperature failed",
    )
    assert recorded.not_completed_record["outside_limits"] == ["Does not conform"] * 3
    assert Investigation.objects.filter(test=test).exists()


def test_a_correction_decides_the_stage_again(people, disintegration):
    _, test = disintegration
    test = units(people, test, *[OK] * 6)
    services.correct_observation(
        actor=people["analyst"],
        observation=test.current_observations().get(replicate=2),
        raw_reference="NB-DT-1 p1",
        reason="Transcription error: the second tube still held a firm core",
        outcome=NO,
        observed_text=SEEN[NO],
    )
    test = fresh(test)
    assert test.units_due() == 18
    with pytest.raises(ValidationError, match="Stage 1 of the acceptance table is not met"):
        submit(people, test)
    services.correct_observation(
        actor=people["analyst"],
        observation=test.current_observations().get(replicate=2),
        raw_reference="NB-DT-1 p1",
        reason="Back to the worksheet",
        outcome=OK,
        observed_text=SEEN[OK],
    )
    assert fresh(test).units_due() == 6


def test_a_unit_is_an_outcome_and_the_test_is_not_imported_or_contracted(people, disintegration):
    _, test = disintegration
    with pytest.raises(ValidationError, match="Choose the observed result"):
        services.record_observation(
            actor=people["analyst"], test=test, value=1, raw_reference="NB-DT-1 p1"
        )
    with pytest.raises(ValidationError, match="Choose the observed result"):
        services.record_observation(
            actor=people["analyst"],
            test=test,
            outcome="absent",
            observed_text="Seen",
            raw_reference="NB-DT-1 p1",
        )
    assert "record each replicate by hand" in imports.import_refusal(test)
    assert services.contract_refusal(test) is None  # a report is recorded as a whole
    with pytest.raises(PermissionDenied):
        units(people, test, OK, who="reviewer")
    assert not fresh(test).current_observations().exists()


@pytest.fixture
def fluids(people, make_lot):
    lot, sample = make_lot("SYN-DT-EC", tests=("disintegration_fluid_1", "disintegration_fluid_2"))
    created, holds = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    return {t.test_code: t for t in created}


def test_lines_of_one_method_are_judged_on_their_own(client, people, fluids):
    first, second = fluids["disintegration_fluid_1"], fluids["disintegration_fluid_2"]
    assert services.stage_siblings(first) == [] and services.stage_siblings(second) == []
    second = units(people, second, *[OK] * 5, NO)  # 2nd fluid goes on to 18 units
    first = units(people, first, *[OK] * 6)
    assert services.stage_refusal(first) is None
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[first.pk])).content.decode()
    assert "No more units are needed" in page and "Record a unit of stage 2" not in page
    assert "Record observation" not in page
    submitted, _ = submit(people, first)  # decided at 6 units whatever the 2nd fluid needs
    assert submitted.conforms is True and submitted.stage_record()["units"] == 6
    second = units(people, second, *[OK] * 12)
    other, _ = submit(people, second)
    assert other.conforms is True and other.stage_record()["conforming"] == 17
    review(people, first)
    review(people, second)
    assert AnalyticalTest.objects.filter(state="reviewed").count() == 2


def test_a_statement_is_judged_against_units_of_the_same_table_only():
    from reporting import conformity

    staged = {
        "result_type": "qualitative",
        "unit": "",
        "expected_result": "conforms",
        "expected_text": "Disintegrates within 15 minutes",
        "stages": {"name": "Disintegration: 6 units, then 12 more"},
    }
    plain = {key: value for key, value in staged.items() if key != "stages"}
    assert conformity._kind_mismatch(staged, staged) == ""
    assert "judges the result in stages" in conformity._kind_mismatch(staged, plain)
    assert "does not judge the result in stages" in conformity._kind_mismatch(plain, staged)


def test_a_unit_recorded_after_a_met_first_stage_is_judged_by_the_second(people, disintegration):
    _, test = disintegration
    test = units(people, test, *[OK] * 6)
    assert test.units_due() == 6
    # Not offered on the page, but a unit recorded is never left out: all 18 are then judged.
    test = units(people, test, NO)
    assert test.units_due() == 18
    with pytest.raises(ValidationError, match="18 units are required: stage 2"):
        submit(people, test)
    test = units(people, test, *[OK] * 11)
    submitted, _ = submit(people, test)
    assert submitted.conforms is True and submitted.stage_record()["conforming"] == 17
