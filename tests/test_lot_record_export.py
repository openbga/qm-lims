"""Export of a lot's complete record: contents, consistency, integrity checks and boundaries."""

import hashlib
import io
import json
import os
import pathlib
import threading
import zipfile
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, connections, transaction
from django.urls import reverse
from django.utils import timezone

from analytical import rawdata
from analytical import services as analytical
from core.audit import record_event
from core.models import AuditEvent, ElectronicSignature, PINCredential
from core.services import approve_rule, review_audit, save_rule, set_pin
from quality import services as quality
from quality.models import Lot
from reporting import lot_record
from reporting import services as reporting
from reporting.render import RenderError
from sampling.models import LotAssignment
from tests.receipts import on_site_receipt
from tests.test_integrated_journey import (  # noqa: F401 - the fixture is used by name
    PASSWORD,
    PIN,
    assign_and_sample,
    dispose,
    integrated,
)
from tests.test_stability_testing import assayed, pull_of, shelf_life_of, study_of

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("approved_issuer")]
RAW = b"synthetic balance printout\r\nweight 1.00012 g\r\n"
PURPOSE = "Synthetic inspection request INS-SYN-001"


def person(django_user_model, name, *roles):
    user = django_user_model.objects.create_user(
        username=f"synthetic_{name}", password=PASSWORD, first_name="Synthetic", last_name=name
    )
    user.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
    set_pin(actor=user, pin=PIN, password=PASSWORD)
    return user


@pytest.fixture
def released(integrated, django_user_model, approved_issuer):  # noqa: F811
    """The integrated journey to an issued certificate, with a raw-data file and a review of
    part of the lot's audit trail. A second lot exists that must never appear in the export."""
    data, people = integrated, integrated["people"]
    people["auditor"] = person(django_user_model, "auditor", "auditor")
    people["admin"] = person(django_user_model, "admin", "admin")
    sample = assign_and_sample(data)
    tests, holds = analytical.assign_tests(
        actor=people["analyst"], sample=sample, reason="Assign frozen required tests"
    )
    assert holds == [] and len(tests) == 1
    test = tests[0]
    analytical.record_observation(
        actor=people["analyst"],
        test=test,
        value=Decimal("100.250"),
        raw_reference="RAW-SYN-001 rev 1",
        reason="Synthetic original observation",
    )
    test.refresh_from_db()
    raw = rawdata.attach_raw_file(
        actor=people["analyst"],
        test=test,
        upload=SimpleUploadedFile("../balance\\printout 1.txt", RAW, content_type="text/plain"),
        description="Synthetic balance printout",
    )
    test.refresh_from_db()
    test, _ = analytical.submit_test(
        actor=people["analyst"],
        test=test,
        expected_revision=test.revision,
        reason="Submit synthetic observation",
    )
    test = analytical.review_test(
        actor=people["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Independent original-data review",
    )
    lot = dispose(data, people["approver"])
    _, evidence_hash, blockers = reporting.preview(lot)
    assert blockers == []
    report = reporting.issue_report(
        actor=people["approver"],
        pin=PIN,
        lot=lot,
        recipient="Synthetic quality recipient",
        evidence_hash=evidence_hash,
        reason="Independent synthetic certificate issue",
    )
    reviewed = list(
        AuditEvent.objects.filter(object_type="quality.lot", object_id=str(lot.pk)).exclude(
            actor=people["auditor"]
        )
    )
    review = review_audit(
        actor=people["auditor"],
        event_ids=[e.pk for e in reviewed],
        conclusion="Synthetic review of the lot's events",
    )
    other = quality.receive_lot(
        actor=people["receiver"],
        number="SYN-OTHER-001",
        material=data["material"].name,
        rules=data["lot"].rules,
        reason="Another synthetic lot",
        receipt=on_site_receipt(),
    )
    return {
        **data,
        "lot": lot,
        "test": test,
        "raw": raw,
        "report": report,
        "review": review,
        "other": other,
    }


def unpack(package):
    data = package.file.read()
    package.file.close()
    archive = zipfile.ZipFile(io.BytesIO(data))
    names = archive.namelist()
    folder = names[0].split("/", 1)[0]
    assert all(name.startswith(folder + "/") for name in names)
    members = {name.split("/", 1)[1]: archive.read(name) for name in names}
    return data, folder, members


def export(data, actor=None, purpose=PURPOSE):
    actor = actor or data["people"]["auditor"]
    return lot_record.export_lot_record(actor=actor, lot_pk=data["lot"].pk, purpose=purpose)


def section(record, key):
    return next((s for s in record["sections"] if s["key"] == key), None)


def test_package_holds_the_complete_record_with_files_signatures_and_audit_trail(released):
    lot, people = released["lot"], released["people"]
    before = (
        Lot.objects.filter(pk=lot.pk).values().get(),
        ElectronicSignature.objects.count(),
        AuditEvent.objects.count(),
    )
    package = export(released)
    data, folder, members = unpack(package)

    assert folder.startswith("SYN-INTEGRATED-001-record-") and folder.endswith("Z")
    assert package.filename == folder + ".zip"
    assert {"record.pdf", "record.json", "manifest.json", "SHA256SUMS"} <= set(members)
    assert members["record.pdf"].startswith(b"%PDF-")
    # Every file in the folder is listed with its SHA-256, in the format sha256sum checks.
    listed = dict(
        reversed(line.split("  ", 1)) for line in members["SHA256SUMS"].decode().splitlines()
    )
    assert set(listed) == set(members) - {"SHA256SUMS"}
    for name, digest in listed.items():
        assert hashlib.sha256(members[name]).hexdigest() == digest

    # Stored files are copied byte for byte, under names that stay inside the folder.
    raw, version = released["raw"], released["report"].versions.get(number=1)
    raw_path = f"files/raw-data/test-{released['test'].pk}/{raw.pk}-printout 1.txt"
    assert members[raw_path] == RAW
    certificate = members[f"files/certificates/{released['report'].number}-v1.pdf"]
    assert certificate == bytes(version.pdf)

    record = json.loads(members["record.json"])
    assert record["schema"] == "oq.lot-record/1"
    assert record["export"]["purpose"] == PURPOSE
    assert record["export"]["exported_by"]["username"] == "synthetic_auditor"
    assert record["export"]["lot"] == {
        "id": lot.pk,
        "number": "SYN-INTEGRATED-001",
        "material": lot.material,
        "state": "released",
        "revision": before[0]["revision"],
    }
    for key in (
        "lot",
        "receipts",
        "assignments",
        "samples",
        "sampling_records",
        "tests",
        "observations",
        "raw_files",
        "reports",
        "report_versions",
    ):
        assert section(record, key)["records"], key
    for label in (
        "core.ruleset",
        "catalog.material",
        "catalog.specificationrevision",
        "sampling.samplingplanrevision",
    ):
        assert section(record, label.replace(".", "_"))["part"] == "referenced", label
    # Exact values, as recorded, and stored files named by their place in the package.
    observation = section(record, "observations")["records"][0]["fields"]
    assert (observation["value"], observation["value_text"]) == ("100.25000000", "100.250")
    assert section(record, "raw_files")["records"][0]["fields"]["content"]["path"] == raw_path
    assert record["types"]["analytical.observation"]["fields"]
    # Nothing of the other lot.
    lot_ids = [r["id"] for r in section(record, "lot")["records"]]
    assert lot_ids == [lot.pk]
    text = members["record.json"].decode()
    assert "SYN-OTHER-001" not in text
    lots = {
        e["fields"]["object_id"]
        for e in record["audit_trail"]
        if e["fields"]["object_type"] == "quality.lot"
    }
    assert lots == {str(lot.pk)}

    # Signatures: disposition, review and issue on the lot's records, and the approvals of the
    # configuration they name.
    signed = {(s["fields"]["object_type"], s["fields"]["meaning"]) for s in record["signatures"]}
    assert ("quality.lot", "approved") in signed
    assert ("analytical.analyticaltest", "reviewed") in signed
    assert ("reporting.report", "issued") in signed
    assert any(t == "catalog.specificationrevision" for t, _ in signed)
    # The audit trail holds every event on the lot's records, and the review that covered some.
    expected = set(
        AuditEvent.objects.filter(object_type="quality.lot", object_id=str(lot.pk))
        .exclude(action=lot_record.EXPORT_ACTION)
        .values_list("pk", flat=True)
    ) | set(
        AuditEvent.objects.filter(
            object_type="analytical.analyticaltest", object_id=str(released["test"].pk)
        ).values_list("pk", flat=True)
    )
    exported = {e["id"] for e in record["audit_trail"]}
    assert {str(pk) for pk in expected} <= exported
    review = record["audit_reviews"][0]
    assert review["fields"]["conclusion"] == "Synthetic review of the lot's events"
    assert review["events_in_this_record"]
    # Every stored checksum and hash was recomputed and matched.
    kinds = {c["check"] for c in record["checks"]}
    assert {
        "signature content",
        "raw-data file",
        "certificate file",
        "certificate content",
        "requirement assignment",
        "approved content",
    } <= kinds
    assert all(c["outcome"] == "intact" for c in record["checks"])
    # People are named by username and name only; no credential ever leaves.
    assert all(set(p) == {"id", "username", "name"} for p in record["people"])
    for user in people.values():
        user.refresh_from_db()
        assert user.password not in text
        assert PINCredential.objects.get(user=user).encoded not in text
    assert PIN not in text and PASSWORD not in text

    manifest = json.loads(members["manifest.json"])
    assert manifest["export"]["id"] == package.export_id
    assert manifest["summary"]["checks_differ"] == 0

    # Exporting changed nothing but adding its own audit event, which names the package.
    assert Lot.objects.filter(pk=lot.pk).values().get() == before[0]
    assert ElectronicSignature.objects.count() == before[1]
    assert AuditEvent.objects.count() == before[2] + 1
    event = AuditEvent.objects.get(action=lot_record.EXPORT_ACTION)
    assert (event.object_type, event.object_id) == ("quality.lot", str(lot.pk))
    assert event.actor == people["auditor"] and event.reason == PURPOSE
    assert event.after["package_sha256"] == hashlib.sha256(data).hexdigest()
    assert event.after["package_size"] == len(data)
    assert event.after["export_id"] == package.export_id
    assert event.after["record_json_sha256"] == listed["record.json"]
    assert event.after["lot_revision"] == before[0]["revision"]


def test_a_later_export_lists_the_earlier_one(released):
    unpack(export(released))
    _, _, members = unpack(export(released, actor=released["people"]["admin"]))
    record = json.loads(members["record.json"])
    exports = [e for e in record["audit_trail"] if e["fields"]["action"] == "lot.record_exported"]
    assert len(exports) == 1 and exports[0]["fields"]["reason"] == PURPOSE


def test_record_is_read_in_one_read_only_snapshot(released, monkeypatch):
    """A change committed while the export reads is not in the package."""
    lot, people = released["lot"], released["people"]
    seen = {}
    original = lot_record._checks

    def write_meanwhile():
        try:
            with transaction.atomic():
                record_event(
                    actor=people["receiver"],
                    action="synthetic.meanwhile",
                    obj=Lot.objects.get(pk=lot.pk),
                    reason="Written while the export reads",
                )
        finally:
            connections.close_all()

    def checks_after_a_write(*args, **kwargs):
        with connection.cursor() as cursor:
            cursor.execute("SHOW transaction_isolation")
            seen["isolation"] = cursor.fetchone()[0]
            cursor.execute("SHOW transaction_read_only")
            seen["read_only"] = cursor.fetchone()[0]
        writer = threading.Thread(target=write_meanwhile)
        writer.start()
        writer.join()
        return original(*args, **kwargs)

    monkeypatch.setattr(lot_record, "_checks", checks_after_a_write)
    _, _, members = unpack(export(released))
    assert seen == {"isolation": "repeatable read", "read_only": "on"}
    assert AuditEvent.objects.filter(action="synthetic.meanwhile").exists()
    record = json.loads(members["record.json"])
    assert all(e["fields"]["action"] != "synthetic.meanwhile" for e in record["audit_trail"])


def alter_raw_file(raw):
    """Change a stored raw-data file behind the application, as damage or tampering would."""
    with connection.cursor() as cursor:
        cursor.execute("ALTER TABLE analytical_rawdatafile DISABLE TRIGGER analytical_append_only")
        try:
            cursor.execute(
                "UPDATE analytical_rawdatafile SET content = %s WHERE id = %s",
                [b"altered behind the application", raw.pk],
            )
        finally:
            cursor.execute(
                "ALTER TABLE analytical_rawdatafile ENABLE TRIGGER analytical_append_only"
            )


def test_a_file_that_no_longer_matches_its_checksum_is_copied_and_reported(released):
    raw = released["raw"]
    alter_raw_file(raw)
    package = export(released)
    _, _, members = unpack(package)
    record = json.loads(members["record.json"])
    differs = [c for c in record["checks"] if c["outcome"] != "intact"]
    assert [(c["check"], c["record"]) for c in differs] == [
        ("raw-data file", f"analytical.rawdatafile:{raw.pk}")
    ]
    assert differs[0]["stored"].startswith(raw.sha256)
    assert package.summary["checks_differ"] == 1
    path = record["files"][0]["path"]
    assert members[path] == b"altered behind the application"
    event = AuditEvent.objects.get(action=lot_record.EXPORT_ACTION)
    assert event.after["checks_differ"] == 1


def test_signature_whose_content_no_longer_matches_is_reported(released):
    signature = ElectronicSignature.objects.get(object_type="quality.lot", meaning="approved")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT tgname FROM pg_trigger"
            " WHERE tgrelid = 'core_electronicsignature'::regclass AND NOT tgisinternal"
        )
        triggers = [row[0] for row in cursor.fetchall()]
        for name in triggers:
            cursor.execute(f"ALTER TABLE core_electronicsignature DISABLE TRIGGER {name}")
        try:
            cursor.execute(
                'UPDATE core_electronicsignature SET content = content || \'{"state": "x"}\''
                "::jsonb WHERE id = %s",
                [signature.pk],
            )
        finally:
            for name in triggers:
                cursor.execute(f"ALTER TABLE core_electronicsignature ENABLE TRIGGER {name}")
    _, _, members = unpack(export(released))
    record = json.loads(members["record.json"])
    differs = [c["record"] for c in record["checks"] if c["outcome"] != "intact"]
    assert differs == [f"core.electronicsignature:{signature.pk}"]


def test_a_render_failure_records_nothing(released, monkeypatch):
    def fail(*args, **kwargs):
        raise RenderError("synthetic renderer failure")

    monkeypatch.setattr(lot_record, "render_record_pdf", fail)
    with pytest.raises(RenderError):
        export(released)
    assert not AuditEvent.objects.filter(action=lot_record.EXPORT_ACTION).exists()


@pytest.mark.parametrize("purpose", ["", "   ", "x" * 501])
def test_purpose_is_required_and_bounded(released, purpose):
    with pytest.raises(lot_record.ExportError):
        export(released, purpose=purpose)
    assert not AuditEvent.objects.filter(action=lot_record.EXPORT_ACTION).exists()


@pytest.mark.parametrize("role", ["analyst", "reviewer"])
def test_roles_without_the_audit_trail_cannot_export(released, django_user_model, role):
    actor = person(django_user_model, f"only_{role}", role)
    with pytest.raises(PermissionDenied):
        export(released, actor=actor)
    actor.is_active = False
    actor.save()
    auditor = released["people"]["auditor"]
    auditor.is_active = False
    auditor.save()
    with pytest.raises(PermissionDenied):
        export(released, actor=auditor)
    assert not AuditEvent.objects.filter(action=lot_record.EXPORT_ACTION).exists()


def test_a_lot_just_received_exports_its_receipt(integrated, django_user_model):  # noqa: F811
    auditor = person(django_user_model, "auditor", "auditor")
    package = lot_record.export_lot_record(
        actor=auditor, lot_pk=integrated["lot"].pk, purpose=PURPOSE
    )
    _, _, members = unpack(package)
    record = json.loads(members["record.json"])
    assert [s["key"] for s in record["sections"] if s["part"] == "lot"] == ["lot", "receipts"]
    assert record["files"] == [] and record["signatures"]  # the rule set approval
    assert members["record.pdf"].startswith(b"%PDF-")


def test_names_in_the_package_never_leave_its_folder():
    # An uploaded file name keeps its last part only; an identifier keeps every part.
    assert lot_record.safe_name("../../etc/passwd", "x", uploaded=True) == "passwd"
    assert lot_record.safe_name("..\\..\\boot.ini", "x", uploaded=True) == "boot.ini"
    assert lot_record.safe_name("../../etc/passwd", "x") == "etc_passwd"
    assert lot_record.safe_name("L/2026/007", "x") == "L_2026_007"
    assert lot_record.safe_name("...", "fallback") == "fallback"
    assert lot_record.safe_name("LOT:01*", "x") == "LOT_01"
    assert lot_record.safe_name("a\x00b\nc", "x") == "a_b_c"


def printed_context(monkeypatch):
    captured = {}
    original = lot_record.render_record_pdf

    def capture(context, **kwargs):
        captured.update(context)
        return original(context, **kwargs)

    monkeypatch.setattr(lot_record, "render_record_pdf", capture)
    return captured


def test_only_a_records_first_event_is_its_entry(released, monkeypatch):
    printed = printed_context(monkeypatch)
    unpack(export(released))
    by_action = {}
    for row in printed["trail"]:
        by_action.setdefault(row["action"], []).append(row)
    # The test is entered when it is assigned; later events that state no earlier values print
    # what they recorded, never "Entered".
    assert all(row["entered"] for row in by_action["test.assigned"])
    for action in ("observation.recorded", "rawdata.attached", "test.submitted"):
        for row in by_action[action]:
            if row["record_ref"].startswith("analytical.analyticaltest:"):
                assert not row["entered"] and row["recorded"], action
    test_view = next(
        r for part in printed["lot_parts"] if part["title"] == "Tests" for r in part["records"]
    )
    assert test_view["entered"] and test_view["later"] == test_view["events"] - 1 >= 3


def test_a_held_assignment_is_not_reported_as_a_mismatch(released):
    lot, people = released["lot"], released["people"]
    current = LotAssignment.objects.filter(lot=lot).order_by("-pk").first()
    LotAssignment.objects.create(
        lot=lot,
        material=current.material,
        stage=current.stage,
        scope=current.scope,
        scopes=current.scopes,
        status="hold",
        hold_reasons=["Synthetic applicability hold"],
        reason="Synthetic hold, shaped as the requirement service writes it",
        assigned_by=people["analyst"],
    )
    _, _, members = unpack(export(released))
    record = json.loads(members["record.json"])
    assert len(section(record, "assignments")["records"]) == 2
    assert [c for c in record["checks"] if c["outcome"] != "intact"] == []


def test_configuration_is_what_the_lot_named_not_what_replaced_it(released):
    lot, people = released["lot"], released["people"]
    old = lot.rules
    newer = save_rule(
        actor=people["author"],
        code=old.code,
        segment=old.segment,
        policy=old.policy,
        effective_from=timezone.now(),
        effective_until=timezone.now() + timedelta(days=400),
        reason="Synthetic later version, approved after the lot was released",
    )
    approve_rule(
        actor=people["approver"],
        pin=PIN,
        rule=newer,
        expected_revision=newer.revision,
        reason="Synthetic approval",
    )
    _, _, members = unpack(export(released))
    record = json.loads(members["record.json"])
    assert [r["id"] for r in section(record, "core_ruleset")["records"]] == [old.pk]
    signed = {
        s["fields"]["object_id"]
        for s in record["signatures"]
        if s["fields"]["object_type"] == "core.ruleset"
    }
    assert signed == {str(old.pk)}
    # The method version frozen in the lot's requirements is named, with its approval checked.
    methods = section(record, "catalog_methodrevision")["records"]
    assert [m["id"] for m in methods] == [released["method"].pk]
    assert any(
        c["check"] == "approved content" and c["record"] == f"catalog.methodrevision:{m['id']}"
        for c in record["checks"]
        for m in methods
    )


def test_stability_tests_and_their_investigation_are_part_of_the_record(released):
    lot = released["lot"]
    study = study_of(released, lot, shelf_life_of(released))
    failing, investigation = assayed(released, pull_of(released, study, 1), "90.10")
    assert failing.lot_id is None and investigation.lot_id is None
    _, _, members = unpack(export(released))
    record = json.loads(members["record.json"])
    assert [r["id"] for r in section(record, "stability_tests")["records"]] == [failing.pk]
    assert [r["id"] for r in section(record, "tests")["records"]] == [released["test"].pk]
    observed = {r["fields"]["test"] for r in section(record, "observations")["records"]}
    assert observed == {released["test"].pk, failing.pk}
    assert [r["id"] for r in section(record, "investigations")["records"]] == [investigation.pk]
    assert section(record, "studies")["records"][0]["id"] == study.pk
    assert section(record, "stability_protocol")["part"] == "referenced"
    events = {(e["fields"]["object_type"], e["fields"]["object_id"]) for e in record["audit_trail"]}
    assert ("analytical.analyticaltest", str(failing.pk)) in events
    assert ("analytical.investigation", str(investigation.pk)) in events
    assert all(c["outcome"] == "intact" for c in record["checks"])


def test_the_stability_reports_of_the_lot_s_studies_are_part_of_the_record(released):
    from stability import services as stability_services

    people, lot = released["people"], released["lot"]
    study = study_of(released, lot, shelf_life_of(released))
    report = stability_services.write_report(
        actor=people["author"],
        kind="interim",
        study=study,
        conclusion="Synthetic: within criteria so far.",
        reason="Synthetic interim report",
    )
    stability_services.sign_report(
        actor=people["approver"],
        pin=PIN,
        report=report,
        expected_revision=report.revision,
        reason="Checked against the record",
    )
    _, _, members = unpack(export(released))
    record = json.loads(members["record.json"])
    (found,) = section(record, "stability_reports")["records"]
    assert found["id"] == report.pk and found["fields"]["state"] == "signed"
    (link,) = section(record, "stability_report_studies")["records"]
    assert link["fields"]["study"] == study.pk
    events = {(e["fields"]["object_type"], e["fields"]["object_id"]) for e in record["audit_trail"]}
    assert ("stability.stabilityreport", str(report.pk)) in events
    assert all(c["outcome"] == "intact" for c in record["checks"])


@pytest.mark.parametrize("delivered", ["before signing", "after signing"])
def test_a_lab_ops_nonconformance_request_is_part_of_the_record(
    released, settings, monkeypatch, delivered
):
    """A nonconformance opened through Lab Ops has no reference entered by hand: the record
    holds the request (waiting, then with the number returned) beside what the signed conclusion
    kept, whether the number came back before or after the signature."""
    from datetime import datetime

    from nonconformances import handoff
    from reporting.tests.test_certificate_pdf import pdf_text
    from tests.lab_ops import SYSTEM, connect

    lab = connect(settings, monkeypatch)
    people, lot = released["people"], released["lot"]
    study = study_of(released, lot, shelf_life_of(released))
    _, investigation = assayed(released, pull_of(released, study, 1), "90.10")
    item = handoff.request_from_record(
        actor=people["reviewer"],
        subject=investigation,
        expected_revision=investigation.revision,
        severity="major",
    )

    def exported():
        _, _, members = unpack(export(released))
        record = json.loads(members["record.json"])
        (request,) = section(record, "lab_ops_requests")["records"]
        (found,) = section(record, "investigations")["records"]
        assert request["id"] == item.pk and found["id"] == investigation.pk
        return record, request["fields"], found["fields"], members

    def sign():
        analytical.add_entry(
            actor=people["analyst"],
            investigation=investigation,
            kind="assessment",
            text="Synthetic: no laboratory error found",
        )
        investigation.refresh_from_db()
        return analytical.conclude(
            actor=people["approver"],
            pin=PIN,
            investigation=investigation,
            expected_revision=investigation.revision,
            outcome="confirmed",
            assignable_cause="",
            reason="Synthetic independent conclusion",
        )

    # Waiting, on an open investigation.
    record, request, found, _ = exported()
    assert (request["investigation"], request["assessment"]) == (investigation.pk, None)
    assert request["requested_by"] == people["reviewer"].pk and request["body"] == item.body
    assert request["key"] == str(item.key) and request["step"] == "record"
    assert (request["number"], request["link"], request["delivered_at"]) == ("", "", None)
    assert request["next_attempt_at"] and request["attempts"] == 0
    assert found["nonconformance"] == {} and section(record, "nonconformances") is None

    if delivered == "before signing":
        assert handoff.deliver_waiting() == 1
        sign()
    else:
        sign()
        assert handoff.deliver_waiting() == 1
    record, request, found, members = exported()
    number = "NC-000125"
    assert (request["number"], request["link"]) == (number, lab.link(number))
    assert request["attempts"] == 1 and request["next_attempt_at"] is None
    kept = found["nonconformance"]
    assert kept["request"] == item.pk  # the conclusion names a request the package holds
    at = {
        "delivered": datetime.fromisoformat(request["delivered_at"]),
        "closed": datetime.fromisoformat(found["closed_at"]),
    }
    if delivered == "before signing":
        assert (kept["kind"], kept["system"], kept["number"]) == ("reference", SYSTEM, number)
        assert at["delivered"] < at["closed"]
    else:
        assert kept["kind"] == "lab_ops_request" and "number" not in kept
        assert at["delivered"] > at["closed"]
    actions = [e["fields"]["action"] for e in record["audit_trail"]]
    assert actions.count("nonconformance.lab_ops_requested") == 1
    assert actions.count("nonconformance.lab_ops_delivery") == 1
    assert handoff.ACCOUNT in {person["username"] for person in record["people"]}
    described = record["types"]["nonconformances.labopsrequest"]
    assert described["title"] == "Lab Ops nonconformance request"
    assert all(c["outcome"] == "intact" for c in record["checks"])
    printed = " ".join(pdf_text(members["record.pdf"]).split())
    assert "LAB OPS NONCONFORMANCE REQUESTS" in printed.upper()
    assert f"Lab Ops request {item.pk} · {number}" in printed
    assert settings.LAB_OPS_TOKEN not in printed
    assert settings.LAB_OPS_TOKEN not in members["record.json"].decode()


# Page ---------------------------------------------------------------------------------------


def login(client, user):
    assert client.login(username=user.username, password=PASSWORD)


def test_page_offers_the_export_to_audit_roles_and_downloads_the_package(client, released):
    lot, people = released["lot"], released["people"]
    url = reverse("quality:lot_record", args=[lot.pk])
    for name in ("analyst", "reviewer", "receiver"):
        if {"quality", "auditor", "admin"} & set(
            people[name].groups.values_list("name", flat=True)
        ):
            continue
        login(client, people[name])
        assert url not in client.get(reverse("quality:lot_detail", args=[lot.pk])).content.decode()
        assert client.get(url).status_code == 403
        assert client.post(url, {"purpose": PURPOSE}).status_code == 403
    for name in ("auditor", "admin", "approver"):
        login(client, people[name])
        assert url in client.get(reverse("quality:lot_detail", args=[lot.pk])).content.decode()
        page = client.get(url)
        assert page.status_code == 200
        assert b"Download the record" in page.content and b"data-vr-download" in page.content
    login(client, people["auditor"])
    refused = client.post(url, {"purpose": "  "})
    assert refused.status_code == 422
    assert not AuditEvent.objects.filter(action=lot_record.EXPORT_ACTION).exists()
    response = client.post(url, {"purpose": PURPOSE})
    assert response.status_code == 200
    assert response["Content-Type"] == "application/zip"
    assert "no-store" in response["Cache-Control"]
    assert response["X-Content-Type-Options"] == "nosniff"
    assert "attachment" in response["Content-Disposition"]
    assert "SYN-INTEGRATED-001-record-" in response["Content-Disposition"]
    data = b"".join(response.streaming_content)
    assert int(response["Content-Length"]) == len(data)
    event = AuditEvent.objects.get(action=lot_record.EXPORT_ACTION)
    assert event.after["package_sha256"] == hashlib.sha256(data).hexdigest()
    assert zipfile.ZipFile(io.BytesIO(data)).testzip() is None


def test_page_reports_a_render_failure(client, released, monkeypatch):
    def fail(*args, **kwargs):
        raise RenderError("synthetic renderer failure")

    monkeypatch.setattr(lot_record, "render_record_pdf", fail)
    login(client, released["people"]["auditor"])
    response = client.post(
        reverse("quality:lot_record", args=[released["lot"].pk]), {"purpose": PURPOSE}
    )
    assert response.status_code == 422
    assert b"its printed copy could not be produced. Nothing was recorded." in response.content
    assert b"synthetic renderer failure" not in response.content
    assert not AuditEvent.objects.filter(action=lot_record.EXPORT_ACTION).exists()


def test_page_needs_sign_in_and_an_existing_lot(client, released):
    url = reverse("quality:lot_record", args=[released["lot"].pk])
    assert client.get(url).status_code == 302
    login(client, released["people"]["auditor"])
    assert client.get(reverse("quality:lot_record", args=[999999])).status_code == 404


def test_write_lot_record_review_pdfs(released):
    """Visual inspection aid: set OQ_PDF_OUT to a directory to keep sample printed records."""
    out = os.environ.get("OQ_PDF_OUT")
    if not out:
        pytest.skip("OQ_PDF_OUT not set")
    pathlib.Path(out, "lot-record.pdf").write_bytes(unpack(export(released))[2]["record.pdf"])
    alter_raw_file(released["raw"])
    differs = unpack(export(released))[2]["record.pdf"]
    pathlib.Path(out, "lot-record-differs.pdf").write_bytes(differs)


def printed_text(package):
    from reporting.tests.test_certificate_pdf import pdf_text  # reading order (pdftotext -raw)

    return pdf_text(unpack(package)[2]["record.pdf"])


RECORD_PHRASES = (
    # Identity and facts (labels, table heads and section titles print in capitals)
    "Record of lot SYN-INTEGRATED-001",
    "Synthetic demonstration data. This document has no regulatory or commercial standing.",
    "MATERIAL Synthetic reference powder",
    "STATUS Released",
    "RECORD REVISION",
    "EXPORTED BY Synthetic auditor (synthetic_auditor)",
    f"PURPOSE {PURPOSE}",
    "PRODUCED BY OpenBGA QM LIMS",
    # How to read, contents
    "HOW TO READ THIS RECORD",
    "This is the printed copy.",
    "Times are in UTC. Numbers are printed exactly as recorded. A dash means the field is blank.",
    "are shortened here and kept in full in record.json.",
    "CONTENTS",
    "PART RECORDS",
    "Audit trail events",
    "Audit trail reviews",
    # Records and configuration
    "CONFIGURATION THE RECORDS NAME",
    "As it stood at the export.",
    "CONFIGURATION: RULE SETS",
    "Audit trail: entered",
    "SIGNED BY MEANING DATE AND TIME (UTC) REVISION SIGNED CONTENT SHA-256",
    # Audit trail, reviews, files, checks
    "Every event on the lot's records, oldest first.",
    "TIME (UTC) PERSON ACTION RECORD REASON CHANGES",
    "REVIEWED BY",
    "Synthetic review of the lot's events",
    "the review covered",
    "PATH IN THE PACKAGE",
    "Each checksum or hash recomputed from what is stored with it.",
    "Matches",
)


def test_printed_record_shows_every_element(released):
    """The printed copy keeps every element (.local/evidence/reports/lot-record-checklist.md),
    identity on every page, and states a mismatch in words, never by colour alone."""
    intact = printed_text(export(released))
    spoken = " ".join(intact.split())
    for phrase in RECORD_PHRASES:
        assert phrase in spoken, phrase
    assert "checks match. See Checks for what was recomputed." in spoken
    pages = [page for page in intact.split("\x0c") if page.strip()]
    for number, page in enumerate(pages, 1):
        flat_page = " ".join(page.split())
        assert "OpenBGA QM LIMS" in flat_page, number
        assert "Record of lot SYN-INTEGRATED-001 · exported" in flat_page, number
        assert f"Page {number} of {len(pages)}" in flat_page, number

    alter_raw_file(released["raw"])
    differs = " ".join(printed_text(export(released)).split())
    assert "1 of" in differs and "checks do not match." in differs
    assert "the checks that differ are listed under Checks." in differs
    assert "Does not match" in differs and "Stored:" in differs and "Computed:" in differs


def test_a_missing_font_stops_the_export_and_records_nothing(released, monkeypatch, tmp_path):
    from reporting import render

    monkeypatch.setattr(render, "_font_path", lambda: tmp_path / "absent.woff2")
    before = AuditEvent.objects.count()
    with pytest.raises(RenderError, match="font"):
        export(released)
    assert AuditEvent.objects.count() == before


def test_blank_structured_values_print_as_a_dash():
    """An empty structured value prints as a dash, as "How to read this record" says; record.json
    keeps the value itself."""
    from analytical.models import AnalyticalTest

    field = AnalyticalTest._meta.get_field("not_completed_record")
    for blank in ({}, []):
        printed = lot_record._printed_value(
            AnalyticalTest(not_completed_record=blank), field, None, {}, {}
        )
        assert printed == {"text": "—"}
    filled = lot_record._printed_value(
        AnalyticalTest(not_completed_record={"cause": "equipment"}), field, None, {}, {}
    )
    assert filled["block"] and '"cause": "equipment"' in filled["text"]


def test_signature_meanings_print_in_words():
    """The printed record shows a signature meaning as the screen does ("not completed"), not
    as its stored code; the code stays in record.json."""
    from django.template.loader import render_to_string

    record = {
        "title": "T-1 assay",
        "ref": "analytical.analyticaltest:1",
        "rows": [],
        "part": "lot",
        "events": 1,
        "entered": True,
        "later": 0,
        "signatures": [
            {
                "name": "Synthetic approver",
                "meaning": "not_completed",
                "signed_at": "2026-11-17 12:00:00 UTC",
                "revision": 2,
                "content_hash": "a" * 64,
                "outcome": "intact",
            }
        ],
    }
    html = render_to_string("reporting/pdf/_lot_record_entry.html", {"record": record})
    assert "<td>not completed</td>" in html and "not_completed" not in html
