"""Pages of stability reports and protocol summaries (HTTP only; the rules are in
``stability.services``, what a report holds in ``stability.reports``)."""

from datetime import date

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_http_methods

from core.display import display_day
from core.models import ElectronicSignature
from core.services import require_role
from laboratory.ui import (
    access,
    action,
    calendar_day,
    cell,
    form_page,
    list_page,
    make_filter,
    paginate,
    person,
    record_page,
    refused,
    roles_of,
    run_form,
    section,
    sign_page,
    status,
    when,
)

from . import reports, services
from .forms import ReportForm, ReportSignForm, ReportWithdrawForm, SummaryIntervalForm
from .models import Protocol, StabilityReport, Study

HOME = "Stability and retention"
LIST = "Reports"
QUALITY = "quality"
KIND = StabilityReport.Kind
STATE = StabilityReport.State
MINE = "mine"
STATUS_FILTER = [
    (MINE, "Awaiting my signature"),
    ("awaiting", "Awaiting signature"),
    ("signed", "Signed"),
    ("withdrawn", "Withdrawn"),
]
WHAT_IT_IS = (
    "A stability report holds the results of one study, or a summary those of every study of a "
    "protocol, as the record stood when it was written, with a conclusion. A second quality "
    "person who did not write it signs it."
)
OUTCOMES = {"conforms": ("Meets the criterion", "success"), "fails": ("Fails", "danger")}


def _crumbs(*trail):
    return [(HOME, reverse("stability:overview")), (LIST, reverse("stability:report_list")), *trail]


def detail_url(report):
    return reverse("stability:report_detail", args=[report.pk])


def _quality(user):
    return QUALITY in roles_of(user)


def state_cell(report):
    if report.state == STATE.AWAITING:
        return status("Awaiting signature", "progress")
    if report.state == STATE.WITHDRAWN:
        return status("Withdrawn", "neutral")
    return status("Signed", "success")


def reports_to_sign(user):
    """Reports awaiting signature that ``user`` may sign: none unless ``user`` holds the quality
    role on an active account, and never one ``user`` wrote or holds data of (the quality
    dashboard's count). At most one report awaits per study or protocol code."""
    if not (user.is_active and _quality(user)):
        return StabilityReport.objects.none().annotate(waiting_since=F("written_at"))
    from analytical.gates import authored_by
    from analytical.models import AnalyticalTest

    awaiting = StabilityReport.objects.filter(state=STATE.AWAITING).exclude(written_by=user)
    # The user's own stability data, read once, against each report's results.
    mine = AnalyticalTest.objects.filter(authored_by(user.pk), pull__isnull=False)
    tests, keys = set(), set()
    for pk, pull, code in mine.values_list("pk", "pull_id", "test_code"):
        tests.add(pk)
        keys.add((pull, code))
    authored = []
    if tests:
        for report in awaiting.only("pk", "content"):
            held, investigated = services.report_result_keys(report)
            if held & keys or investigated & tests:
                authored.append(report.pk)
    return awaiting.exclude(pk__in=authored).annotate(waiting_since=F("written_at"))


def _subject_cell(report):
    if report.study_id:
        return cell(
            report.study.identifier,
            reverse("stability:study_detail", args=[report.study_id]),
            sub=f"Lot {report.study.lot.number}",
            identifier=True,
        )
    return cell(
        report.protocol_code,
        reverse("stability:protocol_detail", args=[report.protocol_id]),
        sub="Every study",
        code=True,
    )


def _report_cell(report):
    return cell(
        report.identifier, detail_url(report), sub=report.get_kind_display(), identifier=True
    )


# List ---------------------------------------------------------------------------------------


@login_required
@require_http_methods(["GET"])
def report_list(request):
    access(request.user)
    form, data = make_filter(request, STATUS_FILTER)
    queryset = StabilityReport.objects.select_related("study__lot", "protocol")
    if data.get("q"):
        q = data["q"]
        queryset = queryset.filter(
            Q(protocol_code__icontains=q)
            | Q(protocol__product__icontains=q)
            | Q(study__identifier__icontains=q)
            | Q(study__lot__number__icontains=q)
        )
    if data.get("status") == MINE:
        queryset = queryset.filter(pk__in=reports_to_sign(request.user).values("pk"))
    elif data.get("status"):
        queryset = queryset.filter(state=data["status"])
    page, sort, descending = paginate(
        request,
        queryset,
        {"written": ["written_at"], "protocol": ["protocol_code", "written_at"]},
        "-written",
    )
    rows = [
        [
            _report_cell(report),
            cell(report.protocol_code, code=True, sub=report.protocol.product),
            _subject_cell(report),
            state_cell(report),
            when(report.written_at),
        ]
        for report in page
    ]
    return list_page(
        request,
        title=LIST,
        intro=WHAT_IT_IS,
        noun="reports",
        columns=[
            ("Report", None, False),
            ("Protocol", "protocol", False),
            ("Of", None, False),
            ("State", None, False),
            ("Written", "written", False, "low"),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        empty_body="Quality writes a report from a study's page and a summary from a protocol's "
        "page.",
    )


# New ----------------------------------------------------------------------------------------


def _number(request, name):
    value = request.GET.get(name, "")
    if not value.isascii() or not value.isdigit() or len(value) > 19:
        return None
    return int(value)


@login_required
@require_http_methods(["GET", "POST"])
def report_new(request):
    require_role(request.user, QUALITY)
    study = protocol = None
    if (pk := _number(request, "study")) is not None:
        study = get_object_or_404(Study.objects.select_related("protocol", "lot"), pk=pk)
        kind = KIND.INTERIM if study.state == Study.State.ACTIVE else KIND.FINAL
        back = reverse("stability:study_detail", args=[study.pk])
        title = f"{'Interim' if kind == KIND.INTERIM else 'Final'} report · {study.identifier}"
        intro = (
            f"The report of {study.identifier} (lot {study.lot.number}) holds what the record "
            "holds when you write it: the protocol version, every reviewed result by condition "
            "and time point with its criterion, the time points not yet tested or reviewed, "
            "missed pulls, investigations, out-of-trend alerts and the concluded shelf-life "
            "evaluations that use the study. Results reviewed later appear only in a later report."
        )
        if kind == KIND.FINAL:
            intro += f" The study is {study.get_state_display().lower()}: this is its final report."
    elif (pk := _number(request, "protocol")) is not None:
        protocol = get_object_or_404(Protocol, pk=pk)
        kind = KIND.SUMMARY
        back = reverse("stability:protocol_detail", args=[protocol.pk])
        # A summary is of the protocol code's version in force, whichever version's page led here.
        protocol = reports.summary_protocol(protocol.code) or protocol
        title = f"Summary · {protocol.code}"
        intro = (
            f"The summary holds the record of every study of {protocol.code}, whatever its "
            "version, as it stands when you write it. It names the previous signed summary."
        )
    else:
        messages.warning(request, "Write a report from a study's page or a protocol's page.")
        return redirect("stability:report_list")
    form = ReportForm(request.POST or None, initial={"kind": kind})
    refusal = services.report_refusal(kind, study=study, protocol=protocol)
    if refusal and request.method == "GET":
        # The form is not bound yet, so the refusal is shown above it; writing still refuses.
        messages.warning(request, refusal)
    if request.method == "POST" and form.is_valid():
        # The kind the page offered when it was opened: a study closed since refuses an interim
        # report rather than turning its conclusion into a final report's.
        report, _ = run_form(
            request,
            form,
            lambda: services.write_report(
                actor=request.user,
                kind=form.cleaned_data["kind"],
                study=study,
                protocol=protocol,
                conclusion=form.cleaned_data["conclusion"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if report:
            messages.success(
                request, f"{report.identifier} written. Another quality person signs it."
            )
            return redirect(detail_url(report))
    return form_page(
        request,
        form,
        title=title,
        crumbs=_crumbs(("New report", None)),
        submit="Write report",
        cancel_url=back,
        intro=intro,
    )


# Detail -------------------------------------------------------------------------------------


def _study_link(block, linked):
    if not linked:
        return block["study"]
    return cell(
        block["study"],
        reverse("stability:study_detail", args=[block["id"]]),
        sub=f"Lot {block['lot']}",
        identifier=True,
    )


def _day(text):
    return calendar_day(date.fromisoformat(text)) if text else ""


def _result_text(item):
    if item["values"]:
        text = "; ".join(value["reported"] or "No result" for value in item["values"])
    else:
        text = item["note"]
    if item["outcome"] in OUTCOMES:
        label, tone = OUTCOMES[item["outcome"]]
        return status(f"{text} · {label.lower()}", tone)
    if item["values"] and item["note"]:
        # Reviewed but not decided: out of specification under an open investigation.
        return status(f"{text} · {item['note']}", "warning")
    return status(text, "neutral")


def content_sections(content, *, linked=True):
    """The tables of a report's frozen content (``linked`` adds links to the live records)."""
    blocks = content["studies"]
    many = len(blocks) > 1
    sections = []
    if many:
        sections.append(
            section(
                "Studies",
                [
                    ("Study", False),
                    ("Protocol version", False),
                    ("Container closure", False, "medium"),
                    ("State", False),
                    ("Results", True),
                    ("Pending", True, "low"),
                ],
                [
                    [
                        _study_link(block, linked),
                        f"{block['protocol']['code']} v{block['protocol']['version']}",
                        block["container_closure"],
                        block["state_label"],
                        cell(str(len(block["results"])), numeric=True),
                        cell(str(len(block["pending"])), numeric=True),
                    ]
                    for block in blocks
                ],
                "No study.",
            )
        )
    for block in blocks:
        prefix = f"{block['study']} · " if many else ""
        by_condition = {}
        for item in block["results"]:
            by_condition.setdefault(item["condition"], []).append(item)
        setpoints = {c["label"]: c["setpoint"] for c in block["conditions"]}
        for condition, items in by_condition.items():
            sections.append(
                section(
                    f"{prefix}Results · {condition}",
                    [
                        ("Time point", False),
                        ("Test", False),
                        ("Acceptance criterion", False, "medium"),
                        ("Result", False),
                    ],
                    [
                        [
                            item["timepoint"],
                            cell(item["name"], sub=item["test_code"]),
                            item["criterion"],
                            _result_text(item),
                        ]
                        for item in sorted(items, key=lambda i: (i["interval_days"], i["pull"]))
                    ],
                    "",
                    note=setpoints.get(condition, ""),
                )
            )
        if not by_condition:
            sections.append(
                section(f"{prefix}Results", [("Result", False)], [], "No reviewed result yet.")
            )
    pending = [(block, item) for block in blocks for item in block["pending"]]
    sections.append(
        section(
            "Not yet tested or reviewed",
            [
                ("Study", False),
                ("Condition", False),
                ("Time point", False),
                ("Test", False),
                ("Why", False),
            ],
            [
                [
                    block["study"],
                    item["condition"],
                    item["timepoint"],
                    item["test_code"],
                    item["reason"],
                ]
                for block, item in pending
            ],
            "Every time point has its reviewed results.",
        )
    )
    missed = [(block, item) for block in blocks for item in block["missed"]]
    sections.append(
        section(
            "Missed pulls",
            [
                ("Study", False),
                ("Condition", False),
                ("Time point", False),
                ("Due", False),
                ("Reason", False),
            ],
            [
                [
                    block["study"],
                    item["condition"],
                    item["timepoint"],
                    _day(item["due"]),
                    cell(item["reason"], wrap=True),
                ]
                for block, item in missed
            ],
            "No pull was missed.",
        )
    )
    found = [(block, item) for block in blocks for item in block["investigations"]]
    sections.append(
        section(
            "Investigations",
            [
                ("Study", False),
                ("Investigation", False),
                ("Test", False),
                ("Trigger", False),
                ("Status", False),
            ],
            [
                [
                    block["study"],
                    cell(
                        item["label"],
                        reverse("analytical:investigation_detail", args=[item["id"]]),
                        identifier=True,
                    )
                    if linked
                    else item["label"],
                    item["test_code"],
                    cell(item["trigger"], wrap=True),
                    item["outcome"] or item["phase"],
                ]
                for block, item in found
            ],
            "No investigation of these results.",
        )
    )
    alerts = [(block, item) for block in blocks for item in block["trend_alerts"]]
    sections.append(
        section(
            "Out-of-trend alerts",
            [
                ("Study", False),
                ("Chart", False),
                ("Time point", False),
                ("Result", False),
                ("Evaluation", False),
            ],
            [
                [
                    block["study"],
                    cell(item["chart"], sub=f"{item['condition']} · {item['test_code']}"),
                    item["timepoint"],
                    item["reported"],
                    " · ".join(
                        part
                        for part in (
                            item["evaluation"],
                            item["evaluation_state"],
                            item["evaluation_outcome"],
                        )
                        if part
                    )
                    or "No evaluation yet",
                ]
                for block, item in alerts
            ],
            "No out-of-trend alert.",
        )
    )
    if not many:
        # One study: its column would repeat the same identifier on every row.
        for found_section in sections:
            if found_section["columns"] and found_section["columns"][0][0] == "Study":
                found_section["columns"] = found_section["columns"][1:]
                found_section["rows"] = [row[1:] for row in found_section["rows"]]
    evaluations, seen = [], set()
    for block in blocks:
        for item in block["shelf_life"]:
            if item["id"] not in seen:
                seen.add(item["id"])
                evaluations.append(item)
    sections.append(
        section(
            "Shelf-life evaluations",
            [("Evaluation", False), ("Of", False), ("Outcome", False)],
            [
                [
                    cell(
                        item["identifier"],
                        reverse("stability:shelf_life_detail", args=[item["id"]]),
                        identifier=True,
                    )
                    if linked
                    else item["identifier"],
                    item["title"],
                    f"{item['outcome']} · {item['months']} months"
                    if item["months"]
                    else item["outcome"],
                ]
                for item in evaluations
            ],
            "No concluded shelf-life evaluation uses these studies.",
        )
    )
    return sections


def _report(pk):
    return get_object_or_404(
        StabilityReport.objects.select_related("study__lot", "protocol", "written_by", "previous"),
        pk=pk,
    )


def _signature(report):
    return (
        ElectronicSignature.objects.filter(
            object_type=report._meta.label_lower, object_id=str(report.pk), meaning="approved"
        )
        .select_related("signer")
        .first()
    )


def _facts(report):
    content = report.content
    as_of = parse_datetime(content["as_of"])
    facts = [("Kind", report.get_kind_display())]
    if report.study_id:
        block = content["studies"][0]
        facts += [
            ("Study", _subject_cell(report)),
            ("Container closure", block["container_closure"]),
            ("Study state", block["state_label"]),
        ]
        if block["state"] == Study.State.TERMINATED:
            facts.append(
                ("Terminated", cell(block["closing_reason"] or "No reason recorded", wrap=True))
            )
    else:
        facts.append(("Studies", str(len(content["studies"]))))
    protocol = content["protocol"]
    facts += [
        (
            "Protocol",
            cell(
                f"{protocol['code']} v{protocol['version']}",
                reverse("stability:protocol_detail", args=[protocol["id"]]),
                sub=protocol["product"],
                code=True,
            ),
        ),
        ("Conclusion", cell(report.conclusion, wrap=True)),
        ("Record as of", when(as_of)),
        ("Written by", person(report.written_by)),
    ]
    if report.previous_id:
        facts.append(("Previous report", _report_cell(report.previous)))
    if report.state == STATE.SIGNED:
        facts.append(("Signed", when(report.signed_at)))
    return facts


def _actions(user, report):
    actions = [action("Print PDF", reverse("stability:report_pdf", args=[report.pk]))]
    if report.state != STATE.AWAITING or not _quality(user):
        return actions
    denial = services.report_denial(user, report)
    return [
        *actions,
        action("Withdraw", reverse("stability:report_withdraw", args=[report.pk]), more=True),
        refused(denial)
        if denial
        else action("Sign", reverse("stability:report_sign", args=[report.pk]), True),
    ]


@login_required
@require_http_methods(["GET"])
def report_detail(request, pk):
    access(request.user)
    report = _report(pk)
    notice = None
    if report.state == STATE.WITHDRAWN:
        notice = {
            "tone": "neutral",
            "label": "Withdrawn",
            "text": "This report was withdrawn and will not be signed. It stays in the record.",
        }
    elif report.state == STATE.AWAITING:
        notice = {
            "tone": "info",
            "label": "Awaiting signature",
            "text": "A quality person who did not write this report checks it against the record "
            "and signs it. What it holds does not change: a later result needs a later report.",
        }
    return record_page(
        request,
        identifier=report.identifier,
        title=f"{report.get_kind_display()} · {report.subject}",
        crumbs=_crumbs((report.identifier, None)),
        state=state_cell(report),
        facts=_facts(report),
        meta=[("Content SHA-256", report.content_hash[:16]), ("Record revision", report.revision)],
        actions=_actions(request.user, report),
        notice=notice,
        sections=content_sections(report.content),
        related=[report],
    )


# Sign, withdraw, print ------------------------------------------------------------------------


@login_required
@require_http_methods(["GET", "POST"])
def report_sign(request, pk):
    require_role(request.user, QUALITY)
    report = _report(pk)
    detail = detail_url(report)
    form = ReportSignForm(request.POST or None, initial={"expected_revision": report.revision})
    return sign_page(
        request,
        form,
        title=f"Sign report · {report.identifier}",
        identifier=report.identifier,
        meaning="approved",
        meaning_text="You have checked this report against the record and approve its "
        "conclusion. Your signature covers what it holds as written; it never changes.",
        button="Sign report",
        facts=[
            ("Report", f"{report.get_kind_display()} · {report.subject}"),
            ("Conclusion", cell(report.conclusion, wrap=True)),
            ("Written by", person(report.written_by)),
            ("Content SHA-256", report.content_hash),
        ],
        revision=report.revision,
        cancel_url=detail,
        run=lambda d: services.sign_report(
            actor=request.user,
            pin=d["pin"],
            report=report,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
        ),
        success=f"{report.identifier} signed.",
        success_url=detail,
        denial=services.report_denial(request.user, report),
        crumbs=_crumbs((report.identifier, detail), ("Sign", None)),
    )


@login_required
@require_http_methods(["GET", "POST"])
def report_withdraw(request, pk):
    require_role(request.user, QUALITY)
    report = _report(pk)
    detail = detail_url(report)
    if report.state != STATE.AWAITING:
        messages.warning(
            request,
            f"{report.identifier} is {report.get_state_display().lower()}: it no longer changes.",
        )
        return redirect(detail)
    form = ReportWithdrawForm(request.POST or None, initial={"expected_revision": report.revision})
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.withdraw_report(
                actor=request.user,
                report=report,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(request, f"{report.identifier} withdrawn.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Withdraw {report.identifier}",
        crumbs=_crumbs((report.identifier, detail), ("Withdraw", None)),
        submit="Withdraw report",
        cancel_url=detail,
        intro="A withdrawn report is never signed and stays in the record. A new report of the "
        "same study or protocol can then be written.",
    )


@login_required
@require_http_methods(["GET"])
def report_pdf(request, pk):
    """The report as a PDF with its signature, for whoever may read it. Printing is recorded."""
    from reporting.render import FONT_URL, RenderError, write_pdf

    access(request.user)
    report = _report(pk)
    signature = _signature(report)
    html = render_to_string(
        "stability/pdf/report.html",
        {
            "report": report,
            "content": report.content,
            "as_of": parse_datetime(report.content["as_of"]),
            "sections": content_sections(report.content, linked=False),
            "signature": signature,
            "printed_at": timezone.now(),
            "printed_by": request.user,
            "synthetic_notice": getattr(settings, "REPORT_SYNTHETIC_DATA_NOTICE", True),
        },
    )
    try:
        data, served = write_pdf(html)
    except Exception as exc:  # renderer and font failures
        raise RenderError(str(exc) or exc.__class__.__name__) from exc
    if FONT_URL not in served or not data.startswith(b"%PDF-"):
        raise RenderError("The report could not be printed.")
    services.record_report_print(actor=request.user, report=report)
    response = HttpResponse(data, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{report.identifier}.pdf"'
    response["Cache-Control"] = "no-store"
    return response


# The protocol's and the study's side ----------------------------------------------------------


@login_required
@require_http_methods(["GET", "POST"])
def summary_interval(request, pk):
    require_role(request.user, QUALITY)
    protocol = get_object_or_404(Protocol, pk=pk)
    back = reverse("stability:protocol_detail", args=[protocol.pk])
    current = reports.schedule_of(protocol.code)
    form = SummaryIntervalForm(
        request.POST or None,
        initial={"interval_months": current.interval_months if current else None},
    )
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.set_summary_interval(
                actor=request.user,
                protocol=protocol,
                interval_months=form.cleaned_data["interval_months"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(request, f"Summary review of {protocol.code} set.")
            return redirect(back)
    return form_page(
        request,
        form,
        title=f"Summary review · {protocol.code}",
        crumbs=[
            (HOME, reverse("stability:overview")),
            ("Protocols", reverse("stability:protocol_list")),
            (protocol.identifier, back),
            ("Summary review", None),
        ],
        submit="Save interval",
        cancel_url=back,
        intro="No summary review is due until an interval is set. With no signed summary yet, "
        "the first is due on the day reviews started, and changing the interval does not put it "
        "off; after that, the interval after the latest signed summary, never before the day "
        "reviews started. The interval applies to every version of the protocol.",
    )


def summary_fact(protocol):
    """The protocol page's fact on its summary review: the interval and the next due day."""
    schedule = reports.schedule_of(protocol.code)
    if schedule is None or schedule.interval_months is None:
        return cell("No review interval set", muted=True)
    due = reports.summary_due(protocol.code, schedule)
    today = timezone.localdate()
    return cell(
        f"Every {schedule.interval_months} months",
        sub=("Overdue since " if due < today else "Next due ") + display_day(due),
    )


def report_rows(queryset):
    return [
        [
            _report_cell(report),
            state_cell(report),
            person(report.written_by),
            when(report.written_at),
        ]
        for report in queryset.select_related("written_by")
    ]


REPORT_COLUMNS = [
    ("Report", False),
    ("State", False),
    ("Written by", False, "medium"),
    ("Written", False, "low"),
]


def protocol_section(protocol):
    found = StabilityReport.objects.filter(protocol_code=protocol.code, kind=KIND.SUMMARY).order_by(
        "-written_at", "-pk"
    )
    return section(
        "Summaries",
        REPORT_COLUMNS,
        report_rows(found),
        "No summary of this protocol's studies yet.",
        note="Summaries of every study of this protocol code, whatever the version.",
    )


def protocol_actions(user, protocol):
    if not _quality(user) or protocol.state == Protocol.State.DRAFT:
        return []
    if reports.summary_protocol(protocol.code) is None:
        return []  # A withdrawn draft of a code never approved: nothing to summarize.
    return [
        action(
            "Write summary", f"{reverse('stability:report_new')}?protocol={protocol.pk}", more=True
        ),
        action(
            "Summary review", reverse("stability:summary_interval", args=[protocol.pk]), more=True
        ),
    ]


def study_section(study):
    found = StabilityReport.objects.filter(study_links__study=study).order_by("-written_at", "-pk")
    return section(
        "Reports",
        REPORT_COLUMNS,
        report_rows(found),
        "No report holds this study yet.",
        note="Reports of this study and summaries of its protocol that hold it.",
    )


def study_action(user, study):
    if not _quality(user):
        return None
    return action(
        "Write report" if study.state == Study.State.ACTIVE else "Write final report",
        f"{reverse('stability:report_new')}?study={study.pk}",
        more=study.state == Study.State.ACTIVE,
    )
