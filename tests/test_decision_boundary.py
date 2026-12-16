"""A decision rule describes proximity to a limit. It cannot widen the signed specification."""

import hashlib
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from analytical import gates
from analytical import services as analytical
from analytical.models import AnalyticalTest
from catalog import services as catalog
from core.decision_rules import CONDITIONAL_FAIL, CONDITIONAL_PASS
from core.models import AuditEvent, ElectronicSignature
from reporting import services as reporting
from sampling import services as sampling
from tests.test_integrated_journey import PIN, approve, assign_and_sample, dispose, observed_test
from tests.test_integrated_journey import integrated as integrated  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("approved_issuer")]


def revise(data, low, high):
    """Approve a new interval with an unchanged non-binary statement and uncertainty budget."""
    people = data["people"]
    draft = catalog.new_specification_revision(
        actor=people["author"],
        specification=data["spec"].specification,
        basis="Synthetic limits for the new revision",
        effective_from=timezone.now() - timedelta(minutes=1),
        effective_until=timezone.now() + timedelta(days=365),
        reason="Check the change in limits",
    )
    catalog.remove_test_line(actor=people["author"], line=draft.tests.get(), reason="New limits")
    catalog.add_test_line(
        actor=people["author"],
        revision=draft,
        reason="State uncertainty and the approved interval",
        code="assay",
        name="Assay",
        method=data["method"].method,
        result_type="numeric",
        unit="%",
        lower_limit=Decimal(low),
        upper_limit=Decimal(high),
        lower_inclusive=True,
        upper_inclusive=True,
        reporting_decimals=2,
        replicates=1,
        replicate_limits=True,
        max_retests=0,
        required=True,
        decision_rule="non_binary",
        uncertainty=Decimal("0.8"),
        coverage_factor=Decimal("2"),
        uncertainty_basis="Synthetic uncertainty budget UB-001",
        guard_band_multiplier=Decimal("1"),
    )
    data["spec"] = approve(draft, people["approver"])


def reviewed(data, reading):
    revise(data, "95", "105")
    sample = assign_and_sample(data)
    test, investigation = observed_test(data, sample, reading)
    return analytical.review_test(
        actor=data["people"]["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Independently verify the original observation",
    ), investigation


@pytest.mark.parametrize("reading", ["94.60", "105.40"])
def test_a_reviewed_conditional_failure_cannot_release_the_lot(integrated, reading):
    lot = integrated["lot"]
    test, investigation = reviewed(integrated, reading)
    assert investigation.is_open
    assert test.statement == CONDITIONAL_FAIL and test.conforms is False
    event = AuditEvent.objects.get(action="test.submitted", object_id=str(test.pk))
    assert event.after["statement"] == CONDITIONAL_FAIL
    assignment = sampling.current_assignment(lot)
    hold = f"{investigation.label} is open: {investigation.trigger}."
    assert hold in gates.lot_blockers(lot)
    with pytest.raises(ValidationError) as refusal:
        dispose(integrated, integrated["people"]["approver"])
    assert hold in refusal.value.messages
    lot.refresh_from_db()
    assert lot.state == "quarantine" and reporting.preview(lot)[2]
    assert not ElectronicSignature.objects.filter(
        object_type="quality.lot", object_id=str(lot.pk), meaning="approved"
    ).exists()

    # A later specification could pass this value. The original judgment stays with the lot.
    revise(integrated, "94", "106")
    same = AnalyticalTest.objects.get(pk=test.pk)
    assert same.current_observations().get().value == Decimal(reading)
    assert same.requirement == test.requirement and same.statement == CONDITIONAL_FAIL
    assert same.conforms is False
    assert sampling.current_assignment(lot).payload_hash == assignment.payload_hash
    assert AuditEvent.objects.get(pk=event.pk).after == event.after
    investigation.refresh_from_db()
    assert investigation.is_open
    with pytest.raises(ValidationError):
        dispose(integrated, integrated["people"]["approver"])


def test_a_certificate_keeps_the_conditional_pass_at_the_original_limit(integrated):
    people = integrated["people"]
    test, investigation = reviewed(integrated, "105.00")
    assert investigation is None and test.statement == CONDITIONAL_PASS
    released = dispose(integrated, people["approver"])
    (result,) = released.disposition_evidence["analytical"]["results"]
    assert result["decision_rule"]["statement"] == CONDITIONAL_PASS
    _, evidence_hash, blockers = reporting.preview(released)
    assert not blockers
    version = reporting.issue_report(
        actor=people["approver"],
        pin=PIN,
        lot=released,
        recipient="Synthetic recipient",
        evidence_hash=evidence_hash,
        reason="Issue against the signed specification",
    ).versions.get(number=1)
    issued = version.snapshot
    digest = version.pdf_sha256
    pdf = reporting.read_pdf(actor=people["reviewer"], version=version)
    assert hashlib.sha256(pdf).hexdigest() == digest

    # The new limit would fail this reading. Neither the signature nor the issue is rewritten.
    revise(integrated, "96", "104")
    version.refresh_from_db()
    assert version.snapshot == issued and version.pdf_sha256 == digest
    assert reporting.read_pdf(actor=people["reviewer"], version=version) == pdf
    released.refresh_from_db()
    assert released.disposition_evidence["analytical"]["results"] == [result]
    assert AnalyticalTest.objects.get(pk=test.pk).statement == CONDITIONAL_PASS
