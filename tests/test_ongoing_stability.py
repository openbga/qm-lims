"""Manufacture evidence can follow release and issue, without changing the signed lot."""

import json

import pytest
from django.urls import reverse
from django.utils import timezone

from core.models import ElectronicSignature
from quality.models import Lot
from stability import enrolment, services
from stability.tests.helpers import draft_protocol
from tests.test_integrated_journey import PIN
from tests.test_integrated_journey import integrated as integrated
from tests.test_lot_record_export import export, section, unpack
from tests.test_lot_record_export import released as released

pytestmark = pytest.mark.django_db(transaction=True)


def test_released_lot_keeps_its_decision_and_certificate_with_later_production_history(
    released, client
):
    lot, people = released["lot"], released["people"]
    draft = draft_protocol(
        people,
        material=released["material"],
        annual_batches=[{"type": "Bottle", "batches": 1}, {"type": "Blister", "batches": 1}],
    )
    protocol = services.approve_protocol(
        actor=people["approver"],
        protocol=draft,
        pin=PIN,
        expected_revision=draft.revision,
        reason="Approved annual packaging counts",
    )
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
