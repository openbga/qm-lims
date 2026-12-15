"""Manufacture evidence can follow release and issue, without changing the signed lot."""

import json
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.utils import timezone

from core.models import ElectronicSignature
from quality.models import Lot
from reporting import services as reporting
from reporting.tests.test_services import normalized, pdf_text
from stability import enrolment, services
from stability.tests.helpers import draft_protocol
from tests.test_integrated_journey import PIN
from tests.test_integrated_journey import integrated as integrated
from tests.test_lot_record_export import export, section, unpack
from tests.test_lot_record_export import released as released

pytestmark = pytest.mark.django_db(transaction=True)


def approved_protocol(released):
    people = released["people"]
    draft = draft_protocol(
        people,
        material=released["material"],
        annual_batches=[{"type": "Bottle", "batches": 1}, {"type": "Blister", "batches": 1}],
    )
    return services.approve_protocol(
        actor=people["approver"],
        protocol=draft,
        pin=PIN,
        expected_revision=draft.revision,
        reason="Approved annual packaging counts",
    )


def test_released_lot_keeps_its_decision_and_certificate_with_later_production_history(
    released, client
):
    lot, people = released["lot"], released["people"]
    protocol = approved_protocol(released)
    before = Lot.objects.values().get(pk=lot.pk)
    assert before["state"] == "released"
    signed = list(ElectronicSignature.objects.order_by("pk").values())
    issued = released["report"].versions.get(number=1)
    original = bytes(issued.pdf)
    common = dict(
        actor=people["approver"],
        protocol=protocol,
        lot=lot,
        expected_revision=lot.revision,
        year=timezone.localdate().year,
    )
    first = enrolment.record_production(
        **common,
        packaging=["Blister"],
        expected_id=None,
        basis="SYN-ARCHIVE-1",
        reason="Checked batch register",
    )
    latest = enrolment.record_production(
        **common,
        packaging=["Bottle"],
        expected_id=first.pk,
        basis="SYN-ARCHIVE-2",
        reason="Correction to register",
    )
    assert Lot.objects.values().get(pk=lot.pk) == before
    assert list(ElectronicSignature.objects.order_by("pk").values()) == signed
    issued.refresh_from_db()
    assert bytes(issued.pdf) == original
    client.force_login(people["auditor"])
    html = client.get(reverse("quality:lot_detail", args=[lot.pk])).content.decode()
    assert "SYN-ARCHIVE-1" in html and "SYN-ARCHIVE-2" in html
    assert "Correction to register" in html and "Checked batch register" in html
    assert "Correct production facts" not in html
    _, _, members = unpack(export(released))
    record = json.loads(members["record.json"])
    evidence = section(record, "production")["records"]
    assert {row["id"] for row in evidence} == {first.pk, latest.pk}
    assert {row["fields"]["basis"] for row in evidence} == {first.basis, latest.basis}
    assert b"SYN-OTHER-001" not in members["record.json"]
    assert {
        row["fields"]["reason"]
        for row in record["audit_trail"]
        if row["fields"]["object_type"] == "stability.productionfacts"
    } == {
        first.reason,
        latest.reason,
    }


def test_only_an_independent_amendment_adds_the_recorded_date_to_the_certificate(released):
    lot, people, report = released["lot"], released["people"], released["report"]
    original = report.versions.get(number=1)
    original_files = bytes(original.pdf), bytes(original.data)
    manufactured = timezone.localdate() - timedelta(days=7)
    common = dict(
        actor=people["approver"],
        protocol=approved_protocol(released),
        lot=lot,
        expected_revision=lot.revision,
        packaging=["Bottle"],
        basis="Synthetic batch register",
    )
    year = enrolment.record_production(
        **common, year=manufactured.year, expected_id=None, reason="Only the year is known"
    )
    evidence, digest, problems = reporting.preview(lot)
    assert not problems
    assert "manufactured_on" not in evidence["provenance"]
    enrolment.record_production(
        **common,
        manufactured_on=manufactured,
        expected_id=year.pk,
        reason="Confirmed the exact day",
    )
    kwargs = dict(pin=PIN, report=report, expected_version=1, reason="Add the confirmed date")
    with pytest.raises(ValidationError, match="evidence changed"):
        reporting.amend_report(actor=people["author"], evidence_hash=digest, **kwargs)
    _, digest, problems = reporting.preview(lot)
    assert not problems
    with pytest.raises(PermissionDenied, match="records you authored"):
        reporting.amend_report(actor=people["approver"], evidence_hash=digest, **kwargs)
    reporting.amend_report(actor=people["author"], evidence_hash=digest, **kwargs)
    amended = report.versions.get(number=2)
    original.refresh_from_db()
    assert (bytes(original.pdf), bytes(original.data)) == original_files
    assert json.loads(bytes(amended.data))["lot"]["manufactured_on"] == manufactured.isoformat()
    printed = normalized(pdf_text(bytes(amended.pdf)))
    assert "DATE OF MANUFACTURE" in printed and manufactured.isoformat() in printed
