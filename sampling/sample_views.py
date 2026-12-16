"""Lot samples in the laboratory: their receipt, the assessment of a receipt that found a
deviation, where they are kept and their disposal. Policy lives in ``sampling.receipts``."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Exists, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from catalog.units import plain
from catalog.web import form_status, read_access, run
from core.services import require_role
from laboratory.ui import (
    action,
    cell,
    label_action,
    list_page,
    make_filter,
    paginate,
    person,
    record_page,
    refused,
    roles_of,
    section,
    status,
    when,
)
from quality.models import Sample
from stability.models import StorageLocation

from . import aliquot_views, aliquots, preparation_views, receipts
from .forms import DisposeSampleForm, MoveSampleForm, ReceiptAssessmentForm, ReceiptForm
from .models import SampleAliquot, SampleCustody, SampleReceipt
from .views import crumbs_for, form_page

State = receipts.State


def _can(user, *roles):
    return bool(roles_of(user) & set(roles))


def _state_cell(key):
    label, tone = State.LABELS[key]
    return status(label, tone)


def _sample(pk):
    return get_object_or_404(Sample.objects.select_related("lot", "created_by"), pk=pk)


def _crumbs(sample, current=None):
    detail = reverse("sampling:sample_detail", args=[sample.pk])
    trail = [("Samples", reverse("sampling:sample_list"))]
    if current:
        return crumbs_for(*trail, (sample.reference, detail), (current, None))
    return crumbs_for(*trail, (sample.reference, None))


def _amount(record, sample):
    source = record.sources.get(sample=sample) if record.linked_samples else None
    return f"{plain(source.quantity if source else record.quantity)} {record.quantity_unit}"


def _location_cell(location):
    if location is None:
        return ""
    return cell(location.label, reverse("stability:location_detail", args=[location.pk]))


def receipts_to_assess(queryset=None):
    """The samples of ``queryset`` (all by default) the sample list shows under "Awaiting quality
    assessment": a receipt awaiting assessment, not disposed of, of a lot still in quarantine
    (a receipt is assessed only then). Annotated with ``waiting_since``, when the receipt was
    recorded. The quality dashboard counts the same."""
    queryset = receipts.with_handling(Sample.objects.all() if queryset is None else queryset)
    return queryset.filter(handling=State.PENDING, lot__state="quarantine").annotate(
        waiting_since=Subquery(
            SampleReceipt.objects.filter(sample=OuterRef("pk")).values("recorded_at")[:1]
        )
    )


@login_required
def sample_list(request):
    read_access(request)
    locations = [(str(pk), code) for pk, code in StorageLocation.objects.values_list("pk", "code")]
    form, data = make_filter(request, State.CHOICES, extra={"location": ("Stored in", locations)})
    queryset = Sample.objects.select_related("lot")
    if data.get("status") == State.PENDING:
        # Work for quality, as the dashboard counts it.
        queryset = receipts_to_assess(queryset)
    else:
        queryset = receipts.with_handling(queryset)
    if data.get("q"):
        q = data["q"]
        named = SampleAliquot.objects.filter(sample=OuterRef("pk"), identifier__icontains=q)
        queryset = queryset.filter(
            Q(reference__icontains=q) | Q(lot__number__icontains=q) | Exists(named)
        )
    if data.get("status") and data["status"] != State.PENDING:
        queryset = queryset.filter(handling=data["status"])
    if data.get("location"):
        queryset = queryset.filter(location_now_id=data["location"])
    page, sort, descending = paginate(
        request,
        queryset,
        {
            "reference": ["reference"],
            "lot": ["lot__number"],
            "collected": ["collected_at"],
            "received": ["received_at"],
        },
        "-collected",
    )
    places = StorageLocation.objects.in_bulk(
        {sample.location_now_id for sample in page if sample.location_now_id}
    )
    rows = [
        [
            cell(
                sample.reference,
                reverse("sampling:sample_detail", args=[sample.pk]),
                identifier=True,
            ),
            cell(sample.lot.number, reverse("sampling:lot", args=[sample.lot_id]), identifier=True),
            _state_cell(sample.handling),
            _location_cell(places.get(sample.location_now_id)),
            when(sample.collected_at),
            when(sample.received_at) if sample.received_at else "",
        ]
        for sample in page
    ]
    return list_page(
        request,
        title="Sampling",
        intro="The samples of lots: their receipt in the laboratory, a receipt that awaits "
        "quality assessment, the aliquots taken from each, where each is kept and its disposal.",
        noun="samples",
        columns=[
            ("Sample", "reference", False),
            ("Lot", "lot", False),
            ("Status", None, False),
            ("Stored in", None, False, "medium"),
            ("Sampled", "collected", False, "low"),
            ("Received", "received", False, "low"),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        empty_body="A sample appears here once its sampling is recorded on its lot.",
    )


def _custody_rows(receipt, steps):
    rows = []
    if receipt is not None:
        rows.append(
            [
                when(receipt.received_at),
                "Received",
                "",
                _location_cell(receipt.location),
                "",
                person(receipt.received_by),
            ]
        )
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


def _checks(receipt):
    if not receipt.deviates:
        return "Every check as expected"
    return cell("; ".join(receipt.findings()).capitalize() + ".", wrap=True)


@login_required
def sample_detail(request, pk):
    read_access(request)
    sample = _sample(pk)
    user = request.user
    lot = sample.lot
    receipt = (
        receipts.with_individual_source()
        .select_related("location", "received_by", "decided_by")
        .filter(sample=sample)
        .first()
    )
    steps = list(
        SampleCustody.objects.filter(sample=sample)
        .select_related("from_location", "to_location", "recorded_by")
        .order_by("pk")
    )
    key = receipts.state(sample, receipt)
    record = receipts.current_record(sample)
    location = receipts.current_location(sample, receipt)
    disposal = next((s for s in steps if s.kind == SampleCustody.Kind.DISPOSED), None)
    used = aliquots.uses(sample)
    facts = [
        ("Lot", cell(lot.number, reverse("sampling:lot", args=[lot.pk]), identifier=True)),
        (
            "Sampled",
            cell(
                when(record.sampled_at),
                sub=f"{person(record.sampled_by)} · {record.location}",
            )
            if record
            else when(sample.collected_at),
        ),
        (
            "Amount sampled",
            _amount(record, sample) if record else "",
        ),
    ]
    if record and record.linked_samples:
        source = record.sources.get(sample=sample)
        facts += [
            ("Sample source", str(source)),
            ("Stored at collection", source.storage),
        ]
        if source.members:
            facts.append(
                (
                    "Container samples",
                    ", ".join(
                        s.sample.reference
                        for s in record.sources.filter(sample_id__in=source.members).select_related(
                            "sample"
                        )
                    ),
                )
            )
    if receipt is not None:
        facts += [
            ("Received", cell(when(receipt.received_at), sub=person(receipt.received_by))),
            ("Quantity received", receipts.received_quantity(receipt)),
            (
                "Left after aliquots and tests",
                aliquots.left_text(sample, receipt, used) if key == State.ACCEPTED else "",
            ),
            ("Checks on receipt", _checks(receipt)),
            (
                "Temperature on receipt",
                f"{plain(receipt.temperature)} °C" if receipt.temperature is not None else "",
            ),
            ("Observations", cell(receipt.observations, wrap=True)),
            (
                "Storage condition in transport",
                receipt.get_condition_display(),
            ),
        ]
        if receipt.decided_by_id:
            facts.append(
                (
                    "Assessed by quality",
                    cell(
                        receipt.get_status_display(),
                        sub=f"{person(receipt.decided_by)} · {when(receipt.decided_at)}",
                    ),
                )
            )
    facts.append(("Stored in", _location_cell(location)))
    if disposal is not None:
        facts += [
            ("Disposed of", cell(when(disposal.recorded_at), sub=person(disposal.recorded_by))),
            ("How", disposal.method),
        ]
    notice = None
    if key == State.PENDING:
        notice = {
            "tone": "warning",
            "label": "Awaiting quality assessment",
            "text": "The checks on receipt found that "
            + "; ".join(receipt.findings())
            + ". The sample takes no tests until a quality person who neither received nor "
            "sampled it accepts it with a signature.",
        }
    elif key == State.REJECTED:
        notice = {
            "tone": "danger",
            "label": "Rejected on receipt",
            "text": "This sample takes no tests and answers for nothing in its lot's testing. "
            + receipts.rejection_advice(receipt),
        }
    elif key == State.NOT_RECEIVED and lot.state == "quarantine":
        if rules := receipts.receipt_rules(lot):
            notice = {
                "tone": "info",
                "label": "Receipt required",
                "text": f"Rule set {rules[0]} requires the receipt of each sample before its "
                "first tests.",
            }
    actions = []
    if _can(user, *receipts.RECEIVERS) and receipt is None:
        if receipts.receipt_refusal(sample) is None:
            actions.append(
                action(
                    "Record receipt",
                    reverse("sampling:sample_receive", args=[sample.pk]),
                    primary=True,
                )
            )
    if key == State.PENDING and _can(user, receipts.ASSESSOR):
        refusal, is_permission = receipts.assessment_refusal(receipt, user)
        if refusal:
            actions.append(refused(refusal))
        else:
            actions.append(
                action(
                    "Assess receipt",
                    reverse("sampling:receipt_assess", args=[sample.pk]),
                    primary=True,
                )
            )
    if key == State.ACCEPTED and _can(user, *aliquots.KEEPERS):
        if aliquots.take_refusal(sample, receipt) is None:
            actions.append(
                action(
                    "Take aliquot",
                    reverse("sampling:aliquot_new", args=[sample.pk]),
                    primary=True,
                )
            )
    if key != State.DISPOSED and _can(user, *receipts.KEEPERS):
        if receipt is not None:
            actions.append(action("Move", reverse("sampling:sample_move", args=[sample.pk])))
        blockers = receipts.disposal_blockers(sample, lot)
        if blockers and lot.state == "quarantine" and key != State.REJECTED:
            # The full reasons are on the disposal page; the header says what it waits for.
            blockers = ["Disposal waits until the lot is decided."]
        actions.append(
            refused(blockers[0])
            if blockers
            else action(
                "Dispose of",
                reverse("sampling:sample_dispose", args=[sample.pk]),
                danger=True,
                more=True,
            )
        )
    actions.append(preparation_views.entry_action(user, sample, rows=used))
    actions.append(label_action("sample", sample.pk))
    return record_page(
        request,
        identifier=sample.reference,
        title=f"Sample of {lot.number}",
        crumbs=_crumbs(sample),
        state=_state_cell(key),
        notice=notice,
        meta=[("Receipt revision", receipt.revision if receipt else "")],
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
                _custody_rows(receipt, steps),
                "Not received in the laboratory.",
            ),
            *([aliquot_views.sample_section(sample)] if receipt is not None else []),
            *preparation_views.panels(sample),
            *([aliquot_views.uses_section(sample, used)] if used else []),
            *_excursions(sample),
        ],
        related=[sample, *([receipt] if receipt else []), *steps],
    )


def _excursions(sample):
    """[the panel of the storage excursions at a location while the sample was held there]."""
    from stability.excursion_views import records_section
    from stability.excursions import for_sample

    found = for_sample(sample)
    waiting = sample.lot.state == "quarantine" and any(e.awaiting for e in found)
    panel = records_section(
        found,
        "The lot's QC disposition waits for the review of an excursion awaiting it."
        if waiting
        else "",
    )
    return [panel] if panel else []


@login_required
@require_http_methods(["GET", "POST"])
def sample_receive(request, pk):
    require_role(request.user, *receipts.RECEIVERS)
    sample = _sample(pk)
    detail = reverse("sampling:sample_detail", args=[sample.pk])
    if refusal := receipts.receipt_refusal(sample):
        messages.error(request, refusal)
        return redirect(detail)
    record = receipts.current_record(sample)
    form = ReceiptForm(request.POST or None, unit=record.quantity_unit)
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: receipts.record_receipt(actor=request.user, sample=sample, **form.cleaned_data),
        )
        if done:
            if done.status == "pending":
                messages.warning(
                    request,
                    f"Receipt of {sample.reference} recorded. It awaits quality assessment "
                    "before its tests.",
                )
            else:
                messages.success(request, f"Receipt of {sample.reference} recorded.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title="Record receipt",
        crumbs=_crumbs(sample, "Record receipt"),
        cancel_url=detail,
        submit_label="Record receipt",
        intro="Record the sample when it reaches the laboratory, before its first tests. A check "
        "that does not find what was expected is a deviation: quality assesses it with a "
        "signature, and the sample takes no tests until then.",
        facts=[
            ("Sample", sample.reference),
            ("Lot", sample.lot.number),
            ("Sampled", f"{when(record.sampled_at)} · {person(record.sampled_by)}"),
            ("Amount sampled", _amount(record, sample)),
        ],
    )


@login_required
@require_http_methods(["GET", "POST"])
def receipt_assess(request, pk):
    require_role(request.user, receipts.ASSESSOR)
    sample = _sample(pk)
    detail = reverse("sampling:sample_detail", args=[sample.pk])
    receipt = (
        receipts.with_individual_source()
        .select_related("location", "received_by")
        .filter(sample=sample)
        .first()
    )
    if receipt is None:
        messages.error(request, f"The receipt of {sample.reference} is not recorded.")
        return redirect(detail)
    refusal, is_permission = receipts.assessment_refusal(receipt, request.user)
    if refusal and not is_permission:
        messages.error(request, refusal)
        return redirect(detail)
    blocked = refusal or ""
    form = ReceiptAssessmentForm(
        request.POST or None, initial={"expected_revision": receipt.revision}
    )
    if request.method == "POST" and not blocked and form.is_valid():
        data = form.cleaned_data
        done = run(
            form,
            lambda: receipts.assess_receipt(
                actor=request.user,
                pin=data["pin"],
                receipt=receipt,
                expected_revision=data["expected_revision"],
                accept=data["decision"] == "accept",
                reason=data["reason"],
            ),
        )
        if done:
            messages.success(
                request,
                f"Sample {sample.reference} "
                + ("accepted for testing." if done.status == "accepted" else "rejected."),
            )
            return redirect(detail)
    return render(
        request,
        "sampling/receipt_assess.html",
        {
            "page_title": "Assess receipt",
            "sample": sample,
            "receipt": receipt,
            "findings": "; ".join(receipt.findings()).capitalize() + ".",
            "form": form,
            "blocked": blocked,
            "cancel_url": detail,
            "crumbs": _crumbs(sample, "Assess receipt"),
        },
        status=403 if blocked else form_status(request, form),
    )


@login_required
@require_http_methods(["GET", "POST"])
def sample_move(request, pk):
    require_role(request.user, *receipts.KEEPERS)
    sample = _sample(pk)
    detail = reverse("sampling:sample_detail", args=[sample.pk])
    if refusal := receipts.move_refusal(sample):
        messages.error(request, refusal)
        return redirect(detail)
    here = receipts.current_location(sample)
    form = MoveSampleForm(request.POST or None, current=here)
    if request.method == "POST" and form.is_valid():
        step = run(
            form,
            lambda: receipts.move_sample(actor=request.user, sample=sample, **form.cleaned_data),
        )
        if step:
            messages.success(request, f"{sample.reference} moved to {step.to_location.code}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title="Move",
        crumbs=_crumbs(sample, "Move"),
        cancel_url=detail,
        submit_label="Record move",
        intro=f"Now in {here.label if here else 'no registered location'}. Record the move once "
        "the sample is in its new location; it is kept in its custody.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def sample_dispose(request, pk):
    require_role(request.user, *receipts.KEEPERS)
    sample = _sample(pk)
    detail = reverse("sampling:sample_detail", args=[sample.pk])
    if blockers := receipts.disposal_blockers(sample):
        messages.error(request, " ".join(blockers))
        return redirect(detail)
    form = DisposeSampleForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        step = run(
            form,
            lambda: receipts.dispose_sample(actor=request.user, sample=sample, **form.cleaned_data),
        )
        if step:
            messages.success(request, f"Disposal of {sample.reference} recorded.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title="Dispose of",
        crumbs=_crumbs(sample, "Dispose of"),
        cancel_url=detail,
        submit_label="Record disposal",
        submit_tone="danger",
        intro="Record the disposal once the sample has gone. Nothing more is recorded on it "
        "afterwards; its receipt and custody stay.",
    )
