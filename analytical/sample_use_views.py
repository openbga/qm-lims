"""The quantity of sample a test used: the panel on the test's page, recording one and
withdrawing one recorded in error. Policy lives in ``analytical.sample_use``."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from catalog.views import form_page
from catalog.web import run
from core.people import person
from core.services import require_role
from laboratory.ui import cell, roles_of, when

from . import sample_use
from .forms import SampleUseForm, SampleUseWithdrawForm
from .models import AnalyticalTest, SampleUse

ENTRY_NOTE = "What you record is kept in the audit trail under your name."
SECTION = "Testing"


def _test(pk):
    return get_object_or_404(AnalyticalTest.objects.select_related("lot", "sample"), pk=pk)


def _crumbs(test, current):
    return [
        (SECTION, reverse("analytical:test_list")),
        (test.lot.number, reverse("analytical:lot_testing", args=[test.lot_id])),
        (test.label, reverse("analytical:test_detail", args=[test.pk])),
        (current, None),
    ]


def _source_cell(use):
    if use.aliquot_id:
        return cell(
            use.aliquot.identifier,
            reverse("sampling:aliquot_detail", args=[use.aliquot_id]),
            sub="Aliquot",
        )
    return cell(
        use.sample.reference,
        reverse("sampling:sample_detail", args=[use.sample_id]),
        sub="Sample",
    )


def test_panel(test, user):
    """What the "Sample used" panel of a lot's test shows: the uses with their state, the action
    when recording one would be accepted, or the reason it would not; None for a test of a
    stability pull or a reassessment."""
    if test.lot_id is None:
        return None
    uses = sample_use.of_test(test)
    analyst = "analyst" in roles_of(user)
    refusal = sample_use.record_refusal(test)
    found = sample_use.sources(test)
    usable = [s for s in found if not s.refusal] if refusal is None else []
    rows = [
        {
            "use": use,
            "source": _source_cell(use),
            "withdrawal": sample_use.withdrawal_of(use),
            "withdraw_url": reverse("analytical:sample_use_withdraw", args=[use.pk])
            if analyst and sample_use.withdraw_refusal(use, test) is None
            else "",
        }
        for use in uses
    ]
    return {
        "rows": rows,
        "standing": sum(1 for row in rows if row["withdrawal"] is None),
        "new_url": reverse("analytical:sample_use_new", args=[test.pk])
        if usable and analyst
        else "",
        # Why nothing can be taken now, for an analyst on an open test.
        "note": " ".join(s.refusal for s in found)
        if analyst and refusal is None and not usable
        else "",
        "left": [s for s in found if s.left is not None],
        "empty": "Record the quantity of sample this test used and whether it was taken from the "
        "sample or one of its aliquots."
        if refusal is None and analyst
        else "No quantity of sample was recorded for this test.",
    }


@login_required
@require_http_methods(["GET", "POST"])
def sample_use_new(request, pk):
    require_role(request.user, sample_use.ANALYST)
    test = _test(pk)
    back = reverse("analytical:test_detail", args=[test.pk])
    if refusal := sample_use.record_refusal(test):
        messages.error(request, refusal)
        return redirect(back)
    found = sample_use.sources(test)
    if not [s for s in found if not s.refusal]:
        messages.error(request, " ".join(s.refusal for s in found))
        return redirect(back)
    form = SampleUseForm(request.POST or None, sources=found)
    if request.method == "POST" and form.is_valid():
        use = run(
            form,
            lambda: sample_use.record_use(actor=request.user, test=test, **form.cleaned_data),
        )
        if use:
            messages.success(
                request, f"{use.amount} of {use.taken_from} recorded as used by {test.label}."
            )
            return redirect(back)
    return form_page(
        request,
        form,
        title=f"Record sample used · {test.label}",
        crumbs=_crumbs(test, "Record sample used"),
        cancel_url=back,
        submit_label="Record sample used",
        audit_note=ENTRY_NOTE,
        intro="Record the quantity of sample this test used and what it was taken from: the "
        "sample itself or one of its aliquots. Record a portion for each preparation that took "
        "one. The quantity is deducted from what is left.",
        facts=[
            ("Test", f"{test.label} {test.test_code}"),
            ("Lot", test.lot.number),
            ("Sample", test.sample.reference),
            *[
                (f"Left of {s.identifier}", s.left_text or "Quantity received not recorded")
                for s in found
                if not s.refusal
            ],
        ],
    )


@login_required
@require_http_methods(["GET", "POST"])
def sample_use_withdraw(request, pk):
    require_role(request.user, sample_use.ANALYST)
    use = get_object_or_404(
        SampleUse.objects.select_related("test", "test__lot", "sample", "aliquot", "recorded_by"),
        pk=pk,
    )
    test = use.test
    back = reverse("analytical:test_detail", args=[test.pk])
    if refusal := sample_use.withdraw_refusal(use, test):
        messages.error(request, refusal)
        return redirect(back)
    form = SampleUseWithdrawForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: sample_use.withdraw_use(
                actor=request.user, use=use, reason=form.cleaned_data["reason"]
            ),
        )
        if done:
            messages.success(
                request,
                f"{use.amount} of {use.taken_from} withdrawn from {test.label}; it counts as "
                "left again.",
            )
            return redirect(back)
    return form_page(
        request,
        form,
        title=f"Withdraw sample used · {test.label}",
        crumbs=_crumbs(test, "Withdraw sample used"),
        cancel_url=back,
        submit_label="Withdraw",
        intro="Withdraw a quantity recorded in error. It stays in the test's record, marked "
        "withdrawn, and counts as left again. Record the right quantity afterwards if the test "
        "used one.",
        facts=[
            ("Test", f"{test.label} {test.test_code}"),
            ("Taken from", use.taken_from),
            ("Quantity used", use.amount),
            ("Used", f"{when(use.used_at)} · {person(use.recorded_by)}"),
        ],
    )
