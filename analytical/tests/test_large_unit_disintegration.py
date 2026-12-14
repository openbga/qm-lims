"""Site-selected Test B keeps a distinct frozen table and one decision across both groups."""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from analytical import fixtures, gates, services
from analytical.contracts import canonical_hash, content_hash
from analytical.models import Investigation
from core import stage_tests
from core.models import AuditEvent, ElectronicSignature, PINCredential
from reporting import conformity

from .conftest import fresh, login, review, submit
from .test_contract_staged import report, unit

pytestmark = pytest.mark.django_db(transaction=True)

OK, NO = "conforms", "does_not_conform"
SEEN = {OK: "Synthetic observation within criterion", NO: "Outside synthetic criterion"}


def assign(people, make_lot, number):
    lot, sample = make_lot(number, tests=("disintegration",))
    (test,), holds = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Assign the approved line"
    )
    assert not holds
    return lot, test


@pytest.fixture
def large(people, make_lot, monkeypatch):
    line = fixtures.SPECIFICATIONS_V6["disintegration"]
    monkeypatch.setitem(line, "stages", stage_tests.TEST_B_TABLE.data())
    return assign(people, make_lot, "SYN-LG-01")


def record(people, test, *outcomes, who="analyst"):
    for outcome in outcomes:
        services.record_observation(
            actor=people[who],
            test=test,
            expected_revision=test.revision,
            outcome=outcome,
            observed_text=SEEN[outcome],
            raw_reference="SYN-LG-01 worksheet",
        )
        test = fresh(test)
    return test


def test_existing_work_keeps_its_table_and_cannot_be_used_as_test_b(
    people, make_lot, client, monkeypatch
):
    lot, old = assign(people, make_lot, "SYN-LG-OLD")
    reviewed = record(people, old, *[OK] * 6)
    submit(people, reviewed)
    review(people, reviewed)
    before = gates.lot_evidence(lot)["results"]
    line = fixtures.SPECIFICATIONS_V6["disintegration"]
    # The synthetic provider resolves its current line for every lot. While it calls for
    # Test B, a previously reviewed result cannot satisfy it, despite the identical counts.
    with monkeypatch.context() as changed:
        changed.setitem(line, "stages", stage_tests.TEST_B_TABLE.data())
        _, new = assign(people, make_lot, "SYN-LG-NEW")
        assert gates.lot_evidence(lot)["results"] == []
        assert any("current approved requirement" in reason for reason in gates.lot_blockers(lot))
        assert fresh(old).requirement_hash == old.requirement_hash
        assert fresh(old).state == "reviewed"
    # Against its own original approved line, every item of release evidence is unchanged.
    old = fresh(old)
    assert old.requirement["stages"]["name"] == "Disintegration: 6 units, then 12 more"
    assert old.requirement["stages"]["stages"] == new.requirement["stages"]["stages"]
    assert old.requirement_hash != new.requirement_hash
    assert content_hash(old.requirement) != content_hash(new.requirement)
    assert "another acceptance table" in conformity._kind_mismatch(new.requirement, old.requirement)
    assert gates.lot_evidence(lot)["results"] == before
    login(client, people["auditor"])
    page = client.get(reverse("analytical:test_detail", args=[old.pk])).content.decode()
    assert "Group 1" not in page and stage_tests.TEST_B_NAME not in page


def test_recording_group_cannot_change_under_a_stale_form_or_service_call(people, client, large):
    _, test = large
    test = record(people, test, OK, OK)
    url = reverse("analytical:observation_new", args=[test.pk])
    login(client, people["analyst"])
    form = client.get(url).context["form"]
    assert form["expected_revision"].value() == test.revision
    data = {"outcome": OK, "observed_text": SEEN[OK], "raw_reference": "SYN-LG-A"}
    assert client.post(url, data).status_code == 422
    assert test.current_observations().count() == 2
    other = record(people, test, OK, who="analyst2")
    data["expected_revision"] = test.revision
    response = client.post(url, data, follow=True)
    assert services.STALE in response.content.decode()
    with pytest.raises(ValidationError, match="Record changed"):
        services.record_observation(actor=people["analyst"], test=other, **data)
    with pytest.raises(ValidationError, match="Record changed"):
        services.record_observation(
            actor=people["analyst"],
            test=test,
            outcome=OK,
            observed_text=SEEN[OK],
            raw_reference="SYN-LG-A",
        )
    assert AuditEvent.objects.filter(action="observation.recorded").count() == 3
    assert not Investigation.objects.exists()
    with pytest.raises(ValidationError, match="6 units are required"):
        submit(people, other)
    assert ("Recording group", "2 of 2") in client.get(url).context["summary"]
    data["expected_revision"] = other.revision
    assert client.post(url, data).status_code == 302
    assert fresh(test).current_observations().get(replicate=4).raw_reference == "SYN-LG-A"


def test_a_report_for_large_units_still_requires_a_whole_stage(people, client, large):
    _, test = large
    login(client, people["analyst"])
    form = client.get(reverse("analytical:contract_result", args=[test.pk])).content.decode()
    assert stage_tests.TEST_B_NAME in form and "6 units in two groups of 3" in form
    readings = [unit(OK, f"Synthetic unit {i}") for i in range(1, 7)]
    with pytest.raises(ValidationError, match="Enter every unit of each stage"):
        report(people, test, readings=readings[:3])
    assert not fresh(test).current_observations().exists()
    report(people, test, readings=readings)
    submitted, investigation = submit(people, test)
    assert investigation is None and submitted.stage_record()["conforming"] == 6
    assert submitted.current_observations().get(replicate=4).observed_text == "Synthetic unit 4"
    assert submitted.spec.stages == stage_tests.TEST_B_TABLE


def test_correction_keeps_group_and_original_in_the_reviewed_record(people, client, large):
    lot, test = large
    with pytest.raises(PermissionDenied):
        record(people, test, OK, who="reviewer")
    test = record(people, test, *[OK] * 6)
    assert test.units_due() == 6
    original = test.current_observations().get(replicate=4)
    login(client, people["multi"])
    url = reverse("analytical:observation_correct", args=[original.pk])
    assert ("Recording group", "2 of 2") in client.get(url).context["summary"]
    correction = services.correct_observation(
        actor=people["multi"],
        observation=original,
        outcome=NO,
        raw_reference="SYN-LG-01 sheet 2",
        observed_text=SEEN[NO],
        reason="The fourth observation was transcribed incorrectly",
    )
    event = AuditEvent.objects.get(action="observation.corrected")
    assert event.before["observation"] == original.pk
    assert event.after["observation"] == correction.pk and event.actor == people["multi"]
    assert fresh(original).observed_text == SEEN[OK]
    assert correction.supersedes_id == original.pk and correction.replicate == 4
    test = fresh(test)
    assert test.units_due() == 18
    next_unit = client.get(reverse("analytical:observation_new", args=[test.pk]))
    assert "Recording group" not in dict(next_unit.context["summary"])
    with pytest.raises(ValidationError, match="Stage 1 of the acceptance table is not met"):
        submit(people, test)
    assert not Investigation.objects.exists()
    test = record(people, test, *[OK] * 11, NO)
    submitted, investigation = submit(people, test)
    assert investigation is None and submitted.conforms
    with pytest.raises(ValidationError, match="own test"):
        review(people, submitted, who="multi")
    with pytest.raises(ValidationError, match="not accepted"):
        services.review_test(
            actor=people["reviewer"],
            pin="00000000",
            test=submitted,
            expected_revision=submitted.revision,
            reason="Check the corrected result",
        )
    assert PINCredential.objects.get(user=people["reviewer"]).failures == 1
    assert not ElectronicSignature.objects.exists()
    reviewed = review(people, submitted)
    signature = ElectronicSignature.objects.get(object_type="analytical.analyticaltest")
    assert signature.signer == people["reviewer"]
    assert signature.content["requirement_hash"] == canonical_hash(reviewed.requirement)
    (result,) = gates.lot_evidence(lot)["results"]
    assert result["requirement_hash"] == reviewed.requirement_hash
    assert stage_tests.TEST_B_NAME in result["acceptance"]
    assert result["stage"] == {
        "reached": 2,
        "of": 2,
        "units": 18,
        "quantity": "outcome",
        "conforming": 16,
    }
    assert len(result["replicates"]) == 18
    assert result["replicates"][3]["raw_reference"] == correction.raw_reference
    login(client, people["auditor"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert page.count("Group 1") == 3 and page.count("Group 2") == 4  # includes the original
    assert stage_tests.TEST_B_NAME in page


@pytest.mark.parametrize(("misses", "reached", "conforming"), [(3, 1, 3), (2, 2, 15)])
def test_terminal_failure_opens_one_investigation(people, large, misses, reached, conforming):
    lot, test = large
    test = record(people, test, *[NO] * misses, *[OK] * (6 - misses))
    if reached == 1:
        with pytest.raises(ValidationError, match="decided this test at stage 1"):
            record(people, test, OK)
    else:
        test = record(people, test, *[OK] * 11, NO)
    submitted, investigation = submit(people, test)
    assert not submitted.conforms
    assert submitted.stage_record()["conforming"] == conforming
    assert submitted.stage_record()["reached"] == reached
    assert Investigation.objects.get(lot=lot, test=test) == investigation
