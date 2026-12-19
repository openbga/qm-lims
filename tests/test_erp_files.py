"""A local exchange uses registered identities, ordinary receipts and genuine signed decisions."""

import hashlib
import io
import json
import stat
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from threading import Barrier

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import CommandError, call_command
from django.db import connections
from django.utils import timezone

from analytical import services as analytical
from catalog import services as catalog
from core.models import AuditEvent, ElectronicSignature
from core.services import save_rule
from quality import dates, erp, services
from quality.models import Lot
from quality.services import current_receipt
from reporting import issuer
from reporting import services as reporting
from stability import services as stability
from suppliers.services import create_supplier
from tests import test_lot_receipt as receipts
from tests import test_lot_record_export as records
from tests.receipts import on_site_receipt, supplier_receipt
from tests.test_integrated_journey import PIN, assign_and_sample, dispose, observed_test
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from tests.test_lot_receipt import synthetic_supplier
from tests.test_lot_rejection import cancel, reject

pytestmark = pytest.mark.django_db(transaction=True)

NUMBER = "SYN-ERP-001"
REASON = "Check the synthetic incoming document"


def incoming(data, **changes):
    rules = data["lot"].rules
    return {
        "schema": "oq.erp-lot/1",
        "origin": {
            "system": "SYN-ERP",
            "kind": "production_order",
            "document": "SYN-ORDER-001",
            "line": "01",
        },
        "source_revision": "A",
        "lot_number": NUMBER,
        "material_code": data["material"].code,
        "rule_code": rules.code,
        "rule_version": rules.version,
        "receipt": on_site_receipt(
            quantity="10.2400",
            shipment_ref="SYN-BATCH-123",
            received_on=timezone.localdate().isoformat(),
        ),
        **changes,
    }


def receive(data, tmp_path, payload, who="receiver", reason=REASON):
    source = tmp_path / "input.json"
    source.write_bytes(payload if isinstance(payload, bytes) else json.dumps(payload).encode())
    call_command(
        "import_erp_lot",
        "--operator",
        data["people"][who].username,
        "--input",
        str(source),
        "--reason",
        reason,
        stdout=io.StringIO(),
    )
    if isinstance(payload, bytes):
        payload = json.loads(payload)
    return Lot.objects.get(number=payload["lot_number"])


def test_production_order_records_an_attributed_quarantined_receipt(integrated, tmp_path):
    data = integrated
    payload = incoming(data)
    lot = receive(data, tmp_path, payload)
    receipt = current_receipt(lot)
    assert lot.state == "quarantine" and lot.revision == 1 and not lot.disposition_evidence
    assert (lot.material, lot.rules) == (data["material"].name, data["lot"].rules)
    assert lot.created_by == receipt.recorded_by == data["people"]["receiver"]
    assert receipt.shipment_ref == "SYN-BATCH-123" and receipt.source == "on_site"
    assert receipt.quantity == Decimal("10.2400") and receipt.quantity_unit == "kg"
    assert not lot.qc_assignments.exists() and not lot.samples.exists()
    event = AuditEvent.objects.get(action="erp.lot_imported", object_id=str(lot.pk))
    assert event.actor == receipt.recorded_by and event.reason == REASON
    assert event.after["origin"] == payload["origin"] and event.after["receipt_id"] == receipt.pk
    assert (
        event.after["sha256"] == hashlib.sha256((tmp_path / "input.json").read_bytes()).hexdigest()
    )
    assert AuditEvent.objects.filter(action="lot.received", object_id=str(lot.pk)).exists()
    assert AuditEvent.objects.filter(
        action="lot.receipt_recorded", object_id=str(receipt.pk)
    ).exists()
    assert not ElectronicSignature.objects.filter(
        object_type="quality.lot", object_id=str(lot.pk)
    ).exists()


def goods(data):
    supplier = synthetic_supplier({"quality": data["people"]["author"]})
    payload = incoming(data)
    payload["origin"]["kind"] = "goods_receipt"
    payload["receipt"].update(
        source="supplier",
        supplier=supplier.code,
        supplier_lot="SUP-SYN-77",
        manufacturer="Synthetic Example Factory",
        manufacturer_lot="SYN-M-72",
        shipment_ref="SYN-SHIP-09",
        condition="discrepancy",
        condition_notes="Seal missing",
    )
    return payload


def export(data, path, who="approver", reason="Synthetic ERP confirmation"):
    output = io.StringIO()
    call_command(
        "export_erp_decision",
        "--lot",
        data["lot"].number,
        "--operator",
        data["people"][who].username,
        "--reason",
        reason,
        "--output",
        str(path),
        stdout=output,
    )
    content = path.read_bytes()
    assert hashlib.sha256(content).hexdigest() in output.getvalue()
    return json.loads(content)


def prepare_reviewed_results(data):
    people = data["people"]
    test, investigation = observed_test(data, assign_and_sample(data), "100.25")
    assert investigation is None
    analytical.review_test(
        actor=people["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Independent review",
    )


def release(data):
    prepare_reviewed_results(data)
    data["lot"] = dispose(data, data["people"]["approver"])
    return data["lot"]


def test_goods_receipt_keeps_the_registered_supplier_and_the_actual_delivery(integrated, tmp_path):
    payload = goods(integrated)
    lot = receive(integrated, tmp_path, payload)
    receipt = current_receipt(lot)
    assert receipt.supplier.code == payload["receipt"]["supplier"]
    assert receipt.supplier_lot == "SUP-SYN-77" and receipt.manufacturer_lot == "SYN-M-72"
    assert receipt.shipment_ref == "SYN-SHIP-09" and receipt.has_discrepancy
    assert receipt.condition_notes == "Seal missing"
    assert lot.state == "quarantine"


def test_pre_client_decision_remains_exportable_only_for_an_unlinked_lot(
    integrated, tmp_path, monkeypatch
):
    from core import services as core_services
    from core.audit import snapshot

    def old_snapshot(obj):
        values = snapshot(obj)
        if isinstance(obj, Lot):
            values.pop("client")
        return values

    # Sign using the previous release's snapshot shape. Never rewrite a signed row.
    with monkeypatch.context() as old_release:
        old_release.setattr(core_services, "snapshot", old_snapshot)
        lot = release(integrated)
    signed = erp._decision_signature(lot)
    assert "client" not in signed.content
    assert export(integrated, tmp_path / "legacy.json")["decision"] == "released"
    lot.client_id = 100
    with pytest.raises(ValidationError, match="do not verify"):
        erp._decision_signature(lot)


def test_ordinary_release_returns_no_invented_erp_link_and_stops_on_a_later_hold(
    integrated, tmp_path
):
    lot = release(integrated)
    # A laboratory can export a signed release before it sets up certificates.
    assert reporting.preview(lot)[2] == [issuer.MISSING]
    decision = export(integrated, tmp_path / "release.json")
    assert decision["import"] is None and decision["decision"] == "released"
    stability.place_hold(
        actor=integrated["people"]["analyst"],
        lot=lot,
        kind="quality",
        reason="Synthetic quality hold",
    )
    with pytest.raises(CommandError, match="held"):
        export(integrated, tmp_path / "held.json")
    assert not (tmp_path / "held.json").exists()


def test_a_verified_release_exports_the_same_line_and_signed_snapshot_only(integrated, tmp_path):
    data = integrated
    payload = incoming(data)
    data["lot"] = receive(data, tmp_path, payload)
    lot = release(data)
    signed = ElectronicSignature.objects.get(object_type="quality.lot", object_id=str(lot.pk))
    total = ElectronicSignature.objects.count()
    target = tmp_path / "signed.json"
    decision = export(data, target)
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert decision["schema"] == "oq.erp-decision/1"
    assert decision["lot_number"] == lot.number
    assert decision["decision"] == "released" and decision["lot_revision"] == signed.revision
    assert decision["signature"] == {
        "id": signed.pk,
        "meaning": "approved",
        "signer_id": signed.signer_id,
        "signed_at": signed.signed_at.isoformat(),
        "content_hash": signed.content_hash,
        "audit_event": str(signed.audit_event_id),
    }
    assert decision["import"]["origin"] == payload["origin"]
    assert decision["import"]["source_revision"] == payload["source_revision"]
    assert decision["import"]["receipt_id"] == decision["receipt_id"] == current_receipt(lot).pk
    assert decision["shipment_ref"] == "SYN-BATCH-123"
    assert "authentication_context" not in target.read_text() and REASON not in target.read_text()
    prepared = AuditEvent.objects.get(action="erp.decision_prepared", object_id=str(lot.pk))
    assert prepared.actor == data["people"]["approver"]
    assert prepared.after["sha256"] == hashlib.sha256(target.read_bytes()).hexdigest()
    assert prepared.after["signature"] == signed.pk
    assert ElectronicSignature.objects.count() == total
    assert export(data, tmp_path / "repeat.json") == decision


def test_a_corrected_receipt_keeps_the_import_link_through_signed_rejection(integrated, tmp_path):
    data = integrated
    data["lot"] = receive(data, tmp_path, incoming(data), who="analyst")
    first = current_receipt(data["lot"])
    correction = services.correct_receipt(
        actor=data["people"]["receiver"],
        receipt=first,
        reason="Correct batch document",
        **on_site_receipt(shipment_ref="SYN-CORRECT-123"),
    )
    with pytest.raises((PermissionDenied, ValidationError), match="your own"):
        reject(data, who="analyst", grounds="receipt")
    data["lot"] = reject(data, grounds="receipt")
    decision = export(data, tmp_path / "rejected.json")
    assert decision["decision"] == decision["signature"]["meaning"] == "rejected"
    assert decision["shipment_ref"] == correction.shipment_ref
    assert decision["receipt_id"] == correction.pk
    assert decision["import"]["receipt_id"] == first.pk
    assert decision["import"]["origin"]["document"] == "SYN-ORDER-001"
    assert first.shipment_ref == "SYN-BATCH-123"


def test_duplicate_and_changed_document_lines_cannot_replace_a_lot(integrated, tmp_path):
    payload = incoming(integrated)
    first = receive(integrated, tmp_path, payload)
    with pytest.raises(CommandError, match="already been imported"):
        receive(integrated, tmp_path, payload)
    conflict = incoming(integrated, lot_number="SYN-ERP-CHANGED", source_revision="B")
    with pytest.raises(CommandError, match="conflicts"):
        receive(integrated, tmp_path, conflict, who="analyst")
    another = incoming(integrated)
    another["origin"]["line"] = "02"
    with pytest.raises(CommandError, match="already exists"):
        receive(integrated, tmp_path, another)
    first.refresh_from_db()
    assert first.revision == 1 and first.receipts.count() == 1
    assert not Lot.objects.filter(number="SYN-ERP-CHANGED").exists()
    another["lot_number"] = "SYN-ERP-SECOND"
    assert receive(integrated, tmp_path, another).pk != first.pk


def test_concurrent_operators_accept_one_external_line_only(integrated):
    start = Barrier(2)

    def work(who):
        try:
            payload = incoming(integrated, lot_number=f"SYN-ERP-{who}")
            start.wait(timeout=10)
            erp.import_lot(
                actor=integrated["people"][who], content=json.dumps(payload).encode(), reason=REASON
            )
            return "created"
        except ValidationError as exc:
            assert "conflicts" in str(exc)
            return "conflict"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(work, ["receiver", "analyst"])) == ["conflict", "created"]
    assert Lot.objects.filter(number__startswith="SYN-ERP-").count() == 1
    assert AuditEvent.objects.filter(action=erp.IMPORTED).count() == 1


def test_no_defaulting_or_coercion_of_malformed_or_untrusted_input(integrated, tmp_path):
    data = integrated
    sample = incoming(data)
    base = json.dumps(sample).encode()
    bad = [
        b"not json",
        b"\xff",
        b"[]",
        b" " * (erp.MAX_BYTES + 1),
        b"[" * 2000,
        base.replace(b'"line": "01"', b'"line": "01", "line": "02"'),
        incoming(data, schema="oq.erp-lot/2"),
        incoming(data, state="released"),
        incoming(data, operator="synthetic_approver"),
        incoming(data, rule_version=True),
        incoming(data, rule_version=1.0),
        incoming(data, rule_version=999),
        incoming(data, rule_code="unknown"),
        incoming(data, material_code="unknown"),
        incoming(data, lot_number=" padded"),
        incoming(data, lot_number="SYN\x00LOT"),
        incoming(data, origin={**sample["origin"], "kind": "other"}),
        incoming(data, origin={**sample["origin"], "document": ""}),
        incoming(data, source_revision=""),
        incoming(data, receipt={}),
    ]
    for changes in [
        {"quantity": 1.25},
        {"quantity": "1e1"},
        {"quantity": "1.00001"},
        {"quantity": "0"},
        {"quantity_unit": "unknown"},
        {"containers": True},
        {"containers": 0},
        {"shipment_ref": ""},
        {"condition": "discrepancy"},
        {"approval": "approved"},
        {"received_on": "20260101"},
        {"received_on": (timezone.localdate() + timedelta(days=1)).isoformat()},
        {"supplier": "unknown"},
        {"source": "supplier"},
        {"manufacturer": "Outside"},
    ]:
        bad.append(incoming(data, receipt={**sample["receipt"], **changes}))
    outside = goods(data)
    bad.append({**outside, "receipt": {**outside["receipt"], "supplier": "missing"}})
    for payload in bad:
        with pytest.raises(CommandError):
            receive(data, tmp_path, payload)
    assert not Lot.objects.filter(number=NUMBER).exists()
    assert not AuditEvent.objects.filter(action=erp.IMPORTED).exists()


def test_only_an_effective_base_rule_and_unambiguous_material_can_be_used(integrated, tmp_path):
    data = integrated
    draft = save_rule(
        actor=data["people"]["author"],
        code="synthetic-erp-draft",
        segment="chemical",
        policy=data["lot"].rules.policy,
        effective_from=timezone.now() - timedelta(days=1),
        effective_until=timezone.now() + timedelta(days=2),
        reason="Synthetic rule",
    )
    with pytest.raises(CommandError, match="rules"):
        receive(data, tmp_path, incoming(data, rule_code=draft.code))
    catalog.create_material(
        actor=data["people"]["author"],
        code="synthetic-erp-other",
        name=data["material"].name,
        kind="raw_material",
        reason="Separate material with the same label",
    )
    with pytest.raises(CommandError, match="more than one"):
        receive(data, tmp_path, incoming(data))
    assert not Lot.objects.filter(number=NUMBER).exists()


def test_the_operator_is_checked_again_and_never_taken_from_the_file(integrated, tmp_path):
    data = integrated
    payload = incoming(data)
    receiver = data["people"]["receiver"]
    with pytest.raises(CommandError, match="role"):
        receive(data, tmp_path, payload, who="approver")
    with pytest.raises(CommandError, match="reason"):
        receive(data, tmp_path, payload, reason="  ")
    with pytest.raises(CommandError, match="role"):
        export(data, tmp_path / "forbidden.json", who="receiver")
    stale = type(receiver).objects.get(pk=receiver.pk)
    receiver.is_active = False
    receiver.save(update_fields=["is_active"])
    with pytest.raises(PermissionDenied, match="Active"):
        erp.import_lot(actor=stale, content=json.dumps(payload).encode(), reason=REASON)
    assert not Lot.objects.filter(number=NUMBER).exists()


def test_receipt_and_source_event_roll_back_together(integrated, tmp_path, monkeypatch):
    before = AuditEvent.objects.count()

    def refuse(**kwargs):
        raise ValidationError("Synthetic audit error")

    monkeypatch.setattr(erp, "record_event", refuse)
    with pytest.raises(CommandError, match="Synthetic audit error"):
        receive(integrated, tmp_path, incoming(integrated))
    assert not Lot.objects.filter(number=NUMBER).exists()
    assert AuditEvent.objects.count() == before


def test_quarantine_and_a_signed_cancellation_are_not_qc_decisions(integrated, tmp_path):
    path = tmp_path / "no-decision.json"
    with pytest.raises(CommandError, match="release or rejection"):
        export(integrated, path)
    integrated["lot"] = cancel(integrated)
    with pytest.raises(CommandError, match="release or rejection"):
        export(integrated, path)
    assert not path.exists()
    assert not AuditEvent.objects.filter(action=erp.PREPARED).exists()


def test_a_development_only_signature_has_no_native_assignment(
    django_user_model, settings, tmp_path
):
    people = receipts.staff(django_user_model)
    lot = receipts.receive(people, receipts.approved_rules(people), on_site_receipt())
    lot = receipts.release(people, lot, settings)
    assert lot.state == "released" and not lot.disposition_evidence
    with pytest.raises(CommandError, match="verified requirement assignment"):
        export({"lot": lot, "people": people}, tmp_path / "unsigned.json", who="quality")
    assert not list(tmp_path.iterdir())


def test_a_failed_verification_never_publishes_a_file(integrated, tmp_path, monkeypatch):
    data = integrated
    data["lot"] = reject(data, grounds="receipt")
    path = tmp_path / "no-decision.json"
    monkeypatch.setattr(erp.evidence, "canonical_hash", lambda content: "0" * 64)
    with pytest.raises(CommandError, match="signature and audit"):
        export(data, path)
    assert not path.exists()
    assert not AuditEvent.objects.filter(action=erp.PREPARED).exists()


def test_regular_files_only_no_clobber_or_publication_before_audit(
    integrated, tmp_path, monkeypatch
):
    data = integrated
    source = tmp_path / "original.json"
    source.write_text(json.dumps(incoming(data)))
    link = tmp_path / "link.json"
    link.symlink_to(source)
    for path in [link, tmp_path]:
        with pytest.raises(ValidationError, match="regular file"):
            erp.read_file(path)
    data["lot"] = reject(data, grounds="receipt")
    original = source.read_bytes()
    for path in [link, source, tmp_path]:
        with pytest.raises(CommandError, match="new file"):
            export(data, path)
    assert source.read_bytes() == original

    def refuse(**kwargs):
        raise ValidationError("Synthetic audit error")

    monkeypatch.setattr(erp, "record_event", refuse)
    with pytest.raises(CommandError, match="audit error"):
        export(data, tmp_path / "failed.json")
    assert set(tmp_path.iterdir()) == {source, link}
    assert not AuditEvent.objects.filter(action=erp.PREPARED).exists()


@pytest.mark.parametrize("change", ["source", "supplier"])
def test_a_changed_receipt_source_requires_reconciliation(integrated, tmp_path, change):
    data = integrated
    data["lot"] = receive(data, tmp_path, goods(data))
    corrected = on_site_receipt()
    if change == "supplier":
        other = create_supplier(
            actor=data["people"]["author"],
            code="synthetic-other",
            name="Synthetic Other Supplier",
            location="Exampleland",
            reason="Register synthetic supplier",
        )
        corrected = supplier_receipt(other)
    services.correct_receipt(
        actor=data["people"]["receiver"],
        receipt=current_receipt(data["lot"]),
        reason="Correct the source of this synthetic receipt",
        **corrected,
    )
    data["lot"] = reject(data, grounds="receipt")
    with pytest.raises(CommandError, match="source record"):
        export(data, tmp_path / "mismatched.json")
    assert not (tmp_path / "mismatched.json").exists()
    assert not AuditEvent.objects.filter(action=erp.PREPARED).exists()


@pytest.mark.parametrize("decision", ["released", "rejected"])
def test_the_signed_assignment_cannot_substitute_a_different_imported_material(
    integrated, tmp_path, decision
):
    data = integrated
    other = catalog.create_material(
        actor=data["people"]["author"],
        code="synthetic-erp-other",
        name="Other synthetic powder",
        kind="raw_material",
        reason="Synthetic material in the incoming document",
    )
    data["lot"] = receive(data, tmp_path, incoming(data, material_code=other.code))
    # Assign the requirements for the original material explicitly, as staff can on the page.
    if decision == "released":
        release(data)
    else:
        assign_and_sample(data)
        data["lot"] = reject(data)
    assert data["lot"].state == decision
    with pytest.raises(CommandError, match="different materials"):
        export(data, tmp_path / "mismatched.json")
    assert not (tmp_path / "mismatched.json").exists()
    assert not AuditEvent.objects.filter(action=erp.PREPARED).exists()


def test_a_publication_race_leaves_only_an_audited_preparation(integrated, tmp_path, monkeypatch):
    data = integrated
    data["lot"] = reject(data, grounds="receipt")
    path = tmp_path / "contested.json"
    publish = erp.os.link

    def competing_writer(source, target):
        target.write_bytes(b"Synthetic earlier file")
        publish(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(erp.os, "link", competing_writer)
        with pytest.raises(CommandError, match="Could not publish"):
            export(data, path)
    assert path.read_bytes() == b"Synthetic earlier file"
    assert list(tmp_path.iterdir()) == [path]
    first = AuditEvent.objects.get(action=erp.PREPARED)
    retry = tmp_path / "retry.json"
    assert export(data, retry)["signature"]["id"] == first.after["signature"]
    assert hashlib.sha256(retry.read_bytes()).hexdigest() == first.after["sha256"]
    assert AuditEvent.objects.filter(action=erp.PREPARED).count() == 2


def test_the_documented_receipt_and_decision_are_traceable_in_the_lot_record(integrated, tmp_path):
    data = integrated
    guide = Path(__file__).parents[1] / "docs" / "erp-files.md"
    example = guide.read_text(encoding="utf-8").split("```json\n")[1].split("\n```")[0]
    payload = json.loads(example)
    data["lot"] = receive(data, tmp_path, example.encode())
    assign_and_sample(data)
    data["lot"] = reject(data, grounds="receipt")
    decision = export(data, tmp_path / "decision.json")
    package = records.export(data, actor=data["people"]["approver"])
    _, _, files = records.unpack(package)
    record = json.loads(files["record.json"])
    events = {event["fields"]["action"]: event["fields"] for event in record["audit_trail"]}
    assert (
        decision["import"]["origin"] == events[erp.IMPORTED]["after"]["origin"] == payload["origin"]
    )
    assert decision["import"]["sha256"] == events[erp.IMPORTED]["after"]["sha256"]
    assert decision["import"]["sha256"] == hashlib.sha256(example.encode()).hexdigest()
    assert decision["signature"]["id"] == events[erp.PREPARED]["after"]["signature"]
    assert (
        events[erp.PREPARED]["after"]["sha256"]
        == hashlib.sha256((tmp_path / "decision.json").read_bytes()).hexdigest()
    )


def test_a_release_file_cannot_be_prepared_again_when_retest_is_due(
    integrated, tmp_path, monkeypatch
):
    data = integrated
    retest = timezone.localdate() + timedelta(days=7)
    dates.record_dates(
        actor=data["people"]["receiver"],
        lot=data["lot"],
        expected=None,
        expiry_on=None,
        retest_on=retest,
        basis="Synthetic retest date",
        reason="Record the dates",
    )
    release(data)
    first = export(data, tmp_path / "first.json")
    assert first["decision"] == "released"
    monkeypatch.setattr(timezone, "localdate", lambda: retest)
    with pytest.raises(CommandError, match="dates"):
        export(data, tmp_path / "overdue.json")
    assert not (tmp_path / "overdue.json").exists()
    assert AuditEvent.objects.filter(action=erp.PREPARED).count() == 1
