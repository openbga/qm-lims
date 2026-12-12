"""Tests judged in stages by an acceptance table (oq.test-requirement/6) on PostgreSQL: units
recorded one by one, a stage not met asking for the next stage's units without opening an
investigation, the result decided at the stage reached, the last stage's failure opening one,
the frozen evidence, the refusals, and the test's pages."""

import copy
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from analytical import gates, imports, services
from analytical.contracts import parse_requirement
from analytical.fixtures import requirement_payload
from analytical.models import AnalyticalTest, Investigation, Observation
from core.models import AuditEvent

from .conftest import PIN, fresh, login, record, review, submit

pytestmark = pytest.mark.django_db(transaction=True)

STAGE_1_MET = ("85", "90", "88", "91", "86", "87")
STAGE_1_NOT_MET = ("84", "90", "88", "91", "86", "87")


@pytest.fixture
def staged(people, make_lot):
    lot, sample = make_lot("SYN-DISS-1", tests=("dissolution", "dissolution_er"))
    created, holds = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    return lot, {t.test_code: t for t in created}


def test_the_payload_parses_and_is_held_when_the_line_does_not_fit_its_table():
    payload = requirement_payload("dissolution")
    spec = parse_requirement(payload)
    assert spec.is_staged and spec.most_units == 24 and spec.units_due([]) == 6
    for changes, message in [
        ({"replicates": 2}, "units of its first stage"),
        ({"replicate_limits": True}, "units of its first stage"),
        ({"reporting_decimals": None}, "needs a reporting precision"),
        ({"lower_limit": "75"}, "mean at its last stage"),
        ({"upper_limit": "100"}, "mean at its last stage"),
        ({"lower_inclusive": False}, "mean at its last stage"),
        ({"stages": {**payload["stages"], "stages": []}}, "acceptance table is invalid"),
        (
            {"result_type": "count", "lower_limit": "80"},
            "Only a numeric result is judged in stages",
        ),
    ]:
        with pytest.raises(ValidationError, match=message):
            parse_requirement({**copy.deepcopy(payload), **changes})
    counting = copy.deepcopy(payload)
    counting["method"] = requirement_payload("plate_tamc")["method"]
    with pytest.raises(ValidationError, match="not counted on plates"):
        parse_requirement(counting)
    missing = {k: v for k, v in payload.items() if k != "stages"}
    with pytest.raises(ValidationError, match="keys differ"):
        parse_requirement(missing)


def test_stage_one_met_is_submitted_without_further_units(people, staged):
    _, tests = staged
    test = record(people, tests["dissolution"], *STAGE_1_MET)
    assert test.units_due() == 6 and test.spec.complete(
        [o.reading for o in test.current_observations()]
    )
    submitted, investigation = submit(people, test)
    assert investigation is None
    assert (submitted.reportable_value, submitted.reportable_text, submitted.conforms) == (
        Decimal("88"),
        "88",
        True,
    )
    assert submitted.stage_record() == {"reached": 1, "of": 3, "units": 6}
    event = AuditEvent.objects.get(action="test.submitted", object_id=str(test.pk))
    assert event.after["values"] == list(STAGE_1_MET) and event.after["conforms"] is True
    review(people, test)


def test_a_stage_not_met_asks_for_the_next_units_and_opens_no_investigation(people, staged):
    lot, tests = staged
    test = record(people, tests["dissolution"], *STAGE_1_NOT_MET)
    assert test.units_due() == 12
    with pytest.raises(ValidationError, match="Stage 1 of the acceptance table is not met"):
        submit(people, test)
    assert fresh(test).state == "open" and not Investigation.objects.exists()
    record(people, test, "70", "78")
    with pytest.raises(ValidationError, match="12 units are required: stage 2"):
        submit(people, test)
    test = record(people, test, "80", "82", "81", "79")
    submitted, investigation = submit(people, test)
    # Mean of 12: 996 / 12 = 83, no unit below 65.
    assert investigation is None and submitted.conforms is True
    assert submitted.reportable_value == Decimal("83")
    assert submitted.stage_record() == {"reached": 2, "of": 3, "units": 12}
    reviewed = review(people, test)
    evidence = gates.lot_evidence(lot)
    (result,) = [r for r in evidence["results"] if r["test_code"] == "dissolution"]
    assert result["stage"] == {"reached": 2, "of": 3, "units": 12}
    assert len(result["replicates"]) == 12
    assert result["acceptance"].startswith("Quantity Q = 80 %. Stage 1, 6 units")
    assert reviewed.state == "reviewed"


def test_the_last_stage_not_met_is_out_of_specification(people, staged):
    _, tests = staged
    test = record(people, tests["dissolution"], *STAGE_1_NOT_MET)
    test = record(people, test, "60", "78", "80", "82", "81", "79")  # one unit below 65
    assert test.units_due() == 24
    test = record(people, test, "80", "81", "82", "83", "84", "85", "64", "63", "80", "80")
    test = record(people, test, "80", "80")
    with pytest.raises(ValidationError, match="Every unit of the acceptance table"):
        services.record_observation(
            actor=people["analyst"], test=test, value=Decimal("90"), raw_reference="x"
        )
    submitted, investigation = submit(people, test)
    assert submitted.conforms is False and investigation is not None
    assert "Out-of-specification dissolution" in investigation.trigger
    assert submitted.stage_record() == {"reached": 3, "of": 3, "units": 24}


def test_units_refused_beyond_the_table_or_as_less_than(people, staged):
    _, tests = staged
    test = tests["dissolution"]
    with pytest.raises(ValidationError, match="cannot be reported as less"):
        services.record_observation(
            actor=people["analyst"],
            test=test,
            value=Decimal("5"),
            qualifier="<",
            raw_reference="x",
        )
    assert not Observation.objects.exists()


def test_units_of_a_next_stage_after_a_met_stage_are_judged_by_it(people, staged):
    _, tests = staged
    test = record(people, tests["dissolution"], *STAGE_1_MET)
    test = record(people, test, "90")  # another time point of the same units went on
    assert test.units_due() == 12
    with pytest.raises(ValidationError, match="12 units are required: stage 2"):
        submit(people, test)
    test = record(people, test, "90", "90", "60", "90", "90")
    with pytest.raises(ValidationError, match="Stage 2 of the acceptance table is not met"):
        submit(people, test)
    assert test.units_due() == 24


def test_a_correction_changes_the_stage_reached(people, staged):
    _, tests = staged
    test = record(people, tests["dissolution"], *STAGE_1_NOT_MET)
    assert test.units_due() == 12
    first = test.current_observations().get(replicate=1)
    services.correct_observation(
        actor=people["analyst"],
        observation=first,
        raw_reference="NB-1 p1",
        reason="Transcription error: 85 read as 84",
        value=Decimal("85"),
    )
    test = fresh(test)
    assert test.units_due() == 6
    submitted, _ = submit(people, test)
    assert submitted.conforms is True


def test_a_unit_that_fails_every_stage_is_outside_the_limits_when_not_completed(people, staged):
    _, tests = staged
    test = record(people, tests["dissolution"], "90", "54", "88")
    spec = fresh(test).spec
    assert spec.fails_alone(Decimal("54")) and not spec.fails_alone(Decimal("70"))
    assert services.outside_limits(fresh(test)) == ["54"]
    recorded = services.record_not_completed(
        actor=people["quality2"],
        pin=PIN,
        test=fresh(test),
        expected_revision=fresh(test).revision,
        cause="equipment",
        reason="Synthetic: the bath temperature failed",
    )
    assert recorded.not_completed_record["outside_limits"] == ["54"]
    assert Investigation.objects.filter(test=test).exists()


def test_a_stage_not_met_is_not_outside_the_limits(people, staged):
    _, tests = staged
    test = record(people, tests["dissolution"], *STAGE_1_NOT_MET)
    assert services.outside_limits(fresh(test)) == []


def test_a_contract_report_states_every_unit_of_the_stages_it_reached(people, staged):
    # Contract laboratory reports of staged tests: analytical/tests/test_contract_staged.py.
    _, tests = staged
    assert services.contract_refusal(tests["dissolution"]) is None
    with pytest.raises(ValidationError, match="Enter every unit of each stage"):
        services.record_contract_result(
            actor=people["analyst"],
            test=tests["dissolution"],
            expected_revision=fresh(tests["dissolution"]).revision,
            laboratory_id=1,
            report_number="R-1",
            report_date=fresh(tests["dissolution"]).created_at.date(),
            raw_reference="Binder 1",
            readings=[],
        )


def test_an_instrument_file_imports_only_the_units_due(people, make_lot):
    _, sample = make_lot("SYN-DISS-F", tests=("dissolution_file",))
    (test,), _ = services.assign_tests(actor=people["analyst"], sample=sample, reason="Assign")
    assert imports.import_refusal(test) is None
    test = record(people, test, *STAGE_1_MET)
    assert "units of this stage are recorded" in imports.import_refusal(test)
    other = AnalyticalTest.objects.get(pk=test.pk)
    services.correct_observation(
        actor=people["analyst"],
        observation=other.current_observations().get(replicate=1),
        raw_reference="NB-1 p1",
        reason="Transcription error",
        value=Decimal("84"),
    )
    assert imports.import_refusal(fresh(test)) is None
    assert fresh(test).units_due() == 12


def test_the_extended_release_range_judges_both_sides(people, staged):
    _, tests = staged
    test = record(people, tests["dissolution_er"], "20", "41", "30", "30", "30", "30")
    assert test.units_due() == 12
    test = record(people, test, "50", "30", "30", "30", "30", "30")
    submitted, _ = submit(people, test)
    # Mean of 12: 381 / 12 = 31.75, rounded to 32.
    assert submitted.conforms is True and submitted.reportable_value == Decimal("32")


def test_the_test_page_shows_the_stages_and_what_comes_next(client, people, staged):
    _, tests = staged
    test = record(people, tests["dissolution"], *STAGE_1_NOT_MET)
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "Acceptance in stages" in page
    assert "Stage 1 of the acceptance table is not met" in page
    assert "units 7 to 12" in page
    assert "6 of 12" in page
    assert "Record observation" in page and "Submit for review" not in page
    assert "Quantity Q = 80 %" in page
    form = client.get(reverse("analytical:observation_new", args=[test.pk])).content.decode()
    assert "Record unit 7" in form and "2 of 3: 6 more units" in form

    met = record(people, tests["dissolution_er"], "20", "40", "30", "30", "30", "30")
    page = client.get(reverse("analytical:test_detail", args=[met.pk])).content.decode()
    assert "Stage 1 of the acceptance table is met" in page
    assert "Record a unit of stage 2" in page
    assert "Submit for review" in page


def test_a_statement_is_judged_against_units_of_the_same_table_only():
    from reporting import conformity

    staged = {"result_type": "numeric", "unit": "%", "stages": {"name": "Quantity Q = 80 %"}}
    other = {**staged, "stages": {"name": "Quantity Q = 75 %"}}
    plain = {"result_type": "numeric", "unit": "%"}
    assert conformity._kind_mismatch(staged, staged) == ""
    assert conformity._kind_mismatch(plain, plain) == ""
    assert "another acceptance table (Quantity Q = 75 %)" in conformity._kind_mismatch(
        other, staged
    )
    assert "judges the result in stages" in conformity._kind_mismatch(staged, plain)
    assert "does not judge the result in stages" in conformity._kind_mismatch(plain, staged)


def test_units_no_open_stage_can_accept_show_a_failure_when_not_completed(people, staged):
    _, tests = staged
    test = record(people, tests["dissolution"], "60", "60", "60", "90", "90", "90")
    assert services.outside_limits(fresh(test)) == ["60", "60", "60", "90", "90", "90"]
    services.record_not_completed(
        actor=people["quality2"],
        pin=PIN,
        test=fresh(test),
        expected_revision=fresh(test).revision,
        cause="equipment",
        reason="Synthetic: the bath temperature failed",
    )
    assert Investigation.objects.filter(test=test).exists()
    assert not AnalyticalTest.objects.filter(parent=test).exists()


def test_the_trigger_of_a_last_stage_not_met_names_the_criteria(people, staged):
    _, tests = staged
    test = record(people, tests["dissolution"], *STAGE_1_NOT_MET)
    test = record(people, test, "60", "78", "80", "82", "81", "79")
    test = record(people, test, *(["80"] * 9), "64", "63", "80")
    _, investigation = submit(people, test)
    assert investigation.trigger == (
        "Out-of-specification dissolution: stage 3 of the acceptance table not met (at most 2 "
        "of 24 units < 65 %); mean of 24 units 80 %"
    )


@pytest.fixture
def time_points(people, make_lot):
    lot, sample = make_lot("SYN-DISS-ER", tests=("dissolution_er", "dissolution_er_8h"))
    created, holds = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    tests = {t.test_code: t for t in created}
    assert services.stage_siblings(tests["dissolution_er"]) == [tests["dissolution_er_8h"]]
    return tests


def test_time_points_of_the_same_units_go_on_to_a_stage_together(people, time_points):
    four, eight = time_points["dissolution_er"], time_points["dissolution_er_8h"]
    four = record(people, four, "20", "40", "30", "30", "30", "30")  # 4 h: stage 1 met
    with pytest.raises(ValidationError, match="has 0 units recorded, fewer than the 6"):
        submit(people, four)
    eight = record(people, eight, "79", "85", "90", "90", "90", "90")  # 8 h: stage 1 not met
    assert eight.units_due() == 12
    with pytest.raises(ValidationError, match="goes on to 12 units"):
        submit(people, four)
    four = record(people, four, "30", "30", "30", "30", "30", "30")
    with pytest.raises(ValidationError, match="has 6 units recorded, fewer than the 12"):
        submit(people, four)
    eight = record(people, eight, "88", "88", "88", "88", "88", "88")
    submitted, _ = submit(people, four)
    assert submitted.conforms is True and submitted.stage_record()["reached"] == 2
    other, _ = submit(people, eight)
    assert other.conforms is True
    review(people, four)
    review(people, eight)


def test_a_time_point_submitted_too_early_is_held_from_review(client, people, time_points):
    four, eight = time_points["dissolution_er"], time_points["dissolution_er_8h"]
    four = record(people, four, "20", "40", "30", "30", "30", "30")
    eight = record(people, eight, "80", "85", "90", "90", "90", "90")
    submit(people, four)
    # The 8 h units are corrected after the 4 h time point was submitted: stage 1 not met.
    services.correct_observation(
        actor=people["analyst"],
        observation=fresh(eight).current_observations().get(replicate=1),
        raw_reference="NB-1 p1",
        reason="Transcription error",
        value=Decimal("79"),
    )
    refusal = services.review_state_refusal(people["reviewer"], fresh(four))
    assert "goes on to 12 units" in refusal
    with pytest.raises(ValidationError, match="goes on to 12 units"):
        review(people, four)
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[eight.pk])).content.decode()
    assert "Submit for review" not in page
    eight = record(people, eight, "88", "88", "88", "88", "88", "88")
    page = client.get(reverse("analytical:test_detail", args=[eight.pk])).content.decode()
    assert "fewer than the 12 of this test" in page and "(return it first)" in page
