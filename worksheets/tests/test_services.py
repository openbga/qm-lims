"""Worksheets are evidence for review. They cannot perform or replace analytical tests."""

from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.urls import reverse
from django.utils import timezone

from catalog import services as catalog
from catalog.models import MethodRevision
from core import services as signing
from core.models import AuditEvent, ElectronicSignature, PINCredential
from laboratory import services as laboratory
from laboratory.models import ResourceUse
from laboratory.tests.helpers import (
    accept_new_calibration,
    make_equipment,
    make_reagent,
    run_interleaved,
)
from tests.test_integrated_journey import PIN, approve
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from tests.test_review_qualification import QUALIFIED_REVIEW, qualify
from tests.test_review_qualification import world as world  # noqa: F401
from worksheets import services
from worksheets.models import Checklist, Entry, Worksheet

pytestmark = pytest.mark.django_db(transaction=True)

STEPS = "Confirm the record identifier\nRecord the document location"


def draft(data, **changes):
    return services.create_checklist(
        **{
            "actor": data["people"]["analyst"],
            "method": data["method"],
            "steps": STEPS,
            "reason": "Synthetic site checklist",
            **changes,
        }
    )


def authorize(data, item=None, **changes):
    item = item or draft(data)
    return services.approve_checklist(
        **{
            "actor": data["people"]["approver"],
            "checklist": item,
            "expected_revision": item.revision,
            "pin": PIN,
            "reason": "Checked the document reference",
            **changes,
        }
    )


def start(data, checklist=None, **changes):
    return services.create_worksheet(
        **{
            "actor": data["people"]["analyst"],
            "title": "Synthetic record check",
            "reason": "Document development",
            "checklist": checklist,
            **changes,
        }
    )


def add(sheet, number, **changes):
    return services.record_entry(
        **{
            "actor": sheet.created_by,
            "worksheet": sheet,
            "expected_revision": sheet.revision,
            "number": number,
            "note": f"Recorded note {number}",
            **changes,
        }
    )


def sign(sheet, action, actor=None, **changes):
    return services.sign_worksheet(
        **{
            "actor": actor or sheet.created_by,
            "worksheet": sheet,
            "expected_revision": sheet.revision,
            "action": action,
            "pin": PIN,
            "reason": "Checked the supplemental evidence",
            **changes,
        }
    )


def signatures(obj):
    return ElectronicSignature.objects.filter(
        object_type=obj._meta.label_lower, object_id=str(obj.pk)
    ).order_by("revision")


def test_template_is_approved_independently_and_the_method_is_untouched(integrated):
    data = integrated
    people = data["people"]
    method = data["method"]
    before = MethodRevision.objects.values().get(pk=method.pk)
    with pytest.raises(PermissionDenied):
        draft(data, actor=people["reviewer"])
    for steps in (" ", "x" * 201, "one\n" * 101):
        with pytest.raises(ValidationError, match="steps"):
            draft(data, steps=steps)
    item = draft(data)
    assert item.version == 1 and item.steps == STEPS.splitlines()
    assert not services.available().exists()
    with pytest.raises(ValidationError, match="not been approved"):
        start(data, item)
    with pytest.raises(ValidationError, match="Another quality"):
        authorize(data, item, actor=people["analyst"])
    with pytest.raises(PermissionDenied):
        authorize(data, item, actor=people["reviewer"])
    with pytest.raises(ValidationError, match="Record changed"):
        authorize(data, item, expected_revision=item.revision + 1)
    with pytest.raises(ValidationError, match="PIN was not accepted"):
        authorize(data, item, pin="incorrect")
    assert PINCredential.objects.get(user=people["approver"]).failures == 1
    assert not signatures(item).exists()
    approved = authorize(data, item)
    assert approved.approved_at and approved.revision == 2
    signature = signatures(item).get()
    assert signature.content["method"] == method.pk
    assert signature.content["method_hash"] == method.approved_hash
    assert signature.content["steps"] == item.steps
    assert list(services.available()) == [approved]
    assert MethodRevision.objects.values().get(pk=method.pk) == before


def test_guided_work_requires_every_step_once_and_keeps_the_original(integrated):
    people = integrated["people"]
    checklist = authorize(integrated)
    sheet = start(integrated, checklist)
    with pytest.raises(ValidationError, match="in order"):
        add(sheet, 2)
    with pytest.raises(ValidationError, match="both"):
        add(sheet, 1, deviation="Identifier differs")
    with pytest.raises(ValidationError, match="Only the analyst"):
        add(sheet, 1, actor=people["receiver"])
    first = add(sheet, 1, deviation="Old label", deviation_reason="File moved")
    assert first.eligibility["qualification"] == integrated["qualification"].pk
    with pytest.raises(ValidationError, match="worksheet changed"):
        add(sheet, 2)
    sheet.refresh_from_db()
    with pytest.raises(ValidationError, match="every checklist step"):
        sign(sheet, "submit")
    with pytest.raises(ValidationError, match="reason"):
        add(sheet, 1, replaces=first.pk, note="Corrected")
    correction = add(sheet, 1, replaces=first.pk, note="Corrected", correction_reason="Spelling")
    assert correction.eligibility == first.eligibility
    sheet.refresh_from_db()
    with pytest.raises(ValidationError, match="current entry"):
        add(sheet, 1, replaces=first.pk, note="Another correction", correction_reason="Spelling")
    second = add(sheet, 2)
    sheet.refresh_from_db()
    with pytest.raises(ValidationError, match="All checklist steps"):
        add(sheet, 3)
    assert list(services.current(sheet)) == [correction, second]
    submitted = sign(sheet, "submit")
    frozen = submitted.submission
    assert [r["id"] for r in frozen["entries"]] == [first.pk, correction.pk, second.pk]
    assert frozen["entries"][0]["deviation_reason"] == "File moved"
    assert frozen["checklist"]["steps"] == checklist.steps
    with pytest.raises(ValidationError, match="no longer open"):
        add(submitted, 2, replaces=second.pk, correction_reason="Spelling")
    with pytest.raises(ValidationError, match="your own"):
        sign(submitted, "review", people["analyst"])
    with pytest.raises(ValidationError, match="your own"):
        sign(submitted, "return", people["analyst"])
    returned = sign(submitted, "return", people["reviewer"], reason="Clarify the location")
    with pytest.raises(ValidationError, match="Change the returned"):
        sign(returned, "submit")
    add(returned, 2, note="Archive A", replaces=second.pk, correction_reason="More detail")
    returned.refresh_from_db()
    submitted = sign(returned, "submit")
    reviewed = sign(submitted, "review", people["reviewer"])
    assert reviewed.state == "reviewed"
    assert reviewed.submission != frozen
    assert len(reviewed.submission["entries"]) == 4
    trail = list(signatures(sheet))
    assert trail[0].content["submission"] == trail[1].content["submission"] == frozen
    assert trail[-1].content["submission"] == reviewed.submission
    assert [s.meaning for s in trail] == [
        "worksheet_submitted",
        "worksheet_returned",
        "worksheet_submitted",
        "worksheet_reviewed",
    ]
    assert [s.signer for s in trail] == [people["analyst"], people["reviewer"]] * 2
    assert all(s.audit_event.after == s.content for s in trail)
    history = AuditEvent.objects.get(
        action="worksheet.entry_corrected", object_id=str(correction.pk)
    )
    assert history.reason == "Spelling" and history.before["note"] == first.note
    assert history.after["replaces"] == first.pk


def test_superseded_checklist_blocks_new_work_but_preserves_review(integrated):
    data = integrated
    old = authorize(data, draft(data, steps="Confirm identifier"))
    active = start(data, old)
    complete = start(data, old)
    add(complete, 1)
    complete.refresh_from_db()
    submitted = sign(complete, "submit")
    earlier = draft(data)
    newer = authorize(data)
    assert newer.version == 3 and list(services.available()) == [newer]
    with pytest.raises(ValidationError, match="later checklist"):
        authorize(data, earlier)
    with pytest.raises(ValidationError, match="later checklist"):
        start(data, old)
    with pytest.raises(ValidationError, match="later checklist"):
        add(active, 1)
    assert sign(active, "cancel").state == "cancelled"
    reviewed = sign(submitted, "review", data["people"]["reviewer"])
    assert reviewed.submission["checklist"]["version"] == 1


def test_method_replacement_blocks_the_old_version(integrated):
    data = integrated
    old = authorize(data)
    active = start(data, old)
    newer = catalog.new_method_revision(
        actor=data["people"]["author"],
        method=data["method"].method,
        technique="Inspection",
        document_ref="SYN-DOC v2",
        suitability_kind="validation",
        suitability_ref="SYN-VAL v2",
        effective_from=timezone.now(),
        effective_until=timezone.now() + timedelta(days=400),
        reason="New controlled document",
    )
    with pytest.raises(ValidationError, match="no longer in force"):
        draft(data, method=newer)
    approved = approve(newer, data["people"]["approver"])
    with pytest.raises(ValidationError, match="no longer in force"):
        draft(data)
    with pytest.raises(ValidationError, match="no longer in force"):
        add(active, 1)
    assert not services.available().exists()
    assert draft(data, method=approved).version == 1


def ready_equipment(people):
    equip = laboratory.register_equipment(
        actor=people["analyst"],
        asset_id="SYN-AVAILABLE",
        description="Synthetic asset",
        category="instrument",
        location="Room A",
        requires_qualification=False,
        reason="Synthetic register",
    )
    calibration = accept_new_calibration(people, equip, accept=False)
    laboratory.accept_calibration(
        actor=people["reviewer"],
        pin=PIN,
        calibration=calibration,
        expected_revision=calibration.revision,
        reason="Checked",
    )
    return equip


def test_resource_refusals_are_audited_and_corrections_do_not_repeat_resource_use(integrated):
    people = integrated["people"]
    sheet = start(integrated, authorize(integrated))
    unavailable = make_equipment(people, ready=False)
    with pytest.raises(ValidationError):
        add(sheet, 1, equipment_ids=[unavailable.pk])
    assert not Entry.objects.exists() and not ResourceUse.objects.exists()
    refusal = AuditEvent.objects.get(action="resource.use_blocked")
    assert refusal.after["context"] == f"worksheets.worksheet:{sheet.pk}"
    equip = ready_equipment(people)
    entry = add(sheet, 1, equipment_ids=[equip.pk])
    use = ResourceUse.objects.get()
    assert use.context_id == str(sheet.pk)
    assert entry.eligibility["equipment"][0]["use"] == use.pk
    sheet.refresh_from_db()
    with pytest.raises(ValidationError, match="originally"):
        add(sheet, 1, replaces=entry.pk, equipment_ids=[equip.pk], correction_reason="Changed")
    add(sheet, 1, replaces=entry.pk, note="Updated note", correction_reason="Correct wording")
    assert ResourceUse.objects.count() == 1


def test_failed_entry_audit_rolls_back_the_step_revision_and_resource_use(integrated, monkeypatch):
    sheet = start(integrated, authorize(integrated))
    equipment = ready_equipment(integrated["people"])
    before = AuditEvent.objects.count()

    def fail(**kwargs):
        assert ResourceUse.objects.count() == 1
        assert Entry.objects.count() == 1
        raise RuntimeError("Synthetic audit failure")

    with monkeypatch.context() as patch:
        patch.setattr(services, "record_event", fail)
        with pytest.raises(RuntimeError, match="audit failure"):
            add(sheet, 1, equipment_ids=[equipment.pk])
    sheet.refresh_from_db()
    assert sheet.revision == 1 and not sheet.entries.exists()
    assert not ResourceUse.objects.exists()
    assert AuditEvent.objects.count() == before
    saved = add(sheet, 1, equipment_ids=[equipment.pk])
    assert saved.eligibility["equipment"][0]["use"] == ResourceUse.objects.get().pk


def test_revoked_qualification_blocks_guided_work_without_hiding_prior_entries(integrated):
    data = integrated
    checklist = authorize(data)
    sheet = start(data, checklist)
    first = add(sheet, 1)
    sheet.refresh_from_db()
    qualification = data["qualification"]
    laboratory.revoke_qualification(
        actor=data["people"]["approver"],
        pin=PIN,
        qualification=qualification,
        expected_revision=qualification.revision,
        reason="Synthetic revocation",
    )
    with pytest.raises(ValidationError, match="current qualification"):
        add(sheet, 2)
    with pytest.raises(ValidationError, match="current qualification"):
        start(data, checklist)
    with pytest.raises(ValidationError, match="current qualification"):
        add(sheet, 1, replaces=first.pk, correction_reason="Correction")
    cancelled = sign(sheet, "cancel")
    assert cancelled.submission["entries"][0]["id"] == first.pk
    assert list(services.current(sheet)) == [first]


def test_review_checks_the_approved_method_version_and_freezes_qualification(world):
    people = world["people"]
    world["method"] = MethodRevision.objects.get(method__code=QUALIFIED_REVIEW)
    sheet = start(world, authorize(world, draft(world, steps="Confirm source record")))
    add(sheet, 1)
    sheet.refresh_from_db()
    submitted = sign(sheet, "submit")
    for action in ("review", "return"):
        with pytest.raises(ValidationError, match="qualification to review"):
            sign(submitted, action, people["reviewer"])
    qualification = qualify(people, people["reviewer"], QUALIFIED_REVIEW, work="review")
    reviewed = sign(submitted, "review", people["reviewer"])
    assert reviewed.review_evidence["qualification"] == qualification.pk
    assert signatures(sheet).last().content["review_evidence"] == reviewed.review_evidence


def test_free_form_invalid_steps_and_duplicate_corrections_are_refused(integrated):
    sheet = start(integrated)
    assert sheet.sample_id is None and sheet.checklist_id is None
    with pytest.raises(ValidationError, match="an entry"):
        sign(sheet, "submit")
    with pytest.raises(ValidationError, match="resource use"):
        add(sheet, 1, equipment_ids=[1])
    with pytest.raises(ValidationError, match="note"):
        add(sheet, 1, note=" ")
    with pytest.raises(ValidationError, match="in order"):
        add(sheet, 2)
    entry = add(sheet, 1)
    assert entry.eligibility == {}
    other = start(integrated)
    with pytest.raises(ValidationError, match="current entry"):
        add(other, 1, replaces=entry.pk, correction_reason="Wrong worksheet")
    sheet.refresh_from_db()
    with pytest.raises(ValidationError, match="changes nothing"):
        add(sheet, 1, replaces=entry.pk, correction_reason="No change")
    with pytest.raises(PermissionDenied):
        sign(sheet, "submit", integrated["people"]["author"])
    submitted = sign(sheet, "submit")
    reviewed = sign(submitted, "review", integrated["people"]["reviewer"])
    assert reviewed.state == "reviewed" and reviewed.review_evidence == {}


def test_database_preserves_the_originals_and_guards_against_extra_entries(integrated):
    checklist = authorize(integrated)
    sheet = start(integrated, checklist)
    entry = add(sheet, 1)
    for record in (checklist, sheet, entry):
        with pytest.raises(DatabaseError), transaction.atomic():
            type(record).objects.filter(pk=record.pk).delete()
    with pytest.raises(DatabaseError), transaction.atomic():
        Checklist.objects.filter(pk=checklist.pk).update(steps=["Different"])
    with pytest.raises(DatabaseError), transaction.atomic():
        Entry.objects.filter(pk=entry.pk).update(note="Different")
    with pytest.raises(DatabaseError), transaction.atomic():
        Worksheet.objects.filter(pk=sheet.pk).update(title="Changed", revision=3)
    with pytest.raises(DatabaseError), transaction.atomic():
        Entry.objects.create(
            worksheet=sheet,
            number=3,
            worksheet_revision=3,
            note="Out of sequence",
            eligibility=entry.eligibility,
            recorded_by=entry.recorded_by,
        )
    sheet.refresh_from_db()
    closed = sign(sheet, "cancel")
    with pytest.raises(DatabaseError), transaction.atomic():
        Worksheet.objects.filter(pk=sheet.pk).update(
            state="open", submission={}, revision=closed.revision + 1
        )
    with pytest.raises(DatabaseError), transaction.atomic():
        Entry.objects.create(
            worksheet=sheet,
            number=2,
            worksheet_revision=closed.revision + 1,
            note="Late note",
            eligibility=entry.eligibility,
            recorded_by=entry.recorded_by,
        )


def test_concurrent_edits_are_rechecked_under_lock(integrated, monkeypatch):
    sheet = start(integrated)
    result = run_interleaved(
        monkeypatch, services, "record_event", lambda: add(sheet, 1), lambda: add(sheet, 1)
    )
    assert isinstance(result["first"], Entry)
    assert isinstance(result["second"], ValidationError)
    assert services.STALE in result["second"].messages
    assert sheet.entries.count() == 1


def test_failed_signature_rolls_back_atomically_and_pin_denial_survives(integrated, monkeypatch):
    sheet = start(integrated)
    add(sheet, 1)
    sheet.refresh_from_db()
    with pytest.raises(ValidationError, match="PIN was not accepted"):
        sign(sheet, "submit", pin="incorrect")
    assert PINCredential.objects.get(user=sheet.created_by).failures == 1
    assert AuditEvent.objects.filter(action="signature.denied", actor=sheet.created_by).exists()
    with pytest.raises(ValidationError, match="Record changed"):
        sign(sheet, "submit", expected_revision=1)

    def fail(**kwargs):
        raise RuntimeError("Synthetic audit failure")

    monkeypatch.setattr(signing, "record_event", fail)
    with pytest.raises(RuntimeError, match="audit failure"):
        sign(sheet, "submit")
    sheet.refresh_from_db()
    assert sheet.state == "open" and sheet.revision == 2 and sheet.submission == {}
    assert not signatures(sheet).exists()


def test_required_resources_and_held_stock_block_the_step_and_show_the_work(client, integrated):
    data = integrated
    people = data["people"]
    method = catalog.new_method_revision(
        actor=people["author"],
        method=data["method"].method,
        technique="Inspection",
        document_ref="SYN-DOC v2",
        suitability_kind="validation",
        suitability_ref="SYN-VAL v2",
        effective_from=timezone.now(),
        effective_until=timezone.now() + timedelta(days=400),
        requires_equipment=True,
        requires_reagent=True,
        reason="Resource references required",
    )
    method = approve(method, people["approver"])
    sheet = start(
        data, authorize(data, draft(data, method=method, steps="Record filing reference"))
    )
    equipment = ready_equipment(people)
    stock = make_reagent(people, name="Synthetic reference material", release=False)
    client.force_login(people["analyst"])
    fields = client.get(reverse("worksheets:entry", args=[sheet.pk])).context["form"].fields
    assert fields["equipment_ids"].required and fields["reagent_ids"].required
    with pytest.raises(ValidationError, match="equipment"):
        add(sheet, 1)
    with pytest.raises(ValidationError, match="reagent"):
        add(sheet, 1, equipment_ids=[equipment.pk])
    with pytest.raises(ValidationError):
        add(sheet, 1, equipment_ids=[equipment.pk], reagent_ids=[stock.pk])
    assert not Entry.objects.exists() and not ResourceUse.objects.exists()
    laboratory.release_reagent(
        actor=people["reviewer"],
        pin=PIN,
        reagent=stock,
        expected_revision=stock.revision,
        reason="Synthetic release",
    )
    entry = add(sheet, 1, equipment_ids=[equipment.pk], reagent_ids=[stock.pk])
    assert ResourceUse.objects.count() == 2
    assert entry.eligibility["reagents"][0]["id"] == stock.pk
    link = reverse("worksheets:detail", args=[sheet.pk])
    for route in (
        reverse("laboratory:use_list"),
        reverse("laboratory:equipment_detail", args=[equipment.pk]),
        reverse("laboratory:reagent_detail", args=[stock.pk]),
    ):
        assert link in client.get(route).content.decode()


def test_checklist_supersession_during_a_step_is_rechecked_under_lock(integrated, monkeypatch):
    sheet = start(integrated, authorize(integrated))
    next_version = draft(integrated)
    race = run_interleaved(
        monkeypatch,
        signing,
        "record_event",
        lambda: authorize(integrated, next_version),
        lambda: add(sheet, 1),
    )
    assert isinstance(race["first"], Checklist)
    assert isinstance(race["second"], ValidationError)
    assert services.REPLACED in race["second"].messages
    assert not sheet.entries.exists()
