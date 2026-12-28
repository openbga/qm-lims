"""Aliquots of lot samples: taking one from a sample or from an aliquot, its page, its moves and
how it ends. Policy lives in ``sampling.aliquots``."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from catalog.web import read_access, run
from core.services import require_role
from laboratory.stock import quantity_text
from laboratory.ui import (
    action,
    cell,
    label_action,
    person,
    record_page,
    refused,
    roles_of,
    section,
    status,
    when,
)
from quality.models import Sample

from . import aliquots, preparation_views, receipts
from .forms import AliquotForm, AliquotReasonForm, DisposeAliquotForm, MoveAliquotForm
from .models import AliquotCustody, SampleAliquot
from .views import crumbs_for, form_page

State = aliquots.State


def _can(user):
    return bool(roles_of(user) & set(aliquots.KEEPERS))


def state_cell(key):
    label, tone = State.LABELS[key]
    return status(label, tone)


def _location_cell(location):
    if location is None:
        return ""
    return cell(location.label, reverse("stability:location_detail", args=[location.pk]))


def _aliquot(pk):
    return get_object_or_404(
        SampleAliquot.objects.select_related(
            "sample", "sample__lot", "parent", "location", "taken_by"
        ),
        pk=pk,
    )


def _detail(aliquot):
    return reverse("sampling:aliquot_detail", args=[aliquot.pk])


def _lineage(aliquot):
    """The aliquots ``aliquot`` descends from, the one taken from the sample first, read in one
    query."""
    if aliquot.parent_id is None:
        return []
    by_pk = SampleAliquot.objects.filter(sample_id=aliquot.sample_id).in_bulk()
    found = []
    parent = by_pk.get(aliquot.parent_id)
    while parent is not None:
        found.append(parent)
        parent = by_pk.get(parent.parent_id)
    return found[::-1]


def _crumbs(aliquot, current=None):
    sample = aliquot.sample
    trail = [
        ("Samples", reverse("sampling:sample_list")),
        (sample.reference, reverse("sampling:sample_detail", args=[sample.pk])),
        *[(item.identifier, _detail(item)) for item in _lineage(aliquot)],
    ]
    if current:
        return crumbs_for(*trail, (aliquot.identifier, _detail(aliquot)), (current, None))
    return crumbs_for(*trail, (aliquot.identifier, None))


def sample_section(sample):
    """The panel of the sample's aliquots on its page, those taken from its aliquots included,
    in the order of their lineage."""
    return _aliquots_section(aliquots.of_sample(sample), "No aliquot was taken from this sample.")


def _aliquots_section(found, empty):
    from stability.models import StorageLocation

    places = StorageLocation.objects.in_bulk(
        {item.location_now_id for item in found if item.location_now_id}
    )
    return section(
        "Aliquots",
        [
            ("Aliquot", False),
            ("Quantity", True),
            ("What it is for", False, "medium"),
            ("Status", False),
            ("Stored in", False, "medium"),
            ("Taken", False, "low"),
        ],
        [
            [
                cell(item.identifier, _detail(item), identifier=True),
                cell(item.amount, numeric=True),
                cell(item.purpose, wrap=True),
                state_cell(item.handling),
                _location_cell(places.get(item.location_now_id)),
                cell(when(item.taken_at), sub=person(item.taken_by)),
            ]
            for item in found
        ],
        empty,
    )


def uses_section(sample, rows, aliquot=None):
    """The panel of what tests used from the sample and its aliquots, or from one aliquot."""
    names = dict(SampleAliquot.objects.filter(sample_id=sample.pk).values_list("pk", "identifier"))
    shown = [r for r in rows if aliquot is None or r.aliquot_id == aliquot.pk]
    columns = [("Test", False)]
    if aliquot is None:
        columns.append(("Taken from", False))
    columns += [
        ("Quantity", True),
        ("Used", False),
        ("Status", False),
        ("Note", False, "low"),
    ]
    return section(
        "Used by tests",
        columns,
        [
            [
                cell(row.test_label, row.test_url, sub=row.test_code, identifier=True),
                *(
                    [names.get(row.aliquot_id, "") if row.aliquot_id else sample.reference]
                    if aliquot is None
                    else []
                ),
                cell(quantity_text(row.quantity, row.unit), numeric=True),
                cell(when(row.used_at), sub=person(row.recorded_by)),
                status("Withdrawn", "neutral") if row.withdrawn else status("Used", "success"),
                cell(row.note, wrap=True),
            ]
            for row in shown
        ],
        "No test recorded a quantity used from this aliquot."
        if aliquot is not None
        else "No test recorded a quantity used from this sample or its aliquots.",
    )


def _custody_rows(aliquot, steps):
    rows = [
        [
            when(aliquot.taken_at),
            "Taken",
            "",
            _location_cell(aliquot.location),
            cell(aliquot.purpose, wrap=True),
            person(aliquot.taken_by),
        ]
    ]
    for step in steps:
        rows.append(
            [
                when(step.recorded_at),
                step.get_kind_display(),
                _location_cell(step.from_location),
                _location_cell(step.to_location) or step.method,
                cell(step.reason, wrap=True),
                person(step.recorded_by),
            ]
        )
    return rows


def _excursions(aliquot):
    from stability.excursion_views import records_section
    from stability.excursions import for_aliquot

    found = for_aliquot(aliquot)
    lot = aliquot.sample.lot
    waiting = lot.state == "quarantine" and any(e.awaiting for e in found)
    panel = records_section(
        found,
        "The lot's QC disposition waits for the review of an excursion awaiting it."
        if waiting
        else "",
    )
    return [panel] if panel else []


@login_required
def aliquot_detail(request, pk):
    read_access(request)
    aliquot = _aliquot(pk)
    sample = aliquot.sample
    lot = sample.lot
    steps = list(
        AliquotCustody.objects.filter(aliquot=aliquot)
        .select_related("from_location", "to_location", "recorded_by")
        .order_by("pk")
    )
    ending = next((s for s in steps if s.kind != AliquotCustody.Kind.MOVED), None)
    key = ending.kind if ending is not None else State.STORED
    location = aliquots.current_location(aliquot)
    rows = aliquots.uses(sample)
    parent = aliquot.parent
    children = aliquots.taken_from(aliquot)
    facts = [
        (
            "Sample",
            cell(
                sample.reference,
                reverse("sampling:sample_detail", args=[sample.pk]),
                identifier=True,
            ),
        ),
        *(
            [("Taken from", cell(parent.identifier, _detail(parent), identifier=True))]
            if parent
            else []
        ),
        ("Lot", cell(lot.number, reverse("sampling:lot", args=[lot.pk]), identifier=True)),
        ("Material", str(lot.material)),
        ("Quantity taken", aliquot.amount),
        (
            "Left after aliquots and tests",
            aliquots.aliquot_left_text(aliquot, rows)
            if key in (State.STORED, State.USED_UP)
            else "",
        ),
        ("Taken", cell(when(aliquot.taken_at), sub=person(aliquot.taken_by))),
        ("What it is for", cell(aliquot.purpose, wrap=True)),
        ("Container", aliquot.container),
        ("Stored in", _location_cell(location)),
    ]
    if ending is not None:
        facts.append(
            (
                ending.get_kind_display(),
                cell(when(ending.recorded_at), sub=person(ending.recorded_by)),
            )
        )
        if ending.method:
            facts.append(("How", ending.method))
        # Custody drops its Reason column where the table is too wide for the window.
        facts.append(("Reason", cell(ending.reason, wrap=True)))
    notice = None
    if key == State.WITHDRAWN:
        notice = {
            "tone": "info",
            "label": "Withdrawn",
            "text": "This aliquot was recorded in error. Its quantity counts as left of "
            + (f"aliquot {parent.identifier}" if parent else f"sample {sample.reference}")
            + " again; the record stays.",
        }
    actions = []
    if key == State.STORED and _can(request.user):
        if aliquots.take_from_refusal(aliquot, rows) is None:
            actions.append(
                action(
                    "Take aliquot",
                    reverse("sampling:aliquot_take", args=[aliquot.pk]),
                    more=True,
                )
            )
        actions.append(action("Move", reverse("sampling:aliquot_move", args=[aliquot.pk])))
        blockers = aliquots.disposal_blockers(aliquot, lot)
        if blockers and lot.state == "quarantine":
            blockers = ["Disposal waits until the lot is decided."]
        actions.append(
            refused(blockers[0])
            if blockers
            else action(
                "Dispose of",
                reverse("sampling:aliquot_dispose", args=[aliquot.pk]),
                danger=True,
                more=True,
            )
        )
        if aliquots.withdraw_refusal(aliquot) is None:
            actions.append(
                action(
                    "Withdraw",
                    reverse("sampling:aliquot_withdraw", args=[aliquot.pk]),
                    more=True,
                )
            )
        actions.append(
            action(
                "Record used up",
                reverse("sampling:aliquot_used_up", args=[aliquot.pk]),
                primary=True,
            )
        )
    actions.append(preparation_views.entry_action(request.user, sample, aliquot, rows=rows))
    actions.append(label_action("aliquot", aliquot.pk))
    return record_page(
        request,
        identifier=aliquot.identifier,
        title=f"Aliquot of {parent.identifier if parent else sample.reference}",
        crumbs=_crumbs(aliquot),
        state=state_cell(key),
        notice=notice,
        facts=facts,
        actions=actions,
        sections=[
            section(
                "Custody",
                [
                    ("Recorded", False),
                    ("Step", False),
                    ("From", False),
                    ("To or how", False),
                    ("Reason", False, "low"),
                    ("By", False),
                ],
                _custody_rows(aliquot, steps),
                "",
            ),
            _aliquots_section(children, "No aliquot was taken from this aliquot."),
            *preparation_views.panels(sample, aliquot),
            uses_section(sample, rows, aliquot),
            *_excursions(aliquot),
        ],
        related=[aliquot, *steps],
    )


@login_required
@require_http_methods(["GET", "POST"])
def aliquot_new(request, pk):
    require_role(request.user, *aliquots.KEEPERS)
    sample = get_object_or_404(Sample.objects.select_related("lot"), pk=pk)
    detail = reverse("sampling:sample_detail", args=[sample.pk])
    receipt = receipts.receipt_of(sample)
    if refusal := aliquots.take_refusal(sample, receipt):
        messages.error(request, refusal)
        return redirect(detail)
    form = AliquotForm(
        request.POST or None, units=aliquots.units_for(receipt), unit=receipt.quantity_unit
    )
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: aliquots.take_aliquot(actor=request.user, sample=sample, **form.cleaned_data),
        )
        if done:
            messages.success(request, f"Aliquot {done.identifier} recorded.")
            return redirect("sampling:aliquot_detail", pk=done.pk)
    trail = [
        ("Samples", reverse("sampling:sample_list")),
        (sample.reference, detail),
        ("Take aliquot", None),
    ]
    return form_page(
        request,
        form,
        title="Take aliquot",
        crumbs=crumbs_for(*trail),
        cancel_url=detail,
        submit_label="Record aliquot",
        intro="Record a portion of the sample put in a container of its own. It is identified "
        "by the sample's reference and its number; label its container with that identifier.",
        facts=[
            ("Sample", sample.reference),
            ("Lot", sample.lot.number),
            ("Quantity received", receipts.received_quantity(receipt)),
            ("Left after aliquots and tests", aliquots.left_text(sample, receipt)),
        ],
    )


@login_required
@require_http_methods(["GET", "POST"])
def aliquot_take(request, pk):
    """Take an aliquot from a stored aliquot."""
    require_role(request.user, *aliquots.KEEPERS)
    parent = _aliquot(pk)
    rows = aliquots.uses(parent.sample)
    if stop := _guarded(request, parent, aliquots.take_from_refusal(parent, rows)):
        return stop
    form = AliquotForm(
        request.POST or None,
        units=aliquots.units_of_kind(parent.quantity_unit),
        unit=parent.quantity_unit,
    )
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: aliquots.take_aliquot(actor=request.user, parent=parent, **form.cleaned_data),
        )
        if done:
            messages.success(request, f"Aliquot {done.identifier} recorded.")
            return redirect("sampling:aliquot_detail", pk=done.pk)
    return form_page(
        request,
        form,
        title="Take aliquot",
        crumbs=_crumbs(parent, "Take aliquot"),
        cancel_url=_detail(parent),
        submit_label="Record aliquot",
        intro="Record a portion of this aliquot put in a container of its own. It is identified "
        "by this aliquot's identifier and its number; label its container with that identifier.",
        facts=[
            ("Aliquot", parent.identifier),
            ("Sample", parent.sample.reference),
            ("Lot", parent.sample.lot.number),
            ("Quantity taken", parent.amount),
            ("Left after aliquots and tests", aliquots.aliquot_left_text(parent, rows)),
        ],
    )


def _guarded(request, aliquot, refusal):
    if refusal:
        messages.error(request, refusal)
        return redirect(_detail(aliquot))
    return None


@login_required
@require_http_methods(["GET", "POST"])
def aliquot_move(request, pk):
    require_role(request.user, *aliquots.KEEPERS)
    aliquot = _aliquot(pk)
    if stop := _guarded(request, aliquot, aliquots.end_refusal(aliquot)):
        return stop
    here = aliquots.current_location(aliquot)
    form = MoveAliquotForm(request.POST or None, current=here)
    if request.method == "POST" and form.is_valid():
        step = run(
            form,
            lambda: aliquots.move_aliquot(actor=request.user, aliquot=aliquot, **form.cleaned_data),
        )
        if step:
            messages.success(request, f"{aliquot.identifier} moved to {step.to_location.code}.")
            return redirect(_detail(aliquot))
    return form_page(
        request,
        form,
        title="Move",
        crumbs=_crumbs(aliquot, "Move"),
        cancel_url=_detail(aliquot),
        submit_label="Record move",
        intro=f"Now in {here.label}. Record the move once the aliquot is in its new location; it "
        "is kept in its custody.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def aliquot_used_up(request, pk):
    require_role(request.user, *aliquots.KEEPERS)
    aliquot = _aliquot(pk)
    if stop := _guarded(request, aliquot, aliquots.end_refusal(aliquot)):
        return stop
    form = AliquotReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        step = run(
            form,
            lambda: aliquots.use_up_aliquot(
                actor=request.user, aliquot=aliquot, **form.cleaned_data
            ),
        )
        if step:
            messages.success(request, f"{aliquot.identifier} recorded as used up.")
            return redirect(_detail(aliquot))
    return form_page(
        request,
        form,
        title="Record used up",
        crumbs=_crumbs(aliquot, "Record used up"),
        cancel_url=_detail(aliquot),
        submit_label="Record used up",
        intro="Record that nothing is left of the aliquot: it was used in tests, or sent to be "
        "tested elsewhere. Say which in the reason. Nothing more is recorded on it afterwards.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def aliquot_dispose(request, pk):
    require_role(request.user, *aliquots.KEEPERS)
    aliquot = _aliquot(pk)
    if stop := _guarded(request, aliquot, " ".join(aliquots.disposal_blockers(aliquot))):
        return stop
    form = DisposeAliquotForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        step = run(
            form,
            lambda: aliquots.dispose_aliquot(
                actor=request.user, aliquot=aliquot, **form.cleaned_data
            ),
        )
        if step:
            messages.success(request, f"Disposal of {aliquot.identifier} recorded.")
            return redirect(_detail(aliquot))
    return form_page(
        request,
        form,
        title="Dispose of",
        crumbs=_crumbs(aliquot, "Dispose of"),
        cancel_url=_detail(aliquot),
        submit_label="Record disposal",
        submit_tone="danger",
        intro="Record the disposal once the aliquot has gone. Nothing more is recorded on it "
        "afterwards; its record and custody stay.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def aliquot_withdraw(request, pk):
    require_role(request.user, *aliquots.KEEPERS)
    aliquot = _aliquot(pk)
    if stop := _guarded(request, aliquot, aliquots.withdraw_refusal(aliquot)):
        return stop
    form = AliquotReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        step = run(
            form,
            lambda: aliquots.withdraw_aliquot(
                actor=request.user, aliquot=aliquot, **form.cleaned_data
            ),
        )
        if step:
            messages.success(request, f"{aliquot.identifier} withdrawn.")
            return redirect(_detail(aliquot))
    return form_page(
        request,
        form,
        title="Withdraw",
        crumbs=_crumbs(aliquot, "Withdraw"),
        cancel_url=_detail(aliquot),
        submit_label="Withdraw aliquot",
        submit_tone="danger",
        intro="Withdraw an aliquot that was recorded in error, before it was moved. Its quantity "
        "counts as left of what it was taken from again; the record stays, marked withdrawn. "
        "Record a correct aliquot afterwards if one was taken.",
    )
