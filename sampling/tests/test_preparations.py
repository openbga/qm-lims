"""Preparation evidence, source locks, decision independence and the inspection copy."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from queue import SimpleQueue
from time import monotonic, sleep

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from core.models import AuditEvent
from laboratory.tests.helpers import run_interleaved
from quality import rejection
from quality import services as quality
from quality.models import Lot
from reporting.lot_record import export_lot_record
from sampling import aliquots, preparations, services
from sampling.models import AliquotCustody, SamplePreparation
from tests.test_integrated_journey import (
    PIN,
    assign_and_sample,
    dispose,
    integrated,  # noqa: F401
    observed_test,
)
from tests.test_lot_record_export import person, unpack
from tests.test_sample_receipt_testing import receive as integrated_receive
from tests.test_sample_receipt_testing import review, store

from .test_aliquots import received, reject, take  # noqa: F401
from .test_sample_receipt import assess, deviating, lot_revision, receive
from .test_services import ready, sample  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def data(received):  # noqa: F811
    return received


def record(actor, data, **changes):
    fields = {
        "actor": actor,
        "sample": data["sample"],
        "expected_revision": lot_revision(data["lot"]),
        "procedure": "SYN-PREP-HOUSING",
        "procedure_version": "3",
        "prepared_at": timezone.now(),
        "work": "Marked the reference face on the molded part.",
        "reason": "Synthetic dimensional inspection",
    }
    return preparations.record(**{**fields, **changes})


def correct(actor, item, **changes):
    fields = {
        "actor": actor,
        "preparation": item,
        "expected_revision": lot_revision(item.sample.lot),
        "reason": "Transcribed the wrong procedure version",
        **{field: getattr(item, field) for field in preparations.DETAILS},
        "procedure_version": "4",
    }
    return preparations.correct(**{**fields, **changes})


def withdraw(actor, item, **changes):
    fields = {
        "actor": actor,
        "preparation": item,
        "expected_revision": lot_revision(item.sample.lot),
        "reason": "Duplicate entry",
    }
    return preparations.withdraw(**{**fields, **changes})


def test_preparations_keep_the_original_and_every_recorder(people, data):
    lot = data["lot"]
    before = lot_revision(lot)
    first = record(people["analyst"], data)
    assert lot_revision(lot) == before + 1
    assert first.prepared_by == first.recorded_by == people["analyst"]
    assert first.recorded_at >= first.prepared_at
    assert first.sample == data["sample"] and first.aliquot is None
    assert first.identifier == f"PREP-{first.pk}"
    assert aliquots.left(first.sample) == Decimal("55.5")
    assert people["dual"].pk not in services.lot_author_ids(lot)
    second = correct(people["dual"], first)
    first.refresh_from_db()
    assert first.procedure_version == "3" and second.procedure_version == "4"
    assert first.corrected_by == second and second.corrects == first
    assert second.prepared_by == first.prepared_by and second.recorded_by == people["dual"]
    with pytest.raises(ValidationError, match="already corrected"):
        correct(people["analyst"], first)
    with pytest.raises(ValidationError, match="already corrected"):
        withdraw(people["analyst"], first)
    last = withdraw(people["analyst"], second)
    assert last.corrects == second and last.withdrawn
    assert last.procedure_version == "4" and last.prepared_by == first.prepared_by
    with pytest.raises(ValidationError, match="was withdrawn"):
        correct(people["analyst"], last, procedure_version="5")
    assert lot_revision(lot) == before + 3
    events = AuditEvent.objects.filter(object_type="sampling.samplepreparation").order_by(
        "occurred_at", "pk"
    )
    assert [e.action for e in events] == [
        "sample.preparation_recorded",
        "sample.preparation_corrected",
        "sample.preparation_withdrawn",
    ]
    assert events[1].actor == people["dual"] and events[1].reason == second.reason
    assert events[1].before["procedure_version"] == "3"
    assert events[1].after["procedure_version"] == "4"
    assert events[2].after["withdrawn"] is True
    assert events[2].after["lot_revision"] == before + 3
    # Correctors still count even after the preparation was withdrawn.
    assert people["dual"].pk in services.lot_author_ids(lot)
    assert Lot.objects.filter(services.lot_authored_by(people["dual"].pk), pk=lot.pk).exists()
    assert rejection.rejection_denial(people["dual"], lot)
    assert not rejection.rejection_denial(people["approver"], lot)


def test_preparation_is_a_lot_record_in_both_decision_paths(integrated, django_user_model):  # noqa: F811
    data = integrated
    prepper = person(django_user_model, "preparer", "analyst", "quality")
    lot = data["lot"]
    taken = assign_and_sample(data)
    integrated_receive(data, taken, store(data))
    test, _ = observed_test(data, taken, "100.25")
    review(data, test)
    assert quality.lots_to_decide(prepper).filter(pk=lot.pk).exists()
    stale = lot_revision(lot)
    record(prepper, {**data, "sample": taken})
    assert not quality.lots_to_decide(prepper).filter(pk=lot.pk).exists()
    assert quality.lots_to_decide(data["people"]["approver"]).filter(pk=lot.pk).exists()
    with pytest.raises(ValidationError, match="own"):
        dispose(data, prepper)
    with pytest.raises(ValidationError, match="Record changed"):
        quality.dispose_lot(
            actor=data["people"]["approver"],
            pin=PIN,
            lot=lot,
            expected_revision=stale,
            reason="Synthetic disposition",
        )
    assert dispose(data, data["people"]["approver"]).state == "released"


def test_aliquot_preparation_is_in_the_lot_package_with_its_correction(people, data):
    analyst = people["analyst"]
    parent = take(people, data)
    child = take(people, data, sample=None, parent=parent, quantity=Decimal("4"))
    original = record(analyst, data, aliquot_id=child.pk)
    corrected = correct(people["dual"], original)
    assert aliquots.aliquot_left(parent) == Decimal("6")
    assert aliquots.aliquot_left(child) == Decimal("4")
    assert aliquots.left(data["sample"]) == Decimal("45.5")
    package = export_lot_record(
        actor=people["auditor"], lot_pk=data["lot"].pk, purpose="Synthetic traceability check"
    )
    members = unpack(package)[2]
    assert members["record.pdf"].startswith(b"%PDF-")
    result = json.loads(members["record.json"])
    section = next(s for s in result["sections"] if s["key"] == "sample_preparations")
    rows = {r["id"]: r["fields"] for r in section["records"]}
    assert set(rows) == {original.pk, corrected.pk}
    assert rows[original.pk]["aliquot"] == child.pk
    assert rows[corrected.pk]["corrects"] == original.pk
    assert rows[corrected.pk]["prepared_by"] == analyst.pk
    assert rows[corrected.pk]["recorded_by"] == people["dual"].pk
    assert rows[corrected.pk]["work"] == original.work
    events = {
        entry["fields"]["action"]
        for entry in result["audit_trail"]
        if entry["fields"]["object_type"] == "sampling.samplepreparation"
    }
    assert events == {"sample.preparation_recorded", "sample.preparation_corrected"}


@pytest.mark.parametrize("role", ["approver", "admin", "auditor", "reviewer"])
def test_only_an_active_analyst_can_record_correct_or_withdraw(people, data, role):
    original = record(people["analyst"], data)
    with pytest.raises(PermissionDenied):
        record(people[role], data)
    with pytest.raises(PermissionDenied):
        correct(people[role], original)
    with pytest.raises(PermissionDenied):
        withdraw(people[role], original)
    assert SamplePreparation.objects.count() == 1


def test_deactivated_recorder_is_not_authorized_from_a_cached_account(people, data):
    who = people["analyst"]
    type(who).objects.filter(pk=who.pk).update(is_active=False)
    with pytest.raises(PermissionDenied):
        record(who, data)


def test_a_receipt_must_be_accepted_and_the_source_must_have_material(people, data):
    analyst = people["analyst"]
    other = sample(people, data["ready"], reference="SYN-OTHER").sample
    with pytest.raises(ValidationError, match="accepted sample receipt"):
        record(analyst, data, sample=other)
    receipt = deviating(people, other, data["at"])
    with pytest.raises(ValidationError, match="accepted sample receipt"):
        record(analyst, data, sample=other)
    assess(people, receipt, accept=False)
    with pytest.raises(ValidationError, match="accepted sample receipt"):
        record(analyst, data, sample=other)
    third = sample(people, data["ready"], reference="SYN-THIRD").sample
    receive(people, third, data["at"])
    parent = take(people, data, quantity=Decimal("55.5"))
    with pytest.raises(ValidationError, match="Nothing is left"):
        record(analyst, data)
    with pytest.raises(ValidationError, match="belong to this sample"):
        record(analyst, data, sample=third, aliquot_id=parent.pk)
    child = take(people, data, sample=None, parent=parent, quantity=Decimal("55.5"))
    with pytest.raises(ValidationError, match="Nothing is left"):
        record(analyst, data, aliquot_id=parent.pk)
    item = record(analyst, data, aliquot_id=child.pk)
    aliquots.use_up_aliquot(actor=analyst, aliquot=child, reason="Synthetic use")
    with pytest.raises(ValidationError, match="was used up"):
        record(analyst, data, aliquot_id=child.pk)
    assert correct(analyst, item).corrects == item


def test_refuses_bad_times_empty_fields_unchanged_records_and_stale_requests(people, data):
    analyst = people["analyst"]
    stale = lot_revision(data["lot"])
    item = record(analyst, data)
    for key in ("procedure", "procedure_version", "work", "reason"):
        with pytest.raises(ValidationError):
            record(analyst, data, **{key: " "})
    with pytest.raises(ValidationError, match="precedes"):
        record(analyst, data, prepared_at=data["receipt"].received_at - timedelta(minutes=1))
    with pytest.raises(ValidationError, match="future"):
        record(analyst, data, prepared_at=timezone.now() + timedelta(minutes=1))
    with pytest.raises(ValidationError, match="Change a preparation detail"):
        correct(analyst, item, procedure_version="3")
    with pytest.raises(ValidationError, match="lot changed"):
        record(analyst, data, expected_revision=stale)
    with pytest.raises(ValidationError, match="lot changed"):
        correct(analyst, item, expected_revision=stale)
    with pytest.raises(ValidationError, match="lot changed"):
        withdraw(analyst, item, expected_revision=stale)
    with pytest.raises(ValidationError):
        withdraw(analyst, item, reason="  ")
    assert SamplePreparation.objects.count() == 1
    assert lot_revision(data["lot"]) == stale + 1


def test_preparations_cannot_change_once_the_lot_is_decided(people, data):
    analyst = people["analyst"]
    item = record(analyst, data)
    reject(people, data["lot"])
    with pytest.raises(ValidationError, match="quarantine"):
        record(analyst, data)
    with pytest.raises(ValidationError, match="quarantine"):
        correct(analyst, item)
    with pytest.raises(ValidationError, match="quarantine"):
        withdraw(analyst, item)


def test_preparation_and_lot_revision_roll_back_with_the_audit(monkeypatch, people, data):
    before = lot_revision(data["lot"])

    def fail(**kwargs):
        raise RuntimeError("Synthetic audit fault")

    monkeypatch.setattr(preparations, "record_event", fail)
    with pytest.raises(RuntimeError, match="audit fault"):
        record(people["analyst"], data)
    assert not SamplePreparation.objects.exists()
    assert lot_revision(data["lot"]) == before


def test_database_guards_each_link_and_the_aliquot(people, data):
    analyst = people["analyst"]
    aliquot = take(people, data)
    item = record(analyst, data, aliquot_id=aliquot.pk)
    qs = SamplePreparation.objects.filter(pk=item.pk)
    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
        qs.update(work="Overwritten")
    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
        qs.delete()
    fields = {
        "sample": data["sample"],
        "prepared_by": analyst,
        "recorded_by": analyst,
        "reason": "Synthetic correction",
        "corrects": item,
        "aliquot": aliquot,
        **{key: getattr(item, key) for key in preparations.DETAILS},
    }
    for changes in (
        {"aliquot": None},
        {"prepared_by": people["dual"]},
        {"withdrawn": True, "work": "Changed"},
    ):
        with (
            pytest.raises(DatabaseError, match="correction keeps|Withdrawal must"),
            transaction.atomic(),
        ):
            SamplePreparation.objects.create(**{**fields, **changes})
    with pytest.raises(DatabaseError, match="standing preparation"), transaction.atomic():
        AliquotCustody.objects.create(
            aliquot=aliquot, kind="withdrawn", reason="Synthetic error", recorded_by=analyst
        )
    with pytest.raises(ValidationError, match="has a preparation record"):
        aliquots.withdraw_aliquot(actor=analyst, aliquot=aliquot, reason="Error")
    last = withdraw(analyst, item)
    with pytest.raises(DatabaseError, match="correction keeps"), transaction.atomic():
        SamplePreparation.objects.create(**{**fields, "corrects": last})
    aliquots.withdraw_aliquot(actor=analyst, aliquot=aliquot, reason="Error")
    with pytest.raises(ValidationError, match="withdrawn"):
        record(analyst, data, aliquot_id=aliquot.pk)
    with pytest.raises(DatabaseError, match="ended aliquot"), transaction.atomic():
        SamplePreparation.objects.create(**{**fields, "corrects": None})


def test_aliquot_withdrawal_cannot_race_the_preparation(monkeypatch, people, data):
    aliquot = take(people, data)
    outcomes = run_interleaved(
        monkeypatch,
        preparations,
        "record_event",
        lambda: record(people["dual"], data, aliquot_id=aliquot.pk),
        lambda: aliquots.withdraw_aliquot(actor=people["analyst"], aliquot=aliquot, reason="Error"),
    )
    assert isinstance(outcomes["first"], SamplePreparation), outcomes
    assert isinstance(outcomes["second"], ValidationError), outcomes
    assert "has a preparation record" in str(outcomes["second"])
    assert not aliquot.custody.exists()


def test_correction_and_withdrawal_cannot_branch_the_history(monkeypatch, people, data):
    item = record(people["analyst"], data)
    outcomes = run_interleaved(
        monkeypatch,
        preparations,
        "record_event",
        lambda: correct(people["dual"], item),
        lambda: withdraw(people["analyst"], item),
    )
    assert isinstance(outcomes["first"], SamplePreparation), outcomes
    assert isinstance(outcomes["second"], ValidationError), outcomes
    assert "lot changed" in str(outcomes["second"])
    assert SamplePreparation.objects.count() == 2


def test_competing_corrections_wait_for_the_lot_and_leave_one_successor(people, data):
    original = record(people["analyst"], data)
    revision = lot_revision(data["lot"])
    pid = SimpleQueue()

    def compete():
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                pid.put(cursor.fetchone()[0])
            return correct(
                people["analyst"], original, expected_revision=revision, procedure_version="5"
            )
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            winner = correct(people["dual"], original, expected_revision=revision)
            pending = pool.submit(compete)
            # Keep the first correction uncommitted until PostgreSQL confirms the other
            # connection is waiting on this transaction, even on a busy test runner.
            worker = pid.get(timeout=10)
            deadline = monotonic() + 10
            blocked = False
            with connection.cursor() as cursor:
                while not pending.done() and monotonic() < deadline:
                    cursor.execute("SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", [worker])
                    if cursor.fetchone()[0]:
                        blocked = True
                        break
                    sleep(0.01)
        with pytest.raises(ValidationError) as exc:
            pending.result(timeout=10)
    assert blocked, "The second correction did not wait for the first"
    assert exc.value.messages == [preparations.STALE]
    assert SamplePreparation.objects.count() == 2
    assert SamplePreparation.objects.get(corrects=original) == winner
    assert winner.procedure_version == "4"
    assert lot_revision(data["lot"]) == revision + 1
    event = AuditEvent.objects.get(action="sample.preparation_corrected")
    assert event.object_id == str(winner.pk) and event.actor == people["dual"]


def test_a_second_correction_cannot_move_the_work_past_its_original_record(people, data):
    analyst = people["analyst"]
    original = record(analyst, data)
    later = timezone.now()
    second = correct(analyst, original)
    assert original.recorded_at < later < second.recorded_at
    with pytest.raises(ValidationError, match="later than its original record"):
        correct(analyst, second, prepared_at=later)
    with pytest.raises(DatabaseError, match="later than the original record"), transaction.atomic():
        SamplePreparation.objects.create(
            sample=original.sample,
            prepared_by=analyst,
            recorded_by=analyst,
            procedure=second.procedure,
            procedure_version=second.procedure_version,
            work=second.work,
            corrects=second,
            prepared_at=later,
            reason="Synthetic time correction",
        )
    assert SamplePreparation.objects.count() == 2
    assert correct(analyst, second, prepared_at=original.recorded_at).corrects == second


def test_quality_acceptance_sets_the_earliest_minute_for_preparation(people, data):
    analyst = people["analyst"]
    other = sample(people, data["ready"], reference="SYN-HOUSING").sample
    receipt = receive(
        people,
        other,
        data["at"],
        received_at=timezone.now() - timedelta(minutes=4),
        container_ok=False,
        observations="Synthetic carton dented",
    )
    assess(people, receipt)
    receipt.refresh_from_db()
    accepted = receipt.decided_at.replace(second=0, microsecond=0)
    with pytest.raises(ValidationError, match="precedes"):
        record(analyst, data, sample=other, prepared_at=accepted - timedelta(minutes=1))
    item = record(analyst, data, sample=other, prepared_at=accepted)
    assert item.prepared_at == accepted
    # A direct write still cannot claim an aliquot belonging to another sample.
    wrong = take(people, data)
    with pytest.raises(DatabaseError, match="belong to the prepared sample"), transaction.atomic():
        SamplePreparation.objects.create(
            sample=other,
            aliquot=wrong,
            prepared_by=analyst,
            recorded_by=analyst,
            procedure=item.procedure,
            procedure_version=item.procedure_version,
            work=item.work,
            prepared_at=timezone.now(),
            reason="Synthetic source check",
        )
