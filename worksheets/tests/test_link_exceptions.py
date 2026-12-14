"""The native observations and QC behind a worksheet stay distinguishable from its notes."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from analytical import services as testing
from analytical.models import AnalyticalTest
from catalog import services as catalog
from catalog.tests.test_decision_rules import guarded_line
from core.decision_rules import NON_BINARY
from tests.test_integrated_journey import approve
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from worksheets import links, services
from worksheets.tests.test_links import (
    assign,
    batch_for,
    checklist,
    new_version,
    open_sheet,
    qc,
    record,
    signed,
)
from worksheets.tests.test_readings import enter, reviewed
from worksheets.tests.test_records import url
from worksheets.tests.test_services import signatures

pytestmark = pytest.mark.django_db(transaction=True)
NOTE = "Reviewed the drawing number"


def submitted(data, test):
    sheet = open_sheet(data, test, checklist(data))
    record(sheet, note=NOTE)
    return signed(sheet, "submit")


def observe(data, test, value):
    row = testing.record_observation(
        actor=data["people"]["analyst"],
        test=test,
        value=Decimal(value),
        raw_reference="SYN-READING",
        reason="Recorded",
    )
    test.refresh_from_db()
    return row


def review_pages(client, sheet):
    for name in ("detail", "review", "return"):
        response = client.get(url(name, sheet))
        assert response.status_code == 200
        yield response.content.decode()


def test_open_reading_and_correction_precede_notes_and_do_not_create_a_result(integrated, client):
    test = assign(integrated)
    sheet = submitted(integrated, test)
    reviewer = integrated["people"]["reviewer"]
    client.force_login(reviewer)
    original = observe(integrated, test, "93.60")
    current = services.linked_source(sheet)
    for page in review_pages(client, sheet):
        assert "Not evaluated" in page
        assert page.index("Outside limits") < page.index("93.60 %") < page.index(NOTE)
        assert "Replicate 1" in page and "Out of specification" not in page
    assert "linked_exceptions" not in sheet.submission
    assert test.conforms is None and test.state == AnalyticalTest.State.OPEN

    testing.correct_observation(
        actor=sheet.created_by,
        observation=original,
        value=Decimal("101.00"),
        raw_reference="SYN-RECHECK",
        reason="Updated from the original log",
    )
    with pytest.raises(ValidationError, match="changed"):
        signed(sheet, "review", reviewer, source_token=current.token)
    for page in review_pages(client, sheet):
        assert "Earlier reading outside limits" in page
        assert page.index("93.60 %") < page.index("101.00 %") < page.index(NOTE)
        assert page.index("Updated from the original log") < page.index(NOTE)
        assert "Out of specification" not in page
    result = signed(sheet, "review", reviewer)
    assert result.submission == sheet.submission
    evidence = result.review_evidence["linked_exceptions"]
    assert "outside" not in evidence
    assert evidence["corrections"] == testing.corrections(test)
    assert (
        signatures(result).get(meaning="worksheet_reviewed").content["review_evidence"]
        == result.review_evidence
    )
    test.refresh_from_db()
    assert test.state == AnalyticalTest.State.OPEN and not signatures(test).exists()


@pytest.mark.parametrize("individual", [True, False])
def test_only_individually_judged_replicates_are_flagged_with_a_passing_mean(
    integrated, client, individual
):
    data = integrated
    people = data["people"]
    actor = people["author"]
    spec = catalog.new_specification_revision(
        actor=actor,
        specification=data["spec"].specification,
        basis="Synthetic replicate review",
        effective_from=timezone.now(),
        effective_until=timezone.now() + timedelta(days=365),
        reason="Update evidence",
    )
    catalog.remove_test_line(actor=actor, line=spec.tests.get(), reason="Replace the line")
    guarded_line(
        people,
        spec,
        data["method"].method,
        decision_rule=NON_BINARY,
        replicates=2,
        replicate_limits=individual,
    )
    data["spec"] = approve(spec, people["approver"])
    test = assign(data)
    sheet = submitted(data, test)
    observe(data, test, "105.4")
    observe(data, test, "94.0")
    result, _ = testing.submit_test(
        actor=people["analyst"],
        test=test,
        expected_revision=test.revision,
        reason="Check both readings",
    )
    assert result.reportable_text == "99.7"
    assert result.conforms is not individual
    client.force_login(people["reviewer"])
    for page in review_pages(client, sheet):
        assert page.index("99.7 %") < page.index(NOTE)
        if individual:
            assert page.index("105.4 %") < page.index("94.0 %") < page.index(NOTE)
            assert "Replicate 1" in page and "Replicate 2" in page
            assert "Outside limits" in page
        else:
            assert "Outside limits" not in page and "Conforms" in page
    decision = signed(sheet, "review", people["reviewer"])
    assert ("linked_exceptions" in decision.review_evidence) == individual


def test_qc_earlier_failure_and_current_pass_are_separate_and_signed(integrated, client):
    data = integrated
    new_version(data, checks=True)
    test = assign(data)
    batch = batch_for(data, test)
    earlier = qc(data, batch, "88.70")
    current = qc(data, batch, "101.50", earlier)
    sheet = submitted(data, test)
    (item,) = sheet.submission["linked_exceptions"]["qc_corrections"]
    assert item["original"] == earlier.pk and item["replacement"] == current.pk
    assert item["outside_limits"] and item["reason"] == current.reason
    reviewer = data["people"]["reviewer"]
    client.force_login(reviewer)
    for page in review_pages(client, sheet):
        assert "Earlier QC check failed" in page and "Passed" in page
        assert page.index("88.70 %") < page.index("101.50 %") < page.index(NOTE)
        assert page.index("Synthetic check") < page.index(NOTE)
    replacement = qc(data, batch, "102.00", current)
    decision = signed(sheet, "return", reviewer)
    assert decision.submission == sheet.submission
    first, second = decision.review_evidence["linked_exceptions"]["qc_corrections"]
    assert first == item and second["original"] == current.pk
    assert second["replacement"] == replacement.pk and not second["outside_limits"]


def test_a_signed_exception_stays_visible_after_its_value_is_corrected(integrated, client):
    data = integrated
    test = assign(data)
    sheet = open_sheet(data, test, checklist(data))
    record(sheet, note=NOTE)
    row = observe(data, test, "93.60")
    initial = signed(sheet, "submit")
    before = initial.submission["linked_exceptions"]["outside"]
    assert before == [{"replicate": 1, "value": "93.60", "observation": row.pk}]
    testing.correct_observation(
        actor=sheet.created_by,
        observation=row,
        value=Decimal("101.0"),
        raw_reference="SYN-UPDATED",
        reason="New entry from the original",
    )
    client.force_login(data["people"]["reviewer"])
    for page in review_pages(client, initial):
        assert "Changed evidence" in page and "Earlier reading outside limits" in page
        assert "Reading at submission" in page and page.count("93.60 %") >= 2
        assert page.index("101.0 %") < page.index(NOTE)
    decision = signed(initial, "review", data["people"]["reviewer"])
    assert decision.submission == initial.submission
    assert "outside" not in decision.review_evidence["linked_exceptions"]


def test_a_previously_reviewed_reference_still_accepts_its_original_reading(
    integrated, monkeypatch
):
    data = integrated
    new_version(data, checks=True)
    test = assign(data)
    batch = batch_for(data, test)
    earlier = qc(data, batch, "88.70")
    qc(data, batch, "101.50", earlier)
    # Reproduce the former signed projection through the real review service.
    with monkeypatch.context() as old:
        old.setattr(links, "_exceptions", lambda *args: {})
        sheet = reviewed(data, test)
    assert "linked_exceptions" not in sheet.review_evidence
    before = list(signatures(sheet).values())
    source = services.linked_source(sheet)
    assert source.exceptions and source.record == sheet.review_evidence["linked_test"]
    assert enter(sheet).test_id == test.pk
    assert list(signatures(sheet).values()) == before
