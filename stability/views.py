from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import (
    DateField,
    DurationField,
    Exists,
    ExpressionWrapper,
    F,
    OuterRef,
    Q,
    Value,
)
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from analytical import isolate_views, sample_use, sample_use_views
from analytical import isolates as test_isolates
from analytical import services as analytical
from analytical.contracts import parse_requirement, resolve_pull
from analytical.models import AnalyticalTest
from catalog.units import plain
from catalog.web import can as active_with
from core.display import display_day
from core.services import require_role
from laboratory.ui import (
    access,
    action,
    calendar_day,
    calendar_period,
    cell,
    critical,
    day,
    external_link,
    form_page,
    label_action,
    list_page,
    make_filter,
    paginate,
    person,
    record_page,
    refused,
    roles_of,
    run_form,
    section,
    section_tabs,
    sign_page,
    status,
    when,
)

from . import (
    excursions,
    gates,
    programme_views,
    report_views,
    reserves,
    services,
    shelf_life_views,
    testing,
)
from .evidence import (
    CONFORMS,
    FAILS,
    has_tests,
    pull_results,
    sample_evidence,
    study_results,
    testing_in_progress,
)
from .forms import (
    AnchorForm,
    CloseStudyForm,
    ConditionForm,
    EvidenceForm,
    HoldForm,
    ObligationForm,
    ProtocolForm,
    PullForm,
    PullTestsForm,
    ReasonForm,
    ReserveForm,
    SigningForm,
    StudyForm,
    TimepointForm,
    WithdrawProtocolForm,
)
from .models import (
    Hold,
    Protocol,
    Pull,
    ReserveSample,
    RetentionObligation,
    StabilityReport,
    StorageLocation,
    Study,
)
from .programme import programme

HOME = "Stability and retention"


def crumbs(*pairs):
    return [(HOME, reverse("stability:overview")), *pairs]


def can(user, *roles):
    return bool(roles_of(user) & set(roles))


# The pull list's filter labels (PULL_STATUS), so a pill reads like the filter that finds it.
PULL_LABELS = {"due": "Due now", "pulled": "Awaiting acceptance"}


def _pull_tone(pull, today):
    if pull.state in (Pull.State.SCHEDULED, Pull.State.PULLED) and (
        pull.study.state != Study.State.ACTIVE
    ):
        # A closed study's pulls take no more work (stability.services.close_study): not due,
        # not awaiting acceptance; the row names the study's state instead.
        return pull.study.get_state_display(), "neutral"
    timing, label = pull.timing(today)
    tone = {"overdue": "danger", "due": "warning", "upcoming": "neutral"}.get(timing)
    if tone is None:
        tone = {"pulled": "progress", "accepted": "success", "missed": "danger"}[pull.state]
    label = PULL_LABELS.get(timing, PULL_LABELS.get(pull.state, label))
    if pull.outcome == FAILS:
        # Accepted means the pull and its results were reviewed, not that the results conform.
        return "Accepted · acceptance criteria not met", "danger"
    if pull.outcome == CONFORMS:
        return "Accepted · meets acceptance criteria", "success"
    return label, tone


def _with_windows(queryset):
    day_length = Value(timedelta(days=1), output_field=DurationField())
    span = ExpressionWrapper(F("timepoint__window_days") * day_length, output_field=DurationField())
    return queryset.annotate(
        opens=ExpressionWrapper(F("due_date") - span, output_field=DateField()),
        closes=ExpressionWrapper(F("due_date") + span, output_field=DateField()),
    )


def _pull_filter(queryset, key, today):
    """The pulls of one status filter. Work statuses (overdue, due, upcoming, awaiting
    acceptance) cover active studies only: a closed study's pulls take no more work. The pull
    list, the stability overview and the dashboard all count through here."""
    queryset = _with_windows(queryset)
    active = Q(study__state=Study.State.ACTIVE)
    scheduled = Q(state=Pull.State.SCHEDULED) & active
    match key:
        case "overdue":
            return queryset.filter(scheduled, closes__lt=today)
        case "due":
            return queryset.filter(scheduled, opens__lte=today, closes__gte=today)
        case "upcoming":
            return queryset.filter(scheduled, opens__gt=today)
        case "pulled":
            return queryset.filter(active, state=key)
        case "accepted" | "missed":
            return queryset.filter(state=key)
        case "fails":
            return queryset.filter(state=Pull.State.ACCEPTED, outcome=FAILS)
    return queryset


def pulls_to_accept(user, queryset=None):
    """The pulls awaiting acceptance (``_pull_filter(queryset, "pulled", today)``: pulled, study
    active) that ``user`` may accept, annotated with ``waiting_since``: the pull's ``pulled_on``,
    a date (a pull records the day it was pulled, not a time).

    Mirrors ``stability.services.accept_pull``: permission "reviewer" on an active account, and
    ``user.pk not in pull_author_ids(pull)`` (the puller, every recorder of its evidence, the
    linked sample's creator, every data, investigation or isolate author of the sample's tests
    or of the pull's own tests). ``pull_author_ids`` walks the audit trail and related records,
    so the allowed pks are computed in Python by calling it for each awaiting pull (pulls
    awaiting acceptance are few by nature). Refusals that apply to everyone (an excursion
    awaiting review, testing not complete) are not applied: such a pull still awaits acceptance.
    Without the role the result is empty."""
    queryset = Pull.objects.all() if queryset is None else queryset
    if not (user.pk and user.is_active and user.groups.filter(name="reviewer").exists()):
        return queryset.none()
    awaiting = _pull_filter(queryset, "pulled", timezone.localdate())
    allowed = [pull.pk for pull in awaiting if user.pk not in services.pull_author_ids(pull)]
    return awaiting.filter(pk__in=allowed).annotate(waiting_since=F("pulled_on"))


# --- Overview --------------------------------------------------------------------------------


@login_required
def overview(request):
    access(request.user)
    today = timezone.localdate()
    lines = programme(today).lines
    pulls = Pull.objects.all()  # the pull list's base: each count is its filter's rows
    link = reverse("stability:pull_list")
    queues = [
        (
            "Yearly enrolment due",
            sum(1 for line in lines if line.outstanding),
            "danger" if any(line.status == "Overdue" for line in lines) else "warning",
            reverse("planning:reminders") + "?kind=enrolment",
        ),
        (
            "Pulls overdue",
            _pull_filter(pulls, "overdue", today).count(),
            "danger",
            f"{link}?status=overdue",
        ),
        (
            "Pulls due now",
            _pull_filter(pulls, "due", today).count(),
            "warning",
            f"{link}?status=due",
        ),
        (
            "Pulls awaiting acceptance",
            _pull_filter(pulls, "pulled", today).count(),
            "info",
            f"{link}?status=pulled",
        ),
        (
            "Pulls outside acceptance criteria",
            _pull_filter(pulls, "fails", today).count(),
            "danger",
            f"{link}?status=fails",
        ),
        (
            "Active studies",
            Study.objects.filter(state="active").count(),
            "neutral",
            reverse("stability:study_list") + "?status=active",
        ),
        (
            "Protocols awaiting approval",
            Protocol.objects.filter(state="draft").count(),
            "info",
            reverse("stability:protocol_list") + "?status=draft",
        ),
        (
            "Shelf-life evaluations in draft",
            shelf_life_views.drafts_count(),
            "info",
            reverse("stability:shelf_life_list") + "?status=draft",
        ),
        (
            "Reports awaiting signature",
            StabilityReport.objects.filter(state="awaiting").count(),
            "info",
            reverse("stability:report_list") + "?status=awaiting",
        ),
        (
            "Active holds",
            Hold.objects.filter(state="active").count(),
            "hold",
            reverse("stability:hold_list") + "?status=active",
        ),
        (
            "Retention anchors not yet known",
            _reserve_filter(ReserveSample.objects.all(), "anchor").count(),
            "warning",
            reverse("stability:reserve_list") + "?status=anchor",
        ),
        (
            "Reserves below minimum quantity",
            _reserve_filter(ReserveSample.objects.all(), "below").count(),
            "warning",
            reverse("stability:reserve_list") + "?status=below",
        ),
        (
            "Reserve examinations due",
            _reserve_filter(ReserveSample.objects.all(), "examination", today).count(),
            "warning",
            reverse("stability:reserve_list") + "?status=examination",
        ),
    ]
    return render(
        request,
        "stability/overview.html",
        {
            "page_title": "Stability and retention",
            "lines": lines,
            "tabs": section_tabs(request),
            "intro": "Protocol-driven pulls, reserve samples, retention obligations and holds. "
            "A pull is tested in the system against the acceptance criteria of its protocol, "
            "or linked to an external stability system where one is used.",
            "queues": [
                {"label": label, "count": count, "tone": tone if count else "neutral", "href": href}
                for label, count, tone, href in queues
            ],
        },
    )


# --- Protocols -------------------------------------------------------------------------------

PROTOCOL_STATUS = [
    ("draft", "Draft"),
    ("mine", "Awaiting my approval"),
    ("approved", "Approved"),
    ("superseded", "Superseded"),
    ("withdrawn", "Withdrawn"),
]


def _protocol_state(protocol):
    tone = {
        "draft": "progress",
        "approved": "success",
        "superseded": "neutral",
        "withdrawn": "neutral",
    }[protocol.state]
    return status(protocol.get_state_display(), tone)


def protocols_to_approve(user, queryset=None):
    """The protocols of ``queryset`` (all by default) awaiting approval that ``user`` may
    approve, annotated with ``waiting_since`` (a datetime: when the draft was created,
    ``Protocol.created_at``).

    The person rule of ``services.approve_protocol`` (permission ``quality``): the protocol is a
    draft and "The protocol author cannot approve it" (``author``). Refusals that apply to
    everyone (no conditions or timepoints, changed content, specification problems) are not
    applied: the draft still waits. None for an inactive account or one without the quality
    role."""
    queryset = Protocol.objects.all() if queryset is None else queryset
    if not active_with(user, "quality"):
        return queryset.none()
    return (
        queryset.filter(state=Protocol.State.DRAFT)
        .exclude(author=user.pk)
        .annotate(waiting_since=F("created_at"))
    )


@login_required
def protocol_list(request):
    access(request.user)
    form, data = make_filter(request, PROTOCOL_STATUS)
    queryset = Protocol.objects.all()
    if data.get("q"):
        q = data["q"]
        queryset = queryset.filter(
            Q(code__icontains=q) | Q(title__icontains=q) | Q(product__icontains=q)
        )
    if data.get("status") == "mine":
        queryset = protocols_to_approve(request.user, queryset)
    elif data.get("status"):
        queryset = queryset.filter(state=data["status"])
    page, sort, descending = paginate(
        request,
        queryset,
        {"code": ["code", "version"], "product": ["product"], "created": ["created_at"]},
        "code",
    )
    rows = [
        [
            cell(
                p.identifier,
                reverse("stability:protocol_detail", args=[p.pk]),
                sub=p.title,
                identifier=True,
            ),
            p.product,
            _protocol_state(p),
            calendar_day(timezone.localdate(p.approved_at)) if p.approved_at else "",
        ]
        for p in page
    ]
    return list_page(
        request,
        title="Stability protocols",
        intro="Approved, product-specific protocols. Conditions and schedules come from the "
        "approved protocol, never from a universal default.",
        noun="protocols",
        columns=[
            ("Protocol", "code", False),
            ("Product", "product", False),
            ("State", None, False),
            ("Approved", "created", False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "protocol", "href": reverse("stability:protocol_new")}
        if can(request.user, *services.AUTHORS)
        else None,
        empty_body="Draft a protocol, add its conditions and timepoints, then have a "
        "different quality signer approve it.",
    )


@login_required
def protocol_new(request):
    require_role(request.user, *services.AUTHORS)
    form = ProtocolForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        protocol, _ = run_form(
            request,
            form,
            lambda: services.create_protocol(actor=request.user, **form.cleaned_data),
        )
        if protocol:
            messages.success(request, "Draft protocol created. Add conditions and timepoints.")
            return redirect("stability:protocol_detail", pk=protocol.pk)
    return form_page(
        request,
        form,
        title="New protocol",
        crumbs=crumbs(("Protocols", reverse("stability:protocol_list")), ("New protocol", None)),
        submit="Create draft",
        cancel_url=reverse("stability:protocol_list"),
        intro="Creates the next version of the code. Approved versions are frozen.",
    )


@login_required
def protocol_detail(request, pk):
    access(request.user)
    p = get_object_or_404(
        Protocol.objects.select_related("author", "specification__material", "material"), pk=pk
    )
    user = request.user
    conditions = list(p.conditions.all())
    timepoints = list(p.timepoints.select_related("condition"))
    draft = p.state == Protocol.State.DRAFT
    version, criteria = testing.criteria_now(p)
    problems = [row["problem"] for row in criteria if row["problem"]]
    notice = None
    if problems and p.state in (Protocol.State.DRAFT, Protocol.State.APPROVED):
        consequence = (
            "The protocol cannot be approved until this is resolved in the specification."
            if draft
            else "Tests cannot be assigned to its pulls until this is resolved in the "
            "specification."
        )
        notice = {
            "tone": "warning",
            "label": "Criteria incomplete",
            "text": f"{' '.join(dict.fromkeys(problems))} {consequence}",
        }
    own_draft = draft and p.author_id == user.pk and can(user, *services.AUTHORS)
    actions = [
        # Offered only when approving would be accepted (testing.protocol_problems, as on the
        # approval page); the Criteria incomplete notice says why otherwise.
        action("Approve", reverse("stability:protocol_approve", args=[p.pk]), True)
        if draft
        and p.author_id != user.pk
        and can(user, "quality")
        and timepoints
        and not testing.protocol_problems(p)
        else None,
        action("Add condition", reverse("stability:condition_new", args=[p.pk]))
        if own_draft
        else None,
        action("Add timepoint", reverse("stability:timepoint_new", args=[p.pk]))
        if own_draft and conditions
        else None,
        action("Withdraw draft", reverse("stability:protocol_withdraw", args=[p.pk]), danger=True)
        if draft
        and can(user, *services.AUTHORS)
        and (p.author_id == user.pk or can(user, "quality"))
        else None,
        action("Start study", reverse("stability:study_new") + f"?protocol={p.pk}")
        if p.state == Protocol.State.APPROVED and can(user, *services.AUTHORS)
        else None,
        *report_views.protocol_actions(user, p),
    ]
    return record_page(
        request,
        identifier=p.identifier,
        title=p.title,
        crumbs=crumbs(("Protocols", reverse("stability:protocol_list")), (p.identifier, None)),
        state=_protocol_state(p),
        facts=[
            ("Product", p.product),
            *programme_views.rule_facts(p),
            (
                "Protocol document",
                external_link(p.document_url, p.document_ref)
                if p.document_url
                else cell(p.document_ref, code=True),
            ),
            (
                "Test profile revision",
                cell(p.test_profile_ref, code=True) if p.test_profile_ref else "",
            ),
            ("Acceptance criteria", _specification_cell(p)),
            ("Basis", p.basis),
            ("Author", person(p.author)),
            *([("Approved", when(p.approved_at))] if p.approved_at else []),
            ("Content digest", cell(p.content_digest[:12], code=True) if p.content_digest else ""),
            *([] if draft else [("Summary review", report_views.summary_fact(p))]),
        ],
        meta=[("Record revision", p.revision)],
        actions=actions,
        notice=notice,
        sections=[
            *programme_views.protocol_sections(p, user),
            section(
                "Storage conditions",
                [
                    ("Condition", False),
                    ("Setpoint", False),
                    ("Temperature (°C)", True),
                    ("Humidity (%)", True),
                ],
                [
                    [
                        c.label,
                        c.setpoint,
                        cell("" if c.temperature_c is None else c.temperature_c, numeric=True),
                        cell("" if c.humidity_pct is None else c.humidity_pct, numeric=True),
                    ]
                    for c in conditions
                ],
                "No conditions yet. Add the approved storage conditions.",
            ),
            section(
                "Timepoints",
                [
                    ("Condition", False),
                    ("Timepoint", False),
                    ("Day", True),
                    ("Window (± days)", True),
                    ("Tests", False),
                ],
                [
                    [
                        t.condition.label,
                        t.label,
                        cell(t.interval_days, numeric=True),
                        cell(t.window_days, numeric=True),
                        ", ".join(t.test_codes),
                    ]
                    for t in timepoints
                ],
                "No timepoints yet.",
            ),
            *(
                [
                    section(
                        "Acceptance criteria in force",
                        [
                            ("Test", False),
                            ("Name", False),
                            ("Acceptance criterion", False),
                            ("Method", False),
                        ],
                        [
                            [
                                row["code"],
                                row["name"],
                                status(row["problem"], "warning")
                                if row["problem"]
                                else row["acceptance"],
                                row["method"],
                            ]
                            for row in criteria
                        ],
                        "Add timepoints to see the acceptance criterion of each test.",
                        note=(
                            f"As {p.specification.code} v{version.version} states them now. "
                            if version
                            else ""
                        )
                        + "Each pull's tests freeze the version in force when they are "
                        "assigned, so a later version of the specification applies to "
                        "later pulls.",
                    )
                ]
                if p.specification_id
                else []
            ),
            *([] if draft else [report_views.protocol_section(p)]),
        ],
        related=[p],
    )


def _specification_cell(protocol):
    specification = protocol.specification
    if specification is None:
        return "Not in the system: pulls link a sample or external evidence"
    return cell(
        f"{specification.code} · {specification.title} ({specification.material.code}, "
        f"{specification.get_stage_display()}, scope {specification.scope})",
        reverse("catalog:specification", args=[specification.pk]),
    )


@login_required
def condition_new(request, pk):
    require_role(request.user, *services.AUTHORS)
    protocol = get_object_or_404(Protocol, pk=pk)
    form = ConditionForm(request.POST or None)
    detail = reverse("stability:protocol_detail", args=[pk])
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.add_condition(
                actor=request.user, protocol=protocol, **form.cleaned_data
            ),
        )
        if done:
            messages.success(request, "Condition added to the draft protocol.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Add condition · {protocol.identifier}",
        crumbs=crumbs(
            ("Protocols", reverse("stability:protocol_list")),
            (protocol.identifier, detail),
            ("Add condition", None),
        ),
        submit="Add condition",
        cancel_url=detail,
    )


@login_required
def timepoint_new(request, pk):
    require_role(request.user, *services.AUTHORS)
    protocol = get_object_or_404(Protocol, pk=pk)
    form = TimepointForm(request.POST or None, protocol=protocol)
    detail = reverse("stability:protocol_detail", args=[pk])
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.add_timepoint(
                actor=request.user, protocol=protocol, **form.cleaned_data
            ),
        )
        if done:
            messages.success(request, "Timepoint added to the draft protocol.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Add timepoint · {protocol.identifier}",
        crumbs=crumbs(
            ("Protocols", reverse("stability:protocol_list")),
            (protocol.identifier, detail),
            ("Add timepoint", None),
        ),
        submit="Add timepoint",
        cancel_url=detail,
    )


@login_required
def protocol_approve(request, pk):
    require_role(request.user, "quality")
    p = get_object_or_404(Protocol, pk=pk)
    denial = ""
    if p.author_id == request.user.pk:
        denial = "You authored this protocol, so you cannot approve it."
    elif p.state != Protocol.State.DRAFT:
        denial = "Only a draft protocol can be approved."
    elif problems := testing.protocol_problems(p):
        denial = " ".join(problems)
    version, _ = testing.criteria_now(p)
    form = SigningForm(request.POST or None, initial={"expected_revision": p.revision})
    detail = reverse("stability:protocol_detail", args=[p.pk])
    return sign_page(
        request,
        form,
        title=f"Approve {p.identifier}",
        identifier=p.identifier,
        meaning="approved",
        meaning_text="You approve the complete protocol, including any yearly enrolment rule, "
        "its conditions, timepoints and tests, "
        "and the specification that states their acceptance criteria where one is named. "
        "Earlier approved versions of this code are superseded.",
        button="Sign and approve",
        facts=[
            ("Product", p.product),
            *programme_views.rule_facts(p),
            ("Conditions", p.conditions.count()),
            ("Timepoints", p.timepoints.count()),
            (
                "Acceptance criteria",
                (
                    f"{p.specification.code}, v{version.version} in force now"
                    if version
                    else f"{p.specification.code}, no version in force"
                )
                if p.specification_id
                else "Not in the system",
            ),
            ("Author", str(p.author)),
            ("Content digest", p.content_digest[:12]),
        ],
        revision=p.revision,
        cancel_url=detail,
        run=lambda d: services.approve_protocol(
            actor=request.user,
            pin=d["pin"],
            protocol=p,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
        ),
        success="Protocol approved.",
        success_url=detail,
        denial=denial,
        crumbs=crumbs(
            ("Protocols", reverse("stability:protocol_list")),
            (p.identifier, detail),
            ("Approve", None),
        ),
    )


@login_required
def protocol_withdraw(request, pk):
    require_role(request.user, *services.AUTHORS)
    p = get_object_or_404(Protocol, pk=pk)
    detail = reverse("stability:protocol_detail", args=[p.pk])
    if p.state != Protocol.State.DRAFT:
        messages.warning(request, "Only a draft protocol can be withdrawn.")
        return redirect(detail)
    if p.author_id != request.user.pk and not can(request.user, "quality"):
        raise PermissionDenied("Only the draft's author or a quality person withdraws it.")
    form = WithdrawProtocolForm(request.POST or None, initial={"expected_revision": p.revision})
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.withdraw_protocol(
                actor=request.user,
                protocol=p,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(
                request, f"{p.identifier} withdrawn. The next version of {p.code} can be drafted."
            )
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Withdraw {p.identifier}",
        crumbs=crumbs(
            ("Protocols", reverse("stability:protocol_list")),
            (p.identifier, detail),
            ("Withdraw draft", None),
        ),
        submit="Withdraw draft",
        cancel_url=detail,
        intro="A withdrawn draft is never approved and keeps its content in the record. The "
        "next version of the code can then be drafted, for example to name another "
        "specification or to correct a time point.",
    )


# --- Studies ---------------------------------------------------------------------------------

STUDY_STATUS = [("active", "Active"), ("completed", "Completed"), ("terminated", "Terminated")]


def _study_state(study):
    tone = {"active": "progress", "completed": "success", "terminated": "neutral"}[study.state]
    return status(study.get_state_display(), tone)


def _closure(study):
    if not study.packaging:
        return study.container_closure
    note = f"Primary packaging: {study.packaging}"
    if study.additional_reason:
        note += f" · Additional study: {study.get_additional_reason_display()}"
    # The usual clipped sub-line can hide the entire additional-study reason.
    return format_html(
        '{}<small class="d-block vr-muted">{}</small>', study.container_closure, note
    )


@login_required
def study_list(request):
    access(request.user)
    form, data = make_filter(request, STUDY_STATUS)
    queryset = Study.objects.select_related("protocol", "lot")
    if data.get("q"):
        q = data["q"]
        queryset = queryset.filter(
            Q(identifier__icontains=q)
            | Q(lot__number__icontains=q)
            | Q(protocol__product__icontains=q)
        )
    if data.get("status"):
        queryset = queryset.filter(state=data["status"])
    page, sort, descending = paginate(
        request,
        queryset,
        {"identifier": ["identifier"], "start": ["start_date"], "lot": ["lot__number"]},
        "-start",
    )
    rows = [
        [
            cell(
                s.identifier,
                reverse("stability:study_detail", args=[s.pk]),
                sub=s.protocol.identifier,
                identifier=True,
            ),
            cell(
                s.lot.number,
                reverse("quality:lot_detail", args=[s.lot_id]),
                sub=s.protocol.product,
                identifier=True,
            ),
            _closure(s),
            calendar_day(s.start_date),
            _study_state(s),
        ]
        for s in page
    ]
    return list_page(
        request,
        title="Stability studies",
        intro="Yearly programmes allow repeat studies of a lot. Other protocols allow one study "
        "per lot and container closure.",
        noun="studies",
        columns=[
            ("Study", "identifier", False),
            ("Lot", "lot", False),
            ("Container closure", None, False),
            ("Time zero", "start", False),
            ("State", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "study", "href": reverse("stability:study_new")}
        if can(request.user, *services.AUTHORS)
        else None,
        empty_body="Start a study on an approved protocol to schedule its pulls.",
    )


@login_required
def study_new(request):
    require_role(request.user, *services.AUTHORS)
    initial = {}
    if request.method == "GET":
        for key in ("protocol", "lot", "packaging"):
            if key in request.GET:
                initial[key] = request.GET[key]
    form = StudyForm(request.POST if request.method == "POST" else None, initial=initial)
    if request.method == "POST" and form.is_valid():
        study, _ = run_form(
            request,
            form,
            lambda: services.start_study(actor=request.user, **form.cleaned_data),
        )
        if study:
            messages.success(request, "Study started; pulls are scheduled from time zero.")
            return redirect("stability:study_detail", pk=study.pk)
    return form_page(
        request,
        form,
        title="New study",
        crumbs=crumbs(("Studies", reverse("stability:study_list")), ("New study", None)),
        submit="Start study",
        cancel_url=reverse("stability:study_list"),
        intro="Creates a pull for every timepoint of the approved protocol revision.",
    )


def _pull_row(pull, user, today):
    label, tone = _pull_tone(pull, today)
    active = pull.study.state == Study.State.ACTIVE
    links = []
    if pull.state == "scheduled" and active and can(user, "analyst"):
        links.append(("Record pull", reverse("stability:pull_record", args=[pull.pk])))
    if (
        pull.state == "scheduled"
        and can(user, *services.AUTHORS)
        and services.missed_refusal(pull) is None  # what marking it missed checks
    ):
        links.append(("Mark missed", reverse("stability:pull_missed", args=[pull.pk])))
    # Where nothing is open to this person now, the next step is named, muted, not offered.
    waiting = {"scheduled": "Record pull", "pulled": "Accept pull"}.get(pull.state, "")
    return [
        cell(pull.timepoint.__str__(), reverse("stability:pull_detail", args=[pull.pk])),
        calendar_day(pull.due_date),
        calendar_period(*pull.window),
        status(label, tone),
        cell(", ".join(pull.timepoint.test_codes)),
        person(pull.pulled_by),
        cell(links[0][0], links[0][1]) if links else cell(waiting, muted=True),
    ]


def _schedule(pulls, today):
    """The study's pulls as a grid: one row per storage condition, one column per time point
    (its label and planned date), each cell the pull's status; None where a condition has no
    pull at that time point."""
    columns = sorted(
        {(p.timepoint.interval_days, p.timepoint.label): p.due_date for p in pulls}.items()
    )
    conditions = {}
    for pull in pulls:
        row = conditions.setdefault(pull.timepoint.condition, {})
        row[(pull.timepoint.interval_days, pull.timepoint.label)] = pull
    rows = []
    for condition, by_column in conditions.items():
        cells = []
        for key, _ in columns:
            pull = by_column.get(key)
            if pull is None:
                cells.append(None)
                continue
            label, tone = _pull_tone(pull, today)
            cells.append(
                {
                    "label": label,
                    "tone": tone,
                    "href": reverse("stability:pull_detail", args=[pull.pk]),
                }
            )
        rows.append({"condition": condition, "cells": cells})
    return {
        "columns": [{"label": label, "date": date} for (_, label), date in columns],
        "rows": rows,
    }


def _next_pull(pulls, today):
    """The earliest scheduled pull as a clock fact: its time point and due date in the pull's
    status tone (Overdue, Due now, Upcoming); blank when none is scheduled."""
    scheduled = [p for p in pulls if p.state == Pull.State.SCHEDULED]
    if not scheduled:
        return ""
    pull = min(scheduled, key=lambda p: (p.due_date, p.pk))
    detail = format_html("{} · due {}", pull.timepoint, calendar_day(pull.due_date))
    label, tone = _pull_tone(pull, today)
    if tone in ("danger", "warning"):  # overdue or due now: the fact that must not hide
        return critical(label, tone, detail)
    return cell(detail, pill=(label, tone))


@login_required
def study_detail(request, pk):
    access(request.user)
    s = get_object_or_404(Study.objects.select_related("protocol", "lot", "created_by"), pk=pk)
    user = request.user
    today = timezone.localdate()
    pulls = list(s.pulls.select_related("study", "timepoint__condition", "pulled_by", "sample"))
    # Closing is the next step only once no pull is still scheduled; until then the next pull
    # is the emphasis and Close study stays a secondary button.
    scheduled = [p for p in pulls if p.state == Pull.State.SCHEDULED]
    first = min(scheduled, key=lambda p: (p.due_date, p.pk)) if scheduled else None
    active = s.state == Study.State.ACTIVE
    actions = [
        # The next pull is the analyst's next step on an active study.
        action("Record pull", reverse("stability:pull_record", args=[first.pk]), True)
        if first and active and can(user, "analyst")
        else None,
        (
            refused(closing)
            if (closing := close_refusal(s))
            else action("Close study", reverse("stability:study_close", args=[s.pk]), not scheduled)
        )
        if active and can(user, "quality") and s.created_by_id != user.pk
        else None,
        shelf_life_views.study_action(user, s),
        report_views.study_action(user, s),
        action(
            "Trend chart",
            reverse("trending:stability_chart_new", args=[s.pk]),
            more=True,
        )
        if can(user, "quality") and s.protocol.specification_id
        else None,
    ]
    from trending.notices import alerts_text, study_trends

    trends, alerts = study_trends(s)
    failing = [p for p in pulls if p.outcome == FAILS]
    notice = None
    if failing:
        notice = {
            "tone": "danger",
            "label": "Criteria not met",
            "text": "Results outside the acceptance criteria were confirmed at "
            + ", ".join(str(p.timepoint) for p in failing)
            + f". The record of lot {s.lot.number} is not changed by a stability result: "
            "whether the lot or other lots need a hold or other action is for quality to "
            "decide.",
        }
    elif alerts:
        notice = {
            "tone": "warning",
            "label": "Out-of-trend alerts",
            "text": "Results of this study raised alerts no evaluation covers yet: "
            + alerts_text(alerts),
        }
    return record_page(
        request,
        identifier=s.identifier,
        schedule=_schedule(pulls, today) if pulls else None,
        title=f"{s.protocol.product} · {s.lot.number}",
        crumbs=crumbs(("Studies", reverse("stability:study_list")), (s.identifier, None)),
        state=_study_state(s),
        facts=[
            ("Next pull", _next_pull(pulls, today)),
            (
                "Lot",
                cell(s.lot.number, reverse("quality:lot_detail", args=[s.lot_id]), identifier=True),
            ),
            (
                "Protocol",
                cell(
                    s.protocol.identifier,
                    reverse("stability:protocol_detail", args=[s.protocol_id]),
                    code=True,
                ),
            ),
            ("Container and closure", s.container_closure),
            *([("Primary packaging", s.packaging)] if s.packaging else []),
            *(
                [("Additional study", s.get_additional_reason_display())]
                if s.additional_reason
                else []
            ),
            ("Lot rule basis at start", cell(s.rule_basis, code=True) if s.rule_basis else ""),
            ("Started by", person(s.created_by)),
            *([("Closed", when(s.closed_at))] if s.closed_at else []),
        ],
        meta=[("Time zero", calendar_day(s.start_date)), ("Record revision", s.revision)],
        actions=actions,
        sections=[
            section(
                "Pulls",
                [
                    ("Timepoint", False),
                    ("Due", False),
                    ("Window", False, "low"),
                    ("Status", False),
                    ("Tests", False, "low"),
                    ("Pulled by", False, "medium"),
                    ("Next", False),
                ],
                [_pull_row(p, user, today) for p in pulls],
                "No pulls scheduled.",
            ),
            *_comparison(pulls),
            *([shelf_life_views.study_section(s)] if s.protocol.specification_id else []),
            *([trends] if s.protocol.specification_id else []),
            report_views.study_section(s),
        ],
        notice=notice,
        related=[s],
    )


def _result_cell(test):
    """One reported result as a status: the value, and in words when it does not conform."""
    text = test.reportable_with_unit or "No result"
    if test.conforms:
        return status(text, "success")
    return status(f"{text} · out of specification", "danger")


def results_order(pulls):
    """(condition, its pulls, their test codes) for each storage condition of a study, in the
    order of the Results sections of its page. Also read by the assistant look-up."""
    by_condition = {}
    for pull in pulls:
        by_condition.setdefault(pull.timepoint.condition, []).append(pull)
    order = []
    for condition, members in by_condition.items():
        members.sort(key=lambda p: (p.timepoint.interval_days, p.pk))
        codes = []
        for pull in members:
            codes += [code for code in pull.timepoint.test_codes if code not in codes]
        order.append((condition, members, codes))
    return order


def no_result(pull, row):
    """(text, tone) of a results cell that has no reported result to show, or None when it has
    one. ``row`` is the test code's row of ``study_results``, None for a pull without tests of
    its own. Also read by the assistant look-up."""
    if row is None or not row["lineage"]:
        return _untested(pull)
    if row["tests"]:
        return None
    if row["outcome"] == FAILS and any(test.state == "not_completed" for test in row["lineage"]):
        # Readings outside the criterion on a test that could not be completed, confirmed by its
        # investigation: there is no reported result to show.
        return "Fails · test not completed", "danger"
    if row.get("not_judged"):
        # Mass variation whose assay failed: no assay result A can count for it.
        return "Not judged · assay failed", "neutral"
    if pull.state == Pull.State.MISSED:
        return "Missed", "neutral"
    return "In testing", "progress"


def _comparison(pulls):
    """One section for each storage condition: the time points as rows, the tests as columns
    and each reviewed result with the acceptance criterion it was judged against.

    Time points are rows because a study gains them over the years while it tests a handful
    of attributes, so the table grows down the page and a phone shows every result without
    scrolling sideways. A criterion that differs between time points is written in the cell.
    """
    tested = study_results(pulls)
    if not tested:
        return []
    sections = []
    for condition, members, codes in results_order(pulls):
        found = {}  # (pull pk, code) -> the row of that test's lineage on the pull
        names, criteria = dict.fromkeys(codes), {code: [] for code in codes}
        for pull in members:
            for row in tested.get(pull.pk, ([], [], ""))[1]:
                found[(pull.pk, row["test_code"])] = row
                if row["lineage"]:
                    spec = row["lineage"][0].spec
                    names[row["test_code"]] = f"{spec.name} ({row['test_code']})"
                    if spec.acceptance not in criteria[row["test_code"]]:
                        criteria[row["test_code"]].append(spec.acceptance)
        rows = []
        for pull in members:
            cells = []
            for code in codes:
                row = found.get((pull.pk, code))
                if code not in pull.timepoint.test_codes:
                    cells.append("")
                elif without_result := no_result(pull, row):
                    cells.append(status(*without_result))
                else:
                    text = "; ".join(_result_cell(test)["text"] for test in row["tests"])
                    if len(criteria[code]) > 1:
                        text += f" (against {row['tests'][0].spec.acceptance})"
                    tone = {FAILS: "danger", CONFORMS: "success"}.get(row["outcome"], "progress")
                    cells.append(status(text if row["outcome"] else f"{text} · open", tone))
            rows.append(
                [
                    cell(pull.timepoint.label, reverse("stability:pull_detail", args=[pull.pk])),
                    *cells,
                ]
            )
        headings = [
            names[code] or code
            if len(criteria[code]) != 1
            else f"{names[code] or code}: {criteria[code][0]}"
            for code in codes
        ]
        sections.append(
            section(
                f"Results · {condition.label}",
                [("Time point", False), *((heading, False) for heading in headings)],
                rows,
                "No results yet.",
                note=f"{condition.setpoint}. Reviewed results of the pulls tested in the "
                "system, each judged against the acceptance criterion frozen on its test and "
                "named in the column heading. Where the criterion changed between time points, "
                "each result names the criterion it was judged against.",
            )
        )
    return sections


def _untested(pull):
    """What a results cell says for a time point without tests of its own."""
    if pull.state == Pull.State.MISSED:
        return "Missed", "neutral"
    if pull.state == Pull.State.SCHEDULED:
        return "Not pulled yet", "neutral"
    if pull.sample_id:
        return f"Sample {pull.sample.reference}, tested with the lot", "neutral"
    if pull.external_sample_ref or pull.evidence_ref:
        return "External evidence", "neutral"
    return "No test assigned", "neutral"


def close_refusal(study):
    """Why closing the study now is refused by its testing, or "": the study page offers Close
    study only without it, and study_close refuses with it."""
    reasons = testing_in_progress(study)
    if not reasons:
        return ""
    return "Testing of the study's pulls is in progress; finish it first: " + " ".join(reasons)


@login_required
def study_close(request, pk):
    require_role(request.user, "quality")
    s = get_object_or_404(Study, pk=pk)
    denial = ""
    if s.created_by_id == request.user.pk:
        denial = "You started this study, so you cannot close it."
    elif s.state != Study.State.ACTIVE:
        denial = "This study is already closed."
    else:
        denial = close_refusal(s)
    form = CloseStudyForm(request.POST or None, initial={"expected_revision": s.revision})
    detail = reverse("stability:study_detail", args=[s.pk])
    return sign_page(
        request,
        form,
        title=f"Close {s.identifier}",
        identifier=s.identifier,
        meaning="approved",
        meaning_text="You approve closing the study. Completion needs every pull accepted or "
        "recorded as missed; early termination is recorded as such. A closed study's pulls take "
        "no more testing, and open tests that hold nothing are left as they are.",
        button="Sign and approve",
        facts=[
            ("Lot", s.lot.number),
            ("Protocol", s.protocol.identifier),
            ("Open pulls", s.pulls.filter(state__in=["scheduled", "pulled"]).count()),
        ],
        revision=s.revision,
        cancel_url=detail,
        run=lambda d: services.close_study(
            actor=request.user,
            pin=d["pin"],
            study=s,
            expected_revision=d["expected_revision"],
            outcome=d["outcome"],
            reason=d["reason"],
        ),
        success="Study closed.",
        success_url=detail,
        denial=denial,
        crumbs=crumbs(
            ("Studies", reverse("stability:study_list")), (s.identifier, detail), ("Close", None)
        ),
    )


# --- Pulls -----------------------------------------------------------------------------------

PULL_STATUS = [
    ("overdue", "Overdue"),
    ("due", "Due now"),
    ("upcoming", "Upcoming"),
    ("pulled", "Awaiting acceptance"),
    ("mine", "Awaiting my acceptance"),
    ("accepted", "Accepted"),
    ("fails", "Accepted, acceptance criteria not met"),
    ("missed", "Missed"),
]


@login_required
def pull_list(request):
    access(request.user)
    today = timezone.localdate()
    form, data = make_filter(request, PULL_STATUS)
    queryset = Pull.objects.select_related("study", "timepoint__condition", "pulled_by")
    if data.get("q"):
        q = data["q"]
        queryset = queryset.filter(
            Q(study__identifier__icontains=q) | Q(study__lot__number__icontains=q)
        )
    if data.get("status") == "mine":
        # Who may accept depends on the signed-in person, not only on the pull.
        queryset = pulls_to_accept(request.user, queryset)
    elif data.get("status"):
        queryset = _pull_filter(queryset, data["status"], today)
    page, sort, descending = paginate(
        request,
        queryset,
        {"due": ["due_date"], "study": ["study__identifier", "due_date"], "state": ["state"]},
        "due",
    )
    rows = []
    for p in page:
        label, tone = _pull_tone(p, today)
        rows.append(
            [
                cell(str(p), reverse("stability:pull_detail", args=[p.pk])),
                calendar_day(p.due_date),
                calendar_period(*p.window),
                status(label, tone),
                ", ".join(p.timepoint.test_codes),
            ]
        )
    return list_page(
        request,
        title="Stability pulls",
        intro="Scheduled pulls across active and closed studies, oldest due first.",
        noun="pulls",
        columns=[
            ("Pull", "study", False),
            ("Due", "due", False),
            ("Window", None, False),
            ("Status", "state", False),
            ("Tests", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        empty_body="Pulls appear when a study starts on an approved protocol.",
    )


@login_required
def pull_detail(request, pk):
    access(request.user)
    p = get_object_or_404(
        Pull.objects.select_related(
            "study__lot",
            "study__protocol__specification__material",
            "timepoint__condition",
            "pulled_by",
            "sample",
            "chamber",
            "evidence_recorded_by",
        ),
        pk=pk,
    )
    user = request.user
    today = timezone.localdate()
    label, tone = _pull_tone(p, today)
    detail_actions = []
    if p.state == "scheduled" and can(user, "analyst") and p.study.state == "active":
        detail_actions.append(
            action("Record pull", reverse("stability:pull_record", args=[p.pk]), True)
        )
    if p.state in ("scheduled", "pulled") and can(user, *services.AUTHORS):
        if services.missed_refusal(p) is None:
            detail_actions.append(
                action("Mark missed", reverse("stability:pull_missed", args=[p.pk]), danger=True)
            )
    tested = has_tests(p)
    # What is left of the material pulled after what its tests used, where it is counted.
    held = sample_use.held(pull=p) if tested else None
    blockers, rows, outcome = pull_results(p) if tested else ([], [], "")
    assignable, unassigned = _assignable(p, rows if tested else None)
    if assignable and can(user, "analyst"):
        detail_actions.append(
            action("Assign tests", reverse("stability:pull_tests", args=[p.pk]), not tested)
        )
    if p.state == "pulled" and can(user, "analyst") and not tested:
        detail_actions.append(
            action("Link evidence", reverse("stability:pull_evidence", args=[p.pk]))
        )
    # A pull tested here is offered for acceptance once its testing is complete; the Tests
    # section says what is still open. The header's primary is the first primary action: the
    # analyst's Record pull or Assign tests (untested), else Accept pull, so an analyst who is
    # also a reviewer is offered acceptance first once the tests are done.
    if (
        p.state == "pulled"
        and can(user, "reviewer")
        and user.pk not in services.pull_author_ids(p)
        and not (tested and (blockers or not outcome))
    ):
        detail_actions.append(
            refused(" ".join(held_back))
            if (held_back := excursions.pull_blockers(p))
            else action("Accept pull", reverse("stability:pull_accept", args=[p.pk]), True)
        )
    sections = []
    notice = None
    if tested:
        sections.append(_tests_section(p, rows, blockers, outcome))
        isolates = isolate_views.subject_section(
            test_isolates.isolates_of(test__pull_id=p.pk),
            AnalyticalTest.objects.filter(pull=p),
            "The pull is accepted only once every isolate has a reviewed identification."
            if p.state == "pulled"
            else "",
        )
        if isolates:
            sections.append(isolates)
        sections.append(
            sample_use_views.subject_section(sample_use.of_subject(pull=p), held, what="this pull")
        )
        from trending.notices import alerts_text
        from trending.studies import study_alerts

        alerts = [(point, chart) for point, chart in study_alerts(p.study) if point.pull.pk == p.pk]
        if alerts:
            notice = {
                "tone": "warning",
                "label": "Out-of-trend alerts",
                "text": "Results of this pull raised alerts no evaluation covers yet: "
                + alerts_text(alerts),
            }
        if FAILS in {row["outcome"] for row in rows}:
            notice = {
                "tone": "danger",
                "label": "Criteria not met",
                "text": "An investigation confirmed a result outside the acceptance criteria "
                f"of this time point. The record of lot {p.study.lot.number} is not changed "
                "by a stability result: whether the lot or other lots need a hold or other "
                "action is for quality to decide.",
            }
    elif p.state == "pulled" and not p.sample_id and unassigned:
        sections.append(
            section(
                "Tests",
                [("Status", False)],
                [[cell(unassigned, wrap=True)]],
                "",
                note="This pull is not tested in the system.",
            )
        )
    elif p.state == "pulled" and not p.sample_id and not p.evidence_ref:
        sections.append(
            section(
                "Tests",
                [("Status", False)],
                [],
                "No tests assigned yet. An analyst assigns the tests of this time point to "
                "test the pull in the system, or links a sample or external evidence instead.",
            )
        )
    if p.state == "pulled" and p.sample_id:
        blockers, _ = sample_evidence(p.sample, p.timepoint.test_codes)
        sections.append(
            section(
                "Testing evidence",
                [("Status", False)],
                [[cell(b, wrap=True)] for b in blockers]
                or [[status("Required tests reviewed and conforming", "success")]],
                "",
                note="Acceptance requires every required test reviewed, conforming and free of "
                "open investigations. Results stay in the testing spine.",
            )
        )
    sections += _excursions_section(
        excursions.for_pull(p),
        "Acceptance waits for the review of an excursion awaiting it."
        if p.state == "pulled"
        else "",
    )
    return record_page(
        request,
        identifier=f"{p.study.identifier}-P{p.pk}",
        title=str(p.timepoint),
        crumbs=crumbs(
            ("Studies", reverse("stability:study_list")),
            (p.study.identifier, reverse("stability:study_detail", args=[p.study_id])),
            (f"Pull {p.pk}", None),
        ),
        state=status(label, tone),
        facts=[
            fact
            for fact in [
                (
                    "Due",
                    critical(label, tone, calendar_day(p.due_date))
                    if p.state == "scheduled" and tone in ("danger", "warning")
                    else calendar_day(p.due_date),
                ),
                ("Window", calendar_period(*p.window)),
                (
                    "Study",
                    cell(
                        p.study.identifier,
                        reverse("stability:study_detail", args=[p.study_id]),
                        code=True,
                    ),
                ),
                ("Required tests", ", ".join(p.timepoint.test_codes)),
                ("Pulled on", calendar_day(p.pulled_on)),
                ("Pulled by", person(p.pulled_by)),
                (
                    "Quantity",
                    f"{p.quantity.normalize():f} {p.quantity_unit}"
                    if p.quantity is not None
                    else "",
                ),
                ("Left after tests", held.left_text if held is not None else ""),
                ("Held at", p.storage_location),
                ("Chamber", str(p.chamber or "")),
                ("Sample", p.sample.reference if p.sample_id else ""),
                ("External sample", p.external_sample_ref),
                (
                    "External evidence",
                    external_link(p.evidence_url, p.evidence_ref or None)
                    if p.evidence_url
                    else p.evidence_ref,
                ),
                ("Deviation", p.deviation_reason),
                ("Missed reason", p.missed_reason),
                ("Accepted", when(p.accepted_at)),
                ("Outcome", p.get_outcome_display()),
            ]
            # Facts of steps not reached yet (pulled, accepted, missed) are left out.
            if fact[1] not in ("", None)
        ],
        meta=[("Record revision", p.revision)],
        actions=detail_actions,
        sections=sections,
        notice=notice,
        related=[p],
    )


def _assignable(pull, rows=None):
    """(whether tests can be assigned to the pull now, why not when it has none).

    ``rows`` are the pull's results when it already has tests; it is then assignable only
    while a test of its time point is still missing."""
    if reason := testing.assignment_refusal(pull):
        return False, "" if pull.state != Pull.State.PULLED else reason
    if rows is not None and all(row["lineage"] for row in rows):
        return False, ""
    _, holds = resolve_pull(pull)
    return not holds, " ".join(holds)


def _test_state(test):
    """The test's result as plain data, then where it stands as its status label."""
    result = test.reportable_with_unit
    if test.state == "invalidated":
        return cell(result, pill=("Invalidated", "neutral")) if result else status("Invalidated")
    if test.state == "not_completed":
        return status("Not completed", "neutral")
    if test.state == "open":
        return status("Open", "progress")
    if test.conforms is False:
        waiting = "awaiting review" if test.state == "submitted" else "reviewed"
        return cell(result, pill=(f"Out of specification · {waiting}", "danger"))
    if test.state == "submitted":
        return cell(result, pill=("Awaiting review", "info"))
    return cell(result, pill=("Conforms · reviewed", "success"))


def _tests_section(pull, rows, blockers, outcome):
    """The pull's own tests, each with the criterion frozen on it, and what stands in the
    way of accepting the pull."""
    table = []
    for row in rows:
        for test in row["lineage"]:
            spec = test.spec
            table.append(
                [
                    cell(
                        f"{test.label} · {spec.name} ({test.test_code})",
                        reverse("analytical:test_detail", args=[test.pk]),
                    ),
                    _test_state(test),
                    spec.acceptance,
                    test.get_kind_display(),
                ]
            )
        if not row["lineage"]:
            table.append([row["test_code"], status("No test assigned", "warning"), "", ""])
    if pull.state == Pull.State.ACCEPTED:
        note = f"Accepted: {pull.get_outcome_display().lower()}."
    elif blockers or not outcome:
        note = "The pull cannot be accepted yet: " + (" ".join(blockers) or "testing is open.")
    else:
        label = dict(Pull.Outcome.choices)[outcome].lower()
        note = f"Every test is reviewed: the pull {label}. A reviewer can accept it."
    return section(
        "Tests",
        [
            ("Test", False),
            ("Result and status", False),
            ("Acceptance criterion", False, "medium"),
            ("Kind", False, "low"),
        ],
        table,
        "",
        note=note + " Each test is recorded, reviewed and signed on its own page, against the "
        "acceptance criterion frozen when it was assigned.",
    )


def _pull_context(pk):
    pull = get_object_or_404(
        Pull.objects.select_related(
            "study__protocol__specification__material", "timepoint__condition", "sample"
        ),
        pk=pk,
    )
    detail = reverse("stability:pull_detail", args=[pull.pk])
    trail = crumbs(
        ("Studies", reverse("stability:study_list")),
        (pull.study.identifier, reverse("stability:study_detail", args=[pull.study_id])),
        (f"Pull {pull.pk}", detail),
    )
    return pull, detail, trail


@login_required
def pull_record(request, pk):
    require_role(request.user, "analyst")
    pull, detail, trail = _pull_context(pk)
    form = PullForm(request.POST or None, initial={"pulled_on": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.record_pull(actor=request.user, pull=pull, **form.cleaned_data),
        )
        if done:
            messages.success(request, "Pull recorded; assign its tests or link its evidence.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Record pull · {pull.timepoint}",
        crumbs=[*trail, ("Record pull", None)],
        submit="Record pull",
        cancel_url=detail,
        intro=f"Window {day(pull.window[0])} to {day(pull.window[1])}. A pull outside it needs a "
        "deviation reason.",
    )


@login_required
def pull_evidence(request, pk):
    require_role(request.user, "analyst")
    pull, detail, trail = _pull_context(pk)
    if has_tests(pull):
        messages.warning(request, services.TESTED_HERE)
        return redirect(detail)
    form = EvidenceForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.attach_pull_evidence(
                actor=request.user, pull=pull, **form.cleaned_data
            ),
        )
        if done:
            messages.success(request, "Evidence linked; independent acceptance needed.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Link evidence · {pull.timepoint}",
        crumbs=[*trail, ("Link evidence", None)],
        submit="Link evidence",
        cancel_url=detail,
        intro="Link the sample registered for testing, or the external stability system's "
        "sample and evidence references. Earlier links stay in the history.",
    )


@login_required
def pull_tests(request, pk):
    """Assign the tests of the pull's time point, showing the acceptance criteria that would
    be frozen on them."""
    require_role(request.user, "analyst")
    pull, detail, trail = _pull_context(pk)
    if reason := testing.assignment_refusal(pull):
        messages.warning(request, reason)
        return redirect(detail)
    accepted, holds = resolve_pull(pull)
    if holds:
        messages.warning(request, "Tests cannot be assigned: " + " ".join(holds))
        return redirect(detail)
    existing = set(pull.tests.values_list("test_code", flat=True))
    if not set(accepted) - existing:
        messages.info(request, "Every test of this time point is already assigned.")
        return redirect(detail)
    shown = analytical.pull_criteria_hash(accepted)
    form = PullTestsForm(request.POST or None, initial={"criteria": shown})
    if request.method == "POST" and form.is_valid():
        created, _ = run_form(
            request,
            form,
            lambda: analytical.assign_pull_tests(
                actor=request.user,
                pull=pull,
                reason=form.cleaned_data["reason"],
                criteria_hash=form.cleaned_data["criteria"],
            ),
        )
        if created:
            messages.success(request, f"Assigned {len(created)} test(s) to the pull.")
            return redirect(detail)
        if created is not None:  # another analyst assigned them meanwhile
            messages.info(request, "Every test of this time point is already assigned.")
            return redirect(detail)
    if form.is_bound:
        # Show the criteria in force now, read after the refusal, with their token, so the
        # page can be submitted after review without being opened again.
        accepted, holds = resolve_pull(pull)
        if holds:
            messages.warning(request, "Tests cannot be assigned: " + " ".join(holds))
            return redirect(detail)
        current = analytical.pull_criteria_hash(accepted)
        if form.data.get("criteria") != current:
            errors = list(form.non_field_errors())
            if analytical.CRITERIA_CHANGED not in errors:
                errors.append(analytical.CRITERIA_CHANGED)
            form = PullTestsForm({**form.data.dict(), "criteria": current})
            form.is_valid()
            for error in errors:
                form.add_error(None, error)
        existing = set(pull.tests.values_list("test_code", flat=True))
    criteria = []
    for code, payload in accepted.items():
        spec = parse_requirement(payload)
        criteria.append(
            {
                "code": code,
                "name": spec.name,
                "acceptance": spec.acceptance,
                "method": f"{spec.method.code} revision {spec.method.revision}",
                "replicates": spec.units_text,
                "assigned": code in existing,
            }
        )
    specification = pull.study.protocol.specification
    source = next(iter(accepted.values()))["source"]
    return render(
        request,
        "stability/pull_tests.html",
        {
            "page_title": f"Assign tests · {pull.timepoint}",
            "crumbs": [*trail, ("Assign tests", None)],
            "pull": pull,
            "criteria": criteria,
            "specification": specification,
            "source": source,
            "form": form,
            "cancel_url": detail,
        },
        status=422 if request.method == "POST" and form.errors else 200,
    )


@login_required
def pull_missed(request, pk):
    require_role(request.user, *services.AUTHORS)
    pull, detail, trail = _pull_context(pk)
    form = ReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.mark_pull_missed(
                actor=request.user, pull=pull, reason=form.cleaned_data["reason"]
            ),
        )
        if done:
            messages.warning(request, "Pull recorded as missed.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Mark missed · {pull.timepoint}",
        crumbs=[*trail, ("Mark missed", None)],
        submit="Mark missed",
        cancel_url=detail,
        intro="A missed pull stays on the study record and cannot be rescheduled silently. A "
        "pull that was taken but cannot be tested (for example lost or insufficient material) "
        "is recorded as missed too, once nothing of its testing is in progress; its reviewed "
        "results stay in the record and its untouched tests take no more work.",
    )


@login_required
def pull_accept(request, pk):
    require_role(request.user, "reviewer")
    pull, detail, trail = _pull_context(pk)
    denial = ""
    if request.user.pk in services.pull_author_ids(pull):
        denial = (
            "You pulled, documented, produced test data or recorded an isolate for this pull, "
            "so you cannot accept it."
        )
    elif pull.state != Pull.State.PULLED:
        denial = "This pull is not awaiting acceptance."
    elif blockers := excursions.pull_blockers(pull):
        denial = " ".join(blockers)
    tested = has_tests(pull)
    results = []
    meaning_text = "You reviewed the pull, its evidence and the linked testing outcome."
    if tested:
        blockers, rows, outcome = pull_results(pull)
        if blockers and not denial:
            denial = "Testing is not complete: " + " ".join(blockers)
        for row in rows:
            for test in row["tests"]:
                results.append(
                    (
                        f"{test.spec.name} ({test.test_code})",
                        status(
                            f"{test.label}: {test.reportable_with_unit} against "
                            f"{test.spec.acceptance}",
                            "success" if test.conforms else "danger",
                        ),
                    )
                )
        if found := test_isolates.isolates_of(test__pull_id=pull.pk):
            results.append(("Isolates", test_isolates.named(found)))
        if outcome:
            results.append(
                (
                    "Outcome recorded with your signature",
                    status(
                        dict(Pull.Outcome.choices)[outcome],
                        "success" if outcome == CONFORMS else "danger",
                    ),
                )
            )
        meaning_text = (
            "You reviewed the pull and the reviewed results of its tests. Your signature "
            "records how they compare with the acceptance criteria and freezes them with "
            "the pull; it does not change the record of the lot."
        )
    form = SigningForm(request.POST or None, initial={"expected_revision": pull.revision})
    return sign_page(
        request,
        form,
        title=f"Accept pull · {pull.timepoint}",
        identifier=f"{pull.study.identifier}-P{pull.pk}",
        meaning="reviewed",
        meaning_text=meaning_text,
        button="Sign and review",
        facts=[
            ("Required tests", ", ".join(pull.timepoint.test_codes)),
            ("Pulled on", day(pull.pulled_on)),
            (
                "Evidence",
                "Tested in the system"
                if tested
                else (pull.sample.reference if pull.sample_id else pull.external_sample_ref),
            ),
            *results,
            ("Deviation", pull.deviation_reason),
        ],
        revision=pull.revision,
        cancel_url=detail,
        run=lambda d: services.accept_pull(
            actor=request.user,
            pin=d["pin"],
            pull=pull,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
        ),
        success="Pull accepted.",
        success_url=detail,
        denial=denial,
        crumbs=[*trail, ("Accept", None)],
    )


# --- Reserves and retention ------------------------------------------------------------------


RESERVE_STATUS = [
    ("below", "Below minimum quantity"),
    ("anchor", "Retention anchor not yet known"),
    ("examination", "Visual examination due"),
    ("retained", "Retained"),
    ("disposed", "Disposed of"),
]


def _reserve_filter(queryset, key, today=None):
    """The reserve list's status filters; the stability overview counts through here too."""
    if key == "below":  # what is left of a retained reserve is below the minimum
        return reserves.with_custody(queryset.filter(state=ReserveSample.State.RETAINED)).filter(
            left__lt=F("minimum_multiple") * F("test_quantity")
        )
    if key == "anchor":  # an obligation whose anchor date is not known yet
        return queryset.filter(state=ReserveSample.State.RETAINED).filter(
            Exists(RetentionObligation.objects.filter(reserve=OuterRef("pk"), anchor_date=None))
        )
    if key == "examination":
        return reserves.examination_due(queryset, today)
    if key in (ReserveSample.State.RETAINED, ReserveSample.State.DISPOSED):
        return queryset.filter(state=key)
    return queryset


def _reserve_state(r, left=None):
    """The reserve's status: disposed of, or whether what is left meets the minimum."""
    if not r.retained:
        return status("Disposed of", "neutral")
    if reserves.meets_minimum(r, left):
        return status("Meets minimum", "success")
    return status("Below minimum", "warning")


def _examination_cell(due, today):
    if due is None:
        return ""
    if due < today:
        return status(f"Overdue since {display_day(due)}", "danger")
    if due <= today + timedelta(days=reserves.EXAMINATION_NOTICE_DAYS):
        return status(f"Due {display_day(due)}", "warning")
    return calendar_day(due)


def _amount(value, unit):
    return f"{plain(value)} {unit}"


@login_required
def reserve_list(request):
    access(request.user)
    today = timezone.localdate()
    form, data = make_filter(request, RESERVE_STATUS)
    queryset = ReserveSample.objects.select_related("lot").prefetch_related("obligations")
    if data.get("q"):
        q = data["q"]
        queryset = queryset.filter(Q(identifier__icontains=q) | Q(lot__number__icontains=q))
    if data.get("status"):
        queryset = _reserve_filter(queryset, data["status"], today)
    queryset = reserves.with_custody(queryset)
    page, sort, descending = paginate(
        request,
        queryset,
        {"identifier": ["identifier"], "lot": ["lot__number"], "retained": ["retained_on"]},
        "-retained",
    )
    locations = StorageLocation.objects.in_bulk(
        {r.current_location_id for r in page if r.current_location_id}
    )
    rows = []
    for r in page:
        location = locations.get(r.current_location_id)
        rows.append(
            [
                cell(
                    r.identifier,
                    reverse("stability:reserve_detail", args=[r.pk]),
                    sub=r.lot.number,
                    identifier=True,
                ),
                cell(_amount(r.left, r.quantity_unit), numeric=True),
                calendar_day(r.retained_on),
                location.code if location else r.storage_location,
                _reserve_state(r, r.left),
                _examination_cell(
                    reserves.next_examination(r, r.last_examined or r.retained_on), today
                ),
                calendar_day(_retain_through(r)),
                status("Active", "hold") if gates.active_holds(r.lot, r).exists() else "",
            ]
        )
    return list_page(
        request,
        title="Reserve samples",
        intro="Identified reserve samples: where each is kept, what is left against the "
        "minimum, its visual examinations and its retention obligations and holds. A reserve is "
        "disposed of with a quality signature once every obligation and hold has cleared.",
        noun="reserve samples",
        columns=[
            ("Reserve", "identifier", False),
            ("Left", None, True),
            ("Retained", "retained", False),
            ("Location", None, False),
            ("Status", None, False),
            ("Next examination", None, False),
            ("Retain through", None, False),
            ("Hold", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "reserve sample", "href": reverse("stability:reserve_new")}
        if can(request.user, *services.AUTHORS)
        else None,
        empty_body="Record a reserve sample to track where it is kept, what is left, its "
        "examinations, retention and holds.",
        extra={"grid_version": 2},
    )


@login_required
def reserve_new(request):
    require_role(request.user, *services.AUTHORS)
    form = ReserveForm(request.POST or None, initial={"minimum_multiple": 2})
    if request.method == "POST" and form.is_valid():
        reserve, _ = run_form(
            request,
            form,
            lambda: services.record_reserve(actor=request.user, **form.cleaned_data),
        )
        if reserve:
            messages.success(request, "Reserve sample recorded. Record its retention obligations.")
            return redirect("stability:reserve_detail", pk=reserve.pk)
    return form_page(
        request,
        form,
        title="New reserve sample",
        crumbs=crumbs(
            ("Reserve samples", reverse("stability:reserve_list")), ("New reserve sample", None)
        ),
        submit="Record reserve sample",
        cancel_url=reverse("stability:reserve_list"),
        intro="What was retained cannot be changed once recorded; moves and withdrawals are "
        "recorded as its custody. The minimum multiple is prefilled from the researched drug "
        "and supplement rules; the quality owner confirms what applies.",
    )


def _retain_through(reserve):
    """The latest date an obligation of the reserve retains it to, or None while an obligation
    has no anchor yet (its date is unknown) or there is none."""
    dates = [o.retain_until for o in reserve.obligations.all()]
    return max(dates) if dates and None not in dates else None


def _obligation_row(o, user, today, retained=True):
    blocker = o.blocker(today)
    return [
        o.get_anchor_kind_display(),
        calendar_day(o.anchor_date),
        cell(o.offset_months, numeric=True),
        calendar_day(o.retain_until),
        o.basis,
        status("Cleared", "success") if not blocker else status("Retained", "warning"),
        cell("Set anchor", reverse("stability:anchor_set", args=[o.pk]))
        if o.anchor_date is None and retained and can(user, *services.AUTHORS)
        else "",
    ]


def _location_cell(location, text=""):
    if location is None:
        return text
    return cell(location.label, reverse("stability:location_detail", args=[location.pk]))


def _custody_row(step, unit):
    moved = step.kind == step.Kind.MOVED
    return [
        when(step.recorded_at),
        step.get_kind_display(),
        _location_cell(step.from_location, "As recorded"),
        _location_cell(step.to_location) if moved else "",
        "" if moved else cell(_amount(step.quantity, unit), numeric=True),
        "" if moved else cell(_amount(step.remaining, unit), numeric=True),
        "" if moved else step.get_purpose_display(),
        cell(step.reference, code=True) if step.reference else "",
        cell(step.reason, wrap=True),
        person(step.recorded_by),
    ]


def _examination_row(e):
    tone = {
        e.Finding.NO_DETERIORATION: "success",
        e.Finding.DETERIORATION: "danger",
        e.Finding.NOT_EXAMINED: "neutral",
    }[e.finding]
    return [
        calendar_day(e.examined_on),
        status(e.get_finding_display(), tone),
        cell(e.observations, wrap=True),
        cell(e.hold.identifier, reverse("stability:hold_detail", args=[e.hold_id]), identifier=True)
        if e.hold_id
        else "",
        person(e.recorded_by),
    ]


@login_required
def reserve_detail(request, pk):
    access(request.user)
    r = get_object_or_404(
        ReserveSample.objects.select_related("lot", "recorded_by", "location"), pk=pk
    )
    user = request.user
    today = timezone.localdate()
    obligations = list(r.obligations.all())
    holds = list(r.holds.select_related("placed_by"))
    custody = list(
        r.custody.select_related("from_location", "to_location", "recorded_by").order_by("pk")
    )
    examinations = list(r.examinations.select_related("recorded_by", "hold"))
    left = reserves.remaining(r)
    location = reserves.current_location(r)
    due = reserves.next_examination(r, examinations[0].examined_on if examinations else None)
    blockers = gates.disposal_blockers(r.lot, reserve=r, today=today) if r.retained else []
    author = r.retained and can(user, *services.AUTHORS)
    notice = None
    if not r.retained:
        notice = {
            "tone": "info",
            "label": "Disposed of",
            "text": f"This reserve sample was disposed of on "
            f"{display_day(timezone.localdate(r.disposed_at))}. Nothing more is recorded on it; "
            "its custody, examinations, obligations and holds stay as they were.",
        }
    elif due is not None and due < today:
        notice = {
            "tone": "warning",
            "label": "Visual examination overdue",
            "text": f"This reserve sample was due for its yearly visual examination on "
            f"{display_day(due)}. Record the examination, or that it was not examined and why.",
        }
    facts = [
        (
            "Lot",
            cell(r.lot.number, reverse("quality:lot_detail", args=[r.lot_id]), identifier=True),
        ),
        ("Container", r.container_description),
        ("Location", _location_cell(location, r.storage_location)),
        ("Quantity retained", _amount(r.quantity, r.quantity_unit)),
        ("Withdrawn", _amount(r.quantity - left, r.quantity_unit) if left != r.quantity else ""),
        ("Left", _amount(left, r.quantity_unit)),
        ("One test set", _amount(r.test_quantity, r.quantity_unit)),
        (
            "Multiple of test set left",
            f"{left / r.test_quantity:.2f} (minimum {r.minimum_multiple})",
        ),
        ("Retained on", calendar_day(r.retained_on)),
        (
            "Visual examination",
            r.get_examination_display()
            if r.examination == ReserveSample.Examination.YEARLY
            else f"{r.get_examination_display()}: {r.examination_basis}",
        ),
        ("Next examination", _examination_cell(due, today)),
        ("Recorded by", person(r.recorded_by)),
    ]
    if not r.retained:
        facts += [
            ("Disposed of", when(r.disposed_at)),
            ("How", r.disposal_method),
            ("Reference", cell(r.disposal_reference, code=True) if r.disposal_reference else ""),
        ]
    dispose = None
    if r.retained and can(user, "quality"):
        if blockers:
            dispose = refused("Disposal waits for the retention obligations and holds below.")
        elif denial := services.disposal_denial(user, r):
            dispose = refused(denial)
        else:
            dispose = action(
                "Dispose of", reverse("stability:reserve_dispose", args=[r.pk]), danger=True
            )
    return record_page(
        request,
        identifier=r.identifier,
        title=f"Reserve of {r.lot.number}",
        crumbs=crumbs(("Reserve samples", reverse("stability:reserve_list")), (r.identifier, None)),
        state=_reserve_state(r, left),
        notice=notice,
        meta=[("Revision", r.revision)],
        facts=facts,
        actions=[
            dispose,
            action(
                "Record examination",
                reverse("stability:reserve_examine", args=[r.pk]),
                primary=due is not None
                and due <= today + timedelta(days=reserves.EXAMINATION_NOTICE_DAYS),
            )
            if author
            else None,
            action("Move", reverse("stability:reserve_move", args=[r.pk])) if author else None,
            action("Withdraw", reverse("stability:reserve_withdraw", args=[r.pk]))
            if author
            else None,
            action(
                "Record retention obligation",
                reverse("stability:obligation_new") + f"?reserve={r.pk}",
                more=True,
            )
            if author
            else None,
            action("Place hold", reverse("stability:hold_new") + f"?reserve={r.pk}", more=True)
            if r.retained and can(user, *services.ANY_SCIENTIFIC)
            else None,
            action(
                "Change examination plan",
                reverse("stability:reserve_plan", args=[r.pk]),
                more=True,
            )
            if r.retained and can(user, *services.EXAMINATION_PLANNERS)
            else None,
            label_action("reserve", r.pk),
        ],
        sections=[
            section(
                "Custody",
                [
                    ("Recorded", False),
                    ("Step", False),
                    ("From", False),
                    ("To", False),
                    ("Quantity", True),
                    ("Left", True),
                    ("Purpose", False, "low"),
                    ("Reference", False, "low"),
                    ("Reason", False),
                    ("By", False),
                ],
                [_custody_row(step, r.quantity_unit) for step in custody],
                "Not moved and nothing withdrawn since it was retained.",
            ),
            section(
                "Visual examinations",
                [
                    ("Examined", False),
                    ("Finding", False),
                    ("Observations", False),
                    ("Hold", False),
                    ("Recorded by", False),
                ],
                [_examination_row(e) for e in examinations],
                "No visual examination recorded.",
                note="Evidence of deterioration places an investigation hold on the reserve "
                "sample, released by a quality person who did not place it.",
            ),
            section(
                "Retention obligations",
                [
                    ("Anchor", False),
                    ("Anchor date", False),
                    ("Months", True),
                    ("Retain through", False),
                    ("Basis", False),
                    ("Status", False),
                    ("Next", False),
                ],
                [_obligation_row(o, user, today, r.retained) for o in obligations],
                "No obligation recorded: applicability is unresolved, so nothing may be "
                "disposed of.",
                note="Every obligation computes its own deadline from its own anchor; all must "
                "clear before disposal.",
            ),
            section(
                "Holds",
                [("Hold", False), ("Kind", False), ("State", False), ("Placed by", False)],
                [
                    [
                        cell(
                            h.identifier,
                            reverse("stability:hold_detail", args=[h.pk]),
                            identifier=True,
                        ),
                        h.get_kind_display(),
                        _hold_state(h),
                        person(h.placed_by),
                    ]
                    for h in holds
                ],
                "No holds on this reserve sample.",
            ),
            section(
                "Disposal readiness",
                [("Blocking reason", False)],
                [[cell(b, wrap=True)] for b in blockers],
                "Nothing currently blocks disposal. A quality person signs the disposal."
                if r.retained
                else "Disposed of.",
            ),
            *_excursions_section(excursions.for_reserve(r)),
        ],
        related=[r, *custody, *examinations],
    )


def _excursions_section(found, note=""):
    """[the panel of the storage excursions that touched the record], or [] for none."""
    from .excursion_views import records_section

    panel = records_section(found, note)
    return [panel] if panel else []


def _reserve_from_query(request):
    """The reserve named by `?reserve=`; anything but a record number is not found."""
    value = request.GET["reserve"]
    if not value.isascii() or not value.isdigit() or len(value) > 19:  # a bigint has <= 19
        raise Http404("No such reserve sample.")
    return get_object_or_404(ReserveSample, pk=value)


@login_required
def obligation_new(request):
    require_role(request.user, *services.AUTHORS)
    reserve = None
    if request.GET.get("reserve"):
        reserve = _reserve_from_query(request)
    form = ObligationForm(request.POST or None, with_lot=reserve is None)
    back = (
        reverse("stability:reserve_detail", args=[reserve.pk])
        if reserve
        else reverse("stability:reserve_list")
    )
    if request.method == "POST" and form.is_valid():
        values = dict(form.cleaned_data)
        lot = reserve.lot if reserve else values.pop("lot")
        done, _ = run_form(
            request,
            form,
            lambda: services.add_obligation(actor=request.user, lot=lot, reserve=reserve, **values),
        )
        if done:
            messages.success(request, "Retention obligation recorded.")
            return redirect(back)
    return form_page(
        request,
        form,
        title="New retention obligation",
        crumbs=crumbs(
            ("Reserve samples", reverse("stability:reserve_list")),
            ("New retention obligation", None),
        ),
        submit="Record obligation",
        cancel_url=back,
        intro="One obligation per applicable retention basis. The deadline is the anchor date "
        "plus the months; an unknown anchor keeps the item retained until it is set.",
    )


@login_required
def anchor_set(request, pk):
    require_role(request.user, *services.AUTHORS)
    o = get_object_or_404(RetentionObligation.objects.select_related("reserve", "lot"), pk=pk)
    form = AnchorForm(request.POST or None)
    back = (
        reverse("stability:reserve_detail", args=[o.reserve_id])
        if o.reserve_id
        else reverse("stability:reserve_list")
    )
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.set_anchor(actor=request.user, obligation=o, **form.cleaned_data),
        )
        if done:
            messages.success(request, "Retention anchor set.")
            return redirect(back)
    return form_page(
        request,
        form,
        title=f"Set anchor · {o.get_anchor_kind_display()}",
        crumbs=crumbs(("Reserve samples", reverse("stability:reserve_list")), ("Set anchor", None)),
        submit="Set anchor",
        cancel_url=back,
        intro="The anchor can be set once. If it later moves, record a new obligation.",
    )


# --- Holds -----------------------------------------------------------------------------------

HOLD_STATUS = [("active", "Active"), ("released", "Released")]


def _hold_state(h):
    return status(h.get_state_display(), "hold" if h.state == "active" else "neutral")


@login_required
def hold_list(request):
    access(request.user)
    form, data = make_filter(request, HOLD_STATUS)
    queryset = Hold.objects.select_related("lot", "placed_by")
    if data.get("q"):
        q = data["q"]
        queryset = queryset.filter(
            Q(lot__number__icontains=q) | Q(reference__icontains=q) | Q(reason__icontains=q)
        )
    if data.get("status"):
        queryset = queryset.filter(state=data["status"])
    page, sort, descending = paginate(
        request, queryset, {"placed": ["placed_at"], "lot": ["lot__number"]}, "-placed"
    )
    rows = [
        [
            cell(
                h.identifier,
                reverse("stability:hold_detail", args=[h.pk]),
                sub=h.get_kind_display(),
                identifier=True,
            ),
            h.lot.number,
            cell(h.reference, code=True) if h.reference else "",
            _hold_state(h),
            when(h.placed_at),
        ]
        for h in page
    ]
    return list_page(
        request,
        title="Holds",
        intro="Holds block QC disposition and disposal until a different quality signer "
        "releases them.",
        noun="holds",
        columns=[
            ("Hold", None, False),
            ("Lot", "lot", False),
            ("Reference", None, False),
            ("State", None, False),
            ("Placed", "placed", False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "hold", "href": reverse("stability:hold_new")}
        if can(request.user, *services.ANY_SCIENTIFIC)
        else None,
        empty_body="Place a hold on a lot or reserve sample to stop disposition or disposal.",
    )


@login_required
def hold_new(request):
    require_role(request.user, *services.ANY_SCIENTIFIC)
    reserve = None
    initial = {}
    if request.GET.get("reserve"):
        reserve = _reserve_from_query(request)
        initial["lot"] = reserve.lot_id
    form = HoldForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        hold, _ = run_form(
            request,
            form,
            lambda: services.place_hold(actor=request.user, reserve=reserve, **form.cleaned_data),
        )
        if hold:
            messages.warning(request, f"{hold.identifier} placed.")
            return redirect("stability:hold_detail", pk=hold.pk)
    return form_page(
        request,
        form,
        title="New hold",
        crumbs=crumbs(("Holds", reverse("stability:hold_list")), ("New hold", None)),
        submit="Place hold",
        cancel_url=reverse("stability:hold_list"),
        intro="Placing a hold is protective and immediate. Releasing it needs a different "
        "quality signer.",
        record=reserve,
    )


@login_required
def hold_detail(request, pk):
    access(request.user)
    h = get_object_or_404(Hold.objects.select_related("lot", "reserve", "placed_by"), pk=pk)
    user = request.user
    return record_page(
        request,
        identifier=h.identifier,
        title=f"{h.get_kind_display()} hold · {h.lot.number}",
        crumbs=crumbs(("Holds", reverse("stability:hold_list")), (h.identifier, None)),
        state=_hold_state(h),
        facts=[
            (
                "Status",
                critical("On hold", "hold", "QC disposition and disposal of this lot are blocked.")
                if h.state == "active"
                else _hold_state(h),
            ),
            (
                "Lot",
                cell(h.lot.number, reverse("quality:lot_detail", args=[h.lot_id]), identifier=True),
            ),
            (
                "Reserve sample",
                cell(
                    h.reserve.identifier,
                    reverse("stability:reserve_detail", args=[h.reserve_id]),
                    identifier=True,
                )
                if h.reserve_id
                else "",
            ),
            ("Kind", h.get_kind_display()),
            ("Reference", cell(h.reference, code=True) if h.reference else ""),
            ("Reason", h.reason),
            ("Placed by", person(h.placed_by)),
            ("Placed", when(h.placed_at)),
            ("Released", when(h.released_at)),
            ("Revision", h.revision),
        ],
        actions=[
            action("Release hold", reverse("stability:hold_release", args=[h.pk]), True)
            if h.state == "active" and can(user, "quality") and h.placed_by_id != user.pk
            else None
        ],
        related=[h],
    )


@login_required
def hold_release(request, pk):
    require_role(request.user, "quality")
    h = get_object_or_404(Hold.objects.select_related("lot"), pk=pk)
    denial = ""
    if h.placed_by_id == request.user.pk:
        denial = "You placed this hold, so you cannot release it."
    elif h.state != Hold.State.ACTIVE:
        denial = "This hold is already released."
    form = SigningForm(request.POST or None, initial={"expected_revision": h.revision})
    detail = reverse("stability:hold_detail", args=[h.pk])
    return sign_page(
        request,
        form,
        title=f"Release {h.identifier}",
        identifier=h.identifier,
        meaning="approved",
        meaning_text="You approve releasing this hold. Other holds and retention obligations "
        "continue to apply.",
        button="Sign and approve",
        facts=[
            ("Lot", h.lot.number),
            ("Kind", h.get_kind_display()),
            ("Reason", h.reason),
            ("Reference", h.reference),
        ],
        revision=h.revision,
        cancel_url=detail,
        run=lambda d: services.release_hold(
            actor=request.user,
            pin=d["pin"],
            hold=h,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
        ),
        success="Hold released.",
        success_url=detail,
        denial=denial,
        crumbs=crumbs(
            ("Holds", reverse("stability:hold_list")), (h.identifier, detail), ("Release", None)
        ),
    )
