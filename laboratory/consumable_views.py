"""Consumable lots: the lots of consumables received into stock, what is left of each, its uses,
stock counts and write-offs (HTTP only; rules in ``consumables``)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from core.services import require_role

from . import consumables
from .forms import ConsumableLotForm, ConsumableWriteOffForm, StockCountForm, StockUseForm
from .models import ConsumableLot, StockItem, StockItemKind
from .services import ANY_SCIENTIFIC, RECORDERS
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
    refused,
    roles_of,
    run_form,
    section,
    status,
    when,
)
from .views import crumbs

SECTION = "Consumables"
LOT_STATUS = [
    ("in_stock", "In stock (not past the expiry date)"),
    ("expiring", f"Expiring within {consumables.EXPIRING_DAYS} days"),
    ("expired", "Past the expiry date, not written off"),
    ("used_up", "Used up or written off"),
]
# Stock entries shown on a lot's page, newest first.
ENTRIES_SHOWN = 50
EMPTIED = " Nothing is left: the lot is recorded as used up."
EXPIRED = "Past its expiry date: the lot is not used. Write off what is left."


def _crumbs(*pairs):
    return crumbs((SECTION, reverse("laboratory:consumable_list")), *pairs)


def _lot_url(lot):
    return reverse("laboratory:consumable_detail", args=[lot.pk])


def _can(user, roles):
    return bool(roles_of(user) & set(roles))


def _left_cell(lot, left, unit, today):
    """What is left of a lot not used up: in the danger tone once it is past its expiry date."""
    if lot.used_up_at is not None or left is None:
        return ""
    text = quantity_text(left, unit)
    if lot.expired(today):
        return critical("Expired", "danger", text)
    return text


@login_required
@require_http_methods(["GET"])
def consumable_list(request):
    access(request.user)
    today = timezone.localdate()
    form, data = make_filter(request, LOT_STATUS)
    queryset = ConsumableLot.objects.select_related("item")
    if data.get("q"):
        q = data["q"]
        queryset = queryset.filter(
            Q(identifier__icontains=q)
            | Q(item__code__icontains=q)
            | Q(item__name__icontains=q)
            | Q(lot_number__icontains=q)
            | Q(supplier__icontains=q)
        )
    queryset = consumables.with_left(consumables.lot_filter(queryset, data.get("status"), today))
    page, sort, descending = paginate(
        request,
        queryset,
        {
            # By the item's code, then the lot's number: CN-VIAL-2 before CN-VIAL-10.
            "identifier": ["item__code", "number", "pk"],
            "received": ["received_on", "pk"],
            "expiry": ["expiry_date", "pk"],
        },
        "identifier",
    )
    rows = []
    for lot in page:
        state = consumables.standing(lot, today)
        rows.append(
            [
                cell(lot.identifier, _lot_url(lot), sub=lot.item.name, identifier=True),
                lot.lot_number,
                calendar_day(lot.received_on),
                calendar_day(lot.expiry_date) if lot.expiry_date else "",
                _left_cell(lot, lot.left, lot.left_unit, today),
                status(state.label, state.tone),
            ]
        )
    recorder = _can(request.user, RECORDERS)
    return list_page(
        request,
        title=SECTION,
        intro="The lots of consumables received into stock, such as vials, filters, pipette "
        "tips and swabs, with what is left of each. A lot past its expiry date is not used: "
        "write off what is left of it.",
        noun="lots",
        columns=[
            ("Lot", "identifier", False),
            ("Supplier lot", None, False),
            ("Received", "received", False),
            ("Expiry date", "expiry", False),
            ("In stock", None, True),
            ("State", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "consumable lot", "href": reverse("laboratory:consumable_new")}
        if recorder
        else None,
        empty_body="Add the consumables you keep as stock items of the consumable kind, then "
        "record each lot as it is received.",
    )


def _from_item(request):
    """The consumable a new lot is started from (``?item=``), when it is one."""
    pk = request.GET.get("item", "")
    item = (
        StockItem.objects.filter(pk=pk, kind=StockItemKind.CONSUMABLE).first()
        if pk.isdigit()
        else None
    )
    return {"item": item.pk, "unit": item.unit} if item else {}


@login_required
@require_http_methods(["GET", "POST"])
def consumable_new(request):
    require_role(request.user, *RECORDERS)
    form = ConsumableLotForm(
        request.POST or None,
        initial={"received_on": timezone.localdate(), **_from_item(request)},
    )
    if request.method == "POST" and form.is_valid():
        lot, _ = run_form(
            request,
            form,
            lambda: consumables.receive_consumable(actor=request.user, **form.cleaned_data),
        )
        if lot:
            messages.success(request, f"Lot {lot.identifier} recorded in stock.")
            return redirect(_lot_url(lot))
    return form_page(
        request,
        form,
        title="New consumable lot",
        crumbs=_crumbs(("New consumable lot", None)),
        submit="Record lot",
        cancel_url=reverse("laboratory:consumable_list"),
        intro="Record a lot of a consumable received into stock: a delivery, or each supplier lot "
        "of it. It is numbered among the consumable's lots and needs no release. What is left of "
        "it is added up with the consumable's other lots against its reorder level until its "
        "expiry date.",
    )


@login_required
@require_http_methods(["GET"])
def consumable_detail(request, pk):
    access(request.user)
    lot = get_object_or_404(
        ConsumableLot.objects.select_related("item", "recorded_by", "used_up_by"), pk=pk
    )
    today = timezone.localdate()
    state = consumables.standing(lot, today)
    # The latest entries, newest first; positions run from 1 without a gap, so the latest one's
    # is the number of entries.
    entries = list(
        lot.stock_entries.select_related("recorded_by").order_by("-position")[:ENTRIES_SHOWN]
    )
    latest = entries[0] if entries else None
    live = lot.used_up_at is None
    user = request.user
    actions = [
        # Offered while the lot may be used: the service refuses a lot past its expiry date.
        action("Record use", reverse("laboratory:consumable_use", args=[lot.pk]), primary=True)
        if live and not lot.expired(today) and _can(user, ANY_SCIENTIFIC)
        else None,
        # What the server would refuse now, said in place of the use.
        refused(EXPIRED) if live and lot.expired(today) and _can(user, ANY_SCIENTIFIC) else None,
        # An expired lot's next step is its write-off; otherwise a rare, corrective one.
        action(
            "Write off",
            reverse("laboratory:consumable_write_off", args=[lot.pk]),
            primary=lot.expired(today),
            more=not lot.expired(today),
            danger=not lot.expired(today),
        )
        if live and _can(user, RECORDERS)
        else None,
        # A periodic or corrective step: under More, so the lot's next step stays in view.
        action(
            "Record stock count",
            reverse("laboratory:consumable_count", args=[lot.pk]),
            more=True,
        )
        if live and _can(user, ANY_SCIENTIFIC)
        else None,
    ]
    expiry = calendar_day(lot.expiry_date) if lot.expiry_date else "None"
    if state.label in ("Expired", "Expiring soon"):
        expiry = critical(state.label, state.tone, expiry)
    return record_page(
        request,
        identifier=lot.identifier,
        title=lot.item.name,
        crumbs=_crumbs((lot.identifier, None)),
        state=status(state.label, state.tone),
        facts=[
            fact
            for fact in [
                ("Expiry date", expiry),
                (
                    "In stock" if live else "",
                    quantity_text(latest.balance, latest.unit) if latest else "",
                ),
                (
                    "Consumable",
                    cell(
                        lot.item.code,
                        reverse("laboratory:stock_item_detail", args=[lot.item_id]),
                        sub=lot.item.name,
                        identifier=True,
                    ),
                ),
                ("Supplier lot", lot.lot_number),
                ("Supplier", lot.supplier),
                ("Received", calendar_day(lot.received_on)),
                ("Where it is kept", lot.location),
                ("Note", lot.note),
                (
                    "Used up" if lot.used_up_at else "",
                    f"{when(lot.used_up_at)} by {person(lot.used_up_by)}",
                ),
                ("Recorded by", person(lot.recorded_by)),
                ("Recorded", when(lot.recorded_at)),
                ("Revision", lot.revision),
            ]
            if fact[0]
        ],
        actions=actions,
        sections=[
            section(
                "Stock",
                [
                    ("Recorded", False),
                    ("Entry", False),
                    ("Change", True),
                    ("Left", True),
                    ("Why", False),
                    ("As given", False, "low"),
                    ("By", False, "low"),
                ],
                [
                    [
                        when(entry.recorded_at),
                        entry.get_kind_display(),
                        _signed(entry.change, entry.unit),
                        quantity_text(entry.balance, entry.unit),
                        entry.note,
                        f"{entry.entered_quantity.normalize():f} {entry.entered_unit}"
                        if entry.entered_unit
                        else "",
                        person(entry.recorded_by),
                    ]
                    for entry in entries
                ],
                "No stock entry is recorded.",
                note=f"The latest {ENTRIES_SHOWN} of {latest.position} entries, newest first."
                if latest and latest.position > ENTRIES_SHOWN
                else "",
            ),
        ],
        related=[lot],
    )


def _signed(change, unit):
    """A change to a stock: "+500 units", "−12 units", "0 units"."""
    sign = "+" if change > 0 else "−" if change < 0 else ""
    return f"{sign}{quantity_text(abs(change), unit)}"


def _pages(lot, step):
    detail = _lot_url(lot)
    return detail, _crumbs((lot.identifier, detail), (step, None))


def _refuse_used_up(request, lot, detail):
    """A lot used up takes no entry: back to its page with why."""
    if lot.used_up_at is None:
        return None
    messages.error(request, consumables.USED_UP)
    return redirect(detail)


def _refuse_expired(request, lot, detail):
    """A lot past its expiry date is not used: back to its page with why."""
    if not lot.expired(timezone.localdate()):
        return None
    messages.error(request, EXPIRED)
    return redirect(detail)


@login_required
@require_http_methods(["GET", "POST"])
def consumable_use(request, pk):
    require_role(request.user, *ANY_SCIENTIFIC)
    lot = get_object_or_404(ConsumableLot.objects.select_related("item"), pk=pk)
    detail, page_crumbs = _pages(lot, "Record use")
    refusal = _refuse_used_up(request, lot, detail) or _refuse_expired(request, lot, detail)
    if refusal:
        return refusal
    latest = consumables.latest_entry(lot)
    form = StockUseForm(request.POST or None, stock_unit=latest.unit)
    form.fields["note"].help_text = "For example the test, the batch of tests or the work."
    if request.method == "POST" and form.is_valid():
        entry, _ = run_form(
            request,
            form,
            lambda: consumables.record_consumable_use(
                actor=request.user, lot=lot, **form.cleaned_data
            ),
        )
        if entry:
            messages.success(
                request,
                f"Use recorded; {quantity_text(entry.balance, entry.unit)} left."
                + (EMPTIED if not entry.balance else ""),
            )
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Record use of {lot.identifier}",
        crumbs=page_crumbs,
        submit="Record use",
        cancel_url=detail,
        intro=f"Record a quantity of {lot.identifier} ({lot.item.name}) taken out of stock, with "
        f"what it was used for. {quantity_text(latest.balance, latest.unit)} is left. A quantity "
        "given in another unit of the same kind is converted, and using the last of it records "
        "the lot used up. A lot past its expiry date is not used.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def consumable_count(request, pk):
    require_role(request.user, *ANY_SCIENTIFIC)
    lot = get_object_or_404(ConsumableLot.objects.select_related("item"), pk=pk)
    detail, page_crumbs = _pages(lot, "Record stock count")
    refusal = _refuse_used_up(request, lot, detail)
    if refusal:
        return refusal
    latest = consumables.latest_entry(lot)
    form = StockCountForm(
        request.POST or None,
        stock_unit=latest.unit,
        initial={"expected_position": latest.position},
    )
    if request.method == "POST" and form.is_valid():
        entry, _ = run_form(
            request,
            form,
            lambda: consumables.record_consumable_count(
                actor=request.user, lot=lot, **form.cleaned_data
            ),
        )
        if entry:
            messages.success(
                request,
                f"Stock count recorded; {quantity_text(entry.balance, entry.unit)} left."
                + (EMPTIED if not entry.balance else ""),
            )
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Record stock count of {lot.identifier}",
        crumbs=page_crumbs,
        submit="Record count",
        cancel_url=detail,
        intro=f"Record everything of {lot.identifier} ({lot.item.name}) found in the laboratory. "
        f"{quantity_text(latest.balance, latest.unit)} is left in stock. What you found becomes "
        "what is left, and the entry keeps the difference with why the lot was counted. A lot "
        "found empty is recorded as used up.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def consumable_write_off(request, pk):
    require_role(request.user, *RECORDERS)
    lot = get_object_or_404(ConsumableLot.objects.select_related("item"), pk=pk)
    detail, page_crumbs = _pages(lot, "Write off")
    refusal = _refuse_used_up(request, lot, detail)
    if refusal:
        return refusal
    latest = consumables.latest_entry(lot)
    form = ConsumableWriteOffForm(
        request.POST or None, initial={"expected_position": latest.position}
    )
    if request.method == "POST" and form.is_valid():
        entry, _ = run_form(
            request,
            form,
            lambda: consumables.write_off_consumable(
                actor=request.user, lot=lot, **form.cleaned_data
            ),
        )
        if entry:
            messages.success(
                request,
                f"{quantity_text(-entry.change, entry.unit)} of {lot.identifier} written off; "
                "the lot is recorded as used up.",
            )
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Write off {lot.identifier}",
        crumbs=page_crumbs,
        submit="Write off",
        cancel_url=detail,
        intro=f"Write off what is left of {lot.identifier} ({lot.item.name}): "
        f"{quantity_text(latest.balance, latest.unit)}. Use it for a lot past its expiry date, "
        "damaged or recalled. What is left becomes zero and the lot is recorded as used up; the "
        "entry keeps the reason.",
    )
