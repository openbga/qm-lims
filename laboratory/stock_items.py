"""Stock items: the reagents, reference standards, prepared solutions and consumables the
laboratory keeps in stock, whatever the lot, and what is left of them across their lots.

A reagent lot names its stock item when it is recorded or later, while it is neither rejected nor
used up; a consumable lot is recorded from its item (``consumables``). What is in stock of an
item is what is left of its lots neither rejected nor used up and within their last day of use,
converted exactly to the item's unit: the released lots and the lots awaiting release, which are
on their way to use (a lot rejected later writes its stock off), and for a consumable its lots
not past their expiry date, which need no release. A lot past its last day of use, or whose stock
is not counted, is listed and not added. An item is to reorder (or to prepare again) once that is
at or below its reorder level. These are product choices: none of the sources read sets a stock
level or a reorder point (docs/regulations.md).
"""

from dataclasses import dataclass, field
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from psycopg.errors import UniqueViolation

from core.audit import record_event, snapshot
from core.services import require_role

from . import stock
from .consumables import with_left
from .eligibility import failed_in_use_exists, with_stock
from .models import ConsumableLot, ReagentLot, StockItem, StockItemKind
from .services import (
    RECORDERS,
    _bump,
    _lock,
    _lot_in_use,
    _lot_snapshot,
    latest_stock,
    lock_account,
    lock_stock_item,
)

CODE_CONSTRAINT = "stock_item_code_unique"
CODE_TAKEN = "Another stock item has this code."
CHANGED = "This stock item changed since you opened it. Review it and try again."
# Editable on an item: everything but its code and kind.
EDITABLE = ("name", "unit", "reorder_level", "catalogue_number", "note")


# --- What is in stock ---------------------------------------------------------------------------


@dataclass
class ItemStock:
    """What is in stock of one item, in its unit: the released lots and the lots awaiting release
    added up (a consumable's lots, which need no release, count as released), and how many lots
    neither rejected nor used up were left out, and why."""

    unit: str
    consumable: bool = False
    released: Decimal = Decimal(0)
    awaiting: Decimal = Decimal(0)
    added: int = 0
    not_counted: int = 0
    past_last_day: int = 0
    other_unit: int = 0
    failed_in_use: int = 0
    standing: dict = field(default_factory=dict)  # {lot id: why it is or is not added}

    @property
    def total(self):
        return self.released + self.awaiting

    @property
    def left_out(self):
        return self.not_counted + self.past_last_day + self.other_unit + self.failed_in_use


def to_reorder(item, held):
    """Whether ``item`` is at or below its reorder level with ``held`` (its ``ItemStock``)."""
    return item.reorder_level is not None and held.total <= item.reorder_level


ADDED = {ReagentLot.State.RELEASED: "Released", ReagentLot.State.RECEIVED: "Awaiting release"}
IN_STOCK = "In stock"
NOT_COUNTED = "Not added: its stock is not counted"
PAST_LAST_DAY = "Not added: past its last day of use"
PAST_EXPIRY = "Not added: past its expiry date"
OTHER_UNIT = "Not added: counted in a unit of another kind"
FAILED_IN_USE = "Not added: it failed a check of it in use"


def _consumable_stock(held, today):
    """Add up the consumable lots not used up of the items in ``held``: those past their expiry
    date are listed, not added."""
    lots = with_left(
        ConsumableLot.objects.filter(item_id__in=held, used_up_at__isnull=True)
    ).values("pk", "item_id", "expiry_date", "left", "left_unit")
    for lot in lots:
        found = held[lot["item_id"]]
        if lot["expiry_date"] is not None and lot["expiry_date"] < today:
            found.past_last_day += 1
            found.standing[lot["pk"]] = PAST_EXPIRY
            continue
        value = stock.convert(lot["left"], lot["left_unit"], found.unit)
        if value is None:  # not expected: a lot is received in a unit of its item's kind
            found.other_unit += 1
            found.standing[lot["pk"]] = OTHER_UNIT
            continue
        found.released += value
        found.added += 1
        found.standing[lot["pk"]] = IN_STOCK


def item_stock(items, today=None):
    """``{item id: ItemStock}`` for ``items``, read in one query over their reagent lots neither
    rejected nor used up (``with_stock``) and one over their consumable lots not used up."""
    today = today or timezone.localdate()
    held = {
        item.pk: ItemStock(unit=item.unit, consumable=item.kind == StockItemKind.CONSUMABLE)
        for item in items
    }
    consumables = {pk: found for pk, found in held.items() if found.consumable}
    if consumables:
        _consumable_stock(consumables, today)
    lots = with_stock(
        ReagentLot.objects.filter(
            item_id__in=[pk for pk in held if pk not in consumables], used_up_at__isnull=True
        ).exclude(state=ReagentLot.State.REJECTED)
    ).annotate(failed_in_use=failed_in_use_exists() & Q(culture_medium=True))
    lots = lots.values(
        "pk", "item_id", "state", "last_use_on", "stock_left", "stock_unit", "failed_in_use"
    )
    for lot in lots:
        found = held[lot["item_id"]]
        if lot["stock_left"] is None:
            found.not_counted += 1
            found.standing[lot["pk"]] = NOT_COUNTED
            continue
        if lot["last_use_on"] < today:
            found.past_last_day += 1
            found.standing[lot["pk"]] = PAST_LAST_DAY
            continue
        if lot["failed_in_use"]:
            found.failed_in_use += 1
            found.standing[lot["pk"]] = FAILED_IN_USE
            continue
        value = stock.convert(lot["stock_left"], lot["stock_unit"], found.unit)
        if value is None:
            found.other_unit += 1
            found.standing[lot["pk"]] = OTHER_UNIT
            continue
        if lot["state"] == ReagentLot.State.RELEASED:
            found.released += value
        else:
            found.awaiting += value
        found.added += 1
        found.standing[lot["pk"]] = ADDED[lot["state"]]
    return held


def items_to_reorder(today=None):
    """The items with a reorder level at or below it, by code, each with its ``ItemStock``."""
    items = list(StockItem.objects.filter(reorder_level__isnull=False).order_by("code", "pk"))
    held = item_stock(items, today)
    return [(item, held[item.pk]) for item in items if to_reorder(item, held[item.pk])]


def stock_text(item, held):
    """What is in stock of an item, in words: "0.45 L (0.2 L released, 0.25 L awaiting
    release)"; the parts only when both are there."""
    text = stock.quantity_text(held.total, item.unit)
    if held.released and held.awaiting:
        text += (
            f" ({stock.quantity_text(held.released, item.unit)} released, "
            f"{stock.quantity_text(held.awaiting, item.unit)} awaiting release)"
        )
    elif held.awaiting:
        text += " (awaiting release)"
    return text


def left_out_text(held):
    """The lots in use not added, in words: "1 not counted; 2 past the last day of use"."""
    parts = [
        (held.not_counted, "not counted"),
        (
            held.past_last_day,
            "past the expiry date" if held.consumable else "past the last day of use",
        ),
        (held.other_unit, "counted in a unit of another kind"),
        (held.failed_in_use, "failed a check in use"),
    ]
    return "; ".join(f"{count} {what}" for count, what in parts if count)


# --- The register -------------------------------------------------------------------------------


def _reason(reason, what):
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError(f"Give the reason for {what}.")
    return reason


def _level(level):
    if level is not None and level <= 0:
        raise ValidationError({"reorder_level": "The reorder level is above zero."})
    return level


def _unit(unit):
    if unit not in dict(stock.STOCK_UNITS):
        raise ValidationError({"unit": "Choose the unit from the list."})
    return unit


def add_stock_item(
    *, actor, code, name, kind, unit, reorder_level=None, catalogue_number="", note="", reason
):
    """Add a reagent, reference standard, prepared solution or consumable to the stock items,
    with the unit its lots' stock is added up in and an optional reorder level. Its code and kind
    never change afterwards."""
    require_role(actor, *RECORDERS)
    reason = _reason(reason, "adding the stock item")
    code = (code or "").strip()
    if kind not in StockItemKind.values:
        raise ValidationError({"kind": "Choose the kind from the list."})
    _unit(unit)
    _level(reorder_level)
    try:
        with transaction.atomic():
            lock_account(actor)
            if StockItem.objects.filter(code__iexact=code).exists():
                raise ValidationError({"code": CODE_TAKEN})
            item = StockItem(
                code=code,
                name=(name or "").strip(),
                kind=kind,
                unit=unit,
                reorder_level=reorder_level,
                catalogue_number=(catalogue_number or "").strip(),
                note=(note or "").strip(),
                recorded_by=actor,
            )
            item.full_clean(validate_constraints=False)
            item.save()
            record_event(
                actor=actor,
                action="stock_item.added",
                obj=item,
                after=snapshot(item),
                reason=reason,
            )
            return item
    except IntegrityError as exc:
        # Only a concurrent insert of the same code is expected; anything else is a real fault.
        cause = exc.__cause__
        if not (
            isinstance(cause, UniqueViolation) and cause.diag.constraint_name == CODE_CONSTRAINT
        ):
            raise
        raise ValidationError({"code": CODE_TAKEN}) from exc


@transaction.atomic
def change_stock_item(*, actor, item, expected_revision, reason, **values):
    """Change a stock item's name, unit, reorder level, catalogue number or note, with a reason.
    Refused when the item changed since the page was opened; its unit changes only while no lot
    names it."""
    require_role(actor, *RECORDERS)
    reason = _reason(reason, "the change")
    unknown = set(values) - set(EDITABLE)
    if unknown:
        raise ValidationError(f"These cannot be changed: {', '.join(sorted(unknown))}.")
    lock_account(actor)
    item = lock_stock_item(item)
    if item.revision != expected_revision:
        raise ValidationError(CHANGED)
    values = {
        name: value.strip() if isinstance(value, str) else value for name, value in values.items()
    }
    changes = {name: value for name, value in values.items() if value != getattr(item, name)}
    if not changes:
        raise ValidationError("Nothing was changed.")
    if "unit" in changes:
        _unit(changes["unit"])
        if has_lots(item):
            raise ValidationError(
                {"unit": "Lots name this stock item: its unit no longer changes."}
            )
    if "reorder_level" in changes:
        _level(changes["reorder_level"])
    before = snapshot(item)
    for name, value in changes.items():
        setattr(item, name, value)
    item.revision += 1
    item.full_clean(validate_constraints=False)
    item.save()
    record_event(
        actor=actor,
        action="stock_item.changed",
        obj=item,
        before=before,
        after=snapshot(item),
        reason=reason,
    )
    return item


def has_lots(item):
    """Whether any lot names ``item``: a reagent lot, or a consumable lot of a consumable."""
    return item.lots.exists() or item.consumable_lots.exists()


# --- The stock item of a lot ----------------------------------------------------------------------


def lot_item_refusal(lot, item):
    """Why ``lot`` cannot name ``item`` now, or "": the lot's stock, when it is counted, is in a
    unit of the item's kind."""
    latest = latest_stock(lot)
    return stock.item_refusal(item, lot.kind, latest.unit if latest else "")


@transaction.atomic
def set_lot_item(*, actor, reagent, item, expected_revision, reason=""):
    """Name, change or clear (``item`` None) the stock item of a lot neither rejected nor used
    up. A change or a removal of the item the lot named gives a reason."""
    require_role(actor, *RECORDERS)
    lock_account(actor)
    lot = _lock(ReagentLot, reagent)
    if lot.revision != expected_revision:
        raise ValidationError("This lot changed since you opened it. Review it and try again.")
    _lot_in_use(lot)
    if item is not None:
        item = lock_stock_item(item)
    if (item.pk if item else None) == lot.item_id:
        raise ValidationError(
            "The lot already names this stock item." if item else "The lot names no stock item."
        )
    reason = (reason or "").strip()
    if lot.item_id is not None and not reason:
        raise ValidationError("Give the reason for changing the lot's stock item.")
    refusal = lot_item_refusal(lot, item)
    if refusal:
        raise ValidationError(refusal)
    before = _lot_snapshot(lot)
    _bump(lot, item=item)
    record_event(
        actor=actor,
        action="reagent.stock_item",
        obj=lot,
        before=before,
        after={**_lot_snapshot(lot), "stock_item": item.code if item else ""},
        reason=reason,
    )
    return lot


def level_text(item):
    return stock.quantity_text(item.reorder_level, item.unit) if item.reorder_level else ""
