"""Link an external quality event from a lot or from a test result."""

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_safe

from analytical.models import AnalyticalTest
from catalog.forms import reason_field
from catalog.web import run
from core.display import calendar_day, display_day
from core.services import require_role
from laboratory.ui import cell, day, list_page, paginate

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
    if test is not None and test.cleaning_sample_id is not None:
        raise Http404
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


class DeadlineForm(forms.Form):
    due_on = forms.DateField(
        label="Due date", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    external_revision = forms.CharField(
        label="Event revision",
        max_length=60,
        required=False,
        help_text="The revision that supplies this change, if there is one.",
    )
    reason = reason_field("Reason for the due date")
    expected_deadline = forms.IntegerField(min_value=0, widget=forms.HiddenInput)


def _source_url(link):
    if link.test_id:
        return reverse("analytical:test_detail", args=[link.test_id])
    return reverse("quality:lot_detail", args=[link.lot_id])


@login_required
@require_http_methods(["GET", "POST"])
def event_deadline(request, pk, *, clear=False):
    require_role(request.user, "quality")
    if request.method == "GET":
        try:
            link, prior = events.deadline_target(pk)
        except ValidationError as exc:
            link = get_object_or_404(QualityEventLink, pk=pk)
            messages.error(request, exc.messages[0])
            return redirect(_source_url(link))
        if clear and not (prior and prior.due_on):
            messages.error(request, "There is no current due date to clear.")
            return redirect(_source_url(link))
    else:
        link = get_object_or_404(QualityEventLink, pk=pk)
        prior = link.deadlines.filter(replaced_by__isnull=True).first()
    back = _source_url(link)
    initial = {"expected_deadline": prior.pk if prior else 0}
    facts = [("Event type", link.get_kind_display()), ("Linked event", str(link))]
    if prior and prior.due_on:
        facts.append(("Current due date", day(prior.due_on)))
        if prior.external_revision:
            facts.append(("Due date revision", prior.external_revision))
        if not clear:
            initial.update(due_on=prior.due_on, external_revision=prior.external_revision)
    form = DeadlineForm(request.POST if request.method == "POST" else None, initial=initial)
    if clear:
        del form.fields["due_on"]
        form.fields["reason"].label = "Reason for clearing"
    if request.method == "POST" and form.is_valid():
        row = run(
            form,
            lambda: events.record_deadline(
                actor=request.user, link_id=pk, clear=clear, **form.cleaned_data
            ),
        )
        if row:
            messages.success(request, row.history_title + ".")
            return redirect(back)
    title = "Clear due date" if clear else "Record due date"
    intro = (
        "Remove the reminder from the dashboard. The date stays in the history."
        if clear
        else "Use the date supplied by the quality system."
    )
    lot = link.test.source_lot if link.test_id else link.lot
    crumbs = lot_crumbs(lot, title)
    if link.test_id:
        crumbs.insert(-1, (link.test.label, back))
    return action_page(
        request,
        form,
        title=title,
        crumbs=crumbs,
        cancel_url=back,
        submit=title,
        facts=facts,
        intro=(
            f"{intro} This applies to every current link to this event. "
            "The external record and lot decisions stay unchanged."
        ),
        tone="danger" if clear else "primary",
    )


@login_required
@require_safe
def events_due(request):
    require_role(request.user, "quality")
    today = timezone.localdate()
    page, sort, descending = paginate(
        request,
        events.due_events(today),
        {"event": ("system", "number"), "type": "kind", "due": "due_on"},
        "due",
    )
    links = (
        QualityEventLink.objects.select_related("test", "lot")
        .only("lot__number", "test__test_code")
        .in_bulk([row.current_link for row in page])
    )
    rows = []
    for row in page:
        link = links[row.current_link]
        rows.append(
            [
                cell(
                    row.number,
                    reverse("quality:event_deadline", args=[row.current_link]),
                    sub=row.system,
                    identifier=True,
                ),
                calendar_day(row.due_on),
                row.get_kind_display(),
                row.external_revision,
                cell(
                    str(link.subject),
                    _source_url(link) + "#quality-events-heading",
                    identifier=True,
                    wrap=bool(link.test_id),
                ),
            ]
        )
    return list_page(
        request,
        title="Deviations and corrective actions due",
        intro=(
            f"Each linked event with a due date on or before {display_day(today)} appears once. "
            "Open the event number to record a new date or the linked record to review its history."
        ),
        noun="quality events",
        columns=[
            ("Event", "event", False),
            ("Due date", "due", False),
            ("Type", "type", False),
            ("Event revision", None, False, "low"),
            ("Linked record", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=forms.Form(),
        empty_body="No linked deviation or corrective action is due.",
    )
