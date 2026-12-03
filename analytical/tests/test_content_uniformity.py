"""Uniformity of dosage units by content uniformity (an acceptance table of the acceptance value,
oq.stage-table/2) on PostgreSQL: ten units decided by their acceptance value, twenty more when it
exceeds L1, a unit outside the L2 bounds at the last stage opening an investigation, units
recorded after a met stage judged by the next, corrections deciding the stage again, lines of the
same units judged on their own, the frozen evidence and the test's pages."""

import copy
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from analytical import gates, imports, services
from analytical.contracts import parse_requirement
from analytical.fixtures import requirement_payload
from analytical.models import Investigation

from .conftest import fresh, login, record, review, submit

pytestmark = pytest.mark.django_db(transaction=True)

# Mean 100.0, s = sqrt(40 / 9) = 2.108: acceptance value 2.4 s = 5.1.
STAGE_1_MET = ("98.0",) * 5 + ("102.0",) * 5
# Mean 97.4 (M = 98.5), s = 8.222: acceptance value 1.1 + 2.4 s = 20.8, above L1.
STAGE_1_NOT_MET = ("74.0",) + ("100.0",) * 9


@pytest.fixture
def uniformity(people, make_lot):
    lot, sample = make_lot("SYN-CU-1", tests=("content_uniformity", "content_uniformity_b"))
    created, holds = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    return lot, {t.test_code: t for t in created}


def test_the_payload_parses_and_is_held_when_the_line_does_not_fit_its_table():
    payload = requirement_payload("content_uniformity")
    spec = parse_requirement(payload)
    assert spec.is_staged and spec.stages.by_acceptance_value
    assert (spec.most_units, spec.units_due([]), spec.units_text) == (
        30,
        10,
        "10, up to 30 in stages",
    )
    assert spec.acceptance.startswith(
        "Content uniformity: acceptance value L1 = 15.0, L2 = 25.0, T = 100.0 % of label claim. "
        "Stage 1, 10 units: acceptance value of 10 units ≤ 15.0 (k = 2.4)."
    )
    for changes, message in [
        ({"reporting_decimals": 0}, "rounded to at least 1 decimal place"),
        ({"upper_limit": "20"}, "acceptance value at its last stage"),
        ({"lower_limit": "1"}, "acceptance value at its last stage"),
        ({"replicates": 6}, "units of its first stage"),
    ]:
        with pytest.raises(ValidationError, match=message):
            parse_requirement({**copy.deepcopy(payload), **changes})


def test_ten_units_within_l1_are_submitted_with_their_acceptance_value(people, uniformity):
    lot, tests = uniformity
    test = record(people, tests["content_uniformity"], *STAGE_1_MET)
    assert test.units_due() == 10
    submitted, investigation = submit(people, test)
    assert investigation is None
    assert (submitted.reportable_value, submitted.reportable_text, submitted.conforms) == (
        Decimal("5.1"),
        "5.1",
        True,
    )
    assert submitted.mean_value == Decimal("100")
    assert submitted.stage_record() == {
        "reached": 1,
        "of": 2,
        "units": 10,
        "quantity": "acceptance_value",
    }
    review(people, test)
    (result,) = [
        r for r in gates.lot_evidence(lot)["results"] if r["test_code"] == "content_uniformity"
    ]
    assert result["stage"]["quantity"] == "acceptance_value" and result["reportable"] == "5.1"


def test_units_recorded_after_a_met_stage_are_judged_by_the_second(client, people, uniformity):
    _, tests = uniformity
    test = record(people, tests["content_uniformity"], *STAGE_1_MET)
    login(client, people["analyst"])
    detail = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "Stage 1 of the acceptance table is met" in detail and "Submit for review" in detail
    assert "for another drug substance assayed in them" in detail
    assert "Record a unit of stage 2" in detail
    # A unit recorded is never left out: the test is then judged on 30 units.
    test = record(people, test, "100.0")
    assert test.units_due() == 30
    with pytest.raises(ValidationError, match="30 units are required: stage 2"):
        submit(people, test)
    test = record(people, test, *(("100.0",) * 19))
    submitted, _ = submit(people, test)
    # 30 units: mean 100, s = sqrt(40 / 29) = 1.174, AV = 2.0 s = 2.3.
    assert submitted.conforms is True and submitted.reportable_value == Decimal("2.3")
    assert submitted.stage_record()["reached"] == 2


def test_a_correction_decides_the_stage_again(people, uniformity):
    _, tests = uniformity
    test = record(people, tests["content_uniformity"], *STAGE_1_MET)
    assert test.units_due() == 10
    services.correct_observation(
        actor=people["analyst"],
        observation=test.current_observations().get(replicate=1),
        raw_reference="NB-CU-1 p1",
        reason="Transcription error: 58.0 read as 98.0",
        value=Decimal("58.0"),
    )
    test = fresh(test)
    assert test.units_due() == 30  # the acceptance value of 10 now exceeds L1
    with pytest.raises(ValidationError, match="Stage 1 of the acceptance table is not met"):
        submit(people, test)
    services.correct_observation(
        actor=people["analyst"],
        observation=test.current_observations().get(replicate=1),
        raw_reference="NB-CU-1 p1",
        reason="Back to the value on the worksheet",
        value=Decimal("98.0"),
    )
    assert fresh(test).units_due() == 10


def test_an_acceptance_value_too_large_to_store_is_refused(people, uniformity):
    _, tests = uniformity
    huge = ("999999999990.0",) * 5 + ("-999999999990.0",) * 5
    test = record(people, tests["content_uniformity"], *huge)
    test = record(people, test, *(("0.0",) * 20))
    with pytest.raises(ValidationError, match="too large to be stored"):
        submit(people, test)
    assert fresh(test).state == "open"


def test_an_acceptance_value_above_l1_asks_for_twenty_more_units(client, people, uniformity):
    _, tests = uniformity
    test = record(people, tests["content_uniformity"], *STAGE_1_NOT_MET)
    assert test.units_due() == 30
    with pytest.raises(ValidationError, match="Stage 1 of the acceptance table is not met"):
        submit(people, test)
    assert not Investigation.objects.exists()
    assert services.outside_limits(fresh(test)) == []
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "units 11 to 30" in page and "10 of 30" in page
    assert "mean 97.400, s 8.222, M 98.500: acceptance value |M − mean| + 2.4 s = 20.8" in page
    form = client.get(reverse("analytical:observation_new", args=[test.pk])).content.decode()
    assert "Record unit 11" in form and "2 of 2: 20 more units" in form


def test_thirty_units_within_l1_and_l2_conform(people, uniformity):
    _, tests = uniformity
    # 90 and 110 five times each: AV of 10 is 25.3; with 20 more at 100 the AV of 30 is 11.7.
    test = record(people, tests["content_uniformity"], *(("90.0",) * 5 + ("110.0",) * 5))
    test = record(people, test, *(("100.0",) * 20))
    submitted, investigation = submit(people, test)
    assert investigation is None and submitted.conforms is True
    assert submitted.reportable_value == Decimal("11.7")
    assert submitted.stage_record()["reached"] == 2
    review(people, test)


def test_a_unit_outside_the_l2_bounds_is_out_of_specification(people, uniformity):
    _, tests = uniformity
    test = record(people, tests["content_uniformity"], *STAGE_1_NOT_MET)
    test = record(people, test, *(("100.0",) * 20))
    with pytest.raises(ValidationError, match="Every unit of the acceptance table"):
        services.record_observation(
            actor=people["analyst"], test=test, value=Decimal("100"), raw_reference="x"
        )
    submitted, investigation = submit(people, test)
    # The acceptance value of 30 units (9.5) meets L1, but 74.0 is below 0.75 M = 74.35.
    assert submitted.conforms is False and submitted.reportable_value == Decimal("9.5")
    assert investigation.trigger == (
        "Out-of-specification content_uniformity: stage 2 of the acceptance table not met (no "
        "unit below 0.75 M or above 1.25 M); acceptance value of 30 units 9.5 % of label claim"
    )


def test_lines_of_the_same_units_are_judged_on_their_own(people, uniformity):
    _, tests = uniformity
    a, b = tests["content_uniformity"], tests["content_uniformity_b"]
    assert services.stage_siblings(a) == [] and services.stage_siblings(b) == []
    record(people, b, *STAGE_1_NOT_MET)  # B goes on to 30 units
    a = record(people, a, *STAGE_1_MET)
    assert services.stage_refusal(a) is None
    submitted, _ = submit(people, a)  # A is decided at 10 units whatever B needs
    assert submitted.conforms is True and submitted.stage_record()["units"] == 10


def test_an_instrument_file_imports_only_the_units_due(people, make_lot):
    _, sample = make_lot("SYN-CU-F", tests=("content_uniformity_file",))
    (test,), _ = services.assign_tests(actor=people["analyst"], sample=sample, reason="Assign")
    assert imports.import_refusal(test) is None
    test = record(people, test, *STAGE_1_MET)
    assert "units of this stage are recorded" in imports.import_refusal(fresh(test))
    record(people, test, *STAGE_1_NOT_MET[:1])
    assert imports.import_refusal(fresh(test)) is None  # stage 2's units are due


def test_the_test_page_explains_the_acceptance_value(client, people, uniformity):
    _, tests = uniformity
    test = record(people, tests["content_uniformity"], *STAGE_1_MET)
    submit(people, test)
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "each unit and the acceptance value of the units rounded half-up to 1 decimal" in page
    assert "the mean, the standard deviation s and the reference value M are not rounded" in page
    assert "The acceptance value of the units tested." in page
    assert "decided at stage 1" in page
    assert "acceptance value |M − mean| + 2.4 s = 5.1" in page
