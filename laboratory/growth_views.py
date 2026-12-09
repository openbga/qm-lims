"""Pages of a culture medium's growth-promotion checks: record a check with its results, and set
one aside with a signature. The rules are in ``growth`` (each result) and ``services``
(``record_growth_check``, ``set_aside_growth_check``); these pages only show them."""

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from core.services import require_role

from . import growth, services
from .eligibility import GROWTH_STERILITY_ONLY, growth_refusal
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


def purpose_of(lot):
    """What a check recorded now is for: the lot's release while it awaits release, otherwise
    the medium in use (the service refuses a lot in neither state)."""
    if lot.state == ReagentLot.State.RECEIVED:
        return GrowthPromotionCheck.Purpose.RELEASE
    return GrowthPromotionCheck.Purpose.IN_USE


def _prefill_checks(lot, purpose):
    """The checks a new one may start from: a check for release starts from the latest check
    for release of another lot of the same medium (``services.same_medium``); a check of the
    medium in use from the latest check in use of the medium, this lot's included, otherwise
    from the check this lot was released on."""
    checks = GrowthPromotionCheck.objects.filter(
        lot__in=services.same_medium(lot), state=GrowthPromotionCheck.State.RECORDED
    )
    if purpose == GrowthPromotionCheck.Purpose.RELEASE:
        return checks.filter(purpose=purpose).exclude(lot_id=lot.pk)
    return checks.filter(Q(purpose=purpose) | Q(lot_id=lot.pk))


# How many of the latest checks are searched for one with a result of a test organism.
PREFILL_SCAN = 20


def _latest(checks):
    """The newest of ``checks`` with a result of a test organism, otherwise the newest: a check
    of sterility alone, often read days after the others, carries no organisms to start from."""
    newest = list(checks.order_by("-recorded_at", "-pk")[:PREFILL_SCAN])
    return next((c for c in newest if growth.tests_growth(c.results)), None) or (
        newest[0] if newest else None
    )


def latest_check_of_medium(lot, purpose=GrowthPromotionCheck.Purpose.RELEASE):
    """The check whose organisms, strains and incubation a new check of ``lot`` starts from
    (``_prefill_checks``): checks in use first for a check in use; among them, the newest with
    a result of a test organism (``_latest``)."""
    checks = _prefill_checks(lot, purpose)
    if purpose == GrowthPromotionCheck.Purpose.IN_USE:
        found = _latest(checks.filter(purpose=purpose))
        if found is not None:
            return found
    return _latest(checks)


def _prefill_source(request, lot, purpose):
    """The check the rows were filled from: on a submitted form, the one the page named (so
    rows left as they came still match it), otherwise the medium's latest check."""
    if request.method != "POST":
        return latest_check_of_medium(lot, purpose)
    try:
        named = int(request.POST.get("prefilled_from") or 0)
    except ValueError:
        return None
    return _prefill_checks(lot, purpose).filter(pk=named).first()


def _rows_from(check):
    """The rows a new check starts from: each result's property, organism, strain and
    incubation, and the minimum or maximum it was judged against."""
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
        if result.get("maximum"):
            row["maximum"] = Decimal(result["maximum"])
        if result.get("fewer_than"):
            row["fewer_than"] = int(result["fewer_than"])
        if result.get("mixed_with"):
            row["mixed_with"] = result["mixed_with"]
        rows.append(row)
    return rows


@login_required
@require_http_methods(["GET", "POST"])
def reagent_growth_check(request, pk):
    require_role(request.user, *services.RECORDERS)
    lot = get_object_or_404(ReagentLot, pk=pk)
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    purpose = purpose_of(lot)
    in_use = purpose == GrowthPromotionCheck.Purpose.IN_USE
    previous = _prefill_source(request, lot, purpose)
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
    elif lot.state == ReagentLot.State.REJECTED:
        refusal = "This lot is rejected: it is not checked."
    elif in_use and (lot.state != ReagentLot.State.RELEASED or lot.used_up_at is not None):
        refusal = services.IN_USE_NOT_RELEASED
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
                purpose=purpose,
            ),
        )
        if check:
            outcome = "passed" if check.passed else "failed"
            if in_use:
                follow = (
                    " The lot stays in use."
                    if check.passed
                    else " The lot is not used while this check is in force: reject it, or a "
                    "quality person who did not record the check sets it aside when the test "
                    "itself was not valid."
                )
            elif check.passed and growth_refusal(check.lot) == GROWTH_STERILITY_ONLY:
                follow = (
                    " It checks sterility only: the lot is released once a check of its growth "
                    "promotion passes."
                )
            elif check.passed:
                follow = " A reviewer who did not record it may release the lot."
            else:
                follow = " The lot cannot be released while this check is in force."
            what = "Check of the medium in use" if in_use else "Growth-promotion check"
            messages.success(request, f"{what} recorded: it {outcome}.{follow}")
            return redirect(detail)
    which = f"{'batch' if lot.kind == ReagentLot.Kind.PREPARED else 'lot'} {lot.lot_number}"
    if in_use:
        intro = (
            f"Record a check of {lot.identifier} ({lot.name}, {which}) in use, after storage "
            "or handling, as your procedure sets: one result for each test organism and "
            "property it lists, judged as for its release, or the sterility of uninoculated "
            "units incubated alongside its use. A check that fails stops the lot's "
            "use until the lot is rejected, or a quality person who did not record the check "
            "sets it aside when the test itself was not valid; a later check that passes does "
            "not undo it."
        )
    else:
        intro = (
            f"Record the growth-promotion check of {lot.identifier} ({lot.name}, {which}): one "
            "result for each test organism and property your procedure lists. The harmonised "
            "pharmacopoeial checks are judged as those texts do: counted growth within a "
            "factor of 2 of the expected count, clearly visible growth, no growth for "
            "inhibition, and reactions comparable to an approved lot. A productivity ratio or a "
            "selectivity factor is calculated against the reference medium and passes at the "
            "minimum your procedure states; a score passes at 2 for growth and at 0 or 1 for "
            "inhibition. A liquid medium subcultured passes on the colonies your procedure "
            "states, turbidity at 2, and a diluent or transport medium when the colonies after "
            "holding are within 30 % of those at the start. An ecometric growth index passes "
            "at or above the minimum, or for a non-target organism at or below the maximum, "
            "your procedure states, and the sterility of the uninoculated medium when no more "
            "units grew than it allows. The check passes when every result does; a check of "
            "sterility alone does not show growth promotion. Whoever records it does not "
            "release the lot."
        )
    if previous is not None:
        intro += (
            " The organisms, strains, incubation, minimums and maximums come from the latest "
            f"check of {previous.lot.identifier}; a row you leave as it is is not recorded."
        )
    title = "Record check of medium in use" if in_use else "Record growth-promotion check"
    return render(
        request,
        "ops/growth_check_form.html",
        {
            "page_title": (
                f"Record check of {lot.identifier} in use"
                if in_use
                else f"Record growth-promotion check of {lot.identifier}"
            ),
            "form": form,
            "formset": formset,
            "crumbs": _lot_crumbs(lot, title),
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
        f"{growth.subject(r)}, {growth.PROPERTY_LABELS[r['property']].lower()}: "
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
    in_use = check.of_medium_in_use
    denial = ""
    if check.recorded_by_id == request.user.pk:
        denial = services.SELF_SET_ASIDE
    elif check.state != GrowthPromotionCheck.State.RECORDED:
        denial = services.GROWTH_NOT_IN_FORCE
    else:
        denial = services.set_aside_state_refusal(check, lot)
    counts_for = "the lot's use" if in_use else "the lot's release"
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
        f"{counts_for} and stays in the lot's record; a new check is recorded.",
        button="Sign and set aside",
        facts=[
            ("Name", lot.name),
            ("For", check.get_purpose_display()),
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
        success=f"Growth-promotion check set aside; it no longer counts for {counts_for}.",
        success_url=detail,
        denial=denial,
        crumbs=_lot_crumbs(lot, "Set aside growth-promotion check"),
    )
