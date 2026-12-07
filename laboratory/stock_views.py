"""The stock of a reagent, reference standard or prepared solution lot: a quantity used, a stock
count and the level at which planning reminds the laboratory (``services`` records them)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from catalog.units import plain
from core.services import require_role

from . import services
from .forms import StockCountForm, StockReminderForm, StockUseForm
from .models import ReagentLot
from .services import ANY_SCIENTIFIC
from .stock import quantity_text
from .ui import form_page, run_form
from .views import crumbs

EMPTIED = " Nothing is left: the lot is recorded as used up."


def _pages(lot, step):
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    return detail, crumbs(
        ("Reagents and standards", reverse("laboratory:reagent_list")),
        (lot.identifier, detail),
        (step, None),
    )


def _left(latest):
    """What is left, in a sentence; that the stock is not counted when it is not."""
    if latest is None:
        return services.STOCK_NOT_COUNTED
    return f"{quantity_text(latest.balance, latest.unit)} is left in stock."


@login_required
@require_http_methods(["GET", "POST"])
def reagent_stock_use(request, pk):
    require_role(request.user, *ANY_SCIENTIFIC)
    lot = get_object_or_404(ReagentLot, pk=pk)
    detail, page_crumbs = _pages(lot, "Record use")
    latest = services.latest_stock(lot)
    form = StockUseForm(request.POST or None, stock_unit=latest.unit if latest else "")
    if request.method == "POST" and form.is_valid():
        entry, _ = run_form(
            request,
            form,
            lambda: services.record_stock_use(actor=request.user, reagent=lot, **form.cleaned_data),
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
        intro=f"Record a quantity of {lot.identifier} ({lot.name}, lot {lot.lot_number}) taken "
        f"out of stock, with what it was used for. {_left(latest)} The lot is released and fit "
        "for use now; a quantity given in another unit of the same kind is converted, and using "
        "the last of it records the lot used up. This records stock only: the lot's use in a "
        "test is recorded with the test's results.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def reagent_stock_count(request, pk):
    require_role(request.user, *ANY_SCIENTIFIC)
    lot = get_object_or_404(ReagentLot, pk=pk)
    detail, page_crumbs = _pages(lot, "Record stock count")
    latest = services.latest_stock(lot)
    form = StockCountForm(
        request.POST or None,
        stock_unit=latest.unit if latest else "",
        initial={"expected_position": latest.position if latest else 0},
    )
    if request.method == "POST" and form.is_valid():
        entry, _ = run_form(
            request,
            form,
            lambda: services.record_stock_count(
                actor=request.user, reagent=lot, **form.cleaned_data
            ),
        )
        if entry:
            left = quantity_text(entry.balance, entry.unit)
            messages.success(
                request,
                (f"Stock count recorded; {left} left." if latest else f"Stock counted: {left}.")
                + (EMPTIED if not entry.balance else ""),
            )
            return redirect(detail)
    found = (
        f"Record everything of {lot.identifier} ({lot.name}, lot {lot.lot_number}) found in the "
        f"laboratory. {_left(latest)} What you found becomes what is left, and the entry keeps "
        "the difference with why the lot was counted."
        if latest
        else f"Its stock is not counted yet. Record everything of {lot.identifier} ({lot.name}, "
        f"lot {lot.lot_number}) found in the laboratory: from this count on, uses, preparations "
        "and counts change what is left."
    )
    return form_page(
        request,
        form,
        title=f"Record stock count of {lot.identifier}",
        crumbs=page_crumbs,
        submit="Record count",
        cancel_url=detail,
        intro=f"{found} A released lot found empty is recorded as used up; a lot awaiting "
        "release with nothing left is rejected instead.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def reagent_stock_reminder(request, pk):
    require_role(request.user, *services.RECORDERS)
    lot = get_object_or_404(ReagentLot, pk=pk)
    detail, page_crumbs = _pages(lot, "Change stock reminder")
    latest = services.latest_stock(lot)
    form = StockReminderForm(
        request.POST or None,
        stock_unit=latest.unit if latest else "",
        initial={"level": plain(lot.stock_reminder), "expected_revision": lot.revision},
    )
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.set_stock_reminder(
                actor=request.user,
                reagent=lot,
                level=form.cleaned_data["level"],
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(
                request,
                f"Stock reminder set at {quantity_text(done.stock_reminder, latest.unit)}."
                if done.stock_reminder is not None
                else "Stock reminder removed.",
            )
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Change stock reminder of {lot.identifier}",
        crumbs=page_crumbs,
        submit="Save reminder",
        cancel_url=detail,
        intro=f"Planning's reminders list {lot.identifier} ({lot.name}) once this much or less "
        f"is left, in the unit its stock is counted in. {_left(latest)}",
    )
