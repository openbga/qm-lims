"""Rehearse an upgrade with signed, guided records from before the reading option."""

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor

from core.audit import record_event, snapshot
from core.models import AuditEvent, ElectronicSignature
from core.services import sign_transition
from tests.test_integrated_journey import PIN
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from worksheets import links, services
from worksheets.models import Checklist, Worksheet
from worksheets.tests.test_links import assign, signed
from worksheets.tests.test_readings import enter


def old_submission(apps, data, test):
    """Write the 0004 columns, including the actual pre-upgrade signature projections."""
    method = data["method"]
    analyst = data["people"]["analyst"]
    old = apps.get_model("worksheets", "Checklist")
    assert "allow_reading" not in {field.name for field in old._meta.fields}
    item = old.objects.create(
        method_id=method.pk,
        method_hash=method.approved_hash,
        version=1,
        steps=["Check the drawing number"],
        created_by_id=analyst.pk,
    )

    def approve(locked):
        locked.approved_at = locked._signing_timestamp

    item = sign_transition(
        actor=data["people"]["approver"],
        pin=PIN,
        obj=item,
        expected_revision=1,
        meaning="checklist_approved",
        reason="Pre-upgrade approval",
        permission="quality",
        apply=approve,
    )
    source = links.read(test.pk, item)
    with transaction.atomic():
        sheet = apps.get_model("worksheets", "Worksheet").objects.create(
            title="Existing record",
            checklist_id=item.pk,
            test_id=test.pk,
            sample_id=test.sample_id,
            created_by_id=analyst.pk,
        )
        # Historical models do not carry display properties used in the bench reason.
        sheet.identifier = f"WS-{sheet.pk}"
        eligibility = services._resources(analyst, sheet, (), (), {})
        entry = apps.get_model("worksheets", "Entry").objects.create(
            worksheet_id=sheet.pk,
            worksheet_revision=2,
            number=1,
            note="Synthetic drawing checked",
            recorded_by_id=analyst.pk,
            eligibility={**eligibility, "linked_test": source.at_entry()},
        )
        sheet.revision = 2
        sheet.save(update_fields=["revision"])
        record_event(
            actor=analyst,
            obj=entry,
            action="worksheet.entry_recorded",
            after=services._entry_snapshot(entry),
            reason="Pre-upgrade note",
        )

    def submit(locked):
        locked.state = "submitted"
        locked.submission = {
            "entries": [
                {
                    **services._entry_snapshot(entry),
                    "id": entry.pk,
                    "recorded_at": entry.recorded_at.isoformat(),
                }
            ],
            "checklist": snapshot(item),
            "sample": test.sample.reference,
            "linked_test": source.record,
        }

    return sign_transition(
        actor=analyst,
        pin=PIN,
        obj=sheet,
        expected_revision=2,
        meaning="worksheet_submitted",
        reason="Pre-upgrade submission",
        permission="analyst",
        apply=submit,
    )


@pytest.mark.django_db(transaction=True)
def test_existing_approvals_and_submissions_remain_reviewable_without_opt_in(integrated):
    test = assign(integrated)
    executor = MigrationExecutor(connection)
    leaves = executor.loader.graph.leaf_nodes()
    try:
        old = executor.migrate([("worksheets", "0004_entry_references")])
        sheet = old_submission(old.apps, integrated, test)
        before = list(
            ElectronicSignature.objects.filter(object_type__startswith="worksheets.")
            .order_by("pk")
            .values()
        )
        audit = list(AuditEvent.objects.filter(object_type__startswith="worksheets.").values())
        assert len(before) == 2
        assert "allow_reading" not in before[0]["content"]
        assert "allow_reading" not in before[1]["content"]["submission"]["checklist"]
    finally:
        MigrationExecutor(connection).migrate(leaves)

    upgraded = Worksheet.objects.get(pk=sheet.pk)
    assert not upgraded.checklist.allow_reading
    assert services._content(upgraded) == sheet.submission
    reviewed = signed(upgraded, "review", integrated["people"]["reviewer"])
    assert reviewed.submission == sheet.submission
    with pytest.raises(ValidationError, match="reading option"):
        enter(reviewed)
    assert not test.observations.exists()
    assert (
        list(
            ElectronicSignature.objects.filter(pk__in=[row["id"] for row in before])
            .order_by("pk")
            .values()
        )
        == before
    )
    assert list(AuditEvent.objects.filter(pk__in=[row["id"] for row in audit]).values()) == audit
    # An older worker inserting a draft after the upgrade defaults to no permission.
    item = old.apps.get_model("worksheets", "Checklist").objects.create(
        method_id=integrated["method"].pk,
        method_hash=integrated["method"].approved_hash,
        version=2,
        steps=["Check the record number"],
        created_by_id=upgraded.created_by_id,
    )
    assert not Checklist.objects.get(pk=item.pk).allow_reading
