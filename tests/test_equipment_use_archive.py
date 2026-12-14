"""Opt-in, independently readable equipment history, even before work belongs to a lot."""

import io
import json
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction

from analytical import services as analytical
from core.models import AuditEvent
from core.services import review_audit
from laboratory import services
from laboratory.models import ResourceUse
from laboratory.tests.conftest import people as people  # noqa: F401
from laboratory.tests.helpers import (
    make_equipment,
    make_reagent,
    qualify_analyst,
    qualify_equipment,
)
from reporting import archive_check, laboratory_archive, lot_record
from stability.tests.helpers import started_study
from stability.tests.test_services import pull_for, record
from tests.test_calculation_bench_journey import calibrate
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from tests.test_laboratory_archive import PURPOSE, rewrite_table, rows, standalone, write
from tests.test_record_archive import index_of, problems, reseal, statuses
from tests.test_revised_versions_in_progress import batched as batched  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)
OPTION = "--equipment-uses"
USES = "laboratory.resourceuse"


@pytest.fixture
def mixed(people):
    analyst = people["analyst"]
    instruments = [make_equipment(people, asset=f"SYN-{n}") for n in (1, 2)]
    reagent = make_reagent(people, identifier="SYN-UNRELATED-LOT")
    qualify_analyst(people, analyst)
    shared = dict(
        actor=analyst,
        activity="HPLC-ASSAY",
        context_type="external.batch",
        context_id="SYN-EXT-00  42",
        reagents=[reagent],
    )
    uses = services.authorize_use(**shared, equipment=instruments, reason="Shared run")
    services.authorize_use(**shared, reason="Synthetic reagent-only work")
    events = AuditEvent.objects.filter(action="resource.used")
    included = events.get(object_id=str(uses[0].pk))
    review_audit(
        actor=people["auditor"],
        event_ids=list(events.values_list("pk", flat=True)),
        conclusion="Synthetic mixed audit review",
    )
    return uses, included


def test_equipment_history_preserves_only_selected_uses_and_their_audit(
    people, mixed, tmp_path, django_assert_num_queries
):
    uses, included = mixed
    actor = people["auditor"]
    base, expanded = tmp_path / "base", tmp_path / "uses"
    write(base, actor)
    write(expanded, actor, OPTION)
    previous, index = index_of(base), index_of(expanded)
    assert previous["schema"] == "oq.laboratory-archive/1"
    assert index["schema"] == "oq.laboratory-archive/2"
    assert index["records"] == previous["records"] + 2
    assert [table["type"] for table in previous["tables"]] == list(archive_check.LAB_TABLES)
    assert not (base / f"records/{USES}.jsonl").exists()
    assert not rows(base, "core.auditreview")
    first, second = rows(expanded, USES)
    for saved, use in zip((first, second), uses[:2], strict=True):
        assert saved["id"] == use.pk and saved["equipment"] == use.equipment_id
        assert saved["context_type"] == "external.batch" and saved["context_id"] == use.context_id
        assert saved["eligibility"] == use.eligibility and saved["used_by"] == use.used_by_id
        assert saved["used_at"].endswith("Z") and saved["reagent_lot"] is None
    events = rows(expanded, "core.auditevent")
    (event,) = [row for row in events if row["object_type"] == USES]
    assert event["id"] == str(included.pk)
    assert event["after"] == included.after and event["after"]["uses"] == [u.pk for u in uses]
    (review,) = rows(expanded, "core.auditreview")
    assert review["events"] == [str(included.pk)]
    body = (expanded / "records.txt").read_text()
    assert first["context_id"] in body and "Shared run" in body
    assert "Synthetic reagent-only work" not in body and "SYN-UNRELATED-LOT" not in body
    exported = AuditEvent.objects.get(
        action=laboratory_archive.EXPORT_ACTION, after__archive_id=index["archive"]["id"]
    )
    assert exported.after["counts"][USES] == 2 and exported.actor == actor
    with django_assert_num_queries(0):
        call_command("verify_archive", str(expanded), stdout=io.StringIO())
    assert standalone(base).returncode == standalone(expanded).returncode == 0
    for current, earlier in ((base, expanded), (expanded, base)):
        result = standalone(current, "--earlier", str(earlier))
        assert result.returncode == 1 and "same laboratory selection" in result.stdout


def test_batch_equipment_history_survives_later_assignment_to_a_lot(batched, tmp_path):
    users = batched["people"]
    analyst = users["analyst"]
    instrument = services.register_equipment(
        actor=analyst,
        asset_id="SYN-CHECK-1",
        description="Synthetic balance",
        category="balance",
        location="Room 1",
        requires_qualification=False,
        reason="Synthetic registration",
    )
    calibrate(users, instrument)
    batch = analytical.create_batch(
        actor=analyst, number="SYN-UNASSIGNED", method_code=batched["method"].code, reason="Run"
    )
    analytical.record_qc(
        actor=analyst,
        batch=batch,
        check_code="control",
        value=Decimal("100"),
        raw_reference="SYN-QC-RAW",
        equipment_ids=[instrument.pk],
    )
    use = ResourceUse.objects.get(equipment=instrument)
    assert not batch.tests.exists()
    assert not lot_record.collect(batched["lot"]).ids("resource_uses")
    before, after = tmp_path / "before", tmp_path / "after"
    write(before, users["author"], OPTION)
    analytical.assign_to_batch(
        actor=analyst, test=batched["tests"]["assay"], batch=batch, reason="Assigned later"
    )
    assert lot_record.collect(batched["lot"]).ids("resource_uses") == [use.pk]
    write(after, users["approver"], OPTION)
    assert rows(before, USES) == rows(after, USES)
    (saved,) = rows(after, USES)
    assert (saved["context_type"], saved["context_id"]) == ("analytical.qcbatch", str(batch.pk))
    assert saved["id"] == use.pk and saved["eligibility"] == use.eligibility
    text = (after / "records.txt").read_text()
    assert batched["lot"].number not in text and "SYN-QC-RAW" not in text
    result = standalone(after, "--earlier", str(before))
    assert result.returncode == 0, result.stdout


def test_chamber_use_keeps_its_reference_without_importing_the_pull(people, tmp_path):
    study = started_study(people)
    pull = pull_for(study, 100)
    record(people, pull, chamber=make_equipment(people))
    folder = tmp_path / "storage"
    write(folder, people["quality"], OPTION)
    (saved,) = rows(folder, USES)
    assert saved["context_type"] == "stability.pull" and saved["context_id"] == str(pull.pk)
    assert saved["eligibility"]["calibration"] and "analyst" not in saved["eligibility"]
    assert study.identifier not in (folder / "records.txt").read_text()
    assert not any(e["action"] == "pull.recorded" for e in rows(folder, "core.auditevent"))
    assert standalone(folder).returncode == 0


def test_equipment_uses_require_laboratory_selection_and_current_access(
    people, tmp_path, monkeypatch
):
    actor = people["quality"]
    folder = tmp_path / "refused"
    with pytest.raises(CommandError, match="only with --laboratory"):
        call_command(
            "archive_records",
            OPTION,
            "--operator",
            actor.username,
            "--purpose",
            PURPOSE,
            "--output",
            str(folder),
        )
    with pytest.raises(CommandError, match="without --lot or --state"):
        write(folder, actor, OPTION, "--lot", "SYN-OTHER")
    with pytest.raises(CommandError, match="without --lot or --state"):
        write(folder, actor, OPTION, "--state", "released")
    with pytest.raises(CommandError, match="cannot export laboratory records"):
        write(folder, people["analyst"], OPTION)
    make_equipment(people, ready=False)
    original = laboratory_archive._record_export

    def revoke(*args):
        actor.groups.clear()
        original(*args)

    monkeypatch.setattr(laboratory_archive, "_record_export", revoke)
    with pytest.raises(CommandError, match="active account"):
        write(folder, actor, OPTION)
    assert not list(tmp_path.iterdir())
    assert not AuditEvent.objects.filter(action=laboratory_archive.EXPORT_ACTION).exists()


def test_both_selections_require_their_exact_tables_even_with_no_uses(people, tmp_path):
    make_equipment(people, ready=False)
    for name, options, wrong in (
        ("base", (), "oq.laboratory-archive/2"),
        ("expanded", (OPTION,), "oq.laboratory-archive/1"),
    ):
        folder = tmp_path / name
        write(folder, people["auditor"], *options)
        index = index_of(folder)
        event = AuditEvent.objects.get(
            action=laboratory_archive.EXPORT_ACTION, after__archive_id=index["archive"]["id"]
        )
        if options:
            assert rows(folder, USES) == []
            assert event.after["counts"][USES] == 0
        else:
            assert USES not in event.after["counts"]
        assert standalone(folder).returncode == 0
        index["schema"] = wrong
        (folder / "archive.json").write_bytes(archive_check.report_bytes(index))
        reseal(folder)
        report = archive_check.build_report(folder)
        assert statuses(report)["checksums"] == "passed"
        assert statuses(report)["readable"] == "failed"
        assert standalone(folder).returncode == 1


def replace_rows(folder, label, items):
    rewrite_table(folder, label, b"".join(json.dumps(row).encode() + b"\n" for row in items))


def test_verifier_checks_use_shape_references_and_group_membership(people, mixed, tmp_path):
    folder = tmp_path / "uses"
    write(folder, people["quality"], OPTION)
    first, second = rows(folder, USES)
    for changes, failure in (
        ({"equipment": None, "reagent_lot": 1}, "readable"),
        ({"equipment": 99999999}, "completeness"),
        ({"eligibility": {**first["eligibility"], "calibration": 99999999}}, "completeness"),
        ({"eligibility": second["eligibility"]}, "evidence"),
        (
            {"eligibility": {k: v for k, v in first["eligibility"].items() if k != "analyst"}},
            "readable",
        ),
        ({"context_id": "SYN-OTHER"}, "evidence"),
        ({"activity": "SYN-OTHER"}, "evidence"),
    ):
        replace_rows(folder, USES, [first | changes, second])
        report = archive_check.build_report(folder)
        assert statuses(report)["checksums"] == "passed"
        assert statuses(report)[failure] == ("review" if failure == "evidence" else "failed")
    replace_rows(folder, USES, [first, second])
    events = rows(folder, "core.auditevent")
    event = next(row for row in events if row["object_type"] == USES)
    event["after"]["uses"].remove(second["id"])
    replace_rows(folder, "core.auditevent", events)
    report = archive_check.build_report(folder)
    assert any("lack their work event" in msg for msg in problems(report, "completeness"))
    assert standalone(folder).returncode == 1
    event["after"]["uses"] = [second["id"], first["id"]]
    replace_rows(folder, "core.auditevent", events)
    assert statuses(archive_check.build_report(folder))["readable"] == "failed"


def test_method_and_analyst_proofs_belong_to_the_resource_and_person(people, tmp_path):
    instrument = make_equipment(people)
    actor = people["analyst"]
    activity = "SYN-ARCHIVE"
    analyst = qualify_analyst(people, actor, activity)
    method = qualify_equipment(people, instrument, activity=activity)
    with transaction.atomic():
        services.use_in_work(
            actor=actor,
            activity=activity,
            context_type="external.check",
            context_id="SYN-17",
            equipment_ids=[instrument.pk],
            suitable=[
                {"kind": "instrument", "name": instrument.category, "method_qualified": True}
            ],
            reason="Synthetic archive check",
        )
    folder = tmp_path / "qualified"
    write(folder, people["quality"], OPTION)
    (row,) = rows(folder, USES)
    proof = row["eligibility"]
    assert proof["method_qualification"] == method.pk
    assert proof["analyst"]["qualification"] == analyst.pk
    assert standalone(folder).returncode == 0
    for values, status in (
        ({"method_qualification": 99999999}, "completeness"),
        ({"method_qualification": analyst.pk}, "evidence"),
        ({"analyst": proof["analyst"] | {"qualification": method.pk}}, "evidence"),
        ({"analyst": proof["analyst"] | {"user": people["quality"].pk}}, "evidence"),
    ):
        replace_rows(folder, USES, [row | {"eligibility": proof | values}])
        report = archive_check.build_report(folder)
        assert statuses(report)["checksums"] == "passed"
        assert statuses(report)[status] == ("failed" if status == "completeness" else "review")


def test_equipment_comparison_rejects_changes_and_loss_across_reader_batches(people, tmp_path):
    analyst, actor = people["analyst"], people["auditor"]
    instrument = make_equipment(people)
    qualify_analyst(people, analyst)
    first, later = tmp_path / "first", tmp_path / "later"
    write(first, actor, OPTION)
    for number in range(257):
        services.authorize_use(
            actor=analyst,
            activity="HPLC-ASSAY",
            context_type="external.batch",
            context_id=f"SYN-{number:04}",
            equipment=[instrument],
            reason="Synthetic work history",
        )
    write(later, actor, OPTION)
    uses = rows(later, USES)
    assert [u["context_id"] for u in uses] == [f"SYN-{n:04}" for n in range(257)]
    assert standalone(later, "--earlier", str(first)).returncode == 0
    missing = archive_check.build_report(first, later)
    assert statuses(missing)["retained"] == "failed"
    assert any(USES in problem for problem in problems(missing, "retained"))
    changed = tmp_path / "changed"
    write(changed, actor, OPTION)
    uses[-1]["profile_ref"] = "Synthetic altered reference"
    replace_rows(changed, USES, uses)
    assert standalone(changed).returncode == 0
    result = standalone(changed, "--earlier", str(later))
    assert result.returncode == 1 and "profile_ref changed" in result.stdout


@pytest.mark.parametrize("linked", [False, True])
def test_worksheet_use_in_laboratory_archive(integrated, linked, tmp_path):
    from hashlib import sha256

    from worksheets.tests.test_links import assign, checklist, open_sheet, record, signed
    from worksheets.tests.test_services import add, ready_equipment, sign, start

    people = integrated["people"]
    operator = people["approver"]
    instrument = ready_equipment(people)
    guide = checklist(integrated)
    title = "SYN-NOTEBOOK-TITLE-237"
    if linked:
        sheet = open_sheet(integrated, assign(integrated), guide, title=title)
        assert sheet.sample.lot == integrated["lot"]
    else:
        sheet = start(integrated, guide, title=title)
        assert not sheet.sample_id and not sheet.test_id
    kwargs = {"note": "SYN-ENTRY-PRIVATE-301", "equipment_ids": [instrument.pk]}
    first = record(sheet, **kwargs) if linked else add(sheet, 1, **kwargs)
    sheet.refresh_from_db()
    use = ResourceUse.objects.get(pk=first.eligibility["equipment"][0]["use"])
    assert use.equipment == instrument
    assert use.context_type == "worksheets.worksheet" and use.context_id == str(sheet.pk)

    original, before, after = (tmp_path / name for name in ("base", "open", "reviewed"))
    write(original, operator)
    write(before, operator, OPTION)
    assert not (original / "records" / f"{USES}.jsonl").exists()
    assert standalone(original).returncode == 0
    correction = {
        "replaces": first.pk,
        "note": "SYN-ENTRY-PRIVATE-302",
        "correction_reason": "Synthetic correction",
    }
    replacement = record(sheet, **correction) if linked else add(sheet, 1, **correction)
    assert replacement.eligibility == first.eligibility
    sheet.refresh_from_db()
    transition = signed if linked else sign
    reviewed = transition(transition(sheet, "submit"), "review", people["reviewer"])
    signed_submission = reviewed.submission
    write(after, operator, OPTION)
    assert standalone(after, "--earlier", str(before)).returncode == 0
    assert rows(before, USES) == rows(after, USES)
    (saved,) = rows(after, USES)
    assert saved["id"] == use.pk
    assert saved["equipment"] == instrument.pk and saved["eligibility"] == use.eligibility
    assert saved["used_by"] == people["analyst"].pk
    assert saved["context_type"] == use.context_type and saved["context_id"] == str(sheet.pk)
    (usage,) = [row for row in rows(after, "core.auditevent") if row["object_type"] == USES]
    assert usage["after"]["uses"] == [use.pk]
    assert usage["after"]["context"] == f"worksheets.worksheet:{sheet.pk}"
    assert usage["actor"] == use.used_by_id
    index = index_of(after)
    exported = AuditEvent.objects.get(
        action=laboratory_archive.EXPORT_ACTION, after__archive_id=index["archive"]["id"]
    )
    assert exported.actor == operator and exported.after["counts"][USES] == 1
    assert (
        exported.after["index_sha256"] == sha256((after / "archive.json").read_bytes()).hexdigest()
    )
    for blob in [after / "records.txt", *(after / "records").glob("*.jsonl")]:
        text = blob.read_text()
        assert title not in text and "SYN-ENTRY-PRIVATE" not in text
        assert integrated["lot"].number not in text
    reviewed.refresh_from_db()
    assert reviewed.submission == signed_submission
