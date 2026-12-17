"""Pages of sampling schedules, missed samples and routes (HTTP only; the rules are in
``monitoring.services`` and the periods in ``monitoring.schedules``)."""

from collections import Counter

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import BigIntegerField, Count, DateField, F, Func, IntegerField, Max, Q, Value
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from catalog.views import form_page
from catalog.web import can, run
from core.display import display_day, display_period
from core.people import person
from core.services import require_role
from laboratory.ui import (
    action,
    calendar_day,
    cell,
    list_page,
    make_filter,
    paginate,
    record_page,
    section,
    status,
)
from laboratory.ui import day as plain_day
from laboratory.ui import when as stamp

from . import schedules as plan
from . import services
from .forms import (
    MissedForm,
    OrderForm,
    ReasonForm,
    RouteForm,
    RouteLogForm,
    ScheduleForm,
    StopForm,
)
from .models import Occupancy, Point, Route, Schedule, Stop
from .views import ENTRY_NOTE, SECTION, _count, _crumbs, _read, point_url

QUALITY, ANALYST = services.QUALITY, services.ANALYST
SHOWN = 25  # the latest periods listed on a schedule's page
SCHEDULE_FILTER = [
    ("due", "Due now"),
    ("missed", "Missed, no reason recorded"),
    ("in_use", "In use"),
    ("ended", "Ended"),
]
ROUTE_FILTER = [("in_use", "In use"), ("retired", "Retired")]
UTILITIES = (Point.Kind.WATER, Point.Kind.GAS, Point.Kind.STEAM)


def schedule_url(schedule):
    return reverse("monitoring:schedule_detail", args=[schedule.pk])


def route_url(route):
    return reverse("monitoring:route_detail", args=[route.pk])


def default_occupancy(point):
    return Occupancy.NOT_APPLICABLE if point.kind in UTILITIES else Occupancy.IN_OPERATION


def log_url(point, occupancy=""):
    url = reverse("monitoring:sample_new") + f"?point={point.pk}"
    return url + f"&occupancy={occupancy}" if occupancy else url


def standing_state(found):
    """The schedule's state on its page and in lists: missed periods first, then the period
    under way."""
    schedule = found.schedule
    if found.unexplained:
        return status(f"{_count(len(found.unexplained), 'sample')} missed", "danger")
    if schedule.ended_at:
        return status("Ended", "neutral")
    if found.due:
        return status("Due", "warning")
    if found.current is not None:
        return status("Sampled", "success")
    return status("Upcoming", "neutral")


def next_text(found):
    """The sample awaited next, as a period: due now, or the next one to come."""
    period = found.next_due
    if period is None:
        return ""
    label = display_period(period.start, period.last)
    if period.state == plan.DUE:
        return cell(label, sub=f"Due until {display_day(period.last)}")
    return cell(label, sub="Upcoming")


def period_row(period, user=None, schedule=None):
    if period.sample_id:
        outcome = cell(
            f"MS-{period.sample_id}",
            reverse("monitoring:sample_detail", args=[period.sample_id]),
            identifier=True,
        )
    elif period.missed:
        # Who recorded it and when are in the history; the reference leads to the QMS record.
        outcome = cell(period.missed.reason, wrap=True, sub=period.missed.quality_reference)
    elif period.state == plan.MISSED and user is not None and can(user, ANALYST, QUALITY):
        outcome = cell(
            "Record why",
            reverse("monitoring:missed_record", args=[schedule.pk])
            + f"?period={period.start.isoformat()}",
        )
    else:
        outcome = ""
    tone = {
        plan.MET: "success",
        plan.DUE: "warning",
        plan.MISSED: "danger",
        plan.EXPLAINED: "neutral",
        plan.UPCOMING: "neutral",
    }[period.state]
    return [display_period(period.start, period.last), status(period.state_label, tone), outcome]


PERIOD_COLUMNS = [("Period", False), ("State", False), ("Sample or reason", False)]


# Schedules ------------------------------------------------------------------------------------


def _schedule_queryset():
    return Schedule.objects.select_related("point", "created_by", "ended_by")


def schedules_missed(queryset=None, today=None):
    """The schedules of ``queryset`` (all by default) with a period missed on ``today`` (the
    local date by default) and no reason recorded yet (``schedules.standings``' ``unexplained``),
    annotated with ``waiting_since`` (a date: the first day of the earliest such period). The
    schedules and their dates go to the database as two arrays, so the query is the same size
    however many schedules have missed a sample."""
    queryset = _schedule_queryset() if queryset is None else queryset
    today = timezone.localdate() if today is None else today
    since = {
        pk: min(period.start for period in found.unexplained)
        for pk, found in plan.standings(queryset, today).items()
        if found.unexplained
    }
    if not since:  # annotated all the same, so that the rows always have the same shape
        return queryset.none().annotate(waiting_since=Value(None, output_field=DateField()))
    position = Func(
        plan.array(since, BigIntegerField()),
        F("pk"),
        function="array_position",
        output_field=IntegerField(),
    )
    earliest = Func(
        plan.array(since.values(), DateField()),
        F("missed_position"),
        template="((%(expressions)s])",
        arg_joiner=")[",
        output_field=DateField(),
    )
    return (
        queryset.alias(missed_position=position)
        .filter(missed_position__isnull=False)
        .annotate(waiting_since=earliest)
    )


@login_required
def schedule_list(request):
    _read(request)
    routes = Route.objects.filter(retired_at__isnull=True).order_by("code")
    form, data = make_filter(
        request,
        SCHEDULE_FILTER,
        extra={"route": ("Route", [(str(r.pk), r.code) for r in routes])},
    )
    queryset = _schedule_queryset()
    if q := data.get("q"):
        number = q.upper().removeprefix("SCH-")
        query = Q(point__code__icontains=q) | Q(point__area__icontains=q)
        if number.isdigit():
            query |= Q(pk=int(number))
        queryset = queryset.filter(query)
    if data.get("route"):
        queryset = queryset.filter(point__stops__route_id=int(data["route"]))
    if point := request.GET.get("point"):
        if point.isdigit():
            queryset = queryset.filter(point_id=int(point))
    today = timezone.localdate()
    match data.get("status"):
        case "in_use":
            queryset = queryset.filter(ended_at__isnull=True)
        case "ended":
            queryset = queryset.filter(ended_at__isnull=False)
        case "due":
            found = plan.standings(queryset, today)
            queryset = queryset.filter(pk__in=[pk for pk, s in found.items() if s.due])
        case "missed":
            queryset = schedules_missed(queryset, today)
    page, sort, descending = paginate(
        request,
        queryset.distinct(),
        {"point": ["point__code", "occupancy"]},
        "point",
    )
    found = plan.standings(page.object_list, today)
    rows = []
    for schedule in page:
        standing = found[schedule.pk]
        rows.append(
            [
                cell(schedule.identifier, schedule_url(schedule), identifier=True),
                cell(
                    schedule.point.code,
                    point_url(schedule.point),
                    sub=schedule.point.area,
                    identifier=True,
                ),
                schedule.get_occupancy_display(),
                plan.frequency_text(schedule),
                next_text(standing),
                standing_state(standing),
            ]
        )
    return list_page(
        request,
        title="Sampling schedules",
        intro="How often each point is sampled: one sample due in each period. A period that "
        "ends with no sample is missed until someone records why.",
        noun="schedules",
        columns=[
            ("Schedule", None, False),
            ("Point", "point", False),
            ("Samples", None, False, "low"),
            ("Frequency", None, False),
            ("Next sample", None, False),
            ("State", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new=None,
        empty_body="Quality adds a schedule to a point from the point's page.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def schedule_new(request, pk):
    require_role(request.user, QUALITY)
    point = get_object_or_404(Point, pk=pk)
    detail = point_url(point)
    if point.retired_at:
        messages.error(request, f"{point.code} is retired: it takes no new schedule.")
        return redirect(detail)
    if services.current_limits(point) is None:
        messages.error(request, f"{point.code} has no approved limits in force.")
        return redirect(detail)
    form = ScheduleForm(
        request.POST or None,
        initial={"occupancy": default_occupancy(point), "starts_on": timezone.localdate()},
    )
    if request.method == "POST" and form.is_valid():
        schedule = run(
            form,
            lambda: services.create_schedule(
                actor=request.user,
                point=point,
                reason=form.cleaned_data["reason"],
                **form.values(),
            ),
        )
        if schedule:
            messages.success(
                request, f"{schedule.identifier} created: {plan.frequency_text(schedule).lower()}."
            )
            return redirect(schedule_url(schedule))
    return form_page(
        request,
        form,
        title=f"New schedule · {point.code}",
        crumbs=_crumbs((point.code, detail), ("New schedule", None)),
        cancel_url=detail,
        submit_label="Create schedule",
        intro="One sample of the point is due in each period, from the first day on. A sample "
        "logged in the schedule's state on any day of a period meets it. A schedule is never "
        "changed: to change a frequency, end the schedule and add another.",
        facts=[("Point", str(point)), ("Area", point.area)],
    )


def _schedule(pk):
    return get_object_or_404(_schedule_queryset(), pk=pk)


def _schedule_crumbs(schedule, last=None):
    trail = [
        (SECTION, reverse("monitoring:point_list")),
        ("Schedules", reverse("monitoring:schedule_list")),
    ]
    if last:
        return trail + [(schedule.identifier, schedule_url(schedule)), (last, None)]
    return trail + [(schedule.identifier, None)]


def _schedule_actions(user, schedule, found):
    actions = []
    point = schedule.point
    if found.unexplained and can(user, ANALYST, QUALITY):
        actions.append(
            action(
                "Record why missed",
                reverse("monitoring:missed_record", args=[schedule.pk]),
                not found.due,
            )
        )
    if (
        schedule.ended_at is None
        and point.retired_at is None
        and can(user, ANALYST)
        and services.current_limits(point) is not None
    ):
        actions.append(action("Log sample", log_url(point, schedule.occupancy), found.due))
    if schedule.ended_at is None and can(user, QUALITY):
        actions.append(
            action(
                "End schedule",
                reverse("monitoring:schedule_end", args=[schedule.pk]),
                more=True,
            )
        )
    seen = False
    for item in actions:
        if item["primary"]:
            item["primary"] = not seen
            seen = True
    return actions


def _schedule_notice(schedule, found):
    if found.unexplained:
        first = found.unexplained[0]
        return {
            "tone": "danger",
            "label": "Missed samples",
            "text": f"{_count(len(found.unexplained), 'period')} ended with no sample and no "
            f"reason recorded, the first {display_period(first.start, first.last)}.",
        }
    if schedule.ended_at:
        return {
            "tone": "neutral",
            "label": "Ended",
            "text": f"Ended {stamp(schedule.ended_at)}: {schedule.end_reason}. No sample is due.",
        }
    if found.due:
        return {
            "tone": "warning",
            "label": "Sample due",
            "text": f"One sample due by {display_day(found.current.last)}.",
        }
    return None


@login_required
def schedule_detail(request, pk):
    _read(request)
    schedule = _schedule(pk)
    today = timezone.localdate()
    found = plan.standing(schedule, today)
    periods = plan.history(schedule, today)
    point = schedule.point
    facts = [
        ("Point", cell(point.code, point_url(point), sub=point.name, identifier=True)),
        ("Area", point.area),
        ("Samples", schedule.get_occupancy_display()),
        ("Frequency", plan.frequency_text(schedule)),
        ("First day", calendar_day(schedule.starts_on)),
        ("Next sample", next_text(found)),
        ("Basis of the frequency", cell(schedule.basis, wrap=True)),
        ("Added by", person(schedule.created_by)),
        ("Added", stamp(schedule.created_at)),
    ]
    if schedule.ended_at:
        facts += [
            ("Ended", stamp(schedule.ended_at)),
            ("Ended by", person(schedule.ended_by)),
            ("Why it ended", cell(schedule.end_reason, wrap=True)),
        ]
    sections = []
    if found.unexplained:
        sections.append(
            section(
                "Missed, no reason recorded",
                PERIOD_COLUMNS,
                [period_row(p, request.user, schedule) for p in found.unexplained],
                "None.",
            )
        )
    shown = list(reversed(periods))[:SHOWN]
    if found.following:
        shown.insert(0, found.following)
    sections.append(
        section(
            "Periods",
            PERIOD_COLUMNS,
            [period_row(p, request.user, schedule) for p in shown],
            "No period has started yet.",
            note=f"The latest {SHOWN} periods." if len(periods) > SHOWN else "",
        )
    )
    return record_page(
        request,
        identifier=schedule.identifier,
        title=f"Sampling schedule {schedule.identifier} · {point.code}",
        crumbs=_schedule_crumbs(schedule),
        state=standing_state(found),
        facts=facts,
        meta=[("Revision", schedule.revision)],
        actions=_schedule_actions(request.user, schedule, found),
        notice=_schedule_notice(schedule, found),
        sections=sections,
        related=[schedule, *schedule.missed.all()],
    )


@login_required
@require_http_methods(["GET", "POST"])
def schedule_end(request, pk):
    require_role(request.user, QUALITY)
    schedule = _schedule(pk)
    detail = schedule_url(schedule)
    if schedule.ended_at:
        messages.error(request, f"{schedule.identifier} has already ended.")
        return redirect(detail)
    form = ReasonForm(request.POST or None, initial={"expected_revision": schedule.revision})
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: services.end_schedule(
                actor=request.user,
                schedule=schedule,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(request, f"{schedule.identifier} ended.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"End schedule · {schedule.identifier}",
        crumbs=_schedule_crumbs(schedule, "End schedule"),
        cancel_url=detail,
        submit_label="End schedule",
        submit_tone="danger",
        intro="From now on no sample is due under this schedule, and the period under way is "
        "neither due nor missed. Missed samples before it still need their reason. Ending "
        "cannot be undone: add a new schedule to sample the point again.",
        facts=[
            ("Schedule", str(schedule)),
            ("Samples", schedule.get_occupancy_display()),
            ("Frequency", plan.frequency_text(schedule)),
        ],
    )


@login_required
@require_http_methods(["GET", "POST"])
def missed_record(request, pk):
    require_role(request.user, ANALYST, QUALITY)
    schedule = _schedule(pk)
    detail = schedule_url(schedule)
    missed = plan.missed_periods(schedule, timezone.localdate())
    if not missed:
        messages.info(request, f"{schedule.identifier} has no missed sample without a reason.")
        return redirect(detail)
    chosen = request.GET.get("period", "")
    choices = [(p.start.isoformat(), p.label) for p in missed]
    form = MissedForm(
        request.POST or None,
        choices=choices,
        initial={"periods": [chosen] if chosen in dict(choices) else []},
    )
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        done = run(
            form,
            lambda: services.record_missed(
                actor=request.user,
                schedule=schedule,
                periods=data["periods"],
                reason=data["reason"],
                quality_reference=data["quality_reference"],
            ),
        )
        if done:
            messages.success(request, f"Reason recorded for {_count(len(done), 'missed sample')}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Record why missed · {schedule.identifier}",
        crumbs=_schedule_crumbs(schedule, "Record why missed"),
        cancel_url=detail,
        submit_label="Record why missed",
        audit_note=ENTRY_NOTE,
        intro="Record why no sample was taken in a period that ended without one. The reason "
        "is kept and never changed; a sample logged later for that period still counts.",
        facts=[
            ("Point", str(schedule.point)),
            ("Samples", schedule.get_occupancy_display()),
            ("Frequency", plan.frequency_text(schedule)),
        ],
    )


def point_schedules_section(user, point, today):
    """The point's schedules on its page: those in use, then the ended ones with a missed
    sample still waiting for its reason."""
    schedules = list(point.schedules.select_related("point").order_by("ended_at", "occupancy"))
    found = plan.standings(schedules, today)
    rows = [
        [
            cell(s.identifier, schedule_url(s), identifier=True),
            s.get_occupancy_display(),
            plan.frequency_text(s),
            next_text(found[s.pk]),
            standing_state(found[s.pk]),
        ]
        for s in schedules
        if s.ended_at is None or found[s.pk].unexplained
    ]
    ended = sum(1 for s in schedules if s.ended_at and not found[s.pk].unexplained)
    note = ""
    if ended:
        note = f"{_count(ended, 'ended schedule')} not shown; the Schedules list shows them all."
    return (
        section(
            "Sampling schedules",
            [
                ("Schedule", False),
                ("Samples", False, "low"),
                ("Frequency", False),
                ("Next sample", False),
                ("State", False),
            ],
            rows,
            "No schedule in use.",
            note=note,
        ),
        found,
    )


# Routes ---------------------------------------------------------------------------------------


def route_state(route):
    if route.retired_at:
        return status("Retired", "neutral")
    return status("In use", "success")


def _stop_standings(stops, today):
    """{point id: [Standing of each schedule in use]} of the route's points."""
    schedules = Schedule.objects.filter(
        point_id__in=[s.point_id for s in stops], ended_at__isnull=True
    ).select_related("point")
    by_point = {}
    for standing in plan.standings(schedules, today).values():
        by_point.setdefault(standing.schedule.point_id, []).append(standing)
    return by_point


def _due_text(standings, *, date_text=plain_day):
    """What is due at a point: each schedule in use with a sample due now or missed."""
    parts = []
    for found in sorted(standings, key=lambda s: s.schedule.occupancy):
        occupancy = found.schedule.get_occupancy_display().lower()
        if found.due:
            parts.append(f"{occupancy}: due until {date_text(found.current.last)}")
        elif found.following is not None:
            parts.append(f"{occupancy}: next from {date_text(found.following.start)}")
        if found.unexplained:
            parts.append(f"{occupancy}: {len(found.unexplained)} missed")
    return "; ".join(parts)


@login_required
def route_list(request):
    _read(request)
    form, data = make_filter(request, ROUTE_FILTER)
    queryset = Route.objects.annotate(points=Count("stops", distinct=True))
    if q := data.get("q"):
        queryset = queryset.filter(Q(code__icontains=q) | Q(name__icontains=q))
    match data.get("status"):
        case "in_use":
            queryset = queryset.filter(retired_at__isnull=True)
        case "retired":
            queryset = queryset.filter(retired_at__isnull=False)
    page, sort, descending = paginate(request, queryset, {"route": ["code"]}, "route")
    today = timezone.localdate()
    stops = list(Stop.objects.filter(route__in=list(page)).select_related("point"))
    by_point = _stop_standings(stops, today)
    due = Counter()
    for stop in stops:
        if any(s.due for s in by_point.get(stop.point_id, [])):
            due[stop.route_id] += 1
    rows = [
        [
            cell(route.code, route_url(route), sub=route.name, identifier=True),
            cell(str(route.points), numeric=True),
            cell(str(due[route.pk]) if due[route.pk] else "", numeric=True),
            route_state(route),
        ]
        for route in page
    ]
    return list_page(
        request,
        title="Sampling routes",
        intro="Points sampled together, in the order they are sampled: a sampling round "
        "through a room or along a water loop. The samples of a route are logged in one go.",
        noun="routes",
        columns=[
            ("Route", "route", False),
            ("Points", None, True),
            ("Due now", None, True),
            ("State", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "route", "href": reverse("monitoring:route_new")}
        if can(request.user, QUALITY)
        else None,
        empty_body="Quality creates a route for each sampling round and adds its points in "
        "the order they are sampled.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def route_new(request):
    require_role(request.user, QUALITY)
    form = RouteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        route = run(
            form,
            lambda: services.create_route(
                actor=request.user, reason=form.cleaned_data["reason"], **form.values()
            ),
        )
        if route:
            messages.success(request, f"Route {route.code} created. Add its points next.")
            return redirect(route_url(route))
    return form_page(
        request,
        form,
        title="New route",
        crumbs=[
            (SECTION, reverse("monitoring:point_list")),
            ("Routes", reverse("monitoring:route_list")),
            ("New route", None),
        ],
        cancel_url=reverse("monitoring:route_list"),
        submit_label="Create route",
        intro="A route's code, name and description are fixed once created; its points and "
        "their order change while it is in use.",
    )


def _route(pk):
    return get_object_or_404(Route.objects.select_related("created_by", "retired_by"), pk=pk)


def _route_crumbs(route, last=None):
    trail = [
        (SECTION, reverse("monitoring:point_list")),
        ("Routes", reverse("monitoring:route_list")),
    ]
    if last:
        return trail + [(route.code, route_url(route)), (last, None)]
    return trail + [(route.code, None)]


def _loggable(stops):
    """The stops whose point takes a sample now: in use, with approved limits in force."""
    sampled = set(services.sampled_points().values_list("pk", flat=True))
    return [stop for stop in stops if stop.point_id in sampled]


@login_required
def route_detail(request, pk):
    _read(request)
    route = _route(pk)
    today = timezone.localdate()
    stops = list(
        route.stops.select_related("point")
        .annotate(last_taken=Max("point__samples__taken_at"))
        .order_by("position")
    )
    by_point = _stop_standings(stops, today)
    editable = route.retired_at is None and can(request.user, QUALITY)
    rows = []
    for stop in stops:
        point = stop.point
        row = [
            cell(str(stop.position), numeric=True),
            cell(point.code, point_url(point), sub=point.name, identifier=True),
            point.area,
            _due_text(by_point.get(point.pk, []), date_text=display_day)
            or ("Retired" if point.retired_at else ""),
            stamp(stop.last_taken),
        ]
        if editable:
            row.append(cell("Remove", reverse("monitoring:stop_remove", args=[route.pk, stop.pk])))
        rows.append(row)
    columns = [
        ("Order", True),
        ("Point", False),
        ("Area", False, "low"),
        ("Schedules", False),
        ("Last sample", False, "low"),
    ]
    if editable:
        columns.append(("", False))
    due_points = sum(1 for stop in stops if any(s.due for s in by_point.get(stop.point_id, [])))
    actions = []
    if route.retired_at is None:
        if can(request.user, ANALYST) and _loggable(stops):
            actions.append(
                action("Log samples", reverse("monitoring:route_log", args=[route.pk]), True)
            )
        if can(request.user, QUALITY):
            actions.append(
                action(
                    "Add point",
                    reverse("monitoring:stop_add", args=[route.pk]),
                    primary=not stops,
                )
            )
            if len(stops) > 1:
                actions.append(
                    action("Change order", reverse("monitoring:route_order", args=[route.pk]))
                )
            actions.append(
                action(
                    "Retire route",
                    reverse("monitoring:route_retire", args=[route.pk]),
                    more=True,
                )
            )
    seen = False
    for item in actions:
        if item["primary"]:
            item["primary"] = not seen
            seen = True
    notice = None
    if route.retired_at:
        notice = {
            "tone": "neutral",
            "label": "Retired",
            "text": f"Retired {stamp(route.retired_at)}: {route.retire_reason}.",
        }
    elif due_points:
        notice = {
            "tone": "warning",
            "label": "Samples due",
            "text": f"{_count(due_points, 'point')} of this route with a sample due now.",
        }
    return record_page(
        request,
        identifier=route.code,
        title=f"Sampling route {route.code}",
        crumbs=_route_crumbs(route),
        state=route_state(route),
        facts=[
            ("Name", route.name),
            ("Description", cell(route.description, wrap=True)),
            ("Points", str(len(stops))),
            ("Created by", person(route.created_by)),
            ("Created", stamp(route.created_at)),
        ],
        meta=[("Revision", route.revision)],
        actions=actions,
        notice=notice,
        sections=[
            section(
                "Points, in the order sampled",
                columns,
                rows,
                "No point yet.",
            )
        ],
        related=[route],
    )


def _in_use_route(request, pk):
    require_role(request.user, QUALITY)
    route = _route(pk)
    if route.retired_at:
        messages.error(request, f"{route.code} is retired: it no longer changes.")
        return route, redirect(route_url(route))
    return route, None


@login_required
@require_http_methods(["GET", "POST"])
def stop_add(request, pk):
    route, refusal = _in_use_route(request, pk)
    if refusal:
        return refusal
    detail = route_url(route)
    if route.stops.count() >= services.MAX_STOPS:
        messages.error(request, f"A route has at most {services.MAX_STOPS} points.")
        return redirect(detail)
    form = StopForm(request.POST or None, initial={"expected_revision": route.revision})
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        done = run(
            form,
            lambda: services.add_stop(
                actor=request.user,
                route=route,
                point=data["point"],
                position=data["position"],
                expected_revision=data["expected_revision"],
                reason=data["reason"],
            ),
        )
        if done:
            messages.success(request, f"{data['point'].code} added to {route.code}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Add point · {route.code}",
        crumbs=_route_crumbs(route, "Add point"),
        cancel_url=detail,
        submit_label="Add point",
        intro="A point is on a route once; it can be on several routes.",
        facts=[("Route", str(route)), ("Points", ", ".join(services.route_order(route)))],
    )


@login_required
@require_http_methods(["GET", "POST"])
def stop_remove(request, pk, stop_pk):
    route, refusal = _in_use_route(request, pk)
    if refusal:
        return refusal
    stop = get_object_or_404(Stop.objects.select_related("point", "route"), pk=stop_pk, route=route)
    detail = route_url(route)
    form = ReasonForm(request.POST or None, initial={"expected_revision": route.revision})
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: services.remove_stop(
                actor=request.user,
                stop=stop,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(request, f"{stop.point.code} removed from {route.code}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Remove point · {stop.point.code}",
        crumbs=_route_crumbs(route, "Remove point"),
        cancel_url=detail,
        submit_label="Remove point",
        intro="The point leaves the route; the point, its schedules and its samples are unchanged.",
        facts=[("Route", str(route)), ("Point", str(stop.point)), ("Place", str(stop.position))],
    )


@login_required
@require_http_methods(["GET", "POST"])
def route_order(request, pk):
    route, refusal = _in_use_route(request, pk)
    if refusal:
        return refusal
    detail = route_url(route)
    stops = list(route.stops.select_related("point").order_by("position"))
    if len(stops) < 2:
        messages.error(request, f"{route.code} has fewer than two points: nothing to order.")
        return redirect(detail)
    form = OrderForm(
        request.POST or None, stops=stops, initial={"expected_revision": route.revision}
    )
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: services.reorder_route(
                actor=request.user,
                route=route,
                expected_revision=form.cleaned_data["expected_revision"],
                places=form.places(),
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(request, f"New order of {route.code} saved.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Change order · {route.code}",
        crumbs=_route_crumbs(route, "Change order"),
        cancel_url=detail,
        submit_label="Change order",
        intro="Give each point its place: 1 is sampled first. A point you move lands on the "
        "place you give it; the others close up around it.",
        facts=[("Route", str(route))],
    )


@login_required
@require_http_methods(["GET", "POST"])
def route_retire(request, pk):
    route, refusal = _in_use_route(request, pk)
    if refusal:
        return refusal
    detail = route_url(route)
    form = ReasonForm(request.POST or None, initial={"expected_revision": route.revision})
    if request.method == "POST" and form.is_valid():
        done = run(
            form,
            lambda: services.retire_route(
                actor=request.user,
                route=route,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(request, f"{route.code} retired.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Retire route · {route.code}",
        crumbs=_route_crumbs(route, "Retire route"),
        cancel_url=detail,
        submit_label="Retire route",
        submit_tone="danger",
        intro="A retired route no longer changes and its samples are no longer logged through "
        "it. Its points, their schedules and samples are unchanged. Retirement cannot be "
        "undone.",
        facts=[("Route", str(route)), ("Points", ", ".join(services.route_order(route)))],
    )


@login_required
@require_http_methods(["GET", "POST"])
def route_log(request, pk):
    require_role(request.user, ANALYST)
    route = _route(pk)
    detail = route_url(route)
    if route.retired_at:
        messages.error(request, f"{route.code} is retired.")
        return redirect(detail)
    today = timezone.localdate()
    stops = _loggable(route.stops.select_related("point").order_by("position"))
    if not stops:
        messages.error(request, f"No point of {route.code} takes a sample now.")
        return redirect(detail)
    by_point = _stop_standings(stops, today)
    due = Counter(
        s.schedule.occupancy for stop in stops for s in by_point.get(stop.point_id, []) if s.due
    )
    occupancy = request.GET.get("occupancy", "")
    if occupancy not in Occupancy.values:
        occupancy = due.most_common(1)[0][0] if due else default_occupancy(stops[0].point)
    any_due = any(
        s.due and s.schedule.occupancy == occupancy
        for stop in stops
        for s in by_point.get(stop.point_id, [])
    )
    rows = []
    for stop in stops:
        standings = by_point.get(stop.point_id, [])
        checked = (
            any(s.due and s.schedule.occupancy == occupancy for s in standings) if any_due else True
        )
        rows.append((stop, _due_text(standings) or "No schedule in use.", checked))
    form = RouteLogForm(
        request.POST or None,
        rows=rows,
        initial={
            "taken_by": request.user.pk,
            "taken_at": timezone.localtime().replace(second=0, microsecond=0),
            "occupancy": occupancy,
        },
    )
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        samples = run(
            form,
            lambda: services.log_route(
                actor=request.user,
                route=route,
                entries=form.entries(),
                taken_by=data["taken_by"],
                occupancy=data["occupancy"],
                note=data["note"],
            ),
        )
        if samples:
            messages.success(
                request,
                f"{_count(len(samples), 'sample')} logged on {route.code}: "
                + ", ".join(s.identifier for s in samples)
                + ".",
            )
            return redirect(detail)
    skipped = route.stops.count() - len(stops)
    return form_page(
        request,
        form,
        title=f"Log samples · {route.code}",
        crumbs=_route_crumbs(route, "Log samples"),
        cancel_url=detail,
        submit_label="Log samples",
        audit_note=ENTRY_NOTE,
        intro="Tick each point sampled, in the route's order; the points with a sample due in "
        "the chosen state are ticked for you. Each is logged as its own sample, judged by its "
        "point's limits in force when it was taken. If any is refused, none is logged."
        + (
            f" {_count(skipped, 'point')} of the route, retired or without approved limits, "
            "cannot be sampled and is not listed."
            if skipped
            else ""
        ),
    )
