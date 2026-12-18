"""Planning pages (HTTP only; the rules are in ``planning.services``)."""

from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Count, F, Max, Q, Window
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from analytical import holding
from analytical.models import AnalyticalTest
from analytical.views import mark_supplier_results
from core import grids
from core.exports import csv_stream
from core.grids import Column
from core.people import person
from core.services import require_role
from laboratory.eligibility import equipment_queryset, equipment_status
from laboratory.models import Equipment
from laboratory.ui import cell, section_tabs, status

from . import figures as figure_rules
from . import period_measures, services
from . import reminders as reminder_list
from .display import display_number
from .forms import (
    DEFAULT_WINDOW,
    EARLIEST,
    CalibrationFiguresForm,
    DecidedLotsForm,
    FigureFilterForm,
    InvestigationFiguresForm,
    OOSResultsForm,
    PeriodForm,
    PlanForm,
    ReminderFilterForm,
    ReviewedFilterForm,
    TakeForm,
    TargetForm,
    ThresholdForm,
    WorkFilterForm,
)
from .models import Plan, Target, Threshold, Waiting, Work

TITLE = "Planning"
WORK_LIST = "planning:work_list"


def access(user):
    require_role(user, *services.READ_ROLES)


def roles(user):
    return set(user.groups.values_list("name", flat=True))


def planning_tabs(request):
    """The section's tabs, without the figures for a reader who may not open them."""
    tabs = section_tabs(request)
    if can_read_figures(request.user):
        return tabs
    hidden = {reverse("planning:figures"), reverse("planning:reviewed")}
    return [tab for tab in tabs if tab["url"] not in hidden]


def crumbs(*pairs):
    return [(TITLE, reverse(WORK_LIST)), *pairs]


def plan_of(test):
    """The test's plan, or None when nobody has planned it yet."""
    try:
        return test.plan
    except Plan.DoesNotExist:
        return None


# --- Work list -------------------------------------------------------------------------------

SORTS = {
    "due": [F("due").asc(nulls_last=True), "created_at"],
    "-due": [F("due").desc(nulls_last=True), "-created_at"],
    "test": ["pk"],
    "-test": ["-pk"],
    "assigned": ["created_at"],
    "-assigned": ["-created_at"],
}


def work_columns(can_plan):
    columns = [
        Column("test", "Test", asc="test", desc="-test", locked=True),
        Column("due", "Due", asc="due", desc="-due"),
        Column("status", "Status"),
        Column("lot", "Lot"),
        Column("code", "Code", priority="low"),
        Column("analyst", "Analyst"),
        Column("instrument", "Instrument", priority="medium"),
        Column("assigned", "Assigned", asc="assigned", desc="-assigned", priority="low"),
    ]
    if can_plan:
        columns.insert(0, Column("select", "Select", locked=True, label_hidden=True))
    return columns


def planned_instruments():
    """Equipment some open test is planned on: the choices of the Instrument filter."""
    ids = Plan.objects.filter(test__state__in=services.PLANNABLE, equipment__isnull=False).values(
        "equipment"
    )
    return Equipment.objects.filter(pk__in=ids).order_by("asset_id")


def filter_work(tests, data, user, today, now=None):
    """The work list's rows for its filters (``data``: the form's cleaned data): the queryset
    the list pages and the dashboards count."""
    query = data.get("q", "").strip()
    if query:
        tests = tests.filter(
            Q(lot__number__icontains=query)
            | Q(sample__reference__icontains=query)
            | Q(pull__study__identifier__icontains=query)
            | Q(pull__study__lot__number__icontains=query)
            | Q(reassessment__lot__number__icontains=query)
            | Q(cleaning_sample__reference__icontains=query)
            | Q(test_code__icontains=query)
        )
    if data.get("due"):
        tests = services.due_filter(tests, data["due"], today)
    match data.get("analyst"):
        case "me":
            tests = tests.filter(plan__analyst=user)
        case "none":
            tests = tests.filter(Q(plan__isnull=True) | Q(plan__analyst__isnull=True))
        case "" | None:
            pass
        case analyst:
            tests = tests.filter(plan__analyst_id=int(analyst))
    match data.get("equipment"):
        case "none":
            tests = tests.filter(Q(plan__isnull=True) | Q(plan__equipment__isnull=True))
        case "" | None:
            pass
        case equipment:
            tests = tests.filter(plan__equipment_id=int(equipment))
    if data.get("state"):
        tests = tests.filter(state=data["state"])
    if data.get("work"):
        tests = tests.filter(services.WORK_SUBJECT[data["work"]])
    if data.get("holding") == services.HOLDING_SOON:
        tests = services.holding_filter(tests, now or timezone.now())
    return tests


@login_required
@require_http_methods(["GET"])
def work_list(request):
    access(request.user)
    today = timezone.localdate()
    user_roles = roles(request.user)
    can_plan = bool(user_roles & set(services.PLANNERS))
    can_take = bool(user_roles & set(services.TAKERS))
    filters = WorkFilterForm(
        request.GET if request.GET else None, instruments=planned_instruments()
    )
    data = filters.cleaned_data if filters.is_bound and filters.is_valid() else {}
    invalid = filters.is_bound and not filters.is_valid()
    tests = filter_work(services.open_work(), data, request.user, today)
    sort = request.GET.get("sort", "due")
    if sort not in SORTS:
        sort = "due"
    page = grids.paginate(request, tests.order_by(*SORTS[sort], "pk"))
    mark_supplier_results(page)
    # The sample's holding time of each test whose method version states one: shown while
    # testing has not started, and when it started late and quality has not accepted that.
    held = holding.for_tests(page)
    rows = []
    for test in page:
        plan = plan_of(test)
        found = held.get(test.pk)
        held_status = None
        if found is not None and (not found.started or (found.late and found.acceptance is None)):
            held_status = found.status(test.state)
        label, tone = services.due_status(test.due, today)
        take = None
        if can_take and test.state == "open" and (plan is None or plan.analyst_id is None):
            take = TakeForm(
                auto_id=False,
                initial={
                    "expected_revision": plan.revision if plan else 0,
                    "next": request.get_full_path(),
                },
            )
        rows.append(
            {
                "test": test,
                "due": test.due,
                "due_label": label,
                "due_tone": tone,
                "from_target": test.due is not None and (plan is None or plan.due_on is None),
                "analyst": plan.analyst if plan else None,
                "equipment": plan.equipment if plan else None,
                "take": take,
                "held": held_status,
            }
        )
    filtered = bool(data) and any(data.values())
    return render(
        request,
        "planning/work_list.html",
        {
            "page_title": "Work list",
            "tabs": planning_tabs(request),
            "columns": work_columns(can_plan),
            "sort": sort,
            "page_obj": page,
            "rows": rows,
            "filters": filters,
            "query": data.get("q", "") if data else request.GET.get("q", ""),
            "filter_fields": [field for field in filters if field.name not in ("q",)],
            "inline_fields": [filters["due"], filters["analyst"], filters["state"]],
            "more_fields": [filters["equipment"], filters["work"], filters["holding"]],
            "more_open": any(filters[name].value() for name in ("equipment", "work", "holding")),
            "filtered": filtered or invalid,
            "invalid": filters.errors if invalid else None,
            "can_plan": can_plan,
            "today": today,
        },
    )


# --- Plan ------------------------------------------------------------------------------------


def _selected_ids(values):
    ids = []
    for value in values:
        try:
            ids.append(int(value))
        except TypeError, ValueError:
            continue
    return sorted(set(ids))


def _plan_rows(tests, today):
    """The selected tests as the plan page shows them: due, analyst and instrument now."""
    annotated = services.with_due(
        AnalyticalTest.objects.filter(pk__in=[t.pk for t in tests]).select_related(
            "lot",
            "sample",
            "pull__study__lot",
            "pull__timepoint__condition",
            "reassessment__lot",
            "cleaning_sample__verification__version__plan",
            "plan__analyst",
            "plan__equipment",
        )
    ).order_by("pk")
    rows = []
    for test in annotated:
        plan = plan_of(test)
        label, tone = services.due_status(test.due, today)
        rows.append(
            {
                "test": test,
                "due": test.due,
                "due_label": label,
                "due_tone": tone,
                "analyst": plan.analyst if plan else None,
                "equipment": plan.equipment if plan else None,
            }
        )
    return rows


@login_required
@require_http_methods(["GET", "POST"])
def plan(request):
    access(request.user)
    require_role(request.user, *services.PLANNERS)
    today = timezone.localdate()
    cancel_url = reverse(WORK_LIST)
    tests, refusal = [], ""
    if request.method == "POST":
        form = PlanForm(request.POST)
        try:
            selected = services.parse_token(request.POST.get("token", ""))
            tests = list(AnalyticalTest.objects.filter(pk__in=selected).order_by("pk"))
        except ValidationError as exc:
            refusal = "; ".join(exc.messages)
        if form.is_valid() and not refusal:
            try:
                changed = services.plan_tests(
                    actor=request.user,
                    token=form.cleaned_data["token"],
                    reason=form.cleaned_data["reason"],
                    **form.changes(),
                )
            except ValidationError as exc:
                form.add_error(None, "; ".join(exc.messages))
            else:
                count = len(changed)
                messages.success(request, f"Planned {count} test{'s' if count != 1 else ''}.")
                return redirect(cancel_url)
    else:
        ids = _selected_ids(request.GET.getlist("test"))
        try:
            if not ids:
                raise ValidationError("Select the tests to plan on the work list first.")
            if len(ids) > services.MAX_SELECTED:
                raise ValidationError(f"Plan at most {services.MAX_SELECTED} tests at once.")
            tests = services.plannable(ids)
        except ValidationError as exc:
            refusal = "; ".join(exc.messages)
        form = PlanForm(initial={"token": services.selection_token(tests)} if tests else None)
    count = len(tests)
    return render(
        request,
        "planning/plan.html",
        {
            "page_title": "Plan selected tests",
            "crumbs": crumbs(("Plan selected tests", "")),
            "form": form,
            "rows": _plan_rows(tests, today) if tests and not refusal else [],
            "count": count,
            "refusal": refusal,
            "cancel_url": cancel_url,
        },
        status=422 if request.method == "POST" else (409 if refusal else 200),
    )


@login_required
@require_POST
def take(request, pk):
    access(request.user)
    require_role(request.user, *services.TAKERS)
    test = get_object_or_404(AnalyticalTest, pk=pk)
    form = TakeForm(request.POST)
    back = reverse(WORK_LIST)
    if form.is_valid():
        target = form.cleaned_data["next"]
        if target.startswith(back) and url_has_allowed_host_and_scheme(
            target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            back = target
        try:
            services.take_test(
                actor=request.user,
                test=test,
                expected_revision=form.cleaned_data["expected_revision"],
            )
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        else:
            messages.success(request, f"{test.label} is assigned to you.")
    else:
        messages.error(request, "The page was not readable. Open the work list again.")
    return redirect(back)


# --- Workload --------------------------------------------------------------------------------


def _work_url(**params):
    query = "&".join(f"{key}={value}" for key, value in params.items() if value != "")
    return reverse(WORK_LIST) + (f"?{query}" if query else "")


def _counts(today):
    """Aggregates matching the work list's due filters (services.due_filter)."""
    soon = today + timedelta(days=services.SOON_DAYS)
    return {
        "total": Count("pk"),
        "overdue": Count("pk", filter=Q(due__lt=today)),
        "today": Count("pk", filter=Q(due=today)),
        "soon": Count("pk", filter=Q(due__gt=today, due__lte=soon)),
        "none": Count("pk", filter=Q(due__isnull=True)),
    }


@login_required
@require_http_methods(["GET"])
def workload(request):
    access(request.user)
    today = timezone.localdate()
    work = services.open_work()
    open_tests = work.filter(state=AnalyticalTest.State.OPEN)
    # Each count is the count of the list it opens (the same filters as the work list).
    queues = [
        (label, services.due_filter(work, key, today).count(), tone, _work_url(due=key))
        for key, label, tone in (
            ("overdue", "Overdue", "danger"),
            ("today", "Due today", "warning"),
            ("week", f"Due in the next {services.SOON_DAYS} days", "warning"),
            ("none", "No due date", "info"),
        )
    ]
    queues += [
        (
            "Open, no analyst assigned",
            open_tests.filter(Q(plan__isnull=True) | Q(plan__analyst__isnull=True)).count(),
            "info",
            _work_url(analyst="none", state="open"),
        ),
        (
            "Awaiting review",
            work.filter(state=AnalyticalTest.State.SUBMITTED).count(),
            "info",
            _work_url(state="submitted"),
        ),
    ]
    by_analyst = {
        row["plan__analyst"]: row
        for row in open_tests.values("plan__analyst").annotate(**_counts(today))
    }
    analyst_rows = []
    for user in services.assignable(by_analyst):
        counts = by_analyst.get(user.pk, {})
        analyst_rows.append(_load_row(person(user), str(user.pk), counts))
    analyst_rows.append(_load_row("Not assigned", "none", by_analyst.get(None, {})))
    by_instrument = {
        row["plan__equipment"]: row
        for row in open_tests.filter(plan__equipment__isnull=False)
        .values("plan__equipment")
        .annotate(**_counts(today), latest=Max("due"))
    }
    instrument_rows = []
    equipment = equipment_queryset(today).filter(pk__in=by_instrument).order_by("asset_id")
    for item in equipment:
        counts = by_instrument[item.pk]
        label, tone, key = equipment_status(item, today)
        latest = counts["latest"]
        check = ""
        if key in ("out_of_service", "unfit", "overdue", "check_required"):
            check = (label, "danger" if key != "unfit" else "warning")
        elif latest and item.last_due and item.last_due < latest:
            check = ("Calibration runs out before planned work", "warning")
        instrument_rows.append(
            {
                "asset": cell(
                    item.asset_id,
                    reverse("laboratory:equipment_detail", args=[item.pk]),
                    sub=item.description,
                    identifier=True,
                ),
                "fitness": status(label, tone),
                "calibration_due": item.last_due,
                "latest": latest,
                "check": check,
                **_count_links(str(item.pk), counts, key="equipment"),
            }
        )
    return render(
        request,
        "planning/workload.html",
        {
            "page_title": "Workload",
            "tabs": planning_tabs(request),
            "queues": [
                {"label": label, "count": count, "tone": tone if count else "neutral", "href": href}
                for label, count, tone, href in queues
            ],
            "analyst_rows": analyst_rows,
            "instrument_rows": instrument_rows,
            "soon_days": services.SOON_DAYS,
        },
    )


def _count_links(value, counts, key="analyst"):
    def link(due=""):
        return _work_url(**{key: value, "state": "open", "due": due})

    return {
        "total": (counts.get("total", 0), link()),
        "overdue": (counts.get("overdue", 0), link("overdue")),
        "today": (counts.get("today", 0), link("today")),
        "soon": (counts.get("soon", 0), link("week")),
        "none": (counts.get("none", 0), link("none")),
    }


def _load_row(name, value, counts):
    return {"name": name, **_count_links(value, counts)}


# --- Reminders -------------------------------------------------------------------------------

REMINDER_COLUMNS = (
    Column("reminder", "Reminder", locked=True),
    Column("date", "Date"),
    Column("kind", "Kind"),
    Column("status", "Status"),
)


@login_required
@require_http_methods(["GET"])
def reminders(request):
    access(request.user)
    today = timezone.localdate()
    kinds = reminder_list.shown_kinds(request.user)
    filters = ReminderFilterForm(request.GET if request.GET else None, kinds=kinds)
    data = filters.cleaned_data if filters.is_bound and filters.is_valid() else {}
    invalid = filters.is_bound and not filters.is_valid()
    within = data.get("within")
    if within in (None, ""):  # 0 (today) is a window of its own
        within = DEFAULT_WINDOW
    kind = data.get("kind", "")
    found = reminder_list.reminders(today, within, kind, user=request.user)
    page = grids.paginate(request, found)
    expired = reminder_list.expired_reagents(today).count() if kind in ("", "reagent") else 0
    return render(
        request,
        "planning/reminders.html",
        {
            "page_title": "Reminders",
            "tabs": planning_tabs(request),
            "columns": REMINDER_COLUMNS,
            "page_obj": page,
            "filters": filters,
            "filtered": bool(kind) or within != DEFAULT_WINDOW or invalid,
            "invalid": filters.errors if invalid else None,
            "within": within,
            "until": today + timedelta(days=within),
            "today": today,
            "expired": expired,
        },
    )


# --- Turnaround targets ----------------------------------------------------------------------

TARGET_COLUMNS = (
    Column("set", "Set", locked=True),
    Column("work", "Work"),
    Column("target", "Target"),
    Column("by", "Set by"),
    Column("reason", "Reason", priority="low"),
)
THRESHOLD_COLUMNS = (
    Column("set", "Set", locked=True),
    Column("queue", "Queue"),
    Column("threshold", "Threshold"),
    Column("by", "Set by"),
    Column("reason", "Reason", priority="low"),
)


@login_required
@require_http_methods(["GET"])
def targets(request):
    access(request.user)
    current = services.current_targets()
    thresholds = services.current_thresholds()
    history = grids.paginate(
        request, Target.objects.select_related("set_by").order_by("-set_at", "-id")
    )
    return render(
        request,
        "planning/targets.html",
        {
            "page_title": "Targets and thresholds",
            "tabs": planning_tabs(request),
            "current": [(label, current[work]) for work, label in Work.choices],
            "columns": TARGET_COLUMNS,
            "page_obj": history,
            "thresholds": [(label, thresholds[queue]) for queue, label in Waiting.choices],
            "threshold_columns": THRESHOLD_COLUMNS,
            # Its own ?thresholds-page= and ?thresholds-per_page=: paging one history keeps the
            # other where it is.
            "threshold_history": grids.paginate(
                request,
                Threshold.objects.select_related("set_by").order_by("-set_at", "-id"),
                prefix="thresholds",
            ),
            "can_change": bool(roles(request.user) & set(services.TARGET_SETTERS)),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def targets_change(request):
    access(request.user)
    require_role(request.user, *services.TARGET_SETTERS)
    current = services.current_targets()
    form = TargetForm(request.POST or None, current=current)
    if request.method == "POST" and form.is_valid():
        try:
            services.set_targets(
                actor=request.user,
                days=form.days(),
                expected=form.expected_targets(),
                reason=form.cleaned_data["reason"],
            )
        except ValidationError as exc:
            form.add_error(None, "; ".join(exc.messages))
        else:
            messages.success(request, "The turnaround targets are changed.")
            return redirect("planning:targets")
    return render(
        request,
        "planning/targets_change.html",
        {
            "page_title": "Change targets",
            "crumbs": crumbs(
                ("Targets and thresholds", reverse("planning:targets")), ("Change targets", "")
            ),
            "form": form,
            "cancel_url": reverse("planning:targets"),
        },
        status=422 if request.method == "POST" else 200,
    )


@login_required
@require_http_methods(["GET", "POST"])
def thresholds_change(request):
    access(request.user)
    require_role(request.user, *services.TARGET_SETTERS)
    current = services.current_thresholds()
    form = ThresholdForm(request.POST or None, current=current)
    if request.method == "POST" and form.is_valid():
        try:
            services.set_thresholds(
                actor=request.user,
                days=form.days(),
                expected=form.expected_thresholds(),
                reason=form.cleaned_data["reason"],
            )
        except ValidationError as exc:
            form.add_error(None, "; ".join(exc.messages))
        else:
            messages.success(request, "The attention thresholds are changed.")
            return redirect("planning:targets")
    return render(
        request,
        "planning/thresholds_change.html",
        {
            "page_title": "Change thresholds",
            "crumbs": crumbs(
                ("Targets and thresholds", reverse("planning:targets")),
                ("Change thresholds", ""),
            ),
            "form": form,
            "cancel_url": reverse("planning:targets"),
        },
        status=422 if request.method == "POST" else 200,
    )


# --- Figures ---------------------------------------------------------------------------------

REVIEWED = "planning:reviewed"


def period_query(request, today):
    """The page's query with the default period filled in when it names none, so the From and
    To fields show the dates the figures cover."""
    data = request.GET.copy()
    if not data.get("start") and not data.get("end"):
        start, end = figure_rules.default_period(today)
        data["start"], data["end"] = start.isoformat(), end.isoformat()
    return data


def access_figures(user):
    require_role(user, *services.FIGURE_READERS)


def can_read_figures(user):
    return bool(roles(user) & set(services.FIGURE_READERS))


def _reviewed_url(**params):
    query = urlencode({key: value for key, value in params.items() if value not in ("", None)})
    return reverse(REVIEWED) + (f"?{query}" if query else "")


# Each figure that counts tests, with the Reviewed tests filter that lists exactly those tests.
COUNTS = {
    "reviewed": {},
    "on_time": {"timeliness": figure_rules.ON_TIME},
    "late": {"timeliness": figure_rules.LATE},
    "no_due": {"timeliness": figure_rules.NO_DUE},
    "first_time": {"first_time": figure_rules.FIRST_TIME},
    "returned": {"first_time": figure_rules.RETURNED_KEY},
    "corrected": {"first_time": figure_rules.CORRECTED_KEY},
    "repeat": {"first_time": figure_rules.REPEAT_KEY},
    "oos": {"result": "oos"},
    "invalidated": {"result": "invalidated"},
}


def _links(figures, params):
    """{figure: (count, URL of the Reviewed tests list showing those tests)}."""
    return {key: (figures[key], _reviewed_url(**params, **extra)) for key, extra in COUNTS.items()}


def _percent(part, whole):
    value = figure_rules.share(part, whole)
    return "" if value is None else f"{value}%"


def _summary(figures, params):
    """The rows of the In the period table: (label, count, link, share in words)."""
    links = _links(figures, params)
    reviewed, with_due, oos = figures["reviewed"], figures["with_due"], figures["oos"]

    def of(key, whole, noun):
        return f"{_percent(figures[key], whole)} of {display_number(whole)} {noun}" if whole else ""

    rows = [
        ("reviewed", "Reviewed", ""),
        ("on_time", "Reviewed on time", of("on_time", with_due, "with a due date")),
        ("late", "Reviewed late", of("late", with_due, "with a due date")),
        ("no_due", "No due date", ""),
        ("first_time", "Right first time", of("first_time", reviewed, "reviewed")),
        ("returned", "Returned for correction", ""),
        ("corrected", "A reading corrected", ""),
        ("repeat", "A repeat, or repeated", ""),
        ("oos", "Out of specification", ""),
        (
            "invalidated",
            "Invalidated after investigation",
            of("invalidated", oos, "out of specification"),
        ),
    ]
    return [
        {"label": label, "count": links[key][0], "href": links[key][1], "share": share}
        for key, label, share in rows
    ]


def _group_rows(rows, group, start, end, params):
    people = {}
    if group == "analyst":
        ids = [row["key"] for row in rows if row["key"] is not None]
        people = {user.pk: user for user in get_user_model().objects.filter(pk__in=ids)}
    shown = []
    for row in rows:
        key = row["key"]
        scope = dict(params)
        match group:
            case "work":
                name = figure_rules.WORK_LABELS.get(key, key)
                scope["work"] = key
            case "material" | "method":
                name = key if key else "—"
                scope[group] = key or ""
            case "analyst":
                name = person(people[key]) if key in people else "No analyst recorded"
                scope["analyst"] = key if key is not None else "none"
            case "month":
                first = timezone.localtime(key).date() if hasattr(key, "tzinfo") else key
                first = first.replace(day=1)
                last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
                name = first.strftime("%B %Y")
                scope["start"] = max(start, first).isoformat()
                scope["end"] = min(end, last).isoformat()
        links = _links(row, scope)
        shown.append(
            {
                "name": name,
                "median": row["median"],
                "ninth": row["ninth"],
                "on_time_share": _percent(row["on_time"], row["with_due"]),
                "first_time_share": _percent(row["first_time"], row["reviewed"]),
                **links,
            }
        )
    return shown


@login_required
@require_http_methods(["GET"])
def figures(request):
    access_figures(request.user)
    today = timezone.localdate()
    form = FigureFilterForm(period_query(request, today))
    invalid = not form.is_valid()
    data = form.cleaned_data if form.is_bound and not invalid else {}
    start, end = form.period(today)
    group = data.get("by") or "work"
    work = data.get("work") or ""
    params = {"start": start.isoformat(), "end": end.isoformat(), "work": work}
    totals, summary, group_rows = None, [], []
    if not invalid:
        tests = figure_rules.filter_reviewed(
            figure_rules.reviewed_tests(start, end), {"work": work}
        )
        rows = figure_rules.rows_of(tests, group)
        totals = figure_rules.measure(rows)
        if totals["reviewed"]:
            summary = _summary(totals, params)
            group_rows = _group_rows(figure_rules.grouped(rows, group), group, start, end, params)
    default_start, default_end = figure_rules.default_period(today)
    on_time_share = figure_rules.reviewed_on_time_share(totals) if totals is not None else None
    return render(
        request,
        "planning/figures.html",
        {
            "page_title": "Figures",
            "tabs": planning_tabs(request),
            "filters": form,
            "inline_fields": [form["start"], form["end"], form["by"]],
            "more_fields": [form["work"]],
            "active": bool(work) or group != "work" or (start, end) != (default_start, default_end),
            "invalid": form.errors if invalid else None,
            "start": start,
            "end": end,
            "totals": totals,
            "summary": summary,
            "on_time_share": "" if on_time_share is None else f"{on_time_share}%",
            "first_time_share": _percent(totals["first_time"], totals["reviewed"])
            if summary
            else "",
            "group_label": dict(figure_rules.GROUPS)[group],
            "group_title": "By " + dict(figure_rules.GROUPS)[group].lower(),
            "group_rows": group_rows,
            "list_url": _reviewed_url(**params),
        },
    )


REVIEWED_SORTS = {
    "-reviewed": ["-reviewed_on", "-reviewed_at"],
    "reviewed": ["reviewed_on", "reviewed_at"],
    "-turnaround": [F("turnaround").desc(nulls_last=True), "-reviewed_at"],
    "turnaround": [F("turnaround").asc(nulls_last=True), "reviewed_at"],
    "test": ["pk"],
    "-test": ["-pk"],
}

REVIEWED_COLUMNS = (
    Column("test", "Test", asc="test", desc="-test", locked=True),
    Column("reviewed", "Reviewed", asc="reviewed", desc="-reviewed"),
    Column("turnaround", "Turnaround", asc="turnaround", desc="-turnaround"),
    Column("due", "Due date"),
    Column("first_time", "First time"),
    Column("lot", "Lot"),
    Column("material", "Material", priority="low"),
    Column("method", "Method", priority="medium"),
    Column("analyst", "Analyst"),
    Column("result", "Result", priority="low"),
)


def search_reviewed(tests, query):
    if not query:
        return tests
    return tests.filter(
        Q(lot__number__icontains=query)
        | Q(sample__reference__icontains=query)
        | Q(pull__study__identifier__icontains=query)
        | Q(pull__study__lot__number__icontains=query)
        | Q(reassessment__lot__number__icontains=query)
        | Q(cleaning_sample__reference__icontains=query)
        | Q(test_code__icontains=query)
        | Q(material__icontains=query)
    )


def _days(n):
    return f"{display_number(n)} day{'s' if n != 1 else ''}"


def _timeliness(test):
    """(label, tone) of how a reviewed test kept its due date."""
    if test.due is None:
        return "No due date", "neutral"
    late = (test.reviewed_on - test.due).days
    if late > 0:
        return f"Late by {_days(late)}", "danger"
    return "On time", "success"


def _first_time(test, repeated_by):
    """What kept a reviewed test from being right first time, in words ([] when it was)."""
    reasons = []
    if test.returns:
        reasons.append(
            "Returned" if test.returns == 1 else f"Returned {display_number(test.returns)} times"
        )
    if test.corrections:
        reasons.append(
            "1 reading corrected"
            if test.corrections == 1
            else f"{display_number(test.corrections)} readings corrected"
        )
    if test.is_repeat:
        reasons.append(f"{test.get_kind_display()} of T-{test.parent_id}")
    if test.pk in repeated_by:
        reasons.append("Repeated by " + ", ".join(f"T-{pk}" for pk in repeated_by[test.pk]))
    elif test.repeated:
        reasons.append("Repeated")
    return reasons


def _repeated_by(tests):
    found = {}
    children = AnalyticalTest.objects.filter(
        parent_id__in=[t.pk for t in tests], kind__in=figure_rules.REPEAT_KINDS
    ).order_by("pk")
    for parent, child in children.values_list("parent_id", "pk"):
        found.setdefault(parent, []).append(child)
    return found


CSV_HEADER = [
    "Test",
    "Test code",
    "Kind",
    "Work",
    "Lot",
    "Material",
    "Method",
    "Method revision",
    "Analyst",
    "Assigned on",
    "Due on",
    "Due from",
    "Reviewed at",
    "Reviewed on",
    "Turnaround days",
    "Due date kept",
    "Returns",
    "Corrected readings",
    "Repeat of",
    "Repeated by",
    "Right first time",
    "Conforms",
    "Invalidated after investigation",
]


def _csv_lines(tests):
    """The CSV rows of ``tests``, read in chunks so a long period is never held at once."""
    yield CSV_HEADER
    timeliness = dict(figure_rules.TIMELINESS)
    for chunk in _chunks(tests, 500):
        repeated_by = _repeated_by(chunk)
        for test in chunk:
            plan = plan_of(test)
            due_from = "planner" if plan and plan.due_on else ("target" if test.due else "")
            if test.demo_review_on is not None:
                due_from = "synthetic scenario"
            yield [
                test.label,
                test.test_code,
                test.get_kind_display(),
                figure_rules.WORK_LABELS.get(test.work, test.work),
                test.subject_number,
                test.material,
                test.method,
                test.requirement.get("method", {}).get("revision", ""),
                test.submitted_by.get_username() if test.submitted_by else "",
                test.assigned_on.isoformat(),
                test.due.isoformat() if test.due else "",
                due_from,
                timezone.localtime(test.reviewed_at).isoformat(),
                test.reviewed_on.isoformat(),
                test.turnaround,
                timeliness[test.timeliness],
                test.returns,
                test.corrections,
                f"T-{test.parent_id}" if test.is_repeat else "",
                " ".join(f"T-{pk}" for pk in repeated_by.get(test.pk, [])),
                "yes" if test.first_time else "no",
                {True: "yes", False: "no"}.get(test.conforms, ""),
                "yes" if test.invalidated else "no",
            ]


def _csv(tests, start, end):
    response = StreamingHttpResponse(
        csv_stream(_csv_lines(tests)), content_type="text/csv; charset=utf-8"
    )
    response["Content-Disposition"] = (
        f'attachment; filename="reviewed-tests-{start.isoformat()}-{end.isoformat()}.csv"'
    )
    return response


def _chunks(queryset, size):
    chunk = []
    for item in queryset.iterator(chunk_size=size):
        chunk.append(item)
        if len(chunk) == size:
            yield chunk
            chunk = []
    if chunk:
        yield chunk


@login_required
@require_http_methods(["GET"])
def reviewed(request):
    access_figures(request.user)
    today = timezone.localdate()
    query = period_query(request, today)
    period = PeriodForm(query)
    start, end = period.period(today)
    in_period = figure_rules.reviewed_tests(start, end)
    options = figure_rules.filter_options(in_period) if period.is_valid() else None
    form = ReviewedFilterForm(query, options=options)
    invalid = not form.is_valid()
    data = form.cleaned_data if not invalid else {}
    if invalid:
        tests = in_period.none()
    else:
        tests = figure_rules.filter_reviewed(in_period, data)
        tests = search_reviewed(tests, data.get("q", "").strip())
    sort = request.GET.get("sort", "-reviewed")
    if sort not in REVIEWED_SORTS:
        sort = "-reviewed"
    tests = tests.order_by(*REVIEWED_SORTS[sort], "pk")
    if request.GET.get("export") == "csv" and not invalid:
        return _csv(tests, start, end)
    page = grids.paginate(request, tests)
    repeated_by = _repeated_by(list(page))
    rows = []
    for test in page:
        plan = plan_of(test)
        label, tone = _timeliness(test)
        rows.append(
            {
                "test": test,
                "timeliness": label,
                "tone": tone,
                "from_target": test.demo_review_on is None
                and test.due is not None
                and (plan is None or plan.due_on is None),
                "reasons": _first_time(test, repeated_by),
                "turnaround": _days(test.turnaround),
            }
        )
    default_start, default_end = figure_rules.default_period(today)
    others = {key: value for key, value in data.items() if key not in ("start", "end")}
    filtered = any(others.values()) or (start, end) != (default_start, default_end)
    return render(
        request,
        "planning/reviewed.html",
        {
            "page_title": "Reviewed tests",
            "tabs": planning_tabs(request),
            "columns": REVIEWED_COLUMNS,
            "sort": sort,
            "page_obj": page,
            "rows": rows,
            "filters": form,
            "query": data.get("q", "") if data else request.GET.get("q", ""),
            "inline_fields": [form["start"], form["end"], form["first_time"]],
            "more_fields": [
                form["timeliness"],
                form["work"],
                form["material"],
                form["method"],
                form["analyst"],
                form["result"],
            ],
            "more_open": any(
                data.get(key)
                for key in ("timeliness", "work", "material", "method", "analyst", "result")
            ),
            "filtered": filtered or invalid,
            "invalid": form.errors if invalid else None,
            "start": start,
            "end": end,
            "figures_url": reverse("planning:figures")
            + "?"
            + urlencode({"start": start.isoformat(), "end": end.isoformat()}),
        },
    )


# --- Lots and investigations ---------------------------------------------------------------

QUALITY_FIGURES = "planning:quality_figures"
DECIDED_LOTS = "planning:decided_lots"
OOS_RESULTS = "planning:oos_results"
INVESTIGATIONS = "planning:investigation_figures"
CALIBRATIONS = "planning:calibration_figures"

QUALITY_ROWS = (
    ("Lots decided", "decided", DECIDED_LOTS, {}),
    ("Released", "released", DECIDED_LOTS, {"decision": "released"}),
    ("Rejected", "rejected", DECIDED_LOTS, {"decision": "rejected"}),
    ("Released share", "released_share", None, {}),
    ("Median lot QC time", "median", None, {}),
    ("9 in 10 lots decided within", "ninth", None, {}),
    ("Out-of-specification results", "oos", OOS_RESULTS, {}),
    ("Invalidated", "invalidated", OOS_RESULTS, {"outcome": "invalidated"}),
    ("Confirmed", "confirmed", OOS_RESULTS, {"outcome": "confirmed"}),
    ("Under investigation", "open", OOS_RESULTS, {"outcome": "open"}),
    ("Invalidated share of concluded results", "invalidated_share", None, {}),
    ("Investigations concluded", "concluded", INVESTIGATIONS, {}),
    ("Confirmed at conclusion", "case_confirmed", INVESTIGATIONS, {"result": "confirmed"}),
    ("Invalidated at conclusion", "case_invalidated", INVESTIGATIONS, {"result": "invalidated"}),
    ("Median time to conclusion", "case_median", None, {}),
    ("9 in 10 investigations concluded within", "case_ninth", None, {}),
    ("Open beyond the threshold at period end", "beyond", INVESTIGATIONS, {"result": "beyond"}),
    ("Calibration deadlines", "calibrations", CALIBRATIONS, {}),
    ("Deadlines met", "calibrated", CALIBRATIONS, {"result": "on_time"}),
    ("Deadlines missed", "missed", CALIBRATIONS, {"result": "missed"}),
    ("Share of deadlines met", "calibration_share", None, {}),
)


def _period_url(name, start, end, **filters):
    return reverse(name) + "?" + urlencode({"start": start, "end": end, **filters})


def _quality_rows(periods, *, monthly=False):
    rows = []
    for label, key, target, filters in QUALITY_ROWS:
        cells = []
        for period in periods:
            value = period["measures"][key]
            if value is not None and key.endswith("_share"):
                value = f"{value}%"
            cells.append(
                {
                    "value": value,
                    "period": period["label"],
                    "future_end": period["measures"]["future_end"],
                    "threshold": period["measures"]["threshold"]
                    if key == "beyond" and value is not None
                    else None,
                    "url": _period_url(target, period["start"], period["end"], **filters)
                    if target and value is not None
                    else "",
                }
            )
        rows.append(
            {
                "key": key,
                "label": label,
                "cells": cells,
                "days": key in ("median", "ninth", "case_median", "case_ninth"),
                "chart": period_measures.monthly_line(label, key, periods) if monthly else None,
            }
        )
    return rows


@login_required
@require_http_methods(["GET"])
def quality_figures(request):
    access_figures(request.user)
    today = timezone.localdate()
    form = PeriodForm(period_query(request, today))
    start, end = form.period(today)
    periods, months = [], []
    if form.is_valid():
        current, previous, *months = period_measures.period_measures(start, end)
        current["label"], previous["label"] = "Selected period", "Previous period"
        periods = [current, previous]
        for month in months:
            month["label"] = month["start"].strftime("%Y-%m")
    return render(
        request,
        "planning/quality_figures.html",
        {
            "page_title": "Lots and investigations",
            "tabs": planning_tabs(request),
            "inline_fields": [form["start"], form["end"]],
            "invalid": form.errors,
            "active": bool(form.errors) or (start, end) != figure_rules.default_period(today),
            "periods": periods,
            "summary": _quality_rows(periods),
            "months": months,
            "monthly_rows": _quality_rows(months, monthly=True) if months else [],
            "has_demo": any(period["measures"]["has_demo"] for period in periods + months),
        },
    )


DECIDED_COLUMNS = (
    Column("lot", "Lot", asc="record", desc="-record", locked=True),
    Column("decision", "Decision"),
    Column("dated", "Decision day", asc="day", desc="-day"),
    Column("receipt", "Receipt day"),
    Column("qc_days", "QC time (days)", asc="time", desc="-time", css="text-end"),
)
OOS_COLUMNS = (
    Column("test", "Test", asc="record", desc="-record", locked=True),
    Column("outcome", "Investigation outcome"),
    Column("dated", "Submission day", asc="day", desc="-day"),
    Column("lot", "Lot"),
    Column("work", "Work", priority="low"),
)


def _quality_list(request, *, lots):
    access_figures(request.user)
    today = timezone.localdate()
    form_class = DecidedLotsForm if lots else OOSResultsForm
    form = form_class(period_query(request, today))
    start, end = form.period(today)
    records = (
        figure_rules.decided_lots(start, end) if lots else figure_rules.oos_results(start, end)
    )
    key = "decision" if lots else "outcome"
    choice = form.cleaned_data.get(key) if form.is_valid() else ""
    if form.errors:
        records = records.none()
    elif choice and lots:
        records = records.filter(state=choice)
    elif choice:
        records = records.filter(oos_outcome="" if choice == "open" else choice)

    sorts = {"day": "figure_on", "record": "number" if lots else "pk"}
    if lots:
        sorts["time"] = "qc_days"
    else:
        records = records.select_related(
            "lot",
            "pull__study__lot",
            "reassessment__lot",
            "cleaning_sample__verification__version__plan",
        )
    return _records_page(
        request,
        form,
        records,
        key,
        sorts,
        DECIDED_COLUMNS if lots else OOS_COLUMNS,
        "Decided lots" if lots else "Out-of-specification results",
        "decided_lots" if lots else "oos_results",
    )


def _figure_page(request, records):
    """Read the first page and its total together, evaluating the evidence filters once.

    Later or malformed page requests use the shared fallback to the last available page.
    The range gives the shared paginator the size without materializing the rest of the rows.
    """
    if request.GET.get("page", "1") != "1":
        return grids.paginate(request, records)
    rows = list(records.annotate(total_rows=Window(Count("*")))[: grids.page_size(request)])
    page = grids.paginate(request, range(rows[0].total_rows if rows else 0))
    page.object_list = rows
    return page


def _records_page(request, form, records, key, sorts, columns, title, name):
    today = timezone.localdate()
    start, end = form.period(today)
    choice = form.cleaned_data.get(key) if form.is_valid() else ""
    sort = request.GET.get("sort", "-day")
    if sort.removeprefix("-") not in sorts:
        sort = "-day"
    field = sorts[sort.removeprefix("-")]
    order = "-" + field if sort.startswith("-") else field
    records = records.order_by(order, "pk")
    tabs = planning_tabs(request)
    for tab in tabs:
        if tab["url"] == reverse(QUALITY_FIGURES):
            tab["current"] = True

    return render(
        request,
        "planning/quality_figure_records.html",
        {
            "page_title": title,
            "tabs": tabs,
            "columns": columns,
            "grid": f"planning.{name}",
            "inline_fields": [form["start"], form["end"], form[key]],
            "invalid": form.errors,
            "filtered": bool(choice or form.errors)
            or (start, end) != figure_rules.default_period(today),
            "start": start,
            "end": end,
            "page_obj": _figure_page(request, records),
            "sort": sort,
            "record_type": name,
            "beyond": choice == "beyond",
            "outcome_labels": dict(figure_rules.OOS_OUTCOMES),
            "figures_url": _period_url(QUALITY_FIGURES, start, end)
            if start >= EARLIEST
            else reverse(QUALITY_FIGURES),
            "figures_link_label": "Lots and investigations for this period"
            if start >= EARLIEST
            else "Lots and investigations",
        },
    )


@login_required
@require_http_methods(["GET"])
def decided_lots(request):
    return _quality_list(request, lots=True)


@login_required
@require_http_methods(["GET"])
def oos_results(request):
    return _quality_list(request, lots=False)


INVESTIGATION_COLUMNS = (
    Column("record", "Investigation", asc="record", desc="-record", locked=True),
    Column("result", "At period end"),
    Column("opened", "Opened", asc="opened", desc="-opened"),
    Column("day", "Concluded", asc="day", desc="-day"),
)
CALIBRATION_COLUMNS = (
    Column("equipment", "Equipment", asc="record", desc="-record", locked=True),
    Column("result", "Deadline"),
    Column("performed", "Calibrated", asc="performed", desc="-performed"),
    Column("day", "Last valid day", asc="day", desc="-day"),
    Column("basis", "How the deadline was met"),
)


@login_required
@require_http_methods(["GET"])
def investigation_figures(request):
    access_figures(request.user)
    today = timezone.localdate()
    form = InvestigationFiguresForm(period_query(request, today))
    start, end = form.period(today)
    result = form.cleaned_data.get("result") if form.is_valid() else ""
    records = period_measures.investigation_records(start, end, result)
    return _records_page(
        request,
        form,
        records.none() if form.errors else records,
        "result",
        {"day": "figure_on", "record": "pk", "opened": "opened_on"},
        INVESTIGATION_COLUMNS,
        "Investigations in the figures",
        "investigation_figures",
    )


@login_required
@require_http_methods(["GET"])
def calibration_figures(request):
    access_figures(request.user)
    today = timezone.localdate()
    form = CalibrationFiguresForm(period_query(request, today))
    start, end = form.period(today)
    result = form.cleaned_data.get("result") if form.is_valid() else ""
    records = period_measures.calibration_records(start, end, result)
    return _records_page(
        request,
        form,
        records.none() if form.errors else records,
        "result",
        {"day": "figure_on", "record": "equipment__asset_id", "performed": "performed_at"},
        CALIBRATION_COLUMNS,
        "Calibration deadlines",
        "calibration_figures",
    )
