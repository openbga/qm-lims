"""Storage locations and the custody, visual examination and signed disposal of reserve samples."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from core.models import AuditEvent, ElectronicSignature
from laboratory.tests.helpers import run_interleaved
from stability import reserves, services
from stability.models import (
    Hold,
    ReserveCustody,
    ReserveExamination,
    ReserveSample,
    StorageLocation,
    add_months,
)

from .helpers import PIN, make_lot

pytestmark = pytest.mark.django_db(transaction=True)


def make_location(people, code="CAB-1", condition="15–25 °C"):
    return services.record_location(
        actor=people["analyst"],
        code=code,
        name=f"Synthetic cabinet {code}",
        condition=condition,
        reason="Synthetic register",
    )


def make_reserve(people, lot, location, identifier="RES-1", retained_on=None, **values):
    return services.record_reserve(
        actor=people["analyst"],
        lot=lot,
        identifier=identifier,
        container_description="Full synthetic package",
        location=location,
        quantity=values.pop("quantity", "25"),
        test_quantity=values.pop("test_quantity", "10"),
        quantity_unit="g",
        minimum_multiple="2",
        retained_on=retained_on or timezone.localdate(),
        reason="Synthetic reserve",
        **values,
    )


def run_through(people, reserve):
    """An obligation of the reserve that has run through: nothing else blocks disposal."""
    return services.add_obligation(
        actor=people["analyst"],
        lot=reserve.lot,
        reserve=reserve,
        anchor_kind="expiry",
        anchor_date=date(2020, 1, 1),
        offset_months=12,
        basis="Synthetic basis",
        reason="Synthetic obligation",
    )


def dispose(people, reserve, who="quality", revision=None, **values):
    reserve.refresh_from_db()
    return services.dispose_reserve(
        actor=people[who],
        pin=PIN,
        reserve=reserve,
        expected_revision=reserve.revision if revision is None else revision,
        method=values.pop("method", "Destroyed by incineration"),
        reason=values.pop("reason", "Retention complete"),
        **values,
    )


@pytest.fixture
def placed(people):
    lot = make_lot(people)
    here, there = make_location(people), make_location(people, "FRIDGE-1", "2–8 °C")
    return make_reserve(people, lot, here), here, there


# --- Storage locations -----------------------------------------------------------------------


def test_a_location_is_fixed_once_recorded_and_never_deleted(people):
    location = make_location(people)
    assert location.state == StorageLocation.State.IN_USE and location.revision == 1
    assert AuditEvent.objects.filter(action="storage.recorded", object_id=str(location.pk))
    with pytest.raises(DatabaseError), transaction.atomic():
        StorageLocation.objects.filter(pk=location.pk).update(condition="2–8 °C", revision=2)
    with pytest.raises(DatabaseError), transaction.atomic():
        StorageLocation.objects.filter(pk=location.pk).delete()
    with pytest.raises(ValidationError):
        make_location(people)  # the code is unique
    with pytest.raises(PermissionDenied):
        services.record_location(
            actor=people["reviewer"], code="X", name="X", condition="X", reason="X"
        )


def test_a_location_holding_a_reserve_is_not_retired_until_it_is_moved_out(people, placed):
    reserve, here, there = placed
    with pytest.raises(ValidationError, match="holds 1 retained reserve"):
        services.retire_location(
            actor=people["quality"], location=here, expected_revision=1, reason="Defrosted"
        )
    # The database refuses it as well, whatever the service checks.
    with pytest.raises(DatabaseError), transaction.atomic():
        StorageLocation.objects.filter(pk=here.pk).update(
            state="retired", retired_at=timezone.now(), revision=2
        )
    with pytest.raises(PermissionDenied):
        services.retire_location(
            actor=people["analyst"], location=here, expected_revision=1, reason="Not mine"
        )
    services.move_reserve(actor=people["analyst"], reserve=reserve, to_location=there, reason="Mv")
    with pytest.raises(ValidationError, match="Record changed"):
        services.retire_location(
            actor=people["quality"], location=here, expected_revision=0, reason="Stale"
        )
    retired = services.retire_location(
        actor=people["quality"], location=here, expected_revision=1, reason="Defrosted"
    )
    assert retired.state == StorageLocation.State.RETIRED and retired.revision == 2
    with pytest.raises(ValidationError, match="already retired"):
        services.retire_location(
            actor=people["quality"], location=here, expected_revision=2, reason="Again"
        )
    # Nothing is placed in or moved to a retired location.
    with pytest.raises(ValidationError, match="is retired"):
        make_reserve(people, reserve.lot, here, "RES-2")
    with pytest.raises(ValidationError, match="is retired"):
        services.move_reserve(
            actor=people["analyst"], reserve=reserve, to_location=here, reason="Back"
        )
    with pytest.raises(DatabaseError), transaction.atomic():
        ReserveCustody.objects.create(
            reserve=reserve,
            kind="moved",
            from_location=there,
            to_location=here,
            reason="Direct",
            recorded_by=people["analyst"],
        )


# --- Recording and custody -------------------------------------------------------------------


def test_a_reserve_needs_a_place_and_a_basis_when_it_is_not_examined_yearly(people):
    lot = make_lot(people)
    location = make_location(people)
    with pytest.raises(ValidationError, match="where the reserve sample is kept"):
        make_reserve(people, lot, None)
    with pytest.raises(ValidationError, match="not examined yearly"):
        make_reserve(people, lot, location, examination="none")
    kept = make_reserve(
        people, lot, location, examination="none", examination_basis="Not selected this year"
    )
    assert reserves.next_examination(kept) is None
    # A reserve recorded before the register keeps its place as text.
    legacy = services.record_reserve(
        actor=people["analyst"],
        lot=lot,
        identifier="RES-OLD",
        container_description="Package",
        storage_location="Cabinet A",
        quantity="25",
        test_quantity="10",
        quantity_unit="g",
        minimum_multiple="2",
        retained_on=timezone.localdate(),
        reason="Legacy",
    )
    assert reserves.current_location(legacy) is None
    assert reserves.place(legacy) == "Cabinet A"
    step = services.move_reserve(
        actor=people["analyst"], reserve=legacy, to_location=location, reason="Registered"
    )
    assert step.from_location is None and reserves.current_location(legacy) == location


def test_a_move_records_where_from_and_where_to_and_advances_the_revision(people, placed):
    reserve, here, there = placed
    with pytest.raises(ValidationError, match="already in CAB-1"):
        services.move_reserve(
            actor=people["analyst"], reserve=reserve, to_location=here, reason="Same"
        )
    with pytest.raises(ValidationError, match="reason"):
        services.move_reserve(
            actor=people["analyst"], reserve=reserve, to_location=there, reason=""
        )
    with pytest.raises(PermissionDenied):
        services.move_reserve(
            actor=people["reviewer"], reserve=reserve, to_location=there, reason="R"
        )
    step = services.move_reserve(
        actor=people["analyst"], reserve=reserve, to_location=there, reason="Cold storage"
    )
    assert (step.from_location, step.to_location) == (here, there)
    reserve.refresh_from_db()
    assert reserve.revision == 2 and reserve.location == here  # where it was placed stays
    assert reserves.current_location(reserve) == there
    assert list(reserves.held_at(there)) == [reserve] and not reserves.held_at(here).exists()
    event = AuditEvent.objects.get(action="reserve.moved", object_id=str(step.pk))
    assert event.reason == "Cold storage"
    with pytest.raises(DatabaseError), transaction.atomic():
        ReserveCustody.objects.filter(pk=step.pk).update(reason="Rewritten")
    with pytest.raises(DatabaseError), transaction.atomic():
        ReserveCustody.objects.filter(pk=step.pk).delete()


def test_withdrawals_take_at_most_what_is_left_and_keep_what_is_left(people, placed):
    reserve, _, _ = placed
    for bad in ("0", "-1"):
        with pytest.raises(ValidationError, match="more than zero"):
            services.withdraw_from_reserve(
                actor=people["analyst"], reserve=reserve, quantity=bad, purpose="other", reason="R"
            )
    first = services.withdraw_from_reserve(
        actor=people["analyst"],
        reserve=reserve,
        quantity="4.5",
        purpose="investigation",
        reference="OOS-0001",
        reason="Retest of the investigation",
    )
    assert first.remaining == Decimal("20.5") and first.from_location == reserve.location
    assert reserves.meets_minimum(reserve)  # 20.5 g against 2 x 10 g
    with pytest.raises(ValidationError, match="Only 20.5 g is left"):
        services.withdraw_from_reserve(
            actor=people["analyst"], reserve=reserve, quantity="21", purpose="other", reason="R"
        )
    second = services.withdraw_from_reserve(
        actor=people["quality"], reserve=reserve, quantity="1", purpose="complaint", reason="C"
    )
    assert second.remaining == Decimal("19.5") and not reserves.meets_minimum(reserve)
    assert reserves.withdrawn(reserve) == Decimal("5.5")
    listed = reserves.with_custody(ReserveSample.objects.filter(pk=reserve.pk)).get()
    assert listed.left == Decimal("19.5") and listed.withdrawn_total == Decimal("5.5")
    event = AuditEvent.objects.get(action="reserve.withdrawn", object_id=str(second.pk))
    assert event.after["meets_minimum"] is False
    reserve.refresh_from_db()
    assert reserve.revision == 3
    # A withdrawal that misstates what is left is refused by the database.
    with pytest.raises(DatabaseError), transaction.atomic():
        ReserveCustody.objects.create(
            reserve=reserve,
            kind="withdrawn",
            quantity=Decimal(1),
            remaining=Decimal("19.5"),
            purpose="other",
            reason="Direct",
            recorded_by=people["analyst"],
        )


def test_two_withdrawals_at_once_cannot_take_more_than_is_left(people, placed, monkeypatch):
    reserve, _, _ = placed

    def take(who):
        return lambda: services.withdraw_from_reserve(
            actor=people[who], reserve=reserve, quantity="15", purpose="other", reason=who
        )

    outcome = run_interleaved(
        monkeypatch, services.reserves, "remaining", take("analyst"), take("quality")
    )
    results = [outcome["first"], outcome["second"]]
    taken = [r for r in results if isinstance(r, ReserveCustody)]
    refused = [r for r in results if isinstance(r, ValidationError)]
    assert len(taken) == 1 and len(refused) == 1, results
    assert "Only 10 g is left" in refused[0].messages[0]
    assert reserves.remaining(reserve) == Decimal(10)


# --- Visual examination ----------------------------------------------------------------------


def test_the_yearly_examination_falls_due_a_year_after_the_latest(people):
    lot = make_lot(people)
    location = make_location(people)
    today = timezone.localdate()
    retained = add_months(today, -12) + timedelta(days=10)
    reserve = make_reserve(people, lot, location, retained_on=retained)
    assert reserves.next_examination(reserve) == add_months(retained, 12)
    due = reserves.examination_due(ReserveSample.objects.all(), today)
    assert list(due) == [reserve]  # due within 30 days
    assert not reserves.examination_due(ReserveSample.objects.all(), today - timedelta(days=30))
    services.examine_reserve(
        actor=people["analyst"],
        reserve=reserve,
        examined_on=today,
        finding="not_examined",
        observations="Opening the sealed carton would affect the reserve's integrity",
    )
    assert reserves.next_examination(reserve) == add_months(today, 12)
    assert not reserves.examination_due(ReserveSample.objects.all(), today).exists()


def test_an_examination_is_dated_and_explained(people, placed):
    reserve, _, _ = placed
    today = timezone.localdate()
    with pytest.raises(ValidationError, match="future"):
        services.examine_reserve(
            actor=people["analyst"],
            reserve=reserve,
            examined_on=today + timedelta(days=1),
            finding="no_deterioration",
        )
    with pytest.raises(ValidationError, match="before the reserve was retained"):
        services.examine_reserve(
            actor=people["analyst"],
            reserve=reserve,
            examined_on=today - timedelta(days=1),
            finding="no_deterioration",
        )
    for finding, message in (
        ("deterioration", "Describe the evidence"),
        ("not_examined", "why the reserve sample was not examined"),
    ):
        with pytest.raises(ValidationError, match=message):
            services.examine_reserve(
                actor=people["analyst"], reserve=reserve, examined_on=today, finding=finding
            )
    with pytest.raises(PermissionDenied):
        services.examine_reserve(
            actor=people["reviewer"],
            reserve=reserve,
            examined_on=today,
            finding="no_deterioration",
        )
    done = services.examine_reserve(
        actor=people["analyst"], reserve=reserve, examined_on=today, finding="no_deterioration"
    )
    assert done.hold is None and not Hold.objects.exists()
    with pytest.raises(DatabaseError), transaction.atomic():
        ReserveExamination.objects.filter(pk=done.pk).update(finding="deterioration")


def test_evidence_of_deterioration_holds_the_reserve_until_quality_releases_it(people, placed):
    reserve, _, _ = placed
    run_through(people, reserve)
    found = services.examine_reserve(
        actor=people["analyst"],
        reserve=reserve,
        examined_on=timezone.localdate(),
        finding="deterioration",
        observations="Tablets discoloured at the edges",
    )
    hold = found.hold
    assert hold.kind == Hold.Kind.INVESTIGATION and hold.reserve == reserve
    assert hold.placed_by == people["analyst"] and "discoloured" in hold.reason
    assert AuditEvent.objects.filter(action="hold.placed", object_id=str(hold.pk)).exists()
    with pytest.raises(ValidationError, match=f"{hold.identifier} is active"):
        dispose(people, reserve)
    with pytest.raises(PermissionDenied):  # who placed it cannot release it
        services.release_hold(
            actor=people["analyst"], pin=PIN, hold=hold, expected_revision=1, reason="R"
        )
    services.release_hold(
        actor=people["quality2"], pin=PIN, hold=hold, expected_revision=1, reason="Investigated"
    )
    assert dispose(people, reserve).state == ReserveSample.State.DISPOSED


# --- Disposal --------------------------------------------------------------------------------


def test_disposal_waits_for_every_obligation_and_hold(people, placed):
    reserve, _, _ = placed
    with pytest.raises(ValidationError, match="No retention obligation is recorded"):
        dispose(people, reserve)
    running = services.add_obligation(
        actor=people["analyst"],
        lot=reserve.lot,
        reserve=reserve,
        anchor_kind="last_distribution",
        anchor_date=None,
        offset_months=24,
        basis="Synthetic distribution basis",
        reason="Unknown anchor",
    )
    with pytest.raises(ValidationError, match="not yet known"):
        dispose(people, reserve)
    services.set_anchor(
        actor=people["analyst"], obligation=running, anchor_date=date(2020, 1, 1), reason="Known"
    )
    lot_hold = services.place_hold(
        actor=people["reviewer"], lot=reserve.lot, kind="legal", reason="Litigation"
    )
    with pytest.raises(ValidationError, match=f"{lot_hold.identifier} is active"):
        dispose(people, reserve)
    services.release_hold(
        actor=people["quality2"], pin=PIN, hold=lot_hold, expected_revision=1, reason="Ended"
    )
    with pytest.raises(PermissionDenied):
        dispose(people, reserve, who="analyst")
    with pytest.raises(ValidationError, match="Say how"):
        dispose(people, reserve, method=" ")
    done = dispose(people, reserve, reference="DEST-0001")
    assert done.state == ReserveSample.State.DISPOSED and done.disposed_at is not None
    assert done.disposal_reference == "DEST-0001"
    basis = done.disposal_basis
    assert basis["schema"] == "oq.reserve-disposal/1" and basis["remaining"] == "25"
    assert [o["retain_until"] for o in basis["obligations"]] == ["2022-01-01"]
    assert [(h["hold"], h["state"]) for h in basis["holds"]] == [(lot_hold.identifier, "released")]
    signature = ElectronicSignature.objects.get(
        object_type="stability.reservesample", object_id=str(reserve.pk)
    )
    assert signature.meaning == "disposed" and signature.revision == done.revision
    assert signature.content["disposal_method"] == "Destroyed by incineration"


def test_nothing_more_is_recorded_on_a_disposed_reserve(people, placed):
    reserve, _, there = placed
    run_through(people, reserve)
    done = dispose(people, reserve)
    analyst = people["analyst"]
    refusals = [
        lambda: services.move_reserve(actor=analyst, reserve=done, to_location=there, reason="M"),
        lambda: services.withdraw_from_reserve(
            actor=analyst, reserve=done, quantity="1", purpose="other", reason="W"
        ),
        lambda: services.examine_reserve(
            actor=analyst,
            reserve=done,
            examined_on=timezone.localdate(),
            finding="no_deterioration",
        ),
        lambda: services.place_hold(
            actor=analyst, lot=done.lot, reserve=done, kind="quality", reason="H"
        ),
        lambda: run_through(people, done),
        lambda: dispose(people, done),
    ]
    for refusal in refusals:
        with pytest.raises(ValidationError, match="was disposed of"):
            refusal()
    with pytest.raises(DatabaseError), transaction.atomic():
        ReserveSample.objects.filter(pk=done.pk).update(revision=done.revision + 1)
    with pytest.raises(DatabaseError), transaction.atomic():
        ReserveSample.objects.filter(pk=done.pk).update(state="retained")
    # The location it was in can now be retired: a disposed reserve is not held.
    services.retire_location(
        actor=people["quality"], location=done.location, expected_revision=1, reason="Empty"
    )


def test_a_disposal_page_opened_before_a_withdrawal_is_stale(people, placed):
    reserve, _, _ = placed
    run_through(people, reserve)
    reserve.refresh_from_db()
    opened = reserve.revision
    services.withdraw_from_reserve(
        actor=people["analyst"], reserve=reserve, quantity="1", purpose="other", reason="W"
    )
    with pytest.raises(ValidationError, match="changed after this page was opened"):
        dispose(people, reserve, revision=opened)
    assert ReserveSample.objects.get(pk=reserve.pk).state == ReserveSample.State.RETAINED


def test_what_was_retained_stays_fixed(people, placed):
    reserve, _, there = placed
    with pytest.raises(DatabaseError), transaction.atomic():
        ReserveSample.objects.filter(pk=reserve.pk).update(quantity=1, revision=5)
    with pytest.raises(DatabaseError), transaction.atomic():
        ReserveSample.objects.filter(pk=reserve.pk).update(location=there, revision=5)
    with pytest.raises(DatabaseError), transaction.atomic():
        ReserveSample.objects.filter(pk=reserve.pk).update(revision=1)  # never backwards
    with pytest.raises(DatabaseError), transaction.atomic():
        ReserveSample.objects.filter(pk=reserve.pk).delete()


def test_the_lot_record_holds_the_custody_examinations_and_locations(people, placed):
    from reporting.lot_record import collect

    reserve, here, there = placed
    moved = services.move_reserve(
        actor=people["analyst"], reserve=reserve, to_location=there, reason="Cold storage"
    )
    examined = services.examine_reserve(
        actor=people["analyst"],
        reserve=reserve,
        examined_on=timezone.localdate(),
        finding="no_deterioration",
    )
    record = collect(reserve.lot)
    assert record.records("reserve_custody") == [moved]
    assert record.records("reserve_examinations") == [examined]
    assert set(record.referenced["stability.storagelocation"]) == {here.pk, there.pk}
