"""Stock items: the reagents, reference standards, prepared solutions and consumables kept in
stock, what is in stock of each across its lots against its reorder level, and the stock item of
a lot (HTTP only; rules in ``stock_items``)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from catalog.units import plain
from core.services import require_role

from . import consumables, stock_items
from .eligibility import failed_in_use_exists, reagent_status, with_stock
from .forms import LotItemForm, StockItemEditForm, StockItemForm
from .models import ReagentLot, StockItem, StockItemKind
from .services import RECORDERS
from .stock import quantity_text
from .ui import (
    access,
    action,
    calendar_day,
    cell,
    critical,
    form_page,
    list_page,
    make_filter,
    paginate,
    person,
    record_page,
    roles_of,
    run_form,
    section,
    status,
    when,
)
from .views import crumbs

SECTION = "Stock items"
LOTS_SHOWN = 50
ITEM_STATUS = [
    ("reorder", "To reorder (at or below the reorder level)"),
    ("no_level", "No reorder level"),
]
WHAT_IS_ADDED = (
    "In stock adds up what is left of the item's lots neither rejected nor used up and within "
    "their last day of use: the released lots and the lots awaiting release."
)
WHAT_IS_ADDED_CONSUMABLE = (
    "In stock adds up what is left of the consumable's lots not used up and not past their "
    "expiry date."
)


def _crumbs(*pairs):
    return crumbs((SECTION, reverse("laboratory:stock_item_list")), *pairs)


def _item_url(item):
    return reverse("laboratory:stock_item_detail", args=[item.pk])


def _recorder(user):
    return bool(roles_of(user) & set(RECORDERS))


def _stock_cell(item, held, *, parts=True):
    """What is in stock of the item (with the released and awaiting parts on its page): in the
    warning tone, as to reorder, at or below its level."""
    text = stock_items.stock_text(item, held) if parts else quantity_text(held.total, item.unit)
    if stock_items.to_reorder(item, held):
        return critical("Reorder", "warning", text)
    return text


def _state(item, held):
    if item.reorder_level is None:
        return status("No reorder level", "neutral")
    if stock_items.to_reorder(item, held):
        return status("Reorder", "warning")
    return status("In stock", "success")


def _new_lot_url(item):
    """New reagent lot, new prepared solution or new consumable lot, started from the item."""
    name = {
        StockItemKind.PREPARED: "laboratory:reagent_prepare",
        StockItemKind.CONSUMABLE: "laboratory:consumable_new",
    }.get(item.kind, "laboratory:reagent_new")
    return reverse(name) + f"?item={item.pk}"


@login_required
@require_http_methods(["GET"])
def stock_item_list(request):
    access(request.user)
    form, data = make_filter(request, ITEM_STATUS)
    queryset = StockItem.objects.all()
    if data.get("q"):
        q = data["q"]
        queryset = queryset.filter(
            Q(code__icontains=q) | Q(name__icontains=q) | Q(catalogue_number__icontains=q)
        )
    match data.get("status"):
        case "reorder":
            queryset = queryset.filter(
                pk__in=[item.pk for item, _ in stock_items.items_to_reorder()]
            )
        case "no_level":
            queryset = queryset.filter(reorder_level__isnull=True)
    page, sort, descending = paginate(request, queryset, {"code": ["code", "pk"]}, "code")
    held = stock_items.item_stock(list(page))
    rows = [
        [
            cell(item.code, _item_url(item), sub=item.name, identifier=True),
            item.get_kind_display(),
            _stock_cell(item, held[item.pk], parts=False),
            stock_items.level_text(item),
            cell(str(held[item.pk].added), numeric=True),
        ]
        for item in page
    ]
    return list_page(
        request,
        title=SECTION,
        intro="The reagents, reference standards, prepared solutions and consumables kept in "
        "stock, whatever the lot, with what is in stock across their lots and the reorder level. "
        f"{WHAT_IS_ADDED} A consumable's lots count until their expiry date.",
        noun="stock items",
        columns=[
            ("Code", "code", False),
            ("Kind", None, False),
            # Left-aligned: a quantity with its unit, under a Reorder label when it is low.
            ("In stock", None, False),
            ("Reorder level", None, False),
            ("Lots added", None, True),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "stock item", "href": reverse("laboratory:stock_item_new")}
        if _recorder(request.user)
        else None,
        empty_body="Add the reagents, standards, solutions and consumables you keep in stock, "
        "then name the item when you record each lot.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def stock_item_new(request):
    require_role(request.user, *RECORDERS)
    form = StockItemForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        item, _ = run_form(
            request,
            form,
            lambda: stock_items.add_stock_item(actor=request.user, **form.cleaned_data),
        )
        if item:
            messages.success(request, f"Stock item {item.code} added.")
            return redirect(_item_url(item))
    return form_page(
        request,
        form,
        title="New stock item",
        crumbs=_crumbs(("New stock item", None)),
        submit="Add stock item",
        cancel_url=reverse("laboratory:stock_item_list"),
        intro="A stock item is a reagent, reference standard, prepared solution or consumable you "
        "keep in stock, whatever the lot. Its code and kind cannot be changed after it is added. "
        "Name it when you record each of its lots, or from a lot's page; a consumable's lots are "
        "recorded from the item. What is left of its lots is then added up in its unit.",
    )


@login_required
@require_http_methods(["GET"])
def stock_item_detail(request, pk):
    access(request.user)
    item = get_object_or_404(StockItem.objects.select_related("recorded_by"), pk=pk)
    today = timezone.localdate()
    held = stock_items.item_stock([item], today)[item.pk]
    consumable = item.kind == StockItemKind.CONSUMABLE
    if consumable:
        section_lots, note = _consumable_lots(item, held, today)
    else:
        section_lots, note = _reagent_lots(item, held, today)
    recorder = _recorder(request.user)
    lot_word = {
        StockItemKind.PREPARED: "prepared solution",
        StockItemKind.CONSUMABLE: "consumable lot",
    }.get(item.kind, "lot")
    return record_page(
        request,
        identifier=item.code,
        title=item.name,
        crumbs=_crumbs((item.code, None)),
        state=_state(item, held),
        facts=[
            fact
            for fact in [
                ("In stock", _stock_cell(item, held)),
                ("Reorder level", stock_items.level_text(item) or "None"),
                ("Kind", item.get_kind_display()),
                ("Unit", item.unit),
                (
                    "Lots not added" if held.left_out else "",
                    stock_items.left_out_text(held),
                ),
                ("Catalogue number", item.catalogue_number),
                ("Note", item.note),
                ("Added by", person(item.recorded_by)),
                ("Added", when(item.recorded_at)),
                ("Revision", item.revision),
            ]
            if fact[0]
        ],
        actions=[
            action("Edit stock item", reverse("laboratory:stock_item_edit", args=[item.pk]))
            if recorder
            else None,
            # Reordering is done outside the system; the new lot is recorded here once it comes.
            action(f"New {lot_word}", _new_lot_url(item)) if recorder else None,
        ],
        sections=[
            section(
                "Lots",
                [
                    ("Lot", False),
                    ("Expiry date" if consumable else "Last day of use", False),
                    ("In stock", True),
                    ("Added up", False),
                    ("State", False),
                ],
                section_lots,
                "No lot of this consumable is recorded. Record each lot as it is received."
                if consumable
                else "No lot names this stock item. Name it when you record a lot, or from the "
                "lot's page.",
                note=note,
            )
        ],
        related=[item],
    )


def _shown_note(note, shown, total):
    if total > shown:
        note += f" Showing {shown} of {total} lots."
    return note


def _consumable_lots(item, held, today):
    """The rows of a consumable's lots, those not used up first, the latest received first."""
    lots = consumables.with_left(item.consumable_lots.all()).order_by("-received_on", "-pk")
    in_stock = [lot for lot in lots if lot.pk in held.standing]
    others = [lot for lot in lots if lot.pk not in held.standing]
    shown = (in_stock + others)[:LOTS_SHOWN]
    rows = []
    for lot in shown:
        state = consumables.standing(lot, today)
        rows.append(
            [
                cell(
                    lot.identifier,
                    reverse("laboratory:consumable_detail", args=[lot.pk]),
                    sub=lot.lot_number,
                    identifier=True,
                ),
                calendar_day(lot.expiry_date) if lot.expiry_date else "",
                cell(
                    quantity_text(lot.left, lot.left_unit) if lot.pk in held.standing else "",
                    numeric=True,
                ),
                held.standing.get(lot.pk, ""),
                status(state.label, state.tone),
            ]
        )
    return rows, _shown_note(WHAT_IS_ADDED_CONSUMABLE, len(shown), len(lots))


def _reagent_lots(item, held, today):
    """The rows of a reagent, standard or solution item's lots, those in stock first, the latest
    received first."""
    # Lots in stock first, then the others, the latest received first.
    lots = (
        with_stock(item.lots.all())
        .annotate(failed_in_use=failed_in_use_exists())
        .order_by("-received_on", "-pk")
    )
    in_stock = [lot for lot in lots if lot.pk in held.standing]
    others = [lot for lot in lots if lot.pk not in held.standing]
    shown = (in_stock + others)[:LOTS_SHOWN]
    rows = []
    for lot in shown:
        label, tone = reagent_status(lot, today)
        left = (
            quantity_text(lot.stock_left, lot.stock_unit)
            if lot.stock_left is not None and lot.pk in held.standing
            else ""
        )
        rows.append(
            [
                cell(
                    lot.identifier,
                    reverse("laboratory:reagent_detail", args=[lot.pk]),
                    sub=lot.lot_number,
                    identifier=True,
                ),
                calendar_day(lot.last_use_on),
                cell(left, numeric=True),
                held.standing.get(lot.pk, ""),
                status(label, tone),
            ]
        )
    return rows, _shown_note(WHAT_IS_ADDED, len(shown), len(in_stock) + len(others))


@login_required
@require_http_methods(["GET", "POST"])
def stock_item_edit(request, pk):
    require_role(request.user, *RECORDERS)
    item = get_object_or_404(StockItem, pk=pk)
    detail = _item_url(item)
    form = StockItemEditForm(
        request.POST or None,
        item=item,
        initial={
            "name": item.name,
            "unit": item.unit,
            "reorder_level": plain(item.reorder_level) if item.reorder_level else None,
            "catalogue_number": item.catalogue_number,
            "note": item.note,
            "expected_revision": item.revision,
        },
    )
    if request.method == "POST" and form.is_valid():
        values = dict(form.cleaned_data)
        expected, reason = values.pop("expected_revision"), values.pop("reason")
        done, _ = run_form(
            request,
            form,
            lambda: stock_items.change_stock_item(
                actor=request.user,
                item=item,
                expected_revision=expected,
                reason=reason,
                **values,
            ),
        )
        if done:
            messages.success(request, f"Stock item {done.code} changed.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Edit stock item {item.code}",
        crumbs=_crumbs((item.code, detail), ("Edit", None)),
        submit="Save changes",
        cancel_url=detail,
        intro=f"Change the name, unit, reorder level, catalogue number or note of {item.code}, "
        "with the reason. Its code and kind do not change, and its unit only while no lot names "
        "it. Planning lists the item to reorder once what is in stock across its lots is at or "
        "below the reorder level.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def reagent_stock_item(request, pk):
    require_role(request.user, *RECORDERS)
    lot = get_object_or_404(ReagentLot.objects.select_related("item"), pk=pk)
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    if lot.state == ReagentLot.State.REJECTED or lot.used_up_at is not None:
        messages.error(request, "The lot is rejected or used up: its stock item no longer changes.")
        return redirect(detail)
    step = "Change stock item" if lot.item_id else "Set stock item"
    form = LotItemForm(
        request.POST or None,
        initial={"item": lot.item_id, "expected_revision": lot.revision},
    )
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: stock_items.set_lot_item(
                actor=request.user,
                reagent=lot,
                item=form.cleaned_data["item"],
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(
                request,
                f"Lot {done.identifier} is a lot of {done.item.code}."
                if done.item_id
                else f"Lot {done.identifier} names no stock item.",
            )
            return redirect(detail)
    now = f"It is a lot of {lot.item.code} ({lot.item.name}). " if lot.item_id else ""
    return form_page(
        request,
        form,
        title=f"{step} of {lot.identifier}",
        crumbs=crumbs(
            ("Reagents and standards", reverse("laboratory:reagent_list")),
            (lot.identifier, detail),
            (step, None),
        ),
        submit="Save stock item",
        cancel_url=detail,
        intro=f"{now}What is left of {lot.identifier} ({lot.name}, lot {lot.lot_number}) is "
        "added up with the other lots of the stock item it names, against the item's reorder "
        "level. The item is of the lot's kind, and a lot whose stock is counted names an item "
        "added up in a unit of the same kind.",
    )
