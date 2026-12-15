"""One in-house analytical test may be cited, never performed, by a guided worksheet."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from analytical import services as testing
from analytical.models import AnalyticalTest, Observation
from catalog import services as catalog
from catalog.models import MethodRevision
from core import services as signing
from core.models import AuditEvent, ElectronicSignature, PINCredential
from laboratory import services as laboratory
from laboratory.models import ResourceUse
from laboratory.tests.helpers import make_reagent, make_sample, run_interleaved
from quality.models import Lot
from tests import test_supplier_reliance as supplier
from tests.test_contract_laboratory_journey import approved_laboratory, report
from tests.test_integrated_journey import PIN, approve, assign_and_sample, dispose
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from tests.test_requirement_replacement import new_specification_version, replace
from tests.test_requirement_replacement import world as world  # noqa: F401
from tests.test_review_qualification import qualify
from worksheets import links, services
from worksheets.models import Worksheet
from worksheets.tests.test_services import (
    add,
    authorize,
    draft,
    ready_equipment,
    sign,
    signatures,
    start,
)

pytestmark = pytest.mark.django_db(transaction=True)


def new_version(data, *, checks=False, **options):
    method = catalog.new_method_revision(
        actor=data["people"]["author"],
        method=data["method"].method,
        technique="Inspection",
        document_ref="SYN-REFERENCE v2",
        suitability_kind="validation",
        suitability_ref="SYN-EVIDENCE v2",
        effective_from=timezone.now(),
        effective_until=timezone.now() + timedelta(days=400),
        requires_batch=checks,
        reason="Synthetic reference revision",
        **options,
    )
    if checks:
        catalog.add_qc_check(
            actor=data["people"]["author"],
            revision=method,
            code="control",
            name="Synthetic control",
            unit="%",
            lower_limit=Decimal("90"),
            upper_limit=Decimal("110"),
            reason="Synthetic reference check",
        )
    data["method"] = approve(method, data["people"]["approver"])


def assign(data):
    sample = assign_and_sample(data)
    (test,), holds = testing.assign_tests(
        actor=data["people"]["analyst"], sample=sample, reason="Synthetic assigned test"
    )
    assert not holds
    return test


def checklist(data):
    return authorize(data, draft(data, steps="Verify the document identifier"))


def open_sheet(data, test, item, **kwargs):
    kwargs.setdefault("source_token", links.read(test.pk, item).token)
    return start(data, item, test=test, **kwargs)


def record(sheet, **kwargs):
    kwargs.setdefault("source_token", services.linked_source(sheet).token)
    result = add(sheet, 1, **kwargs)
    sheet.refresh_from_db()
    return result


def signed(sheet, action, actor=None, **kwargs):
    kwargs.setdefault("source_token", services.linked_source(sheet).token)
    return sign(sheet, action, actor, **kwargs)


def batch_for(data, test):
    analyst = data["people"]["analyst"]
    batch = testing.create_batch(
        actor=analyst, number="SYN-BA-1", method_code=test.spec.method.code, reason="Reference"
    )
    testing.assign_to_batch(actor=analyst, test=test, batch=batch, reason="Reference")
    test.refresh_from_db()
    return batch


def qc(data, batch, value, prior=None):
    args = dict(
        actor=data["people"]["analyst"],
        value=Decimal(value),
        raw_reference="SYN-QC-REFERENCE",
        reason="Synthetic check",
    )
    if prior:
        return testing.correct_qc(**args, qc_result=prior)
    return testing.record_qc(**args, batch=batch, check_code="control")


def test_linked_signed_history_does_not_change_the_test_or_lot(integrated):
    data = integrated
    test = assign(data)
    item = checklist(data)
    before = AnalyticalTest.objects.values().get(pk=test.pk)
    lot = Lot.objects.values().get(pk=test.lot_id)
    sheet = open_sheet(data, test, item)
    assert sheet.sample_id == test.sample_id and sheet.test_id == test.pk
    entry = record(sheet, deviation="Synthetic gap", deviation_reason="Earlier label")
    assert entry.eligibility["linked_test"]["batch"]["status"] == "not required"
    submitted = signed(sheet, "submit")
    citation = submitted.submission["linked_test"]
    assert citation["id"] == test.pk and citation["method_id"] == data["method"].pk
    assert citation["conforms"] is None and not citation["reportable"]
    assert citation["requirement_hash"] == test.requirement_hash != citation["assignment_hash"]
    reviewed = signed(submitted, "review", data["people"]["reviewer"])
    assert (
        reviewed.submission
        == submitted.submission
        == signatures(sheet).first().content["submission"]
    )
    assert reviewed.review_evidence["linked_test"] == citation
    assert AnalyticalTest.objects.values().get(pk=test.pk) == before
    assert Lot.objects.values().get(pk=test.lot_id) == lot
    assert not Observation.objects.exists()
    assert not ElectronicSignature.objects.filter(object_type=test._meta.label_lower).exists()


def test_preparatory_notes_keep_missing_qc_and_require_passing_checks(integrated):
    data = integrated
    new_version(data, checks=True)
    test = assign(data)
    item = checklist(data)
    sheet = open_sheet(data, test, item)
    entry = record(sheet)
    assert "batch is required" in entry.eligibility["linked_test"]["preparation"]
    with pytest.raises(ValidationError, match="batch is required"):
        signed(sheet, "submit")
    batch = batch_for(data, test)
    with pytest.raises(ValidationError, match="incomplete"):
        signed(sheet, "submit")
    failed = qc(data, batch, "77.10")
    with pytest.raises(ValidationError, match="QC failed"):
        signed(sheet, "submit")
    with pytest.raises(ValidationError, match="QC failed"):
        open_sheet(data, test, item)
    fixed = qc(data, batch, "99.70", failed)
    result = signed(sheet, "submit")
    citation = result.submission["linked_test"]
    assert citation["batch"]["status"] == "passed"
    assert citation["batch"]["checks"][0]["result"] == fixed.pk
    assert citation["batch"]["checks"][0]["value"] == "99.70"
    assert result.submission["entries"][0]["eligibility"] == entry.eligibility


def submit_native(data, test, *, value="100.20", who="analyst"):
    actor = data["people"][who]
    testing.record_observation(
        actor=actor, test=test, value=Decimal(value), raw_reference="SYN-SOURCE", reason="Recorded"
    )
    test.refresh_from_db()
    return testing.submit_test(
        actor=actor, test=test, expected_revision=test.revision, reason="Submit reference"
    )


def method_for(data, test):
    data["method"] = MethodRevision.objects.get(
        method__code=test.spec.method.code, version=test.spec.method.revision
    )


def test_matching_identity_requires_both_sample_and_approved_method_and_is_immutable(integrated):
    data = integrated
    people = data["people"]
    old = checklist(data)
    new_version(data)
    test = assign(data)
    item = checklist(data)
    other = make_sample({**people, "quality": people["author"]})
    assert other.lot_id != test.lot_id
    with pytest.raises(ValidationError, match="approved checklist"):
        start(data, test=test)
    with pytest.raises(ValidationError, match="approved method version"):
        open_sheet(data, test, old)
    with pytest.raises(ValidationError, match="own sample"):
        open_sheet(data, test, item, sample=other)
    with pytest.raises(ValidationError, match="changed"):
        start(data, item, test=test)
    with pytest.raises(PermissionDenied):
        open_sheet(data, test, item, actor=people["reviewer"])
    with pytest.raises(ValidationError, match="current qualification"):
        open_sheet(data, test, item, actor=people["receiver"])
    assert not Worksheet.objects.exists()
    for choice, sample in ((None, test.sample), (old, test.sample), (item, other), (item, None)):
        with pytest.raises(DatabaseError), transaction.atomic():
            Worksheet.objects.create(
                checklist=choice,
                sample=sample,
                test=test,
                created_by=people["analyst"],
                title="Bad",
            )
    sheet = open_sheet(data, test, item)
    with pytest.raises(DatabaseError), transaction.atomic():
        Worksheet.objects.filter(pk=sheet.pk).update(test=None, revision=sheet.revision + 1)
    free = start(data, item, sample=test.sample)
    with pytest.raises(DatabaseError), transaction.atomic():
        Worksheet.objects.filter(pk=free.pk).update(test=test, revision=free.revision + 1)


def test_frozen_hashes_and_unique_assigned_line_are_verified(integrated, monkeypatch):
    test = assign(integrated)
    item = checklist(integrated)
    assignment = links.sampling.current_assignment(test.lot)
    assert not links._assignment_refusal(test, item, assignment)
    original = assignment.payload["tests"][0]
    for changed, expected in (
        (dict(original["method"], revision_id=item.method_id + 1), links.METHOD),
        (dict(original["method"], approved_hash="0" * 64), links.METHOD),
    ):
        assignment.payload["tests"] = [dict(original, method=changed)]
        assignment.payload_hash = catalog.digest(assignment.payload)
        assert links._assignment_refusal(test, item, assignment) == expected
    for lines in ([original, original], []):
        assignment.payload["tests"] = lines
        assignment.payload_hash = catalog.digest(assignment.payload)
        assert links._assignment_refusal(test, item, assignment) == links.REQUIREMENT
    bad = test.requirement_hash[::-1]
    monkeypatch.setattr(test, "requirement_hash", bad)
    monkeypatch.setattr(links, "_test", lambda pk, lock: test)
    with pytest.raises(ValidationError, match="assigned requirement"):
        open_sheet(integrated, test, item)


def test_only_equivalent_work_survives_replacement_and_needs_a_fresh_preview(world):
    old = world["tests"]["assay"]
    same = world["tests"]["identity"]
    method_for(world, old)
    item = checklist(world)
    a = open_sheet(world, old, item)
    b = open_sheet(world, same, item)
    record(a)
    record(b)
    before = services.linked_source(b)
    new_specification_version(world)
    replace(world)
    with pytest.raises(ValidationError, match="superseded"):
        signed(a, "submit")
    assert signed(a, "cancel").submission["linked_test"]["state"] == "superseded"
    with pytest.raises(ValidationError, match="changed"):
        signed(b, "submit", source_token=before.token)
    now = signed(b, "submit").submission["linked_test"]
    assert now["requirement_hash"] == before.record["requirement_hash"]
    assert now["assignment_hash"] != before.record["assignment_hash"]
    assert now["assignment"] != before.record["assignment"]


def test_contract_report_blocks_an_existing_citation_and_new_links(integrated):
    data = integrated
    test = assign(data)
    item = checklist(data)
    sheet = open_sheet(data, test, item)
    original = record(sheet)
    laboratory, _ = approved_laboratory(data)
    report(data, test, laboratory_id=laboratory.pk)
    with pytest.raises(ValidationError, match="contract laboratory"):
        open_sheet(data, test, item)
    with pytest.raises(ValidationError, match="contract laboratory"):
        record(sheet, replaces=original.pk, note="Change", correction_reason="Spelling")
    with pytest.raises(ValidationError, match="contract laboratory"):
        signed(sheet, "submit")
    assert "contract laboratory" in signed(sheet, "cancel").submission["linked_test"]["blocked"]


def test_supplier_proposal_ends_linked_work_and_acceptance_cannot_be_bypassed(django_user_model):
    data = supplier.build_reliance_world(django_user_model)
    supplier.qualify(data)
    certificate = supplier.certify(data, supplier.fully_stated(), lot=data["lot"])
    test = supplier.sampled_tests(data)["assay"]
    method_for(data, test)
    item = checklist(data)
    sheet = open_sheet(data, test, item)
    record(sheet)
    proposal = supplier.propose(data, certificate)
    with pytest.raises(ValidationError, match="supplier's result"):
        signed(sheet, "submit")
    supplier.accept(data, proposal)
    with pytest.raises(ValidationError, match="supplier's result"):
        open_sheet(data, test, item)
    assert "supplier's result" in signed(sheet, "cancel").submission["linked_test"]["blocked"]


def test_workflow_rechecks_holding_time_and_does_not_start_the_test(integrated, monkeypatch):
    new_version(integrated, holding_hours=1, holding_condition="Synthetic holding condition")
    test = assign(integrated)
    item = checklist(integrated)
    sheet = open_sheet(integrated, test, item)
    record(sheet)
    preview = services.linked_source(sheet)
    after = timezone.now() + timedelta(hours=2)
    monkeypatch.setattr(timezone, "now", lambda: after)
    with pytest.raises(ValidationError, match="changed"):
        signed(sheet, "submit", source_token=preview.token)
    with pytest.raises(ValidationError, match="holding time"):
        signed(sheet, "submit")
    with pytest.raises(ValidationError, match="holding time"):
        open_sheet(integrated, test, item)
    assert not Observation.objects.exists()
    assert "holding time" in signed(sheet, "cancel").submission["linked_test"]["blocked"]


def test_qc_correction_racing_review_keeps_submission_and_allows_return(integrated, monkeypatch):
    data = integrated
    reviewer = data["people"]["reviewer"]
    new_version(data, checks=True)
    test = assign(data)
    batch = batch_for(data, test)
    passed = qc(data, batch, "100.00")
    sheet = open_sheet(data, test, checklist(data))
    record(sheet)
    submitted = signed(sheet, "submit")
    before = services.linked_source(submitted).token
    race = run_interleaved(
        monkeypatch,
        testing,
        "record_event",
        lambda: qc(data, batch, "72.10", passed),
        lambda: signed(submitted, "review", reviewer, source_token=before),
    )
    status, checks = batch.qc_status()
    assert status == "failed" and checks[0]["result"] == race["first"]
    assert checks[0]["conforms"] is False
    assert isinstance(race["second"], ValidationError)
    assert links.STALE in race["second"].messages
    assert signatures(submitted).count() == 1
    with pytest.raises(ValidationError, match="QC failed"):
        signed(submitted, "review", reviewer)
    returned = signed(submitted, "return", reviewer)
    assert returned.submission == submitted.submission
    assert returned.submission["linked_test"]["batch"]["status"] == "passed"
    assert returned.review_evidence["linked_test"]["batch"]["status"] == "failed"
    batch.refresh_from_db()
    testing.reject_batch(
        actor=reviewer,
        pin=PIN,
        batch=batch,
        expected_revision=batch.revision,
        reason="Rejected reference",
    )
    assert not services.linked_worksheets(AnalyticalTest.objects.exclude(pk=test.pk).get())
    with pytest.raises(ValidationError, match="invalidated"):
        signed(returned, "submit")
    cancelled = signed(returned, "cancel")
    assert cancelled.submission["linked_test"]["state"] == "invalidated"
    assert signatures(submitted).first().content["submission"] == submitted.submission


def test_changed_batch_reference_stops_an_entry_before_resources_are_used(integrated, monkeypatch):
    data = integrated
    new_version(data, checks=True)
    test = assign(data)
    sheet = open_sheet(data, test, checklist(data))
    before = services.linked_source(sheet)
    batch = batch_for(data, test)
    equipment = ready_equipment(data["people"])
    prior = AuditEvent.objects.count()
    with pytest.raises(ValidationError, match="changed"):
        record(sheet, source_token=before.token, equipment_ids=[equipment.pk])
    assert not ResourceUse.objects.exists() and not sheet.entries.exists()
    assert AuditEvent.objects.count() == prior
    entry = record(sheet, equipment_ids=[equipment.pk])
    assert "incomplete" in entry.eligibility["linked_test"]["preparation"]
    current_use = ResourceUse.objects.values().get()
    assert current_use["context_type"] == "worksheets.worksheet"
    qc(data, batch, "100.00")
    changed = record(
        sheet, replaces=entry.pk, correction_reason="Reference", note="Corrected reference"
    )
    assert changed.eligibility == entry.eligibility
    assert ResourceUse.objects.values().get() == current_use
    full = AnalyticalTest.objects.select_related("batch", "lot").get(pk=test.pk)
    monkeypatch.setattr(links, "_test", lambda pk, lock: full)
    full.batch.method_hash = "0" * 64
    with pytest.raises(ValidationError, match="does not match"):
        signed(sheet, "submit")
    full.batch.method_hash = links.canonical_hash(full.batch.method)
    full.batch.state = "rejected"
    with pytest.raises(ValidationError, match="closed"):
        signed(sheet, "submit")


def test_native_submission_during_review_needs_recheck_and_excludes_new_authors(integrated):
    data = integrated
    people = data["people"]
    receiver = people["receiver"]
    receiver.groups.add(Group.objects.get(name="reviewer"))
    qualify(people, receiver, data["method"].method.code)
    test = assign(data)
    sheet = open_sheet(data, test, checklist(data))
    record(sheet)
    submitted = signed(sheet, "submit")
    assert not services.sign_refusal(receiver, submitted, "review")
    preview = services.linked_source(submitted).token
    failed, investigation = submit_native(data, test, value="92.00", who="receiver")
    assert failed.conforms is False and investigation
    reviewer = people["reviewer"]
    with pytest.raises(ValidationError, match="changed"):
        signed(submitted, "review", reviewer, source_token=preview)
    for action in ("review", "return"):
        with pytest.raises(ValidationError, match="Another reviewer"):
            signed(submitted, action, receiver)
        with pytest.raises(ValidationError, match="own worksheet"):
            signed(submitted, action, people["analyst"])
    reviewed = signed(submitted, "review", reviewer)
    assert reviewed.submission["linked_test"]["conforms"] is None
    assert reviewed.review_evidence["linked_test"]["conforms"] is False
    assert reviewed.review_evidence["linked_test"]["reportable"] == failed.reportable_display
    assert reviewed.review_evidence["linked_test"]["investigation"]["id"] == investigation.pk
    failed.refresh_from_db()
    investigation.refresh_from_db()
    assert failed.state == "submitted" and not investigation.outcome
    assert not signatures(failed).exists()


def test_qc_authors_including_earlier_corrections_cannot_review_or_return(integrated):
    data = integrated
    people = data["people"]
    new_version(data, checks=True)
    test = assign(data)
    batch = batch_for(data, test)
    old = qc(data, batch, "88.70")
    receiver = people["receiver"]
    qualify(people, receiver, data["method"].method.code)
    testing.correct_qc(
        actor=receiver,
        qc_result=old,
        value=Decimal("101.50"),
        raw_reference="SYN-QC",
        reason="Correction",
    )
    sheet = open_sheet(data, test, checklist(data), actor=receiver)
    record(sheet)
    submitted = signed(sheet, "submit")
    assert set(submitted.submission["linked_test"]["authors"]) == {
        people["analyst"].pk,
        receiver.pk,
    }
    for action in ("review", "return"):
        with pytest.raises(ValidationError, match="Another reviewer"):
            signed(submitted, action, people["analyst"])
    signed(submitted, "review", people["reviewer"])


def test_linked_signing_rechecks_qualifications_pin_and_replaced_checklist(integrated):
    data = integrated
    new_version(data, requires_review_qualification=True)
    people = data["people"]
    reviewer = people["reviewer"]
    test = assign(data)
    item = checklist(data)
    sheet = open_sheet(data, test, item)
    record(sheet)
    with pytest.raises(ValidationError, match="PIN was not accepted"):
        signed(sheet, "submit", pin="incorrect")
    assert PINCredential.objects.get(user=sheet.created_by).failures == 1
    assert not signatures(sheet).exists()
    submitted = signed(sheet, "submit")
    other = open_sheet(data, test, item)
    record(other)
    before = services.linked_source(other)
    checklist(data)
    with pytest.raises(ValidationError, match="newer|later"):
        signed(other, "submit", source_token=before.token)
    with pytest.raises(ValidationError, match="qualification to review"):
        signed(submitted, "review", reviewer)
    approval = qualify(people, reviewer, data["method"].method.code, work="review")
    assert not services.sign_refusal(reviewer, submitted, "review")
    laboratory.revoke_qualification(
        actor=people["approver"],
        pin=PIN,
        qualification=approval,
        expected_revision=approval.revision,
        reason="Access changed",
    )
    with pytest.raises(ValidationError, match="qualification to review"):
        signed(submitted, "review", reviewer)
    current = qualify(people, reviewer, data["method"].method.code, work="review")
    reviewed = signed(submitted, "review", reviewer)
    assert reviewed.review_evidence["qualification"] == current.pk
    assert reviewed.submission["linked_test"]["checklist"] == item.pk


def test_only_one_signature_if_the_same_linked_review_is_submitted_twice(integrated, monkeypatch):
    data = integrated
    test = assign(data)
    sheet = open_sheet(data, test, checklist(data))
    record(sheet)
    submitted = signed(sheet, "submit")
    preview = services.linked_source(submitted).token

    def decide():
        return signed(submitted, "review", data["people"]["reviewer"], source_token=preview)

    race = run_interleaved(monkeypatch, signing, "record_event", decide, decide)
    assert race["first"].state == "reviewed"
    assert isinstance(race["second"], ValidationError)
    assert signatures(sheet).count() == 2


def test_decision_stops_review_and_open_work_but_preserves_return_and_cancellation(integrated):
    data = integrated
    people = data["people"]
    test = assign(data)
    item = checklist(data)
    sheet = open_sheet(data, test, item)
    record(sheet)
    submitted = signed(sheet, "submit")
    working = open_sheet(data, test, item)
    native, _ = submit_native(data, test)
    with pytest.raises(ValidationError, match="open test"):
        open_sheet(data, test, item)
    record(working)
    reviewer = people["reviewer"]
    testing.review_test(
        actor=reviewer,
        pin=PIN,
        test=native,
        expected_revision=native.revision,
        reason="Independent review",
    )
    before = services.linked_source(submitted)
    assert not services.sign_refusal(reviewer, submitted, "review")
    with pytest.raises(ValidationError, match="already been reviewed"):
        signed(working, "submit")
    disposed = dispose(data, people["approver"])
    assert disposed.state == "released"
    with pytest.raises(ValidationError, match="changed"):
        signed(submitted, "review", reviewer, source_token=before.token)
    with pytest.raises(ValidationError, match="quarantine"):
        signed(submitted, "review", reviewer)
    assert signed(submitted, "return", reviewer).state == "returned"
    assert signed(working, "cancel").state == "cancelled"
    disposed.refresh_from_db()
    assert disposed.state == "released"


def test_rejection_racing_a_linked_step_creates_no_new_uses_and_holds_review(
    integrated, monkeypatch
):
    people = integrated["people"]

    def released(identifier):
        lot = make_reagent(people, identifier, release=False)
        return laboratory.release_reagent(
            actor=people["reviewer"],
            pin=PIN,
            reagent=lot,
            expected_revision=lot.revision,
            reason="Synthetic release",
        )

    existing = released("SYN-REFERENCE-1")
    selected = released("SYN-REFERENCE-2")
    equip = ready_equipment(people)
    test = assign(integrated)
    item = checklist(integrated)
    sheet = open_sheet(integrated, test, item)
    pending = open_sheet(integrated, test, item)
    testing.record_observation(
        actor=people["analyst"],
        test=test,
        value=Decimal("100.25"),
        raw_reference="SYN-SOURCE",
        reagent_ids=[existing.pk],
    )
    record(pending, equipment_ids=[equip.pk], reagent_ids=[selected.pk])
    submitted = signed(pending, "submit")
    before = list(ResourceUse.objects.order_by("pk").values())
    assert len(before) == 3
    step = services.linked_source(sheet)
    preview = services.linked_source(submitted)
    existing.refresh_from_db()
    race = run_interleaved(
        monkeypatch,
        signing,
        "record_event",
        lambda: laboratory.reject_used_reagent(
            actor=people["approver"],
            pin=PIN,
            reagent=existing,
            expected_revision=existing.revision,
            reason="Synthetic rejection",
        ),
        lambda: record(
            sheet, equipment_ids=[equip.pk], reagent_ids=[selected.pk], source_token=step.token
        ),
    )
    assert race["first"].state == "rejected"
    assert isinstance(race["second"], ValidationError)
    assert links.STALE in race["second"].messages
    assert not sheet.entries.exists()
    assert list(ResourceUse.objects.order_by("pk").values()) == before
    reviewer = people["reviewer"]
    with pytest.raises(ValidationError, match="changed"):
        signed(submitted, "review", reviewer, source_token=preview.token)
    with pytest.raises(ValidationError, match="rejected since"):
        signed(submitted, "review", reviewer)
    returned = signed(submitted, "return", reviewer)
    assert "rejected since" in returned.review_evidence["linked_test"]["blocked"]
    assert returned.submission == submitted.submission


def test_batch_assigned_while_waiting_for_the_test_forces_a_new_preview(integrated, monkeypatch):
    data = integrated
    new_version(data, checks=True)
    test = assign(data)
    sheet = open_sheet(data, test, checklist(data))
    first = record(sheet)
    batch = testing.create_batch(
        actor=sheet.created_by,
        number="SYN-LINK",
        method_code=test.spec.method.code,
        reason="Reference",
    )
    preview = services.linked_source(sheet)
    race = run_interleaved(
        monkeypatch,
        testing,
        "record_event",
        lambda: testing.assign_to_batch(
            actor=sheet.created_by, test=test, batch=batch, reason="Linked test"
        ),
        lambda: record(
            sheet,
            replaces=first.pk,
            note="Changed",
            correction_reason="Filed",
            source_token=preview.token,
        ),
    )
    assert race["first"].batch_id == batch.pk
    assert isinstance(race["second"], ValidationError) and links.STALE in race["second"].messages
    assert list(sheet.entries.all()) == [first]
    assert first.eligibility["linked_test"]["batch"]["status"] == "missing"
    assert services.linked_source(sheet).record["batch"]["status"] == "incomplete"


def test_new_method_never_retargets_a_link_or_strands_submitted_review(integrated):
    data = integrated
    test = assign(data)
    original = checklist(data)
    active = open_sheet(data, test, original)
    waiting = open_sheet(data, test, original)
    record(waiting)
    submitted = signed(waiting, "submit")
    preview = services.linked_source(active)
    new_version(data)
    newer = checklist(data)
    with pytest.raises(ValidationError, match="no longer in force"):
        record(active, source_token=preview.token)
    with pytest.raises(ValidationError, match="does not match"):
        open_sheet(data, test, newer)
    assert services.for_test(data["people"]["analyst"], test)[0] is None
    reviewed = signed(submitted, "review", data["people"]["reviewer"])
    assert reviewed.submission == submitted.submission
    assert reviewed.review_evidence["linked_test"]["method_id"] == original.method_id
    assert signed(active, "cancel").checklist_id == original.pk
