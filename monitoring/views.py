"""Pages of monitoring points, their limits, samples and readings, excursions, trend alerts and
their investigations (HTTP only; the rules are in ``monitoring.services`` and
``monitoring.trends``)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import (
    BigIntegerField,
    CharField,
    Count,
    Exists,
    F,
    Max,
    OuterRef,
    Q,
    Subquery,
)
from django.db.models.functions import Cast
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from catalog.units import plain
from catalog.views import form_page
from catalog.web import can, run
from core.models import AuditEvent
from core.people import person
from core.services import require_role
from laboratory.forms import SigningForm
from laboratory.ui import (
    action,
    cell,
    critical,
    list_page,
    make_filter,
    paginate,
    record_page,
    refused,
    section,
    sign_page,
    status,
)
from laboratory.ui import when as stamp

from . import services, trends
from .forms import (
    ConcludeForm,
    CorrectionForm,
    ExcursionsForm,
    FindingsForm,
    LimitsForm,
    LineForm,
    PointForm,
    ReadingsForm,
    ReasonForm,
    SampleForm,
    TrendRulesForm,
    limit_text,
    line_title,
)
from .models import (
    Covered,
    CoveredTrend,
    Investigation,
    Level,
    LimitLine,
    Limits,
    Occupancy,
    Point,
    Reading,
    Sample,
)
from .schedules import any_of

SECTION = "Monitoring"
QUALITY, ANALYST, REVIEWER = services.QUALITY, services.ANALYST, services.REVIEWER
SHOWN = 25  # the latest samples listed on a point's page
WHAT_IT_IS = (
    "A monitoring point is where a room, surface, person, water or other utility is sampled. "
    "Its alert levels and action limits are versions that quality approves; each sample is "
    "judged by the version in force when it was taken."
)
POINT_FILTER = [
    ("in_use", "In use"),
    ("excursions", "Excursions not investigated"),
    ("trends", "Trend alerts not investigated"),
    ("no_limits", "No approved limits"),
    ("draft", "Version drafted"),
    ("mine", "Awaiting my approval"),
    ("retired", "Retired"),
]
MY_REVIEW = ("mine", "Awaiting my review")


def with_my_review(choices, after):
    """``choices`` with the signed-in reviewer's own queue (``MY_REVIEW``) right after the
    ``after`` choice, the list's existing awaiting choice."""
    found = []
    for value, label in choices:
        found.append((value, label))
        if value == after:
            found.append(MY_REVIEW)
    return found


SAMPLE_FILTER = with_my_review(Sample.State.choices, Sample.State.AWAITING_REVIEW)
EXCURSION_FILTER = [
    ("open", "Not investigated"),
    ("investigating", "Under investigation"),
    ("investigated", "Investigated"),
]
INVESTIGATION_FILTER = [("open", "Open"), ("concluded", "Concluded")]
LEVELS = [(Level.ACTION, "Beyond the action limit"), (Level.ALERT, "Beyond the alert level")]


ENTRY_NOTE = "What you record is kept in the audit trail under your name."


def access(user):
    """The rule of every staff monitoring page that only reads (points, limits, schedules,
    routes, samples, isolates, excursions, trend alerts and investigations), which the
    assistant look-ups of monitoring records apply too."""
    require_role(user, *services.READ_ROLES)


def _read(request):
    access(request.user)


def _crumbs(*trail):
    return [(SECTION, reverse("monitoring:point_list")), *trail]


def point_url(point):
    return reverse("monitoring:point_detail", args=[point.pk])


def limits_url(limits):
    return reverse("monitoring:limits_detail", args=[limits.pk])


def sample_url(sample):
    return reverse("monitoring:sample_detail", args=[sample.pk])


def investigation_url(investigation):
    return reverse("monitoring:investigation_detail", args=[investigation.pk])


def _count(number, noun):
    return f"{number} {noun}{'' if number == 1 else 's'}"


def reading_text(reading):
    return f"{reading.qualifier}{plain(reading.value)} {reading.line.unit}".strip()


def level_state(level):
    if level == Level.ACTION:
        return status("Beyond the action limit", "danger")
    if level == Level.ALERT:
        return status("Beyond the alert level", "warning")
    return status("Within the limits", "success")


def limits_state(limits):
    if limits.state == Limits.State.DRAFT:
        return status("Draft", "progress")
    if limits.superseded_at:
        return status("Superseded", "neutral")
    return status("In force", "success")


def sample_state(sample):
    tone = {
        Sample.State.AWAITING_READINGS: "progress",
        Sample.State.AWAITING_REVIEW: "warning",
        Sample.State.REVIEWED: "success",
    }[sample.state]
    return status(sample.get_state_display(), tone)


def investigation_state(investigation):
    if investigation.state == Investigation.State.OPEN:
        return status("Open", "warning")
    tone = "danger" if investigation.outcome == Investigation.Outcome.CONFIRMED else "success"
    return status(investigation.get_outcome_display(), tone)


def excursion_state(reading):
    covered = _covered(reading)
    if covered is None:
        return status("Not investigated", "danger" if reading.level == Level.ACTION else "warning")
    investigation = covered.investigation
    word = (
        "Under investigation" if investigation.state == Investigation.State.OPEN else "Investigated"
    )
    return cell(f"{word} in {investigation.identifier}", investigation_url(investigation))


def _covered(reading):
    try:
        return reading.covered
    except Covered.DoesNotExist:
        return None


def point_state(point, open_count=0, current=None, trend_count=0):
    if point.retired_at:
        return status("Retired", "neutral")
    if open_count:
        return status(_count(open_count, "excursion") + " not investigated", "danger")
    if trend_count:
        return status(_count(trend_count, "trend alert") + " not investigated", "warning")
    if current is None:
        return status("No approved limits", "neutral")
    return status("In use", "success")


def _open_counts():
    return dict(
        services.open_excursions()
        .values("sample__point")
        .annotate(n=Count("pk"))
        .values_list("sample__point", "n")
    )


def _open_trend_counts():
    counts = {}
    for alert in trends.open_alerts().values():
        counts[alert.point] = counts.get(alert.point, 0) + 1
    return counts


def trend_state(alert):
    covered = alert.covered
    if covered is None:
        return status("Not investigated", "warning")
    investigation = covered.investigation
    word = (
        "Under investigation" if investigation.state == Investigation.State.OPEN else "Investigated"
    )
    return cell(f"{word} in {investigation.identifier}", investigation_url(investigation))


def _alert_readings(ids):
    """The readings ``ids``, as one array parameter however many alerts there are."""
    ids = list(ids)
    readings = Reading.objects.filter(any_of("pk", ids, BigIntegerField()))
    return (readings if ids else Reading.objects.none()).select_related(
        "sample__point", "sample__limits", "line"
    )


TREND_COLUMNS = [
    ("Sample", False),
    ("Point", False),
    ("Parameter", False),
    ("Reading", True),
    ("Taken", False),
    ("Rules broken", False),
    ("Samples counted", False, "low"),
    ("Investigation", False),
]


def trend_row(reading, alert, with_point=True):
    sample = reading.sample
    row = [
        cell(sample.identifier, sample_url(sample), identifier=True),
        cell(sample.point.code, point_url(sample.point), sub=sample.point.area, identifier=True),
        line_title(reading.line),
        cell(
            reading_text(reading),
            numeric=True,
            sub=Level(reading.level).label if reading.level else "",
        ),
        stamp(sample.taken_at),
        cell(alert.text, wrap=True),
        cell(", ".join(f"MS-{pk}" for pk in alert.samples), wrap=True),
        trend_state(alert),
    ]
    if not with_point:
        del row[1]
    return row


def trend_rows(found, with_point=True, state=True):
    """Rows of the trend alerts ``found`` ({reading id: Alert}), oldest first."""
    readings = _alert_readings(found).order_by("sample__taken_at", "pk")
    rows = [trend_row(reading, found[reading.pk], with_point) for reading in readings]
    return rows if state else [row[:-1] for row in rows]


def _columns_without(columns, *labels):
    return [column for column in columns if column[0] not in labels]


# Points ---------------------------------------------------------------------------------------


def points_to_approve(user, queryset=None):
    """The points of ``queryset`` (all points by default) with a draft version of their limits
    that ``user`` may approve, annotated with ``waiting_since`` (a datetime: when that draft was
    drafted, ``Limits.drafted_at``).

    The person rule of ``services.approve_limits`` (permission ``quality``) and
    ``services.approval_denial``: the version is a draft and ``user`` is none of
    ``services.drafters``, whoever drafted it (``drafted_by``) or drafted, changed, added or
    removed a line of it or set its trend rules (the actors of ``services.DRAFT_ACTIONS``).
    Refusals that apply to everyone (a retired point, version problems) are not applied: the
    draft still waits. None for an inactive account or one without the quality role."""
    queryset = Point.objects.all() if queryset is None else queryset
    if not can(user, QUALITY):
        return queryset.none()
    edited = AuditEvent.objects.filter(
        object_type=Limits._meta.label_lower,
        object_id=Cast(OuterRef("pk"), CharField()),
        action__in=services.DRAFT_ACTIONS,
        actor=user.pk,
    )
    drafts = (
        Limits.objects.filter(point=OuterRef("pk"), state=Limits.State.DRAFT)
        .exclude(drafted_by=user.pk)
        .exclude(Exists(edited))
    )
    return queryset.filter(Exists(drafts)).annotate(
        waiting_since=Subquery(drafts.order_by("drafted_at").values("drafted_at")[:1])
    )


@login_required
def point_list(request):
    _read(request)
    form, data = make_filter(request, POINT_FILTER, extra={"kind": ("Kind", Point.Kind.choices)})
    queryset = Point.objects.annotate(last_taken=Max("samples__taken_at"))
    if q := data.get("q"):
        queryset = queryset.filter(
            Q(code__icontains=q) | Q(name__icontains=q) | Q(area__icontains=q)
        )
    if data.get("kind"):
        queryset = queryset.filter(kind=data["kind"])
    trend_counts = _open_trend_counts()
    match data.get("status"):
        case "in_use":
            queryset = queryset.filter(retired_at__isnull=True)
        case "excursions":
            queryset = queryset.filter(pk__in=list(_open_counts()))
        case "trends":
            queryset = queryset.filter(pk__in=list(trend_counts))
        case "no_limits":
            queryset = queryset.exclude(versions__state=Limits.State.APPROVED)
        case "draft":
            queryset = queryset.filter(versions__state=Limits.State.DRAFT)
        case "mine":
            queryset = points_to_approve(request.user, queryset)
        case "retired":
            queryset = queryset.filter(retired_at__isnull=False)
    page, sort, descending = paginate(
        request,
        queryset.distinct(),
        {"point": ["code"], "area": ["area", "code"], "taken": ["last_taken"]},
        "point",
    )
    counts = _open_counts()
    rows = []
    for point in page:
        current = services.current_limits(point)
        rows.append(
            [
                cell(point.code, point_url(point), sub=point.name, identifier=True),
                point.area,
                point.get_kind_display(),
                current.classification if current else "",
                cell(f"v{current.version}", limits_url(current), identifier=True)
                if current
                else "",
                stamp(point.last_taken),
                point_state(point, counts.get(point.pk, 0), current, trend_counts.get(point.pk, 0)),
            ]
        )
    return list_page(
        request,
        title="Monitoring points",
        intro=WHAT_IT_IS + " A reading beyond an alert level or an action limit is an excursion, "
        "and one that breaks a trend rule of its version raises a trend alert, for quality to "
        "investigate.",
        noun="monitoring points",
        columns=[
            ("Point", "point", False),
            ("Area", "area", False),
            ("Kind", None, False, "low"),
            ("Classification", None, False, "low"),
            ("Limits", None, False),
            ("Last sample", "taken", False, "low"),
            ("State", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "monitoring point", "href": reverse("monitoring:point_new")}
        if can(request.user, QUALITY)
        else None,
        empty_body="Quality creates a point for each place the laboratory's monitoring plan "
        "samples: a room's air or surfaces, gloves and gowns, a water outlet or a gas use point.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def point_new(request):
    require_role(request.user, QUALITY)
    form = PointForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        point = run(
            form,
            lambda: services.create_point(
                actor=request.user, reason=form.cleaned_data["reason"], **form.values()
            ),
        )
        if point:
            messages.success(request, f"Point {point.code} created. Draft its limits next.")
            return redirect(point_url(point))
    return form_page(
        request,
        form,
        title="New monitoring point",
        crumbs=_crumbs(("New monitoring point", None)),
        cancel_url=reverse("monitoring:point_list"),
        submit_label="Create point",
        intro="A point's code, kind and place are fixed once created. Its classification and "
        "its alert levels and action limits are stated in versions of its limits.",
    )


def _point(pk):
    return get_object_or_404(Point.objects.select_related("created_by", "retired_by"), pk=pk)


def line_rows(limits, removable=False):
    rows = []
    for line in limits.lines.order_by("code", "occupancy"):
        row = [
            cell(line.name, sub=line.code),
            line.get_occupancy_display(),
            line.unit,
            line.get_result_type_display(),
            line.get_direction_display(),
            cell(plain(line.alert) if line.alert is not None else "", numeric=True),
            cell(plain(line.action), numeric=True),
        ]
        if removable:
            row.append(
                cell(
                    "Remove",
                    reverse("monitoring:line_remove", args=[limits.pk, line.pk]),
                )
            )
        rows.append(row)
    return rows


LINE_COLUMNS = [
    ("Parameter", False),
    ("Applies to samples", False, "low"),
    ("Unit", False),
    ("Result type", False, "low"),
    ("Limits are", False, "low"),
    ("Alert level", True),
    ("Action limit", True),
]


def _point_actions(user, point, current, draft, open_count, trend_count=0):
    actions = []
    if point.retired_at:
        return actions
    if can(user, ANALYST) and current is not None:
        actions.append(
            action(
                "Log sample",
                reverse("monitoring:sample_new") + f"?point={point.pk}",
                primary=not can(user, QUALITY) or not open_count,
            )
        )
    if can(user, QUALITY):
        if open_count or trend_count:
            actions.append(
                action(
                    "Investigate excursions" if open_count else "Investigate trend alerts",
                    reverse("monitoring:investigation_new") + f"?point={point.pk}",
                    True,
                )
            )
        if draft:
            actions.append(action("Open draft", limits_url(draft)))
        else:
            actions.append(
                action(
                    "Draft limits",
                    reverse("monitoring:limits_new", args=[point.pk]),
                    primary=current is None,
                )
            )
        if current is not None:
            actions.append(
                action(
                    "New schedule",
                    reverse("monitoring:schedule_new", args=[point.pk]),
                    more=True,
                )
            )
        actions.append(
            action("Retire point", reverse("monitoring:point_retire", args=[point.pk]), more=True)
        )
    # One primary action: the first one marked.
    seen = False
    for item in actions:
        if item["primary"]:
            item["primary"] = not seen
            seen = True
    return actions


def _point_notice(point, current, open_count, missed=0, trend_count=0):
    if point.retired_at:
        return {
            "tone": "neutral",
            "label": "Retired",
            "text": f"Retired {stamp(point.retired_at)}: {point.retire_reason}. No new sample is "
            "logged here.",
        }
    if open_count:
        return {
            "tone": "danger",
            "label": "Excursions not investigated",
            "text": f"{_count(open_count, 'reading')} beyond a level or limit with no "
            "investigation yet"
            + (
                f", and {_count(trend_count, 'trend alert')} not investigated."
                if trend_count
                else "."
            ),
        }
    if trend_count:
        return {
            "tone": "warning",
            "label": "Trend alerts not investigated",
            "text": f"{_count(trend_count, 'reading')} broke a trend rule of its limits version "
            "with no investigation yet.",
        }
    if missed:
        return {
            "tone": "danger",
            "label": "Missed samples",
            "text": f"{_count(missed, 'scheduled sample')} missed with no reason recorded yet: "
            "see its schedules.",
        }
    if current is None:
        return {
            "tone": "info",
            "label": "No approved limits",
            "text": "Samples are logged once a version of its limits is approved.",
        }
    return None


@login_required
def point_detail(request, pk):
    _read(request)
    point = _point(pk)
    current = services.current_limits(point)
    draft = point.versions.filter(state=Limits.State.DRAFT).first()
    open_list = list(
        services.open_excursions().filter(sample__point=point).order_by("-sample__taken_at")
    )
    open_trends = trends.open_alerts([point.pk])
    facts = [
        ("Name", point.name),
        ("Area", point.area),
        ("Kind", point.get_kind_display()),
        ("Classification", current.classification if current else ""),
        (
            "Limits in force",
            cell(f"v{current.version}", limits_url(current), identifier=True) if current else "",
        ),
        (
            "Trend rules",
            cell("; ".join(trends.describe(current)) or "None", wrap=True) if current else "",
        ),
        ("Description", cell(point.description, wrap=True)),
        ("Created by", person(point.created_by)),
        ("Created", stamp(point.created_at)),
    ]
    sections = []
    if current:
        sections.append(
            section(
                f"Limits in force · v{current.version}",
                LINE_COLUMNS,
                line_rows(current),
                "No parameter.",
            )
        )
    if open_list:
        sections.append(
            section(
                "Excursions not investigated",
                EXCURSION_COLUMNS[:1] + EXCURSION_COLUMNS[2:-1],
                [excursion_row(r, with_point=False)[:-1] for r in open_list],
                "None.",
            )
        )
    if open_trends:
        sections.append(
            section(
                "Trend alerts not investigated",
                _columns_without(TREND_COLUMNS, "Point", "Investigation"),
                trend_rows(open_trends, with_point=False, state=False),
                "None.",
            )
        )
    from .plan_views import point_schedules_section

    schedules, standings = point_schedules_section(request.user, point, timezone.localdate())
    missed = sum(len(found.unexplained) for found in standings.values())
    if standings:
        sections.append(schedules)
    samples = list(point.samples.select_related("taken_by")[:SHOWN])
    sections.append(
        section(
            "Latest samples",
            [("Sample", False), ("Taken", False), ("Taken by", False, "low"), ("State", False)],
            [
                [
                    cell(s.identifier, sample_url(s), identifier=True),
                    stamp(s.taken_at),
                    person(s.taken_by),
                    sample_state(s),
                ]
                for s in samples
            ],
            "No sample yet.",
            note=f"The latest {SHOWN}; the Samples list shows them all."
            if len(samples) == SHOWN
            else "",
        )
    )
    versions = list(point.versions.select_related("drafted_by"))
    sections.append(
        section(
            "Versions",
            [
                ("Version", False),
                ("Classification", False),
                ("Approved", False),
                ("Superseded", False, "low"),
                ("State", False),
            ],
            [
                [
                    cell(f"v{v.version}", limits_url(v), identifier=True),
                    v.classification,
                    stamp(v.approved_at),
                    stamp(v.superseded_at),
                    limits_state(v),
                ]
                for v in versions
            ],
            "No version yet.",
        )
    )
    return record_page(
        request,
        identifier=point.code,
        title=f"Monitoring point {point.code}",
        crumbs=_crumbs((point.code, None)),
        state=point_state(point, len(open_list), current, len(open_trends)),
        facts=facts,
        meta=[("Revision", point.revision)],
        actions=_point_actions(
            request.user, point, current, draft, len(open_list), len(open_trends)
        ),
        notice=_point_notice(point, current, len(open_list), missed, len(open_trends)),
        sections=sections,
        related=[point],
    )


@login_required
@require_http_methods(["GET", "POST"])
def point_retire(request, pk):
    require_role(request.user, QUALITY)
    point = _point(pk)
    detail = point_url(point)
    if point.retired_at:
        messages.error(request, f"{point.code} is already retired.")
        return redirect(detail)
    form = ReasonForm(request.POST or None, initial={"expected_revision": point.revision})
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: services.retire_point(
                actor=request.user,
                point=point,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(request, f"{point.code} retired.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Retire point · {point.code}",
        crumbs=_crumbs((point.code, detail), ("Retire point", None)),
        cancel_url=detail,
        submit_label="Retire point",
        submit_tone="danger",
        intro="No new sample is logged at a retired point. Its samples keep their readings and "
        "reviews, and their excursions are still investigated. Retirement cannot be undone: "
        "create a new point to sample here again.",
        facts=[("Point", str(point)), ("Area", point.area)],
    )


# Limits ---------------------------------------------------------------------------------------


def _limits(pk):
    return get_object_or_404(Limits.objects.select_related("point", "drafted_by"), pk=pk)


def limits_facts(limits):
    point = limits.point
    return [
        ("Point", cell(point.code, point_url(point), sub=point.name, identifier=True)),
        ("Classification", limits.classification),
        ("Basis of the limits", cell(limits.rationale, wrap=True)),
    ]


def _limits_notice(limits):
    if limits.state == Limits.State.DRAFT:
        problems = services.version_problems(limits)
        if problems:
            return {"tone": "info", "label": "Draft", "text": " ".join(problems)}
        return None
    if limits.superseded_at:
        return {
            "tone": "neutral",
            "label": "Superseded",
            "text": f"A later version judges samples taken from {stamp(limits.superseded_at)}.",
        }
    return None


@login_required
def limits_detail(request, pk):
    _read(request)
    limits = _limits(pk)
    point = limits.point
    draft = limits.state == Limits.State.DRAFT
    actions = []
    if draft and can(request.user, QUALITY):
        actions += [
            action("Add parameter", reverse("monitoring:line_new", args=[limits.pk])),
            action("Set trend rules", reverse("monitoring:limits_trend", args=[limits.pk])),
            action("Change draft", reverse("monitoring:limits_edit", args=[limits.pk])),
        ]
        if denial := services.approval_denial(request.user, limits):
            actions.insert(0, refused(denial))
        else:
            actions.append(
                action(
                    "Approve limits", reverse("monitoring:limits_approve", args=[limits.pk]), True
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
    removable = draft and can(request.user, QUALITY)
    columns = LINE_COLUMNS + ([("Remove", False)] if removable else [])
    return record_page(
        request,
        identifier=limits.identifier,
        title=f"Limits v{limits.version} · {point.code}",
        crumbs=_crumbs((point.code, point_url(point)), (f"Limits v{limits.version}", None)),
        state=limits_state(limits),
        facts=facts,
        meta=[("Revision", limits.revision)],
        actions=actions,
        notice=_limits_notice(limits),
        sections=[
            section(
                "Parameters",
                columns,
                line_rows(limits, removable),
                "No parameter yet: add each parameter measured at this point.",
                note="A reading beyond the alert level or the action limit is an excursion. A "
                "value on a level or limit is within it.",
            ),
            section(
                "Trend rules",
                [("Rule", False)],
                [[rule] for rule in trends.describe(limits)],
                "No trend rule: each reading is judged only against its alert level and action "
                "limit.",
                note=TREND_NOTE,
            ),
        ],
        related=[limits],
    )


TREND_NOTE = (
    "Each rule is judged for each parameter separately, and for samples at rest and in "
    "operation separately, in the order the samples were taken. A reading that completes a "
    "rule's pattern raises a trend alert for quality to investigate."
)


@login_required
@require_http_methods(["GET", "POST"])
def limits_trend(request, pk):
    require_role(request.user, QUALITY)
    limits = _limits(pk)
    detail = limits_url(limits)
    if refused_page := _draft_or_redirect(request, limits):
        return refused_page
    initial = {name: getattr(limits, name) for name in services.TREND_FIELDS}
    initial["expected_revision"] = limits.revision
    form = TrendRulesForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: services.set_trend_rules(
                actor=request.user,
                limits=limits,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
                **form.values(),
            ),
        )
        if done:
            messages.success(request, f"Trend rules of {limits.identifier} saved.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Set trend rules · {limits.identifier}",
        crumbs=_crumbs(
            (limits.point.code, point_url(limits.point)),
            (f"Limits v{limits.version}", detail),
            ("Set trend rules", None),
        ),
        cancel_url=detail,
        submit_label="Save trend rules",
        intro="Choose the patterns that call for a look at the trend, as the laboratory's "
        "monitoring procedure defines them, and fill in the numbers of each rule chosen. "
        + TREND_NOTE
        + " The rules apply to samples taken once another quality person approves the version.",
        facts=[("Point", str(limits.point)), ("Kind", limits.point.get_kind_display())],
    )


@login_required
@require_http_methods(["GET", "POST"])
def limits_new(request, pk):
    require_role(request.user, QUALITY)
    point = _point(pk)
    detail = point_url(point)
    draft = point.versions.filter(state=Limits.State.DRAFT).first()
    if draft:
        messages.error(request, f"{point.code} has a draft version: change that draft.")
        return redirect(limits_url(draft))
    current = services.current_limits(point)
    initial = (
        {"classification": current.classification, "rationale": current.rationale}
        if current
        else {}
    )
    form = LimitsForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        limits = run(
            form,
            lambda: services.draft_limits(
                actor=request.user, point=point, reason=form.cleaned_data["reason"], **form.values()
            ),
        )
        if limits:
            messages.success(request, f"Limits v{limits.version} drafted.")
            return redirect(limits_url(limits))
    return form_page(
        request,
        form,
        title=f"Draft limits · {point.code}",
        crumbs=_crumbs((point.code, detail), ("Draft limits", None)),
        cancel_url=detail,
        submit_label="Save draft",
        intro="The draft starts with the parameters of the version in force, if any; add or "
        "remove parameters on the draft's page. Another quality person approves it with a "
        "signature, and samples taken from then on are judged by it.",
        facts=[("Point", str(point)), ("Kind", point.get_kind_display())],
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
    initial = {name: getattr(limits, name) for name in services.LIMIT_FIELDS}
    initial["expected_revision"] = limits.revision
    form = LimitsForm(request.POST or None, initial=initial)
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
    return form_page(
        request,
        form,
        title=f"Change draft · {limits.identifier}",
        crumbs=_crumbs(
            (limits.point.code, point_url(limits.point)),
            (f"Limits v{limits.version}", detail),
            ("Change draft", None),
        ),
        cancel_url=detail,
        submit_label="Save draft",
        facts=[("Point", str(limits.point))],
    )


def _draft_or_redirect(request, limits):
    if limits.state != Limits.State.DRAFT:
        messages.error(request, f"{limits.identifier} is approved: draft a new version instead.")
        return redirect(limits_url(limits))
    return None


@login_required
@require_http_methods(["GET", "POST"])
def line_new(request, pk):
    require_role(request.user, QUALITY)
    limits = _limits(pk)
    detail = limits_url(limits)
    if refused_page := _draft_or_redirect(request, limits):
        return refused_page
    form = LineForm(request.POST or None, initial={"expected_revision": limits.revision})
    if request.method == "POST" and form.is_valid():
        line = run(
            form,
            lambda: services.add_line(
                actor=request.user,
                limits=limits,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
                **form.values(),
            ),
        )
        if line:
            messages.success(request, f"{line.name} added to {limits.identifier}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Add parameter · {limits.identifier}",
        crumbs=_crumbs(
            (limits.point.code, point_url(limits.point)),
            (f"Limits v{limits.version}", detail),
            ("Add parameter", None),
        ),
        cancel_url=detail,
        submit_label="Add parameter",
        intro="The alert level is an early warning and the action limit calls for an "
        "investigation; for limits that are not more than a value, the alert level is below the "
        "action limit. Where a parameter's limits differ at rest and in operation, add it once "
        "for each.",
        facts=[("Point", str(limits.point)), ("Kind", limits.point.get_kind_display())],
    )


@login_required
@require_http_methods(["GET", "POST"])
def line_remove(request, pk, line_pk):
    require_role(request.user, QUALITY)
    limits = _limits(pk)
    detail = limits_url(limits)
    line = get_object_or_404(LimitLine, pk=line_pk, limits=limits)
    if refused_page := _draft_or_redirect(request, limits):
        return refused_page
    form = ReasonForm(request.POST or None, initial={"expected_revision": limits.revision})
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: services.remove_line(
                actor=request.user,
                line=line,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(request, f"{line.name} removed from {limits.identifier}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Remove parameter · {limits.identifier}",
        crumbs=_crumbs(
            (limits.point.code, point_url(limits.point)),
            (f"Limits v{limits.version}", detail),
            ("Remove parameter", None),
        ),
        cancel_url=detail,
        submit_label="Remove parameter",
        intro="Removal from a draft is recorded in its history with your reason.",
        facts=[("Parameter", line_title(line)), ("Limits", limit_text(line))],
    )


@login_required
@require_http_methods(["GET", "POST"])
def limits_approve(request, pk):
    require_role(request.user, QUALITY)
    limits = _limits(pk)
    detail = limits_url(limits)
    form = SigningForm(request.POST or None, initial={"expected_revision": limits.revision})
    lines = list(limits.lines.order_by("code", "occupancy"))
    return sign_page(
        request,
        form,
        title=f"Approve limits · {limits.identifier}",
        identifier=limits.identifier,
        meaning="approved",
        meaning_text="You approve these alert levels, action limits and trend rules for this "
        "point. From the moment you sign, every sample taken there is judged by them, and the "
        "version in force before stops applying.",
        button="Sign and approve",
        facts=limits_facts(limits)
        + [(line_title(line), limit_text(line)) for line in lines]
        + [("Trend rules", cell("; ".join(trends.describe(limits)) or "None", wrap=True))],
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
            (limits.point.code, point_url(limits.point)),
            (f"Limits v{limits.version}", detail),
            ("Approve limits", None),
        ),
    )


# Samples --------------------------------------------------------------------------------------


def _worst(sample_levels):
    if Level.ACTION in sample_levels:
        return level_state(Level.ACTION)
    if Level.ALERT in sample_levels:
        return level_state(Level.ALERT)
    return ""


def samples_to_review(user, queryset=None):
    """The samples of ``queryset`` (all samples by default) awaiting review that ``user`` may
    review, annotated with ``waiting_since`` (a datetime: when the sample's readings, or why it
    has none, were recorded, ``Sample.readings_at``).

    The rule of ``services.review_sample`` (permission ``reviewer``) and
    ``services.review_denial``: the sample awaits review and ``user`` is none of
    ``services.data_authors``, "whoever took or logged them, recorded their readings or
    corrected one" (``taken_by``, ``logged_by``, ``readings_by`` and the ``recorded_by`` of every
    reading of the sample, the corrected ones included). None for an inactive account or one
    without the reviewer role."""
    queryset = Sample.objects.all() if queryset is None else queryset
    if not can(user, REVIEWER):
        return queryset.none()
    recorded = Reading.objects.filter(sample=OuterRef("pk"), recorded_by=user.pk)
    return (
        queryset.filter(state=Sample.State.AWAITING_REVIEW)
        .exclude(
            Q(taken_by=user.pk)
            | Q(logged_by=user.pk)
            | Q(readings_by=user.pk)
            | Q(Exists(recorded))
        )
        .annotate(waiting_since=F("readings_at"))
    )


@login_required
def sample_list(request):
    _read(request)
    form, data = make_filter(request, SAMPLE_FILTER, extra={"level": ("Excursion", LEVELS)})
    current = Reading.objects.filter(sample=OuterRef("pk"), replaced_by__isnull=True)
    queryset = Sample.objects.select_related("point", "taken_by").annotate(
        action_found=Exists(current.filter(level=Level.ACTION)),
        alert_found=Exists(current.filter(level=Level.ALERT)),
    )
    if q := data.get("q"):
        number = q.upper().removeprefix("MS-")
        query = Q(point__code__icontains=q) | Q(point__area__icontains=q)
        if number.isdigit():
            query |= Q(pk=int(number))
        queryset = queryset.filter(query)
    if point := request.GET.get("point"):
        if point.isdigit():
            queryset = queryset.filter(point_id=int(point))
    if data.get("status") == "mine":
        queryset = samples_to_review(request.user, queryset)
    elif data.get("status"):
        queryset = queryset.filter(state=data["status"])
    match data.get("level"):
        case Level.ACTION:
            queryset = queryset.filter(action_found=True)
        case Level.ALERT:
            queryset = queryset.filter(alert_found=True, action_found=False)
    page, sort, descending = paginate(
        request, queryset, {"taken": ["taken_at"], "point": ["point__code", "taken_at"]}, "-taken"
    )
    rows = [
        [
            cell(s.identifier, sample_url(s), identifier=True),
            cell(s.point.code, point_url(s.point), sub=s.point.area, identifier=True),
            stamp(s.taken_at),
            s.get_occupancy_display(),
            person(s.taken_by),
            _worst({Level.ACTION} if s.action_found else {Level.ALERT} if s.alert_found else set()),
            sample_state(s),
        ]
        for s in page
    ]
    return list_page(
        request,
        title="Monitoring samples",
        intro="Each sample taken at a monitoring point: logged when taken, its readings recorded "
        "when available, then reviewed by a reviewer who did none of its work.",
        noun="samples",
        columns=[
            ("Sample", None, False),
            ("Point", "point", False),
            ("Taken", "taken", False),
            ("Occupancy", None, False, "low"),
            ("Taken by", None, False, "low"),
            ("Excursion", None, False),
            ("State", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "sample", "href": reverse("monitoring:sample_new")}
        if can(request.user, ANALYST)
        else None,
        empty_body="An analyst logs each sample taken at a point with approved limits.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def sample_new(request):
    require_role(request.user, ANALYST)
    initial = {
        "taken_by": request.user.pk,
        "taken_at": timezone.localtime().replace(second=0, microsecond=0),
    }
    point_id = request.GET.get("point", "")
    point = Point.objects.filter(pk=point_id).first() if point_id.isdigit() else None
    if point is not None:
        initial["point"] = point.pk
        if point.kind in (Point.Kind.WATER, Point.Kind.GAS, Point.Kind.STEAM):
            initial["occupancy"] = "not_applicable"
        else:
            initial["occupancy"] = "in_operation"
    # A schedule's Log sample names the state its samples are taken in.
    if request.GET.get("occupancy") in Occupancy.values:
        initial["occupancy"] = request.GET["occupancy"]
    form = SampleForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        sample = run(
            form,
            lambda: services.log_sample(
                actor=request.user,
                point=data["point"],
                taken_at=data["taken_at"],
                taken_by=data["taken_by"],
                occupancy=data["occupancy"],
                note=data["note"],
            ),
        )
        if sample:
            messages.success(request, f"{sample.identifier} logged at {sample.point.code}.")
            return redirect(sample_url(sample))
    cancel = point_url(point) if point else reverse("monitoring:sample_list")
    return form_page(
        request,
        form,
        title="New sample",
        crumbs=[
            (SECTION, reverse("monitoring:point_list")),
            ("Samples", reverse("monitoring:sample_list")),
            ("New sample", None),
        ],
        cancel_url=cancel,
        submit_label="Log sample",
        audit_note=ENTRY_NOTE,
        intro="Log a sample when it is taken; record its readings when they are available, for "
        "a plate after incubation.",
    )


def _sample(pk):
    return get_object_or_404(
        Sample.objects.select_related("point", "limits", "taken_by", "logged_by", "readings_by"),
        pk=pk,
    )


def _sample_crumbs(sample, last=None):
    trail = [
        (SECTION, reverse("monitoring:point_list")),
        ("Samples", reverse("monitoring:sample_list")),
    ]
    if last:
        return trail + [(sample.identifier, sample_url(sample)), (last, None)]
    return trail + [(sample.identifier, None)]


def reading_rows(user, sample):
    readings = list(
        Reading.objects.filter(sample=sample)
        .select_related("line", "recorded_by", "replaces")
        .order_by("line__code", "line__occupancy", "id")
    )
    replaced = {r.replaces_id for r in readings if r.replaces_id}
    rows = []
    for reading in readings:
        is_current = reading.pk not in replaced
        if is_current:
            judged = level_state(reading.level)
        else:
            judged = status("Corrected", "neutral")
        covered = _covered(reading) if is_current and reading.level else None
        follow = ""
        if covered is not None:
            follow = cell(
                covered.investigation.identifier,
                investigation_url(covered.investigation),
                identifier=True,
            )
        elif is_current and reading.level:
            follow = "Not investigated"
        correct = ""
        if (
            is_current
            and _covered(reading) is None
            and sample.state == Sample.State.AWAITING_REVIEW
            and can(user, ANALYST)
            and services.covering_trend(reading) is None
        ):
            correct = cell(
                "Correct",
                reverse("monitoring:reading_correct", args=[sample.pk, reading.pk]),
            )
        rows.append(
            [
                cell(line_title(reading.line), sub=limit_text(reading.line), wrap=True),
                cell(reading_text(reading), numeric=True),
                judged,
                follow,
                cell(stamp(reading.recorded_at), sub=reading.reason),
                person(reading.recorded_by),
                correct,
            ]
        )
    return rows


READING_COLUMNS = [
    ("Parameter", False),
    ("Reading", True),
    ("Judgement", False),
    ("Investigation", False, "low"),
    ("Recorded", False, "low"),
    ("By", False, "low"),
    ("Correct", False),
]


def unread_lines(sample):
    read = set(Reading.objects.filter(sample=sample).values_list("line_id", flat=True))
    return [
        line
        for line in services.applicable_lines(sample.limits, sample.occupancy)
        if line.pk not in read
    ]


def _sample_actions(user, sample, open_count, trend_count=0):
    actions = []
    if sample.state != Sample.State.REVIEWED and can(user, ANALYST) and not sample.no_reading:
        unread = unread_lines(sample)
        if unread:
            label = (
                "Record readings"
                if sample.state == Sample.State.AWAITING_READINGS
                else "Add readings"
            )
            actions.append(
                action(
                    label,
                    reverse("monitoring:readings_record", args=[sample.pk]),
                    sample.state == Sample.State.AWAITING_READINGS,
                )
            )
    if sample.state == Sample.State.AWAITING_REVIEW and can(user, REVIEWER):
        if denial := services.review_denial(user, sample):
            actions.insert(0, refused(denial))
        else:
            actions.append(
                action("Review sample", reverse("monitoring:sample_review", args=[sample.pk]), True)
            )
    if (open_count or trend_count) and can(user, QUALITY):
        actions.append(
            action(
                "Investigate excursions" if open_count else "Investigate trend alerts",
                reverse("monitoring:investigation_new") + f"?point={sample.point_id}",
                not any(a.get("primary") for a in actions),
            )
        )
    return actions


def _sample_notice(sample, current, trend_count=0):
    action_count = sum(1 for r in current if r.level == Level.ACTION)
    alert_count = sum(1 for r in current if r.level == Level.ALERT)
    if action_count:
        return {
            "tone": "danger",
            "label": "Beyond the action limit",
            "text": f"{_count(action_count, 'reading')} beyond the action limit"
            + (f" and {alert_count} beyond the alert level" if alert_count else "")
            + ": quality investigates the cause and the products made meanwhile.",
        }
    if alert_count:
        return {
            "tone": "warning",
            "label": "Beyond the alert level",
            "text": f"{_count(alert_count, 'reading')} beyond the alert level: quality looks "
            "into it.",
        }
    if trend_count:
        return {
            "tone": "warning",
            "label": "Trend alert",
            "text": f"{_count(trend_count, 'reading')} broke a trend rule of its limits version: "
            "quality looks into the trend.",
        }
    if sample.no_reading:
        return {"tone": "warning", "label": "No reading", "text": sample.no_reading}
    return None


@login_required
def sample_detail(request, pk):
    _read(request)
    sample = _sample(pk)
    current = list(services.current_readings(sample))
    open_count = sum(1 for r in current if r.level and _covered(r) is None)
    sample_trends = {
        pk: alert
        for pk, alert in trends.alerts([sample.point_id]).items()
        if alert.sample == sample.pk
    }
    open_trends = sum(1 for alert in sample_trends.values() if alert.covered is None)
    limits = sample.limits
    facts = [
        (
            "Point",
            cell(
                sample.point.code, point_url(sample.point), sub=sample.point.name, identifier=True
            ),
        ),
        ("Area", sample.point.area),
        ("Taken", stamp(sample.taken_at)),
        ("Taken by", person(sample.taken_by)),
        ("Occupancy", sample.get_occupancy_display()),
        (
            "Limits",
            cell(
                f"v{limits.version}", limits_url(limits), sub=limits.classification, identifier=True
            ),
        ),
        ("Note", cell(sample.note, wrap=True)),
        ("Logged by", person(sample.logged_by)),
        ("Logged", stamp(sample.logged_at)),
    ]
    if sample.readings_at:
        facts += [
            ("Readings recorded by", person(sample.readings_by)),
            ("Readings recorded", stamp(sample.readings_at)),
        ]
    if sample.no_reading:
        facts.append(("Why there is no reading", cell(sample.no_reading, wrap=True)))
    if sample.reviewed_at:
        facts.append(("Reviewed", stamp(sample.reviewed_at)))
    unread = unread_lines(sample) if sample.state != Sample.State.AWAITING_READINGS else []
    note = ""
    if unread and not sample.no_reading:
        note = "Not read: " + ", ".join(line_title(line) for line in unread) + "."
    from .isolate_views import ISOLATE_COLUMNS, growth_offer, sample_isolate_rows

    isolate_rows = sample_isolate_rows(sample)
    offer = growth_offer(request.user, sample)
    actions = _sample_actions(request.user, sample, open_count, open_trends)
    if offer:
        actions.insert(len(actions) - 1 if any(a.get("primary") for a in actions) else 0, offer)
    return record_page(
        request,
        identifier=sample.identifier,
        title=f"Monitoring sample {sample.identifier} · {sample.point.code}",
        crumbs=_sample_crumbs(sample),
        state=sample_state(sample),
        facts=facts,
        meta=[("Revision", sample.revision)],
        actions=actions,
        notice=_sample_notice(sample, current, open_trends),
        sections=[
            section(
                "Readings",
                READING_COLUMNS,
                reading_rows(request.user, sample),
                "No reading yet.",
                note=note,
            ),
            *(
                [
                    section(
                        "Trend alerts",
                        _columns_without(TREND_COLUMNS, "Sample", "Point"),
                        [row[1:] for row in trend_rows(sample_trends, with_point=False)],
                        "None.",
                    )
                ]
                if sample_trends
                else []
            ),
            *(
                [
                    section(
                        "Isolates",
                        ISOLATE_COLUMNS,
                        isolate_rows,
                        "None.",
                        note="Colonies picked from the plates for identification.",
                    )
                ]
                if isolate_rows or offer
                else []
            ),
        ],
        related=[sample],
    )


@login_required
@require_http_methods(["GET", "POST"])
def readings_record(request, pk):
    require_role(request.user, ANALYST)
    sample = _sample(pk)
    detail = sample_url(sample)
    if sample.state == Sample.State.REVIEWED or sample.no_reading:
        messages.error(request, f"{sample.identifier} takes no further reading.")
        return redirect(detail)
    lines = unread_lines(sample)
    if not lines:
        messages.error(request, f"Every parameter of {sample.identifier} is read.")
        return redirect(detail)
    first = sample.state == Sample.State.AWAITING_READINGS
    form = ReadingsForm(
        request.POST or None,
        lines=lines,
        allow_no_reading=first,
        initial={"expected_revision": sample.revision},
    )
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: services.record_readings(
                actor=request.user,
                sample=sample,
                expected_revision=form.cleaned_data["expected_revision"],
                values=form.values(),
                no_reading=form.cleaned_data.get("no_reading", ""),
            ),
        )
        if done:
            messages.success(request, f"Readings of {sample.identifier} recorded.")
            return redirect(detail)
    label = "Record readings" if first else "Add readings"
    return form_page(
        request,
        form,
        title=f"{label} · {sample.identifier}",
        crumbs=_sample_crumbs(sample, label),
        cancel_url=detail,
        submit_label="Save readings",
        audit_note=ENTRY_NOTE,
        intro="Enter the value of each parameter measured on this sample and leave the others "
        "empty; they can be added until the sample is reviewed. A reading beyond the alert "
        "level or the action limit is an excursion. Each reading is kept as recorded; a "
        "correction adds a reading with a reason.",
        facts=[
            ("Sample", str(sample)),
            ("Taken", stamp(sample.taken_at)),
            ("Occupancy", sample.get_occupancy_display()),
            ("Limits", sample.limits.identifier),
        ],
    )


@login_required
@require_http_methods(["GET", "POST"])
def reading_correct(request, pk, reading_pk):
    require_role(request.user, ANALYST)
    sample = _sample(pk)
    detail = sample_url(sample)
    reading = get_object_or_404(
        Reading.objects.select_related("line"), pk=reading_pk, sample=sample
    )
    if sample.state != Sample.State.AWAITING_REVIEW:
        messages.error(request, f"{sample.identifier} is reviewed: its readings no longer change.")
        return redirect(detail)
    form = CorrectionForm(
        request.POST or None,
        line=reading.line,
        initial={
            "expected_revision": sample.revision,
            "qualifier": reading.qualifier,
            "value": reading.value,
        },
    )
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: services.correct_reading(
                actor=request.user,
                reading=reading,
                expected_revision=form.cleaned_data["expected_revision"],
                qualifier=form.cleaned_data["qualifier"],
                value=form.cleaned_data["value"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(request, f"Reading of {sample.identifier} corrected.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Correct reading · {sample.identifier}",
        crumbs=_sample_crumbs(sample, "Correct reading"),
        cancel_url=detail,
        submit_label="Save correction",
        intro="The reading recorded stays on the sample, marked as corrected; the corrected "
        "value is judged again against the limits. A reading an investigation covers is not "
        "corrected: the investigation records what was found.",
        facts=[
            ("Sample", str(sample)),
            ("Parameter", line_title(reading.line)),
            ("Recorded reading", reading_text(reading)),
        ],
    )


@login_required
@require_http_methods(["GET", "POST"])
def sample_review(request, pk):
    require_role(request.user, REVIEWER)
    sample = _sample(pk)
    detail = sample_url(sample)
    form = SigningForm(request.POST or None, initial={"expected_revision": sample.revision})
    current = list(services.current_readings(sample))
    facts = [
        ("Point", str(sample.point)),
        ("Taken", stamp(sample.taken_at)),
        ("Taken by", person(sample.taken_by)),
        ("Occupancy", sample.get_occupancy_display()),
        ("Limits", sample.limits.identifier),
    ]
    if sample.no_reading:
        facts.append(("Why there is no reading", cell(sample.no_reading, wrap=True)))
    facts += [
        (
            line_title(r.line),
            cell(f"{reading_text(r)} · {r.get_level_display().lower()}", wrap=True),
        )
        for r in current
    ]
    unread = unread_lines(sample)
    if unread and not sample.no_reading:
        facts.append(("Not read", ", ".join(line_title(line) for line in unread)))
    return sign_page(
        request,
        form,
        title=f"Review sample · {sample.identifier}",
        identifier=sample.identifier,
        meaning="reviewed",
        meaning_text="You have checked how this sample was taken and its readings against the "
        "records. Your signature freezes its readings and the excursions they are; no reading "
        "is added or corrected afterwards.",
        button="Sign and review",
        facts=facts,
        revision=sample.revision,
        cancel_url=detail,
        run=lambda d: services.review_sample(
            actor=request.user,
            pin=d["pin"],
            sample=sample,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
        ),
        success=f"{sample.identifier} reviewed.",
        success_url=detail,
        denial=services.review_denial(request.user, sample),
        crumbs=_sample_crumbs(sample, "Review sample"),
    )


# Excursions -----------------------------------------------------------------------------------


EXCURSION_COLUMNS = [
    ("Sample", False),
    ("Point", False),
    ("Parameter", False),
    ("Reading", True),
    ("Limits", False, "low"),
    ("Taken", False),
    ("Excursion", False),
    ("Investigation", False),
]


def excursion_row(reading, with_point=True):
    sample = reading.sample
    row = [
        cell(sample.identifier, sample_url(sample), identifier=True),
        cell(sample.point.code, point_url(sample.point), sub=sample.point.area, identifier=True),
        line_title(reading.line),
        cell(reading_text(reading), numeric=True),
        cell(limit_text(reading.line), wrap=True),
        stamp(sample.taken_at),
        level_state(reading.level),
        excursion_state(reading),
    ]
    if not with_point:
        del row[1]
    return row


@login_required
def excursion_list(request):
    _read(request)
    form, data = make_filter(
        request,
        EXCURSION_FILTER,
        extra={"level": ("Excursion", LEVELS), "kind": ("Kind", Point.Kind.choices)},
    )
    queryset = services.excursions().select_related("covered__investigation", "sample__limits")
    if q := data.get("q"):
        queryset = queryset.filter(
            Q(sample__point__code__icontains=q)
            | Q(sample__point__area__icontains=q)
            | Q(line__name__icontains=q)
            | Q(line__code__icontains=q)
        )
    if data.get("level"):
        queryset = queryset.filter(level=data["level"])
    if data.get("kind"):
        queryset = queryset.filter(sample__point__kind=data["kind"])
    match data.get("status"):
        case "open":
            queryset = queryset.filter(covered__isnull=True)
        case "investigating":
            queryset = queryset.filter(covered__investigation__state=Investigation.State.OPEN)
        case "investigated":
            queryset = queryset.filter(covered__investigation__state=Investigation.State.CONCLUDED)
    page, sort, descending = paginate(
        request,
        queryset,
        {"taken": ["sample__taken_at"], "point": ["sample__point__code", "sample__taken_at"]},
        "-taken",
    )
    return list_page(
        request,
        title="Excursions",
        intro="Every current reading beyond an alert level or an action limit, with the "
        "investigation that covers it. A reading beyond the action limit calls for an "
        "investigation of the cause and of the products made meanwhile; one beyond the alert "
        "level, for a look at whether it is isolated or part of a trend.",
        noun="excursions",
        columns=[
            ("Sample", None, False),
            ("Point", "point", False),
            ("Parameter", None, False),
            ("Reading", None, True),
            ("Limits", None, False, "low"),
            ("Taken", "taken", False),
            ("Excursion", None, False),
            ("Investigation", None, False),
        ],
        rows=[excursion_row(reading) for reading in page],
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "investigation", "href": reverse("monitoring:investigation_new")}
        if can(request.user, QUALITY)
        else None,
        empty_body="No reading is beyond its alert level or action limit.",
    )


@login_required
def trend_list(request):
    _read(request)
    form, data = make_filter(
        request, EXCURSION_FILTER, extra={"kind": ("Kind", Point.Kind.choices)}
    )
    found = trends.alerts()

    def state_of(alert):
        return alert.covered.investigation.state if alert.covered else None

    wanted = {
        "open": lambda alert: alert.covered is None,
        "investigating": lambda alert: state_of(alert) == Investigation.State.OPEN,
        "investigated": lambda alert: state_of(alert) == Investigation.State.CONCLUDED,
    }.get(data.get("status"), lambda alert: True)
    queryset = _alert_readings(pk for pk, alert in found.items() if wanted(alert))
    if q := data.get("q"):
        queryset = queryset.filter(
            Q(sample__point__code__icontains=q)
            | Q(sample__point__area__icontains=q)
            | Q(line__name__icontains=q)
            | Q(line__code__icontains=q)
        )
    if data.get("kind"):
        queryset = queryset.filter(sample__point__kind=data["kind"])
    page, sort, descending = paginate(
        request,
        queryset,
        {"taken": ["sample__taken_at"], "point": ["sample__point__code", "sample__taken_at"]},
        "-taken",
    )
    return list_page(
        request,
        title="Trend alerts",
        intro="Every reading that broke a trend rule of its sample's limits version, with what "
        "each rule found and the investigation that covers it. Alerts are worked out from the "
        "readings as they stand; one an investigation covers keeps what it covered. "
        + TREND_NOTE.split(". ")[0]
        + ".",
        noun="trend alerts",
        columns=[
            ("Sample", None, False),
            ("Point", "point", False),
            ("Parameter", None, False),
            ("Reading", None, True),
            ("Taken", "taken", False),
            ("Rules broken", None, False),
            ("Samples counted", None, False, "low"),
            ("Investigation", None, False),
        ],
        rows=[trend_row(reading, found[reading.pk]) for reading in page],
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "investigation", "href": reverse("monitoring:investigation_new")}
        if can(request.user, QUALITY)
        else None,
        empty_body="No reading breaks a trend rule. Quality sets trend rules on a draft of a "
        "point's limits; they apply once another quality person approves it.",
    )


# Investigations -------------------------------------------------------------------------------


def _excursion_label(reading):
    sample = reading.sample
    return (
        f"{sample.point.code} · {sample.identifier} · {line_title(reading.line)} · "
        f"{reading_text(reading)} · {reading.get_level_display().lower()} · "
        f"{stamp(sample.taken_at)}"
    )


def _excursion_choices(point_id=None):
    readings = services.open_excursions().order_by("sample__point__code", "sample__taken_at", "pk")
    choices = [(r.pk, _excursion_label(r)) for r in readings]
    ticked = [r.pk for r in readings if point_id is None or r.sample.point_id == point_id]
    return choices, ticked[: services.MAX_EXCURSIONS]


def _alert_choices(point_id=None):
    found = trends.open_alerts()
    readings = _alert_readings(found).order_by("sample__point__code", "sample__taken_at", "pk")
    choices = [
        (
            r.pk,
            f"{r.sample.point.code} · {r.sample.identifier} · {line_title(r.line)} · "
            f"{reading_text(r)} · {stamp(r.sample.taken_at)} · {found[r.pk].text}",
        )
        for r in readings
    ]
    ticked = [r.pk for r in readings if point_id is None or r.sample.point_id == point_id]
    return choices, ticked[: services.MAX_EXCURSIONS]


@login_required
def investigation_list(request):
    _read(request)
    form, data = make_filter(
        request,
        INVESTIGATION_FILTER,
        extra={"outcome": ("Outcome", Investigation.Outcome.choices)},
    )
    queryset = Investigation.objects.select_related("opened_by").annotate(
        excursions=Count("covered", distinct=True),
        alerts=Count("trend_alerts", distinct=True),
    )
    if q := data.get("q"):
        number = q.upper().removeprefix("EI-")
        query = (
            Q(quality_reference__icontains=q)
            | Q(covered__reading__sample__point__code__icontains=q)
            | Q(trend_alerts__reading__sample__point__code__icontains=q)
        )
        if number.isdigit():
            query |= Q(pk=int(number))
        # A subquery, so that the search leaves the counts of the annotations whole.
        queryset = queryset.filter(pk__in=Investigation.objects.filter(query).values("pk"))
    if data.get("status"):
        queryset = queryset.filter(state=data["status"])
    if data.get("outcome"):
        queryset = queryset.filter(outcome=data["outcome"])
    page, sort, descending = paginate(request, queryset, {"opened": ["opened_at"]}, "-opened")
    points = {}
    for model in (Covered, CoveredTrend):
        for investigation, code in model.objects.filter(investigation__in=list(page)).values_list(
            "investigation", "reading__sample__point__code"
        ):
            points.setdefault(investigation, set()).add(code)
    rows = [
        [
            cell(i.identifier, investigation_url(i), identifier=True),
            cell(
                min(points.get(i.pk, {""})),
                sub=f"and {len(points[i.pk]) - 1} more" if len(points.get(i.pk, ())) > 1 else "",
            ),
            cell(str(i.excursions), numeric=True),
            cell(str(i.alerts), numeric=True),
            stamp(i.opened_at),
            person(i.opened_by),
            i.quality_reference,
            investigation_state(i),
        ]
        for i in page
    ]
    return list_page(
        request,
        title="Excursion investigations",
        intro="Each investigation looks into excursions and trend alerts that may share a cause: "
        "the laboratory and sampling check, the microorganisms identified, the cause, the "
        "products and lots affected and the actions, concluded with a signature by a quality "
        "person who recorded none of it and none of the samples' data.",
        noun="investigations",
        columns=[
            ("Investigation", None, False),
            ("Points", None, False),
            ("Excursions", None, True, "low"),
            ("Trend alerts", None, True, "low"),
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
        new={"label": "investigation", "href": reverse("monitoring:investigation_new")}
        if can(request.user, QUALITY)
        else None,
        empty_body="Quality opens an investigation from the excursions and trend alerts not yet "
        "investigated.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def investigation_new(request):
    require_role(request.user, QUALITY)
    point_id = request.GET.get("point", "")
    point_id = int(point_id) if point_id.isdigit() else None
    choices, ticked = _excursion_choices(point_id)
    alert_choices, alerts_ticked = _alert_choices(point_id)
    back = (
        reverse("monitoring:point_detail", args=[point_id])
        if point_id and Point.objects.filter(pk=point_id).exists()
        else reverse("monitoring:excursion_list")
    )
    if not choices and not alert_choices:
        messages.error(request, "No excursion or trend alert is waiting for an investigation.")
        return redirect(back)
    form = ExcursionsForm(
        request.POST or None,
        choices=choices,
        alert_choices=alert_choices,
        initial={"excursions": ticked, "alerts": alerts_ticked},
    )
    if request.method == "POST" and form.is_valid():
        investigation = run(
            form,
            lambda: services.open_investigation(
                actor=request.user,
                readings=form.cleaned_data.get("excursions") or [],
                alerts=form.cleaned_data.get("alerts") or [],
                reason=form.cleaned_data["reason"],
            ),
        )
        if investigation:
            messages.success(request, f"{investigation.identifier} opened.")
            return redirect(investigation_url(investigation))
    return form_page(
        request,
        form,
        title="New investigation",
        crumbs=[
            (SECTION, reverse("monitoring:point_list")),
            ("Investigations", reverse("monitoring:investigation_list")),
            ("New investigation", None),
        ],
        cancel_url=back,
        submit_label="Open investigation",
        intro="Choose the excursions and trend alerts to investigate together: those of one "
        "point, or of points that may share a cause, such as one room or one water loop. Further "
        "ones can be added while the investigation is open.",
    )


def _investigation(pk):
    return get_object_or_404(
        Investigation.objects.select_related("opened_by", "impact_assessment"), pk=pk
    )


def findings_facts(investigation):
    assessment = investigation.impact_assessment
    return [
        ("Laboratory and sampling check", cell(investigation.laboratory_check, wrap=True)),
        ("Microorganisms identified", cell(investigation.identification, wrap=True)),
        ("Cause", cell(investigation.cause, wrap=True)),
        ("Products and lots affected", cell(investigation.effect, wrap=True)),
        ("Actions", cell(investigation.actions, wrap=True)),
        ("Quality-system reference", investigation.quality_reference),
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


def covered_rows(investigation):
    readings = (
        Reading.objects.filter(covered__investigation=investigation)
        .select_related("sample__point", "line", "covered__investigation", "sample__limits")
        .order_by("sample__taken_at", "pk")
    )
    return [excursion_row(reading)[:-1] for reading in readings]


def covered_trend_rows(investigation):
    """The trend alerts an investigation covers, with what each rule found when added."""
    found = {}
    for row in CoveredTrend.objects.filter(investigation=investigation).select_related(
        "investigation", "reading__sample"
    ):
        sample = row.reading.sample
        found[row.reading_id] = trends.Alert(
            row.reading_id, sample.pk, sample.point_id, sample.taken_at, row.findings, row
        )
    return trend_rows(found, state=False)


def _investigation_actions(user, investigation):
    if investigation.state != Investigation.State.OPEN or not can(user, QUALITY):
        return []
    pk = investigation.pk
    actions = [
        action("Record findings", reverse("monitoring:investigation_findings", args=[pk])),
        action(
            "Add excursions or alerts",
            reverse("monitoring:investigation_excursions", args=[pk]),
        ),
        action("Assess impact", reverse("impact:new"), more=True),
    ]
    if user.pk in services.conclusion_authors(investigation):
        actions.insert(0, refused(services.INDEPENDENT_CONCLUSION))
    elif not services.conclusion_problems(investigation):
        actions.append(
            action(
                "Conclude investigation",
                reverse("monitoring:investigation_conclude", args=[pk]),
                True,
            )
        )
    return actions


def _investigation_notice(investigation):
    if investigation.state != Investigation.State.OPEN:
        return None
    problems = services.conclusion_problems(investigation)
    return {
        "tone": "warning",
        "label": "Investigation open",
        "text": " ".join(problems)
        if problems
        else "The findings are recorded. A quality person who recorded none of them, and none "
        "of the samples' data, concludes the investigation.",
    }


@login_required
def investigation_detail(request, pk):
    from .isolate_views import INVESTIGATION_ISOLATE_COLUMNS, investigation_isolate_rows

    _read(request)
    investigation = _investigation(pk)
    facts = []
    if investigation.outcome:
        tone = "danger" if investigation.outcome == Investigation.Outcome.CONFIRMED else "success"
        facts.append(("Outcome", critical(investigation.get_outcome_display(), tone)))
        facts.append(("Conclusion", cell(investigation.conclusion, wrap=True)))
    facts += [
        *findings_facts(investigation),
        ("Opened by", person(investigation.opened_by)),
        ("Opened", stamp(investigation.opened_at)),
    ]
    if investigation.concluded_at:
        facts.append(("Concluded", stamp(investigation.concluded_at)))
    return record_page(
        request,
        identifier=investigation.identifier,
        title=f"Excursion investigation {investigation.identifier}",
        crumbs=[
            (SECTION, reverse("monitoring:point_list")),
            ("Investigations", reverse("monitoring:investigation_list")),
            (investigation.identifier, None),
        ],
        state=investigation_state(investigation),
        facts=facts,
        meta=[("Revision", investigation.revision)],
        actions=_investigation_actions(request.user, investigation),
        notice=_investigation_notice(investigation),
        sections=[
            section(
                "Excursions covered",
                EXCURSION_COLUMNS[:-1],
                covered_rows(investigation),
                "No excursion.",
            ),
            section(
                "Trend alerts covered",
                TREND_COLUMNS[:-1],
                covered_trend_rows(investigation),
                "No trend alert.",
                note="What each rule found when the alert was added to the investigation.",
            ),
            section(
                "Isolates",
                INVESTIGATION_ISOLATE_COLUMNS,
                investigation_isolate_rows(investigation),
                "No isolate recorded on the samples covered.",
                note="The isolates of the samples covered, each with its current identification."
                if investigation.state == Investigation.State.OPEN
                else "The isolates as the signed conclusion froze them; an isolate recorded or "
                "identified again since is marked.",
            ),
        ],
        related=[investigation],
    )


def _open_investigation(request, pk):
    """(investigation, detail url, redirect) for a page that changes an open investigation."""
    require_role(request.user, QUALITY)
    investigation = _investigation(pk)
    detail = investigation_url(investigation)
    if investigation.state != Investigation.State.OPEN:
        messages.error(request, f"{investigation.identifier} is concluded: it no longer changes.")
        return investigation, detail, redirect(detail)
    return investigation, detail, None


def _investigation_crumbs(investigation, detail, last):
    return [
        (SECTION, reverse("monitoring:point_list")),
        ("Investigations", reverse("monitoring:investigation_list")),
        (investigation.identifier, detail),
        (last, None),
    ]


@login_required
@require_http_methods(["GET", "POST"])
def investigation_excursions(request, pk):
    investigation, detail, refused_page = _open_investigation(request, pk)
    if refused_page:
        return refused_page
    choices, _ = _excursion_choices()
    alert_choices, _ = _alert_choices()
    if not choices and not alert_choices:
        messages.error(
            request, "No further excursion or trend alert is waiting for an investigation."
        )
        return redirect(detail)
    form = ExcursionsForm(
        request.POST or None,
        choices=choices,
        alert_choices=alert_choices,
        initial={"expected_revision": investigation.revision},
    )
    form.fields["expected_revision"].required = True
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: services.add_excursions(
                actor=request.user,
                investigation=investigation,
                readings=form.cleaned_data.get("excursions") or [],
                alerts=form.cleaned_data.get("alerts") or [],
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(request, f"Added to {investigation.identifier}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Add excursions or alerts · {investigation.identifier}",
        crumbs=_investigation_crumbs(investigation, detail, "Add excursions or alerts"),
        cancel_url=detail,
        submit_label="Add to investigation",
        intro="Excursions and trend alerts no investigation covers yet, found since this one was "
        "opened or left out of it.",
        facts=[("Investigation", investigation.identifier)],
    )


@login_required
@require_http_methods(["GET", "POST"])
def investigation_findings(request, pk):
    investigation, detail, refused_page = _open_investigation(request, pk)
    if refused_page:
        return refused_page
    initial = {name: getattr(investigation, name) for name in services.FINDING_FIELDS}
    initial["expected_revision"] = investigation.revision
    form = FindingsForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: services.record_findings(
                actor=request.user,
                investigation=investigation,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
                **form.values(),
            ),
        )
        if done:
            messages.success(request, f"Findings of {investigation.identifier} recorded.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Record findings · {investigation.identifier}",
        crumbs=_investigation_crumbs(investigation, detail, "Record findings"),
        cancel_url=detail,
        submit_label="Save findings",
        intro="Record what the investigation found and did as it progresses. Whoever records "
        "findings cannot conclude the investigation.",
        facts=[("Investigation", investigation.identifier)],
    )


@login_required
@require_http_methods(["GET", "POST"])
def investigation_conclude(request, pk):
    from . import isolates
    from .isolate_views import isolates_text

    require_role(request.user, QUALITY)
    investigation = _investigation(pk)
    detail = investigation_url(investigation)
    form = ConcludeForm(
        request.POST or None,
        initial={
            "expected_revision": investigation.revision,
            "isolates": isolates.seen(services.covered_samples(investigation)),
        },
    )
    covered = covered_rows(investigation)
    covered_trends = investigation.trend_alerts.count()
    return sign_page(
        request,
        form,
        title=f"Conclude investigation · {investigation.identifier}",
        identifier=investigation.identifier,
        meaning="concluded",
        meaning_text="You conclude this excursion investigation with the outcome you choose. "
        "Your signature freezes the excursions and trend alerts it covers, the identification of "
        "the isolates of its samples, the findings and your conclusion.",
        button="Sign and conclude",
        facts=[
            ("Excursions covered", str(len(covered))),
            ("Trend alerts covered", str(covered_trends)),
            ("Isolates", cell(isolates_text(investigation) or "None", wrap=True)),
            *findings_facts(investigation),
        ],
        revision=investigation.revision,
        cancel_url=detail,
        run=lambda d: services.conclude_investigation(
            actor=request.user,
            pin=d["pin"],
            investigation=investigation,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
            outcome=d["outcome"],
            conclusion=d["conclusion"],
            isolates_seen=d["isolates"],
        ),
        success=f"{investigation.identifier} concluded.",
        success_url=detail,
        denial=services.conclusion_denial(request.user, investigation),
        crumbs=_investigation_crumbs(investigation, detail, "Conclude investigation"),
    )
