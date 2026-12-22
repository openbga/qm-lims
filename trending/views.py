"""Pages of trend charts, their limits and out-of-trend evaluations (HTTP only; the rules are in
``trending.services``, the reading of results in ``trending.series``)."""

from datetime import date, datetime
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import CharField, Count, Exists, OuterRef, Q, Subquery
from django.db.models.functions import Cast
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from catalog.units import plain
from catalog.views import form_page
from catalog.web import can, run
from core import grids
from core.models import AuditEvent
from core.people import person
from core.services import require_role
from laboratory.forms import SigningForm
from laboratory.ui import (
    action,
    cell,
    critical,
    day,
    list_page,
    make_filter,
    paginate,
    record_page,
    refused,
    section,
    section_tabs,
    sign_page,
    status,
)
from laboratory.ui import when as stamp

from . import media, plot, review, services
from .forms import (
    AlertsForm,
    ChartForm,
    ConcludeForm,
    FindingsForm,
    LimitsForm,
    MediaChartForm,
    ReviewExportForm,
    ReviewForm,
    StabilityChartForm,
    StabilityRulesForm,
)
from .models import Chart, Evaluation, Limits
from .rules import ADVISED_BASELINE, MEDIA_MIN_BASELINE, describe, describe_stability
from .series import all_series, broken_text, series_of

SECTION = "Trends"
SHOWN = 100  # the latest results drawn and listed on a chart's page
QUALITY = services.QUALITY
WHAT_IT_IS = (
    "A trend chart follows one test of one material at one stage: the reviewed results of its "
    "lots in the order their reviews were signed, judged by the limits and rules quality "
    "approved."
)
WHAT_STABILITY_IS = (
    "A trend chart of stability results follows one test at one storage condition of the "
    "studies of a protocol in one container closure: each reviewed result of their pulls, by "
    "study and months on stability, judged by the rules quality approved."
)
WHAT_MEDIA_IS = (
    "A trend chart of media performance follows one test organism and strain on the lots of one "
    "culture medium: the productivity ratio, or the recovery of a counted check, of each "
    "growth-promotion check for release in force, in the order the media were read, judged by the "
    "limits and rules quality approved."
)
CHART_FILTER = [
    ("alerts", "Open alerts"),
    ("no_limits", "No approved version"),
    ("draft", "Version drafted"),
    ("mine", "Awaiting my approval"),
]
EVALUATION_FILTER = [("open", "Open"), ("concluded", "Concluded")]


def access(user):
    """The rule of every staff trend page that only reads (charts, limits and evaluations), which
    the assistant look-ups of trend charts and out-of-trend evaluations apply too."""
    require_role(user, *services.READ_ROLES)


def _read(request):
    access(request.user)


def trend_tabs(request):
    """The section's tabs, without the product review for a reader who may not open it."""
    tabs = section_tabs(request)
    if can_review(request.user):
        return tabs
    hidden = reverse("trending:product_review")
    return [tab for tab in tabs if tab["url"] != hidden]


def can_review(user):
    return can(user, *review.REVIEW_ROLES)


def _crumbs(*trail):
    return [(SECTION, reverse("trending:chart_list")), *trail]


def chart_url(chart):
    return reverse("trending:chart_detail", args=[chart.pk])


def limits_url(limits):
    return reverse("trending:limits_detail", args=[limits.pk])


def evaluation_url(evaluation):
    return reverse("trending:evaluation_detail", args=[evaluation.pk])


def _count(number, noun):
    return f"{number} {noun}{'' if number == 1 else 's'}"


def chart_state(series):
    alerts = len(series.open_alerts)
    if alerts:
        return status(_count(alerts, "open alert"), "danger")
    if series.current is None:
        noun = "rules" if series.chart.is_stability else "limits"
        return status(f"No approved {noun}", "neutral")
    return status("No open alert", "success")


def limits_state(limits):
    if limits.state == Limits.State.DRAFT:
        return status("Draft", "progress")
    if limits.superseded_at:
        return status("Superseded", "neutral")
    return status("In force", "success")


def evaluation_state(evaluation):
    if evaluation.state == Evaluation.State.OPEN:
        return status("Open", "warning")
    tone = "danger" if evaluation.outcome == Evaluation.Outcome.CONFIRMED else "success"
    return status(evaluation.get_outcome_display(), tone)


def rules_in_words(limits):
    """Each rule of a version with its settings, which the assistant look-up of trend charts
    returns too."""
    if limits.basis == Limits.Basis.STABILITY:
        return [describe_stability(rule, limits) for rule in limits.rules]
    return [
        describe(rule, run_length=limits.run_length, trend_length=limits.trend_length)
        for rule in limits.rules
    ]


def rules_text(limits):
    return "; ".join(rules_in_words(limits))


def study_url(study):
    return reverse("stability:study_detail", args=[study.pk])


def _follows(chart):
    """What a chart follows, for its list row: the material, or the protocol and condition."""
    if chart.is_stability:
        return cell(
            chart.material.code,
            sub=f"{chart.protocol_code} · {chart.condition} · {chart.container_closure}",
        )
    if chart.is_media:
        return cell(chart.medium, sub=chart.strain_text)
    return cell(chart.material.code, sub=chart.material.name)


def value_text(value, unit):
    return f"{plain(value)} {unit}".strip() if value is not None else ""


def reagent_url(lot_id):
    return reverse("laboratory:reagent_detail", args=[lot_id])


# Charts ---------------------------------------------------------------------------------------


def charts_to_approve(user, queryset=None):
    """The charts of ``queryset`` (all charts by default) with a draft version that ``user`` may
    approve, annotated with ``waiting_since`` (a datetime: when that draft was drafted,
    ``Limits.drafted_at``).

    The person rule of ``services.approve_limits`` (permission ``quality``) and
    ``services.approval_denial``: the version is a draft and ``user`` is none of
    ``services.drafters``, whoever drafted it (``drafted_by``) or drafted or changed it (the
    actors of ``services.DRAFT_ACTIONS``). Refusals that apply to everyone (a changed baseline,
    version problems) are not applied: the draft still waits. None for an inactive account or one
    without the quality role."""
    queryset = Chart.objects.select_related("material") if queryset is None else queryset
    if not can(user, QUALITY):
        return queryset.none()
    edited = AuditEvent.objects.filter(
        object_type=Limits._meta.label_lower,
        object_id=Cast(OuterRef("pk"), CharField()),
        action__in=services.DRAFT_ACTIONS,
        actor=user.pk,
    )
    drafts = (
        Limits.objects.filter(chart=OuterRef("pk"), state=Limits.State.DRAFT)
        .exclude(drafted_by=user.pk)
        .exclude(Exists(edited))
    )
    return queryset.filter(Exists(drafts)).annotate(
        waiting_since=Subquery(drafts.order_by("drafted_at").values("drafted_at")[:1])
    )


def _series_by_chart(charts):
    """{chart id: Series} of ``charts``, read once for all of them, with only what judging a
    result needs (a list shows the counts and the last review, not the points)."""
    return {series.chart.pk: series for series in all_series(charts, light=True)}


def charts_with_open_alerts(queryset=None, series=None):
    """The charts of ``queryset`` (all charts by default) with an open out-of-trend alert: a
    result that broke a rule of the version in force and no evaluation covers yet (the
    ``open_alerts`` of each chart's series, read once for all of them). ``series`` receives the
    series read, for a page to reuse."""
    queryset = Chart.objects.select_related("material") if queryset is None else queryset
    found = _series_by_chart(queryset)
    if series is not None:
        series.update(found)
    return queryset.filter(pk__in=[pk for pk, s in found.items() if s.open_alerts])


@login_required
def chart_list(request):
    _read(request)
    form, data = make_filter(
        request,
        CHART_FILTER,
        extra={
            "kind": ("Chart of", Chart.Kind.choices),
            "stage": ("Stage", Chart._meta.get_field("stage").choices),
        },
    )
    queryset = Chart.objects.select_related("material")
    if q := data.get("q"):
        queryset = queryset.filter(
            Q(test_code__icontains=q)
            | Q(name__icontains=q)
            | Q(material__code__icontains=q)
            | Q(material__name__icontains=q)
            | Q(protocol_code__icontains=q)
            | Q(condition__icontains=q)
            | Q(medium__icontains=q)
            | Q(organism__icontains=q)
            | Q(strain__icontains=q)
        )
    if data.get("kind"):
        queryset = queryset.filter(kind=data["kind"])
    if data.get("stage"):
        queryset = queryset.filter(stage=data["stage"])
    series = {}
    match data.get("status"):
        case "alerts":
            queryset = charts_with_open_alerts(queryset, series)
        case "no_limits":
            queryset = queryset.exclude(versions__state=Limits.State.APPROVED)
        case "draft":
            queryset = queryset.filter(versions__state=Limits.State.DRAFT)
        case "mine":
            queryset = charts_to_approve(request.user, queryset)
    page, sort, descending = paginate(
        request,
        queryset.distinct(),
        {
            "chart": ["id"],
            "material": ["material__code", "medium", "test_code"],
            "test": ["test_code"],
        },
        "material",
    )
    series.update(_series_by_chart([chart for chart in page if chart.pk not in series]))
    rows = []
    for chart in page:
        current = series[chart.pk].current
        points = series[chart.pk].points
        rows.append(
            [
                cell(chart.identifier, chart_url(chart), sub=chart.name, identifier=True),
                _follows(chart),
                chart.test_code,
                chart.get_kind_display() if chart.is_media else chart.get_stage_display(),
                cell(f"v{current.version}", limits_url(current), identifier=True)
                if current
                else "",
                cell(str(len(points)), numeric=True),
                _last_result(chart, points),
                chart_state(series[chart.pk]),
            ]
        )
    return list_page(
        request,
        title="Trend charts",
        intro=WHAT_IT_IS + " A chart of stability results follows a test of a protocol's studies "
        "at one storage condition, and a chart of media performance the growth-promotion results "
        "of one test organism on a culture medium. A result that breaks a rule raises an "
        "out-of-trend alert for quality to evaluate.",
        noun="trend charts",
        columns=[
            ("Chart", "chart", False),
            ("Material", "material", False),
            ("Test", "test", False),
            ("Stage", None, False, "low"),
            ("Version", None, False),
            ("Results", None, True, "low"),
            ("Last reviewed", None, False, "low"),
            ("State", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "trend chart", "href": reverse("trending:chart_new")}
        if can(request.user, QUALITY)
        else None,
        extra={
            "tabs": trend_tabs(request),
            "also_new": [
                {
                    "label": "trend chart of media performance",
                    "href": reverse("trending:media_chart_new"),
                }
            ]
            if can(request.user, QUALITY)
            else [],
        },
        empty_body="Quality creates a chart for each test whose results it wants to follow, from "
        "a numeric or count test of a specification in force, from a stability study for "
        "its stability results, or from the growth-promotion results of a culture medium.",
    )


def _last_result(chart, points):
    """When the latest result was reviewed (a chart of media performance: the day its media were
    read)."""
    if not points:
        return ""
    return day(points[-1].read_on) if chart.is_media else stamp(points[-1].reviewed_at)


@login_required
@require_http_methods(["GET", "POST"])
def chart_new(request):
    require_role(request.user, QUALITY)
    form = ChartForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        chart = run(
            form,
            lambda: services.create_chart(
                actor=request.user,
                line=form.cleaned_data["line"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if chart:
            messages.success(request, f"{chart.identifier} created. Draft its limits next.")
            return redirect(chart_url(chart))
    return form_page(
        request,
        form,
        title="New trend chart",
        crumbs=_crumbs(("New trend chart", None)),
        cancel_url=reverse("trending:chart_list"),
        submit_label="Create chart",
        intro=WHAT_IT_IS + " Results are plotted at once; alerts start when limits are approved. "
        "A chart of stability results is created from its study's page.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def stability_chart_new(request, pk):
    require_role(request.user, QUALITY)
    study = get_object_or_404(services.chartable_studies(), pk=pk)
    protocol = study.protocol
    back = study_url(study)
    conditions = list(protocol.conditions.order_by("pk").values_list("label", flat=True))
    lines = services.stability_lines(protocol)
    form = StabilityChartForm(request.POST or None, conditions=conditions, lines=lines)
    if request.method == "POST" and form.is_valid():
        values = form.cleaned_data
        chart = run(
            form,
            lambda: services.create_stability_chart(
                actor=request.user,
                study=study,
                condition=values["condition"],
                test_code=values["test_code"],
                reason=values["reason"],
            ),
        )
        if chart:
            messages.success(request, f"{chart.identifier} created. Draft its rules next.")
            return redirect(chart_url(chart))
    intro = (
        f"{WHAT_STABILITY_IS} The chart follows every study of {protocol.code} "
        f"({protocol.product}) in {study.container_closure}, those started later included."
    )
    if not lines:
        intro += (
            " The protocol's specification in force states no numeric or count test for the "
            "tests it names, so no chart can be created."
        )
    return form_page(
        request,
        form,
        title="New trend chart of stability results",
        crumbs=[
            ("Stability", reverse("stability:overview")),
            ("Studies", reverse("stability:study_list")),
            (study.identifier, back),
            ("New trend chart", None),
        ],
        cancel_url=back,
        submit_label="Create chart",
        intro=intro,
        facts=[
            ("Study", study.identifier),
            ("Protocol", protocol.identifier),
            ("Container and closure", study.container_closure),
        ],
    )


@login_required
@require_http_methods(["GET", "POST"])
def media_chart_new(request):
    require_role(request.user, QUALITY)
    combinations = media.combinations(uncharted=True)
    form = MediaChartForm(request.POST or None, combinations=combinations)
    if request.method == "POST" and form.is_valid():
        chart = run(
            form,
            lambda: services.create_media_chart(
                actor=request.user,
                combination=form.cleaned_data["combination"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if chart:
            messages.success(request, f"{chart.identifier} created. Draft its limits next.")
            return redirect(chart_url(chart))
    intro = (
        f"{WHAT_MEDIA_IS} The chart follows every lot of the medium, those received later "
        "included. Results are plotted at once; alerts start when limits are approved."
    )
    if not combinations:
        intro += (
            " No growth-promotion check for release in force holds a productivity ratio or a "
            "counted result that no chart follows yet, so no chart can be created."
        )
    return form_page(
        request,
        form,
        title="New trend chart of media performance",
        crumbs=_crumbs(("New trend chart of media performance", None)),
        cancel_url=reverse("trending:chart_list"),
        submit_label="Create chart",
        intro=intro,
    )


def latest_points(series):
    """The results a chart's page lists, newest first, which the assistant look-up of trend
    charts returns too."""
    return list(reversed(series.points[-SHOWN:]))


def flag_text(point):
    """What the Flag column says of a result, or "", which the assistant look-up of trend charts
    returns too."""
    if not point.conforms:
        return "Failed its criterion" if point.test is None else "Out of specification"
    if point.raised:
        return "Alert" if point.covered else "Alert, not evaluated"
    return ""


def _point_flag(point):
    text = flag_text(point)
    if point.raised and point.covered:
        return cell(
            point.covered.evaluation.identifier,
            evaluation_url(point.covered.evaluation),
            pill=(text, "warning"),
            identifier=True,
        )
    return status(text, "danger") if text else ""


def _broken_text(point):
    return broken_text(point)


def _test_cell(test):
    return cell(
        test.label,
        reverse("analytical:test_detail", args=[test.pk]),
        sub=test.kind,
        identifier=True,
    )


def _lot_cell(test):
    return cell(test.lot.number, reverse("quality:lot_detail", args=[test.lot_id]), identifier=True)


def point_rows(points, unit):
    return [
        [
            _test_cell(point.test),
            _lot_cell(point.test),
            cell(f"{point.text} {unit}", numeric=True),
            stamp(point.reviewed_at),
            cell(f"v{point.limits.version}", limits_url(point.limits), identifier=True)
            if point.limits
            else "",
            _point_flag(point),
            cell(_broken_text(point), wrap=True),
        ]
        for point in points
    ]


POINT_COLUMNS = [
    ("Test", False),
    ("Lot", False),
    ("Result", True),
    ("Review signed", False),
    ("Limits", False, "low"),
    ("Flag", False),
    ("Rules broken", False, "medium"),
]
STUDY_POINT_COLUMNS = [
    ("Test", False),
    ("Study", False),
    ("Time point", False),
    ("Result", True),
    ("Review signed", False, "low"),
    ("Rules", False, "low"),
    ("Flag", False),
    ("Rules broken", False, "medium"),
]


def _study_cell(study):
    return cell(study.identifier, study_url(study), sub=f"Lot {study.lot.number}", identifier=True)


def study_point_rows(points, unit):
    return [
        [
            _test_cell(point.test),
            _study_cell(point.study),
            cell(
                point.pull.timepoint.label, reverse("stability:pull_detail", args=[point.pull.pk])
            ),
            cell(f"{point.text} {unit}", numeric=True),
            stamp(point.reviewed_at),
            cell(f"v{point.limits.version}", limits_url(point.limits), identifier=True)
            if point.limits
            else "",
            _point_flag(point),
            cell(_broken_text(point), wrap=True),
        ]
        for point in points
    ]


MEDIA_POINT_COLUMNS = [
    ("Lot", False),
    ("Read on", False),
    ("Result", True),
    ("Found", False, "medium"),
    ("Recorded", False, "low"),
    ("Limits", False, "low"),
    ("Flag", False),
    ("Rules broken", False, "medium"),
]


def _medium_cell(lot):
    return cell(lot.identifier, reagent_url(lot.pk), sub=lot.lot_number, identifier=True)


def media_point_rows(points, unit):
    return [
        [
            _medium_cell(point.lot),
            day(point.read_on),
            cell(value_text(point.value, unit), numeric=True),
            cell(point.found, wrap=True),
            stamp(point.reviewed_at),
            cell(f"v{point.limits.version}", limits_url(point.limits), identifier=True)
            if point.limits
            else "",
            _point_flag(point),
            cell(_broken_text(point), wrap=True),
        ]
        for point in points
    ]


def _rows(chart, points):
    if chart.is_stability:
        return STUDY_POINT_COLUMNS, study_point_rows(points, chart.unit)
    if chart.is_media:
        return MEDIA_POINT_COLUMNS, media_point_rows(points, chart.unit)
    return POINT_COLUMNS, point_rows(points, chart.unit)


def _chart(pk):
    return get_object_or_404(Chart.objects.select_related("material", "created_by"), pk=pk)


def _chart_actions(user, chart, series):
    if not can(user, QUALITY):
        return []
    actions = []
    draft = chart.versions.filter(state=Limits.State.DRAFT).first()
    if draft:
        actions.append(action(f"Open draft v{draft.version}", limits_url(draft)))
    else:
        actions.append(
            action(
                "Draft rules" if chart.is_stability else "Draft limits",
                reverse("trending:limits_new", args=[chart.pk]),
                not series.open_alerts,
            )
        )
    if series.open_alerts:
        actions.append(
            action("Evaluate alerts", reverse("trending:evaluation_new", args=[chart.pk]), True)
        )
    return actions


def _media_facts(chart, series):
    current = series.current
    lots = {point.lot.pk for point in series.points}
    facts = [
        ("Culture medium", chart.medium),
        ("Test organism", chart.strain_text),
        ("Quantity", chart.name),
        *([("Unit", chart.unit)] if chart.unit else []),
        (
            "Limits in force",
            cell(f"v{current.version}", limits_url(current), identifier=True)
            if current
            else "None",
        ),
    ]
    if current:
        facts += [
            ("Center line", value_text(current.center, chart.unit)),
            (
                "Limits",
                " to ".join(
                    value_text(v, chart.unit)
                    for v in (current.lower, current.upper)
                    if v is not None
                ),
            ),
            ("Rules", cell(rules_text(current), wrap=True)),
        ]
    facts += [
        (
            "Results plotted",
            f"{len(series.points)} from {len(lots)} lot{'' if len(lots) == 1 else 's'}",
        ),
        ("Created by", person(chart.created_by)),
    ]
    return facts


def _chart_notice(series):
    noun = "rules" if series.chart.is_stability else "limits"
    if series.open_alerts:
        return {
            "tone": "danger",
            "label": "Out-of-trend alerts",
            "text": f"{_count(len(series.open_alerts), 'result')} broke a rule of the version in "
            "force and no evaluation covers them yet. Quality evaluates them.",
        }
    if series.current is None:
        return {
            "tone": "info",
            "label": f"No approved {noun}",
            "text": f"Results are plotted, but no alert is raised until a version of the {noun} "
            "is approved.",
        }
    return None


def _stability_facts(chart, series):
    current = series.current
    studies = {point.study.pk for point in series.points}
    facts = [
        ("Product", chart.product),
        (
            "Protocol",
            cell(chart.protocol_code, code=True, sub=f"Material {chart.material.code}"),
        ),
        ("Container and closure", chart.container_closure),
        ("Storage condition", chart.condition),
        ("Test", f"{chart.test_code} · {chart.name}"),
        ("Unit", chart.unit),
        (
            "Rules in force",
            cell(f"v{current.version}", limits_url(current), identifier=True)
            if current
            else "None",
        ),
    ]
    if current:
        facts.append(("Rules", cell(rules_text(current), wrap=True)))
    facts += [
        (
            "Results plotted",
            f"{len(series.points)} from {len(studies)} stud{'y' if len(studies) == 1 else 'ies'}",
        ),
        ("Created by", person(chart.created_by)),
    ]
    return facts


@login_required
def chart_detail(request, pk):
    _read(request)
    chart = _chart(pk)
    series = series_of(chart)
    shown = series.points[-SHOWN:]
    note = ""
    if len(series.points) > len(shown):
        note = f"The latest {len(shown)} of {len(series.points)} results are drawn and listed."
    if chart.is_stability:
        drawing = plot.study_geometry(chart, shown, caption=note)
        facts = _stability_facts(chart, series)
    else:
        drawing = plot.geometry(chart, shown, caption=note)
        facts = _media_facts(chart, series) if chart.is_media else _release_facts(chart, series)
    columns = _rows(chart, [])[0]
    versions = list(chart.versions.order_by("-version"))
    evaluations = list(chart.evaluations.annotate(covered=Count("alerts")).order_by("-pk"))
    sections = [
        section(
            "Open alerts",
            columns,
            _rows(chart, list(reversed(series.open_alerts)))[1],
            "No open alert.",
            note="Results that passed their check's criterion and broke a rule of the version "
            "in force when their check was recorded, not yet covered by an evaluation."
            if chart.is_media
            else "Results that conform to their specification and broke a rule of the version in "
            "force when their review was signed, not yet covered by an evaluation.",
        ),
        section(
            "Results",
            columns,
            _rows(chart, latest_points(series))[1],
            "No result of a growth-promotion check for release in force yet."
            if chart.is_media
            else "No reviewed result of this test yet.",
            note="Newest first. "
            + (note or "")
            + (
                " A result that failed its check's criterion failed the check itself and raises "
                "no alert here."
                if chart.is_media
                else " A result that fails its specification is left to its "
                "out-of-specification investigation and raises no alert here."
            ),
        ),
    ]
    if series.unplotted:
        sections.append(_unplotted_section(chart, series))
    sections += [
        _versions_section(chart, versions),
        section(
            "Evaluations",
            [("Evaluation", False), ("State", False), ("Alerts", True), ("Opened", False)],
            [
                [
                    cell(e.identifier, evaluation_url(e), identifier=True),
                    evaluation_state(e),
                    cell(str(e.covered), numeric=True),
                    stamp(e.opened_at),
                ]
                for e in evaluations
            ],
            "No evaluation yet.",
        ),
    ]
    return record_page(
        request,
        identifier=chart.identifier,
        title=chart.title,
        crumbs=_crumbs((chart.identifier, None)),
        state=chart_state(series),
        facts=facts,
        actions=_chart_actions(request.user, chart, series),
        notice=_chart_notice(series),
        sections=sections,
        related=[chart],
        template="trending/chart_detail.html",
        extra={
            "drawing": drawing,
            "stability": chart.is_stability,
            "drawing_note": (
                "Results appear here once a review of this test is signed for a pull of these "
                "studies at this condition."
                if chart.is_stability
                else "Results appear here once a growth-promotion check for release of a lot of "
                "this medium records this organism's result."
                if chart.is_media
                else "Results appear here once a review of this test is signed for a lot of this "
                "material and stage."
            ),
        },
    )


def _unplotted_section(chart, series):
    if chart.is_media:
        return section(
            "Not plotted",
            [("Lot", False), ("Read on", False), ("Recorded", False), ("Why", False)],
            [
                [
                    _medium_cell(item.lot),
                    day(item.check.read_on),
                    stamp(item.reviewed_at),
                    cell(item.reason, wrap=True),
                ]
                for item in reversed(series.unplotted)
            ],
            "",
            note="Results of checks set aside because the test itself was not valid.",
        )
    if chart.is_stability:
        columns = [("Test", False), ("Study", False), ("Time point", False)]
        rows = [
            [_test_cell(item.test), _study_cell(item.pull.study), item.pull.timepoint.label]
            for item in reversed(series.unplotted)
        ]
    else:
        columns = [("Test", False), ("Lot", False)]
        rows = [
            [_test_cell(item.test), _lot_cell(item.test)] for item in reversed(series.unplotted)
        ]
    return section(
        "Not plotted",
        [*columns, ("Review signed", False), ("Why", False)],
        [
            [*row, stamp(item.reviewed_at), item.reason]
            for row, item in zip(rows, reversed(series.unplotted), strict=True)
        ],
        "",
        note="Reviewed results of this test without a value in the chart's unit.",
    )


def _versions_section(chart, versions):
    if chart.is_stability:
        return section(
            "Rules versions",
            [("Version", False), ("State", False), ("Rules", False), ("Approved", False, "low")],
            [
                [
                    cell(f"v{v.version}", limits_url(v), identifier=True),
                    limits_state(v),
                    cell(rules_text(v), wrap=True),
                    stamp(v.approved_at),
                ]
                for v in versions
            ],
            "No rules drafted yet.",
        )
    return section(
        "Limits versions",
        [
            ("Version", False),
            ("State", False),
            ("Basis", False),
            ("Center line", True),
            ("Lower limit", True),
            ("Upper limit", True),
            ("Approved", False, "low"),
        ],
        [
            [
                cell(f"v{v.version}", limits_url(v), identifier=True),
                limits_state(v),
                v.get_basis_display(),
                cell(value_text(v.center, chart.unit), numeric=True),
                cell(value_text(v.lower, chart.unit), numeric=True),
                cell(value_text(v.upper, chart.unit), numeric=True),
                stamp(v.approved_at),
            ]
            for v in versions
        ],
        "No limits drafted yet.",
    )


def _release_facts(chart, series):
    current = series.current
    facts = [
        ("Material", f"{chart.material.code} · {chart.material.name}"),
        ("Stage", chart.get_stage_display()),
        ("Test", f"{chart.test_code} · {chart.name}"),
        ("Unit", chart.unit),
        (
            "Limits in force",
            cell(f"v{current.version}", limits_url(current), identifier=True)
            if current
            else "None",
        ),
    ]
    if current:
        facts += [
            ("Center line", value_text(current.center, chart.unit)),
            (
                "Limits",
                " to ".join(
                    value_text(v, chart.unit)
                    for v in (current.lower, current.upper)
                    if v is not None
                ),
            ),
            ("Rules", cell(rules_text(current), wrap=True)),
        ]
    facts += [
        ("Results plotted", str(len(series.points))),
        ("Created by", person(chart.created_by)),
    ]
    return facts


# Limits ---------------------------------------------------------------------------------------


def _limits(pk):
    return get_object_or_404(Limits.objects.select_related("chart__material", "drafted_by"), pk=pk)


def stability_rules_facts(limits):
    chart = limits.chart
    facts = [
        ("Chart", cell(chart.identifier, chart_url(chart), sub=chart.title, identifier=True)),
        ("Rules", cell(rules_text(limits), wrap=True)),
    ]
    if {"prediction", "time_point"} & set(limits.rules):
        facts.append(("Confidence", f"{limits.confidence} %"))
    if "prediction" in limits.rules:
        facts.append(("Earlier time points needed", str(limits.min_times)))
    if "time_point" in limits.rules:
        facts.append(("Other studies needed", str(limits.min_studies)))
    if limits.change_amount is not None:
        facts.append(
            (
                "Change from the initial result",
                f"{plain(limits.change_amount)} % of the initial result"
                if limits.change_percent
                else value_text(limits.change_amount, chart.unit),
            )
        )
    if limits.shelf_life_months is not None:
        facts.append(("Shelf life", f"{limits.shelf_life_months} months"))
    facts.append(("Basis of the rules", cell(limits.rationale, wrap=True)))
    return facts


def limits_facts(limits):
    if limits.basis == Limits.Basis.STABILITY:
        return stability_rules_facts(limits)
    chart = limits.chart
    unit = chart.unit
    facts = [
        ("Chart", cell(chart.identifier, chart_url(chart), sub=chart.title, identifier=True)),
        ("Basis", limits.get_basis_display()),
    ]
    if limits.basis == Limits.Basis.COMPUTED:
        facts += [
            ("Baseline", f"{day(limits.baseline_from)} to {day(limits.baseline_to)}"),
            ("Baseline results", str(len(limits.baseline))),
            ("Worked out", stamp(limits.computed_at)),
        ]
    facts += [
        ("Center line", value_text(limits.center, unit)),
        # Fact labels are set in capitals, which would turn σ into Σ.
        ("Standard deviation", value_text(limits.sigma, unit)),
        ("Lower limit", value_text(limits.lower, unit)),
        ("Upper limit", value_text(limits.upper, unit)),
        ("Rules", cell(rules_text(limits), wrap=True)),
        ("Basis of the limits", cell(limits.rationale, wrap=True)),
    ]
    return facts


def _limits_notice(limits):
    if limits.state == Limits.State.DRAFT:
        if change := services.baseline_change(limits):
            return {"tone": "warning", "label": "Baseline changed", "text": change}
        if limits.basis == Limits.Basis.COMPUTED and len(limits.baseline) < ADVISED_BASELINE:
            return {
                "tone": "info",
                "label": "Short baseline",
                "text": f"These limits come from {len(limits.baseline)} results. Limits from fewer "
                f"than {ADVISED_BASELINE} are uncertain; review them when more results are "
                "available.",
            }
    elif limits.superseded_at:
        judged = "results of checks recorded" if limits.chart.is_media else "results reviewed"
        return {
            "tone": "neutral",
            "label": "Superseded",
            "text": f"A later version applies to {judged} from {stamp(limits.superseded_at)}.",
        }
    return None


@login_required
def limits_detail(request, pk):
    _read(request)
    limits = _limits(pk)
    chart = limits.chart
    actions = []
    noun = limits.noun
    if limits.state == Limits.State.DRAFT and can(request.user, QUALITY):
        actions.append(action("Change draft", reverse("trending:limits_edit", args=[limits.pk])))
        if denial := services.approval_denial(request.user, limits):
            actions.insert(0, refused(denial))
        else:
            actions.append(
                action(
                    f"Approve {noun.lower()}",
                    reverse("trending:limits_approve", args=[limits.pk]),
                    True,
                )
            )
    facts = limits_facts(limits) + [
        ("Drafted by", person(limits.drafted_by)),
        ("Drafted", stamp(limits.drafted_at)),
    ]
    if limits.approved_at:
        facts.append(("Approved", stamp(limits.approved_at)))
    if limits.superseded_at:
        facts.append(("Superseded", stamp(limits.superseded_at)))
    sections = []
    if limits.basis == Limits.Basis.COMPUTED and chart.is_media:
        from laboratory.models import ReagentLot

        lots = dict(
            ReagentLot.objects.filter(
                identifier__in={row["lot"] for row in limits.baseline}
            ).values_list("identifier", "pk")
        )
        sections.append(
            section(
                "Baseline results",
                [("Lot", False), ("Read on", False), ("Result", True), ("Recorded", False)],
                [
                    [
                        cell(
                            row["lot"],
                            reagent_url(lots[row["lot"]]) if row["lot"] in lots else None,
                            identifier=True,
                        ),
                        day(date.fromisoformat(row["read_on"])),
                        cell(value_text(row["value"], chart.unit), numeric=True),
                        stamp(datetime.fromisoformat(row["recorded_at"])),
                    ]
                    for row in limits.baseline
                ],
                "No baseline result.",
                note="The results of the checks read in the period, in the order the media were "
                "read, leaving out results that failed their check's criterion.",
            )
        )
    elif limits.basis == Limits.Basis.COMPUTED:
        sections.append(
            section(
                "Baseline results",
                [("Test", False), ("Lot", False), ("Result", True), ("Review signed", False)],
                [
                    [
                        cell(
                            f"T-{row['test']}",
                            reverse("analytical:test_detail", args=[row["test"]]),
                            identifier=True,
                        ),
                        row["lot"],
                        cell(f"{row['value']} {chart.unit}", numeric=True),
                        stamp(datetime.fromisoformat(row["reviewed_at"])),
                    ]
                    for row in limits.baseline
                ],
                "No baseline result.",
                note="The reviewed results of the period in review order, leaving out results "
                "that failed their specification.",
            )
        )
    return record_page(
        request,
        identifier=limits.identifier,
        title=f"{noun} v{limits.version} · {chart.title}",
        crumbs=_crumbs((chart.identifier, chart_url(chart)), (f"{noun} v{limits.version}", None)),
        state=limits_state(limits),
        facts=facts,
        meta=[("Revision", limits.revision)],
        actions=actions,
        notice=_limits_notice(limits),
        sections=sections,
        related=[limits],
    )


STABILITY_RULES_INTRO = (
    "Each result is judged with the results reviewed before it. The prediction intervals are "
    "two-sided, for one new result: from the least-squares line of the study's results at "
    "earlier time points, or from the other studies at the same time point, each counted once "
    "by the mean of its results there. Their bounds, a change and a projection are rounded to "
    "two decimals beyond the test's reporting precision before the result is compared. Another "
    "quality person approves the draft with a signature, and results reviewed from then on are "
    "judged by it."
)


def _limits_page(request, form, chart, *, title, crumbs, cancel_url, submit_label):
    if chart.is_stability:
        intro = STABILITY_RULES_INTRO
        facts = [("Chart", chart.title), ("Unit", chart.unit)]
    elif chart.is_media:
        intro = (
            "Computed limits are worked out when you save, from the results of the checks read in "
            "the baseline period, leaving out results that failed their check's criterion; at "
            f"least {MEDIA_MIN_BASELINE} are needed and {ADVISED_BASELINE} "
            "or more are advised. Another quality person approves the draft with a signature, "
            "and the results of checks recorded from then on are judged by it."
        )
        facts = [("Chart", chart.title), *([("Unit", chart.unit)] if chart.unit else [])]
    else:
        intro = (
            "Computed limits are worked out when you save, from the results reviewed in the "
            "baseline period, leaving out results that failed their specification; at least 8 are "
            f"needed and {ADVISED_BASELINE} or more are advised. Another quality person approves "
            "the draft with a signature, and results reviewed from then on are judged by it."
        )
        facts = [("Chart", chart.title), ("Unit", chart.unit)]
    return form_page(
        request,
        form,
        title=title,
        crumbs=crumbs,
        cancel_url=cancel_url,
        submit_label=submit_label,
        intro=intro,
        facts=facts,
    )


def _version_form(chart, data=None, initial=None):
    if chart.is_stability:
        return StabilityRulesForm(data, initial=initial)
    return LimitsForm(data, initial=initial)


def _version_fields(chart):
    return services.STABILITY_FIELDS if chart.is_stability else services.LIMIT_FIELDS


@login_required
@require_http_methods(["GET", "POST"])
def limits_new(request, pk):
    require_role(request.user, QUALITY)
    chart = _chart(pk)
    detail = chart_url(chart)
    noun = "rules" if chart.is_stability else "limits"
    draft = chart.versions.filter(state=Limits.State.DRAFT).first()
    if draft:
        messages.error(request, f"{chart.identifier} has a draft version: change that draft.")
        return redirect(limits_url(draft))
    form = _version_form(chart, request.POST or None)
    if request.method == "POST" and form.is_valid():
        limits = run(
            form,
            lambda: services.draft_limits(
                actor=request.user, chart=chart, reason=form.cleaned_data["reason"], **form.values()
            ),
        )
        if limits:
            messages.success(request, f"{limits.noun} v{limits.version} drafted.")
            return redirect(limits_url(limits))
    return _limits_page(
        request,
        form,
        chart,
        title=f"Draft {noun} · {chart.identifier}",
        crumbs=_crumbs((chart.identifier, detail), (f"Draft {noun}", None)),
        cancel_url=detail,
        submit_label="Save draft",
    )


@login_required
@require_http_methods(["GET", "POST"])
def limits_edit(request, pk):
    require_role(request.user, QUALITY)
    limits = _limits(pk)
    detail = limits_url(limits)
    if limits.state != Limits.State.DRAFT:
        messages.error(request, f"{limits.identifier} is approved: draft a new version instead.")
        return redirect(detail)
    initial = {name: getattr(limits, name) for name in _version_fields(limits.chart)}
    initial["expected_revision"] = limits.revision
    form = _version_form(limits.chart, request.POST or None, initial=initial)
    form.fields["expected_revision"].required = True
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: services.change_limits(
                actor=request.user,
                limits=limits,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
                **form.values(),
            ),
        )
        if done:
            messages.success(request, f"Draft {limits.identifier} saved.")
            return redirect(detail)
    return _limits_page(
        request,
        form,
        limits.chart,
        title=f"Change draft · {limits.identifier}",
        crumbs=_crumbs(
            (limits.chart.identifier, chart_url(limits.chart)),
            (f"{limits.noun} v{limits.version}", detail),
            ("Change draft", None),
        ),
        cancel_url=detail,
        submit_label="Save draft",
    )


@login_required
@require_http_methods(["GET", "POST"])
def limits_approve(request, pk):
    require_role(request.user, QUALITY)
    limits = _limits(pk)
    detail = limits_url(limits)
    form = SigningForm(request.POST or None, initial={"expected_revision": limits.revision})
    noun = limits.noun.lower()
    what = "these rules and settings" if noun == "rules" else "these limits and rules"
    return sign_page(
        request,
        form,
        title=f"Approve {noun} · {limits.identifier}",
        identifier=limits.identifier,
        meaning="approved",
        meaning_text=f"You approve {what} for this chart. From the moment you sign, every result "
        + (
            "of a growth-promotion check recorded"
            if limits.chart.is_media
            else "whose review is signed"
        )
        + " is judged by them, and the version in force before stops applying.",
        button="Sign and approve",
        facts=limits_facts(limits),
        revision=limits.revision,
        cancel_url=detail,
        run=lambda d: services.approve_limits(
            actor=request.user,
            pin=d["pin"],
            limits=limits,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
        ),
        success=f"{limits.identifier} approved.",
        success_url=detail,
        denial=services.approval_denial(request.user, limits),
        crumbs=_crumbs(
            (limits.chart.identifier, chart_url(limits.chart)),
            (f"{limits.noun} v{limits.version}", detail),
            (f"Approve {noun}", None),
        ),
    )


# Evaluations ----------------------------------------------------------------------------------


def _alert_label(point, unit):
    if point.test is None:
        return f"{point.label} · {value_text(point.value, unit)} · {_broken_text(point)}"
    if getattr(point, "pull", None) is not None:
        where = f"{point.study.identifier} at {point.pull.timepoint.label}"
    else:
        where = f"lot {point.test.lot.number}"
    return (
        f"{point.test.label} · {where} · {point.text} {unit} · "
        f"{stamp(point.reviewed_at)} · {_broken_text(point)}"
    )


def _alert_choices(series):
    return [(p.key, _alert_label(p, series.chart.unit)) for p in series.open_alerts]


@login_required
def evaluation_list(request):
    _read(request)
    form, data = make_filter(
        request,
        EVALUATION_FILTER,
        extra={"outcome": ("Outcome", Evaluation.Outcome.choices)},
    )
    queryset = Evaluation.objects.select_related("chart__material", "opened_by").annotate(
        covered=Count("alerts")
    )
    if q := data.get("q"):
        queryset = queryset.filter(
            Q(chart__test_code__icontains=q)
            | Q(chart__material__code__icontains=q)
            | Q(chart__protocol_code__icontains=q)
            | Q(chart__medium__icontains=q)
            | Q(quality_reference__icontains=q)
        )
    if data.get("status"):
        queryset = queryset.filter(state=data["status"])
    if data.get("outcome"):
        queryset = queryset.filter(outcome=data["outcome"])
    page, sort, descending = paginate(
        request, queryset, {"opened": ["opened_at"], "chart": ["chart__test_code"]}, "-opened"
    )
    rows = [
        [
            cell(e.identifier, evaluation_url(e), identifier=True),
            cell(e.chart.identifier, chart_url(e.chart), sub=e.chart.title, identifier=True),
            cell(str(e.covered), numeric=True),
            stamp(e.opened_at),
            person(e.opened_by),
            e.quality_reference,
            evaluation_state(e),
        ]
        for e in page
    ]
    return list_page(
        request,
        title="Out-of-trend evaluations",
        intro="Each evaluation looks into out-of-trend alerts of one chart: what the laboratory "
        "check found, the cause, the lots and results affected and the actions, concluded with "
        "a signature by a quality person who recorded none of it.",
        noun="evaluations",
        columns=[
            ("Evaluation", None, False),
            ("Chart", "chart", False),
            ("Alerts", None, True, "low"),
            ("Opened", "opened", False),
            ("Opened by", None, False, "low"),
            ("Quality-system reference", None, False, "low"),
            ("State", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        empty_body="Quality opens an evaluation from a chart's open alerts.",
        extra={"tabs": trend_tabs(request)},
    )


@login_required
@require_http_methods(["GET", "POST"])
def evaluation_new(request, pk):
    require_role(request.user, QUALITY)
    chart = _chart(pk)
    detail = chart_url(chart)
    series = series_of(chart)
    choices = _alert_choices(series)
    if not choices:
        messages.error(request, f"{chart.identifier} has no open alert.")
        return redirect(detail)
    # Every open alert is offered and, up to the most an evaluation covers, ticked: the oldest.
    ticked = [pk for pk, _ in choices[: services.MAX_ALERTS]]
    form = AlertsForm(
        request.POST or None, choices=choices, media=chart.is_media, initial={"alerts": ticked}
    )
    if request.method == "POST" and form.is_valid():
        evaluation = run(
            form,
            lambda: services.open_evaluation(
                actor=request.user,
                chart=chart,
                tests=form.cleaned_data["alerts"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if evaluation:
            messages.success(request, f"{evaluation.identifier} opened.")
            return redirect(evaluation_url(evaluation))
    return form_page(
        request,
        form,
        title=f"Evaluate alerts · {chart.identifier}",
        crumbs=_crumbs((chart.identifier, detail), ("Evaluate alerts", None)),
        cancel_url=detail,
        submit_label="Open evaluation",
        intro="Choose the alerts to look into together, typically the results of one run or one "
        "shift. Further alerts of this chart can be added while the evaluation is open.",
        facts=[("Chart", chart.title)],
    )


def _evaluation(pk):
    return get_object_or_404(
        Evaluation.objects.select_related("chart__material", "opened_by", "impact_assessment"),
        pk=pk,
    )


def findings_facts(evaluation):
    assessment = evaluation.impact_assessment
    return [
        ("Laboratory check", cell(evaluation.laboratory_check, wrap=True)),
        ("Cause", cell(evaluation.cause, wrap=True)),
        ("Lots and results affected", cell(evaluation.effect, wrap=True)),
        ("Actions", cell(evaluation.actions, wrap=True)),
        ("Quality-system reference", evaluation.quality_reference),
        (
            "Impact assessment",
            cell(
                f"{assessment.label} · {assessment.get_state_display()}",
                reverse("impact:detail", args=[assessment.pk]),
            )
            if assessment
            else "",
        ),
    ]


def _study_alert_rows(evaluation):
    from stability.models import Study

    from .rules import describe_finding

    unit = evaluation.chart.unit
    alerts = list(evaluation.alerts.select_related("test", "limits").order_by("reviewed_at"))
    studies = {
        study.identifier: study
        for study in Study.objects.filter(
            identifier__in=[alert.details["study"] for alert in alerts]
        ).select_related("lot")
    }
    rows = []
    for alert in alerts:
        details = alert.details
        study = studies.get(details["study"])
        findings = details.get("findings", {})
        rows.append(
            [
                _test_cell(alert.test),
                _study_cell(study) if study else details["study"],
                cell(
                    details["timepoint"],
                    reverse("stability:pull_detail", args=[details["pull"]]),
                ),
                cell(value_text(alert.value, unit), numeric=True),
                stamp(alert.reviewed_at),
                cell(f"v{alert.limits.version}", limits_url(alert.limits), identifier=True),
                cell(
                    "; ".join(
                        describe_finding(rule, findings.get(rule, {}), unit) for rule in alert.rules
                    ),
                    wrap=True,
                ),
            ]
        )
    return rows


STUDY_ALERT_COLUMNS = [
    ("Test", False),
    ("Study", False),
    ("Time point", False),
    ("Result", True),
    ("Review signed", False, "low"),
    ("Rules", False, "low"),
    ("Rules broken", False),
]


MEDIA_ALERT_COLUMNS = [
    ("Lot", False),
    ("Read on", False),
    ("Result", True),
    ("Found", False, "medium"),
    ("Recorded", False, "low"),
    ("Limits", False, "low"),
    ("Rules broken", False),
]


def _media_alert_rows(evaluation):
    unit = evaluation.chart.unit
    rows = []
    for alert in evaluation.alerts.select_related("growth_check", "limits").order_by(
        "reviewed_at", "pk"
    ):
        limits, details = alert.limits, alert.details
        rows.append(
            [
                cell(details["lot"], reagent_url(alert.growth_check.lot_id), identifier=True),
                day(date.fromisoformat(details["read_on"])),
                cell(value_text(alert.value, unit), numeric=True),
                cell(details["found"], wrap=True),
                stamp(alert.reviewed_at),
                cell(f"v{limits.version}", limits_url(limits), identifier=True),
                cell(
                    "; ".join(
                        describe(r, run_length=limits.run_length, trend_length=limits.trend_length)
                        for r in alert.rules
                    ),
                    wrap=True,
                ),
            ]
        )
    return rows


def alert_columns(chart):
    if chart.is_stability:
        return STUDY_ALERT_COLUMNS
    if chart.is_media:
        return MEDIA_ALERT_COLUMNS
    return ALERT_COLUMNS


def alert_rows(evaluation):
    if evaluation.chart.is_stability:
        return _study_alert_rows(evaluation)
    if evaluation.chart.is_media:
        return _media_alert_rows(evaluation)
    unit = evaluation.chart.unit
    rows = []
    for alert in evaluation.alerts.select_related("test__lot", "limits").order_by("reviewed_at"):
        limits = alert.limits
        rows.append(
            [
                _test_cell(alert.test),
                _lot_cell(alert.test),
                cell(value_text(alert.value, unit), numeric=True),
                stamp(alert.reviewed_at),
                cell(f"v{limits.version}", limits_url(limits), identifier=True),
                cell(
                    "; ".join(
                        describe(r, run_length=limits.run_length, trend_length=limits.trend_length)
                        for r in alert.rules
                    ),
                    wrap=True,
                ),
            ]
        )
    return rows


ALERT_COLUMNS = [
    ("Test", False),
    ("Lot", False),
    ("Result", True),
    ("Review signed", False),
    ("Limits", False, "low"),
    ("Rules broken", False),
]


def _evaluation_actions(user, evaluation):
    if evaluation.state != Evaluation.State.OPEN or not can(user, QUALITY):
        return []
    actions = [
        action("Record findings", reverse("trending:evaluation_findings", args=[evaluation.pk])),
        action("Add alerts", reverse("trending:evaluation_alerts", args=[evaluation.pk])),
        action("Assess impact", reverse("impact:new"), more=True),
    ]
    if user.pk in services.conclusion_authors(evaluation):
        actions.insert(0, refused(services.INDEPENDENT_CONCLUSION))
    elif not services.conclusion_problems(evaluation):
        actions.append(
            action(
                "Conclude evaluation",
                reverse("trending:evaluation_conclude", args=[evaluation.pk]),
                True,
            )
        )
    return actions


def _evaluation_notice(evaluation):
    if evaluation.state != Evaluation.State.OPEN:
        return None
    problems = services.conclusion_problems(evaluation)
    return {
        "tone": "warning",
        "label": "Evaluation open",
        "text": " ".join(problems)
        if problems
        else "The findings are recorded. A quality person who recorded none of them, and none "
        "of the results' data, concludes the evaluation.",
    }


@login_required
def evaluation_detail(request, pk):
    _read(request)
    evaluation = _evaluation(pk)
    chart = evaluation.chart
    facts = []
    if evaluation.outcome:
        tone = "danger" if evaluation.outcome == Evaluation.Outcome.CONFIRMED else "success"
        facts.append(("Outcome", critical(evaluation.get_outcome_display(), tone)))
        facts.append(("Conclusion", cell(evaluation.conclusion, wrap=True)))
    facts += [
        ("Chart", cell(chart.identifier, chart_url(chart), sub=chart.title, identifier=True)),
        *findings_facts(evaluation),
        ("Opened by", person(evaluation.opened_by)),
        ("Opened", stamp(evaluation.opened_at)),
    ]
    if evaluation.concluded_at:
        facts.append(("Concluded", stamp(evaluation.concluded_at)))
    return record_page(
        request,
        identifier=evaluation.identifier,
        title=f"Out-of-trend evaluation · {chart.title}",
        crumbs=[
            (SECTION, reverse("trending:chart_list")),
            ("Evaluations", reverse("trending:evaluation_list")),
            (evaluation.identifier, None),
        ],
        state=evaluation_state(evaluation),
        facts=facts,
        meta=[("Revision", evaluation.revision)],
        actions=_evaluation_actions(request.user, evaluation),
        notice=_evaluation_notice(evaluation),
        sections=[
            section(
                "Alerts covered",
                alert_columns(chart),
                alert_rows(evaluation),
                "No alert.",
            )
        ],
        related=[evaluation],
    )


def _open_evaluation(request, pk):
    """(evaluation, detail url, redirect) for a page that changes an open evaluation."""
    require_role(request.user, QUALITY)
    evaluation = _evaluation(pk)
    detail = evaluation_url(evaluation)
    if evaluation.state != Evaluation.State.OPEN:
        messages.error(request, f"{evaluation.identifier} is concluded: it no longer changes.")
        return evaluation, detail, redirect(detail)
    return evaluation, detail, None


def _evaluation_crumbs(evaluation, detail, last):
    return [
        (SECTION, reverse("trending:chart_list")),
        ("Evaluations", reverse("trending:evaluation_list")),
        (evaluation.identifier, detail),
        (last, None),
    ]


@login_required
@require_http_methods(["GET", "POST"])
def evaluation_alerts(request, pk):
    evaluation, detail, refused_page = _open_evaluation(request, pk)
    if refused_page:
        return refused_page
    choices = _alert_choices(series_of(evaluation.chart))
    if not choices:
        messages.error(request, f"{evaluation.chart.identifier} has no further open alert.")
        return redirect(detail)
    form = AlertsForm(
        request.POST or None,
        choices=choices,
        media=evaluation.chart.is_media,
        initial={"expected_revision": evaluation.revision},
    )
    form.fields["expected_revision"].required = True
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: services.add_alerts(
                actor=request.user,
                evaluation=evaluation,
                tests=form.cleaned_data["alerts"],
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(request, f"Alerts added to {evaluation.identifier}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Add alerts · {evaluation.identifier}",
        crumbs=_evaluation_crumbs(evaluation, detail, "Add alerts"),
        cancel_url=detail,
        submit_label="Add alerts",
        intro="Open alerts of the same chart, raised since the evaluation was opened or left out "
        "of it.",
        facts=[("Evaluation", str(evaluation))],
    )


@login_required
@require_http_methods(["GET", "POST"])
def evaluation_findings(request, pk):
    evaluation, detail, refused_page = _open_evaluation(request, pk)
    if refused_page:
        return refused_page
    initial = {name: getattr(evaluation, name) for name in services.FINDING_FIELDS}
    initial["expected_revision"] = evaluation.revision
    form = FindingsForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: services.record_findings(
                actor=request.user,
                evaluation=evaluation,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
                **form.values(),
            ),
        )
        if done:
            messages.success(request, f"Findings of {evaluation.identifier} recorded.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Record findings · {evaluation.identifier}",
        crumbs=_evaluation_crumbs(evaluation, detail, "Record findings"),
        cancel_url=detail,
        submit_label="Save findings",
        intro="Record what the evaluation found and did as it progresses. Whoever records "
        "findings cannot conclude the evaluation.",
        facts=[("Evaluation", str(evaluation)), ("Chart", evaluation.chart.title)],
    )


@login_required
@require_http_methods(["GET", "POST"])
def evaluation_conclude(request, pk):
    require_role(request.user, QUALITY)
    evaluation = _evaluation(pk)
    detail = evaluation_url(evaluation)
    form = ConcludeForm(request.POST or None, initial={"expected_revision": evaluation.revision})
    alerts = alert_rows(evaluation)
    return sign_page(
        request,
        form,
        title=f"Conclude evaluation · {evaluation.identifier}",
        identifier=evaluation.identifier,
        meaning="concluded",
        meaning_text="You conclude this out-of-trend evaluation with the outcome you choose. "
        "Your signature freezes the alerts it covers, the findings and your conclusion.",
        button="Sign and conclude",
        facts=[
            ("Chart", cell(evaluation.chart.identifier, sub=evaluation.chart.title)),
            ("Alerts covered", str(len(alerts))),
            *findings_facts(evaluation),
        ],
        revision=evaluation.revision,
        cancel_url=detail,
        run=lambda d: services.conclude_evaluation(
            actor=request.user,
            pin=d["pin"],
            evaluation=evaluation,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
            outcome=d["outcome"],
            conclusion=d["conclusion"],
        ),
        success=f"{evaluation.identifier} concluded.",
        success_url=detail,
        denial=services.conclusion_denial(request.user, evaluation),
        crumbs=_evaluation_crumbs(evaluation, detail, "Conclude evaluation"),
    )


# --- Product review -------------------------------------------------------------------------

REVIEW_TITLE = "Product review"


def _review_query(request, today):
    """The page's query with the default period filled in when it names none, so the From and
    To fields show the dates the review covers."""
    data = request.GET.copy()
    if not data.get("start") and not data.get("end"):
        start, end = review.default_period(today)
        data["start"], data["end"] = start.isoformat(), end.isoformat()
    return data


def _review_params(material, start, end):
    return {"material": material.pk, "start": start.isoformat(), "end": end.isoformat()}


def _export_url(material, start, end):
    return (
        reverse("trending:product_review_export")
        + "?"
        + urlencode(_review_params(material, start, end))
    )


def _review_form(request, today):
    form = ReviewForm(_review_query(request, today))
    valid = form.is_valid()
    start, end = form.period(today)
    material = form.cleaned_data.get("material") if valid else None
    return form, valid, material, start, end


@login_required
@require_http_methods(["GET"])
def product_review(request):
    """What the record holds for the periodic review of one material over a period."""
    review.require_reader(request.user)
    today = timezone.localdate()
    form, valid, material, start, end = _review_form(request, today)
    data = review.summarize(request.user, material, start, end) if material else None
    default_start, default_end = review.default_period(today)
    return render(
        request,
        "trending/product_review.html",
        {
            "page_title": REVIEW_TITLE,
            "tabs": trend_tabs(request),
            "filters": form,
            "inline_fields": [form["material"], form["start"], form["end"]],
            "active": bool(material) or (start, end) != (default_start, default_end),
            "invalid": None if valid else form.errors,
            "material": material,
            "start": start,
            "end": end,
            "review": data,
            "additional_testing": grids.paginate(request, data.table("additional_testing").rows)
            if data
            else None,
            "not_held": review.NOT_HELD,
            "export_url": _export_url(material, start, end) if data and not data.empty else "",
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def product_review_export(request):
    """Offer, then download, the data of the review as one package."""
    review.require_reader(request.user)
    today = timezone.localdate()
    form, valid, material, start, end = _review_form(request, today)
    back = (
        reverse("trending:product_review")
        + "?"
        + urlencode({k: v for k, v in request.GET.items() if k in ("material", "start", "end")})
    )
    if not valid or material is None:
        messages.error(
            request,
            "Choose a material and a period of at most "
            f"{review.MAX_PERIOD_DAYS:,} days before exporting.",
        )
        return redirect(back)
    export = ReviewExportForm(request.POST or None)
    if request.method == "POST" and export.is_valid():
        try:
            package = review.export_review(
                actor=request.user,
                material_pk=material.pk,
                start=start,
                end=end,
                purpose=export.cleaned_data["purpose"],
            )
        except review.ExportError as exc:
            export.add_error(None, f"The data could not be exported: {exc}")
        else:
            response = FileResponse(
                package.file,
                as_attachment=True,
                filename=package.filename,
                content_type="application/zip",
            )
            response["Content-Length"] = str(package.size)
            response["Cache-Control"] = "no-store, private"
            response["X-Content-Type-Options"] = "nosniff"
            return response
    return render(
        request,
        "trending/product_review_export.html",
        {
            "page_title": "Export review data",
            "material": material,
            "start": start,
            "end": end,
            "form": export,
            "review": review.summarize(request.user, material, start, end),
            "back_url": back,
        },
        status=422 if export.errors else 200,
    )
