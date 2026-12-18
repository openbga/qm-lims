"""Sample preparation records, reached from the prepared sample or aliquot."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from catalog.web import can, read_access, run
from core.services import require_role
from laboratory.ui import action, cell, person, record_page, section, status, when
from quality.models import Sample

from . import preparations
from .forms import SamplePreparationForm, WithdrawPreparationForm
from .models import SampleAliquot, SamplePreparation
from .views import crumbs_for, form_page

NEW = "Record preparation"
CORRECT = "Correct preparation"
WITHDRAW = "Withdraw preparation"


def _records():
    return SamplePreparation.objects.select_related(
        "sample__lot", "aliquot", "prepared_by", "recorded_by", "corrects", "corrected_by"
    )


def _detail(item):
    return reverse("sampling:preparation_detail", args=[item.pk])


def _trail(sample, aliquot):
    trail = [
        ("Samples", reverse("sampling:sample_list")),
        (sample.reference, reverse("sampling:sample_detail", args=[sample.pk])),
    ]
    if aliquot:
        trail.append((aliquot.identifier, reverse("sampling:aliquot_detail", args=[aliquot.pk])))
    return trail


def _status(item):
    if item.withdrawn:
        return status("Withdrawn", "neutral")
    if getattr(item, "corrected_by", None):
        return status("Superseded", "neutral")
    return status("Current", "success")


def entry_action(user, sample, aliquot=None, *, rows):
    if not can(user, preparations.ANALYST) or preparations.refusal(sample, aliquot, rows=rows):
        return None
    name = "sampling:aliquot_prepare" if aliquot else "sampling:sample_prepare"
    return action(NEW, reverse(name, args=[(aliquot or sample).pk]), more=True)


def panels(sample, aliquot=None):
    """Show every version on the sample, just this aliquot's own on an aliquot."""
    records = (
        SamplePreparation.objects.filter(sample=sample)
        .select_related("aliquot", "prepared_by", "corrected_by")
        .defer("work", "reason", "corrected_by__work", "corrected_by__reason")
    )
    if aliquot:
        records = records.filter(aliquot=aliquot)
    rows = [
        [
            cell(item.identifier, _detail(item), identifier=True),
            _status(item),
            item.aliquot.identifier if item.aliquot else sample.reference,
            cell(item.procedure, sub=item.procedure_version, wrap=True),
            cell(when(item.prepared_at), sub=person(item.prepared_by)),
        ]
        for item in records
    ]
    if not rows:
        return []
    return [
        section(
            "Preparations",
            [
                ("Preparation", False),
                ("Status", False),
                ("Source", False),
                ("Procedure", False, "medium"),
                ("Prepared", False, "low"),
            ],
            rows,
            "",
        )
    ]


@login_required
@require_http_methods(["GET"])
def preparation_detail(request, pk):
    read_access(request)
    item = get_object_or_404(_records(), pk=pk)
    sample, aliquot = item.sample, item.aliquot
    trail = _trail(sample, aliquot)
    facts = [
        (
            "Lot",
            cell(sample.lot.number, reverse("sampling:lot", args=[sample.lot_id]), identifier=True),
        ),
        ("Sample", cell(*trail[1])),
    ]
    if aliquot:
        facts.append(("Aliquot", cell(*trail[-1])))
    facts += [
        ("Prepared", cell(when(item.prepared_at), sub=person(item.prepared_by))),
        ("Procedure reference", cell(item.procedure, wrap=True)),
        ("Procedure version", item.procedure_version),
        ("Work performed", cell(item.work, wrap=True)),
        ("Recorded", cell(when(item.recorded_at), sub=person(item.recorded_by))),
        ("Reason", cell(item.reason, wrap=True)),
    ]
    if item.corrects:
        facts.append(
            (
                "Withdraws" if item.withdrawn else "Corrects",
                cell(item.corrects.identifier, _detail(item.corrects), identifier=True),
            )
        )
    if following := getattr(item, "corrected_by", None):
        facts.append(
            (
                "Withdrawn by" if following.withdrawn else "Corrected by",
                cell(following.identifier, _detail(following), identifier=True),
            )
        )
    actions = []
    if can(request.user, preparations.ANALYST) and not preparations.change_refusal(item):
        actions = [
            action(CORRECT, reverse("sampling:preparation_correct", args=[pk])),
            action(
                WITHDRAW,
                reverse("sampling:preparation_withdraw", args=[pk]),
                danger=True,
                more=True,
            ),
        ]
    return record_page(
        request,
        identifier=item.identifier,
        title="Sample preparation",
        crumbs=crumbs_for(*trail, (item.identifier, None)),
        state=_status(item),
        facts=facts,
        actions=actions,
        related=[item],
    )


@login_required
@require_http_methods(["GET", "POST"])
def record_preparation(request, pk, *, from_aliquot=False):
    require_role(request.user, preparations.ANALYST)
    if from_aliquot:
        aliquot = get_object_or_404(SampleAliquot.objects.select_related("sample__lot"), pk=pk)
        sample = aliquot.sample
    else:
        sample = get_object_or_404(Sample.objects.select_related("lot"), pk=pk)
        aliquot = None
    trail = _trail(sample, aliquot)
    source_url = trail[-1][1]
    if stop := preparations.refusal(sample, aliquot):
        messages.error(request, stop)
        return redirect(source_url)
    form = SamplePreparationForm(
        request.POST if request.method == "POST" else None,
        initial={"expected_revision": sample.lot.revision},
    )
    if request.method == "POST" and form.is_valid():
        item = run(
            form,
            lambda: preparations.record(
                actor=request.user,
                sample=sample,
                aliquot_id=aliquot.pk if aliquot else None,
                **form.cleaned_data,
            ),
        )
        if item:
            messages.success(request, f"Preparation {item.identifier} recorded.")
            return redirect(_detail(item))
    return form_page(
        request,
        form,
        title=NEW,
        crumbs=crumbs_for(*trail, (NEW, None)),
        cancel_url=source_url,
        submit_label=NEW,
        intro="Record your own work. Record any quantity used on the test. "
        "This entry leaves the quantity unchanged.",
        facts=[
            ("Lot", sample.lot.number),
            ("Sample", sample.reference),
            *([("Aliquot", aliquot.identifier)] if aliquot else []),
            ("Prepared by", person(request.user)),
        ],
    )


@login_required
@require_http_methods(["GET", "POST"])
def change_preparation(request, pk, *, withdraw=False):
    require_role(request.user, preparations.ANALYST)
    item = get_object_or_404(_records(), pk=pk)
    if stop := preparations.change_refusal(item):
        messages.error(request, stop)
        return redirect(_detail(item))
    title = WITHDRAW if withdraw else CORRECT
    initial = {"expected_revision": item.sample.lot.revision}
    data = request.POST if request.method == "POST" else None
    if withdraw:
        form = WithdrawPreparationForm(data, initial=initial)
        apply = preparations.withdraw
    else:
        initial.update({key: getattr(item, key) for key in preparations.DETAILS})
        form = SamplePreparationForm(data, initial=initial)
        apply = preparations.correct
    if request.method == "POST" and form.is_valid():
        updated = run(
            form,
            lambda: apply(actor=request.user, preparation=item, **form.cleaned_data),
        )
        if updated:
            step = "withdrawn" if withdraw else "corrected"
            messages.success(request, f"Preparation {item.identifier} {step}.")
            return redirect(_detail(updated))
    trail = _trail(item.sample, item.aliquot)
    facts = [
        ("Preparation", item.identifier),
        ("Lot", item.sample.lot.number),
        ("Source", trail[-1][0]),
        ("Prepared by", person(item.prepared_by)),
    ]
    if withdraw:
        facts += [
            ("Prepared", when(item.prepared_at)),
            ("Procedure reference", item.procedure),
            ("Procedure version", item.procedure_version),
            ("Work performed", item.work),
        ]
    return form_page(
        request,
        form,
        title=title,
        crumbs=crumbs_for(*trail, (item.identifier, _detail(item)), (title, None)),
        cancel_url=_detail(item),
        submit_label=title,
        submit_tone="danger" if withdraw else "",
        intro="Withdraw only a preparation recorded in error. Its details stay on file."
        if withdraw
        else "Correct the details and explain why. The earlier record stays on file. "
        "For a wrong source or preparer, withdraw the entry instead.",
        facts=facts,
    )
