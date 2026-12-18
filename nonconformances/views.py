"""Read-only Lab Ops facts and the queue of records concluded here."""

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404
from django.urls import reverse
from django.views.decorators.http import require_GET

from laboratory.ui import CANONICAL_ID, cell, list_page, make_filter, paginate, when

from . import followup, lab_ops
from .models import LabOpsState


def visible(user):
    return lab_ops.configured() and user.groups.filter(name__in=followup.ROLES).exists()


def assessment_tabs(request):
    if not visible(request.user):
        return []
    return [
        {"label": label, "url": reverse(name), "current": request.resolver_match.view_name == name}
        for label, name in (
            ("Impact assessments", "impact:list"),
            (followup.TITLE, "impact:lab_ops_open"),
        )
    ]


def status_fact(item):
    reading = followup.reading_for(item)
    if reading is None:
        return None
    if not reading.checked_at:
        return cell("No successful check yet" if reading.failed else "Awaiting first check")
    note = f"Checked {when(reading.checked_at)}"
    if reading.failed:
        note += " · Latest check failed"
    return cell(
        reading.get_status_display(),
        tone="neutral" if reading.status == LabOpsState.CLOSED else "progress",
        sub=note,
    )


def _row(reading):
    item = reading.request
    if item.investigation_id:
        subject = item.investigation
        route, kind = "analytical:investigation_detail", "Investigation"
    else:
        subject = item.assessment
        route, kind = "impact:detail", "Impact assessment"
    return [
        cell(subject.label, reverse(route, args=[subject.pk]), sub=kind, identifier=True),
        cell(
            reading.get_status_display(),
            tone="progress",
            sub="Latest check failed" if reading.failed else "",
        ),
        when(reading.checked_at),
        cell(item.number, item.link, link_rel="noopener noreferrer", identifier=True),
        when(reading.waiting_since),
    ]


@login_required
@require_GET
def lab_ops_open(request):
    records = followup.open_records(request.user)
    if not lab_ops.configured():
        raise Http404
    choices = [(s.value, s.label) for s in LabOpsState if s != LabOpsState.CLOSED]
    form, data = make_filter(request, choices)
    if text := data.get("q"):
        match = Q(request__number__icontains=text)
        kind, _, number = text.upper().partition("-")
        if CANONICAL_ID.fullmatch(number):
            if kind == "INV":
                match |= Q(request__investigation_id=int(number))
            elif kind == "IA":
                match |= Q(request__assessment_id=int(number))
        records = records.filter(match)
    if data.get("status"):
        records = records.filter(status=data["status"])
    # Leave the saved body and signed evidence out of this query.
    records = records.select_related("request__investigation", "request__assessment").only(
        "status",
        "checked_at",
        "attempted_at",
        "request__number",
        "request__link",
        "request__investigation__id",
        "request__assessment__id",
    )
    page, sort, descending = paginate(
        request,
        records,
        {
            "concluded": "waiting_since",
            "number": "request__number",
            "status": "status",
            "checked": "checked_at",
        },
        "concluded",
    )
    return list_page(
        request,
        title=followup.TITLE,
        intro="Concluded investigations and impact assessments with a nonconformance still "
        "open at the last successful check. Search by record or Lab Ops number.",
        noun="open Lab Ops nonconformances",
        columns=[
            ("Record", None, False),
            ("Lab Ops status", "status", False),
            ("Checked", "checked", False),
            ("Nonconformance", "number", False),
            ("Concluded", "concluded", False, "low"),
        ],
        rows=[_row(reading) for reading in page],
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        empty_body="No concluded record has a nonconformance last checked as open.",
        extra={"tabs": assessment_tabs(request)},
    )
