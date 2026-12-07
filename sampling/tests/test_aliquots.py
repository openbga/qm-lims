"""Aliquots of lot samples: taken from a received sample within what is left, moved, used up,
disposed of once nothing keeps them, withdrawn when recorded in error, and guarded in the
database; storage excursions find them."""

import datetime
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from catalog.tests.factories import PIN
from core.models import AuditEvent
from laboratory.tests.helpers import run_interleaved
from quality import rejection
from quality.models import Lot
from sampling import aliquots, receipts
from sampling.models import AliquotCustody, SampleAliquot
from stability import excursions
from stability import services as stability

from .test_sample_receipt import assess, deviating, place, receive, second_lot
from .test_services import assign, ready, sample  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def received(people, ready):  # noqa: F811
    """A lot sample received as expected, 55.5 g, in a refrigerator."""
    assign(people, ready)
    at = place(people)
    taken = sample(people, ready).sample
    receipt = receive(people, taken, at)
    return {"lot": ready["lot"], "sample": taken, "at": at, "receipt": receipt, "ready": ready}


def take(people, data, actor="analyst", **changes):
    fields = {
        "actor": people[actor],
        "sample": data["sample"],
        "quantity": Decimal("10"),
        "quantity_unit": "g",
        "taken_at": timezone.now(),
        "purpose": "Microbial enumeration (synthetic)",
        "container": "Sterile 100 mL bottle",
        "location": data["at"],
    }
    fields.update(changes)
    return aliquots.take_aliquot(**fields)


def reject(people, lot):
    lot = Lot.objects.get(pk=lot.pk)
    return rejection.reject_lot(
        actor=people["approver"],
        pin=PIN,
        lot=lot,
        expected_revision=lot.revision,
        grounds="receipt",
        reason="Synthetic rejection",
        reference="NCR-SYN-ALQ",
        basis=rejection.rejection_preview(lot).basis,
    )


def test_an_aliquot_is_numbered_audited_and_counted_against_the_sample(people, received):
    revision = Lot.objects.get(pk=received["lot"].pk).revision
    first = take(people, received)
    assert first.identifier == "SYN-S-1-A1" and first.number == 1
    assert first.taken_by == people["analyst"] and first.location == received["at"]
    assert aliquots.left(received["sample"]) == Decimal("45.5")
    # A quantity in another unit of mass is converted exactly into the unit received.
    second = take(
        people, received, actor="approver", quantity=Decimal("500.25"), quantity_unit="mg"
    )
    assert second.identifier == "SYN-S-1-A2" and second.amount == "500.25 mg"
    assert aliquots.left(received["sample"]) == Decimal("44.99975")
    assert aliquots.left_text(received["sample"]) == "44.99975 g"
    event = AuditEvent.objects.get(action="aliquot.taken", object_id=str(first.pk))
    assert event.actor == people["analyst"] and event.reason == first.purpose
    assert event.after["sample"] == "SYN-S-1" and event.after["left"] == "45.5"
    assert aliquots.state(first) == aliquots.State.STORED
    assert [a.identifier for a in aliquots.held_at(received["at"])] == ["SYN-S-1-A1", "SYN-S-1-A2"]
    # Taking aliquots is sample handling, not lot data: the lot revision does not move.
    assert Lot.objects.get(pk=received["lot"].pk).revision == revision


def test_an_aliquot_never_takes_more_than_is_left(people, received):
    take(people, received, quantity=Decimal("55"))
    with pytest.raises(ValidationError, match="Only 0.5 g is left of sample SYN-S-1"):
        take(people, received, quantity=Decimal("0.5001"))
    last = take(people, received, quantity=Decimal("500"), quantity_unit="mg")
    assert aliquots.left(received["sample"]) == 0
    assert aliquots.take_refusal(received["sample"]) == (
        "Nothing is left of sample SYN-S-1 to take an aliquot from."
    )
    with pytest.raises(ValidationError, match="Nothing is left"):
        take(people, received, quantity=Decimal("1"))
    # Withdrawn as recorded in error, its quantity is left again; its number is never reused.
    aliquots.withdraw_aliquot(actor=people["analyst"], aliquot=last, reason="Typed twice")
    assert aliquots.left(received["sample"]) == Decimal("0.5")
    assert take(people, received, quantity=Decimal("0.5")).identifier == "SYN-S-1-A3"


def test_an_aliquot_is_refused_when_it_cannot_be_true(people, received):
    with pytest.raises(ValidationError, match="received in g: give the quantity in mg, g or kg"):
        take(people, received, quantity_unit="mL")
    with pytest.raises(ValidationError, match="more than zero"):
        take(people, received, quantity=Decimal("0"))
    with pytest.raises(ValidationError, match="before the sample arrived"):
        take(people, received, taken_at=received["receipt"].received_at - timedelta(minutes=1))
    with pytest.raises(ValidationError, match="future"):
        take(people, received, taken_at=timezone.now() + timedelta(hours=1))
    with pytest.raises(ValidationError, match="what the aliquot is for"):
        take(people, received, purpose="  ")
    shelf = place(people, "SYN-SHELF-2", "15–25 °C")
    stability.retire_location(
        actor=people["approver"], location=shelf, expected_revision=1, reason="Emptied"
    )
    with pytest.raises(ValidationError, match="retired"):
        take(people, received, location=shelf)
    assert not SampleAliquot.objects.exists()


@pytest.mark.parametrize("role", ["reviewer", "admin", "auditor"])
def test_only_analysts_and_quality_handle_aliquots(people, received, role):
    with pytest.raises(PermissionDenied):
        take(people, received, actor=role)
    aliquot = take(people, received)
    for call in (
        lambda: aliquots.move_aliquot(
            actor=people[role], aliquot=aliquot, to_location=received["at"], reason="x"
        ),
        lambda: aliquots.use_up_aliquot(actor=people[role], aliquot=aliquot, reason="x"),
        lambda: aliquots.withdraw_aliquot(actor=people[role], aliquot=aliquot, reason="x"),
        lambda: aliquots.dispose_aliquot(
            actor=people[role], aliquot=aliquot, method="Waste", reason="x"
        ),
    ):
        with pytest.raises(PermissionDenied):
            call()
    assert not AliquotCustody.objects.exists()


def test_aliquots_come_only_from_an_accepted_sample_not_disposed_of(people, ready):  # noqa: F811
    assign(people, ready)
    at = place(people)
    data = {"at": at}

    fresh = sample(people, ready, reference="SYN-S-NEW").sample
    with pytest.raises(ValidationError, match="was not received; record its receipt first"):
        take(people, {**data, "sample": fresh})

    pending = sample(people, ready, reference="SYN-S-PEND").sample
    deviating(people, pending, at)
    with pytest.raises(ValidationError, match="awaits quality assessment"):
        take(people, {**data, "sample": pending})
    # Accepted with the deviation, it gives aliquots.
    assess(people, receipts.receipt_of(pending))
    assert take(people, {**data, "sample": pending}).identifier == "SYN-S-PEND-A1"

    spoiled = sample(people, ready, reference="SYN-S-REJ").sample
    assess(people, deviating(people, spoiled, at), accept=False)
    with pytest.raises(ValidationError, match="rejected on receipt"):
        take(people, {**data, "sample": spoiled})

    receipts.dispose_sample(
        actor=people["analyst"], sample=spoiled, method="Chemical waste", reason="Rejected"
    )
    with pytest.raises(ValidationError, match="was disposed of"):
        take(people, {**data, "sample": spoiled})


def test_an_aliquot_is_moved_and_ends_once(people, received):
    aliquot = take(people, received)
    shelf = place(people, "SYN-SHELF-2", "15–25 °C")
    with pytest.raises(ValidationError, match="already in SYN-FRIDGE-1"):
        aliquots.move_aliquot(
            actor=people["analyst"], aliquot=aliquot, to_location=received["at"], reason="x"
        )
    step = aliquots.move_aliquot(
        actor=people["approver"], aliquot=aliquot, to_location=shelf, reason="To the bench"
    )
    assert step.from_location == received["at"] and step.to_location == shelf
    assert aliquots.current_location(aliquot) == shelf
    assert list(aliquots.held_at(received["at"])) == []
    assert AuditEvent.objects.get(action="aliquot.moved").after["aliquot"] == "SYN-S-1-A1"
    # Once moved it exists: it is used up or disposed of, never withdrawn.
    with pytest.raises(ValidationError, match="was moved, so it exists"):
        aliquots.withdraw_aliquot(actor=people["analyst"], aliquot=aliquot, reason="x")
    # A location that holds an aliquot still stored is not retired.
    with pytest.raises(ValidationError, match="holds 1 aliquot"):
        stability.retire_location(
            actor=people["approver"], location=shelf, expected_revision=1, reason="Emptied"
        )
    done = aliquots.use_up_aliquot(
        actor=people["analyst"], aliquot=aliquot, reason="Used for TAMC and TYMC"
    )
    assert done.from_location == shelf and aliquots.state(aliquot) == aliquots.State.USED_UP
    assert aliquots.current_location(aliquot) is None
    # A used-up aliquot still counts as taken from the sample.
    assert aliquots.left(received["sample"]) == Decimal("45.5")
    for call in (
        lambda: aliquots.move_aliquot(
            actor=people["analyst"], aliquot=aliquot, to_location=received["at"], reason="x"
        ),
        lambda: aliquots.use_up_aliquot(actor=people["analyst"], aliquot=aliquot, reason="x"),
        lambda: aliquots.dispose_aliquot(
            actor=people["analyst"], aliquot=aliquot, method="Waste", reason="x"
        ),
    ):
        with pytest.raises(ValidationError, match="was used up"):
            call()
    stability.retire_location(
        actor=people["approver"], location=shelf, expected_revision=1, reason="Emptied"
    )


def test_an_aliquot_is_disposed_of_once_nothing_keeps_it(people, received, settings):
    aliquot = take(people, received)

    def dispose(who="analyst"):
        return aliquots.dispose_aliquot(
            actor=people[who], aliquot=aliquot, method="Chemical waste", reason="Lot decided"
        )

    with pytest.raises(ValidationError, match="in quarantine: its tests may still be repeated"):
        dispose()
    reject(people, received["lot"])
    hold = stability.place_hold(
        actor=people["reviewer"],
        lot=received["lot"],
        kind="investigation",
        reason="Complaint (synthetic)",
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
    # An open investigation keeps it as well (read through the testing adapter).
    lot = Lot.objects.get(pk=received["lot"].pk)
    settings.SAMPLING_TESTING = "sampling.tests.test_sample_receipt.InvestigationOpen"
    assert aliquots.disposal_blockers(aliquot, lot) == [
        "INV-SYN-1 is open on lot SYN-LOT-A1: its tests may be repeated on this aliquot."
    ]
    settings.SAMPLING_TESTING = "config.integrations.SampleTesting"
    step = dispose("approver")
    assert step.kind == "disposed" and step.from_location == received["at"]
    assert aliquots.state(aliquot) == aliquots.State.DISPOSED
    with pytest.raises(ValidationError, match="was disposed of"):
        dispose()
    # The sample it came from is handled apart: an aliquot neither needs nor follows it.
    assert receipts.state(received["sample"]) == receipts.State.ACCEPTED


def test_aliquots_and_their_custody_are_guarded_in_the_database(people, received):
    aliquot = take(people, received)
    with pytest.raises(DatabaseError), transaction.atomic():
        SampleAliquot.objects.filter(pk=aliquot.pk).update(quantity=Decimal("1"))
    with pytest.raises(DatabaseError), transaction.atomic():
        SampleAliquot.objects.filter(pk=aliquot.pk).delete()
    with pytest.raises(DatabaseError, match="identified by its sample"), transaction.atomic():
        SampleAliquot.objects.create(
            sample=received["sample"],
            number=2,
            identifier="SOMETHING-ELSE",
            quantity=Decimal("1"),
            quantity_unit="g",
            purpose="x",
            location=received["at"],
            taken_at=timezone.now(),
            taken_by=people["analyst"],
        )
    pending = sample(people, received["ready"], reference="SYN-S-PEND").sample
    deviating(people, pending, received["at"])
    with pytest.raises(DatabaseError, match="receipt is accepted"), transaction.atomic():
        SampleAliquot.objects.create(
            sample=pending,
            number=1,
            identifier="SYN-S-PEND-A1",
            quantity=Decimal("1"),
            quantity_unit="g",
            purpose="x",
            location=received["at"],
            taken_at=timezone.now(),
            taken_by=people["analyst"],
        )
    step = aliquots.move_aliquot(
        actor=people["analyst"],
        aliquot=aliquot,
        to_location=place(people, "SYN-SHELF-2", "15–25 °C"),
        reason="x",
    )
    with pytest.raises(DatabaseError), transaction.atomic():
        AliquotCustody.objects.filter(pk=step.pk).update(reason="changed")
    with pytest.raises(DatabaseError), transaction.atomic():
        AliquotCustody.objects.filter(pk=step.pk).delete()
    with pytest.raises(DatabaseError, match="moved is not withdrawn"), transaction.atomic():
        AliquotCustody.objects.create(
            aliquot=aliquot, kind="withdrawn", reason="x", recorded_by=people["analyst"]
        )
    aliquots.use_up_aliquot(actor=people["analyst"], aliquot=aliquot, reason="Used")
    with pytest.raises(DatabaseError), transaction.atomic():
        AliquotCustody.objects.create(
            aliquot=aliquot,
            kind="disposed",
            method="Again",
            reason="x",
            recorded_by=people["analyst"],
        )
    stored = take(people, received, quantity=Decimal("1"))
    with pytest.raises(DatabaseError, match="holds an aliquot"), transaction.atomic():
        type(received["at"]).objects.filter(pk=received["at"].pk).update(state="retired")
    assert stored.identifier == "SYN-S-1-A2"


def test_two_aliquots_taken_at_once_never_take_more_than_is_left(people, received, monkeypatch):
    def grab(who):
        return lambda: take(people, received, actor=who, quantity=Decimal("30"))

    outcome = run_interleaved(monkeypatch, aliquots, "left", grab("analyst"), grab("approver"))
    assert isinstance(outcome["first"], SampleAliquot), outcome
    assert isinstance(outcome["second"], ValidationError), outcome
    assert "Only 25.5 g is left" in " ".join(outcome["second"].messages)
    assert SampleAliquot.objects.count() == 1


def test_aliquots_of_two_lots_moved_across_at_once_do_not_deadlock(
    people,
    received,
    monkeypatch,
):
    other = second_lot(people, received["ready"], "SYN-LOT-A2")
    there = place(people, "SYN-SHELF-2", "15–25 °C")
    second_sample = sample(people, other, reference="SYN-S-B").sample
    receive(people, second_sample, there)
    first = take(people, received)
    second = take(people, {"sample": second_sample, "at": there})

    def move(aliquot, to, who):
        return lambda: aliquots.move_aliquot(
            actor=people[who], aliquot=aliquot, to_location=to, reason=who
        )

    outcome = run_interleaved(
        monkeypatch,
        aliquots,
        "current_location",
        move(first, there, "analyst"),
        move(second, received["at"], "approver"),
    )
    assert isinstance(outcome["first"], AliquotCustody), outcome
    assert isinstance(outcome["second"], AliquotCustody), outcome


def excursion(people, location, began, reference):
    return stability.record_excursion(
        actor=people["analyst"],
        location=location,
        started_at=began,
        parameter="temperature",
        extreme=Decimal("12.0"),
        description="Door left open (synthetic)",
        monitoring_system="Synthetic monitoring",
        monitoring_reference=reference,
    )


def test_storage_excursions_find_the_aliquots_held_there(people, received):
    aliquot = take(people, received)
    shelf = place(people, "SYN-SHELF-2", "15–25 °C")
    withdrawn = take(people, received, quantity=Decimal("1"))
    aliquots.withdraw_aliquot(actor=people["analyst"], aliquot=withdrawn, reason="Typed twice")
    began = timezone.now() - timedelta(minutes=10)
    fridge = excursion(people, received["at"], began, "MON-SYN-1")
    found = excursions.held(fridge)
    assert [a.identifier for a, _ in found.aliquots] == ["SYN-S-1-A1"]
    assert found.aliquots[0][1].start == aliquot.taken_at
    assert excursions.for_aliquot(aliquot) == [fridge]
    assert excursions.for_aliquot(withdrawn) == []
    # While it awaits review, the lot's disposition waits for it: it held the aliquot.
    blockers = excursions.lot_blockers(received["lot"])
    assert any("it held aliquot SYN-S-1-A1" in text for text in blockers), blockers
    # Moved to the shelf, it is held there from the move: an excursion there finds it.
    token = found.token()
    aliquots.move_aliquot(
        actor=people["analyst"], aliquot=aliquot, to_location=shelf, reason="To the bench"
    )
    warm = excursion(people, shelf, timezone.now(), "MON-SYN-2")
    assert [a.identifier for a, _ in excursions.held(warm).aliquots] == ["SYN-S-1-A1"]
    # The first excursion still finds it, held there until the move; the token is unchanged.
    assert excursions.held(fridge).token() == token
    # Used up, it leaves both; an excursion recorded afterwards does not find it.
    aliquots.use_up_aliquot(actor=people["analyst"], aliquot=aliquot, reason="Used for TAMC")
    stability.record_excursion_end(
        actor=people["analyst"],
        excursion=warm,
        expected_revision=warm.revision,
        ended_at=timezone.now(),
        reason="Door closed",
    )
    assert excursions.held(excursion(people, shelf, timezone.now(), "MON-SYN-3")).aliquots == []
    evidence = excursions.frozen(fridge, excursions.held(fridge))
    (row,) = evidence["aliquots"]
    assert row["aliquot"] == "SYN-S-1-A1" and row["sample"] == "SYN-S-1"
    assert row["lot"] == "SYN-LOT-A1" and row["until"] is not None
    assert evidence["schema"] == "stability.storage-excursion/1"


def test_the_lot_record_export_carries_aliquots_and_their_custody(people, received):
    import json

    from reporting import lot_record
    from tests.test_lot_record_export import unpack

    aliquot = take(people, received)
    aliquots.use_up_aliquot(actor=people["analyst"], aliquot=aliquot, reason="Used for TAMC")
    package = lot_record.export_lot_record(
        actor=people["approver"], lot_pk=received["lot"].pk, purpose="Synthetic record check"
    )
    record = json.loads(unpack(package)[2]["record.json"])
    sections = {s["key"]: s for s in record["sections"]}
    assert [r["fields"]["identifier"] for r in sections["sample_aliquots"]["records"]] == [
        "SYN-S-1-A1"
    ]
    assert [r["fields"]["kind"] for r in sections["aliquot_custody"]["records"]] == ["used_up"]


def test_a_time_taken_is_kept_as_entered(people, received):
    moment = received["receipt"].received_at + timedelta(microseconds=1)
    aliquot = take(people, received, taken_at=moment)
    assert SampleAliquot.objects.get(pk=aliquot.pk).taken_at == moment
    assert isinstance(aliquot.taken_at, datetime.datetime)


def test_the_database_refuses_aliquots_the_services_refuse(people, received):
    """The database refuses, on its own, an aliquot of a disposed-of sample, an aliquot or a move
    into a retired location; the services refuse the same, and more than four decimals."""
    aliquot = take(people, received)
    shelf = place(people, "SYN-SHELF-2", "15–25 °C")
    stability.retire_location(
        actor=people["approver"], location=shelf, expected_revision=1, reason="Emptied"
    )
    with pytest.raises(ValidationError, match="SYN-SHELF-2 is retired"):
        aliquots.move_aliquot(
            actor=people["analyst"], aliquot=aliquot, to_location=shelf, reason="x"
        )
    with pytest.raises(ValidationError, match="at most 4 decimals"):
        take(people, received, quantity=Decimal("1.00001"))

    def row(**changes):
        fields = {
            "sample": received["sample"],
            "number": 9,
            "identifier": "SYN-S-1-A9",
            "quantity": Decimal("1"),
            "quantity_unit": "g",
            "purpose": "x",
            "location": received["at"],
            "taken_at": timezone.now(),
            "taken_by": people["analyst"],
        }
        fields.update(changes)
        return SampleAliquot.objects.create(**fields)

    with pytest.raises(DatabaseError, match="storage location in use"), transaction.atomic():
        row(location=shelf)
    with pytest.raises(DatabaseError, match="only to a storage location in use"):
        with transaction.atomic():
            AliquotCustody.objects.create(
                aliquot=aliquot,
                kind="moved",
                from_location=received["at"],
                to_location=shelf,
                reason="x",
                recorded_by=people["analyst"],
            )
    aliquots.use_up_aliquot(actor=people["analyst"], aliquot=aliquot, reason="Used")
    reject(people, received["lot"])
    receipts.dispose_sample(
        actor=people["analyst"], sample=received["sample"], method="Waste", reason="Rejected"
    )
    with pytest.raises(DatabaseError, match="disposed of"), transaction.atomic():
        row()
    assert SampleAliquot.objects.count() == 1


def test_a_stale_form_cannot_withdraw_an_aliquot_moved_meanwhile(client, people, received):
    from django.urls import reverse

    aliquot = take(people, received)
    client.force_login(people["analyst"])
    url = reverse("sampling:aliquot_withdraw", args=[aliquot.pk])
    assert client.get(url).status_code == 200  # the form opens: not moved yet
    aliquots.move_aliquot(
        actor=people["approver"],
        aliquot=aliquot,
        to_location=place(people, "SYN-SHELF-2", "15–25 °C"),
        reason="Moved meanwhile",
    )
    response = client.post(url, {"reason": "Typed twice"}, follow=True)
    assert "was moved, so it exists" in response.content.decode()
    assert aliquots.state(aliquot) == aliquots.State.STORED
    assert not AliquotCustody.objects.filter(kind="withdrawn").exists()


def test_an_excursion_awaiting_review_keeps_an_aliquot_and_its_lot_in_view(people, received):
    from impact import services as impact
    from impact.models import Assessment, Item

    # The sample goes to the shelf; only its aliquot stays in the refrigerator.
    shelf = place(people, "SYN-SHELF-2", "15–25 °C")
    aliquot = take(people, received)
    receipts.move_sample(
        actor=people["analyst"], sample=received["sample"], to_location=shelf, reason="Shelf"
    )
    fridge = excursion(people, received["at"], timezone.now(), "MON-SYN-1")
    assert excursions.held_samples(fridge) == []
    # Withdrawing the aliquot would take it out of what the review sees.
    with pytest.raises(ValidationError, match="awaits review and found aliquot SYN-S-1-A1"):
        aliquots.withdraw_aliquot(actor=people["analyst"], aliquot=aliquot, reason="Typed twice")
    # An impact assessment of the excursion offers the lot the aliquot belongs to.
    initial = impact.excursion_start(fridge.pk)
    assessment = impact.start(
        actor=people["author"],
        cause=Assessment.Cause.EXCURSION,
        excursion=fridge,
        **initial,
    )
    (item,) = assessment.items.all()
    assert item.kind == Item.Kind.LOT and item.lot_id == received["lot"].pk
    assert "Its aliquot SYN-S-1-A1 was held at SYN-FRIDGE-1" in item.basis
