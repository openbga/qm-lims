"""Upgrade genuine signed submissions with the entry columns in worksheets 0003."""

import pytest
from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor

from core.audit import record_event, snapshot
from core.models import AuditEvent, ElectronicSignature
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from worksheets import services
from worksheets.models import REFERENCE_FIELDS, Entry
from worksheets.tests.test_services import add, sign, start


def legacy_entry(model, sheet):
    """The pre-upgrade ORM cannot write or even select the optional fields."""
    with transaction.atomic():
        sheet.revision += 1
        row = model.objects.create(
            worksheet_id=sheet.pk,
            worksheet_revision=sheet.revision,
            number=1,
            note="Existing record",
            recorded_by_id=sheet.created_by_id,
        )
        sheet.save(update_fields=["revision"])
        record_event(
            actor=sheet.created_by,
            obj=row,
            action="worksheet.entry_recorded",
            after=snapshot(row),
            reason="Existing record",
        )
    return row


@pytest.mark.django_db(transaction=True)
def test_submitted_and_returned_worksheets_replay_through_the_entry_upgrade(
    integrated, monkeypatch
):
    executor = MigrationExecutor(connection)
    leaves = executor.loader.graph.leaf_nodes()
    reviewer = integrated["people"]["reviewer"]
    try:
        previous = executor.migrate([("worksheets", "0003_linked_test")])
        old = previous.apps.get_model("worksheets", "Entry")
        assert not set(REFERENCE_FIELDS).intersection(field.name for field in old._meta.fields)

        def previous_content(sheet):
            # Exactly the 0003 free-form projection. Sign through the regular
            # service under its own locks, using the historical table for entries.
            return {
                "entries": [
                    {**snapshot(row), "id": row.pk, "recorded_at": row.recorded_at.isoformat()}
                    for row in old.objects.filter(worksheet_id=sheet.pk).order_by(
                        "worksheet_revision"
                    )
                ],
                "checklist": None,
                "sample": "",
            }

        with monkeypatch.context() as patch:
            patch.setattr(services, "_content", previous_content)
            waiting = start(integrated)
            original = legacy_entry(old, waiting)
            submitted = sign(waiting, "submit")
            correcting = start(integrated)
            to_correct = legacy_entry(old, correcting)
            returned = sign(sign(correcting, "submit"), "return", reviewer)
        before = {
            row["id"]: row
            for row in ElectronicSignature.objects.filter(
                object_type="worksheets.worksheet"
            ).values()
        }
        events = {
            row["id"]: row
            for row in AuditEvent.objects.filter(object_type__startswith="worksheets.").values()
        }
        assert len(before) == 3
        assert {row["action"] for row in events.values()} >= {
            "worksheet.entry_recorded",
            "signed.worksheet_submitted",
            "signed.worksheet_returned",
        }
    finally:
        MigrationExecutor(connection).migrate(leaves)

    assert services._content(submitted) == submitted.submission
    assert services._content(returned) == returned.submission
    assert Entry.objects.get(pk=original.pk).recorded_at == original.recorded_at
    reviewed = sign(submitted, "review", reviewer)
    assert reviewed.submission == submitted.submission
    correction = add(
        returned,
        1,
        replaces=to_correct.pk,
        note=to_correct.note,
        correction_reason="Add the existing site reference",
        archive_record_id="SYN-ARC-2",
        source_register="Synthetic register",
        record_revision="v3",
    )
    returned.refresh_from_db()
    again = sign(returned, "submit")
    earlier, later = again.submission["entries"]
    assert earlier == returned.submission["entries"][0]
    assert later["replaces"] == to_correct.pk and later["id"] == correction.pk
    assert later["record_revision"] == "v3"
    sign(again, "review", reviewer)
    assert {
        row["id"]: row for row in ElectronicSignature.objects.filter(pk__in=before).values()
    } == before
    assert {row["id"]: row for row in AuditEvent.objects.filter(pk__in=events).values()} == events

    # Old workers may still INSERT without the added columns during an upgrade.
    old_insert = legacy_entry(old, start(integrated))
    row = Entry.objects.get(pk=old_insert.pk)
    assert all(not getattr(row, key) for key in REFERENCE_FIELDS)
