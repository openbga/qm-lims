"""Pages of a lot's requalification: record the evidence, approve it with a signature, or
withdraw it. The rules are in ``services`` (``record_requalification``,
``approve_requalification``, ``withdraw_requalification``); these pages only show them."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from core.display import display_day
from core.services import require_role

from . import services
from .forms import RequalificationForm, RequalificationSigningForm, WithdrawalForm
from .models import ReagentLot, Requalification
from .ui import day, form_page, person, run_form, sign_page, when
from .views import can, crumbs, last_day_text


def _lot_crumbs(lot, page):
    return crumbs(
        ("Reagents and standards", reverse("laboratory:reagent_list")),
        (lot.identifier, reverse("laboratory:reagent_detail", args=[lot.pk])),
        (page, None),
    )


@login_required
@require_http_methods(["GET", "POST"])
def reagent_requalify(request, pk):
    require_role(request.user, *services.RECORDERS)
    lot = get_object_or_404(ReagentLot, pk=pk)
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    form = RequalificationForm(
        request.POST or None,
        initial={"tested_on": timezone.localdate(), "expected_revision": lot.revision},
    )
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.record_requalification(
                actor=request.user, reagent=lot, **form.cleaned_data
            ),
        )
        if done:
            messages.success(
                request,
                f"Requalification to {display_day(done.new_last_use_on)} recorded; a quality "
                "person who did not record it approves it.",
            )
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Record requalification of {lot.identifier}",
        crumbs=_lot_crumbs(lot, "Record requalification"),
        submit="Record requalification",
        cancel_url=detail,
        intro=f"Record the evidence that {lot.identifier} ({lot.name}, lot {lot.lot_number}) is "
        f"still fit for use and the later last day of use it supports. Its last day of use is "
        f"{last_day_text(lot)}; its expiry date is {day(lot.expiry_date)}. Nothing changes "
        "until a quality person who did not record the requalification approves it with a "
        "signature. Only a released reagent or reference standard that is not used up is "
        "requalified, where the laboratory's procedure allows it.",
    )


def _requalification(pk):
    return get_object_or_404(
        Requalification.objects.select_related("lot", "lot__registered_supplier", "recorded_by"),
        pk=pk,
    )


@login_required
@require_http_methods(["GET", "POST"])
def requalification_approve(request, pk):
    require_role(request.user, "quality")
    requalification = _requalification(pk)
    lot = requalification.lot
    denial = ""
    if requalification.recorded_by_id == request.user.pk:
        denial = services.SELF_REQUALIFICATION
    elif requalification.state != Requalification.State.PROPOSED:
        denial = services.REQUALIFICATION_NOT_PENDING
    elif refusal := services.requalification_refusal(lot, requalification.new_last_use_on):
        denial = f"This requalification cannot be approved: {refusal} Withdraw it."
    form = RequalificationSigningForm(
        request.POST or None,
        initial={"expected_revision": requalification.revision, "lot_revision": lot.revision},
    )
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    return sign_page(
        request,
        form,
        title=f"Approve requalification of {lot.identifier}",
        identifier=lot.identifier,
        meaning="requalified",
        meaning_text="You reviewed the evidence against the laboratory's procedure and approve "
        f"{requalification.new_last_use_on.isoformat()} as the lot's new last day of use. It "
        "holds from the moment you sign; work done with the lot before keeps the dates in force "
        "then, and solutions already prepared from it keep their own last day.",
        button="Sign and approve",
        facts=[
            ("Name", lot.name),
            ("Kind", lot.get_kind_display()),
            ("Supplier lot", lot.lot_number),
            ("Last day of use now", last_day_text(lot)),
            ("Expiry date", day(lot.expiry_date)),
            ("Opened", day(lot.opened_on) if lot.opened_on else "Not recorded"),
            ("In-use period after opening", f"{lot.in_use_days} days" if lot.in_use_days else ""),
            ("New last day of use", day(requalification.new_last_use_on)),
            ("Tested on", day(requalification.tested_on)),
            ("Procedure", requalification.procedure),
            ("Evidence", requalification.evidence),
            (
                "Recorded",
                f"{when(requalification.recorded_at)} by {person(requalification.recorded_by)}",
            ),
        ],
        revision=requalification.revision,
        cancel_url=detail,
        run=lambda d: services.approve_requalification(
            actor=request.user,
            pin=d["pin"],
            requalification=requalification,
            expected_revision=d["expected_revision"],
            lot_revision=d["lot_revision"],
            reason=d["reason"],
        ),
        success=f"Requalification approved; last day of use "
        f"{display_day(requalification.new_last_use_on)}.",
        success_url=detail,
        denial=denial,
        crumbs=_lot_crumbs(lot, "Approve requalification"),
    )


@login_required
@require_http_methods(["GET", "POST"])
def requalification_withdraw(request, pk):
    require_role(request.user, *services.RECORDERS)
    requalification = _requalification(pk)
    if requalification.recorded_by_id != request.user.pk and not can(request.user, "quality"):
        raise PermissionDenied(services.REQUALIFICATION_WITHDRAWERS)
    lot = requalification.lot
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    form = WithdrawalForm(
        request.POST or None, initial={"expected_revision": requalification.revision}
    )
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.withdraw_requalification(
                actor=request.user,
                requalification=requalification,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(request, "Requalification withdrawn; the lot's dates are unchanged.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Withdraw requalification of {lot.identifier}",
        crumbs=_lot_crumbs(lot, "Withdraw requalification"),
        submit="Withdraw requalification",
        cancel_url=detail,
        intro=f"Withdraw the requalification of {lot.identifier} to "
        f"{day(requalification.new_last_use_on)}, recorded "
        f"{when(requalification.recorded_at)} by {person(requalification.recorded_by)}. The "
        "lot's last day of use does not change, and the withdrawn requalification stays in its "
        "record. Whoever recorded it or a quality person withdraws it.",
    )
