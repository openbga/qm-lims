"""Live Lab Ops observations stay outside conclusions and both record exports."""

import json

import pytest
from django.utils import timezone

from analytical import services as analytical
from analytical.tests.test_lab_ops_handoff import OTHER, RECEIPT
from analytical.tests.test_lab_ops_handoff import lab as lab
from core.models import ElectronicSignature
from impact import services as impact
from nonconformances import followup, handoff
from nonconformances.models import Nonconformance
from reporting import lot_record
from tests.test_lot_record_export import unpack as unpack_lot
from trending import review
from trending.tests.conftest import PIN, reviewed_lot
from trending.tests.test_product_review import period, read, unpack

pytestmark = pytest.mark.django_db(transaction=True)


def test_status_and_its_audit_never_become_evidence(trend, lab):
    people = trend["people"]
    failing = reviewed_lot(trend, "50.0")
    investigation = failing.triggered_investigation
    analytical.add_entry(
        actor=people["analyst"],
        investigation=investigation,
        kind="assessment",
        text="Synthetic investigation",
    )
    investigation.refresh_from_db()
    handoff.request_from_record(
        actor=people["reviewer"],
        subject=investigation,
        expected_revision=investigation.revision,
        severity="major",
        step=Nonconformance.Step.CONCLUSION,
    )
    assert handoff.deliver_waiting() == 1

    today = timezone.localdate()
    assessment = impact.start(
        actor=people["author"],
        cause="other",
        title="Synthetic diluent check",
        description="Synthetic impact assessment.",
        found_on=today,
        period_from=today,
        period_until=today,
        lab_ops_severity="minor",
    )
    item = impact.add_record(
        actor=people["author"],
        assessment=assessment,
        expected_revision=assessment.revision,
        kind="lot",
        identifier=failing.lot.number,
        reason="Synthetic diluent used for lot",
    )
    impact.decide(
        actor=people["author"],
        item=item,
        expected_revision=item.revision,
        decision="affected",
        rationale="Synthetic check found a problem",
        follow_up="Synthetic corrective work",
    )
    lab.receipt = OTHER
    assert handoff.deliver_waiting() == 1
    lab.answer("corrective_action")
    lab.answer("corrective_action", OTHER)
    assert followup.refresh() == (2, 0)
    investigation.refresh_from_db()
    assessment.refresh_from_db()
    analytical.conclude(
        actor=people["approver"],
        pin=PIN,
        investigation=investigation,
        expected_revision=investigation.revision,
        outcome="confirmed",
        assignable_cause="",
        reason="Synthetic independent conclusion",
    )
    impact.conclude(
        actor=people["approver"],
        pin=PIN,
        assessment=assessment,
        expected_revision=assessment.revision,
        reason="Synthetic independent conclusion",
    )
    assert followup.open_records(people["approver"]).count() == 2
    signatures = list(
        ElectronicSignature.objects.filter(
            object_type__in=["analytical.investigation", "impact.assessment"]
        ).values_list("content", flat=True)
    )
    assert len(signatures) == 2
    assert all(receipt["number"] in str(signatures) for receipt in (RECEIPT, OTHER))
    data = read(trend)
    assert len(data.table("investigations").rows) == len(data.table("impact").rows) == 1
    before = {key: data.table(key).csv() for key in ("investigations", "impact")}
    lab.answer("verification")
    lab.answer("verification", OTHER)
    assert followup.refresh() == (2, 0)
    _, _, lot_files = unpack_lot(
        lot_record.export_lot_record(
            actor=people["auditor"], lot_pk=failing.lot.pk, purpose="Synthetic lot review"
        )
    )
    start, end = period()
    review_files, _ = unpack(
        review.export_review(
            actor=people["auditor"],
            material_pk=trend["material"].pk,
            start=start,
            end=end,
            purpose="Synthetic product review",
        )
    )
    for key, csv in before.items():
        assert review_files[data.table(key).filename].decode() == csv
    assert "record.json" in lot_files
    for payload in (
        json.dumps(signatures).encode(),
        *lot_files.values(),
        *review_files.values(),
    ):
        assert b"lab_ops_status" not in payload and b"labopsstatus" not in payload
        assert b"corrective_action" not in payload and b"Corrective action" not in payload
        assert b'"verification"' not in payload and b'"Verification"' not in payload
        assert b"CAPA-SYN-1" not in payload
