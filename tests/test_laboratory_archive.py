"""Standalone laboratory archives, independent of the lot selection and the application."""

import hashlib
import io
import json
import stat
import subprocess
import sys
from datetime import timedelta

import pytest
from django.apps import apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.utils import timezone

from catalog.tests.conftest import people  # noqa: F401
from catalog.tests.factories import PIN, person
from core.models import AuditEvent, ElectronicSignature, PINCredential
from core.services import review_audit
from laboratory import services as resources
from laboratory.tests.helpers import accept_new_calibration, make_equipment, record_training
from monitoring import services as monitoring
from monitoring.tests.conftest import log, make_point, read
from quality.models import Lot
from reporting import archive, archive_check, laboratory_archive
from tests.test_integrated_journey import integrated  # noqa: F401
from tests.test_record_archive import index_of, problems, reseal, statuses
from validation import reviews
from validation import services as validation
from validation.tests import test_use_acceptance as intended_use
from validation.tests.conftest import configured  # noqa: F401
from validation.tests.test_periodic_reviews import conclude, finding, open_review
from validation.tests.test_rehearsals import accept, attach, rehearse

pytestmark = pytest.mark.django_db(transaction=True)
PURPOSE = "Synthetic archive review SYN-ARCH-1"
FILE = b"\x00Synthetic restore timings\r\n\xff"


def write(folder, actor, *extra, purpose=PURPOSE):
    output = io.StringIO()
    call_command(
        "archive_records",
        "--laboratory",
        "--operator",
        actor.username,
        "--purpose",
        purpose,
        "--output",
        str(folder),
        *extra,
        stdout=output,
    )
    return output.getvalue()


def rows(folder, label):
    return [
        json.loads(line)
        for line in (folder / "records" / f"{label}.jsonl").read_bytes().splitlines()
    ]


def standalone(folder, *args):
    return subprocess.run(
        [sys.executable, "-I", "-S", "verify_archive.py", ".", *args],
        cwd=folder,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def records(people):  # noqa: F811
    instrument = make_equipment(people, ready=False)
    calibration = accept_new_calibration(people, instrument, accept=False)
    resources.accept_calibration(
        actor=people["reviewer"],
        pin=PIN,
        calibration=calibration,
        expected_revision=calibration.revision,
        reason="Check synthetic calibration",
    )
    trainee = people["analyst"]
    training = record_training(people, trainee, "SYN-MEASURE")
    resources.acknowledge_training(
        actor=trainee,
        pin=PIN,
        training=training,
        expected_revision=training.revision,
        reason="Synthetic acknowledgement",
    )

    point, limits = make_point(
        people,
        kind="other",
        lines=[
            {"code": "temperature", "name": "Temperature", "unit": "°C", "result_type": "numeric"}
        ],
        approved=False,
    )
    limits.refresh_from_db()
    monitoring.approve_limits(
        actor=people["approver"],
        pin=PIN,
        limits=limits,
        expected_revision=limits.revision,
        reason="Synthetic limits review",
    )
    sample = log(people, point)
    read(people, sample, {"temperature": ("", "4.00012345")})
    sample.refresh_from_db()
    monitoring.review_sample(
        actor=people["reviewer"],
        pin=PIN,
        sample=sample,
        expected_revision=sample.revision,
        reason="Synthetic data review",
    )
    rehearsal = rehearse(people["admin"])
    attach(people["admin"], rehearsal, content=FILE, name="test file.csv")
    accept(rehearsal, people["approver"])
    review = open_review(
        people["author"], "system", period_end=timezone.localdate() - timedelta(days=1)
    )
    conclude(review, people["author"], summary="Synthetic assessment № 1.")
    watched = AuditEvent.objects.get(action="equipment.registered")
    unrelated = AuditEvent.objects.filter(actor=trainee, object_type="accounts.user").first()
    review_audit(
        actor=people["auditor"],
        event_ids=[watched.pk, unrelated.pk],
        conclusion="Synthetic joint review",
    )
    assert not Lot.objects.exists()
    return instrument


def test_laboratory_archive_without_lots(people, records, tmp_path, django_assert_num_queries):  # noqa: F811
    folder = tmp_path / "laboratory"
    unused = person("synthetic-unrelated-archive-user")
    output = write(folder, people["auditor"])
    index = index_of(folder)
    assert index["schema"] == "oq.laboratory-archive/5"
    # 3 equipment/training, 5 monitoring and 3 validation records.
    assert index["records"] == 11
    assert "11 laboratory records" in output
    assert index["archive"]["purpose"] == PURPOSE
    assert index["archive"]["operator"]["username"] == people["auditor"].username
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    for path in folder.rglob("*"):
        assert stat.S_IMODE(path.stat().st_mode) == (0o700 if path.is_dir() else 0o600)
    tables = {table["type"]: table for table in index["tables"]}
    assert set(tables) == set(archive_check.LAB_TABLES)
    for app in ("monitoring", "validation"):
        assert {model._meta.label_lower for model in apps.get_app_config(app).get_models()} <= set(
            tables
        )
    assert rows(folder, "laboratory.equipment")[0]["asset_id"] == records.asset_id
    assert rows(folder, "laboratory.calibration")[0]["equipment"] == records.pk
    assert rows(folder, "laboratory.trainingrecord")[0]["state"] == "acknowledged"
    assert rows(folder, "monitoring.reading")[0]["value"] == "4.00012345"
    assert rows(folder, "monitoring.sample")[0]["state"] == "reviewed"
    assert rows(folder, "validation.periodicreview")[0]["summary"] == "Synthetic assessment № 1."
    assert rows(folder, "validation.rehearsal")[0]["state"] == "accepted"
    (stored,) = rows(folder, "validation.rehearsalfile")
    assert stored["filename"] == "test file.csv"
    assert (folder / stored["content"]["path"]).read_bytes() == FILE
    signatures = rows(folder, "core.electronicsignature")
    assert len(signatures) == 6
    events = {row["id"]: row for row in rows(folder, "core.auditevent")}
    for signature in signatures:
        assert signature["signer_name"] and signature["signed_at"].endswith("Z")
        assert events[signature["audit_event"]]["after"] == signature["content"]
    (audit,) = rows(folder, "core.auditreview")
    assert [events[pk]["action"] for pk in audit["events"]] == ["equipment.registered"]
    body = (folder / "records.txt").read_text()
    assert "4.00012345" in body and "°C" in body and "Synthetic assessment № 1." in body
    assert "Synthetic joint review" in body and "acknowledged" in body
    assert all(set(user) == {"id", "name", "username"} for user in index["people"])
    exported = b"".join(path.read_bytes() for path in folder.rglob("*") if path.is_file())
    assert unused.username.encode() not in exported
    for actor in people.values():
        assert actor.password.encode() not in exported
    for secret in PINCredential.objects.values_list("encoded", flat=True):
        assert secret.encode() not in exported
    event = AuditEvent.objects.get(action=laboratory_archive.EXPORT_ACTION)
    assert event.actor == people["auditor"] and event.reason == PURPOSE
    assert event.after["archive_id"] == index["archive"]["id"]
    assert (
        event.after["index_sha256"]
        == hashlib.sha256((folder / "archive.json").read_bytes()).hexdigest()
    )
    assert event.after["counts"] == {label: table["count"] for label, table in tables.items()}
    assert not Lot.objects.exists()

    report = tmp_path / "report.json"
    with django_assert_num_queries(0):
        call_command("verify_archive", str(folder), "--report", str(report), stdout=io.StringIO())
    assert json.loads(report.read_text())["result"] == "passed"
    result = standalone(folder)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("role", ["analyst", "reviewer", "superuser", "inactive"])
def test_archive_access_requires_an_active_audit_reader(people, role, tmp_path):  # noqa: F811
    actor = people.get(role) or person(f"synthetic-{role}")
    if role == "inactive":
        actor = people["auditor"]
        actor.is_active = False
        actor.save()
    elif role == "superuser":
        actor.is_superuser = True
        actor.save()
    with pytest.raises(CommandError, match="cannot export laboratory records|No active account"):
        write(tmp_path / "denied", actor)
    with pytest.raises(archive.ArchiveError, match="active account"):
        laboratory_archive.write_archive(
            output=tmp_path / "direct", operator=actor, purpose=PURPOSE
        )
    assert not list(tmp_path.iterdir())
    assert not AuditEvent.objects.filter(action=laboratory_archive.EXPORT_ACTION).exists()


def test_no_lot_filter_empty_selection_reused_folder_or_blank_purpose(people, tmp_path):  # noqa: F811
    actor = people["admin"]
    folder = tmp_path / "output"
    for option, value in (("--lot", "SYN-1"), ("--state", "released")):
        with pytest.raises(CommandError, match="without --lot or --state"):
            write(folder, actor, option, value)
    with pytest.raises(CommandError, match="No laboratory records"):
        write(folder, actor)
    with pytest.raises(CommandError, match="State why"):
        write(folder, actor, purpose="   ")
    with pytest.raises(CommandError, match="500 characters"):
        write(folder, actor, purpose="x" * 501)
    with transaction.atomic(), pytest.raises(CommandError, match="enclosing transaction"):
        write(folder, actor)
    assert not list(tmp_path.iterdir())
    folder.mkdir()
    with pytest.raises(CommandError, match="already exists"):
        write(folder, actor)
    assert not list(folder.iterdir())
    assert not AuditEvent.objects.filter(action=laboratory_archive.EXPORT_ACTION).exists()


def test_recheck_revoked_role_before_releasing_files(people, tmp_path, monkeypatch):  # noqa: F811
    make_equipment(people, ready=False)
    actor = people["admin"]
    original = laboratory_archive._record_export

    def revoke(*args):
        actor.groups.clear()
        original(*args)

    monkeypatch.setattr(laboratory_archive, "_record_export", revoke)
    with pytest.raises(CommandError, match="active account"):
        write(tmp_path / "revoked", actor)
    assert not list(tmp_path.iterdir())
    assert not AuditEvent.objects.filter(action=laboratory_archive.EXPORT_ACTION).exists()


def test_failed_audit_keeps_no_files(people, tmp_path, monkeypatch):  # noqa: F811
    make_equipment(people, ready=False)
    original = laboratory_archive.record_event

    def fail(**kwargs):
        original(**kwargs)
        raise RuntimeError("synthetic interrupted audit")

    monkeypatch.setattr(laboratory_archive, "record_event", fail)
    with pytest.raises(RuntimeError, match="interrupted audit"):
        write(tmp_path / "output", people["author"])
    assert not list(tmp_path.iterdir())
    assert not AuditEvent.objects.filter(action=laboratory_archive.EXPORT_ACTION).exists()


def test_single_snapshot_and_publication_after_export(people, tmp_path, monkeypatch):  # noqa: F811
    from concurrent.futures import ThreadPoolExecutor

    from django.db import connections

    equipment = make_equipment(people, ready=False)
    original = laboratory_archive._write_table
    folder = tmp_path / "snapshot"

    def meanwhile():
        try:
            resources.take_out_of_service(
                actor=people["analyst"], equipment=equipment, reason="Concurrent synthetic record"
            )
        finally:
            connections.close_all()

    def write_table(*args):
        table = original(*args)
        if table["type"] == "laboratory.equipment":
            assert not folder.exists()
            with connection.cursor() as cursor:
                cursor.execute("SHOW transaction_isolation")
                assert cursor.fetchone()[0] == "repeatable read"
                cursor.execute("SHOW transaction_read_only")
                assert cursor.fetchone()[0] == "on"
            with ThreadPoolExecutor(1) as pool:
                pool.submit(meanwhile).result(timeout=15)
        return table

    monkeypatch.setattr(laboratory_archive, "_write_table", write_table)
    write(folder, people["author"])
    equipment.refresh_from_db()
    assert equipment.state == "out_of_service"
    assert rows(folder, "laboratory.equipment")[0]["state"] == "in_service"
    assert [e["action"] for e in rows(folder, "core.auditevent")] == ["equipment.registered"]


def test_later_archive_keeps_records_even_with_other_operator(people, tmp_path):  # noqa: F811
    first, second, third = (tmp_path / name for name in ("first", "second", "third"))
    equipment = make_equipment(people, ready=False)
    write(first, people["admin"])
    make_equipment(people, asset="SYN-OTHER-1", ready=False)
    write(second, people["auditor"])
    both = archive_check.build_report(second, first)
    assert both["result"] == "passed", archive_check.summary_lines(both)
    missing = archive_check.build_report(first, second)
    assert statuses(missing)["retained"] == "failed"
    assert any("laboratory.equipment" in p for p in problems(missing, "retained"))
    resources.take_out_of_service(
        actor=people["reviewer"], equipment=equipment, reason="Scheduled maintenance"
    )
    write(third, people["author"])
    after = standalone(third, "--earlier", str(second))
    assert after.returncode == 2, after.stdout + after.stderr
    assert "state changed" in after.stdout
    assert "[ok] retained" in after.stdout


def test_lot_and_laboratory_archives_are_separate_selections(integrated, tmp_path):  # noqa: F811
    laboratory, lot = tmp_path / "laboratory", tmp_path / "lot"
    actor = integrated["people"]["author"]
    write(laboratory, actor)
    assert index_of(laboratory)["records"] == 1
    assert rows(laboratory, "laboratory.qualification")[0]["state"] == "approved"
    assert integrated["lot"].number not in (laboratory / "records.txt").read_text()
    call_command(
        "archive_records",
        "--operator",
        actor.username,
        "--lot",
        integrated["lot"].number,
        "--purpose",
        PURPOSE,
        "--output",
        str(lot),
        stdout=io.StringIO(),
    )
    for current, earlier in ((laboratory, lot), (lot, laboratory)):
        result = standalone(current, "--earlier", str(earlier))
        assert result.returncode == 1
        assert "[FAILED] retained" in result.stdout
        assert "Compare two lot archives or two laboratory archives" in result.stdout


def rewrite_table(folder, label, data):
    """Alter a table and its outer lists to exercise checks of the records themselves."""
    index = index_of(folder)
    table = next(item for item in index["tables"] if item["type"] == label)
    path = folder / table["path"]
    path.write_bytes(data)
    table.update(size=len(data), sha256=hashlib.sha256(data).hexdigest())
    (folder / "archive.json").write_bytes(archive_check.report_bytes(index))
    reseal(folder)


def test_accepted_use_preserves_and_checks_frozen_configuration(people, configured, tmp_path):  # noqa: F811
    accepted = intended_use.accept(intended_use.record(people), people["approver"])
    folder = tmp_path / "laboratory"
    write(folder, people["auditor"])
    (row,) = rows(folder, "validation.useacceptance")
    assert row["configuration"] == accepted.configuration
    assert row["configuration_hash"] == accepted.configuration_hash
    assert standalone(folder).returncode == 0
    row["configuration"]["methods"] = []
    rewrite_table(folder, "validation.useacceptance", json.dumps(row).encode())
    check = archive_check.build_report(folder)
    assert statuses(check)["evidence"] == "review"
    assert any("configuration differs" in p for p in problems(check, "evidence"))


def test_superseded_configuration_still_matches_its_own_signature(people, configured, tmp_path):  # noqa: F811
    original = intended_use.accept(intended_use.record(people), people["approver"])
    current = intended_use.accept(intended_use.record(people), people["approver"])
    intended_use.record(people)
    folder = tmp_path / "laboratory"
    write(folder, people["auditor"])
    label = "validation.useacceptance"
    previous, active, draft = rows(folder, label)
    assert previous["state"] == "superseded" and previous["id"] == original.pk
    assert active["id"] == current.pk and draft["state"] == "recorded"
    assert standalone(folder).returncode == 0
    previous["configuration"]["methods"] = []
    previous["configuration_hash"] = archive_check._digest(previous["configuration"])
    rewrite_table(
        folder,
        label,
        b"".join(json.dumps(row).encode() + b"\n" for row in (previous, active, draft)),
    )
    check = archive_check.build_report(folder)
    assert statuses(check)["checksums"] == statuses(check)["completeness"] == "passed"
    assert statuses(check)["evidence"] == "review"
    (issue,) = problems(check, "evidence")
    assert f"{label} #{original.pk}" in issue and "signed" in issue
    assert standalone(folder).returncode == 2


@pytest.mark.parametrize(
    "label",
    ["monitoring.limits", "monitoring.sample", "monitoring.investigation", "validation.rehearsal"],
)
def test_frozen_fields_must_match_signed_copy(
    people,  # noqa: F811
    records,
    tmp_path,
    label,
    django_user_model,
):
    if label == "monitoring.investigation":
        from monitoring.tests import test_services as cases
        from monitoring.tests.conftest import make_people

        reviewers = make_people(django_user_model)
        point, _ = make_point(
            reviewers,
            code="SYN-ARCHIVE-TEMP",
            kind="other",
            lines=[
                {
                    "code": "temperature",
                    "name": "Temperature",
                    "unit": "°C",
                    "result_type": "numeric",
                }
            ],
        )
        sample = log(reviewers, point)
        read(reviewers, sample, {"temperature": ("", "11")})
        cases.review(reviewers, sample)
        case = cases.open_investigation(reviewers, [monitoring.Reading.objects.get(sample=sample)])
        cases.findings(reviewers, case)
        cases.conclude(reviewers, case)
    folder = tmp_path / "laboratory"
    write(folder, people["auditor"], "--equipment-uses")
    (row,) = rows(folder, label)
    if label == "validation.rehearsal":
        row["evidence"] = []
    else:
        row["content"]["note"] = "Synthetic difference"
        row["content_hash"] = archive_check._digest(row["content"])
    rewrite_table(folder, label, json.dumps(row).encode())
    check = archive_check.build_report(folder)
    assert statuses(check)["checksums"] == statuses(check)["completeness"] == "passed"
    assert statuses(check)["evidence"] == "review"
    (issue,) = problems(check, "evidence")
    assert label in issue and "signed" in issue
    assert standalone(folder).returncode == 2


def test_reviewed_sample_requires_its_signature_even_without_the_event(
    people,  # noqa: F811
    records,
    tmp_path,
    monkeypatch,
):
    original = laboratory_archive._tables

    def without_review(**selection):
        for table in original(**selection):
            if table.model in (AuditEvent, ElectronicSignature):
                table = table.exclude(object_type="monitoring.sample")
            yield table

    monkeypatch.setattr(laboratory_archive, "_tables", without_review)
    folder = tmp_path / "laboratory"
    with pytest.raises(CommandError, match="fails its check"):
        write(folder, people["auditor"])
    check = archive_check.build_report(folder)
    assert statuses(check)["completeness"] == "failed"
    assert any("monitoring.sample" in p for p in problems(check, "completeness"))
    assert standalone(folder).returncode == 1


@pytest.mark.parametrize("microseconds", [0, 1, 999, 1000, 999999])
def test_standalone_review_check_matches_signed_time_precision(microseconds):
    from django.core.serializers.json import DjangoJSONEncoder

    stamp = timezone.now().replace(microsecond=microseconds)
    signed = json.loads(json.dumps({"concluded_at": stamp}, cls=DjangoJSONEncoder))
    archived = {
        "concluded_at": stamp.isoformat().replace("+00:00", "Z"),
        "opened_at": None,
        "evidence": {},
    }
    assert archive_check._conclusion_digest(archived) == archive_check._digest(signed)


@pytest.mark.parametrize(
    "damage",
    [
        "changed",
        "missing",
        "another review",
        "wrong revision",
        "unsigned checksum",
        "summary",
        "outcome",
        "conclusion time",
        "signed identifier",
    ],
)
def test_periodic_evidence_must_match_its_own_signed_conclusion(
    people,  # noqa: F811
    tmp_path,
    monkeypatch,
    damage,
):
    actor = people["auditor"]
    end = timezone.localdate() - timedelta(days=1)
    review = conclude(open_review(actor, period_end=end), actor)
    other = conclude(open_review(actor, period_end=end), actor)
    assert review.revision == other.revision and review.evidence_sha256 != other.evidence_sha256
    folder = tmp_path / "laboratory"
    original = laboratory_archive._row

    def read_damage(obj, *args):
        row = original(obj, *args)
        if obj == review:
            if damage == "changed":
                row["evidence"]["period"][0] = "2000-01-01"
                row["evidence_sha256"] = reviews.checksum(row["evidence"])
            elif damage == "missing":
                row.update(evidence=None, evidence_sha256="")
            elif damage == "another review":
                row.update(evidence=other.evidence, evidence_sha256=other.evidence_sha256)
            elif damage == "wrong revision":
                row["revision"] += 1
            elif damage == "summary":
                row["summary"] = "Changed conclusion"
            elif damage == "outcome":
                row["outcome"] = "findings"
            elif damage == "conclusion time":
                row["concluded_at"] = "2001-02-03T04:05:06Z"
        if damage == "signed identifier" and row.get("object_id") == str(review.pk):
            if row.get("action") == "signed.concluded":
                row["after"]["id"] = other.pk
            elif row.get("meaning") == "concluded":
                row["content"]["id"] = other.pk
                row["content_hash"] = archive_check._digest(row["content"])
        if damage == "unsigned checksum" and row.get("object_id") == str(review.pk):
            if row.get("action") == "signed.concluded":
                del row["after"]["evidence_sha256"]
            elif row.get("meaning") == "concluded":
                del row["content"]["evidence_sha256"]
                row["content_hash"] = archive_check._digest(row["content"])
        return row

    monkeypatch.setattr(laboratory_archive, "_row", read_damage)
    with pytest.raises(CommandError, match="marked REVIEW") as result:
        write(folder, actor)
    assert result.value.returncode == 2
    report = archive_check.build_report(folder)
    assert statuses(report)["checksums"] == statuses(report)["completeness"] == "passed"
    (problem,) = problems(report, "evidence")
    assert f"validation.periodicreview #{review.pk}" in problem and "signed conclusion" in problem
    assert standalone(folder).returncode == 2


def test_periodic_conclusion_cannot_lose_both_signature_and_event(people, tmp_path, monkeypatch):  # noqa: F811
    actor = people["auditor"]
    review = open_review(actor, period_end=timezone.localdate() - timedelta(days=1))
    conclude(review, actor)
    original = laboratory_archive._tables

    def without_conclusion(**selection):
        for table in original(**selection):
            if table.model is AuditEvent:
                table = table.exclude(action="signed.concluded")
            elif table.model is ElectronicSignature:
                table = table.exclude(meaning="concluded")
            yield table

    monkeypatch.setattr(laboratory_archive, "_tables", without_conclusion)
    folder = tmp_path / "laboratory"
    with pytest.raises(CommandError, match="fails its check"):
        write(folder, actor)
    report = archive_check.build_report(folder)
    assert statuses(report)["completeness"] == "failed"
    assert any("signed conclusion" in p for p in problems(report, "completeness"))
    assert standalone(folder).returncode == 1


def test_periodic_review_after_a_finding_closes_and_unsigned_reviews(people, tmp_path):  # noqa: F811
    actor = people["auditor"]
    end = timezone.localdate() - timedelta(days=1)
    review = open_review(actor, period_end=end)
    item = finding(review, actor)
    concluded = conclude(review, actor, outcome="findings")
    cancelled = open_review(actor, period_end=end)
    validation.cancel_review(
        actor=actor, review=cancelled, expected_revision=cancelled.revision, reason="Wrong period"
    )
    open_review(actor, period_end=end)
    before, after = tmp_path / "before", tmp_path / "after"
    write(before, actor)
    validation.close_finding(
        actor=people["author"],
        pin=PIN,
        finding=item,
        expected_revision=item.revision,
        reason="Action complete",
        closure="Synthetic correction checked.",
    )
    write(after, actor)
    saved = rows(after, "validation.periodicreview")
    assert [row["state"] for row in saved] == ["concluded", "cancelled", "open"]
    assert saved[0]["evidence"] == concluded.evidence
    assert standalone(after).returncode == 0
    report = archive_check.build_report(after, before)
    assert statuses(report)["retained"] == statuses(report)["evidence"] == "passed"
    assert statuses(report)["changed values"] == "review"
    assert all("validation.reviewfinding" in p for p in problems(report, "changed values"))


def test_changed_audit_history_fails_comparison(people, tmp_path):  # noqa: F811
    first, second = tmp_path / "first", tmp_path / "second"
    make_equipment(people, ready=False)
    write(first, people["admin"])
    write(second, people["admin"])
    (event,) = rows(second, "core.auditevent")
    event["reason"] = "Different synthetic reason"
    rewrite_table(second, "core.auditevent", json.dumps(event).encode() + b"\n")
    check = archive_check.build_report(second, first)
    assert statuses(check)["retained"] == "failed"
    assert any("reason changed" in msg for msg in problems(check, "retained"))


def test_preexisting_file_difference_preserved_for_review(people, tmp_path, monkeypatch):  # noqa: F811
    record = rehearse(people["admin"])
    stored = attach(people["admin"], record, content=FILE)
    original = laboratory_archive._row
    folder = tmp_path / "archive"

    def read_damage(obj, *args):
        if isinstance(obj, type(stored)):
            obj.content = b"synthetic damage"
        return original(obj, *args)

    monkeypatch.setattr(laboratory_archive, "_row", read_damage)
    with pytest.raises(CommandError, match="marked REVIEW") as result:
        write(folder, people["admin"])
    assert result.value.returncode == 2
    assert (folder / f"files/rehearsal-{stored.pk}.bin").read_bytes() == b"synthetic damage"
    assert standalone(folder).returncode == 2
    report = archive_check.build_report(folder)
    assert statuses(report)["evidence"] == "review"
    assert statuses(report)["checksums"] == "passed"
    assert AuditEvent.objects.filter(action=laboratory_archive.EXPORT_ACTION).count() == 1


def test_links_missing_and_extra_files_are_refused(people, tmp_path):  # noqa: F811
    record = rehearse(people["admin"])
    stored = attach(people["admin"], record, content=FILE)
    folder = tmp_path / "archive"
    write(folder, people["admin"])
    evidence = folder / f"files/rehearsal-{stored.pk}.bin"
    evidence.write_bytes(b"different")
    changed = archive_check.build_report(folder)
    assert statuses(changed)["checksums"] == statuses(changed)["completeness"] == "failed"
    evidence.write_bytes(FILE)
    outside = tmp_path / "elsewhere"
    evidence.rename(outside)
    evidence.symlink_to(outside)
    linked = archive_check.build_report(folder)
    assert statuses(linked)["checksums"] == statuses(linked)["completeness"] == "failed"
    evidence.unlink()
    (folder / "unexpected.txt").write_text("Synthetic")
    reseal(folder)
    missing = archive_check.build_report(folder)
    assert statuses(missing)["checksums"] == "passed"
    assert statuses(missing)["completeness"] == "failed"
    assert any("unexpected.txt" in msg for msg in problems(missing, "completeness"))
    assert any("is missing" in msg for msg in problems(missing, "completeness"))
    assert standalone(folder).returncode == 1


def test_malformed_tables_and_index_fail_as_findings(people, tmp_path):  # noqa: F811
    folder = tmp_path / "archive"
    make_equipment(people, ready=False)
    write(folder, people["admin"])
    label = "laboratory.equipment"
    (equipment,) = rows(folder, label)
    raw = json.dumps(equipment).encode() + b"\n"
    for case in (
        b"{}\n",
        b"not JSON\n",
        raw + raw,
        json.dumps({**equipment, "id": False}).encode(),
        json.dumps({**equipment, "unexpected": 1}).encode(),
    ):
        rewrite_table(folder, label, case)
        result = archive_check.build_report(folder)
        assert statuses(result)["checksums"] == "passed"
        assert statuses(result)["readable"] == "failed"
    rewrite_table(folder, label, raw)
    valid = index_of(folder)
    for case in (
        {"tables": []},
        {"tables": [None]},
        {"people": [{"id": []}]},
        {"archive": None},
        {"records": 0},
    ):
        (folder / "archive.json").write_bytes(archive_check.report_bytes({**valid, **case}))
        reseal(folder)
        assert archive_check.build_report(folder)["result"] == "failed"


def test_frozen_evidence_signature_link_and_missing_account(people, records, tmp_path):  # noqa: F811
    folder = tmp_path / "archive"
    write(folder, people["auditor"])
    (sample,) = rows(folder, "monitoring.sample")
    sample["content"]["note"] = "Changed after signing"
    rewrite_table(folder, "monitoring.sample", json.dumps(sample).encode())
    changed = archive_check.build_report(folder)
    assert changed["result"] == "review"
    assert any("monitoring.sample" in p for p in problems(changed, "evidence"))

    signatures = rows(folder, "core.electronicsignature")
    signatures[0]["revision"] += 1
    rewrite_table(
        folder,
        "core.electronicsignature",
        b"".join(json.dumps(row).encode() + b"\n" for row in signatures),
    )
    assert any(
        "signed event" in p for p in problems(archive_check.build_report(folder), "evidence")
    )

    index = index_of(folder)
    index["people"] = [u for u in index["people"] if u["id"] != people["analyst"].pk]
    (folder / "archive.json").write_bytes(archive_check.report_bytes(index))
    reseal(folder)
    lost = archive_check.build_report(folder)
    assert lost["result"] == "failed"
    assert any("accounts.user" in p for p in problems(lost, "completeness"))


def test_verification_keeps_reports_outside_both_archives(people, tmp_path):  # noqa: F811
    make_equipment(people, ready=False)
    first, second = tmp_path / "first", tmp_path / "second"
    write(first, people["admin"])
    write(second, people["admin"])
    for protected in (first, second):
        path = protected / "report.json"
        arguments = ("--earlier", str(first), "--report", str(path))
        with pytest.raises(CommandError, match="outside the archive"):
            call_command("verify_archive", str(second), *arguments, stdout=io.StringIO())
        result = standalone(second, *arguments)
        assert result.returncode == 1 and "outside the archive" in result.stderr
        assert not path.exists()


def test_more_than_one_batch_of_records_and_large_rehearsal_files(people, tmp_path):  # noqa: F811
    from laboratory.models import Equipment

    folder = tmp_path / "capacity"
    actor = people["analyst"]
    Equipment.objects.bulk_create(
        [
            Equipment(
                asset_id=f"SYN-{i:03d}",
                description="Synthetic load",
                category="scale",
                created_by=actor,
            )
            for i in range(600)
        ]
    )
    rehearsal = rehearse(people["admin"])
    for i in range(3):
        attach(people["admin"], rehearsal, content=bytes([i]) * (1024 * 1024))
    write(folder, people["auditor"])
    assert index_of(folder)["records"] == 604
    assert [e["asset_id"] for e in rows(folder, "laboratory.equipment")] == [
        f"SYN-{i:03d}" for i in range(600)
    ]
    files = rows(folder, "validation.rehearsalfile")
    assert len(files) == 3
    assert all(f["size"] == 1024 * 1024 for f in files)
    assert standalone(folder).returncode == 0
