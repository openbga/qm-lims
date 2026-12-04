"""Receipt of lot samples in the laboratory, its signed assessment, storage and disposal."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from analytical.models import AnalyticalTest
from catalog.tests.factories import PIN
from core.models import AuditEvent, ElectronicSignature
from core.services import validate_policy
from laboratory.tests.helpers import run_interleaved
from quality import rejection
from quality.dashboard import lot_queues
from quality.models import Lot
from quality.services import receive_lot
from sampling import receipts, services
from sampling.models import SampleCustody, SampleReceipt
from stability import services as stability
from stability.models import StorageLocation
from tests.receipts import on_site_receipt

from .test_services import assign, ready, sample  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def place(people, code="SYN-FRIDGE-1", condition="2–8 °C"):
    return stability.record_location(
        actor=people["analyst"],
        code=code,
        name=f"Synthetic store {code}",
        condition=condition,
        reason="Synthetic register",
    )


def receive(people, taken, location, actor="analyst", **changes):
    fields = {
        "actor": people[actor],
        "sample": taken,
        "received_at": timezone.now(),
        "quantity": Decimal("55.5"),
        "identity_ok": True,
        "container_ok": True,
        "quantity_ok": True,
        "condition": "kept",
        "location": location,
    }
    fields.update(changes)
    return receipts.record_receipt(**fields)


def deviating(people, taken, location, actor="analyst"):
    return receive(
        people,
        taken,
        location,
        actor=actor,
        container_ok=False,
        observations="Cap loose on arrival (synthetic).",
    )


def assess(people, receipt, actor="approver", accept=True, **overrides):
    receipt.refresh_from_db()
    kwargs = {
        "actor": people[actor],
        "pin": PIN,
        "receipt": receipt,
        "expected_revision": receipt.revision,
        "accept": accept,
        "reason": "Contents sealed under the cap (synthetic).",
    }
    kwargs.update(overrides)
    return receipts.assess_receipt(**kwargs)


@pytest.fixture
def sampled(people, ready):  # noqa: F811
    assign(people, ready)
    return {"lot": ready["lot"], "sample": sample(people, ready).sample, "at": place(people)}


def lot_revision(lot):
    return Lot.objects.get(pk=lot.pk).revision


def test_a_receipt_with_every_check_as_expected_is_accepted(people, sampled):
    before = lot_revision(sampled["lot"])
    receipt = receive(people, sampled["sample"], sampled["at"], temperature=Decimal("5.2"))
    assert receipt.status == "accepted" and receipt.decided_by is None
    assert receipt.quantity == Decimal("55.5") and receipt.quantity_unit == "g"
    assert lot_revision(sampled["lot"]) == before + 1
    assert receipts.state(sampled["sample"]) == receipts.State.ACCEPTED
    assert receipts.current_location(sampled["sample"]) == sampled["at"]
    assert receipts.testing_refusal(sampled["sample"], tested=False) is None
    event = AuditEvent.objects.get(action="sample.received")
    assert event.actor == people["analyst"] and event.after["sample"] == "SYN-S-1"
    assert services.lot_blockers(sampled["lot"]) == []
    assert people["analyst"].pk in services.lot_author_ids(sampled["lot"])
    with pytest.raises(ValidationError, match="already recorded"):
        receive(people, sampled["sample"], sampled["at"])


@pytest.mark.parametrize("role", ["approver", "reviewer", "admin", "auditor"])
def test_only_an_analyst_records_a_receipt(people, sampled, role):
    with pytest.raises(PermissionDenied):
        receive(people, sampled["sample"], sampled["at"], actor=role)
    assert not SampleReceipt.objects.exists()


def test_a_receipt_is_refused_when_it_cannot_be_true(people, sampled):
    taken, at = sampled["sample"], sampled["at"]
    with pytest.raises(ValidationError, match="before it was sampled"):
        receive(people, taken, at, received_at=timezone.now() - timedelta(hours=1))
    with pytest.raises(ValidationError, match="future"):
        receive(people, taken, at, received_at=timezone.now() + timedelta(hours=1))
    with pytest.raises(ValidationError, match="more than zero"):
        receive(people, taken, at, quantity=Decimal("0"))
    with pytest.raises(ValidationError, match="Describe what the checks"):
        receive(people, taken, at, quantity_ok=False)
    stability.retire_location(
        actor=people["approver"], location=at, expected_revision=1, reason="Defrosted"
    )
    with pytest.raises(ValidationError, match="retired"):
        receive(people, taken, StorageLocation.objects.get(pk=at.pk))
    assert not SampleReceipt.objects.exists()


def test_a_receipt_comes_before_the_first_tests(people, ready, sampled):  # noqa: F811
    AnalyticalTest.objects.create(
        lot=sampled["lot"],
        sample=sampled["sample"],
        test_code="assay",
        requirement=services.test_requirements(sampled["lot"])["assay"],
        requirement_hash="0" * 64,
        created_by=people["analyst"],
    )
    refusal = receipts.receipt_refusal(sampled["sample"])
    assert "already has tests" in refusal
    with pytest.raises(ValidationError, match="already has tests"):
        receive(people, sampled["sample"], sampled["at"])
    bare = sample(people, ready, reference="SYN-S-2").sample
    assert receipts.receipt_refusal(bare) is None


def test_a_deviation_on_receipt_waits_for_quality_and_holds_testing(people, ready, sampled):  # noqa: F811
    receipt = deviating(people, sampled["sample"], sampled["at"])
    assert receipt.status == "pending" and receipt.findings() == [
        "the container is not intact and closed"
    ]
    assert "awaits quality assessment" in receipts.testing_refusal(sampled["sample"], False)
    assert services.lot_blockers(sampled["lot"]) == [
        "The receipt of sample SYN-S-1 awaits quality assessment."
    ]
    before = lot_revision(sampled["lot"])
    signed = assess(people, receipt)
    assert signed.status == "accepted" and signed.decided_by == people["approver"]
    assert signed.revision == 2 and lot_revision(sampled["lot"]) == before + 1
    signature = ElectronicSignature.objects.get(
        object_type="sampling.samplereceipt", object_id=str(signed.pk)
    )
    assert signature.meaning == "accepted" and signature.signer == people["approver"]
    assert receipts.testing_refusal(sampled["sample"], False) is None
    assert services.lot_blockers(sampled["lot"]) == []
    with pytest.raises(ValidationError, match="already been assessed"):
        assess(people, signed)


def test_a_rejected_sample_takes_no_tests_and_the_lot_is_sampled_again(
    people,
    ready,  # noqa: F811
    sampled,
):
    receipt = deviating(people, sampled["sample"], sampled["at"])
    rejected = assess(people, receipt, accept=False)
    assert rejected.status == "rejected"
    assert ElectronicSignature.objects.get(
        object_type="sampling.samplereceipt", object_id=str(rejected.pk)
    ).meaning == ("rejected")
    assert "rejected on receipt" in receipts.testing_refusal(sampled["sample"], False)
    assert receipts.rejected_samples(sampled["lot"]) == {sampled["sample"].pk}
    assert services.lot_blockers(sampled["lot"]) == [
        "Every sample of the lot was rejected on receipt. Sample the lot again."
    ]
    untested = lot_queues()["untested-samples"]
    assert not untested.filter(pk=sampled["lot"].pk).exists()  # nothing to assign to it
    again = sample(people, ready, reference="SYN-S-2").sample
    assert untested.filter(pk=sampled["lot"].pk).exists()
    assert services.lot_blockers(sampled["lot"]) == []
    assert receipts.testing_refusal(again, False) is None


def test_the_assessment_is_independent_signed_and_current(people, ready):  # noqa: F811
    assign(people, ready)
    at = place(people)
    by_dual = sample(people, ready, reference="SYN-S-D", actor=people["dual"]).sample
    received_by_dual = sample(people, ready, reference="SYN-S-R").sample
    sampled_receipt = deviating(people, by_dual, at)
    received = deviating(people, received_by_dual, at, actor="dual")
    with pytest.raises(PermissionDenied, match="received or sampled"):
        assess(people, sampled_receipt, actor="dual")
    with pytest.raises(PermissionDenied, match="received or sampled"):
        assess(people, received, actor="dual")
    for role in ("analyst", "reviewer", "admin"):
        with pytest.raises(PermissionDenied):
            assess(people, received, actor=role)
    with pytest.raises(ValidationError, match="Reload and review the receipt"):
        assess(people, received, expected_revision=99)
    denied = AuditEvent.objects.filter(action="signature.denied").count()
    with pytest.raises(ValidationError, match="PIN"):
        assess(people, received, pin="00000000")
    assert AuditEvent.objects.filter(action="signature.denied").count() == denied + 1
    received.refresh_from_db()
    assert received.status == "pending" and received.revision == 1
    assert assess(people, received).status == "accepted"


def test_receipts_and_custody_are_guarded_in_the_database(people, sampled):
    receipt = receive(people, sampled["sample"], sampled["at"])
    for change in (
        {"quantity": Decimal("1")},
        {"status": "rejected", "revision": 2},
        {"observations": "Rewritten"},
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            SampleReceipt.objects.filter(pk=receipt.pk).update(**change)
    with pytest.raises(DatabaseError), transaction.atomic():
        SampleReceipt.objects.filter(pk=receipt.pk).delete()
    there = place(people, "SYN-SHELF-2", "15–25 °C")
    step = receipts.move_sample(
        actor=people["analyst"], sample=sampled["sample"], to_location=there, reason="Space"
    )
    with pytest.raises(DatabaseError), transaction.atomic():
        SampleCustody.objects.filter(pk=step.pk).update(reason="Rewritten")
    with pytest.raises(DatabaseError), transaction.atomic():
        SampleCustody.objects.filter(pk=step.pk).delete()
    # A location retired behind the services' back is refused for a move by the guard.
    StorageLocation.objects.filter(pk=sampled["at"].pk).update(
        state="retired", retired_at=timezone.now(), revision=2
    )
    with pytest.raises(DatabaseError), transaction.atomic():
        SampleCustody.objects.create(
            sample=sampled["sample"],
            kind="moved",
            from_location=there,
            to_location=sampled["at"],
            reason="Back",
            recorded_by=people["analyst"],
        )


def test_a_pending_receipt_is_only_decided_once_by_its_assessment(people, sampled):
    receipt = deviating(people, sampled["sample"], sampled["at"])
    with pytest.raises(DatabaseError), transaction.atomic():
        SampleReceipt.objects.filter(pk=receipt.pk).update(
            status="accepted", revision=2, decided_by=people["approver"], decided_at=None
        )
    with pytest.raises(DatabaseError), transaction.atomic():
        SampleReceipt.objects.filter(pk=receipt.pk).update(
            status="accepted",
            revision=2,
            decided_by=people["approver"],
            decided_at=timezone.now(),
            location=place(people, "SYN-OTHER"),
        )


def test_a_received_sample_is_moved_between_locations_in_use(people, ready, sampled):  # noqa: F811
    here = sampled["at"]
    there = place(people, "SYN-SHELF-2", "15–25 °C")
    with pytest.raises(ValidationError, match="not received"):
        receipts.move_sample(
            actor=people["analyst"], sample=sampled["sample"], to_location=there, reason="x"
        )
    receive(people, sampled["sample"], here)
    with pytest.raises(ValidationError, match="already in"):
        receipts.move_sample(
            actor=people["analyst"], sample=sampled["sample"], to_location=here, reason="x"
        )
    with pytest.raises(PermissionDenied):
        receipts.move_sample(
            actor=people["reviewer"], sample=sampled["sample"], to_location=there, reason="x"
        )
    step = receipts.move_sample(
        actor=people["approver"], sample=sampled["sample"], to_location=there, reason="Space"
    )
    assert step.from_location == here and step.to_location == there
    assert receipts.current_location(sampled["sample"]) == there
    assert list(receipts.held_at(there)) == [sampled["sample"]]
    assert AuditEvent.objects.get(action="sample.moved").after["sample"] == "SYN-S-1"
    with pytest.raises(ValidationError, match="lot sample"):
        stability.retire_location(
            actor=people["approver"], location=there, expected_revision=1, reason="Defrost"
        )
    with pytest.raises(DatabaseError), transaction.atomic():
        StorageLocation.objects.filter(pk=there.pk).update(
            state="retired", retired_at=timezone.now(), revision=2
        )
    stability.retire_location(
        actor=people["approver"], location=here, expected_revision=1, reason="Emptied"
    )


def test_a_sample_is_disposed_of_once_nothing_needs_it(people, ready, sampled):  # noqa: F811
    taken, at = sampled["sample"], sampled["at"]
    receive(people, taken, at)

    def dispose(who="analyst", target=taken):
        return receipts.dispose_sample(
            actor=people[who], sample=target, method="Chemical waste", reason="Lot decided"
        )

    with pytest.raises(ValidationError, match="in quarantine"):
        dispose()
    # A sample rejected on receipt takes no tests: it goes while its lot is in quarantine.
    spoiled = sample(people, ready, reference="SYN-S-2").sample
    assess(people, deviating(people, spoiled, at), accept=False)
    with pytest.raises(PermissionDenied):
        dispose("reviewer", spoiled)
    step = dispose(target=spoiled)
    assert step.from_location == at and step.method == "Chemical waste"
    assert receipts.state(spoiled) == receipts.State.DISPOSED
    assert receipts.current_location(spoiled) is None
    with pytest.raises(ValidationError, match="was disposed of"):
        dispose(target=spoiled)
    with pytest.raises(ValidationError, match="was disposed of"):
        receipts.move_sample(actor=people["analyst"], sample=spoiled, to_location=at, reason="x")
    with pytest.raises(DatabaseError), transaction.atomic():
        SampleCustody.objects.create(
            sample=spoiled, kind="disposed", method="Again", reason="x", recorded_by=people["dual"]
        )

    lot = Lot.objects.get(pk=sampled["lot"].pk)
    rejection.reject_lot(
        actor=people["approver"],
        pin=PIN,
        lot=lot,
        expected_revision=lot.revision,
        grounds="receipt",
        reason="Synthetic rejection",
        reference="NCR-SYN-1",
        basis=rejection.rejection_preview(lot).basis,
    )
    hold = stability.place_hold(
        actor=people["reviewer"], lot=lot, kind="investigation", reason="Complaint (synthetic)"
    )
    with pytest.raises(ValidationError, match="hold"):
        dispose()
    stability.release_hold(
        actor=people["author"],
        pin=PIN,
        hold=hold,
        expected_revision=hold.revision,
        reason="Closed (synthetic)",
    )
    assert dispose("approver").kind == "disposed"
    assert AuditEvent.objects.filter(action="sample.disposed").count() == 2
    # A location holding only disposed samples is retired.
    stability.retire_location(
        actor=people["approver"], location=at, expected_revision=1, reason="Emptied"
    )


def test_an_open_investigation_keeps_an_accepted_sample(people, sampled, settings):
    receive(people, sampled["sample"], sampled["at"])
    lot = Lot.objects.get(pk=sampled["lot"].pk)
    lot.state = "rejected"  # as decided, in memory only: the read takes the lot it is given
    settings.SAMPLING_TESTING = "sampling.tests.test_sample_receipt.InvestigationOpen"
    blockers = receipts.disposal_blockers(sampled["sample"], lot)
    assert blockers == [
        "INV-SYN-1 is open on lot SYN-LOT-A1: its tests may be repeated on this sample."
    ]


class InvestigationOpen:
    def tested(self, sample):
        return True

    def open_investigations(self, lot):
        return ["INV-SYN-1"]


def second_lot(people, ready, number):  # noqa: F811
    lot = receive_lot(
        actor=people["analyst"],
        number=number,
        material=ready["material"].name,
        rules=ready["rules"],
        reason="Synthetic receipt",
        receipt=on_site_receipt(),
    )
    other = {**ready, "lot": lot}
    assign(people, other)
    return other


def test_two_moves_between_the_same_locations_at_once_do_not_deadlock(
    people,
    ready,  # noqa: F811
    monkeypatch,
):
    # Samples of two lots: the lot locks do not serialize the moves, only the locations meet.
    assign(people, ready)
    other = second_lot(people, ready, "SYN-LOT-A2")
    here, there = place(people), place(people, "SYN-SHELF-2", "15–25 °C")
    first = sample(people, ready, reference="SYN-S-A").sample
    second = sample(people, other, reference="SYN-S-B").sample
    receive(people, first, here)
    receive(people, second, there)

    def move(taken, to, who):
        return lambda: receipts.move_sample(
            actor=people[who], sample=taken, to_location=to, reason=who
        )

    outcome = run_interleaved(
        monkeypatch,
        receipts,
        "current_location",
        move(first, there, "analyst"),
        move(second, here, "approver"),
    )
    assert isinstance(outcome["first"], SampleCustody), outcome
    assert isinstance(outcome["second"], SampleCustody), outcome
    assert receipts.current_location(first) == there
    assert receipts.current_location(second) == here


def test_a_receipt_and_the_first_tests_at_once_never_both_happen(people, sampled, monkeypatch):
    from analytical import services as analytical

    def assign_tests():
        return analytical.assign_tests(
            actor=people["analyst"], sample=sampled["sample"], reason="Required tests"
        )

    # The receipt first: the tests queue on the lot and find it awaiting assessment.
    outcome = run_interleaved(
        monkeypatch,
        receipts,
        "_usable_location",
        lambda: deviating(people, sampled["sample"], sampled["at"]),
        assign_tests,
    )
    assert isinstance(outcome["first"], SampleReceipt), outcome
    assert isinstance(outcome["second"], ValidationError), outcome
    assert "awaits quality assessment" in outcome["second"].messages[0]
    assert not AnalyticalTest.objects.filter(sample=sampled["sample"]).exists()


def test_the_first_tests_and_a_receipt_at_once_never_both_happen(people, sampled, monkeypatch):
    from analytical import services as analytical

    # The tests first: the receipt queues on the lot and finds the sample tested.
    outcome = run_interleaved(
        monkeypatch,
        analytical,
        "sample_refusal",
        lambda: analytical.assign_tests(
            actor=people["analyst"], sample=sampled["sample"], reason="Required tests"
        ),
        lambda: deviating(people, sampled["sample"], sampled["at"]),
    )
    created, _ = outcome["first"]
    assert created, outcome
    assert isinstance(outcome["second"], ValidationError), outcome
    assert "already has tests" in outcome["second"].messages[0]
    assert not SampleReceipt.objects.exists()


def test_a_location_retired_while_a_sample_is_received_into_it(people, sampled, monkeypatch):
    outcome = run_interleaved(
        monkeypatch,
        receipts,
        "record_event",  # the location is locked by then
        lambda: receive(people, sampled["sample"], sampled["at"]),
        lambda: stability.retire_location(
            actor=people["approver"], location=sampled["at"], expected_revision=1, reason="x"
        ),
    )
    assert isinstance(outcome["first"], SampleReceipt), outcome
    assert isinstance(outcome["second"], ValidationError), outcome
    assert "lot sample" in outcome["second"].messages[0]
    assert StorageLocation.objects.get(pk=sampled["at"].pk).state == "in_use"


def test_a_rule_set_may_require_the_receipt():
    policy = {
        "required_tests": ["assay"],
        "review_meaning": "reviewed",
        "disposition_meaning": "approved",
    }
    validate_policy({**policy, "sample_receipt": "required"})
    for value in ("yes", True, None, "optional"):
        with pytest.raises(ValidationError, match="sample_receipt"):
            validate_policy({**policy, "sample_receipt": value})
