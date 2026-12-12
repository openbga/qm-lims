"""Consumables in stock: lots of the vials, filters, pipette tips, swabs and other consumables the
laboratory keeps, received into stock, used, counted and written off.

A consumable is a stock item of the consumable kind (``stock_items``). Each lot of it received,
a delivery or one supplier lot of a delivery, is recorded with the quantity received in a unit
of the kind the item is added up in (mass, volume or units), the supplier and the supplier's lot
number when the packaging gives them, an optional expiry date and where it is kept. It needs no
release. What is left of it goes down by the quantities used, each with what it was used for,
becomes what a stock count found, and is written off with a reason (damaged, past its expiry
date); the lot is recorded as used up once nothing is left. A lot past its expiry date is not
used: it is written off. Every entry is kept (migration 0016).

What is in stock of the item adds up what is left of its lots not used up and not past their
expiry date (``stock_items.item_stock``), against its reorder level. These are product choices:
none of the sources read sets how consumables are counted, a stock level or a reorder point
(docs/regulations.md). Recording a lot locks the account and the item; a use, count or write-off
locks the account and the lot, so what is left is read under the lock every writer takes.
"""

import datetime
from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max, OuterRef, Q, Subquery
from django.utils import timezone

from catalog.units import plain
from core.audit import record_event, snapshot
from core.services import require_role

from . import stock
from .models import ConsumableLot, ConsumableStockEntry, StockItemKind
from .services import ANY_SCIENTIFIC, RECORDERS, _bump, lock_account, lock_stock_item

CONSUMABLE = StockItemKind.CONSUMABLE
CHANGED = (
    "The stock of this lot changed since you opened this page. Check your entry against the "
    "latest entries and record it again."
)
USED_UP = "The lot is recorded as used up: nothing is left in stock."
# Within this many days of its expiry date a lot is listed as expiring soon.
EXPIRING_DAYS = 30


def latest_entry(lot):
    """The lot's latest stock entry: its balance is what is left."""
    return ConsumableStockEntry.objects.filter(lot_id=lot.pk).order_by("-position").first()


def with_left(queryset):
    """Consumable lots annotated with what is left (``left``), its unit (``left_unit``) and the
    kind of their latest entry (``last_kind``)."""
    latest = ConsumableStockEntry.objects.filter(lot=OuterRef("pk")).order_by("-position")
    return queryset.annotate(
        left=Subquery(latest.values("balance")[:1]),
        left_unit=Subquery(latest.values("unit")[:1]),
        last_kind=Subquery(latest.values("kind")[:1]),
    )


@dataclass(frozen=True)
class Standing:
    """A lot's state for its pages: a label and a tone of the status component."""

    label: str
    tone: str


def standing(lot, today=None):
    """Used up, written off, expired, expiring soon or in stock."""
    today = today or timezone.localdate()
    if lot.used_up_at is not None:
        # Read from ``with_left`` where the lot was annotated, otherwise from its entries.
        kind = getattr(lot, "last_kind", None) or latest_entry(lot).kind
        if kind == ConsumableStockEntry.Kind.WRITTEN_OFF:
            return Standing("Written off", "neutral")
        return Standing("Used up", "neutral")
    if lot.expired(today):
        return Standing("Expired", "danger")
    if lot.expiry_date is not None and lot.expiry_date <= today + datetime.timedelta(
        days=EXPIRING_DAYS
    ):
        return Standing("Expiring soon", "warning")
    return Standing("In stock", "success")


def lot_filter(queryset, key, today=None):
    """The lots of a list filter: in stock, expiring within 30 days, past their expiry date with
    something left, used up; every lot otherwise."""
    today = today or timezone.localdate()
    live = queryset.filter(used_up_at__isnull=True)
    match key:
        case "in_stock":
            return live.filter(Q(expiry_date__isnull=True) | Q(expiry_date__gte=today))
        case "expiring":
            return live.filter(
                expiry_date__gte=today,
                expiry_date__lte=today + datetime.timedelta(days=EXPIRING_DAYS),
            )
        case "expired":
            return live.filter(expiry_date__lt=today)
        case "used_up":
            return queryset.filter(used_up_at__isnull=False)
    return queryset


def expiring_lots(today, until):
    """Lots not used up whose expiry date falls from ``today`` to ``until``, soonest first."""
    return ConsumableLot.objects.filter(
        used_up_at__isnull=True, expiry_date__gte=today, expiry_date__lte=until
    ).select_related("item")


# --- Recording ------------------------------------------------------------------------------


def _note(note, refusal):
    note = (note or "").strip()
    if not note:
        raise ValidationError(refusal)
    return note


def _entered(quantity):
    """A quantity as given: at most 10 digits before the decimal point and 6 after it."""
    if abs(quantity).adjusted() >= 10 or quantity.normalize().as_tuple().exponent < -6:
        raise ValidationError(
            "A quantity has at most 10 digits before the decimal point and 6 after it."
        )
    return quantity


def _append(lot, actor, kind, change, *, unit="", note="", entered=None):
    """Append an entry to the locked ``lot``: ``change`` in the unit it was received in (``unit``
    for the first entry)."""
    latest = latest_entry(lot)
    entry = ConsumableStockEntry(
        lot=lot,
        position=latest.position + 1 if latest else 1,
        kind=kind,
        change=change,
        balance=(latest.balance if latest else 0) + change,
        unit=latest.unit if latest else unit,
        entered_quantity=entered[0] if entered else None,
        entered_unit=entered[1] if entered else "",
        note=note,
        recorded_by=actor,
    )
    if abs(entry.balance).adjusted() >= stock.DIGITS - stock.PLACES:
        raise ValidationError(
            f"Lot {lot.identifier}: a quantity in stock has at most "
            f"{stock.DIGITS - stock.PLACES} digits before the decimal point."
        )
    entry.save()
    return entry


def _record(entry):
    """A stock entry for an audit event."""
    return {
        "stock": {
            "entry": entry.pk,
            "kind": entry.kind,
            "change": plain(entry.change),
            "left": plain(entry.balance),
            "unit": entry.unit,
            **(
                {"given": f"{plain(entry.entered_quantity)} {entry.entered_unit}"}
                if entry.entered_unit
                else {}
            ),
        }
    }


def _settle(lot, actor, entry, reason):
    """A lot that ``entry`` left with nothing is recorded as used up, under the caller's lock and
    after the entry's own audit event."""
    if entry.balance != 0:
        return
    before = snapshot(lot)
    _bump(lot, used_up_at=timezone.now(), used_up_by=actor)
    record_event(
        actor=actor,
        action="consumable.used_up",
        obj=lot,
        before=before,
        after=snapshot(lot),
        reason=reason,
    )


def _lock_lot(lot):
    """Lock the lot FOR NO KEY UPDATE (its entries' foreign keys take FOR KEY SHARE at commit),
    refused once it is used up."""
    lot = ConsumableLot.objects.select_for_update(no_key=True).get(pk=lot.pk)
    if lot.used_up_at is not None:
        raise ValidationError(USED_UP)
    return lot


def _stale(lot, latest, expected_position):
    if (latest.position if latest else 0) != expected_position:
        raise ValidationError(CHANGED)


@transaction.atomic
def receive_consumable(
    *,
    actor,
    item,
    quantity,
    unit,
    received_on,
    expiry_date=None,
    lot_number="",
    supplier="",
    location="",
    note="",
):
    """Record a lot of a consumable received into stock, with the quantity received in a unit
    of the kind its item is added up in. Its identifier is the item's code and the next number
    among the item's lots."""
    require_role(actor, *RECORDERS)
    if item is None:
        raise ValidationError({"item": "Choose the consumable."})
    if quantity is None or quantity <= 0:
        raise ValidationError({"quantity": "The quantity received is above zero."})
    _entered(quantity)
    today = timezone.localdate()
    if received_on is None or received_on > today:
        raise ValidationError({"received_on": "The lot is received today or earlier."})
    if expiry_date is not None and expiry_date < received_on:
        raise ValidationError({"expiry_date": "The expiry date is not before the receipt."})
    lock_account(actor)
    item = lock_stock_item(item)
    if item.kind != CONSUMABLE:
        raise ValidationError(
            {"item": f"Stock item {item.code} is not a consumable: record its lots as reagents."}
        )
    if unit not in dict(stock.STOCK_UNITS):
        raise ValidationError({"unit": "Choose the unit from the list."})
    refusal = stock.item_refusal(item, CONSUMABLE, unit)
    if refusal:
        raise ValidationError({"unit": refusal})
    number = (item.consumable_lots.aggregate(last=Max("number"))["last"] or 0) + 1
    lot = ConsumableLot(
        item=item,
        number=number,
        identifier=f"{item.code}-{number}",
        lot_number=(lot_number or "").strip(),
        supplier=(supplier or "").strip(),
        received_on=received_on,
        expiry_date=expiry_date,
        location=(location or "").strip(),
        note=(note or "").strip(),
        recorded_by=actor,
    )
    lot.full_clean(validate_constraints=False)
    lot.save()
    entry = _append(lot, actor, ConsumableStockEntry.Kind.RECEIVED, quantity, unit=unit)
    record_event(
        actor=actor,
        action="consumable.received",
        obj=lot,
        after={**snapshot(lot), "item": item.code, **_record(entry)},
    )
    return lot


@transaction.atomic
def record_consumable_use(*, actor, lot, quantity, unit, note):
    """Record a quantity of a lot taken out of stock, with what it was used for. Refused for a
    lot used up or past its expiry date, and beyond what is left; the last of it records the lot
    used up."""
    require_role(actor, *ANY_SCIENTIFIC)
    note = _note(note, "Say what the quantity was used for.")
    if quantity is None or quantity <= 0:
        raise ValidationError("The quantity used is above zero.")
    _entered(quantity)
    lock_account(actor)
    lot = _lock_lot(lot)
    if lot.expired(timezone.localdate()):
        raise ValidationError(
            f"Lot {lot.identifier} is past its expiry date ({lot.expiry_date.isoformat()}): it "
            "is not used. Write off what is left."
        )
    latest = latest_entry(lot)
    value = stock.in_stock_unit(quantity, unit, latest.unit, lot.identifier)
    if value > latest.balance:
        raise ValidationError(
            f"Only {stock.quantity_text(latest.balance, latest.unit)} of lot {lot.identifier} "
            "is left in stock. Record a stock count first if more is there."
        )
    entry = _append(
        lot, actor, ConsumableStockEntry.Kind.USED, -value, note=note, entered=(quantity, unit)
    )
    record_event(actor=actor, action="consumable.used", obj=lot, after=_record(entry), reason=note)
    _settle(lot, actor, entry, "Nothing is left in stock.")
    return entry


@transaction.atomic
def record_consumable_count(*, actor, lot, quantity, unit, note, expected_position):
    """Record what a count found of a lot not used up, with why it was counted: what is left
    becomes the quantity found, and the entry keeps the difference. Refused once another entry
    was recorded since the page was opened (``expected_position``). Found empty, the lot is
    recorded as used up."""
    require_role(actor, *ANY_SCIENTIFIC)
    note = _note(note, "Say why the lot was counted.")
    if quantity is None or quantity < 0:
        raise ValidationError("The quantity found is zero or more.")
    _entered(quantity)
    lock_account(actor)
    lot = _lock_lot(lot)
    latest = latest_entry(lot)
    _stale(lot, latest, expected_position)
    found = stock.in_stock_unit(quantity, unit, latest.unit, lot.identifier)
    entry = _append(
        lot,
        actor,
        ConsumableStockEntry.Kind.COUNTED,
        found - latest.balance,
        note=note,
        entered=(quantity, unit),
    )
    record_event(
        actor=actor, action="consumable.counted", obj=lot, after=_record(entry), reason=note
    )
    _settle(lot, actor, entry, f"Nothing was found in a stock count: {note}")
    return entry


@transaction.atomic
def write_off_consumable(*, actor, lot, reason, expected_position):
    """Write off what is left of a lot not used up, with the reason (damaged, past its expiry
    date, recalled ...): what is left becomes zero and the lot is recorded as used up."""
    require_role(actor, *RECORDERS)
    reason = _note(reason, "Give the reason for writing the lot off.")
    lock_account(actor)
    lot = _lock_lot(lot)
    latest = latest_entry(lot)
    _stale(lot, latest, expected_position)
    entry = _append(lot, actor, ConsumableStockEntry.Kind.WRITTEN_OFF, -latest.balance, note=reason)
    record_event(
        actor=actor,
        action="consumable.written_off",
        obj=lot,
        after=_record(entry),
        reason=reason,
    )
    _settle(lot, actor, entry, f"Written off: {reason}")
    return entry
