"""Keep instrument histories legible and verifiable after the application is retired."""

import hashlib
import json
from datetime import timedelta
from datetime import timezone as fixed_zone

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from core.models import AuditEvent
from core.services import review_audit
from core.uploads import stored_bytes
from laboratory import equipment_work, instrument_checks, services
from laboratory.tests.conftest import people as people  # noqa: F401
from laboratory.tests.helpers import PIN, make_equipment, qualify_analyst
from laboratory.tests.test_instrument_checks import READ, approve, draft, record
from reporting import archive_check as check
from tests.test_equipment_use_archive import OPTION, replace_rows
from tests.test_instrument_readings import connect, encoded, sics
from tests.test_laboratory_archive import rows, standalone, write
from tests.test_record_archive import index_of, reseal, statuses

pytestmark = pytest.mark.django_db(transaction=True)
REPORT = b"synthetic report\x00\xff\r\n"
ASSET = "SYN-LOG"


def equipment_log(folder):
    return [json.loads(line) for line in (folder / check.EQUIPMENT_LOG).read_bytes().splitlines()]


def store_index(folder, index):
    (folder / check.INDEX).write_bytes(check.report_bytes(index))
    reseal(folder)


def alter_indexed_log(folder, entries):
    data = b"".join(json.dumps(e).encode() + b"\n" for e in entries)
    index = index_of(folder)
    (folder / check.EQUIPMENT_LOG).write_bytes(data)
    file = next(f for f in index["files"] if f["path"] == check.EQUIPMENT_LOG)
    file.update(size=len(data), count=len(entries), sha256=hashlib.sha256(data).hexdigest())
    store_index(folder, index)


@pytest.fixture
def instrument(people):
    analyst, quality = people["analyst"], people["quality"]
    item = make_equipment(people, asset=ASSET)
    item.refresh_from_db()
    item = equipment_work.change_identity(
        actor=quality,
        equipment=item,
        expected_revision=item.revision,
        manufacturer="Synthetic Works",
        model="SYN-1",
        serial_number="SYN-020",
        reason="Checked the instrument label",
    )
    now = timezone.now()
    equipment_work.record_work(
        actor=quality,
        equipment=item,
        expected_revision=item.revision,
        kind="maintenance",
        performed_at=(now - timedelta(hours=2)).astimezone(
            fixed_zone(timedelta(hours=5, minutes=30))
        ),
        description="Synthetic scheduled adjustment",
        performed_by=analyst,
        requires_check=False,
    )
    details = {
        "actor": analyst,
        "equipment": item,
        "kind": "repair",
        "provider": "Synthetic service",
        "description": "Synthetic replacement",
        "requires_check": True,
    }
    item.refresh_from_db()
    original = equipment_work.record_work(
        **details,
        expected_revision=item.revision,
        performed_at=now - timedelta(minutes=15),
        report=SimpleUploadedFile("../service.dat", REPORT),
    )
    item.refresh_from_db()
    corrected = equipment_work.record_work(
        **details,
        expected_revision=item.revision,
        performed_at=now - timedelta(minutes=20),
        corrects=original,
        correction_reason="Checked time against service report",
    )
    assert corrected.report_id == original.report_id
    assert stored_bytes() == len(REPORT)
    plan = approve(people, draft(people, item))
    entry = record(people, plan)
    record(
        people,
        plan,
        expected_latest=entry.pk,
        corrects=entry,
        reason="Correct transcription",
        readings=[{"reference": "SYN-WT-100", "value": "100.001"}],
    )
    qualify_analyst(people, analyst)
    services.authorize_use(
        actor=analyst,
        equipment=[item],
        context_type="external.test",
        context_id="SYN-WORK-REFERENCE",
        activity="HPLC-ASSAY",
        reason="Synthetic bench work",
    )
    services.take_out_of_service(actor=analyst, equipment=item, reason="Synthetic inspection")
    item.refresh_from_db()
    services.return_to_service(
        actor=quality,
        equipment=item,
        pin=PIN,
        expected_revision=item.revision,
        impact_assessment="Synthetic assessment",
    )
    return item


def test_complete_instrument_log_with_both_selections(people, instrument, tmp_path):
    make_equipment(people, asset="SYN-OTHER")
    base, full = tmp_path / "lab", tmp_path / "full"
    write(base, people["auditor"])
    write(full, people["quality"], OPTION)
    for folder in (base, full):
        result = standalone(folder)
        assert result.returncode == 0, result.stdout
        log = equipment_log(folder)
        assert log[-1]["asset_id"] == "SYN-OTHER"
        own = [row for row in log if row["equipment"] == instrument.pk]
        assert [row["kind"] for row in own] == [
            "service",
            "service",
            "use",
            "check",
            "check",
            "repair",
            "repair",
            "calibration",
            "maintenance",
        ]
        assert all(row["asset_id"] == ASSET for row in own)
        assert own[3]["at"] == own[4]["at"]
        equipment = rows(folder, "laboratory.equipment")[0]
        assert (
            equipment["manufacturer"] == "Synthetic Works"
            and equipment["serial_number"] == "SYN-020"
        )
        _, repair, correction = rows(folder, check.WORK)
        assert repair["report"] == correction["report"] and correction["corrects"] == repair["id"]
        assert correction["correction_reason"] == "Checked time against service report"
        original, changed = rows(folder, check.CHECK)
        assert changed["corrects"] == original["id"]
        assert changed["readings"][0]["value"] == "100.001"
        (file,) = rows(folder, check.SERVICE_REPORT)
        assert file["filename"] == "service.dat" and file["id"] == repair["report"]
        path = file["content"]["path"]
        assert path == f"files/service-report-{file['id']}.bin"
        assert (folder / path).read_bytes() == REPORT
        copy = (folder / "records.txt").read_text()
        assert 'Equipment log "SYN-LOG"' in copy and "Repair  laboratory.equipmentwork #" in copy
        assert ("SYN-WORK-REFERENCE" in copy) is (folder == full)
    assert equipment_log(base) == equipment_log(full)
    (use,) = rows(full, check.EQUIPMENT_USE)
    assert use["eligibility"]["equipment_work"] == {
        "work": correction["id"],
        "check": changed["id"],
        "calibration": None,
    }
    assert standalone(full, "--earlier", str(base)).returncode == 1


def test_comparison_keeps_use_references_even_without_the_extra_use_table(
    people, instrument, tmp_path
):
    before, after = tmp_path / "before", tmp_path / "after"
    for folder in before, after:
        write(folder, people["quality"])
    log = equipment_log(after)
    assert standalone(after, "--earlier", str(before)).returncode == 0
    alter_indexed_log(after, [row for row in log if row["kind"] != "use"])
    assert statuses(check.build_report(after, before))["retained"] == "failed"
    alter_indexed_log(after, [row | {"id": "9999"} if row["kind"] == "use" else row for row in log])
    assert statuses(check.build_report(after, before))["retained"] == "failed"


def test_raw_reading_kept_before_and_after_assignment(people, tmp_path):
    item = make_equipment(people)
    connection = connect(people["quality"], item)
    plan = approve(people, draft(people, item))
    reading = instrument_checks.take_reading(
        actor=people["analyst"],
        plan=plan,
        position=1,
        connection_id=connection.pk,
        response=encoded(sics("S S   100.010 g")),
    )
    before, after = tmp_path / "before", tmp_path / "after"
    write(before, people["quality"])
    record(people, plan, readings=[READ | {"capture": reading.pk}])
    write(after, people["quality"])
    assert standalone(after).returncode == 0
    comparison = statuses(check.build_report(after, before))
    assert comparison["retained"] == "passed" and comparison["changed values"] == "review"
    (raw,) = rows(after, check.READING)
    replace_rows(after, check.READING, [raw | {"response": "Altered"}])
    comparison = statuses(check.build_report(after, before))
    assert comparison["evidence"] == "review" and comparison["retained"] == "failed"


def test_log_reconciled_to_sources_even_after_recomputing_outer_checksums(
    people, instrument, tmp_path
):
    folder = tmp_path / "archive"
    write(folder, people["quality"], OPTION)
    log = equipment_log(folder)
    for changed in (log[:-1], log[::-1], [log[0], *log], [log[0] | {"id": "other"}, *log[1:]]):
        alter_indexed_log(folder, changed)
        result = check.build_report(folder)
        assert statuses(result)["checksums"] == "passed" and result["result"] == "failed"
    alter_indexed_log(folder, log)
    assert standalone(folder).returncode == 0
    (report,) = rows(folder, check.SERVICE_REPORT)
    (folder / report["content"]["path"]).write_bytes(b"other")
    reseal(folder)
    assert statuses(check.build_report(folder))["completeness"] == "failed"


def test_checks_work_and_signed_plan_compared_with_their_history(people, instrument, tmp_path):
    folder = tmp_path / "archive"
    write(folder, people["auditor"], OPTION)
    for label, field, value in (
        (check.PLAN, "interval_days", 10),
        (check.CHECK, "passed", False),
        (check.WORK, "description", "Altered entry"),
        (check.SERVICE_REPORT, "filename", "substitute.dat"),
    ):
        records = rows(folder, label)
        replace_rows(folder, label, [records[0] | {field: value}, *records[1:]])
        report = check.build_report(folder)
        assert statuses(report)["checksums"] == "passed"
        assert statuses(report)["evidence"] == "review"
        replace_rows(folder, label, records)
    assert standalone(folder).returncode == 0


@pytest.mark.parametrize(
    "selection,legacy", [((), check.LEGACY_LAB), ((OPTION,), check.LEGACY_EQUIPMENT)]
)
def test_upgrade_preserves_earlier_selection_and_never_permits_a_downgrade(
    people, tmp_path, selection, legacy, monkeypatch
):
    item = make_equipment(people)
    draft(people, item)
    events = AuditEvent.objects.filter(object_type__in=("laboratory.equipment", check.PLAN))
    review_audit(
        actor=people["auditor"],
        event_ids=list(events.values_list("pk", flat=True)),
        conclusion="Synthetic review across both selections",
    )
    older, later = tmp_path / "older", tmp_path / "new"
    with monkeypatch.context() as old:
        old.setattr(check, "LAB_RECORDS", check.LEGACY_RECORDS)
        write(older, people["quality"], *selection)
    index = index_of(older)
    index["schema"] = legacy
    index["files"] = [f for f in index["files"] if f["path"] != check.EQUIPMENT_LOG]
    (older / check.EQUIPMENT_LOG).unlink()
    store_index(older, index)
    assert standalone(older).returncode == 0
    write(later, people["quality"], *selection)
    (review,) = rows(later, "core.auditreview")
    (old_review,) = rows(older, "core.auditreview")
    assert len(review["events"]) > len(old_review["events"]) > 0
    assert standalone(later, "--earlier", str(older)).returncode == 0
    assert standalone(older, "--earlier", str(later)).returncode == 1
    review["events"].remove(old_review["events"][0])
    replace_rows(later, "core.auditreview", [review])
    assert statuses(check.build_report(later, older))["retained"] == "failed"
