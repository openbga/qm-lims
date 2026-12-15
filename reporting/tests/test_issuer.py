"""Independent laboratory approval and the exact issuer bound to each document."""

import json
from datetime import date
from types import SimpleNamespace

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.urls import reverse

from core.models import AuditEvent, ElectronicSignature, PINCredential
from reporting import issuer, services
from reporting.models import IssuingLaboratory, Report
from reporting.tests.conftest import PIN, build_lot
from reporting.tests.test_services import amend, issue, normalized, pdf_text
from suppliers.services import create_supplier
from tests.receipts import supplier_receipt

pytestmark = pytest.mark.django_db(transaction=True)


def draft(actor, version=0):
    return issuer.draft(
        actor=actor,
        name=f"Synthetic laboratory {version + 1}",
        address="10 Synthetic Road",
        telephone="+1 202 555 0100",
        expected_version=version,
        reason="New laboratory details",
    )


def sign(actor, item, pin=PIN, revision=1):
    return issuer.approve(actor=actor, item=item, pin=pin, revision=revision, reason="Checked")


def test_issue_requires_signed_details_and_an_independent_approval(people, lot, client):
    author, reviewer = people["quality2"], people["quality"]
    with pytest.raises(PermissionDenied):
        draft(people["analyst"])
    item = draft(author)
    with pytest.raises(PermissionDenied):
        sign(author, item)
    with pytest.raises(PermissionDenied):
        sign(people["auditor"], item)
    with pytest.raises(ValidationError, match="issuing laboratory"):
        issue(people, lot)
    assert not Report.objects.exists()
    with pytest.raises(ValidationError):
        sign(reviewer, item, pin="00000000")
    assert PINCredential.objects.get(user=reviewer).failures == 1
    assert issuer.current() is None
    client.force_login(author)
    url = reverse("reporting:issuer_approve", args=[item.pk])
    assert client.get(url).status_code == 302
    client.force_login(reviewer)
    assert "Sign and approve" in client.get(url).text
    with pytest.raises(ValidationError, match="Record changed"):
        sign(reviewer, item, revision=0)
    approved = sign(reviewer, item)
    sig = ElectronicSignature.objects.get(meaning=issuer.MEANING)
    assert sig.signer == reviewer and sig.revision == approved.revision == 2
    assert sig.content["address"] == item.address
    assert sig.audit_event.actor == reviewer
    assert AuditEvent.objects.get(action="issuer.drafted").actor == author
    assert "revision 2" in client.get(reverse("reporting:issuer")).text
    with pytest.raises(DatabaseError), transaction.atomic():
        IssuingLaboratory.objects.update(address="Altered")
    with pytest.raises(DatabaseError), transaction.atomic():
        IssuingLaboratory.objects.all().delete()


def test_only_latest_draft_is_eligible_and_evidence_hash_binds_approved_version(people, lot):
    author, reviewer = people["quality2"], people["quality"]
    first = draft(author)
    with pytest.raises(ValidationError, match="changed"):
        draft(author)
    second = draft(author, 1)
    with pytest.raises(ValidationError, match="latest"):
        sign(reviewer, first)
    sign(reviewer, second)
    digest = services.preview(lot)[1]
    third = draft(author, 2)
    assert services.preview(lot)[1] == digest
    report = issue(people, lot)
    original = report.versions.get()
    assert original.snapshot["provenance"]["manufacturer"] == second.name
    pdf, data = bytes(original.pdf), bytes(original.data)
    sign(reviewer, third)
    with pytest.raises(ValidationError, match="evidence changed"):
        amend(people, report, evidence_hash=digest)
    amend(people, report)
    assert report.versions.get(number=2).snapshot["issuing_laboratory"]["version"] == 3
    original.refresh_from_db()
    assert bytes(original.data) == data and bytes(original.pdf) == pdf
    assert second.name in normalized(pdf_text(pdf))
    assert third.name not in normalized(pdf_text(pdf))


def test_received_lot_identifies_the_manufacturer_separately(people, approved_issuer, monkeypatch):
    supplier = create_supplier(
        actor=people["quality"],
        code="SYN-D",
        name="Synthetic Distributor",
        location="Synthetic City",
        reason="Synthetic supplier",
    )
    lot = build_lot(
        people,
        receipt=supplier_receipt(
            supplier,
            manufacturer="Synthetic Maker",
            manufacturer_location="Factory A",
            manufacturer_lot="BATCH-321",
        ),
    )
    original = issuer.ProductionFacts.objects.filter

    def facts(*args, **kwargs):
        if kwargs.get("correction__isnull"):
            return SimpleNamespace(first=lambda: SimpleNamespace(manufactured_on=date(2025, 6, 1)))
        return original(*args, **kwargs)

    monkeypatch.setattr(issuer.ProductionFacts.objects, "filter", facts)
    version = issue(people, lot).versions.get()
    payload = json.loads(bytes(version.data))
    assert payload["issuing_laboratory"]["name"] == approved_issuer.name
    assert payload["lot"]["manufacturer_batch"] == "BATCH-321"
    assert payload["lot"]["manufactured_on"] == "2025-06-01"
    printed = normalized(pdf_text(bytes(version.pdf)))
    for value in (
        "Issuing laboratory",
        approved_issuer.name,
        approved_issuer.address,
        approved_issuer.telephone,
        "Synthetic Maker",
        "Factory A",
        "BATCH-321",
        supplier.name,
        "2025-06-01",
    ):
        assert value in printed
    assert "SUP-LOT-SYN-001" not in printed
