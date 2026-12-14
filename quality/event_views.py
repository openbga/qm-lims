"""Link an external quality event from a lot or from a test result."""

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from analytical.models import AnalyticalTest
from catalog.forms import reason_field
from catalog.web import run
from core.services import require_role

from . import events
from .models import Lot, QualityEventKind, QualityEventLink
from .views import action_page, lot_crumbs, lot_facts


class LinkForm(forms.Form):
    kind = forms.ChoiceField(
        label="Event type", choices=[("", "Choose an event type"), *QualityEventKind.choices]
    )
    system = forms.CharField(label="Quality system", max_length=80)
    number = forms.CharField(
        label="Event number", max_length=60, help_text="The record number in that system."
    )
    external_revision = forms.CharField(
        label="Event revision",
        max_length=60,
        required=False,
        help_text="The revision of the external record, if it has one.",
    )
    link = forms.CharField(
        label="Link",
        strip=False,
        max_length=500,
        required=False,
        widget=forms.URLInput,
        help_text="Use a permanent web address without credentials.",
    )
    reason = reason_field("Reason for linking")
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)


class WithdrawalForm(forms.Form):
    reason = reason_field("Reason for withdrawal")
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)


@login_required
@require_http_methods(["GET", "POST"])
def event_link(request, pk, *, target="lot", change=None):
    require_role(request.user, "quality")
    prior = None
    if change:
        prior = get_object_or_404(QualityEventLink, pk=pk)
        subject = prior.subject
    elif target == "test":
        subject = get_object_or_404(AnalyticalTest, pk=pk)
    else:
        subject = get_object_or_404(Lot, pk=pk)

    test = subject if isinstance(subject, AnalyticalTest) else None
    lot = test.source_lot if test else subject
    back = reverse("analytical:test_detail" if test else "quality:lot_detail", args=[subject.pk])
    if request.method == "GET":
        if prior and not events.active(QualityEventLink.objects.filter(pk=prior.pk)).exists():
            messages.error(request, events.STALE)
            return redirect(back)
        if not prior and test and not test.evaluated_at:
            messages.error(request, events.NO_RESULT)
            return redirect(back)

    facts = lot_facts(lot)
    if test:
        facts.extend(
            [
                ("Test", str(test)),
                ("Result at linking", prior.result if prior else test.reportable_with_unit),
            ]
        )
    if prior:
        facts.append(("Linked event", prior.reference))
    facts.append(
        (
            "Test revision" if test else "Lot revision",
            prior.subject_revision if prior else subject.revision,
        )
    )
    initial = {"expected_revision": subject.revision}
    if change == "correct":
        initial.update(
            {
                name: getattr(prior, name)
                for name in ("kind", "system", "number", "external_revision", "link")
            }
        )
    withdrawing = change == "withdraw"
    form = (WithdrawalForm if withdrawing else LinkForm)(
        request.POST if request.method == "POST" else None, initial=initial
    )
    if change == "correct":
        form.fields["reason"].label = "Reason for correction"
    if request.method == "POST" and form.is_valid():
        row = run(
            form,
            lambda: events.record_link(
                actor=request.user,
                subject=subject,
                replaces=prior.pk if prior else None,
                withdraw=withdrawing,
                **form.cleaned_data,
            ),
        )
        if row:
            messages.success(request, row.history_title + ".")
            return redirect(back)
    if withdrawing:
        title = "Withdraw quality event link"
        intro = (
            "Withdraw a link made in error. Its history stays here. "
            "The external record is unchanged."
        )
    elif prior:
        title = "Correct quality event link"
        intro = (
            "The earlier link stays in the history. To link a different lot or result, "
            "withdraw this link and add one from the correct record."
        )
    else:
        title = "Link quality event"
        intro = (
            "Keep a reference to the external record. This does not place a hold "
            "or change a decision. Leave out personal details."
        )
    crumbs = lot_crumbs(lot, title)
    if test:
        crumbs.insert(-1, (test.label, back))
    return action_page(
        request,
        form,
        title=title,
        crumbs=crumbs,
        cancel_url=back,
        submit=title,
        intro=intro,
        facts=facts,
        tone="danger" if withdrawing else "primary",
    )
