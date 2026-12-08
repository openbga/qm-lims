"""Consumables in stock: stock items of the consumable kind, their lots received into stock,
uses, stock counts and write-offs, what is in stock of a consumable against its reorder level,
planning's reminders, and the guards that keep every entry (synthetic data only)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.utils import timezone

from core.models import AuditEvent
from laboratory import consumables, stock_items
from laboratory.forms import LotItemForm
from laboratory.models import ConsumableLot, ConsumableStockEntry, StockItem
from planning import reminders

from .helpers import make_reagent, run_interleaved

pytestmark = pytest.mark.django_db(transaction=True)

D = Decimal
AHEAD = 99


def today():
    return timezone.localdate()


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def consumable(people, code="CN-VIAL", unit="units", level=None, who="analyst"):
    return stock_items.add_stock_item(
        actor=people[who],
        code=code,
        name="Synthetic 2 mL vial",
        kind="consumable",
        unit=unit,
        reorder_level=level,
        reason="Synthetic consumable",
    )


def receive(people, item, quantity="100", unit="units", who="analyst", **values):
    return consumables.receive_consumable(
        actor=people[who],
        item=fresh(item),
        quantity=D(quantity),
        unit=unit,
        received_on=values.pop("received_on", today()),
        **values,
    )


def use(people, lot, quantity, unit="units", who="analyst", note="Synthetic HPLC run"):
    return consumables.record_consumable_use(
        actor=people[who], lot=fresh(lot), quantity=D(quantity), unit=unit, note=note
    )


def position(lot):
    return consumables.latest_entry(lot).position


def count(people, lot, quantity, unit="units", who="analyst", note="Synthetic monthly count"):
    return consumables.record_consumable_count(
        actor=people[who],
        lot=fresh(lot),
        quantity=D(quantity),
        unit=unit,
        note=note,
        expected_position=position(lot),
    )


def write_off(people, lot, who="analyst", reason="Synthetic damaged box"):
    return consumables.write_off_consumable(
        actor=people[who], lot=fresh(lot), reason=reason, expected_position=position(lot)
    )


def events(obj, action):
    return AuditEvent.objects.filter(
        action=action, object_type=obj._meta.label_lower, object_id=str(obj.pk)
    ).order_by("occurred_at")


# --- Receiving ------------------------------------------------------------------------------------


def test_a_lot_is_received_numbered_among_its_consumables_lots_and_audited(people):
    item = consumable(people)
    first = receive(
        people,
        item,
        "10",
        lot_number=" LOT-A ",
        supplier="Synthetic Supplies",
        expiry_date=today() + timedelta(days=400),
        location="Store room, shelf 2",
        note="Delivery note SYN-1",
    )
    second = receive(people, item, "5", who="quality")
    assert (first.identifier, first.number, first.lot_number) == ("CN-VIAL-1", 1, "LOT-A")
    assert (second.identifier, second.number) == ("CN-VIAL-2", 2)
    entry = consumables.latest_entry(first)
    assert (entry.kind, entry.position, entry.change, entry.balance, entry.unit) == (
        "received",
        1,
        D(10),
        D(10),
        "units",
    )
    event = events(first, "consumable.received").get()
    assert event.actor == people["analyst"]
    assert event.after["item"] == "CN-VIAL" and event.after["stock"]["left"] == "10"
    assert event.after["lot_number"] == "LOT-A"


def test_a_lot_is_received_by_an_analyst_or_quality_person_only(people):
    item = consumable(people)
    for who in ("reviewer", "auditor", "admin"):
        with pytest.raises(PermissionDenied):
            receive(people, item, who=who)
    assert not ConsumableLot.objects.exists()


def test_receipt_refuses_another_kind_of_item_unit_date_or_quantity(people):
    item = consumable(people, unit="mL")
    reagent_item = stock_items.add_stock_item(
        actor=people["analyst"],
        code="RG-ACN",
        name="Synthetic acetonitrile",
        kind="reagent",
        unit="L",
        reason="Synthetic",
    )
    with pytest.raises(ValidationError, match="not a consumable"):
        receive(people, reagent_item, "1", "L")
    with pytest.raises(ValidationError, match="added up in mL"):
        receive(people, item, "3", "units")
    with pytest.raises(ValidationError, match="today or earlier"):
        receive(people, item, "3", "L", received_on=today() + timedelta(days=1))
    with pytest.raises(ValidationError, match="not before the receipt"):
        receive(people, item, "3", "L", expiry_date=today() - timedelta(days=1))
    for quantity in ("0", "-1"):
        with pytest.raises(ValidationError, match="above zero"):
            receive(people, item, quantity, "L")
    with pytest.raises(ValidationError, match="6 after it"):
        receive(people, item, "0.0000001", "L")
    with pytest.raises(ValidationError, match="unit from the list"):
        receive(people, item, "3", "boxes")
    assert not ConsumableLot.objects.exists()
    # A unit of the item's kind is fine: the lot is counted in the unit it was received in.
    lot = receive(people, item, "2.5", "L")
    assert consumables.latest_entry(lot).unit == "L"


def test_a_lot_number_is_never_reused_and_concurrent_receipts_take_the_next(people, monkeypatch):
    item = consumable(people)
    outcome = run_interleaved(
        monkeypatch,
        consumables,
        "record_event",
        lambda: receive(people, item, "1"),
        lambda: receive(people, item, "2", who="quality"),
    )
    first, second = outcome["first"], outcome["second"]
    assert isinstance(first, ConsumableLot) and isinstance(second, ConsumableLot)
    assert {first.identifier, second.identifier} == {"CN-VIAL-1", "CN-VIAL-2"}


# --- Using, counting, writing off -------------------------------------------------------------


def test_a_use_takes_from_what_is_left_and_the_last_of_it_records_the_lot_used_up(people):
    item = consumable(people, unit="mL")
    lot = receive(people, item, "1", "L")
    entry = use(people, lot, "250", "mL", who="reviewer")
    assert (entry.kind, entry.change, entry.balance, entry.unit) == ("used", D(-0.25), D(0.75), "L")
    assert (entry.entered_quantity, entry.entered_unit) == (D(250), "mL")
    event = events(lot, "consumable.used").get()
    assert event.reason == "Synthetic HPLC run" and event.after["stock"]["given"] == "250 mL"
    with pytest.raises(ValidationError, match="Only 0.75 L of lot CN-VIAL-1 is left"):
        use(people, lot, "0.8", "L")
    with pytest.raises(ValidationError, match="give the quantity in"):
        use(people, lot, "1", "g")
    with pytest.raises(ValidationError, match="what the quantity was used for"):
        use(people, lot, "1", "mL", note="  ")
    for who in ("auditor", "admin"):
        with pytest.raises(PermissionDenied):
            use(people, lot, "1", "mL", who=who)
    last = use(people, lot, "0.75", "L")
    assert last.balance == 0
    lot = fresh(lot)
    assert lot.used_up_at is not None and lot.used_up_by == people["analyst"]
    assert lot.revision == 2
    assert events(lot, "consumable.used_up").get().reason == "Nothing is left in stock."
    assert consumables.standing(lot).label == "Used up"
    with pytest.raises(ValidationError, match="used up"):
        use(people, lot, "1", "mL")


def test_a_lot_past_its_expiry_date_is_not_used_but_written_off(people):
    item = consumable(people)
    lot = receive(
        people,
        item,
        "20",
        received_on=today() - timedelta(days=10),
        expiry_date=today() - timedelta(days=1),
    )
    assert consumables.standing(lot).label == "Expired"
    with pytest.raises(ValidationError, match="past its expiry date"):
        use(people, lot, "1")
    # On its expiry date it is still used.
    lot2 = receive(people, item, "20", expiry_date=today())
    assert use(people, lot2, "1").balance == 19
    assert consumables.standing(fresh(lot2)).label == "Expiring soon"
    entry = write_off(people, lot, reason="Synthetic: past its expiry date")
    assert (entry.kind, entry.change, entry.balance) == ("written_off", D(-20), D(0))
    lot = fresh(lot)
    assert lot.used_up_at is not None
    assert consumables.standing(lot).label == "Written off"
    assert events(lot, "consumable.written_off").get().reason == "Synthetic: past its expiry date"
    assert events(lot, "consumable.used_up").get().reason.startswith("Written off:")


def test_write_off_needs_a_reason_an_analyst_or_quality_person_and_the_latest_entry(people):
    lot = receive(people, consumable(people), "5")
    with pytest.raises(ValidationError, match="reason for writing the lot off"):
        write_off(people, lot, reason=" ")
    for who in ("reviewer", "auditor", "admin"):
        with pytest.raises(PermissionDenied):
            write_off(people, lot, who=who)
    stale = position(lot)
    use(people, lot, "1")
    with pytest.raises(ValidationError, match="changed since you opened this page"):
        consumables.write_off_consumable(
            actor=people["quality"], lot=fresh(lot), reason="Synthetic", expected_position=stale
        )
    assert write_off(people, lot, who="quality").change == D(-4)
    with pytest.raises(ValidationError, match="used up"):
        write_off(people, lot)
    assert events(lot, "consumable.written_off").count() == 1


def test_a_count_sets_what_is_left_and_keeps_the_difference(people):
    lot = receive(people, consumable(people), "100")
    use(people, lot, "10")
    entry = count(people, lot, "95", who="reviewer")
    assert (entry.kind, entry.change, entry.balance) == ("counted", D(5), D(95))
    assert events(lot, "consumable.counted").get().reason == "Synthetic monthly count"
    same = count(people, lot, "95")
    assert (same.change, same.balance) == (D(0), D(95))
    stale = position(lot)
    use(people, lot, "5")
    with pytest.raises(ValidationError, match="changed since you opened this page"):
        consumables.record_consumable_count(
            actor=people["analyst"],
            lot=fresh(lot),
            quantity=D(1),
            unit="units",
            note="Synthetic",
            expected_position=stale,
        )
    with pytest.raises(ValidationError, match="zero or more"):
        count(people, lot, "-1")
    with pytest.raises(ValidationError, match="why the lot was counted"):
        count(people, lot, "1", note="")
    for who in ("auditor", "admin"):
        with pytest.raises(PermissionDenied):
            count(people, lot, "1", who=who)
    empty = count(people, lot, "0")
    assert empty.balance == 0 and fresh(lot).used_up_at is not None
    assert events(lot, "consumable.used_up").get().reason.startswith("Nothing was found")
    with pytest.raises(ValidationError, match="used up"):
        count(people, lot, "1")


def test_a_use_and_a_count_of_one_lot_serialize_on_the_lot(people, monkeypatch):
    lot = receive(people, consumable(people), "10")
    seen = position(lot)
    outcome = run_interleaved(
        monkeypatch,
        consumables,
        "record_event",
        lambda: use(people, lot, "4"),
        lambda: consumables.record_consumable_count(
            actor=people["quality"],
            lot=fresh(lot),
            quantity=D(10),
            unit="units",
            note="Synthetic count",
            expected_position=seen,
        ),
    )
    assert isinstance(outcome["first"], ConsumableStockEntry)
    # The count waited for the use and found the page it was opened from out of date.
    assert isinstance(outcome["second"], ValidationError)
    assert "changed since you opened" in str(outcome["second"])
    assert consumables.latest_entry(lot).balance == 6


def test_two_uses_of_the_last_units_take_no_more_than_is_left(people, monkeypatch):
    lot = receive(people, consumable(people), "5")
    outcome = run_interleaved(
        monkeypatch,
        consumables,
        "record_event",
        lambda: use(people, lot, "4"),
        lambda: use(people, lot, "4", who="analyst2"),
    )
    assert isinstance(outcome["first"], ConsumableStockEntry)
    assert isinstance(outcome["second"], ValidationError) and "Only 1 unit" in str(
        outcome["second"]
    )


# --- What is in stock of a consumable ------------------------------------------------------------


def test_a_consumables_stock_adds_its_lots_not_used_up_and_not_past_their_expiry_date(people):
    item = consumable(people, unit="mL", level=D("500"))
    receive(people, item, "0.4", "L", expiry_date=today() + timedelta(days=60))
    receive(people, item, "300", "mL")
    expired = receive(
        people,
        item,
        "1",
        "L",
        received_on=today() - timedelta(days=30),
        expiry_date=today() - timedelta(days=1),
    )
    emptied = receive(people, item, "50", "mL")
    use(people, emptied, "50", "mL")
    held = stock_items.item_stock([fresh(item)])[item.pk]
    assert (held.total, held.added, held.past_last_day, held.awaiting) == (D(700), 2, 1, 0)
    assert held.standing[expired.pk] == stock_items.PAST_EXPIRY
    assert stock_items.left_out_text(held) == "1 past the expiry date"
    assert stock_items.stock_text(fresh(item), held) == "700 mL"
    assert not stock_items.to_reorder(fresh(item), held)
    write_off(people, ConsumableLot.objects.get(identifier="CN-VIAL-1"))
    held = stock_items.item_stock([fresh(item)])[item.pk]
    assert held.total == D(300) and stock_items.to_reorder(fresh(item), held)
    reorder = [r for r in reminders.reminders(today(), 30, "reorder") if "CN-VIAL" in r.label]
    assert len(reorder) == 1 and "Consumable: 300 mL in stock, reorder at 500 mL" in (
        reorder[0].detail
    )


def test_planning_reminds_of_lots_expiring_within_the_window(people):
    item = consumable(people)
    soon = receive(people, item, "5", lot_number="LOT-S", expiry_date=today() + timedelta(days=3))
    receive(people, item, "5", expiry_date=today() + timedelta(days=200))
    receive(people, item, "5")
    gone = receive(people, item, "5", expiry_date=today() + timedelta(days=2))
    write_off(people, gone)
    found = reminders.reminders(today(), 30, "consumable")
    assert [r.label for r in found] == [f"{soon.identifier} · Synthetic 2 mL vial"]
    (reminder,) = found
    assert reminder.status == "Expires in 3 days" and reminder.tone == "warning"
    assert "supplier lot LOT-S" in reminder.detail
    assert reminder.kind_label == "Consumable"


def test_a_consumable_is_never_the_item_of_a_reagent_lot(people):
    item = consumable(people, unit="mL")
    assert item not in LotItemForm().fields["item"].queryset
    with pytest.raises(ValidationError, match="is a consumable"):
        make_reagent(people, "RG-1", item=item)
    lot = make_reagent(people, "RG-2")
    with pytest.raises(DatabaseError, match="stock item of its own kind"):
        with transaction.atomic():
            type(lot).objects.filter(pk=lot.pk).update(item=item, revision=AHEAD)


def test_the_unit_of_a_consumable_changes_only_while_no_lot_names_it(people):
    item = consumable(people, unit="mL")
    item = stock_items.change_stock_item(
        actor=people["analyst"], item=item, expected_revision=1, reason="Synthetic", unit="L"
    )
    receive(people, item, "1", "L")
    assert stock_items.has_lots(fresh(item))
    with pytest.raises(ValidationError, match="its unit no longer changes"):
        stock_items.change_stock_item(
            actor=people["analyst"],
            item=fresh(item),
            expected_revision=2,
            reason="Synthetic",
            unit="mL",
        )
    with pytest.raises(DatabaseError, match="unit of a stock item changes only while no lot"):
        with transaction.atomic():
            StockItem.objects.filter(pk=item.pk).update(unit="mL", revision=AHEAD)


# --- The guards -------------------------------------------------------------------------------


def test_the_database_keeps_what_a_lot_was_received_as_and_never_deletes_it(people):
    lot = receive(people, consumable(people), "5", expiry_date=today() + timedelta(days=9))
    for values in (
        {"expiry_date": today() + timedelta(days=99)},
        {"lot_number": "OTHER"},
        {"number": 7},
    ):
        with pytest.raises(DatabaseError, match="never changes"):
            with transaction.atomic():
                ConsumableLot.objects.filter(pk=lot.pk).update(revision=AHEAD, **values)
    with pytest.raises(DatabaseError, match="advances its revision"):
        with transaction.atomic():
            ConsumableLot.objects.filter(pk=lot.pk).update(used_up_at=timezone.now())
    with pytest.raises(DatabaseError, match="never deleted"):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("DELETE FROM laboratory_consumablelot WHERE id = %s", [lot.pk])
    write_off(people, lot)
    with pytest.raises(DatabaseError, match="stays used up"):
        with transaction.atomic():
            ConsumableLot.objects.filter(pk=lot.pk).update(used_up_at=None, revision=AHEAD)


def test_the_database_records_a_lot_in_stock_with_who_used_it_up(people):
    item = consumable(people)
    values = {
        "item": item,
        "received_on": today(),
        "recorded_by": people["analyst"],
    }
    for number, extra in enumerate(
        ({"revision": 2}, {"used_up_at": timezone.now(), "used_up_by": people["analyst"]}),
        start=1,
    ):
        with pytest.raises(DatabaseError, match="recorded in stock"):
            with transaction.atomic():
                ConsumableLot.objects.create(
                    number=number, identifier=f"CN-VIAL-{number}", **values, **extra
                )
    lot = receive(people, item, "5")
    with pytest.raises(IntegrityError, match="consumable_lot_used_up_by"):
        with transaction.atomic():
            ConsumableLot.objects.filter(pk=lot.pk).update(
                used_up_at=timezone.now(), revision=AHEAD
            )


def test_the_database_refuses_a_lot_of_an_item_that_is_not_a_consumable(people):
    reagent_item = stock_items.add_stock_item(
        actor=people["analyst"],
        code="RG-X",
        name="Synthetic reagent",
        kind="reagent",
        unit="g",
        reason="Synthetic",
    )
    with pytest.raises(DatabaseError, match="lot of a consumable stock item"):
        with transaction.atomic():
            ConsumableLot.objects.create(
                item=reagent_item,
                number=1,
                identifier="RG-X-1",
                received_on=today(),
                recorded_by=people["analyst"],
            )


def test_the_database_keeps_every_stock_entry_and_its_sequence(people):
    lot = receive(people, consumable(people), "5")
    entry = consumables.latest_entry(lot)
    with pytest.raises(DatabaseError, match="append-only"):
        with transaction.atomic():
            ConsumableStockEntry.objects.filter(pk=entry.pk).update(note="Changed")
    with pytest.raises(DatabaseError, match="append-only"):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("DELETE FROM laboratory_consumablestockentry WHERE id = %s", [entry.pk])
    bad = {
        "a second receipt": {"kind": "received", "change": D(1), "balance": D(6), "position": 2},
        "another unit": {
            "kind": "used",
            "change": D(-1),
            "balance": D(4),
            "position": 2,
            "unit": "mL",
        },
        "a gap": {"kind": "used", "change": D(-1), "balance": D(4), "position": 3},
        "a wrong balance": {"kind": "used", "change": D(-1), "balance": D(3), "position": 2},
    }
    for values in bad.values():
        with pytest.raises(DatabaseError):
            with transaction.atomic():
                ConsumableStockEntry.objects.create(
                    lot=lot,
                    note="Synthetic",
                    recorded_by=people["analyst"],
                    **{"unit": "units", **values},
                )
    write_off(people, lot)
    with pytest.raises(DatabaseError, match="used-up consumable lot does not change"):
        with transaction.atomic():
            ConsumableStockEntry.objects.create(
                lot=lot,
                position=3,
                kind="counted",
                change=D(1),
                balance=D(1),
                unit="units",
                note="Synthetic",
                recorded_by=people["analyst"],
            )
