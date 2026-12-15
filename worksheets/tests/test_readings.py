"""One direct observation after worksheet review, still governed by Testing."""

import json
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from accounts import services as accounts
from analytical import gates
from analytical import services as testing
from analytical.contracts import WorkRefused
from analytical.models import AnalyticalTest, Observation
from core.models import AuditEvent
from laboratory import services as laboratory
from laboratory.models import ResourceUse
from laboratory.tests.helpers import make_equipment, make_reagent, run_interleaved
from quality import services as quality
from quality.models import Lot
from tests import test_supplier_reliance as supplier
from tests.receipts import on_site_receipt
from tests.test_contract_laboratory_journey import approved_laboratory, report
from tests.test_integrated_journey import PIN, dispose
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from tests.test_lot_record_export import export, person, section, unpack
from tests.test_requirement_replacement import new_specification_version, replace
from tests.test_requirement_replacement import world as world  # noqa: F401
from worksheets import readings, services
from worksheets.models import ReadingOrigin, Worksheet
from worksheets.tests.test_links import (
    assign,
    batch_for,
    method_for,
    new_version,
    open_sheet,
    qc,
    record,
    signed,
)
from worksheets.tests.test_services import authorize, draft, ready_equipment, signatures, start

pytestmark = pytest.mark.django_db(transaction=True)


def approved(data, *, allow=True):
    return authorize(data, draft(data, steps="Check the label reference", allow_reading=allow))


def reviewed(data, test, item=None, **kwargs):
    sheet = open_sheet(data, test, item or approved(data))
    record(sheet, note="Checked SYN-LABEL-002", **kwargs)
    return signed(signed(sheet, "submit"), "review", data["people"]["reviewer"])


def reference(sheet):
    return readings.Reference(sheet.pk, readings.token(sheet, services.linked_source(sheet)))


def enter(sheet, **changes):
    if "worksheet" not in changes:
        changes["worksheet"] = reference(sheet)
    return testing.record_observation(
        **{
            "actor": sheet.created_by,
            "test": sheet.test,
            "value": Decimal("100.200"),
            "raw_reference": "SYN-ORIGINAL",
            **changes,
        }
    )


def test_approved_option_creates_only_a_native_observation_and_immutable_origin(integrated):
    test = assign(integrated)
    sheet = reviewed(integrated, test)
    assert signatures(sheet.checklist).get().content["allow_reading"] is True
    for signature in signatures(sheet):
        assert signature.content["submission"]["checklist"]["allow_reading"] is True
    frozen = Worksheet.objects.values().get(pk=sheet.pk)
    submitted = list(signatures(sheet).values())
    assert not Observation.objects.exists()

    original = enter(sheet)
    test.refresh_from_db()
    assert test.state == AnalyticalTest.State.OPEN and test.conforms is None
    assert not signatures(test).exists()
    assert original.value_text == "100.200" and original.eligibility["qualification"]
    assert original.test_id == test.pk and original.raw_reference == "SYN-ORIGINAL"
    origin = ReadingOrigin.objects.get()
    assert origin.worksheet_id == sheet.pk and origin.worksheet_revision == sheet.revision
    assert origin.observation_id == original.pk
    native = AuditEvent.objects.get(action="observation.recorded")
    assert native.after["worksheet"] == {"id": sheet.pk, "revision": sheet.revision}
    event = AuditEvent.objects.get(action="worksheet.reading_recorded")
    assert event.actor == native.actor == sheet.created_by
    assert event.object_type == origin._meta.label_lower and event.object_id == str(origin.pk)
    assert event.after["observation"] == original.pk and event.after["worksheet"] == sheet.pk
    with pytest.raises(ValidationError, match="already recorded"):
        enter(sheet)
    with pytest.raises(DatabaseError), transaction.atomic():
        ReadingOrigin.objects.update(worksheet_revision=1)
    with pytest.raises(DatabaseError), transaction.atomic():
        ReadingOrigin.objects.all().delete()

    correction = testing.correct_observation(
        actor=sheet.created_by,
        observation=original,
        raw_reference="SYN-CORRECTED",
        reason="Transcription",
        value=Decimal("100.21"),
    )
    assert correction.supersedes == original and ReadingOrigin.objects.get().observation == original
    test.refresh_from_db()
    test, issue = testing.submit_test(
        actor=sheet.created_by, test=test, expected_revision=test.revision, reason="Check result"
    )
    assert not issue and test.conforms and test.reportable_display == "100.21"
    args = dict(test=test, expected_revision=test.revision, pin=PIN, reason="Reviewed result")
    with pytest.raises(ValidationError, match="cannot review"):
        testing.review_test(actor=sheet.created_by, **args)
    result = testing.review_test(actor=integrated["people"]["reviewer"], **args)
    assert result.state == AnalyticalTest.State.REVIEWED and signatures(result).exists()
    assert Worksheet.objects.values().get(pk=sheet.pk) == frozen
    assert list(signatures(sheet).values()) == submitted


def test_only_explicit_independently_reviewed_preparation_by_this_analyst(integrated):
    people = integrated["people"]
    test = assign(integrated)
    with pytest.raises(ValidationError, match="whether"):
        draft(integrated, allow_reading="False")
    plain = reviewed(integrated, test, approved(integrated, allow=False))
    assert "allow_reading" not in plain.submission["checklist"]
    with pytest.raises(ValidationError, match="reading option"):
        enter(plain)
    item = approved(integrated)
    unlinked = start(integrated, item, sample=test.sample)
    with pytest.raises(ValidationError, match="reading option"):
        enter(unlinked, test=test, worksheet=readings.Reference(unlinked.pk, "x"))
    sheet = open_sheet(integrated, test, item)
    record(sheet)
    submitted = signed(sheet, "submit")
    for unsigned in (sheet, submitted):
        with pytest.raises(ValidationError, match="reviewed worksheet"):
            enter(unsigned)
    sheet = signed(submitted, "review", people["reviewer"])
    with pytest.raises(PermissionDenied):
        enter(sheet, actor=people["reviewer"])
    with pytest.raises(ValidationError, match="Only the analyst"):
        enter(sheet, actor=people["receiver"])
    another = reviewed(integrated, test, item)
    with pytest.raises(ValidationError, match="changed"):
        enter(sheet, worksheet=readings.Reference(sheet.pk, reference(another).token))
    for payload in (
        {"qualifier": "<"},
        {"readings": {"value": "12"}},
        {"inputs": {"other": "45"}},
        {"outcome": "conforms"},
        {"observed_text": "Do not parse 45"},
    ):
        with pytest.raises(ValidationError, match="by hand"):
            enter(sheet, **payload)
    approved(integrated)
    with pytest.raises(ValidationError, match="later checklist"):
        enter(sheet)
    assert not Observation.objects.exists() and not ReadingOrigin.objects.exists()


def test_no_retrospective_link_to_an_ordinary_or_corrected_observation(integrated):
    test = assign(integrated)
    sheet = reviewed(integrated, test)
    original = enter(sheet, worksheet=None)
    correction = testing.correct_observation(
        actor=sheet.created_by,
        observation=original,
        value=Decimal("101"),
        raw_reference="Synthetic original",
        reason="Transcription",
    )
    with pytest.raises(ValidationError, match="already recorded"):
        enter(sheet)
    for observed in (original, correction):
        with pytest.raises(DatabaseError), transaction.atomic():
            ReadingOrigin.objects.create(
                worksheet=sheet, worksheet_revision=sheet.revision, observation=observed
            )
    assert not ReadingOrigin.objects.exists()
    assert "worksheet" not in AuditEvent.objects.get(action="observation.recorded").after


@pytest.mark.parametrize("resource", ["equipment", "stock"])
def test_no_use_of_steps_that_already_record_equipment_or_stock(integrated, resource):
    test = assign(integrated)
    people = integrated["people"]
    if resource == "equipment":
        chosen = {"equipment_ids": [ready_equipment(people).pk]}
    else:
        stock = make_reagent(people, release=False)
        laboratory.release_reagent(
            actor=people["reviewer"],
            pin=PIN,
            reagent=stock,
            expected_revision=stock.revision,
            reason="Synthetic reference release",
        )
        chosen = {"reagent_ids": [stock.pk]}
    sheet = reviewed(integrated, test, **chosen)
    before = ResourceUse.objects.values().get()
    with pytest.raises(ValidationError, match="already record resource"):
        enter(sheet, **chosen)
    assert ResourceUse.objects.values().get() == before
    assert not Observation.objects.exists()
    new_version(integrated, requires_equipment=True)
    with pytest.raises(ValidationError, match="required resources"):
        draft(integrated, allow_reading=True)


def test_native_refusal_keeps_audit_and_creates_no_origin(integrated):
    test = assign(integrated)
    sheet = reviewed(integrated, test)
    equipment = make_equipment(integrated["people"], ready=False)
    with pytest.raises(WorkRefused):
        enter(sheet, equipment_ids=[equipment.pk])
    qualification = integrated["qualification"]
    laboratory.revoke_qualification(
        actor=integrated["people"]["approver"],
        pin=PIN,
        qualification=qualification,
        expected_revision=qualification.revision,
        reason="Synthetic update",
    )
    with pytest.raises(WorkRefused, match="current qualification"):
        enter(sheet)
    refused = AuditEvent.objects.filter(action="resource.use_blocked")
    assert refused.count() == 2
    for event in refused:
        assert event.after["context"] == f"analytical.analyticaltest:{test.pk}"
        assert event.actor == sheet.created_by
    assert not ResourceUse.objects.exists()
    assert not Observation.objects.exists() and not ReadingOrigin.objects.exists()


def test_origin_audit_failure_rolls_back_native_use_observation_and_both_revisions(
    integrated, monkeypatch
):
    test = assign(integrated)
    sheet = reviewed(integrated, test)
    equipment = ready_equipment(integrated["people"])
    lot = Lot.objects.get(pk=test.lot_id)
    before = AuditEvent.objects.count()

    def fail(**kwargs):
        assert ReadingOrigin.objects.count() == Observation.objects.count() == 1
        assert ResourceUse.objects.get().context_id == str(test.pk)
        assert AuditEvent.objects.filter(action="observation.recorded").exists()
        raise RuntimeError("Synthetic failure")

    with monkeypatch.context() as patch:
        patch.setattr(readings, "record_event", fail)
        with pytest.raises(RuntimeError, match="Synthetic failure"):
            enter(sheet, equipment_ids=[equipment.pk])
    assert not ResourceUse.objects.exists()
    assert not Observation.objects.exists() and not ReadingOrigin.objects.exists()
    assert Lot.objects.get(pk=lot.pk).revision == lot.revision
    assert AnalyticalTest.objects.get(pk=test.pk).revision == test.revision
    assert AuditEvent.objects.count() == before
    original = enter(sheet, equipment_ids=[equipment.pk])
    assert original.eligibility["equipment"][0]["use"] == ResourceUse.objects.get().pk


def test_failed_reading_is_submitted_as_out_of_specification_and_exported(
    integrated, django_user_model
):
    people = integrated["people"]
    people["auditor"] = person(django_user_model, "auditor", "auditor")
    test = assign(integrated)
    sheet = reviewed(integrated, test)
    original = enter(sheet, value=Decimal("72.50"))
    test.refresh_from_db()
    submitted, issue = testing.submit_test(
        actor=sheet.created_by, test=test, expected_revision=test.revision, reason="Submit failure"
    )
    assert not submitted.conforms and issue and gates.lot_blockers(integrated["lot"])
    with pytest.raises(ValidationError):
        dispose(integrated, people["approver"])
    _, _, files = unpack(export(integrated))
    package = json.loads(files["record.json"])
    [origin] = section(package, "worksheet_readings")["records"]
    assert origin["fields"]["worksheet"] == sheet.pk
    assert origin["fields"]["worksheet_revision"] == sheet.revision
    assert origin["fields"]["observation"] == original.pk
    assert any(
        row["fields"]["action"] == "worksheet.reading_recorded" for row in package["audit_trail"]
    )
    assert all(check["outcome"] == "intact" for check in package["checks"])

    unrelated = quality.receive_lot(
        actor=people["receiver"],
        number="SYN-UNRELATED",
        material=integrated["material"].name,
        rules=integrated["lot"].rules,
        reason="Separate receipt",
        receipt=on_site_receipt(),
    )
    _, _, others = unpack(export({**integrated, "lot": unrelated}))
    assert section(json.loads(others["record.json"]), "worksheet_readings") is None
    assert b"worksheet.reading_recorded" not in others["record.json"]
    assert original.raw_reference.encode() not in others["record.json"]


def test_holding_time_and_contract_results_still_block_recording(integrated, monkeypatch):
    new_version(integrated, holding_hours=1, holding_condition="Synthetic condition")
    test = assign(integrated)
    sheet = reviewed(integrated, test)
    later = timezone.now() + timedelta(hours=2)
    with monkeypatch.context() as patch:
        patch.setattr(timezone, "now", lambda: later)
        with pytest.raises(ValidationError, match="holding time"):
            enter(sheet)
    laboratory_record, _ = approved_laboratory(integrated)
    report(integrated, test, laboratory_id=laboratory_record.pk)
    with pytest.raises(ValidationError, match="contract laboratory"):
        enter(sheet)
    assert not ReadingOrigin.objects.exists()


def test_current_assignment_must_still_be_the_one_reviewed(world):
    test = world["tests"]["assay"]
    method_for(world, test)
    sheet = reviewed(world, test)
    preview = reference(sheet)
    old = sheet.review_evidence["linked_test"]
    new_specification_version(world, low="98", high="102")
    replace(world)
    current = services.linked_source(sheet).record
    assert old["assignment"] != current["assignment"]
    assert old["requirement_hash"] == current["requirement_hash"]
    for value in [preview, reference(sheet)]:
        with pytest.raises(ValidationError, match="changed after review"):
            enter(sheet, worksheet=value)
    # A later worksheet can cite the equivalent carry-over, but even a fresh
    # review cannot turn it into an exact match for the new assignment.
    carried = reviewed(world, test, sheet.checklist)
    with pytest.raises(ValidationError, match="earlier assignment"):
        enter(carried)
    assert not ReadingOrigin.objects.exists() and not Observation.objects.exists()


@pytest.mark.parametrize("first_linked,second_linked", [(True, True), (True, False), (False, True)])
def test_competing_entries_record_exactly_the_winner(
    integrated, monkeypatch, first_linked, second_linked
):
    test = assign(integrated)
    sheet = reviewed(integrated, test)
    ref = reference(sheet)
    race = run_interleaved(
        monkeypatch,
        testing,
        "record_event",
        lambda: enter(sheet, worksheet=ref if first_linked else None),
        lambda: enter(sheet, value=Decimal("78.10"), worksheet=ref if second_linked else None),
    )
    assert race["first"] == Observation.objects.get()
    assert isinstance(race["second"], ValidationError), race
    assert ReadingOrigin.objects.exists() == first_linked
    assert AuditEvent.objects.filter(action="observation.recorded").count() == 1


def test_check_correction_while_saving_rechecks_even_a_second_pass(integrated, monkeypatch):
    new_version(integrated, checks=True)
    test = assign(integrated)
    batch = batch_for(integrated, test)
    passed = qc(integrated, batch, "100.11")
    sheet = reviewed(integrated, test)
    preview = reference(sheet)
    race = run_interleaved(
        monkeypatch,
        testing,
        "record_event",
        lambda: qc(integrated, batch, "101.04", passed),
        lambda: enter(sheet, worksheet=preview),
    )
    status, rows = batch.qc_status()
    assert status == "passed" and rows[0]["result"] == race["first"]
    assert (
        isinstance(race["second"], ValidationError) and readings.CHANGED in race["second"].messages
    )
    with pytest.raises(ValidationError, match="changed after review"):
        enter(sheet)
    qc(integrated, batch, "76.10", race["first"])
    with pytest.raises(ValidationError, match="QC failed"):
        enter(sheet)
    assert not Observation.objects.exists() and not ReadingOrigin.objects.exists()


def test_role_is_checked_again_after_waiting_for_the_account(
    integrated, monkeypatch, django_user_model
):
    sheet = reviewed(integrated, assign(integrated))
    admin = django_user_model.objects.create_user(username="synthetic_admin")
    admin.groups.add(Group.objects.get_or_create(name="admin")[0])
    race = run_interleaved(
        monkeypatch,
        accounts,
        "record_event",
        lambda: accounts.assign_roles(
            actor=admin, user=sheet.created_by, roles=["auditor"], reason="Role change"
        ),
        lambda: enter(sheet),
    )
    assert race["first"] == sheet.created_by
    assert isinstance(race["second"], PermissionDenied), race
    assert not Observation.objects.exists() and not ReadingOrigin.objects.exists()


def test_unchanged_passing_batch_accepts_a_reading_without_changing_its_checks(integrated):
    new_version(integrated, checks=True)
    test = assign(integrated)
    batch = batch_for(integrated, test)
    passed = qc(integrated, batch, "100.11")
    sheet = reviewed(integrated, test)
    original = enter(sheet)
    assert ReadingOrigin.objects.get().observation == original
    status, rows = batch.qc_status()
    assert status == "passed" and rows[0]["result"] == passed


def test_supplier_proposal_blocks_a_previous_reviewed_sheet(django_user_model):
    data = supplier.build_reliance_world(django_user_model)
    supplier.qualify(data)
    certificate = supplier.certify(data, supplier.fully_stated(), lot=data["lot"])
    test = supplier.sampled_tests(data)["assay"]
    method_for(data, test)
    sheet = reviewed(data, test)
    proposal = supplier.propose(data, certificate)
    with pytest.raises(ValidationError, match="supplier's result"):
        enter(sheet)
    supplier.accept(data, proposal)
    with pytest.raises(ValidationError, match="supplier's result"):
        enter(sheet)
    assert not ReadingOrigin.objects.exists() and not test.observations.exists()


def test_method_supersession_blocks_a_fresh_reading_even_with_a_still_signed_checklist(integrated):
    test = assign(integrated)
    sheet = reviewed(integrated, test)
    preview = reference(sheet)
    new_version(integrated)
    with pytest.raises(ValidationError, match="no longer in force"):
        enter(sheet, worksheet=preview)
    assert signatures(sheet.checklist).get().content["allow_reading"]
    assert not test.observations.exists() and not ReadingOrigin.objects.exists()
