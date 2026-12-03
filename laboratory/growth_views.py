"""Pages of a culture medium's growth-promotion checks: record a check with its results, and set
one aside with a signature. The rules are in ``growth`` (each result) and ``services``
(``record_growth_check``, ``set_aside_growth_check``); these pages only show them."""

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from core.services import require_role

from . import growth, services
from .forms import GrowthCheckForm, LotSigningForm, growth_result_formset
from .models import GrowthPromotionCheck, ReagentLot
from .ui import day, person, run_form, sign_page, when
from .views import crumbs


def _lot_crumbs(lot, page):
    return crumbs(
        ("Reagents and standards", reverse("laboratory:reagent_list")),
        (lot.identifier, reverse("laboratory:reagent_detail", args=[lot.pk])),
        (page, None),
    )


def latest_check_of_medium(lot):
    """The latest check in force of another lot of the same medium (``services.same_medium``),
    whose organisms, strains and incubation a new check starts from."""
    return (
        GrowthPromotionCheck.objects.filter(
            lot__in=services.same_medium(lot), state=GrowthPromotionCheck.State.RECORDED
        )
        .exclude(lot_id=lot.pk)
        .order_by("-recorded_at", "-pk")
        .first()
    )


def _prefill_source(request, lot):
    """The check the rows were filled from: on a submitted form, the one the page named (so
    rows left as they came still match it), otherwise the medium's latest check."""
    if request.method != "POST":
        return latest_check_of_medium(lot)
    try:
        named = int(request.POST.get("prefilled_from") or 0)
    except ValueError:
        return None
    return (
        GrowthPromotionCheck.objects.filter(pk=named, lot__in=services.same_medium(lot))
        .exclude(lot_id=lot.pk)
        .first()
    )


def _rows_from(check):
    """The rows a new check starts from: each result's property, organism, strain and
    incubation, and the minimum a ratio or factor was judged against."""
    if check is None:
        return []
    rows = []
    for result in check.results:
        row = {
            "property": result["property"],
            "organism": result["organism"],
            "strain": result["strain"],
            "incubation": result["incubation"],
        }
        if result.get("minimum"):
            # A Decimal, as the field cleans it: a row left as it came is then unchanged.
            row["minimum"] = Decimal(result["minimum"])
        rows.append(row)
    return rows


@login_required
@require_http_methods(["GET", "POST"])
def reagent_growth_check(request, pk):
    require_role(request.user, *services.RECORDERS)
    lot = get_object_or_404(ReagentLot, pk=pk)
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    previous = _prefill_source(request, lot)
    data = request.POST or None
    form = GrowthCheckForm(
        data,
        lot=lot,
        initial={
            "read_on": timezone.localdate(),
            "expected_revision": lot.revision,
            "procedure": previous.procedure if previous else "",
            "prefilled_from": previous.pk if previous else None,
        },
    )
    formset = growth_result_formset(data, _rows_from(previous))
    refusal = ""
    if not lot.culture_medium:
        refusal = services.GROWTH_NOT_MEDIUM
    elif lot.state != ReagentLot.State.RECEIVED:
        refusal = services.GROWTH_NOT_AWAITING
    if refusal:
        messages.error(request, refusal)
        return redirect(detail)
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        values = form.cleaned_data
        check, _ = run_form(
            request,
            form,
            lambda: services.record_growth_check(
                actor=request.user,
                reagent=lot,
                read_on=values["read_on"],
                procedure=values["procedure"],
                compared_with=values["compared_with"],
                reference_medium=values["reference_medium"],
                note=values["note"],
                results=formset.results(),
                expected_revision=values["expected_revision"],
            ),
        )
        if check:
            outcome = "passed" if check.passed else "failed"
            messages.success(
                request,
                f"Growth-promotion check recorded: it {outcome}."
                + (
                    " A reviewer who did not record it may release the lot."
                    if check.passed
                    else " The lot cannot be released while this check is in force."
                ),
            )
            return redirect(detail)
    intro = (
        f"Record the growth-promotion check of {lot.identifier} ({lot.name}, "
        f"{'batch' if lot.kind == ReagentLot.Kind.PREPARED else 'lot'} {lot.lot_number}): one "
        "result for each test organism and property your procedure lists. The harmonised "
        "pharmacopoeial checks are judged as those texts do: counted growth within a factor of "
        "2 of the expected count, clearly visible growth, no growth for inhibition, and "
        "reactions comparable to an approved lot. A productivity ratio or a selectivity factor "
        "is calculated against the reference medium and passes at the minimum your procedure "
        "states; a score passes at 2 for growth and at 0 or 1 for inhibition. The check passes "
        "when every result does. Whoever records it does not release the lot."
    )
    if previous is not None:
        intro += (
            f" The organisms, strains, incubation and minimums come from the latest check of "
            f"{previous.lot.identifier}; a row you leave as it is is not recorded."
        )
    return render(
        request,
        "ops/growth_check_form.html",
        {
            "page_title": f"Record growth-promotion check of {lot.identifier}",
            "form": form,
            "formset": formset,
            "crumbs": _lot_crumbs(lot, "Record growth-promotion check"),
            "submit": "Record check",
            "cancel_url": detail,
            "intro": intro,
        },
        status=422
        if request.method == "POST" and (form.errors or formset.total_error_count())
        else 200,
    )


def results_text(check):
    """The check's results in one line each, for the signing page."""
    return "; ".join(
        f"{r['organism']} {r['strain']}, {growth.PROPERTY_LABELS[r['property']].lower()}: "
        f"{growth.result_text(r)} ({'passed' if r['passed'] else 'failed'})"
        for r in check.results
    )


@login_required
@require_http_methods(["GET", "POST"])
def growth_check_set_aside(request, pk):
    require_role(request.user, "quality")
    check = get_object_or_404(
        GrowthPromotionCheck.objects.select_related(
            "lot", "recorded_by", "compared_with", "reference_medium"
        ),
        pk=pk,
    )
    lot = check.lot
    denial = ""
    if check.recorded_by_id == request.user.pk:
        denial = services.SELF_SET_ASIDE
    elif check.state != GrowthPromotionCheck.State.RECORDED:
        denial = services.GROWTH_NOT_IN_FORCE
    elif lot.state != ReagentLot.State.RECEIVED:
        denial = services.GROWTH_NOT_AWAITING
    form = LotSigningForm(
        request.POST or None,
        initial={"expected_revision": check.revision, "lot_revision": lot.revision},
    )
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    return sign_page(
        request,
        form,
        title=f"Set aside growth-promotion check of {lot.identifier}",
        identifier=lot.identifier,
        meaning="set_aside",
        meaning_text="You reviewed the check and find that the test itself was not valid (for "
        "example the inoculum's count, the incubation or a control). It no longer counts for "
        "the lot's release and stays in the lot's record; a new check is recorded.",
        button="Sign and set aside",
        facts=[
            ("Name", lot.name),
            ("Read on", day(check.read_on)),
            ("Outcome", "Passed" if check.passed else "Failed"),
            ("Procedure", check.procedure),
            (
                "Approved lot compared with",
                check.compared_with.identifier if check.compared_with else "",
            ),
            (
                "Reference medium",
                f"{check.reference_medium.identifier} · {check.reference_medium.name}"
                if check.reference_medium
                else "",
            ),
            ("Results", results_text(check)),
            ("Note", check.note),
            ("Recorded", f"{when(check.recorded_at)} by {person(check.recorded_by)}"),
        ],
        revision=check.revision,
        cancel_url=detail,
        run=lambda d: services.set_aside_growth_check(
            actor=request.user,
            pin=d["pin"],
            check=check,
            expected_revision=d["expected_revision"],
            lot_revision=d["lot_revision"],
            reason=d["reason"],
        ),
        success="Growth-promotion check set aside; it no longer counts for the lot's release.",
        success_url=detail,
        denial=denial,
        crumbs=_lot_crumbs(lot, "Set aside growth-promotion check"),
    )
