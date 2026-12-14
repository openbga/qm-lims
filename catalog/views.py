from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import CharField, Count, Exists, Max, OuterRef, Q, Subquery
from django.db.models.functions import Cast
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from core.grids import Column
from core.models import AuditEvent
from core.services import require_role

from . import proficiency, services
from .evidence import RECORDERS
from .forms import (
    CalculationForm,
    CalculationInputForm,
    FileImportForm,
    MaterialForm,
    MethodForm,
    MethodResourceForm,
    MethodRevisionForm,
    PlateCountForm,
    QCCheckForm,
    ReasonForm,
    SpecificationForm,
    SpecificationRevisionForm,
    TestLineForm,
)
from .models import (
    Material,
    Method,
    MethodCalculationInput,
    MethodQCCheck,
    MethodResource,
    MethodRevision,
    ProficiencyOutcome,
    ProficiencyParticipation,
    RevisionStatus,
    Specification,
    SpecificationRevision,
    SpecificationTest,
    Stage,
)
from .web import (
    INDEPENDENT_APPROVER,
    approval_offer,
    approve_page,
    can,
    form_status,
    history,
    page,
    read_access,
    run,
    signatures,
    sorted_by,
    withdraw_page,
)

SECTION = "Specifications and methods"


def tabs(request, current):
    items = [
        ("Specifications", reverse("catalog:specifications")),
        ("Methods", reverse("catalog:methods")),
        ("Method evidence", reverse("catalog:evidence_list")),
        ("Proficiency testing", reverse("catalog:proficiency_list")),
        ("Materials", reverse("catalog:materials")),
    ]
    return [{"label": label, "url": url, "current": label == current} for label, url in items]


# The Status filter of the specification, method and sampling plan lists: a document with a
# draft version, and one with a draft version the signed-in person may approve.
REVISION_STATUS = [
    ("", "All statuses"),
    ("draft", "Draft pending"),
    ("mine", "Awaiting my approval"),
]


class SpecificationFilterForm(forms.Form):
    """The specification list's stage and status filters; the search box is the toolbar's own
    (q)."""

    stage = forms.ChoiceField(
        label="Stage", choices=[("", "All stages"), *Stage.choices], required=False
    )
    status = forms.ChoiceField(label="Status", choices=REVISION_STATUS, required=False)


class RevisionFilterForm(forms.Form):
    """The status filter of the method and sampling plan lists; the search box is the toolbar's
    own (q)."""

    status = forms.ChoiceField(label="Status", choices=REVISION_STATUS, required=False)


def list_filters(request, form_class):
    """(form, cleaned values) of a list's filter form; an unknown value lists every row, as
    though no filter were chosen, and shows the form unbound."""
    form = form_class(request.GET)
    if not form.is_valid():
        form = form_class()
        return form, {}
    return form, form.cleaned_data


def drafts_to_approve(user, revision_model):
    """The draft versions of ``revision_model`` (a ``ControlledRevision``) that ``user`` may
    approve by the person rules of ``services.approve_revision``: not the author and not anyone
    with an audit event on the draft other than a signature (``services.ensure_independent``).
    The role is the caller's to check. Refusals that apply to everyone (the approval checks,
    ``services.retirements``) are not applied: such a draft still awaits approval."""
    edited = AuditEvent.objects.filter(
        object_type=revision_model._meta.label_lower,
        object_id=Cast(OuterRef("pk"), CharField()),
        actor=user.pk,
    ).exclude(action__startswith="signed.")
    return (
        revision_model.objects.filter(status=RevisionStatus.DRAFT)
        .exclude(author=user.pk)
        .exclude(Exists(edited))
    )


def documents_to_approve(user, queryset, revision_model):
    """The rows of ``queryset`` (the parents of ``revision_model``) with at least one draft
    version ``user`` may approve (``drafts_to_approve``), annotated with ``waiting_since``: the
    earliest ``created_at`` of those drafts. None without the quality role on an active
    account (``services.AUTHOR_ROLE``, the permission of ``approve_revision``)."""
    if not can(user, services.AUTHOR_ROLE):
        return queryset.none()
    drafts = drafts_to_approve(user, revision_model).filter(
        **{revision_model.PARENT_FIELD: OuterRef("pk")}
    )
    return queryset.filter(Exists(drafts)).annotate(
        waiting_since=Subquery(drafts.order_by("created_at").values("created_at")[:1])
    )


def with_draft(queryset, revision_model):
    """The rows of ``queryset`` with at least one draft version (the list's "Draft pending")."""
    drafts = revision_model.objects.filter(
        status=RevisionStatus.DRAFT, **{revision_model.PARENT_FIELD: OuterRef("pk")}
    )
    return queryset.filter(Exists(drafts))


def revision_status_filter(request, queryset, status, revision_model):
    """``queryset`` narrowed by the list's Status filter value (``REVISION_STATUS``)."""
    if status == "draft":
        return with_draft(queryset, revision_model)
    if status == "mine":
        return documents_to_approve(request.user, queryset, revision_model)
    return queryset


def specifications_to_approve(user, queryset=None):
    """The specifications of ``queryset`` (all by default) with a draft version awaiting
    approval that ``user`` may approve, annotated with ``waiting_since`` (a datetime: the
    earliest ``SpecificationRevision.created_at`` of those drafts).

    The person rules of ``services.approve_revision`` (permission ``quality``):
    ``services.ensure_independent``, "You authored this revision; another quality approver must
    sign." (``author``) and "You edited this draft; another quality approver must sign." (any
    audit event of ``user`` on the draft other than a signature). Holding several roles never
    lifts them. None for an inactive account or one without the quality role."""
    queryset = Specification.objects.all() if queryset is None else queryset
    return documents_to_approve(user, queryset, SpecificationRevision)


def methods_to_approve(user, queryset=None):
    """The methods of ``queryset`` (all by default) with a draft version awaiting approval that
    ``user`` may approve, annotated with ``waiting_since`` (a datetime: the earliest
    ``MethodRevision.created_at`` of those drafts).

    The person rules of ``services.approve_revision`` as for ``specifications_to_approve``.
    Whoever set the version's suitability evidence (``evidence.set_suitability``) or changed its
    resources, QC checks, calculation, file import or plate count has an audit event on the
    draft and so is excluded by the same rule. None for an inactive account or one without the
    quality role."""
    queryset = Method.objects.all() if queryset is None else queryset
    return documents_to_approve(user, queryset, MethodRevision)


def crumbs_for(*trail):
    return [(SECTION, reverse("catalog:specifications")), *trail]


def form_page(
    request,
    form,
    *,
    title,
    crumbs,
    cancel_url,
    submit_label,
    intro="",
    facts=None,
    audit_note="",
    submit_tone="",
):
    """``audit_note`` replaces the note on the reason for an entry without one; ``submit_tone``
    "danger" marks a submit that cannot be undone."""
    return render(
        request,
        "catalog/form.html",
        {
            "page_title": title,
            "form": form,
            "crumbs": crumbs,
            "cancel_url": cancel_url,
            "submit_label": submit_label,
            "intro": intro,
            "facts": facts or [],
            "audit_note": audit_note,
            "submit_tone": submit_tone,
        },
        status=form_status(request, form),
    )


# Specifications --------------------------------------------------------------------------------


SPECIFICATION_COLUMNS = (
    Column("specification", "Specification", asc="code", desc="-code", locked=True),
    Column("material", "Material", asc="material", desc="-material"),
    Column("stage", "Stage"),
    Column("scope", "Scope", priority="low"),
    Column("versions", "Versions", css="text-end", priority="low"),
    Column("status", "Status"),
)


@login_required
def specification_list(request):
    read_access(request)
    specs = Specification.objects.select_related("material").annotate(
        versions=Count("revisions"),
        approved=Count("revisions", filter=Q(revisions__status="approved")),
        drafts=Count("revisions", filter=Q(revisions__status="draft")),
        latest=Max("revisions__version"),
    )
    query = request.GET.get("q", "").strip()
    filters, data = list_filters(request, SpecificationFilterForm)
    stage, status = data.get("stage", ""), data.get("status", "")
    if query:
        specs = specs.filter(
            Q(code__icontains=query)
            | Q(title__icontains=query)
            | Q(material__code__icontains=query)
        )
    if stage:
        specs = specs.filter(stage=stage)
    specs = revision_status_filter(request, specs, status, SpecificationRevision)
    specs, sort = sorted_by(
        request,
        specs,
        {
            "code": ["code"],
            "-code": ["-code"],
            "material": ["material__code", "code"],
            "-material": ["-material__code", "code"],
        },
        "code",
    )
    return render(
        request,
        "catalog/specification_list.html",
        {
            "page_title": SECTION,
            "tabs": tabs(request, "Specifications"),
            "columns": SPECIFICATION_COLUMNS,
            "page_obj": page(request, specs),
            "query": query,
            "filters": filters,
            "sort": sort,
            "filtered": bool(query or stage or status),
            "can_edit": can(request.user, services.AUTHOR_ROLE),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def specification_new(request):
    require_role(request.user, services.AUTHOR_ROLE)
    form = SpecificationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        created = run(form, lambda: services.create_specification(actor=request.user, **data))
        if created:
            messages.success(request, "Specification created as draft version 1. Add its tests.")
            return redirect("catalog:specification_revision", pk=created[1].pk)
    return form_page(
        request,
        form,
        title="New specification",
        crumbs=crumbs_for(("New specification", None)),
        cancel_url=reverse("catalog:specifications"),
        submit_label="Create draft",
        intro="One specification covers one material at one stage for one scope. "
        "Version 1 starts as a draft; add tests, then ask another quality approver to sign it.",
    )


@login_required
def specification_detail(request, pk):
    read_access(request)
    spec = get_object_or_404(Specification.objects.select_related("material"), pk=pk)
    revisions = list(
        spec.revisions.select_related("author", "superseded_by").annotate(test_count=Count("tests"))
    )
    sigs = list(signatures(*revisions))
    for revision in revisions:
        revision.signature_list = [s for s in sigs if s.object_id == str(revision.pk)]
    return render(
        request,
        "catalog/specification_detail.html",
        {
            "page_title": spec.code,
            "spec": spec,
            "revisions": revisions,
            "in_force": services.effective_revision(SpecificationRevision, spec, timezone.now()),
            "history": history(spec, *revisions),
            "crumbs": crumbs_for((spec.code, None)),
            "can_edit": can(request.user, services.AUTHOR_ROLE),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def specification_version_new(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)
    spec = get_object_or_404(Specification, pk=pk)
    form = SpecificationRevisionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        revision = run(
            form,
            lambda: services.new_specification_revision(
                actor=request.user, specification=spec, **form.cleaned_data
            ),
        )
        if revision:
            messages.success(request, f"Draft {revision} created from the latest version.")
            return redirect("catalog:specification_revision", pk=revision.pk)
    detail = reverse("catalog:specification", args=[spec.pk])
    return form_page(
        request,
        form,
        title=f"New version of {spec.code}",
        crumbs=crumbs_for((spec.code, detail), ("New version", None)),
        cancel_url=detail,
        submit_label="Create draft version",
        intro="The new draft copies the tests of the latest version. When it is approved, an "
        "earlier approved version whose effective period it overlaps stops applying from this "
        "version's start, or from the moment of approval if that is later.",
    )


@login_required
def specification_revision(request, pk):
    read_access(request)
    revision = get_object_or_404(
        SpecificationRevision.objects.select_related("specification__material", "author"), pk=pk
    )
    spec = revision.specification
    is_draft = revision.status == RevisionStatus.DRAFT
    can_edit = can(request.user, services.AUTHOR_ROLE)
    offered, approve_note = approval_offer(request.user, revision) if can_edit else (False, "")
    independent = approve_note != INDEPENDENT_APPROVER
    return render(
        request,
        "catalog/specification_revision.html",
        {
            "page_title": str(revision),
            "revision": revision,
            "spec": spec,
            "tests": revision.tests.select_related("method", "created_by"),
            "signatures": signatures(revision),
            "history": history(revision),
            "is_draft": is_draft,
            "can_edit": can_edit and is_draft,
            "can_approve": offered,
            # Independence has its own notice on the page; any other refusal is said here.
            "approve_note": approve_note if independent else "",
            "crumbs": crumbs_for(
                (spec.code, reverse("catalog:specification", args=[spec.pk])),
                (f"Version {revision.version}", None),
            ),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def test_new(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)
    revision = get_object_or_404(SpecificationRevision, pk=pk)
    back = reverse("catalog:specification_revision", args=[revision.pk])
    if revision.status != RevisionStatus.DRAFT:
        messages.error(request, "Tests can only be added to a draft version.")
        return redirect(back)
    form = TestLineForm(request.POST or None, initial={"position": revision.tests.count() + 1})
    if request.method == "POST" and form.is_valid():
        line = run(
            form,
            lambda: services.add_test_line(
                actor=request.user, revision=revision, **form.cleaned_data
            ),
        )
        if line:
            messages.success(request, f"Test {line.code} added to {revision}.")
            return redirect(back)
    return form_page(
        request,
        form,
        title=f"Add test · {revision}",
        crumbs=crumbs_for(
            (
                revision.specification.code,
                reverse("catalog:specification", args=[revision.specification_id]),
            ),
            (f"Version {revision.version}", back),
            ("Add test", None),
        ),
        cancel_url=back,
        submit_label="Add test",
        intro="Numeric and count tests need a unit and at least one limit. For inspection by lot "
        "size, enter the limits in the bands only. Count limits are whole numbers. "
        "Qualitative tests need the expected outcome and the criterion wording. "
        "A numeric test such as dissolution or content uniformity, or a qualitative "
        "disintegration test, can be judged in stages by a harmonised acceptance table, and a "
        "count of an inspection by a single or double sampling plan with accept and reject "
        "numbers. A numeric test can state the laboratory's expanded measurement uncertainty "
        "with the decision rule its results are judged by. Values are stored exactly as entered "
        "decimals.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def test_remove(request, pk, line_pk):
    require_role(request.user, services.AUTHOR_ROLE)
    line = get_object_or_404(
        SpecificationTest.objects.select_related("specification_revision__specification"),
        pk=line_pk,
        specification_revision_id=pk,
    )
    revision = line.specification_revision
    back = reverse("catalog:specification_revision", args=[revision.pk])
    if revision.status != RevisionStatus.DRAFT:
        messages.error(request, "Tests can only be removed from a draft version.")
        return redirect(back)
    form = ReasonForm(request.POST or None, initial={"expected_revision": revision.revision})
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data["expected_revision"] != revision.revision:
            form.add_error(None, "Record changed. Reload before removing this test.")
        elif run(
            form,
            lambda: services.remove_test_line(
                actor=request.user, line=line, reason=form.cleaned_data["reason"]
            ),
        ):
            messages.success(request, f"Test {line.code} removed from draft {revision}.")
            return redirect(back)
    return form_page(
        request,
        form,
        title=f"Remove test {line.code} · {revision}",
        crumbs=crumbs_for(
            (
                revision.specification.code,
                reverse("catalog:specification", args=[revision.specification_id]),
            ),
            (f"Version {revision.version}", back),
            (f"Remove {line.code}", None),
        ),
        cancel_url=back,
        submit_label="Remove test",
        intro="Removal from a draft is recorded in its history with your reason.",
        facts=[("Test", str(line)), ("Criterion", line.limit_text), ("Method", line.method.code)],
    )


@login_required
@require_http_methods(["GET", "POST"])
def specification_approve(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)  # before lookup: no 404/403 existence leak
    revision = get_object_or_404(
        SpecificationRevision.objects.select_related("specification__material", "author"), pk=pk
    )
    back = reverse("catalog:specification_revision", args=[revision.pk])
    return approve_page(
        request,
        revision,
        kind="Specification",
        crumbs=crumbs_for(
            (
                revision.specification.code,
                reverse("catalog:specification", args=[revision.specification_id]),
            ),
            (f"Version {revision.version}", back),
            ("Approve", None),
        ),
        success_url=back,
        detail_template="catalog/includes/specification_content.html",
    )


@login_required
@require_http_methods(["GET", "POST"])
def specification_withdraw(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)  # before lookup: no 404/403 existence leak
    revision = get_object_or_404(SpecificationRevision, pk=pk)
    back = reverse("catalog:specification_revision", args=[revision.pk])
    return withdraw_page(
        request,
        revision,
        kind="Specification",
        crumbs=crumbs_for(
            (
                revision.specification.code,
                reverse("catalog:specification", args=[revision.specification_id]),
            ),
            (f"Version {revision.version}", back),
            ("Withdraw", None),
        ),
        success_url=back,
    )


# Methods ---------------------------------------------------------------------------------------


PARTICIPATIONS_SHOWN = 10

METHOD_COLUMNS = (
    Column("method", "Method", asc="code", desc="-code", locked=True),
    Column("versions", "Versions", css="text-end", priority="low"),
    Column("status", "Status"),
    Column("proficiency", "Proficiency testing"),
)


@login_required
def method_list(request):
    read_access(request)
    participations = ProficiencyParticipation.objects.filter(method=OuterRef("pk"))
    reviewed = participations.filter(reviewed_at__isnull=False).order_by("-reviewed_at", "-pk")
    planned = participations.filter(state="open", reported_on__isnull=True)
    methods = Method.objects.annotate(
        versions=Count("revisions"),
        approved=Count("revisions", filter=Q(revisions__status="approved")),
        drafts=Count("revisions", filter=Q(revisions__status="draft")),
        pt_outcome=Subquery(reviewed.values("outcome")[:1]),
        pt_reviewed=Subquery(reviewed.values("reviewed_at")[:1]),
        pt_next_due=Subquery(planned.order_by("results_due").values("results_due")[:1]),
        pt_follow_up=Exists(participations.filter(state="follow_up")),
    )
    query = request.GET.get("q", "").strip()
    filters, data = list_filters(request, RevisionFilterForm)
    status = data.get("status", "")
    if query:
        methods = methods.filter(Q(code__icontains=query) | Q(title__icontains=query))
    methods = revision_status_filter(request, methods, status, MethodRevision)
    methods, sort = sorted_by(request, methods, {"code": ["code"], "-code": ["-code"]}, "code")
    page_obj = page(request, methods)
    today = timezone.localdate()
    for method in page_obj:
        method.pt_tone = proficiency.OUTCOME_TONES.get(method.pt_outcome, "neutral")
        method.pt_outcome_label = (
            ProficiencyOutcome(method.pt_outcome).label if method.pt_outcome else ""
        )
        method.pt_overdue = bool(method.pt_next_due and method.pt_next_due < today)
    return render(
        request,
        "catalog/method_list.html",
        {
            "page_title": SECTION,
            "tabs": tabs(request, "Methods"),
            "columns": METHOD_COLUMNS,
            "page_obj": page_obj,
            "query": query,
            "filters": filters,
            "sort": sort,
            "filtered": bool(query or status),
            "can_edit": can(request.user, services.AUTHOR_ROLE),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def method_new(request):
    require_role(request.user, services.AUTHOR_ROLE)
    form = MethodForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        created = run(form, lambda: services.create_method(actor=request.user, **form.cleaned_data))
        if created:
            messages.success(request, "Method created with draft version 1.")
            return redirect("catalog:method", pk=created[0].pk)
    return form_page(
        request,
        form,
        title="New method",
        crumbs=crumbs_for(("Methods", reverse("catalog:methods")), ("New method", None)),
        cancel_url=reverse("catalog:methods"),
        submit_label="Create draft",
        intro="Link the controlled procedure and the evidence that the method is suitable for its "
        "intended use. Another quality approver signs the version before tests can rely on it.",
    )


@login_required
def method_detail(request, pk):
    read_access(request)
    method = get_object_or_404(Method, pk=pk)
    revisions = list(
        method.revisions.select_related("author", "superseded_by", "evidence").prefetch_related(
            "qc_checks", "calculation_inputs", "resources"
        )
    )
    sigs = list(signatures(*revisions))
    can_edit = can(request.user, services.AUTHOR_ROLE)
    now = timezone.now()
    for revision in revisions:
        revision.signature_list = [s for s in sigs if s.object_id == str(revision.pk)]
        revision.can_approve, revision.approve_note = (
            approval_offer(request.user, revision) if can_edit else (False, "")
        )
    _resource_rows(method, revisions, now)
    shown = method.participations.order_by("-results_due", "-pk")
    participations = list(shown[:PARTICIPATIONS_SHOWN])
    for item in participations:
        item.shown_state = proficiency.display_state(item)
        item.outcome_tone = proficiency.OUTCOME_TONES.get(item.outcome, "neutral")
    participation_total = shown.count()
    return render(
        request,
        "catalog/method_detail.html",
        {
            "page_title": method.code,
            "method": method,
            "revisions": revisions,
            "in_force": services.effective_revision(MethodRevision, method, timezone.now()),
            "history": history(method, *revisions),
            "crumbs": crumbs_for(("Methods", reverse("catalog:methods")), (method.code, None)),
            "can_edit": can_edit,
            "evidence": list(method.evidence.order_by("-completed_on", "-pk")),
            "can_record": can(request.user, *RECORDERS),
            "participations": participations,
            "participation_total": participation_total,
            "can_plan": can(request.user, proficiency.PLANNER),
        },
    )


def _resource_rows(method, revisions, now):
    """Set ``show_register`` on each revision and ``register_now`` on each of its suitable
    resources: what the laboratory register holds for the line now (instruments with their
    calibration status, lots neither rejected nor expired with their release and expiry status).
    Shown on a draft and on an approved version that applies now or later."""
    from laboratory.suitability import name_key, register

    lines = {}
    for revision in revisions:
        revision.show_register = revision.status == RevisionStatus.DRAFT or (
            revision.status == RevisionStatus.APPROVED and revision.applies_until > now
        )
        if revision.show_register:
            for item in revision.resources.all():
                lines.setdefault(_line_key(item.content(), name_key), item.content())
    if not lines:
        return
    found = {
        _line_key(row["line"], name_key): row
        for row in register(list(lines.values()), activity=method.code)
    }
    for revision in revisions:
        if revision.show_register:
            for item in revision.resources.all():
                item.register_now = found[_line_key(item.content(), name_key)]


def _line_key(line, name_key):
    return (line["kind"], name_key(line["name"]), bool(line.get("method_qualified")))


@login_required
@require_http_methods(["GET", "POST"])
def method_version_new(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)
    method = get_object_or_404(Method, pk=pk)
    latest = method.revisions.order_by("-version").first()
    initial = (
        {
            "requires_equipment": latest.requires_equipment,
            "requires_reagent": latest.requires_reagent,
            "requires_review_qualification": latest.requires_review_qualification,
            **(latest.holding_time.form_initial() if latest.holding_time else {}),
        }
        if latest
        else {}
    )
    form = MethodRevisionForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        revision = run(
            form,
            lambda: services.new_method_revision(
                actor=request.user, method=method, **form.cleaned_data
            ),
        )
        if revision:
            messages.success(request, f"Draft {revision} created.")
            return redirect("catalog:method", pk=method.pk)
    detail = reverse("catalog:method", args=[method.pk])
    return form_page(
        request,
        form,
        title=f"New version of {method.code}",
        crumbs=crumbs_for(
            ("Methods", reverse("catalog:methods")), (method.code, detail), ("New version", None)
        ),
        cancel_url=detail,
        submit_label="Create draft version",
        intro="The new draft copies the QC checks (when it runs in a QC batch), the calculation "
        "and its inputs, the file import and the suitable instruments, reagents and standards of "
        "the latest version. The resource options, the reviewer qualification and the sample "
        "holding time start as in that version.",
    )


def _method_crumbs(revision, action):
    detail = reverse("catalog:method", args=[revision.method_id])
    return detail, crumbs_for(
        ("Methods", reverse("catalog:methods")),
        (revision.method.code, detail),
        (f"Version {revision.version} · {action}", None),
    )


@login_required
@require_http_methods(["GET", "POST"])
def method_approve(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)  # before lookup: no 404/403 existence leak
    revision = get_object_or_404(MethodRevision.objects.select_related("method", "author"), pk=pk)
    detail, crumbs = _method_crumbs(revision, "Approve")
    return approve_page(
        request,
        revision,
        kind="Method",
        crumbs=crumbs,
        success_url=detail,
        detail_template="catalog/includes/method_content.html",
    )


@login_required
@require_http_methods(["GET", "POST"])
def method_withdraw(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)  # before lookup: no 404/403 existence leak
    revision = get_object_or_404(MethodRevision.objects.select_related("method"), pk=pk)
    detail, crumbs = _method_crumbs(revision, "Withdraw")
    return withdraw_page(request, revision, kind="Method", crumbs=crumbs, success_url=detail)


@login_required
@require_http_methods(["GET", "POST"])
def qc_check_new(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)
    revision = get_object_or_404(MethodRevision.objects.select_related("method"), pk=pk)
    detail, crumbs = _method_crumbs(revision, "Add QC check")
    if revision.status != RevisionStatus.DRAFT or not revision.requires_batch:
        messages.error(request, "QC checks can only be added to a draft batch method version.")
        return redirect(detail)
    form = QCCheckForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        check = run(
            form,
            lambda: services.add_qc_check(
                actor=request.user, revision=revision, **form.cleaned_data
            ),
        )
        if check:
            messages.success(request, f"QC check {check.code} added to {revision}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Add QC check · {revision}",
        crumbs=crumbs,
        cancel_url=detail,
        submit_label="Add QC check",
        intro="Each analytical batch run with this method must record these checks within limits.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def qc_check_remove(request, pk, check_pk):
    require_role(request.user, services.AUTHOR_ROLE)
    check = get_object_or_404(
        MethodQCCheck.objects.select_related("method_revision__method"),
        pk=check_pk,
        method_revision_id=pk,
    )
    revision = check.method_revision
    detail, crumbs = _method_crumbs(revision, f"Remove {check.code}")
    if revision.status != RevisionStatus.DRAFT:
        messages.error(request, "QC checks can only be removed from a draft version.")
        return redirect(detail)
    form = ReasonForm(request.POST or None, initial={"expected_revision": revision.revision})
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data["expected_revision"] != revision.revision:
            form.add_error(None, "Record changed. Reload before removing this QC check.")
        elif run(
            form,
            lambda: services.remove_qc_check(
                actor=request.user, check=check, reason=form.cleaned_data["reason"]
            ),
        ):
            messages.success(request, f"QC check {check.code} removed from draft {revision}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Remove QC check {check.code} · {revision}",
        crumbs=crumbs,
        cancel_url=detail,
        submit_label="Remove QC check",
        intro="Removal from a draft is recorded in its history with your reason.",
        facts=[("QC check", str(check)), ("Unit", check.unit)],
    )


@login_required
@require_http_methods(["GET", "POST"])
def method_resource_new(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)
    revision, detail, crumbs, refused = _draft_method(
        request, pk, "Add suitable resource", only="Suitable resources"
    )
    if refused:
        return refused
    from laboratory.suitability import register_names

    form = MethodResourceForm(request.POST or None, names=register_names())
    if request.method == "POST" and form.is_valid():
        item = run(
            form,
            lambda: services.add_method_resource(
                actor=request.user, revision=revision, **form.cleaned_data
            ),
        )
        if item:
            messages.success(request, f"{item} listed as suitable for {revision}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Add suitable resource · {revision}",
        crumbs=crumbs,
        cancel_url=detail,
        submit_label="Add suitable resource",
        intro="Once the version lists an instrument category, results recorded under it accept "
        "only instruments of a listed category; once it lists a reagent, standard or solution, "
        "only lots of a listed one or prepared from one. Fitness checks still apply.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def method_resource_remove(request, pk, resource_pk):
    require_role(request.user, services.AUTHOR_ROLE)
    item = get_object_or_404(
        MethodResource.objects.select_related("method_revision__method"),
        pk=resource_pk,
        method_revision_id=pk,
    )
    revision = item.method_revision
    detail, crumbs = _method_crumbs(revision, f"Remove {item.name}")
    if revision.status != RevisionStatus.DRAFT:
        messages.error(request, "Suitable resources can only be removed from a draft version.")
        return redirect(detail)
    form = ReasonForm(request.POST or None, initial={"expected_revision": revision.revision})
    if request.method == "POST" and form.is_valid():
        if run(
            form,
            lambda: services.remove_method_resource(
                actor=request.user,
                item=item,
                reason=form.cleaned_data["reason"],
                expected_revision=form.cleaned_data["expected_revision"],
            ),
        ):
            messages.success(request, f"{item} removed from draft {revision}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Remove {item.name} · {revision}",
        crumbs=crumbs,
        cancel_url=detail,
        submit_label="Remove",
        intro="Removal from a draft is recorded in its history with your reason.",
        facts=[
            ("Kind", item.get_kind_display()),
            ("Name", item.name),
            ("Recorded with every result", "Yes" if item.required else "No, may be used"),
        ],
    )


def _draft_method(request, pk, action, *, only):
    """Look up a method version for a draft-only page: (revision, detail url, crumbs, error)."""
    revision = get_object_or_404(MethodRevision.objects.select_related("method"), pk=pk)
    detail, crumbs = _method_crumbs(revision, action)
    if revision.status != RevisionStatus.DRAFT:
        messages.error(request, f"{only} can only be changed on a draft version.")
        return revision, detail, crumbs, redirect(detail)
    return revision, detail, crumbs, None


@login_required
@require_http_methods(["GET", "POST"])
def calculation_set(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)
    revision, detail, crumbs, refused = _draft_method(
        request, pk, "Calculation", only="The calculation"
    )
    if refused:
        return refused
    initial = (
        {
            "formula": revision.calculation_formula,
            "unit": revision.calculation_unit,
            "decimals": revision.calculation_decimals,
        }
        if revision.calculation_formula
        else {}
    )
    form = CalculationForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        if run(
            form,
            lambda: services.set_calculation(
                actor=request.user,
                revision=revision,
                reason=form.cleaned_data["reason"],
                formula=form.cleaned_data["formula"],
                unit=form.cleaned_data["unit"],
                decimals=form.cleaned_data["decimals"],
            ),
        ):
            messages.success(request, f"Calculation set on {revision}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Calculation · {revision}",
        crumbs=crumbs,
        cancel_url=detail,
        submit_label="Save calculation",
        intro="Analysts enter the inputs and the system calculates the result with this formula. "
        "Add one input for each name the formula uses; approval checks that they match.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def calculation_clear(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)
    revision, detail, crumbs, refused = _draft_method(
        request, pk, "Clear calculation", only="The calculation"
    )
    if refused:
        return refused
    form = ReasonForm(request.POST or None, initial={"expected_revision": revision.revision})
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data["expected_revision"] != revision.revision:
            form.add_error(None, "Record changed. Reload before clearing the calculation.")
        elif run(
            form,
            lambda: services.clear_calculation(
                actor=request.user, revision=revision, reason=form.cleaned_data["reason"]
            ),
        ):
            messages.success(request, f"Calculation cleared from draft {revision}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Clear calculation · {revision}",
        crumbs=crumbs,
        cancel_url=detail,
        submit_label="Clear calculation",
        intro="Clearing removes the formula, the result unit, the decimals and every input. "
        "It is recorded in the history with your reason.",
        facts=[("Formula", revision.calculation_formula or "None")],
    )


@login_required
@require_http_methods(["GET", "POST"])
def calculation_input_new(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)
    revision, detail, crumbs, refused = _draft_method(
        request, pk, "Add calculation input", only="Calculation inputs"
    )
    if refused:
        return refused
    form = CalculationInputForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        item = run(
            form,
            lambda: services.add_calculation_input(
                actor=request.user, revision=revision, **form.cleaned_data
            ),
        )
        if item:
            messages.success(request, f"Calculation input {item.code} added to {revision}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Add calculation input · {revision}",
        crumbs=crumbs,
        cancel_url=detail,
        submit_label="Add input",
        intro="A calculation has 1 to 12 inputs. The analyst enters one value for each, in the "
        "order added.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def calculation_input_remove(request, pk, input_pk):
    require_role(request.user, services.AUTHOR_ROLE)
    item = get_object_or_404(
        MethodCalculationInput.objects.select_related("method_revision__method"),
        pk=input_pk,
        method_revision_id=pk,
    )
    revision = item.method_revision
    detail, crumbs = _method_crumbs(revision, f"Remove {item.code}")
    if revision.status != RevisionStatus.DRAFT:
        messages.error(request, "Calculation inputs can only be removed from a draft version.")
        return redirect(detail)
    form = ReasonForm(request.POST or None, initial={"expected_revision": revision.revision})
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data["expected_revision"] != revision.revision:
            form.add_error(None, "Record changed. Reload before removing this input.")
        elif run(
            form,
            lambda: services.remove_calculation_input(
                actor=request.user, item=item, reason=form.cleaned_data["reason"]
            ),
        ):
            messages.success(
                request, f"Calculation input {item.code} removed from draft {revision}."
            )
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Remove calculation input {item.code} · {revision}",
        crumbs=crumbs,
        cancel_url=detail,
        submit_label="Remove input",
        intro="Removal from a draft is recorded in its history with your reason.",
        facts=[("Input", str(item)), ("Unit", item.unit)],
    )


@login_required
@require_http_methods(["GET", "POST"])
def file_import_set(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)
    revision, detail, crumbs, refused = _draft_method(
        request, pk, "File import", only="The file import"
    )
    if refused:
        return refused
    form = FileImportForm(request.POST or None, revision=revision)
    if request.method == "POST" and form.is_valid():
        if run(
            form,
            lambda: services.set_file_import(
                actor=request.user, revision=revision, **form.import_data()
            ),
        ):
            messages.success(request, f"File import set on {revision}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"File import · {revision}",
        crumbs=crumbs,
        cancel_url=detail,
        submit_label="Save file import",
        intro="Analysts can then import results from the instrument's export instead of typing "
        "them. Each row that names the test is one replicate. Approval checks that the columns "
        "match the calculation.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def file_import_clear(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)
    revision, detail, crumbs, refused = _draft_method(
        request, pk, "Clear file import", only="The file import"
    )
    if refused:
        return refused
    form = ReasonForm(request.POST or None, initial={"expected_revision": revision.revision})
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data["expected_revision"] != revision.revision:
            form.add_error(None, "Record changed. Reload before clearing the file import.")
        elif run(
            form,
            lambda: services.clear_file_import(
                actor=request.user, revision=revision, reason=form.cleaned_data["reason"]
            ),
        ):
            messages.success(request, f"File import cleared from draft {revision}.")
            return redirect(detail)
    current = revision.file_import or {}
    return form_page(
        request,
        form,
        title=f"Clear file import · {revision}",
        crumbs=crumbs,
        cancel_url=detail,
        submit_label="Clear file import",
        intro="Analysts then record the results of this version by hand. Clearing is recorded "
        "in the history with your reason.",
        facts=[("Export", current.get("source") or "None")],
    )


@login_required
@require_http_methods(["GET", "POST"])
def plate_count_set(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)
    revision, detail, crumbs, refused = _draft_method(
        request, pk, "Plate count", only="The plate count"
    )
    if refused:
        return refused
    form = PlateCountForm(request.POST or None, revision=revision)
    if request.method == "POST" and form.is_valid():
        if run(
            form,
            lambda: services.set_plate_count(
                actor=request.user, revision=revision, **form.cleaned_data
            ),
        ):
            messages.success(request, f"Plate count set on {revision}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Plate count · {revision}",
        crumbs=crumbs,
        cancel_url=detail,
        submit_label="Save plate count",
        intro="Analysts then record the plates of each result as they go into the incubator, "
        "read them within the incubation window and enter each plate's colonies; the system "
        "calculates the count by the rule chosen here. For a most probable number they record "
        "tubes instead and enter the positive tubes of each dilution. The test lines that use "
        "this version must be counts in CFU/g or CFU/mL, or numeric in MPN/g or MPN/mL for a most "
        "probable number. Approval checks that the version has no calculation or file import "
        "beside it.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def plate_count_clear(request, pk):
    require_role(request.user, services.AUTHOR_ROLE)
    revision, detail, crumbs, refused = _draft_method(
        request, pk, "Clear plate count", only="The plate count"
    )
    if refused:
        return refused
    form = ReasonForm(request.POST or None, initial={"expected_revision": revision.revision})
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data["expected_revision"] != revision.revision:
            form.add_error(None, "Record changed. Reload before clearing the plate count.")
        elif run(
            form,
            lambda: services.clear_plate_count(
                actor=request.user, revision=revision, reason=form.cleaned_data["reason"]
            ),
        ):
            messages.success(request, f"Plate count cleared from draft {revision}.")
            return redirect(detail)
    current = revision.plate_count or {}
    return form_page(
        request,
        form,
        title=f"Clear plate count · {revision}",
        crumbs=crumbs,
        cancel_url=detail,
        submit_label="Clear plate count",
        intro="Analysts then enter the results of this version, or a calculation gives them. "
        "Clearing is recorded in the history with your reason.",
        facts=[("Medium", current.get("medium") or "None")],
    )


# Materials -------------------------------------------------------------------------------------


MATERIAL_COLUMNS = (
    Column("material", "Material", asc="name", desc="-name", locked=True),
    Column("kind", "Kind"),
    Column("specifications", "Specifications", css="text-end"),
    Column("created", "Created", priority="low"),
)


@login_required
def material_list(request):
    read_access(request)
    materials = Material.objects.annotate(spec_count=Count("specifications"))
    query = request.GET.get("q", "").strip()
    if query:
        materials = materials.filter(Q(code__icontains=query) | Q(name__icontains=query))
    materials, sort = sorted_by(
        request,
        materials,
        {"code": ["code"], "-code": ["-code"], "name": ["name"], "-name": ["-name"]},
        "code",
    )
    return render(
        request,
        "catalog/material_list.html",
        {
            "page_title": SECTION,
            "tabs": tabs(request, "Materials"),
            "columns": MATERIAL_COLUMNS,
            "page_obj": page(request, materials),
            "query": query,
            "sort": sort,
            "filtered": bool(query),
            "can_edit": can(request.user, services.AUTHOR_ROLE),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def material_new(request):
    require_role(request.user, services.AUTHOR_ROLE)
    form = MaterialForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        material = run(
            form, lambda: services.create_material(actor=request.user, **form.cleaned_data)
        )
        if material:
            messages.success(request, f"Material {material.code} created.")
            return redirect("catalog:materials")
    return form_page(
        request,
        form,
        title="New material",
        crumbs=crumbs_for(("Materials", reverse("catalog:materials")), ("New material", None)),
        cancel_url=reverse("catalog:materials"),
        submit_label="Create material",
        intro="Material identity cannot be edited after creation; use synthetic names only.",
    )
