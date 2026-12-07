"""Quantities in stock of reagent, reference standard and prepared solution lots: the quantity
received or prepared, uses, quantities taken for preparations, stock counts, write-offs, the
reminder level and the guards that keep the stock's history (synthetic data only)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.utils import timezone

from core.models import AuditEvent
from laboratory import services, stock
from laboratory.eligibility import first_use, low_in_stock, reagent_filter
from laboratory.models import ReagentLot, Requalification, StockEntry
from planning import reminders

from .helpers import PIN, make_reagent, make_solution, reject_used, run_interleaved

pytestmark = pytest.mark.django_db(transaction=True)

D = Decimal


def today():
    return timezone.localdate()


def fresh(lot):
    return ReagentLot.objects.get(pk=lot.pk)


def stocked(people, identifier="RG-STK", quantity="500", unit="mL", **overrides):
    """A released reagent lot recorded with its quantity received."""
    return make_reagent(
        people, identifier, stock_quantity=D(quantity), stock_unit=unit, **overrides
    )


def use(people, lot, quantity, unit="mL", who="analyst", note="Assay of synthetic lot S-1"):
    return services.record_stock_use(
        actor=people[who], reagent=lot, quantity=D(quantity), unit=unit, note=note
    )


def count(people, lot, quantity, unit="mL", who="analyst", note="Monthly stock count", at=None):
    latest = services.latest_stock(lot)
    return services.record_stock_count(
        actor=people[who],
        reagent=lot,
        quantity=D(quantity),
        unit=unit,
        note=note,
        expected_position=(latest.position if latest else 0) if at is None else at,
    )


def entries(lot):
    return list(StockEntry.objects.filter(lot=lot).order_by("position"))


def events(lot, action):
    return AuditEvent.objects.filter(
        action=action, object_type="laboratory.reagentlot", object_id=str(lot.pk)
    ).order_by("occurred_at")


# --- Units ------------------------------------------------------------------------------------


def test_units_convert_exactly_within_their_kind_and_never_across_kinds():
    assert stock.convert(D("250"), "mL", "L") == D("0.25")
    assert stock.convert(D("1.5"), "kg", "mg") == D("1500000")
    assert stock.convert(D("12"), "µg", "mg") == D("0.012")
    # The Greek mu, "u", upper and lower case all name the micro units.
    assert stock.convert(D("5"), "μL", "mL") == D("0.005")
    assert stock.convert(D("5"), "uL", "mL") == D("0.005")
    assert stock.convert(D("5"), "ML", "L") == D("0.005")
    assert stock.convert(D("2"), "unit", "units") == D("2")
    assert stock.convert(D("1"), "mL", "g") is None
    assert stock.convert(D("1"), "bottle", "units") is None
    assert stock.units_like("L") == ["µL", "mL", "L"]
    assert stock.units_like("units") == ["units"]
    with pytest.raises(ValidationError, match="give the quantity in µg, mg, g or kg"):
        stock.in_stock_unit(D("1"), "mL", "g", "RG-X")
    with pytest.raises(ValidationError, match="too small a quantity to count"):
        stock.in_stock_unit(D("0.000001"), "µg", "kg", "RG-X")
    assert stock.quantity_text(D("12.500000000"), "mL") == "12.5 mL"
    assert stock.quantity_text(D("1"), "units") == "1 unit"
    assert stock.quantity_text(D("3"), "units") == "3 units"


# --- Received and prepared ----------------------------------------------------------------------


def test_a_lot_recorded_with_its_quantity_starts_its_stock(people):
    lot = stocked(people, quantity="2.5", unit="L", release=False, stock_reminder=D("0.5"))
    [entry] = entries(lot)
    assert (entry.kind, entry.position, entry.change, entry.balance, entry.unit) == (
        "received",
        1,
        D("2.5"),
        D("2.5"),
        "L",
    )
    assert entry.recorded_by == people["analyst"] and lot.stock_reminder == D("0.5")
    received = events(lot, "reagent.received").get()
    assert received.after["stock"] == {
        "entry": entry.pk,
        "kind": "received",
        "change": "2.5",
        "left": "2.5",
        "unit": "L",
    }
    # Without a quantity the lot's stock is not counted.
    plain = make_reagent(people, "RG-PLAIN", release=False)
    assert entries(plain) == [] and services.latest_stock(plain) is None


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"stock_quantity": D("5")}, "Give the quantity received, above zero, with its unit."),
        ({"stock_unit": "mL"}, "Give the quantity received, above zero, with its unit."),
        (
            {"stock_quantity": D("0"), "stock_unit": "mL"},
            "Give the quantity received, above zero",
        ),
        ({"stock_reminder": D("1")}, "Give the quantity received, above zero, with its unit."),
        (
            {"stock_quantity": D("5"), "stock_unit": "bottles"},
            "Choose the unit the lot's stock is counted in",
        ),
        (
            {"stock_quantity": D("5"), "stock_unit": "mL", "stock_reminder": D("0")},
            "The stock reminder level is above zero.",
        ),
    ],
)
def test_a_quantity_received_comes_whole(people, values, message):
    with pytest.raises(ValidationError, match=message):
        make_reagent(people, "RG-BAD", release=False, **values)
    assert not ReagentLot.objects.filter(identifier="RG-BAD").exists()


def test_a_preparation_takes_what_it_used_from_the_lots_whose_stock_is_counted(people):
    buffer = stocked(people, "RG-BUF", quantity="1", unit="L")
    salt = stocked(people, "RG-SALT", quantity="100", unit="g")
    vials = stocked(people, "RG-VIAL", quantity="4", unit="units")
    ampoules = stocked(people, "RG-AMP", quantity="3", unit="units")
    uncounted = make_reagent(people, "RG-NOCOUNT")
    solution = make_solution(
        people,
        "PREP-STK",
        release=False,
        stock_quantity=D("1.2"),
        stock_unit="L",
        components=[
            {"lot": buffer, "quantity": D("250"), "unit": "mL"},
            {"lot": salt, "quantity": D("5.85"), "unit": "g"},
            # A lot counted in containers: an amount out of one leaves the count alone; a whole
            # container given in units is taken.
            {"lot": vials, "quantity": D("2"), "unit": "mL"},
            {"lot": ampoules, "quantity": D("1"), "unit": "unit"},
            {"lot": uncounted, "quantity": D("10"), "unit": "mL"},
        ],
    )
    assert services.latest_stock(buffer).balance == D("0.75")
    assert services.latest_stock(salt).balance == D("94.15")
    assert services.latest_stock(vials).balance == D("4")
    assert services.latest_stock(ampoules).balance == D("2")
    assert services.latest_stock(uncounted) is None
    taken = entries(buffer)[-1]
    assert (taken.kind, taken.change, taken.entered_quantity, taken.entered_unit) == (
        "taken",
        D("-0.25"),
        D("250"),
        "mL",
    )
    assert taken.component.solution == solution
    [prepared] = entries(solution)
    assert (prepared.kind, prepared.balance, prepared.unit) == ("prepared", D("1.2"), "L")
    recorded = events(solution, "reagent.prepared").get().after
    lines = {line["identifier"]: line for line in recorded["components"]}
    assert lines["RG-BUF"]["stock_taken"] == "0.25"
    assert lines["RG-BUF"]["stock_left"] == "0.75"
    assert "stock_taken" not in lines["RG-VIAL"] and "stock_taken" not in lines["RG-NOCOUNT"]
    assert recorded["stock"]["kind"] == "prepared"


@pytest.mark.parametrize(
    ("quantity", "unit", "message"),
    [
        ("2", "g", "Lot RG-BUF is counted in mL: give the quantity in µL, mL or L."),
        ("600", "mL", "Only 500 mL of lot RG-BUF is left in stock."),
        ("10", "drops", "Lot RG-BUF is counted in mL"),
    ],
)
def test_a_preparation_that_cannot_be_taken_from_stock_is_refused_whole(
    people, quantity, unit, message
):
    buffer = stocked(people, "RG-BUF")
    with pytest.raises(ValidationError, match=message):
        make_solution(
            people,
            "PREP-NO",
            release=False,
            components=[{"lot": buffer, "quantity": D(quantity), "unit": unit}],
        )
    assert not ReagentLot.objects.filter(identifier="PREP-NO").exists()
    assert len(entries(buffer)) == 1


def test_a_preparation_that_takes_the_last_of_a_lot_records_it_used_up(people):
    buffer = stocked(people, "RG-BUF", quantity="10")
    solution = make_solution(people, "PREP-LAST", release=False, parent=buffer)
    lot = fresh(buffer)
    assert services.latest_stock(lot).balance == 0
    assert lot.used_up_at is not None and lot.used_up_by == people["analyst"]
    assert events(lot, "reagent.used_up").get().reason == (
        f"Nothing is left after the preparation of {solution.identifier}."
    )


# --- Uses ------------------------------------------------------------------------------------


def test_a_use_takes_its_quantity_from_what_is_left_in_the_stock_unit(people):
    lot = stocked(people, quantity="1", unit="L")
    entry = use(people, lot, "125", "mL", who="reviewer")
    assert (entry.kind, entry.change, entry.balance) == ("used", D("-0.125"), D("0.875"))
    assert (entry.entered_quantity, entry.entered_unit) == (D("125"), "mL")
    assert entry.note == "Assay of synthetic lot S-1" and entry.recorded_by == people["reviewer"]
    event = events(lot, "reagent.stock_used").get()
    assert event.actor == people["reviewer"] and event.reason == "Assay of synthetic lot S-1"
    assert event.after["stock"]["given"] == "125 mL"
    # A quantity recorded as used is a use of the lot: it is no longer rejected without quality's
    # signature.
    assert first_use(lot) == today()
    with pytest.raises(ValidationError, match="used"):
        services.reject_reagent(actor=people["analyst"], reagent=fresh(lot), reason="Spilt")


@pytest.mark.parametrize(
    ("setup", "quantity", "unit", "message"),
    [
        ("plain", "5", "mL", "The stock of this lot is not counted yet"),
        ("stocked", "501", "mL", "Only 500 mL of lot RG-STK is left in stock."),
        ("stocked", "5", "g", "Lot RG-STK is counted in mL"),
        ("awaiting", "5", "mL", "A lot awaiting release is not used"),
        ("unopened", "5", "mL", "Lot RG-STK is not fit for use now."),
        ("unopened", "5", "mL", "had not been opened"),
        ("rejected", "5", "mL", "The lot is rejected"),
        ("used_up", "5", "mL", "The lot is recorded as used up"),
    ],
)
def test_a_use_the_lot_or_its_stock_does_not_allow_is_refused(
    people, setup, quantity, unit, message
):
    match setup:
        case "plain":
            lot = make_reagent(people, "RG-STK")
        case "awaiting":
            lot = stocked(people, release=False)
        case "unopened":
            lot = stocked(people, in_use_days=30)
        case "rejected":
            lot = stocked(people, release=False)
            services.reject_reagent(actor=people["analyst"], reagent=lot, reason="Damaged")
        case "used_up":
            lot = stocked(people)
            services.use_up_reagent(
                actor=people["analyst"],
                reagent=lot,
                expected_revision=fresh(lot).revision,
                reason="Finished",
            )
        case _:
            lot = stocked(people)
    before = StockEntry.objects.filter(lot=lot).count()
    with pytest.raises(ValidationError, match=message):
        use(people, lot, quantity, unit)
    assert StockEntry.objects.filter(lot=lot).count() == before


def test_a_use_needs_what_it_was_for_a_quantity_and_a_scientific_role(people):
    lot = stocked(people)
    with pytest.raises(ValidationError, match="Say what the quantity was used for."):
        use(people, lot, "5", note="  ")
    with pytest.raises(ValidationError, match="The quantity used is above zero."):
        use(people, lot, "0")
    for who in ("auditor", "admin"):
        with pytest.raises(PermissionDenied):
            use(people, lot, "5", who=who)
    assert len(entries(lot)) == 1


def test_the_last_of_a_lot_used_records_it_used_up_and_withdraws_its_requalification(people):
    lot = stocked(people, "RG-STD", quantity="2", unit="units", kind="reference_standard")
    services.record_requalification(
        actor=people["analyst"],
        reagent=fresh(lot),
        tested_on=today(),
        new_last_use_on=fresh(lot).last_use_on + timedelta(days=30),
        procedure="SOP-REQ-1",
        evidence="Synthetic retest within limits",
        expected_revision=fresh(lot).revision,
    )
    use(people, lot, "1", "units")
    assert fresh(lot).used_up_at is None
    entry = use(people, lot, "1", "units", who="quality")
    lot = fresh(lot)
    assert entry.balance == 0 and lot.used_up_by == people["quality"]
    assert events(lot, "reagent.used_up").get().reason == "Nothing is left in stock."
    assert Requalification.objects.get(lot=lot).state == Requalification.State.WITHDRAWN
    with pytest.raises(ValidationError, match="recorded as used up"):
        use(people, lot, "1", "units")


# --- Counts ----------------------------------------------------------------------------------


def test_a_first_count_starts_counting_a_lot_recorded_without_a_quantity(people):
    lot = make_reagent(people, "RG-OLD")
    with pytest.raises(ValidationError, match="Nothing found"):
        count(people, lot, "0", "g")
    with pytest.raises(ValidationError, match="Choose the unit"):
        count(people, lot, "5", "bottles")
    entry = count(people, lot, "42.5", "g", who="reviewer")
    assert (entry.kind, entry.position, entry.change, entry.balance, entry.unit) == (
        "counted",
        1,
        D("42.5"),
        D("42.5"),
        "g",
    )
    assert entry.entered_unit == "" and entry.recorded_by == people["reviewer"]
    assert events(lot, "reagent.stock_counted").get().reason == "Monthly stock count"
    # Later counts take any unit of the same kind and keep the difference.
    entry = count(people, lot, "40000", "mg")
    assert (entry.change, entry.balance, entry.entered_unit) == (D("-2.5"), D("40"), "mg")
    entry = count(people, lot, "41", "g", note="Container found in the second cold room")
    assert entry.change == D("1")


def test_a_count_is_refused_when_the_stock_changed_since_the_page_was_opened(people):
    lot = stocked(people)
    use(people, lot, "20")
    with pytest.raises(ValidationError, match="changed since you opened this page"):
        count(people, lot, "480", at=1)
    assert len(entries(lot)) == 2


def test_a_count_finding_nothing_records_a_released_lot_used_up(people):
    lot = stocked(people)
    entry = count(people, lot, "0", note="Bottle found empty")
    lot = fresh(lot)
    assert entry.change == D("-500") and lot.used_up_at is not None
    assert events(lot, "reagent.used_up").get().reason == (
        "Nothing was found in a stock count: Bottle found empty"
    )
    awaiting = stocked(people, "RG-WAIT", release=False)
    with pytest.raises(ValidationError, match="reject it instead"):
        count(people, awaiting, "0")
    with pytest.raises(ValidationError, match="Say why the lot was counted."):
        count(people, awaiting, "10", note="")
    with pytest.raises(PermissionDenied):
        count(people, awaiting, "10", who="auditor")


# --- Write-offs ------------------------------------------------------------------------------


def test_what_is_left_is_written_off_when_a_lot_is_used_up_or_rejected(people):
    lot = stocked(people)
    use(people, lot, "100")
    services.use_up_reagent(
        actor=people["reviewer"],
        reagent=lot,
        expected_revision=fresh(lot).revision,
        reason="Discarded at the end of the campaign",
    )
    written = entries(lot)[-1]
    assert (written.kind, written.change, written.balance) == ("written_off", D("-400"), 0)
    assert written.note == "Discarded at the end of the campaign"
    assert events(lot, "reagent.used_up").get().after["stock"]["kind"] == "written_off"

    unused = stocked(people, "RG-UNUSED", release=False)
    services.reject_reagent(actor=people["analyst"], reagent=unused, reason="Seal broken")
    assert entries(unused)[-1].kind == "written_off"
    assert events(unused, "reagent.rejected").get().after["stock"]["change"] == "-500"

    used = stocked(people, "RG-USED")
    use(people, used, "1")
    reject_used(people, fresh(used), reason="Contaminated")
    written = entries(used)[-1]
    assert (written.kind, written.balance, written.note) == ("written_off", 0, "Contaminated")
    signed = events(used, "reagent.stock_written_off").get()
    assert signed.actor == people["quality"] and signed.after["stock"]["entry"] == written.pk
    assert fresh(used).state == ReagentLot.State.REJECTED

    # A lot whose stock is not counted gets no entry.
    plain = make_reagent(people, "RG-PLAIN")
    services.use_up_reagent(
        actor=people["analyst"],
        reagent=plain,
        expected_revision=fresh(plain).revision,
        reason="Finished",
    )
    assert entries(plain) == []


# --- Reminder and low stock -------------------------------------------------------------------


def test_the_reminder_level_is_set_changed_and_cleared_on_a_counted_lot(people):
    lot = stocked(people)
    with pytest.raises(PermissionDenied):
        services.set_stock_reminder(
            actor=people["reviewer"], reagent=lot, level=D("50"), expected_revision=lot.revision
        )
    with pytest.raises(ValidationError, match="changed since you opened it"):
        services.set_stock_reminder(
            actor=people["analyst"], reagent=lot, level=D("50"), expected_revision=1
        )
    lot = services.set_stock_reminder(
        actor=people["analyst"],
        reagent=lot,
        level=D("50"),
        expected_revision=fresh(lot).revision,
        reason="Reorder takes two weeks",
    )
    assert fresh(lot).stock_reminder == D("50")
    event = events(lot, "reagent.stock_reminder").get()
    assert event.before["stock_reminder"] is None and event.after["stock_reminder"] == "50"
    with pytest.raises(ValidationError, match="already has this stock reminder level"):
        services.set_stock_reminder(
            actor=people["quality"], reagent=lot, level=D("50"), expected_revision=lot.revision
        )
    with pytest.raises(ValidationError, match="above zero"):
        services.set_stock_reminder(
            actor=people["quality"], reagent=lot, level=D("0"), expected_revision=lot.revision
        )
    services.set_stock_reminder(
        actor=people["quality"], reagent=lot, level=None, expected_revision=lot.revision
    )
    assert fresh(lot).stock_reminder is None
    plain = make_reagent(people, "RG-PLAIN")
    with pytest.raises(ValidationError, match="not counted yet"):
        services.set_stock_reminder(
            actor=people["analyst"], reagent=plain, level=D("5"), expected_revision=plain.revision
        )


def test_a_lot_at_or_below_its_reminder_level_is_low_in_stock_and_reminded(people):
    low = stocked(people, "RG-LOW", stock_reminder=D("100"))
    above = stocked(people, "RG-ABOVE", stock_reminder=D("100"))
    stocked(people, "RG-NOREMIND")
    use(people, low, "400")
    use(people, above, "399")
    found = low_in_stock(ReagentLot.objects.all())
    assert [lot.identifier for lot in found] == ["RG-LOW"]
    assert found[0].stock_left == D("100") and found[0].stock_unit == "mL"
    assert [lot.identifier for lot in reagent_filter(ReagentLot.objects.all(), "low_stock")] == [
        "RG-LOW"
    ]
    [reminder] = reminders.reminders(today(), 0, kind="stock")
    assert (reminder.on, reminder.status, reminder.tone) == (today(), "Low in stock", "warning")
    assert reminder.label == "RG-LOW · Synthetic buffer"
    assert reminder.detail == "Reagent, lot SUP-1: 100 mL left, reminder at 100 mL"
    assert reminder.kind_label == "Low stock"
    # A lot used up is no longer reminded.
    use(people, low, "100")
    assert reminders.reminders(today(), 30, kind="stock") == []


# --- Guards ----------------------------------------------------------------------------------


def _raw_entry(lot, user, **values):
    latest = services.latest_stock(lot)
    defaults = {
        "lot": lot,
        "position": latest.position + 1 if latest else 1,
        "kind": "counted",
        "change": D("-1"),
        "balance": (latest.balance if latest else 0) - 1,
        "unit": latest.unit if latest else "mL",
        "note": "Synthetic",
        "recorded_by": user,
    }
    return StockEntry(**{**defaults, **values})


def test_the_database_keeps_the_stock_history_append_only_and_in_order(people):
    lot = stocked(people)
    entry = use(people, lot, "10")
    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
        StockEntry.objects.filter(pk=entry.pk).update(note="Changed")
    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
        StockEntry.objects.filter(pk=entry.pk).delete()
    for values in (
        {"position": 5},
        {"balance": D("100")},
        {"unit": "L"},
    ):
        with pytest.raises(DatabaseError, match="follows the lot's previous one"):
            with transaction.atomic():
                _raw_entry(lot, people["analyst"], **values).save()
    with pytest.raises(DatabaseError, match="follows the lot's previous one"):
        with transaction.atomic():
            _raw_entry(
                lot, people["analyst"], kind="received", change=D("1"), balance=D("491"), position=1
            ).save()
    with pytest.raises(IntegrityError), transaction.atomic():
        _raw_entry(lot, people["analyst"], change=D("-491"), balance=D("-1")).save()
    with pytest.raises(IntegrityError), transaction.atomic():
        _raw_entry(lot, people["analyst"], kind="used", note="").save()
    _raw_entry(lot, people["analyst"]).save()
    assert services.latest_stock(lot).balance == D("489")


def test_the_database_refuses_stock_that_does_not_fit_the_lot(people):
    awaiting = stocked(people, "RG-WAIT", release=False)
    with pytest.raises(DatabaseError, match="Only a released reagent lot is used"):
        with transaction.atomic():
            _raw_entry(awaiting, people["analyst"], kind="used").save()
    plain = make_reagent(people, "RG-PLAIN")
    with pytest.raises(DatabaseError, match="starts with the quantity received"):
        with transaction.atomic():
            _raw_entry(
                plain, people["analyst"], kind="used", change=D("-1"), balance=D("0"), position=1
            ).save()
    with pytest.raises(DatabaseError, match="A purchased lot is received"):
        with transaction.atomic():
            _raw_entry(
                plain,
                people["analyst"],
                kind="prepared",
                change=D("5"),
                balance=D("5"),
                position=1,
                note="",
            ).save()
    with pytest.raises(DatabaseError, match="names a preparation line of the lot"):
        with transaction.atomic():
            _raw_entry(awaiting, people["analyst"], kind="taken", component_id=None).save()
    services.reject_reagent(actor=people["analyst"], reagent=awaiting, reason="Damaged")
    with pytest.raises(DatabaseError, match="rejected or used-up reagent lot does not change"):
        with transaction.atomic():
            _raw_entry(awaiting, people["analyst"], change=D("1"), balance=D("1")).save()
    with pytest.raises(DatabaseError, match="stock reminder is set on a lot in use"):
        with transaction.atomic():
            lot = fresh(awaiting)
            ReagentLot.objects.filter(pk=lot.pk).update(
                stock_reminder=D("5"), revision=lot.revision + 1
            )
    with pytest.raises(DatabaseError, match="stock reminder is set on a lot in use"):
        with transaction.atomic():
            ReagentLot.objects.filter(pk=plain.pk).update(
                stock_reminder=D("5"), revision=fresh(plain).revision + 1
            )


# --- Concurrency -----------------------------------------------------------------------------


def test_two_uses_at_once_never_take_more_than_is_left(people, monkeypatch):
    lot = stocked(people, quantity="10")
    outcome = run_interleaved(
        monkeypatch,
        services,
        "record_event",
        lambda: use(people, lot, "6"),
        lambda: use(people, lot, "6", who="quality"),
    )
    assert isinstance(outcome["first"], StockEntry)
    assert isinstance(outcome["second"], ValidationError)
    assert "Only 4 mL of lot RG-STK is left in stock." in outcome["second"].messages[0]
    assert [e.balance for e in entries(lot)] == [D("10"), D("4")]


def test_a_count_and_a_preparation_at_once_keep_one_history(people, monkeypatch):
    lot = stocked(people, quantity="10")
    outcome = run_interleaved(
        monkeypatch,
        services,
        "record_event",
        lambda: count(people, lot, "8"),
        lambda: make_solution(
            people,
            "PREP-RACE",
            release=False,
            components=[{"lot": lot, "quantity": D("3"), "unit": "mL"}],
        ),
    )
    assert isinstance(outcome["first"], StockEntry), outcome
    assert isinstance(outcome["second"], ReagentLot), outcome
    assert [(e.kind, e.balance) for e in entries(lot)] == [
        ("received", D("10")),
        ("counted", D("8")),
        ("taken", D("5")),
    ]
    assert connection.in_atomic_block is False


def test_a_signed_rejection_writes_off_in_its_own_transaction(people):
    lot = stocked(people)
    use(people, lot, "5")
    services.reject_used_reagent(
        actor=people["quality"],
        pin=PIN,
        reagent=lot,
        expected_revision=fresh(lot).revision,
        reason="Found contaminated",
    )
    assert entries(lot)[-1].kind == "written_off"


# --- Review follow-ups ---------------------------------------------------------------------


def test_a_preparation_dated_before_a_later_count_does_not_take_again(people):
    from unittest import mock

    buffer = stocked(people, "RG-BUF", quantity="100")
    # A count recorded tomorrow already found what a preparation dated today left.
    tomorrow = timezone.now() + timedelta(days=1)
    with mock.patch("django.utils.timezone.now", return_value=tomorrow):
        count(people, buffer, "90", note="Count after a preparation recorded late")
    assert services.counted_after(buffer, today())
    assert not services.counted_after(buffer, today() + timedelta(days=1))
    solution = make_solution(
        people,
        "PREP-LATE",
        release=False,
        components=[{"lot": buffer, "quantity": D("10"), "unit": "mL"}],
    )
    assert services.latest_stock(buffer).balance == D("90")
    assert not StockEntry.objects.filter(component__solution=solution).exists()
    lines = events(solution, "reagent.prepared").get().after["components"]
    assert "stock_taken" not in lines[0]


def test_a_lot_used_up_without_a_write_off_is_still_rejected(people):
    lot = stocked(people)
    use(people, lot, "5")
    # As the release before stock was counted records it: used up, the stock left as it was.
    current = fresh(lot)
    ReagentLot.objects.filter(pk=lot.pk).update(
        used_up_at=timezone.now(), used_up_by=people["analyst"], revision=current.revision + 1
    )
    reject_used(people, fresh(lot), reason="Found contaminated")
    assert fresh(lot).state == ReagentLot.State.REJECTED
    assert [e.kind for e in entries(lot)] == ["received", "used"]


def test_counts_and_reminders_are_refused_on_a_lot_out_of_use_and_to_admin(people):
    lot = stocked(people)
    for call in (
        lambda who: count(people, lot, "10", who=who),
        lambda who: services.set_stock_reminder(
            actor=people[who], reagent=lot, level=D("5"), expected_revision=fresh(lot).revision
        ),
    ):
        with pytest.raises(PermissionDenied):
            call("admin")
    services.use_up_reagent(
        actor=people["analyst"], reagent=lot, expected_revision=fresh(lot).revision, reason="Done"
    )
    with pytest.raises(ValidationError, match="recorded as used up"):
        count(people, lot, "10")
    with pytest.raises(ValidationError, match="recorded as used up"):
        services.set_stock_reminder(
            actor=people["analyst"],
            reagent=lot,
            level=D("5"),
            expected_revision=fresh(lot).revision,
        )
    rejected = stocked(people, "RG-REJ", release=False)
    services.reject_reagent(actor=people["analyst"], reagent=rejected, reason="Damaged")
    with pytest.raises(ValidationError, match="The lot is rejected"):
        count(people, rejected, "10")


def test_a_solution_whose_source_was_rejected_is_not_used(people):
    source = stocked(people, "RG-SRC")
    solution = make_solution(
        people,
        "PREP-SRC",
        stock_quantity=D("100"),
        stock_unit="mL",
        components=[{"lot": source, "quantity": D("10"), "unit": "mL"}],
    )
    reject_used(people, fresh(source))
    with pytest.raises(ValidationError, match="Lot RG-SRC it was prepared from was rejected."):
        use(people, solution, "5")
    assert len(entries(solution)) == 1


def test_a_refused_signature_writes_nothing_off(people):
    lot = stocked(people)
    use(people, lot, "5")
    with pytest.raises(ValidationError):
        services.reject_used_reagent(
            actor=people["quality"],
            pin="00000000",
            reagent=lot,
            expected_revision=fresh(lot).revision,
            reason="Wrong PIN",
        )
    assert [e.kind for e in entries(lot)] == ["received", "used"]
    assert fresh(lot).state == ReagentLot.State.RELEASED


def test_a_quantity_too_large_to_keep_is_refused(people):
    with pytest.raises(ValidationError, match="at most 13 digits before the decimal point"):
        stocked(people, "RG-BIG", quantity="99999999999999", release=False)
    assert not ReagentLot.objects.filter(identifier="RG-BIG").exists()
    lot = stocked(people, "RG-HUGE", quantity="9999999999", unit="mg", release=False)
    with pytest.raises(ValidationError, match="at most 13 digits"):
        count(people, lot, "9999999999", unit="kg")
    with pytest.raises(ValidationError, match="at most 10 digits before the decimal point"):
        count(people, lot, "99999999999", unit="mg")
    assert count(people, lot, "9999999", unit="g").balance == D("9999999000")


def test_a_use_and_a_use_up_at_once_never_leave_a_use_on_a_used_up_lot(people, monkeypatch):
    lot = stocked(people, quantity="10")
    outcome = run_interleaved(
        monkeypatch,
        services,
        "record_event",
        lambda: services.use_up_reagent(
            actor=people["reviewer"],
            reagent=lot,
            expected_revision=fresh(lot).revision,
            reason="Finished",
        ),
        lambda: use(people, lot, "1"),
    )
    assert isinstance(outcome["first"], ReagentLot)
    assert isinstance(outcome["second"], ValidationError)
    assert "recorded as used up" in outcome["second"].messages[0]
    assert [(e.kind, e.balance) for e in entries(lot)] == [
        ("received", D("10")),
        ("written_off", D("0")),
    ]
