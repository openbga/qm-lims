"""Stock items: the register of reagents, reference standards and prepared solutions kept in
stock, the stock item of each lot, what is in stock of an item across its lots against its
reorder level, planning's reorder reminders, and the guards that keep the register's history
(synthetic data only)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from core.models import AuditEvent
from laboratory import services, stock_items
from laboratory.models import ReagentLot, StockItem
from planning import reminders

from .helpers import make_reagent, make_solution, run_interleaved

pytestmark = pytest.mark.django_db(transaction=True)

D = Decimal
# A revision ahead of any a test reaches, for direct updates the guards are checked with.
AHEAD = 99


def today():
    return timezone.localdate()


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def add(people, code="SI-ACN", who="analyst", **values):
    defaults = {
        "name": "Synthetic acetonitrile",
        "kind": "reagent",
        "unit": "L",
        "reorder_level": None,
        "catalogue_number": "",
        "note": "",
        "reason": "Synthetic stock item",
    }
    return stock_items.add_stock_item(actor=people[who], code=code, **(defaults | values))


def change(people, item, who="analyst", reason="Synthetic change", **values):
    item = fresh(item)
    return stock_items.change_stock_item(
        actor=people[who], item=item, expected_revision=item.revision, reason=reason, **values
    )


def link(people, lot, item, who="analyst", reason=""):
    lot = fresh(lot)
    return stock_items.set_lot_item(
        actor=people[who], reagent=lot, item=item, expected_revision=lot.revision, reason=reason
    )


def lot_of(people, item, identifier, quantity=None, unit="mL", **overrides):
    """A lot of ``item`` recorded with its quantity received (released unless told otherwise)."""
    values = {"item": item}
    if quantity is not None:
        values |= {"stock_quantity": D(quantity), "stock_unit": unit}
    return make_reagent(people, identifier, **values, **overrides)


def events(obj, action):
    return AuditEvent.objects.filter(
        action=action, object_type=obj._meta.label_lower, object_id=str(obj.pk)
    ).order_by("occurred_at")


# --- The register ---------------------------------------------------------------------------------


def test_an_analyst_or_quality_person_adds_a_stock_item_with_its_reorder_level(people):
    item = add(people, reorder_level=D("2.5"), catalogue_number="CAT-9", note=" 4 x 2.5 L ")
    assert (item.code, item.kind, item.unit, item.reorder_level) == (
        "SI-ACN",
        "reagent",
        "L",
        D("2.5"),
    )
    assert item.note == "4 x 2.5 L" and item.revision == 1
    added = events(item, "stock_item.added").get()
    assert added.actor == people["analyst"] and added.reason == "Synthetic stock item"
    assert added.after["reorder_level"] == "2.5" and added.after["code"] == "SI-ACN"
    add(people, "SI-STD", who="quality", kind="reference_standard", unit="mg")
    for who in ("reviewer", "auditor", "admin"):
        with pytest.raises(PermissionDenied):
            add(people, f"SI-{who}", who=who)


def test_a_stock_item_code_is_taken_whatever_its_case_and_the_level_is_above_zero(people):
    add(people)
    with pytest.raises(ValidationError, match="Another stock item has this code."):
        add(people, "si-acn")
    with pytest.raises(ValidationError, match="The reorder level is above zero."):
        add(people, "SI-ZERO", reorder_level=D("0"))
    with pytest.raises(ValidationError, match="Give the reason for adding the stock item."):
        add(people, "SI-WHY", reason=" ")
    with pytest.raises(ValidationError, match="Choose the unit from the list."):
        add(people, "SI-UNIT", unit="bottle")
    assert StockItem.objects.count() == 1


def test_a_concurrent_duplicate_code_is_refused_as_taken(people, monkeypatch):
    outcome = run_interleaved(
        monkeypatch,
        stock_items,
        "record_event",
        lambda: add(people, "SI-RACE"),
        lambda: add(people, "si-race", who="quality"),
    )
    first, second = outcome["first"], outcome["second"]
    assert isinstance(first, StockItem)
    assert isinstance(second, ValidationError) and "has this code" in str(second)
    assert StockItem.objects.count() == 1


def test_a_change_is_audited_with_its_reason_and_refused_when_stale_or_empty(people):
    item = add(people)
    stale = fresh(item)
    changed = change(people, item, reorder_level=D("1"), name=" Synthetic ACN ", who="quality")
    assert (changed.reorder_level, changed.name, changed.revision) == (D("1"), "Synthetic ACN", 2)
    event = events(item, "stock_item.changed").get()
    assert event.before["reorder_level"] is None and event.after["reorder_level"] == "1"
    assert event.reason == "Synthetic change" and event.actor == people["quality"]
    with pytest.raises(ValidationError, match="changed since you opened it"):
        stock_items.change_stock_item(
            actor=people["analyst"],
            item=stale,
            expected_revision=stale.revision,
            reason="Late",
            note="Late",
        )
    with pytest.raises(ValidationError, match="Nothing was changed."):
        change(people, item, name="Synthetic ACN")
    with pytest.raises(ValidationError, match="Give the reason for the change."):
        change(people, item, reason="", note="x")
    with pytest.raises(ValidationError, match="These cannot be changed: code, kind."):
        change(people, item, code="SI-NEW", kind="reference_standard")
    with pytest.raises(PermissionDenied):
        change(people, item, who="reviewer", note="x")
    # Clearing the level ends the reminders.
    assert change(people, item, reorder_level=None).reorder_level is None


def test_the_unit_changes_only_while_no_lot_names_the_item(people):
    item = add(people, unit="mL")
    assert change(people, item, unit="L").unit == "L"
    lot_of(people, fresh(item), "RG-1", quantity="1", unit="L")
    with pytest.raises(ValidationError, match="its unit no longer changes"):
        change(people, item, unit="mL")
    # The database refuses it too.
    with pytest.raises(DatabaseError, match="unit of a stock item changes only while no lot"):
        with transaction.atomic():
            StockItem.objects.filter(pk=item.pk).update(unit="mL", revision=10)


def test_the_database_keeps_the_code_and_kind_and_never_deletes_an_item(people):
    item = add(people)
    for values in ({"code": "SI-X"}, {"kind": "reference_standard"}):
        with pytest.raises(DatabaseError, match="code and kind of a stock item never change"):
            with transaction.atomic():
                StockItem.objects.filter(pk=item.pk).update(revision=5, **values)
    with pytest.raises(DatabaseError, match="advances its revision"):
        with transaction.atomic():
            StockItem.objects.filter(pk=item.pk).update(name="Other")
    with pytest.raises(DatabaseError, match="never deleted"):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("DELETE FROM laboratory_stockitem WHERE id = %s", [item.pk])


# --- The stock item of a lot ----------------------------------------------------------------------


def test_a_lot_is_recorded_with_a_stock_item_of_its_kind_and_kind_of_unit(people):
    item = add(people, unit="L")
    lot = lot_of(people, item, "RG-1", quantity="500", unit="mL", release=False)
    assert lot.item == item
    assert events(lot, "reagent.received").get().after["item"] == item.pk
    standard = add(people, "SI-STD", kind="reference_standard", unit="mg")
    with pytest.raises(ValidationError, match="is a reference standard: choose a stock item"):
        lot_of(people, standard, "RG-2", release=False)
    with pytest.raises(ValidationError, match="is added up in L: count the lot's stock in µL"):
        lot_of(people, item, "RG-3", quantity="5", unit="g", release=False)
    # Without a quantity the lot's stock is not counted: its first count is of the item's kind
    # of unit.
    uncounted = lot_of(people, item, "RG-4")
    with pytest.raises(ValidationError, match="count the lot's stock in µL, mL or L"):
        services.record_stock_count(
            actor=people["analyst"],
            reagent=fresh(uncounted),
            quantity=D("2"),
            unit="units",
            note="First count",
            expected_position=0,
        )
    services.record_stock_count(
        actor=people["analyst"],
        reagent=fresh(uncounted),
        quantity=D("2"),
        unit="L",
        note="First count",
        expected_position=0,
    )
    assert ReagentLot.objects.filter(item=item).count() == 2


def test_a_prepared_solution_names_a_stock_item_of_prepared_solutions(people):
    source = make_reagent(people, "RG-SRC", stock_quantity=D("500"), stock_unit="mL")
    solution_item = add(people, "SI-MP", kind="prepared_solution", unit="mL")
    solution = make_solution(
        people,
        "PREP-1",
        parent=source,
        item=solution_item,
        stock_quantity=D("1"),
        stock_unit="L",
        release=False,
    )
    assert solution.item == solution_item
    reagent_item = add(people, "SI-R", unit="mL")
    with pytest.raises(ValidationError, match="is a reagent: choose a stock item"):
        make_solution(people, "PREP-2", parent=source, item=reagent_item, release=False)
    with pytest.raises(ValidationError, match="is added up in mL: count the lot's stock in µL"):
        make_solution(
            people,
            "PREP-3",
            parent=source,
            item=solution_item,
            stock_quantity=D("4"),
            stock_unit="units",
            release=False,
        )


def test_the_database_refuses_a_lot_of_another_kind_than_its_item(people):
    standard = add(people, "SI-STD", kind="reference_standard", unit="mg")
    lot = make_reagent(people, "RG-1")
    with pytest.raises(DatabaseError, match="names a stock item of its own kind"):
        with transaction.atomic():
            ReagentLot.objects.filter(pk=lot.pk).update(item=standard, revision=AHEAD)


def test_a_lot_in_use_names_changes_or_clears_its_stock_item(people):
    first, second = add(people, "SI-A", unit="mL"), add(people, "SI-B", unit="L")
    lot = make_reagent(people, "RG-1", stock_quantity=D("250"), stock_unit="mL")
    revision = fresh(lot).revision
    linked = link(people, lot, first)
    assert linked.item == first and linked.revision == revision + 1
    event = events(lot, "reagent.stock_item").get()
    assert event.before["item"] is None and event.after["item"] == first.pk
    assert event.after["stock_item"] == "SI-A"
    with pytest.raises(ValidationError, match="Give the reason for changing the lot's stock"):
        link(people, lot, second)
    with pytest.raises(ValidationError, match="already names this stock item"):
        link(people, lot, first, reason="Again")
    assert link(people, lot, second, who="quality", reason="Wrong item").item == second
    assert link(people, lot, None, reason="Not kept in stock").item is None
    with pytest.raises(ValidationError, match="names no stock item"):
        link(people, lot, None, reason="Again")
    with pytest.raises(PermissionDenied):
        link(people, lot, first, who="reviewer")
    stale = fresh(lot)
    link(people, lot, first)
    with pytest.raises(ValidationError, match="This lot changed since you opened it"):
        stock_items.set_lot_item(
            actor=people["analyst"],
            reagent=stale,
            item=second,
            expected_revision=stale.revision,
            reason="Late",
        )


def test_a_lot_counted_in_another_kind_of_unit_or_of_another_kind_is_refused(people):
    item = add(people, unit="mL")
    counted = make_reagent(people, "RG-UNITS", stock_quantity=D("4"), stock_unit="units")
    with pytest.raises(ValidationError, match="count the lot's stock in µL, mL or L"):
        link(people, counted, item)
    standard = make_reagent(people, "RS-1", kind="reference_standard")
    with pytest.raises(ValidationError, match="is a reagent: choose a stock item"):
        link(people, standard, item)
    assert fresh(counted).item is None and fresh(standard).item is None


def test_a_rejected_or_used_up_lot_keeps_its_stock_item(people):
    item = add(people, unit="mL")
    rejected = make_reagent(people, "RG-REJ", release=False)
    services.reject_reagent(actor=people["analyst"], reagent=rejected, reason="Damaged")
    with pytest.raises(ValidationError, match="The lot is rejected"):
        link(people, rejected, item)
    used = make_reagent(people, "RG-USED", item=item)
    services.use_up_reagent(
        actor=people["analyst"],
        reagent=fresh(used),
        expected_revision=fresh(used).revision,
        reason="Empty",
    )
    with pytest.raises(ValidationError, match="recorded as used up"):
        link(people, used, None, reason="Gone")
    with pytest.raises(DatabaseError, match="stock item of a rejected or used-up reagent lot"):
        with transaction.atomic():
            ReagentLot.objects.filter(pk=used.pk).update(item=None, revision=AHEAD)


def test_a_lot_linked_while_the_items_unit_changes_waits_for_the_change(people, monkeypatch):
    item = add(people, unit="mL")
    lot = make_reagent(people, "RG-1", stock_quantity=D("250"), stock_unit="mL")
    outcome = run_interleaved(
        monkeypatch,
        stock_items,
        "record_event",
        lambda: change(people, item, who="quality", unit="g"),
        lambda: link(people, lot, item),
    )
    assert fresh(item).unit == "g"
    assert isinstance(outcome["second"], ValidationError)
    assert "added up in g" in str(outcome["second"])
    assert fresh(lot).item is None


def test_a_lot_received_while_the_items_unit_changes_waits_for_the_change(people, monkeypatch):
    item = add(people, unit="mL")
    outcome = run_interleaved(
        monkeypatch,
        stock_items,
        "record_event",
        lambda: change(people, item, who="quality", unit="g"),
        lambda: lot_of(people, fresh(item), "RG-1", quantity="250", unit="mL", release=False),
    )
    assert fresh(item).unit == "g"
    assert isinstance(outcome["second"], ValidationError)
    assert "added up in g" in str(outcome["second"])
    assert not ReagentLot.objects.filter(identifier="RG-1").exists()


def test_the_database_keeps_the_item_of_a_lot_recorded_used_up_in_the_same_change(people):
    first, second = add(people, "SI-A", unit="mL"), add(people, "SI-B", unit="mL")
    lot = make_reagent(people, "RG-1", item=first)
    with pytest.raises(DatabaseError, match="stock item of a rejected or used-up reagent lot"):
        with transaction.atomic():
            ReagentLot.objects.filter(pk=lot.pk).update(
                item=second, used_up_at=timezone.now(), used_up_by=people["analyst"], revision=AHEAD
            )


# --- What is in stock -----------------------------------------------------------------------------


def test_an_items_stock_adds_up_its_lots_in_use_in_its_unit(people):
    item = add(people, unit="L", reorder_level=D("1.5"))
    lot_of(people, item, "RG-1", quantity="500", unit="mL")
    lot_of(people, item, "RG-2", quantity="0.75", unit="L", release=False)
    lot_of(people, item, "RG-3")  # not counted
    expired = lot_of(people, item, "RG-4", quantity="2", unit="L", expiry_days=5)
    gone = lot_of(people, item, "RG-5", quantity="9", unit="L")
    services.use_up_reagent(
        actor=people["analyst"],
        reagent=fresh(gone),
        expected_revision=fresh(gone).revision,
        reason="Empty",
    )
    rejected = lot_of(people, item, "RG-6", quantity="9", unit="L", release=False)
    services.reject_reagent(actor=people["analyst"], reagent=rejected, reason="Damaged")
    later = today() + timedelta(days=10)  # RG-4 is past its last day of use then
    held = stock_items.item_stock([item], later)[item.pk]
    assert (held.released, held.awaiting, held.total) == (D("0.5"), D("0.75"), D("1.25"))
    assert (held.added, held.not_counted, held.past_last_day, held.left_out) == (2, 1, 1, 2)
    assert held.standing[expired.pk] == stock_items.PAST_LAST_DAY
    assert gone.pk not in held.standing and rejected.pk not in held.standing
    assert stock_items.to_reorder(item, held)
    assert stock_items.stock_text(item, held) == "1.25 L (0.5 L released, 0.75 L awaiting release)"
    # Today the expired lot is still within its last day of use: 3.25 L, above the level.
    now = stock_items.item_stock([item])[item.pk]
    assert now.total == D("3.25") and not stock_items.to_reorder(item, now)
    assert stock_items.items_to_reorder(later) == [(item, held)]
    assert stock_items.items_to_reorder() == []


def test_an_item_is_to_reorder_at_its_level_and_planning_reminds_it(people):
    item = add(people, unit="mL", reorder_level=D("500"))
    add(people, "SI-NONE", unit="mL")  # no level: never reminded
    lot = lot_of(people, item, "RG-1", quantity="0.6", unit="L")
    assert stock_items.items_to_reorder() == []
    services.record_stock_use(
        actor=people["analyst"], reagent=fresh(lot), quantity=D("100"), unit="mL", note="Assay"
    )
    [(found, held)] = stock_items.items_to_reorder()
    assert found == item and held.total == D("500")
    [row] = [r for r in reminders.reminders(today(), 7, kind="reorder")]
    assert (row.kind_label, row.label, row.status, row.tone) == (
        "Stock to reorder",
        "SI-ACN · Synthetic acetonitrile",
        "Reorder",
        "warning",
    )
    assert row.detail == "Reagent: 500 mL in stock, reorder at 500 mL"
    # An item with no lot in stock at all is to reorder too.
    empty = add(people, "SI-EMPTY", unit="g", reorder_level=D("10"))
    assert [i.code for i, _ in stock_items.items_to_reorder()] == ["SI-ACN", "SI-EMPTY"]
    assert stock_items.item_stock([empty])[empty.pk].total == 0
