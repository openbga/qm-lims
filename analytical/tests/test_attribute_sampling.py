"""Counts judged by a plan of sampling by attributes (oq.stage-table/4) on PostgreSQL: one count
for each sample, a first sample that accepts or rejects decides the test, a count in between asks
for the second sample and the count in both decides, a rejection opens an investigation, no
further sample is recorded once the plan decides, a sample holds no more nonconforming units than
its units, corrections decide again, the frozen evidence and the test's pages."""

import copy
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from analytical import gates, imports, services
from analytical.contracts import parse_requirement
from analytical.fixtures import requirement_payload
from analytical.models import Investigation

from .conftest import PIN, fresh, login, review, submit

pytestmark = pytest.mark.django_db(transaction=True)


def count(people, test, *values, who="analyst"):
    for value in values:
        services.record_observation(
            actor=people[who], test=test, value=Decimal(value), raw_reference="INSP-1 p1"
        )
    return fresh(test)


@pytest.fixture
def inspection(people, make_lot):
    lot, sample = make_lot(
        "SYN-AQL-1", tests=("inspection_major", "inspection_critical", "inspection_minor")
    )
    created, holds = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    return lot, {t.test_code: t for t in created}


def test_the_payload_parses_and_is_held_when_the_line_does_not_fit_its_plan():
    payload = requirement_payload("inspection_major")
    spec = parse_requirement(payload)
    assert spec.is_staged and spec.stages.by_count and not spec.is_qualitative
    assert (spec.most_units, spec.units_due([]), spec.units_text) == (
        2,
        1,
        "1 count for each sample, 2 samples at most",
    )
    assert spec.acceptance == (
        "Double sampling: 50 units, then 50 more. Sample 1, 50 units: accept with at most 0 "
        "nonconforming units in the 50 units inspected, reject with 3 or more. Sample 2, 50 more "
        "units: accept with at most 3 nonconforming units in the 100 units inspected, reject "
        "with 4 or more."
    )
    for changes, message in [
        ({"unit": "CFU/g"}, "count in the unit count"),
        ({"result_type": "numeric", "unit": "count"}, "count in the unit count"),
        ({"reporting_decimals": 0}, "not rounded"),
        ({"replicates": 2}, "once for each sample"),
        ({"replicate_limits": True}, "once for each sample"),
        ({"upper_limit": "4"}, "accept number of its last sample"),
        ({"lower_limit": "0"}, "accept number of its last sample"),
        ({"upper_inclusive": False}, "accept number of its last sample"),
    ]:
        with pytest.raises(ValidationError, match=message):
            parse_requirement({**copy.deepcopy(payload), **changes})


def test_a_first_sample_that_accepts_is_submitted_reviewed_and_frozen(people, inspection):
    lot, tests = inspection
    test = count(people, tests["inspection_major"], 0)
    assert test.units_due() == 1
    submitted, investigation = submit(people, test)
    assert investigation is None
    assert (submitted.reportable_value, submitted.reportable_text, submitted.conforms) == (
        Decimal(0),
        "0",
        True,
    )
    assert submitted.mean_value is None
    record = {
        "reached": 1,
        "of": 2,
        "units": 1,
        "quantity": "nonconforming",
        "counts": "items",
        "inspected": 50,
    }
    assert submitted.stage_record() == record
    review(people, test)
    (result,) = [
        r for r in gates.lot_evidence(lot)["results"] if r["test_code"] == "inspection_major"
    ]
    assert result["stage"] == record and result["reportable"] == "0"


def test_a_count_in_between_asks_for_the_second_sample(client, people, inspection):
    _, tests = inspection
    test = count(people, tests["inspection_major"], 2)
    assert test.units_due() == 2
    with pytest.raises(ValidationError, match="Sample 1 of the sampling plan neither accepts"):
        submit(people, test)
    # Inspecting the second sample is part of the test: nothing is outside the limits yet.
    assert services.outside_limits(fresh(test)) == []
    assert not Investigation.objects.exists()
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "Next sample" in page and "2 nonconforming units found in 50 units" in page
    assert "Inspect sample 2 and record the count found in it" in page
    assert "Sampling plan" in page and "50 more, 100 in all" in page
    assert "counting nonconforming units" in page
    form = client.get(reverse("analytical:observation_new", args=[test.pk])).content.decode()
    assert "Record the count of sample 2" in form and "2 of 2: 50 more units" in form
    assert "Count found in this sample" in form and "at most the units of the sample" in form
    test = count(people, test, 1)
    with pytest.raises(ValidationError, match="Every sample of the sampling plan is recorded"):
        count(people, test, 0)
    submitted, investigation = submit(people, test)
    assert investigation is None and submitted.conforms is True
    assert submitted.reportable_value == Decimal(3)
    assert submitted.stage_record()["inspected"] == 100
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "decided at sample 2" in page and "3 nonconforming units found in 100 units" in page


def test_the_count_in_both_samples_above_the_accept_number_is_out_of_specification(
    people, inspection
):
    lot, tests = inspection
    test = count(people, tests["inspection_major"], 2, 2)
    assert services.outside_limits(fresh(test)) == ["2", "2"]
    submitted, investigation = submit(people, test)
    assert (submitted.conforms, submitted.reportable_value) == (False, Decimal(4))
    assert investigation.trigger == (
        "Out-of-specification inspection_major: sample 2 of the sampling plan rejects, 4 "
        "nonconforming units found in the 100 units inspected (accept with at most 3, reject "
        "with 4 or more)"
    )
    assert investigation.lot_id == lot.pk and investigation.test_id == test.pk


def test_a_first_sample_that_rejects_decides_the_test(client, people, inspection):
    _, tests = inspection
    test = count(people, tests["inspection_major"], 3)
    assert test.units_due() == 1
    assert services.outside_limits(fresh(test)) == ["3"]
    with pytest.raises(ValidationError, match="Sample 1 of the sampling plan rejects"):
        count(people, test, 0)
    login(client, people["analyst"])
    response = client.get(reverse("analytical:observation_new", args=[test.pk]), follow=True)
    assert "Sample 1 of the sampling plan rejects" in response.content.decode()
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "decided at sample 1" in page and "Rejects" in page and "Next sample" not in page
    submitted, investigation = submit(people, test)
    assert (submitted.conforms, submitted.stage_record()["inspected"]) == (False, 50)
    assert investigation.trigger == (
        "Out-of-specification inspection_major: sample 1 of the sampling plan rejects, 3 "
        "nonconforming units found in the 50 units inspected (accept with at most 0, reject "
        "with 3 or more)"
    )


def test_a_first_sample_that_accepts_takes_no_second(people, inspection):
    _, tests = inspection
    test = count(people, tests["inspection_major"], 0)
    with pytest.raises(ValidationError, match="Sample 1 of the sampling plan accepts"):
        count(people, test, 0)
    # A single plan has one sample only.
    critical = count(people, tests["inspection_critical"], 0)
    with pytest.raises(ValidationError, match="Every sample of the sampling plan is recorded"):
        count(people, critical, 0)


def test_a_sample_holds_no_more_nonconforming_units_than_its_units(people, inspection):
    _, tests = inspection
    with pytest.raises(ValidationError, match="Sample 1 has 80 units"):
        count(people, tests["inspection_critical"], 81)
    with pytest.raises(ValidationError, match="whole number"):
        count(people, tests["inspection_critical"], "1.5")
    with pytest.raises(ValidationError, match="less than a value"):
        services.record_observation(
            actor=people["analyst"],
            test=tests["inspection_critical"],
            value=Decimal(1),
            qualifier="<",
            raw_reference="INSP-1 p1",
        )
    # Nonconformities can outnumber the units inspected.
    minor = count(people, tests["inspection_minor"], 25)
    submitted, investigation = submit(people, minor)
    assert submitted.conforms is False and investigation is not None
    assert submitted.stage_record()["counts"] == "nonconformities"
    assert not fresh(tests["inspection_critical"]).current_observations().exists()


def test_a_correction_decides_the_plan_again(people, inspection):
    _, tests = inspection
    test = count(people, tests["inspection_major"], 1)
    first = test.current_observations().get(replicate=1)
    with pytest.raises(ValidationError, match="Sample 1 has 50 units"):
        services.correct_observation(
            actor=people["analyst"],
            observation=first,
            raw_reference="INSP-1 p1",
            reason="Recounted",
            value=Decimal(51),
        )
    services.correct_observation(
        actor=people["analyst"],
        observation=first,
        raw_reference="INSP-1 p1",
        reason="Transcription error: no unit was nonconforming",
        value=Decimal(0),
    )
    test = fresh(test)
    assert test.units_due() == 1
    submitted, _ = submit(people, test)
    assert submitted.conforms is True and submitted.reportable_value == Decimal(0)


def test_a_count_that_rejects_shows_a_failure_when_not_completed(people, inspection):
    _, tests = inspection
    test = count(people, tests["inspection_critical"], 1)
    recorded = services.record_not_completed(
        actor=people["quality2"],
        pin=PIN,
        test=fresh(test),
        expected_revision=fresh(test).revision,
        cause="equipment",
        reason="Synthetic: the inspection booth light failed",
    )
    assert recorded.not_completed_record["outside_limits"] == ["1"]
    assert Investigation.objects.filter(test=test).exists()


def test_a_count_is_recorded_here_by_an_analyst_only(people, inspection):
    _, tests = inspection
    test = tests["inspection_major"]
    assert "record each replicate by hand" in imports.import_refusal(test)
    assert services.contract_refusal(test) is None  # a report is recorded as a whole
    with pytest.raises(PermissionDenied):
        count(people, test, 0, who="reviewer")
    assert not fresh(test).current_observations().exists()


def test_the_reviewer_cannot_review_their_own_count(people, inspection):
    _, tests = inspection
    test = count(people, tests["inspection_critical"], 0, who="multi")
    submit(people, test, who="multi")
    # Holding the reviewer role as well never lifts it.
    with pytest.raises(ValidationError, match="own"):
        review(people, test, who="multi")
    reviewed = review(people, test)
    assert reviewed.state == "reviewed"


def correct(people, test, sample, value, reason="Recounted from the inspection sheet"):
    services.correct_observation(
        actor=people["analyst"],
        observation=fresh(test).current_observations().get(replicate=sample),
        raw_reference="INSP-1 p1",
        reason=reason,
        value=Decimal(value),
    )
    return fresh(test)


def test_a_first_sample_corrected_to_reject_decides_and_names_it(client, people, inspection):
    _, tests = inspection
    test = count(people, tests["inspection_major"], 1, 0)
    test = correct(people, test, 1, 3)
    # The first sample rejects whatever the second shows; the count of both is the result.
    assert services.outside_limits(test) == ["3"]
    submitted, investigation = submit(people, test)
    assert (submitted.conforms, submitted.reportable_value) == (False, Decimal(3))
    assert submitted.stage_record()["reached"] == 1
    assert investigation.trigger == (
        "Out-of-specification inspection_major: sample 1 of the sampling plan rejects, 3 "
        "nonconforming units found in the 50 units inspected (accept with at most 0, reject "
        "with 3 or more)"
    )
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "decided at sample 1" in page


def test_a_second_count_does_not_reject_alone_once_the_first_is_corrected_down(people, inspection):
    _, tests = inspection
    test = count(people, tests["inspection_major"], 1, 3)
    test = correct(people, test, 1, 0)
    # 0 then 3: accepted with 3 of 100, so nothing is outside the limits.
    assert services.outside_limits(test) == []
    submitted, investigation = submit(people, test)
    assert submitted.conforms is True and investigation is None


def test_a_plan_is_never_imported_from_an_instrument_file(people, make_lot):
    _, sample = make_lot("SYN-AQL-F", tests=("inspection_file",))
    (test,), _ = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert imports.import_refusal(test) == imports.PLAN_BY_HAND
