import re
from decimal import Decimal
from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import CharField, F, OuterRef, Q, Subquery
from django.db.models.functions import Cast
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import format_html
from django.views.decorators.http import require_http_methods

from core import decision_rules, stage_tests
from core import holding as core_holding
from core.grids import Column, paginate
from core.models import AuditEvent, ElectronicSignature
from core.services import require_role
from laboratory.ui import CANONICAL_ID, SECTION_TABS
from nonconformances import forms as nc_forms
from nonconformances import handoff, lab_ops
from nonconformances import services as nonconformances
from nonconformances import views as lab_ops_views
from nonconformances.forms import ReferenceForm
from nonconformances.forms import last_system as nonconformance_last_system
from quality import events as quality_events
from quality.models import Lot, Sample
from worksheets import readings as worksheet_readings
from worksheets import services as worksheets
from worksheets.forms import WorksheetReadingForm

from . import (
    gates,
    holding,
    imports,
    isolate_views,
    mass_variation,
    plates,
    readings,
    sample_use,
    sample_use_views,
    services,
)
from . import isolates as lot_isolates
from . import lots as reagent_lots
from .contracts import (
    WorkRefused,
    batch_methods,
    bench,
    container_records,
    plain,
    reported_source,
    reviewers,
    sample_refusals,
    supplier_results,
    supplier_standing,
    supplier_standing_by_lot,
)
from .forms import (
    BatchAssignForm,
    BatchForm,
    ConcludeForm,
    ContractResultForm,
    CorrectionForm,
    EntryForm,
    EscalateForm,
    NotCompletedForm,
    ObservationForm,
    ReadingCorrectionForm,
    ReadingForm,
    ReasonForm,
    RetestForm,
    RevisionReasonForm,
    SigningForm,
)
from .models import AnalyticalTest, Investigation, Observation, QCBatch, QCResult

READ_ROLES = ("analyst", "reviewer", "quality", "admin", "auditor")
# What a page shows of the stability pull or the reassessment a test belongs to: the pull's
# study, lot and time point, or the lot reassessed.
PULL = (
    "pull__study__lot",
    "pull__timepoint__condition",
    "reassessment__lot",
    "cleaning_sample__verification__version__plan",
)


def access(user):
    require_role(user, *READ_ROLES)


def roles(user):
    return set(user.groups.values_list("name", flat=True))


def perform(form, action):
    try:
        return action()
    except WorkRefused as exc:
        # Each refusal names its subject; show it on the checkbox that selected it when there is
        # one (a refused instrument or lot), otherwise above the form (the analyst).
        for refusal in exc.refusals:
            field = form.bench_field(refusal["subject"]) if hasattr(form, "bench_field") else None
            for reason in refusal["reasons"]:
                form.add_error(field, f"Refused: {refusal['subject']}: {reason}")
        return None
    except ValidationError as exc:
        if hasattr(exc, "error_dict") and set(exc.error_dict) <= set(form.fields):
            form.add_error(None, exc)
        else:
            form.add_error(None, " ".join(exc.messages))
        return None


def bench_choices(method=None):
    """The bench's equipment and lot choices, or (None, hold message) without a bench. Given
    the frozen ``method``, the bench offers only what its version lists as suitable, when it
    lists anything."""
    try:
        desk = bench()
        if method is None:
            return desk.choices(), None
        return desk.choices(method_code=method.code, method_revision=method.revision), None
    except ValidationError as exc:
        return None, " ".join(exc.messages)


def contract_choices(method_code):
    """Contract laboratories approved for the method, or (None, hold message) without a bench."""
    try:
        return bench().contract_choices(method_code), None
    except ValidationError as exc:
        return None, " ".join(exc.messages)


def no_contract_laboratory(method_code):
    return (
        f"No contract laboratory is approved for method {method_code}. Quality records and "
        "signs the approval under Laboratory, Contract laboratories."
    )


def contract_notice(source):
    """What has happened since to the approval a reported result relied on, or ""."""
    try:
        return bench().contract_notice(source) if source else ""
    except ValidationError:
        return ""


def contract_text(source):
    """One line naming the contract laboratory and its report, from frozen evidence."""
    laboratory, report = source["laboratory"], source["report"]
    assay = source.get("assay")
    detail = ""
    if assay:
        result = assay["result"]
        detail = f" · assay result A {assay['reported']} {result['unit']} ({result['label']})"
    return (
        f"{laboratory.get('code', '')} · {laboratory.get('name', '')} · report "
        f"{report.get('number', '')} dated {report.get('date', '')}{detail}"
    )


def calculation_summary(spec):
    calculation = spec.calculation
    if calculation is None:
        return []
    places = calculation.decimals
    return [
        (
            "Calculation",
            f"{calculation.formula} · result in {calculation.unit}, rounded half-up to "
            f"{places} decimal place{'s' if places != 1 else ''} · method {spec.method.code} "
            f"revision {spec.method.revision}",
        )
    ]


def history(*objects):
    query = Q()
    for obj in objects:
        query |= Q(object_type=obj._meta.label_lower, object_id=str(obj.pk))
    return AuditEvent.objects.filter(query).select_related("actor").order_by("occurred_at", "pk")


def signatures(*objects):
    query = Q()
    for obj in objects:
        query |= Q(object_type=obj._meta.label_lower, object_id=str(obj.pk))
    return ElectronicSignature.objects.filter(query).order_by("signed_at", "pk")


def tabs(request, current):
    return [
        {
            "label": label,
            "url": reverse(f"analytical:{name}"),
            "current": f"analytical:{name}" == current,
        }
        for label, name in SECTION_TABS["analytical"]
    ]


def unavailable(request, message, url):
    """Refuse an action page for a record in the wrong state; the service rechecks on submit."""
    messages.warning(request, message)
    return redirect(url)


def action_page(
    request,
    form,
    *,
    title,
    submit,
    crumbs,
    cancel_url,
    record=None,
    summary=None,
    held="",
    reading_options=None,
):
    """An action form; `held` is why the action cannot be taken now (shown instead of the form).
    ``reading_options`` lets the page read values from connected instruments
    (``readings.form_options``)."""
    return render(
        request,
        "analytical/form.html",
        {
            "page_title": title,
            "form": form,
            "submit_label": submit,
            "crumbs": crumbs,
            "cancel_url": cancel_url,
            "record": record,
            "summary": summary or [],
            "held": held,
            "reading_options": reading_options,
        },
        status=422 if request.method == "POST" else 200,
    )


def sign_page(
    request, form, *, title, submit, meaning, record, record_label, crumbs, cancel_url, summary
):
    # The card's first sentence states the record revision; the facts do not repeat it.
    summary = [item for item in summary if item[0] != "Record revision"]
    return render(
        request,
        "analytical/sign.html",
        {
            "page_title": title,
            "form": form,
            "submit_label": submit,
            "meaning": meaning,
            "record": record,
            "record_label": record_label,
            "crumbs": crumbs,
            "cancel_url": cancel_url,
            "summary": summary,
        },
        status=422 if request.method == "POST" else 200,
    )


# Lists ------------------------------------------------------------------------------------


TEST_FILTERS = {
    "": ("All tests", Q()),
    "open": ("Open", Q(state="open")),
    "submitted": ("Awaiting review", Q(state="submitted")),
    "repeats": (
        "Retests and resamples not done",
        Q(kind__in=("retest", "resample"), state__in=("open", "submitted")),
    ),
    "oos": (
        "Out of specification",
        Q(conforms=False) & ~Q(state__in=["invalidated", "superseded"]),
    ),
    "reviewed": ("Reviewed", Q(state="reviewed")),
    "invalidated": ("Invalidated", Q(state="invalidated")),
    "superseded": ("Superseded", Q(state="superseded")),
    "not_completed": ("Not completed", Q(state="not_completed")),
}


# A status choice that depends on who reads the list: the open tests returned for correction
# that are assigned to the reader or that the reader submitted before the return.
RETURNED_TO_ME = "returned"


def returned_to(user, tests=None):
    """The open tests whose last review action was a return (``test.returned``), assigned to
    ``user`` or submitted by ``user`` before the return, annotated with ``returned_at`` (the
    time of the latest return). A return reopens a test, and nothing else does: an open test
    with a return in its audit trail has not been submitted again since. The submitter is the
    actor of the test's latest submission (a return clears ``submitted_by``)."""
    tests = AnalyticalTest.objects.all() if tests is None else tests
    events = AuditEvent.objects.filter(
        object_type=AnalyticalTest._meta.label_lower,
        object_id=Cast(OuterRef("pk"), output_field=CharField()),
    ).order_by("-occurred_at", "-id")
    return (
        tests.filter(state=AnalyticalTest.State.OPEN)
        .annotate(
            returned_at=Subquery(events.filter(action="test.returned").values("occurred_at")[:1]),
            last_submitter=Subquery(events.filter(action="test.submitted").values("actor")[:1]),
        )
        .filter(returned_at__isnull=False)
        .filter(Q(plan__analyst=user) | Q(last_submitter=user.pk))
    )


# Status choices that depend on who reads the list: the tests awaiting review that the reader
# may review, and those whose data the reader recorded, which another reviewer must take.
TO_REVIEW = "to_review"
REVIEW_MINE = "review_mine"


def _unqualified(user, tests):
    """A filter of ``tests`` whose method version asks for a reviewer qualified to review it
    that ``user`` does not hold now: the reviewer check of the review itself
    (services.reviewer_check), asked once per method version."""
    check = reviewers()
    barred = Q(pk__in=[])
    if check is None:
        return barred
    versions = (
        tests.order_by()
        .values_list("requirement__method__code", "requirement__method__revision")
        .distinct()
    )
    for code, revision in versions:
        if check.check(actor=user, method_code=code, method_revision=revision)[1]:
            barred |= Q(requirement__method__code=code, requirement__method__revision=revision)
    return barred


def reviewable_by(user, tests=None):
    """The tests awaiting review that ``user`` may review, by the rule of the review itself
    (services.review_refusal): an active holder of the reviewer role who generated or
    submitted none of the test's data (gates.authored_by) and, where the test's method version
    asks for qualified reviewers, holds a current qualification to review that method. What
    refuses every reviewer alike (a holding time, a batch's QC, a lot relied on) is not part of
    it: such a test still awaits review. Annotated with ``waiting_since``, the submission."""
    tests = AnalyticalTest.objects.all() if tests is None else tests
    if not (user.is_active and user.groups.filter(name=services.REVIEWER).exists()):
        return tests.none()
    tests = tests.filter(state=AnalyticalTest.State.SUBMITTED).exclude(gates.authored_by(user.pk))
    return tests.exclude(_unqualified(user, tests)).annotate(waiting_since=F("evaluated_at"))


def awaiting_review_mine(user, tests=None):
    """The tests awaiting review whose data ``user`` generated or submitted: another reviewer
    must take them."""
    tests = AnalyticalTest.objects.all() if tests is None else tests
    return tests.filter(state=AnalyticalTest.State.SUBMITTED).filter(gates.authored_by(user.pk))


def filter_tests(user, state="", query=""):
    """The test list's rows for a status choice and a search: the queryset the list pages and
    the dashboards count."""
    tests = AnalyticalTest.objects.select_related("lot", "sample", "batch", *PULL)
    if state == RETURNED_TO_ME:
        tests = returned_to(user, tests)
    elif state == TO_REVIEW:
        tests = reviewable_by(user, tests)
    elif state == REVIEW_MINE:
        tests = awaiting_review_mine(user, tests)
    else:
        tests = tests.filter(TEST_FILTERS[state][1])
    if query:
        tests = tests.filter(
            Q(lot__number__icontains=query)
            | Q(sample__reference__icontains=query)
            | Q(pull__study__identifier__icontains=query)
            | Q(pull__study__lot__number__icontains=query)
            | Q(reassessment__lot__number__icontains=query)
            | Q(reassessment__sample_reference__icontains=query)
            | Q(cleaning_sample__reference__icontains=query)
            | Q(cleaning_sample__verification__version__plan__equipment__icontains=query)
            | Q(test_code__icontains=query)
        )
    return tests


def _state_choices():
    """The Status choices: TEST_FILTERS, with the reader's own choices (Awaiting my review,
    Awaiting review, mine, Returned to me) after "Awaiting review"."""
    choices = []
    for key, (label, _) in TEST_FILTERS.items():
        choices.append((key, label))
        if key == "submitted":
            choices.append((TO_REVIEW, "Awaiting my review"))
            choices.append((REVIEW_MINE, "Awaiting review, mine"))
            choices.append((RETURNED_TO_ME, "Returned to me"))
    return choices


class TestFilterForm(forms.Form):
    """The test list's status filter; the search box is the toolbar's own (q)."""

    state = forms.ChoiceField(
        label="Status",
        choices=_state_choices(),
        required=False,
    )


class BatchFilterForm(forms.Form):
    """The QC batch list's status filter."""

    state = forms.ChoiceField(
        label="Status",
        choices=[
            ("", "All batches"),
            *QCBatch.State.choices,
            # An open batch's QC status (analytical/_qc_status.html), worked out per batch.
            ("failed", "QC failed"),
            ("incomplete", "QC incomplete"),
        ],
        required=False,
    )


class InvestigationFilterForm(forms.Form):
    """The investigation list's status filter: open investigations unless another is chosen."""

    state = forms.ChoiceField(
        label="Status",
        choices=[("open", "Open"), ("closed", "Closed"), ("all", "All investigations")],
        required=False,
        initial="open",
    )
    phase = forms.ChoiceField(
        label="Phase",
        choices=[
            ("", "Any phase"),
            (Investigation.Phase.LABORATORY, "Phase I laboratory"),
            (Investigation.Phase.FULL, "Phase II full-scale"),
        ],
        required=False,
    )


def filter_investigations(queryset, state, phase=""):
    """The investigations of ``queryset`` the list shows for its Status (``open``, ``closed`` or
    ``all``) and Phase (empty: any): the quality dashboard counts the same."""
    if state == "open":
        queryset = queryset.exclude(phase=Investigation.Phase.CLOSED)
    elif state == "closed":
        queryset = queryset.filter(phase=Investigation.Phase.CLOSED)
    if phase:
        queryset = queryset.filter(phase=phase)
    return queryset


def mark_supplier_results(tests):
    """Set ``supplier_result`` on each open test whose requirement a supplier's certificate
    result is proposed or accepted for: such a test is not work waiting to be done."""
    tests = list(tests)
    standing = supplier_standing_by_lot(
        {t.lot_id for t in tests if t.state == "open" and t.lot_id is not None}
    )
    for test in tests:
        test.supplier_result = (
            standing.get((test.lot_id, test.test_code)) if test.state == "open" else None
        )
    return tests


TEST_COLUMNS = (
    Column("test", "Test", locked=True),
    Column("status", "Status"),
    Column("lot", "Lot"),
    Column("code", "Code", priority="low"),
    Column("reportable", "Reportable", css="text-end"),
    Column("batch", "Batch", priority="low"),
    Column("assigned", "Assigned", priority="medium"),
)


@login_required
def test_list(request):
    access(request.user)
    filters = TestFilterForm(request.GET)
    if not filters.is_valid():  # an unknown status lists every test
        filters = TestFilterForm()
    state = filters.cleaned_data["state"] if filters.is_bound else ""
    query = request.GET.get("q", "").strip()
    tests = filter_tests(request.user, state, query).order_by("-created_at", "-pk")
    page_obj = paginate(request, tests)
    mark_supplier_results(page_obj)
    return render(
        request,
        "analytical/test_list.html",
        {
            "page_title": "Testing",
            "tabs": tabs(request, "analytical:test_list"),
            "page_obj": page_obj,
            "columns": TEST_COLUMNS,
            "query": query,
            "filters": filters,
            "filtered": bool(query or state),
        },
    )


BATCH_COLUMNS = (
    Column("batch", "Batch", locked=True),
    Column("status", "QC status"),
    Column("created", "Created", priority="medium"),
    Column("created_by", "Created by", priority="low"),
)


@login_required
def batch_list(request):
    access(request.user)
    filters = BatchFilterForm(request.GET)
    if not filters.is_valid():  # an unknown status lists every batch
        filters = BatchFilterForm()
    state = filters.cleaned_data["state"] if filters.is_bound else ""
    batches = QCBatch.objects.select_related("created_by")
    if state in ("failed", "incomplete"):
        # The QC status is computed from each batch's current results, not stored.
        open_batches = batches.filter(state=QCBatch.State.OPEN)
        batches = batches.filter(pk__in=[b.pk for b in open_batches if b.qc_status()[0] == state])
    elif state:
        batches = batches.filter(state=state)
    query = request.GET.get("q", "").strip()
    if query:
        batches = batches.filter(Q(number__icontains=query) | Q(method_code__icontains=query))
    page = paginate(request, batches)
    for batch in page:
        batch.status, _ = batch.qc_status()
    return render(
        request,
        "analytical/batch_list.html",
        {
            "page_title": "Testing",
            "tabs": tabs(request, "analytical:batch_list"),
            "page_obj": page,
            "columns": BATCH_COLUMNS,
            "query": query,
            "filters": filters,
            "filtered": bool(query or state),
            "can_create": "analyst" in roles(request.user),
        },
    )


INVESTIGATION_COLUMNS = (
    Column("investigation", "Investigation", locked=True),
    Column("status", "Status"),
    Column("lot", "Lot"),
    Column("trigger", "Trigger", priority="low"),
    Column("opened", "Opened", priority="medium"),
)


@login_required
def investigation_list(request):
    access(request.user)
    filters = InvestigationFilterForm(request.GET)
    if not filters.is_valid():  # an unknown status lists every investigation
        filters = InvestigationFilterForm({"state": "all"})
        filters.is_valid()
    state = filters.cleaned_data["state"] or "open"
    phase = filters.cleaned_data["phase"]
    investigations = filter_investigations(
        Investigation.objects.select_related("lot", "test", *(f"test__{name}" for name in PULL)),
        state,
        phase,
    )
    query = request.GET.get("q", "").strip()
    if query:
        investigations = investigations.filter(
            Q(lot__number__icontains=query)
            | Q(test__pull__study__identifier__icontains=query)
            | Q(test__pull__study__lot__number__icontains=query)
            | Q(test__reassessment__lot__number__icontains=query)
            | Q(test__cleaning_sample__reference__icontains=query)
            | Q(test__test_code__icontains=query)
        )
    return render(
        request,
        "analytical/investigation_list.html",
        {
            "page_title": "Testing",
            "tabs": tabs(request, "analytical:investigation_list"),
            "columns": INVESTIGATION_COLUMNS,
            "show_lab_ops_list": lab_ops_views.visible(request.user),
            "page_obj": paginate(request, investigations),
            "query": query,
            "filters": filters,
            "filtered": bool(query or phase) or state != "open",
        },
    )


# Lot testing --------------------------------------------------------------------------------


@login_required
@require_http_methods(["GET", "POST"])
def lot_testing(request, pk):
    access(request.user)
    lot = get_object_or_404(Lot.objects.select_related("rules"), pk=pk)
    if request.method == "POST":
        return assign_tests(request, lot)
    blockers, tests, investigations, has_requirements = gates.testing_status(lot)
    gates.attach_sample_units(tests)
    relied = supplier_results(lot)
    by_sample = {}
    for test in tests:
        test.supplier_result = (
            relied["standing"].get(test.test_code) if test.state == "open" else None
        )
        by_sample.setdefault(test.sample_id, []).append(test)
    samples = list(Sample.objects.filter(lot=lot).order_by("collected_at", "pk"))
    can_assign = has_requirements and "analyst" in roles(request.user) and lot.state == "quarantine"
    read = container_records([lot.pk]).get(lot.pk)
    refused = sample_refusals(lot, samples, set(by_sample)) if can_assign else {}
    for sample in samples:
        sample.tests = by_sample.get(sample.pk, [])
        sample.refusal = refused.get(sample.pk)
        if read:
            sample.container = read.individuals.get(sample.pk)
            sample.composite = sample.pk in read.composites
            sample.no_ordinary = not sample.container and not read.ordinary
            if sample.pk not in read.records and not sample.refusal:
                sample.refusal = "A replacement sample answers through its original test."
    return render(
        request,
        "analytical/lot_testing.html",
        {
            "page_title": f"Testing · {lot.number}",
            "lot": lot,
            "blockers": blockers,
            "supplier_results": [relied["accepted"][code] for code in sorted(relied["accepted"])],
            "samples": samples,
            "coverage": read,
            "marked_codes": sorted(read.codes) if read else [],
            "investigations": sorted(investigations.values(), key=lambda i: -i.pk),
            "isolate_rows": isolate_views.lot_isolate_rows(lot),
            "isolate_columns": isolate_views.LOT_ISOLATE_COLUMNS,
            "can_assign": can_assign,
        },
    )


def assign_tests(request, lot):
    """POST on the lot testing page: assign the lot's required tests to one of its samples."""
    require_role(request.user, "analyst")  # read roles (admin, auditor) may view, not assign
    action = request.POST.get("assign", "")
    if action == "containers":
        revision = request.POST.get("expected_revision", "")
        if not (revision.isascii() and revision.isdigit() and len(revision) <= 19):
            raise Http404("Unknown lot revision")
        form = ReasonForm(request.POST)
        if not form.is_valid():
            messages.error(request, "Enter a reason to assign tests.")
        else:
            try:
                created, holds = services.assign_container_tests(
                    actor=request.user,
                    lot=lot,
                    expected_revision=int(revision),
                    reason=form.cleaned_data["reason"],
                )
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
            else:
                if created:
                    noun = "test" if len(created) == 1 else "tests"
                    messages.success(request, f"Assigned {len(created)} individual {noun}.")
                for hold in holds:
                    messages.warning(request, f"Held: {hold}")
                if not created and not holds:
                    messages.info(request, "Every individual test is already assigned.")
        return redirect("analytical:lot_testing", pk=lot.pk)
    sample_id = request.POST.get("sample", "")
    if not (sample_id.isascii() and sample_id.isdigit() and len(sample_id) <= 19):
        raise Http404("Unknown sample")
    sample = get_object_or_404(Sample, pk=sample_id, lot=lot)
    form = ReasonForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter a reason to assign tests.")
        return redirect("analytical:lot_testing", pk=sample.lot_id)
    try:
        created, holds = services.assign_tests(
            actor=request.user,
            sample=sample,
            reason=form.cleaned_data["reason"],
            supplementary=action == "supplementary",
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return redirect("analytical:lot_testing", pk=sample.lot_id)
    relied = supplier_standing(lot)
    if created:
        messages.success(request, f"Assigned {len(created)} test(s) to {sample.reference}.")
    elif not holds and relied:
        messages.info(
            request,
            "No test to assign: every requirement of this sample has a test or a supplier's "
            "result that stands for it.",
        )
    elif not holds:
        messages.info(request, "Every required test is already assigned to this sample.")
    untested = sorted(
        set(relied)
        - set(
            AnalyticalTest.objects.filter(sample=sample, kind="original").values_list(
                "test_code", flat=True
            )
        )
    )
    if created and untested:
        messages.info(
            request,
            "No test was assigned for " + ", ".join(untested) + ": a supplier's result is "
            "proposed or accepted in place of it.",
        )
    for hold in holds:
        messages.warning(request, f"Held: {hold}")
    return redirect("analytical:lot_testing", pk=sample.lot_id)


# Tests ----------------------------------------------------------------------------------------


def subject_crumb(test):
    """The page a test is reached from: its lot's testing page, its stability pull or its
    reassessment."""
    return (test.subject_page[0], test.subject_url)


def test_crumbs(test, current=None):
    crumbs = [("Testing", reverse("analytical:test_list")), subject_crumb(test)]
    if current:
        crumbs += [(test.label, reverse("analytical:test_detail", args=[test.pk])), (current, None)]
    else:
        crumbs.append((test.label, None))
    return crumbs


def inspection_warning(test):
    """The original evidence can still be reviewed. Its population remains on hold."""
    if held := services.inspection_refusal(test):
        return [("Inspection held", f"{held} This signature cannot lift the hold.", True)]
    return []


def test_summary(test):
    """The test an action page applies to, as the test record shows it: the test number, name
    and code chip; the lot with its sample (or stability pull) under it; the specification as
    code and version with the requirement's hash; the acceptance criterion."""
    spec = test.spec
    under = test.material_text
    return [
        (
            "Test",
            format_html(
                '<span class="vr-id">{}</span> {} <code class="vr-code">{}</code>',
                test.label,
                spec.name,
                test.test_code,
            ),
        ),
        (
            test.subject_heading,
            format_html(
                '<span class="vr-nowrap">{}</span><small class="vr-nowrap">{}</small>',
                test.subject_number,
                under,
            ),
        ),
        (
            "Specification",
            # No tooltips here: a titled chip takes keyboard focus, and the signing dialog
            # gives focus to the first focusable element.
            format_html(
                '<code class="vr-code">{}</code><small>requirement hash '
                '<code class="vr-code">{}</code></small>',
                source_label(spec.source),
                test.requirement_hash[:12],
            ),
        ),
        ("Acceptance", spec.acceptance),
        ("Record revision", test.revision),
    ]


def readings_text(test):
    """Current replicates as recorded, with what was observed for qualitative readings."""
    readings = "; ".join(
        (f"Unit {o.replicate}: " if test.spec.unit_plan else "")
        + o.value_text
        + (f" ({o.observed_text})" if o.observed_text else "")
        for o in test.current_observations()
    )
    unit = test.spec.reading_unit
    return f"{readings} {unit}" if readings and unit else readings


def inputs_text(observation):
    """Calculation inputs as entered, e.g. "Sample absorbance 0.512 AU; ..."."""
    return "; ".join(
        f"{i.get('name', i.get('code', ''))} {i.get('value', '')} {i.get('unit', '')}".strip()
        for i in observation.inputs
        if isinstance(i, dict)
    )


def imported_summary(test):
    """Which replicates were imported, from which file and row, and whether they still agree
    with the stored file: for the review page."""
    current = list(test.current_observations().select_related("source_file"))
    imported = [o for o in current if o.is_imported]
    if not imported:
        return []
    rows = "; ".join(
        f"replicate {o.replicate} from {o.source_file.filename} row {o.source.get('row')}"
        for o in imported
    )
    problems = imports.import_problems(test, current)
    check = (
        " · DOES NOT AGREE WITH THE STORED FILE: " + " ".join(problems)
        if problems
        else " · read again from the stored file: agrees"
    )
    return [("Imported", rows + check, True)]


def assay_summary(test):
    """Mass variation: the assay result A frozen with the result, for the pages that review or
    return it."""
    if not test.assay_result:
        return []
    return [("Assay result A", mass_variation.described(test.assay_result))]


def sample_use_summary(test):
    """The quantity of sample the test used and what it was taken from, for the review page."""
    return [("Sample used", sample_use.summary(sample_use.of_test(test)) or "Not recorded")]


def readings_summary(test):
    """Which values were read from instruments, which readings no replicate records, and whether
    the recorded ones still agree with what the devices sent: for the review page."""
    taken = list(test.instrument_readings.select_related("observation").order_by("read_at", "pk"))
    if not taken:
        return []
    current = list(test.current_observations())
    in_current = {o.pk: o for o in current}
    recorded = [r for r in taken if r.observation_id in in_current]
    unrecorded = [r for r in taken if r.observation_id is None]
    parts = [
        "; ".join(
            f"replicate {in_current[r.observation_id].replicate} {r.label} {r.value_text} "
            f"{r.unit} from {r.asset_id}"
            for r in recorded
        )
        or "none recorded in the current replicates"
    ]
    if unrecorded:
        parts.append(
            f"{len(unrecorded)} reading{'s' if len(unrecorded) != 1 else ''} not recorded: "
            + "; ".join(f"{r.label} {r.value_text} {r.unit} from {r.asset_id}" for r in unrecorded)
        )
    problems = readings.reading_problems(test, current)
    check = (
        " · DOES NOT AGREE WITH WHAT THE DEVICE SENT: " + " ".join(problems)
        if problems
        else " · read again: agrees"
        if recorded
        else ""
    )
    return [("Instrument readings", " · ".join(parts) + check, True)]


def limits_text(spec):
    """Inclusive QC check limits (batch QC checks stay numeric and inclusive)."""
    if spec.lower is not None and spec.upper is not None:
        return f"{spec.lower} to {spec.upper} {spec.unit}"
    if spec.lower is not None:
        return f"at least {spec.lower} {spec.unit}"
    return f"at most {spec.upper} {spec.unit}"


def get_test(pk):
    return get_object_or_404(
        AnalyticalTest.objects.select_related(
            "lot", "sample", "batch", "parent", "investigation", *PULL
        ),
        pk=pk,
    )


# A requirement's source names the specification and its version first, e.g.
# "catalog:syn-assay@v2#rev6/lot-req:…" or "fixture:SYN-SPEC-ASSAY@1".
SOURCE = re.compile(r"^[^:]+:(?P<code>[^@#/]+)@v?(?P<version>\d+)")


def source_label(source):
    """The specification code and version of a requirement source, else the source itself."""
    match = SOURCE.match(source)
    return f"{match['code']} v{match['version']}" if match else source


@login_required
@require_http_methods(["GET", "POST"])
def test_detail(request, pk):
    access(request.user)
    test = get_test(pk)
    if request.method == "POST":
        return test_submit(request, test)
    spec = test.spec
    observations = list(
        test.observations.select_related(
            "recorded_by", "supersedes", "source_file", "worksheet_origin"
        ).defer("source_file__content")
    )
    superseded = {o.supersedes_id for o in observations if o.supersedes_id}
    mapping = spec.method.file_import
    shown = []
    for obs in observations:
        obs.is_current = obs.pk not in superseded
        # A report's evidence is shown once, under the first row that names it: a test judged in
        # stages can hold 24 units of one report, and a correction naming another report as many.
        obs.repeats_contract = obs.contract is not None and obs.contract in shown
        if obs.contract is not None and not obs.repeats_contract:
            shown.append(obs.contract)
        obs.in_limits = (
            not spec.fails_alone(obs.reading) if spec.unit_plan else spec.conforms(obs.reading)
        )
        # The cells read, under the names of the file's columns.
        cells = obs.source.get("cells", {})
        order = [f for f in (mapping.fields if mapping else ()) if f in cells]
        obs.imported_cells = [
            ((mapping.column_of(field) if mapping else "") or field, cells[field])
            for field in order + [f for f in cells if f not in order]
        ]
    user_roles = roles(request.user)
    children = list(test.children.order_by("pk"))
    subject_closed = services.subject_refusal(test)
    is_open = test.state == "open" and subject_closed is None
    instrument_readings = list(
        test.instrument_readings.select_related("read_by", "observation").order_by("read_at", "pk")
    )
    targets = readings.targets(spec)
    for obs in observations:
        obs.readings = [r for r in instrument_readings if r.observation_id == obs.pk]
        read = {r.target for r in obs.readings}
        obs.typed = (
            [label for target, (label, _, _) in targets.items() if target not in read]
            if obs.readings
            else []
        )
    current = [o for o in observations if o.is_current]
    current_count = len(current)
    mass = mass_view(test, spec, current)
    if mass is not None:
        # Mass variation: the units are judged with the assay result A, frozen or counting now.
        spec = spec.with_assay(Decimal(mass["record"]["value"]) if mass["record"] else None)
    stages = stage_view(spec, current, observations)
    # Another time point of the same dosage units that asks for more units first.
    stage_note = (
        services.stage_refusal(test, current)
        if stages and test.state == "open" and spec.complete([o.reading for o in current])
        else None
    ) or ""
    units_due = stages["progress"].due if stages else spec.replicates
    plate_count = spec.plate_count
    for obs in observations:
        obs.plate_text = plates.calculation_text(obs, spec.unit) if obs.is_plate_count else ""
        obs.plate_dilutions = plates.dilutions_text(obs.inputs) if obs.is_plate_count else ""
    import_problems = imports.import_problems(test, current)
    reading_problems = readings.reading_problems(test, current)
    # The lots the result rests on, checked again for the day each was used: a lot rejected
    # since holds the result until an impact assessment of it decides it.
    lot_findings = (
        reagent_lots.findings([test]).get(test.pk, [])
        if test.state in ("open", "submitted", "reviewed")
        else []
    )
    # Reported by a contract laboratory: every current replicate carries its evidence.
    contract = reported_source(current)
    batch_status = test.batch.qc_status()[0] if test.batch else None
    qc_ready = (
        contract is not None
        or not spec.method.requires_batch
        or (test.batch is not None and test.batch.state == "open" and batch_status == "passed")
    )
    # A supplier's result proposed or accepted in place of this test: it takes no laboratory
    # work until that is withdrawn on the lot record.
    supplier_label = (
        supplier_standing(test.lot).get(test.test_code)
        if test.state == "open" and test.lot_id is not None
        else None
    )
    test.supplier_result = supplier_label
    is_open = is_open and supplier_label is None
    can_contract = (
        "analyst" in user_roles and is_open and services.contract_refusal(test, current) is None
    )
    contract_note = not_completed_note = ""
    if can_contract and (contract_note := ContractResultForm.size_refusal(spec)):
        can_contract = False
    if can_contract and not current:
        # A first contract result needs a contract laboratory approved for the method (the
        # recorded one stays selectable when correcting): the same list and message the
        # contract result page has; shown in the header instead of the action.
        laboratories, hold = contract_choices(spec.method.code)
        if hold or not laboratories:
            contract_note = hold or no_contract_laboratory(spec.method.code)
            can_contract = False
    # Offered to quality only when recording it would be accepted (not an author of its data);
    # otherwise the refusal is said in the header.
    can_not_complete = (
        "quality" in user_roles
        and test.state == "open"
        and supplier_label is None
        and services.evidence_refusal(test) is None
    )
    if can_not_complete:
        not_completed_note = services.not_completed_refusal(request.user, test) or ""
        can_not_complete = not not_completed_note
    # Review and return: offered only when their pages would accept them (the same refusals);
    # a refused review says why in the header instead.
    review_note = ""
    can_review = can_return = False
    if "reviewer" in user_roles and test.state == "submitted":
        subject = services.evidence_refusal(test)
        # review_refusal and return_refusal, with the reviewer check run once for both.
        reviewer = services.reviewer_refusal(request.user, test)
        review_note = subject or services.review_state_refusal(request.user, test) or reviewer
        review_note = review_note or ""
        can_review = not review_note
        can_return = not (
            subject_closed or services.return_state_refusal(request.user, test) or reviewer
        )
    can_batch = (
        "analyst" in user_roles
        and is_open
        and spec.method.requires_batch
        and not test.batch_id
        and not observations
    )
    # The sample's holding time, where the method version states one: testing can be recorded
    # as started while it has not, and quality accepts a late start before the review.
    held = holding.of(test)
    can_start = "analyst" in user_roles and is_open and held is not None
    can_start = can_start and holding.start_refusal(test, held) is None
    can_accept_late, late_note = False, ""
    if held is not None and held.late and held.acceptance is None and "quality" in user_roles:
        late_note = (
            services.evidence_refusal(test) or holding.accept_refusal(request.user, test, held)
        ) or ""
        can_accept_late = not late_note
    # Isolates picked from a count in CFU or a presence or absence test of a lot, a stability
    # pull or a reassessment.
    takes_isolates = lot_isolates.takes_isolates(test)
    can_isolate = isolate_views.isolate_offer(request.user, test)
    isolate_rows = isolate_views.test_isolate_rows(test)
    isolate_subject = isolate_views.tested_for(test) if takes_isolates or isolate_rows else None
    plate_rows = plates.plate_rows(test, observations) if plate_count else []
    can_plate = (
        "analyst" in user_roles and is_open and bool(plate_count)
    ) and plates.start_refusal(test) is None
    for row in plate_rows:
        row["can_act"] = "analyst" in user_roles and is_open and row["plate_set"].is_open
    # Offered only when the add would be accepted; otherwise the header says why instead.
    batch_note, new_batch_url = "", ""
    if can_batch:
        refusal, batches = batch_offer(test)
        if refusal:
            batch_note, can_batch = refusal, False
        elif not batches:
            batch_note, can_batch = no_open_batch(spec.method), False
            new_batch_url = (
                reverse("analytical:batch_new")
                + "?"
                + urlencode({"method": spec.method.code, "revision": spec.method.revision})
            )
    linked_worksheets = []
    checklist = worksheet_note = worksheet_source = None
    if test.lot_id:
        linked_worksheets = worksheets.linked_worksheets(test)
        if "analyst" in user_roles and is_open and not contract:
            checklist, worksheet_source, worksheet_note = worksheets.for_test(request.user, test)
    return render(
        request,
        "analytical/test_detail.html",
        {
            "page_title": test.label,
            "test": test,
            "spec": spec,
            "linked_worksheets": linked_worksheets,
            "worksheet_checklist": checklist,
            "worksheet_note": worksheet_note,
            "worksheet_preparation": worksheet_source.record["preparation"]
            if worksheet_source
            else "",
            "mass": mass,
            # The guard band of a non-binary decision rule, beside the result's statement.
            "statement_band": (
                decision_rules.plain(spec.decision.band) if spec.is_non_binary else ""
            ),
            "spec_label": source_label(spec.source),
            "subject_closed": subject_closed,
            "observations": observations,
            "current_count": current_count,
            "units_due": units_due,
            "stages": stages,
            # A count judged by a sampling plan, and its samples in words, whether or not the
            # counts recorded can be judged.
            "plan": spec.is_staged and spec.stages.by_count,
            "plan_lines": spec.stages.lines(spec.unit)
            if spec.is_staged and spec.stages.by_count
            else [],
            # A disintegration test met at stage 1 needs no more units: they are not offered.
            "can_continue": bool(
                stages
                and stages["progress"].optional
                and not spec.stages.by_outcome
                and contract is None
                and "analyst" in user_roles
                and is_open
                and current_count < spec.most_units
                and (test.batch_id or not spec.method.requires_batch)
            ),
            "batch_status": batch_status,
            "children": children,
            "triggered": Investigation.objects.filter(test=test).first(),
            "history": history(test),
            "signatures": signatures(test),
            "can_record": "analyst" in user_roles
            and is_open
            and not plate_count
            and current_count < units_due
            and (test.batch_id or not spec.method.requires_batch),
            "takes_isolates": takes_isolates,
            "can_isolate": can_isolate,
            "isolate_rows": isolate_rows,
            "isolate_columns": isolate_views.ISOLATE_COLUMNS,
            "isolate_empty": isolate_views.TEST_EMPTY,
            "isolate_waits": isolate_subject.waits
            if isolate_subject and isolate_subject.is_open
            else "",
            "plate_count": plate_count,
            "plate_procedure": plates.procedure_text(plate_count) if plate_count else "",
            "plate_label": plates.procedure_label(plate_count) if plate_count else "",
            "tubes": bool(plate_count and plate_count.mpn),
            "plate_title": plate_count.vessels.capitalize() if plate_count else "",
            "plate_rows": plate_rows,
            "can_plate": can_plate,
            "can_correct": "analyst" in user_roles and is_open,
            "can_import": "analyst" in user_roles
            and is_open
            and imports.import_refusal(test) is None,
            "file_import": spec.method.file_import,
            "import_facts": imports.mapping_facts(spec.method.file_import)
            if spec.method.file_import
            else [],
            "import_problems": import_problems,
            "lot_findings": lot_findings,
            "lots_held": any(f["kind"] != "cleared" for f in lot_findings),
            "lots_kinds": {f["kind"] for f in lot_findings},
            "lots_tone": "danger" if any(f["kind"] != "cleared" for f in lot_findings) else "info",
            "can_assess": "quality" in user_roles,
            "quality_events": quality_events.panel(test),
            "imported_files": {o.source_file_id for o in observations if o.is_imported},
            "instrument_readings": instrument_readings,
            "reading_problems": reading_problems,
            "contract": contract,
            # A contract laboratory result of a time point of a dissolution test whose other time
            # points are tested on the same dosage units: a correction may add later units.
            "time_points": bool(contract is not None and stages and services.stage_siblings(test)),
            "contract_notice": contract_notice(contract),
            "supplier_result": supplier_label,
            "can_contract": can_contract and not current,
            "can_contract_correct": can_contract and contract is not None,
            "can_batch": can_batch,
            "batch_note": batch_note,
            "new_batch_url": new_batch_url,
            "can_submit": "analyst" in user_roles
            and is_open
            and spec.complete([o.reading for o in current])
            and qc_ready
            and not stage_note,
            "stage_note": stage_note,
            "complete": spec.complete([o.reading for o in current]),
            "qc_ready": qc_ready,
            "can_review": can_review,
            "review_note": review_note,
            "reviewer_asked": services.reviewer_asked(test),
            "reviewer_evidence": services.reviewer_evidence(test),
            "can_not_complete": can_not_complete,
            "not_completed_note": not_completed_note,
            "contract_note": contract_note,
            "not_completed": not_completed_view(test, children=children),
            "can_return": can_return,
            "held": held,
            "held_status": held.status(test.state) if held else None,
            # A late start not yet accepted, said to everyone; a deadline passed before any start.
            "late_text": holding.review_refusal(test, held)
            if held and test.state in holding.OPEN_STATES
            else "",
            "held_passed": bool(held and test.state == "open" and held.passed()),
            "can_start": can_start,
            "can_accept_late": can_accept_late,
            "late_note": late_note,
            # The quantity of sample the test used and what it was taken from.
            "sample_use": sample_use_views.test_panel(test, request.user),
            "submit_form": RevisionReasonForm(
                initial={"expected_revision": test.revision, "reason": "Results complete"}
            ),
        },
    )


def stage_view(spec, current, observations):
    """What the units of a test judged in stages show, for its page: the progress against the
    acceptance table and, on each observation, the stage it belongs to and whether it fails
    every stage on its own. None for any other test, or units the table cannot judge."""
    if not spec.is_staged:
        return None
    try:
        progress = spec.progress([o.reading for o in current])
    except stage_tests.StageTableError:
        return None
    totals = spec.stages.totals
    # Mass variation: each current unit's content as the latest stage judged estimated it.
    contents = dict(zip((o.pk for o in current), progress.contents, strict=False))
    for obs in observations:
        obs.stage = next((n for n, total in enumerate(totals, 1) if obs.replicate <= total), None)
        obs.recording_group = spec.stages.recording_group(obs.replicate)
        obs.in_limits = not spec.fails_alone(obs.reading, obs.replicate)
        obs.content = contents.get(obs.pk)
    first = progress.recorded + 1
    before = progress.stages[progress.reached - 2] if progress.reached > 1 else None
    plan = spec.stages.by_count
    return {
        "progress": progress,
        # A plan of sampling by attributes: one count for each sample, worded as samples.
        "plan": plan,
        "found": progress.stages[progress.recorded - 1].figures[0]
        if plan and progress.recorded
        else "",
        "lines": spec.stages.lines(spec.unit),
        "next_units": (first, progress.due) if progress.due > progress.recorded else None,
        # The stage that was not met, while the units of the next one are being recorded.
        "escalated": before.number
        if before is not None
        and before.status in (stage_tests.NOT_MET, stage_tests.UNDECIDED)
        and not progress.complete
        else None,
    }


def mass_view(test, spec, current):
    """For a test of mass variation, the assay result A its units are judged with: ``record``
    (``mass_variation.frozen``, or None), ``frozen`` when the submission froze it, otherwise
    the one that counts now, and ``refusal`` why none does. None for any other test."""
    if not spec.is_mass_variation:
        return None
    record, refusal = test.assay_result, None
    if not record and test.state == AnalyticalTest.State.OPEN:
        record, refusal = mass_variation.assay_for_units(test, current)
    return {
        "record": record,
        "frozen": bool(test.assay_result),
        # Closed before submission: no assay result was ever frozen, and none is looked up.
        "closed": not record and test.state != AnalyticalTest.State.OPEN,
        "refusal": refusal,
        "code": spec.assay_code,
        "unit": spec.reading_unit,
    }


FOLLOW_UP_TEXT = {
    services.REPEATED: 'The test is repeated by a linked test of the kind "repeat" under '
    "the same frozen requirement.",
    services.UNDER_INVESTIGATION: "The test belongs to {investigation}, which decides what "
    "follows: its conclusion, or another authorized retest within the specification's limit.",
    services.OPENS_INVESTIGATION: "The readings outside the limits open an investigation on "
    "this test. It holds the {subject} until quality concludes it; no repeat is assigned.",
}


def not_completed_view(test, children=()):
    """What the record that the test could not be completed says, for its page; None for any
    other test."""
    if test.state != AnalyticalTest.State.NOT_COMPLETED:
        return None
    record = test.not_completed_record
    signature = (
        ElectronicSignature.objects.filter(
            object_type="analytical.analyticaltest",
            object_id=str(test.pk),
            meaning="not_completed",
        )
        .select_related("audit_event")
        .order_by("-signed_at", "-pk")
        .first()
    )
    repeat = record.get("repeat") or {}
    investigation = record.get("investigation") or {}
    return {
        "cause": AnalyticalTest.NotCompletedCause(record["cause"]).label,
        "record": record,
        "signature": signature,
        "reason": signature.audit_event.reason if signature else "",
        "repeat": next((c for c in children if c.pk == repeat.get("test")), None),
        "investigation_id": investigation.get("id"),
        "investigation_label": investigation.get("label"),
    }


@login_required
@require_http_methods(["GET", "POST"])
def test_not_completed(request, pk):
    """Quality signs that an open test cannot be completed; what follows is shown first."""
    require_role(request.user, "quality")
    test = get_test(pk)
    back = reverse("analytical:test_detail", args=[test.pk])
    refusal = services.evidence_refusal(test) or services.not_completed_refusal(request.user, test)
    if refusal:
        return unavailable(request, refusal, back)
    outside = services.outside_limits(test)
    follow = services.not_completed_follow_up(test, outside)
    repeated = follow == services.REPEATED
    form = NotCompletedForm(
        request.POST or None,
        repeated=repeated,
        samples=None if test.lot_id is None else services.repeat_samples(test),
        material=test.material_taken,
        initial={"expected_revision": test.revision},
    )
    if request.method == "POST" and form.is_valid():
        data = {k: v for k, v in form.cleaned_data.items() if k != "signature_username"}
        if perform(
            form, lambda: services.record_not_completed(actor=request.user, test=test, **data)
        ):
            messages.success(request, f"{test.label} recorded as not completed.")
            return redirect("analytical:test_detail", pk=test.pk)
    current = list(test.current_observations())
    files = test.raw_files.count()
    subject = test.holder_word
    investigation = test.investigation.label if test.investigation_id else ""
    return sign_page(
        request,
        form,
        title=f"Record that {test.label} cannot be completed",
        submit="Sign: not completed",
        meaning="not completed",
        record=test,
        record_label=test.label,
        crumbs=test_crumbs(test, "Not completed"),
        cancel_url=back,
        summary=[
            *test_summary(test),
            *inspection_warning(test),
            ("Kind", test.get_kind_display()),
            (
                "Recorded",
                ", ".join(o.value_text for o in current) if current else "No result recorded",
            ),
            *([("Outside the limits", ", ".join(outside))] if outside else []),
            *(
                [
                    (
                        "Corrected readings",
                        "; ".join(
                            f"replicate {c['replicate']}: {c['recorded']} corrected to "
                            f"{c['corrected_to']} ({c['reason']})"
                            + (
                                " · the replaced reading was outside the limits"
                                if c["outside_limits"]
                                else ""
                            )
                            for c in replaced
                        ),
                    )
                ]
                if (replaced := services.corrections(test))
                else []
            ),
            *([("Raw-data files", f"{files} kept with the test")] if files else []),
            *([("QC batch", test.batch.number)] if test.batch_id else []),
            *(
                [
                    (
                        "Retest allowance",
                        "It holds readings or files, so it still counts toward the "
                        "specification's retests."
                        if test.observations.exists() or files or test.plate_sets.exists()
                        else "It holds no reading or file, so it will not count toward the "
                        "specification's retests.",
                        True,
                    )
                ]
                if test.investigation_id
                else []
            ),
            (
                "What follows",
                FOLLOW_UP_TEXT[follow].format(investigation=investigation, subject=subject),
                True,
            ),
        ],
    )


@login_required
@require_http_methods(["POST"])
def test_start(request, pk):
    """An analyst records that testing started on a test whose method version states a sample
    holding time."""
    require_role(request.user, "analyst")
    test = get_test(pk)
    back = reverse("analytical:test_detail", args=[test.pk])
    try:
        expected = int(request.POST.get("expected_revision", ""))
    except ValueError:
        expected = None
    if expected is None:
        return unavailable(request, services.STALE, back)
    try:
        start = holding.record_start(actor=request.user, test=test, expected_revision=expected)
    except ValidationError as exc:
        return unavailable(request, " ".join(exc.messages), back)
    messages.success(request, f"Testing of {test.label} started {holding.when(start.started_at)}.")
    return redirect(back)


@login_required
@require_http_methods(["GET", "POST"])
def test_late_start(request, pk):
    """Quality signs the acceptance of a test started after its sample's holding time."""
    require_role(request.user, "quality")
    test = get_test(pk)
    back = reverse("analytical:test_detail", args=[test.pk])
    held = holding.of(test)
    refusal = services.evidence_refusal(test) or holding.accept_refusal(request.user, test, held)
    if refusal:
        return unavailable(request, refusal, back)
    form = SigningForm(request.POST or None, initial={"expected_revision": test.revision})
    if request.method == "POST" and form.is_valid():
        data = {k: v for k, v in form.cleaned_data.items() if k != "signature_username"}
        if perform(form, lambda: holding.accept_late_start(actor=request.user, test=test, **data)):
            messages.success(request, f"Late start of {test.label} accepted.")
            return redirect("analytical:test_detail", pk=test.pk)
    condition = f", held at {held.time.condition}" if held.time.condition else ""
    return sign_page(
        request,
        form,
        title=f"Accept the late start of {test.label}",
        submit="Sign: accept the late start",
        meaning="late start accepted",
        record=test,
        record_label=test.label,
        crumbs=test_crumbs(test, "Late start"),
        cancel_url=back,
        summary=[
            *test_summary(test),
            *inspection_warning(test),
            ("Holding time", f"{held.time.text} from sampling{condition}"),
            ("Sample taken", held.held_from_text),
            ("Start by", holding.when(held.start_by)),
            ("Testing started", held.started_text),
            (
                "Late by",
                core_holding.lateness_text(held.late_by),
                True,
            ),
            (
                "What follows",
                "The result can then be reviewed as recorded; the investigation decides whether "
                "it is valid."
                if test.conforms is False
                else "The result can then be reviewed as recorded. If the sample may no longer "
                "give a valid result, do not sign: a reviewer returns the test and quality records "
                "that it cannot be completed, so that it is repeated.",
                True,
            ),
        ],
    )


def recording_group_summary(spec, replicate):
    """A guide to the first six Test B positions, including when correcting a unit."""
    group = spec.stages.recording_group(replicate) if spec.is_staged else None
    return [("Recording group", f"{group} of 2")] if group else []


@login_required
@require_http_methods(["GET", "POST"])
def observation_new(request, pk):
    require_role(request.user, "analyst")
    test = get_test(pk)
    back = reverse("analytical:test_detail", args=[test.pk])
    if test.state != "open" or services.subject_refusal(test):
        return unavailable(request, "This test is not accepting observations.", back)
    if refusal := services.supplier_refusal(test):
        return unavailable(request, refusal, back)
    if test.contract_source() is not None:
        return unavailable(request, services.REPORTED, back)
    if test.spec.plate_count is not None:
        return unavailable(request, services.counted_only(test.spec), back)
    if test.spec.method.requires_batch and not test.batch_id:
        return unavailable(request, "Add this test to a QC batch before recording results.", back)
    spec = test.spec
    replicate = test.current_observations().count() + 1
    if replicate > spec.most_units:
        return unavailable(
            request,
            services.all_recorded(test.spec),
            back,
        )
    if refusal := services.stage_decided_refusal(test.spec, test.current_observations()):
        return unavailable(request, refusal, back)
    if refusal := mass_variation.recording_refusal(test, list(test.current_observations())):
        return unavailable(request, refusal, back)
    choices, hold = bench_choices(test.spec.method)
    if hold:
        return unavailable(request, hold, back)
    worksheet_facts = []
    linked = "worksheet" in request.GET
    if linked:
        key = request.GET["worksheet"]
        if not CANONICAL_ID.fullmatch(key) or len(request.GET.getlist("worksheet")) != 1:
            return unavailable(request, worksheet_readings.REVIEW, back)
        sheet = get_object_or_404(worksheets.worksheets(), pk=key, test=test)
        source = worksheets.linked_source(sheet)
        if refusal := worksheet_readings.refusal(request.user, sheet, source):
            return unavailable(request, refusal, back)
        worksheet_facts = [
            (
                "Reviewed worksheet",
                f"{sheet.identifier} · revision {sheet.revision} · {sheet.title}",
            ),
            ("Checklist", str(sheet.checklist)),
        ]
        form = WorksheetReadingForm(
            request.POST if request.method == "POST" else None,
            sheet=sheet,
            source=source,
            spec=test.spec,
            choices=choices,
        )
    else:
        if "worksheet_token" in request.POST or "worksheet" in request.POST:
            return unavailable(request, worksheet_readings.REVIEW, back)
        form = ReadingForm(
            request.POST or None,
            spec=spec,
            choices=choices,
            expected_revision=test.revision
            if spec.unit_plan or spec.stages == stage_tests.TEST_B_TABLE
            else None,
        )
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data.get("expected_revision", test.revision) != test.revision:
            return unavailable(request, services.STALE, back)
        if perform(
            form,
            lambda: services.record_observation(actor=request.user, test=test, **form.cleaned_data),
        ):
            messages.success(request, "Observation recorded.")
            return redirect("analytical:test_detail", pk=test.pk)
        if not linked:
            readings.drop_refused(form, test.spec)
    stage = (
        next(n for n, total in enumerate(spec.stages.totals, 1) if replicate <= total)
        if spec.is_staged
        else None
    )
    plan = stage and spec.stages.by_count
    if linked:
        title = f"Record reading in Testing · {test.label}"
    elif plan:
        title = f"Record the count of sample {replicate} · {test.label}"
    else:
        title = f"Record {'unit' if stage else test.reading_label} {replicate} · {test.label}"
    return action_page(
        request,
        form,
        title=title,
        submit="Record observation",
        crumbs=test_crumbs(test, "Record observation"),
        cancel_url=reverse("analytical:test_detail", args=[test.pk]),
        summary=[
            *test_summary(test),
            *worksheet_facts,
            *([("Unit", spec.reading_unit)] if spec.reading_unit else []),
            *(
                [
                    (
                        "Sample" if plan else "Stage",
                        f"{stage} of {len(spec.stages.stages)}: "
                        + spec.stages.lines(spec.unit)[stage - 1][1],
                    )
                ]
                if stage
                else []
            ),
            *([("Counted", spec.stages.counted.capitalize())] if plan else []),
            *recording_group_summary(spec, replicate),
            *calculation_summary(spec),
        ],
        reading_options=None if linked else readings.form_options(test, form),
    )


@login_required
@require_http_methods(["GET", "POST"])
def observation_correct(request, pk):
    require_role(request.user, "analyst")
    observation = get_object_or_404(Observation.objects.select_related("test"), pk=pk)
    test = get_test(observation.test_id)
    if test.state != "open" or Observation.objects.filter(supersedes=observation).exists():
        return unavailable(
            request,
            "Only current observations of open tests can be corrected.",
            reverse("analytical:test_detail", args=[test.pk]),
        )
    if observation.contract is not None:
        return unavailable(
            request,
            services.CONTRACT_REPLICATE,
            reverse("analytical:test_detail", args=[test.pk]),
        )
    if test.spec.plate_count is not None:
        return unavailable(
            request,
            services.counted_only(test.spec),
            reverse("analytical:test_detail", args=[test.pk]),
        )
    choices, hold = bench_choices(test.spec.method)
    if hold:
        return unavailable(request, hold, reverse("analytical:test_detail", args=[test.pk]))
    form = ReadingCorrectionForm(
        request.POST or None,
        spec=test.spec,
        choices=choices,
        initial={"raw_reference": observation.raw_reference},
    )
    if request.method == "POST" and form.is_valid():
        if perform(
            form,
            lambda: services.correct_observation(
                actor=request.user, observation=observation, **form.cleaned_data
            ),
        ):
            messages.success(request, "Correction recorded; the original value is preserved.")
            return redirect("analytical:test_detail", pk=test.pk)
        readings.drop_refused(form, test.spec)
    return action_page(
        request,
        form,
        title=(
            f"Correct the count of sample {observation.replicate} · {test.label}"
            if test.spec.is_staged and test.spec.stages.by_count
            else f"Correct {test.reading_label} {observation.replicate} · {test.label}"
        ),
        submit="Correct observation",
        crumbs=test_crumbs(test, "Correct observation"),
        cancel_url=reverse("analytical:test_detail", args=[test.pk]),
        summary=[
            *test_summary(test),
            *recording_group_summary(test.spec, observation.replicate),
            (
                "Result being corrected",
                f"{observation.value_text} {observation.unit}".strip(),
            ),
            *(
                [("What was observed", observation.observed_text)]
                if observation.observed_text
                else []
            ),
            *([("Inputs being corrected", inputs_text(observation))] if observation.inputs else []),
            ("Original record", observation.raw_reference),
            *calculation_summary(test.spec),
        ],
        reading_options=readings.form_options(test, form),
    )


@login_required
@require_http_methods(["GET", "POST"])
def contract_result(request, pk):
    """Record, or correct as a whole, the result a contract laboratory reported for a test."""
    require_role(request.user, "analyst")
    test = get_test(pk)
    back = reverse("analytical:test_detail", args=[test.pk])
    current = list(test.current_observations().order_by("replicate", "pk"))
    assay, refusal = services.contract_entry(test, current)
    refusal = services.subject_refusal(test) or refusal or services.supplier_refusal(test)
    if refusal:
        return unavailable(request, refusal, back)
    spec = test.spec
    if refusal := ContractResultForm.size_refusal(spec):
        return unavailable(request, refusal, back)
    laboratories, hold = contract_choices(spec.method.code)
    if hold:
        return unavailable(request, hold, back)
    correcting = bool(current)
    initial = {"expected_revision": test.revision}
    if assay:
        initial["expected_assay_id"] = assay["test"]
    if correcting:
        initial.update(ContractResultForm.initial_from(test, current, assay=assay))
        # The laboratory already relied on stays selectable, so a transcription error can be
        # corrected whatever has happened to its approval since.
        recorded = current[0].contract["laboratory"]
        if recorded.get("id") not in {pk for pk, _ in laboratories}:
            label = f"{recorded.get('code', '')} · {recorded.get('name', '')} · as recorded"
            laboratories = [(recorded.get("id"), label), *laboratories]
    if not laboratories:
        return unavailable(request, no_contract_laboratory(spec.method.code), back)
    form = ContractResultForm(
        request.POST or None,
        spec=spec,
        laboratories=laboratories,
        correcting=correcting,
        recorded=len(current),
        initial=initial,
    )
    if request.method == "POST" and form.is_valid():
        if perform(
            form,
            lambda: services.record_contract_result(
                actor=request.user, test=test, **form.cleaned_data
            ),
        ):
            messages.success(
                request,
                "Contract laboratory result corrected; the result recorded before is kept."
                if correcting
                else "Contract laboratory result recorded.",
            )
            return redirect("analytical:test_detail", pk=test.pk)
    action = "Correct" if correcting else "Record"
    replicates = spec.replicates
    if spec.is_staged:
        # The acceptance table itself is the summary's Acceptance.
        time_points = bool(services.stage_siblings(test))
        units = [
            (
                "What the report states",
                services.contract_units_text(spec, len(current), time_points),
            )
        ]
    else:
        units = [
            (
                "Sample units" if spec.unit_plan else "Replicates",
                f"{replicates}: the report must state "
                + ("it" if replicates == 1 else "each of them"),
            )
        ]
    return action_page(
        request,
        form,
        title=f"{action} contract laboratory result · {test.label}",
        submit=f"{action} contract laboratory result",
        crumbs=test_crumbs(test, f"{action} contract laboratory result"),
        cancel_url=back,
        summary=[
            *test_summary(test),
            ("Method", f"{spec.method.code} revision {spec.method.revision}"),
            *units,
            *([("Reviewed assay result A", mass_variation.described(assay))] if assay else []),
            *(
                [
                    ("Result being corrected", readings_text(test)),
                    ("Reported by", contract_text(current[0].contract)),
                    ("Report kept at", current[0].raw_reference),
                ]
                if correcting
                else []
            ),
            (
                "What is checked",
                "The laboratory needs a signed approval for this method that covers the date of "
                "its report. Its batch QC, instruments, reagents and any calculation inputs "
                "stay in its own report, which the reviewer checks."
                + (
                    " A correction keeps the approval if the laboratory, report and assay stay "
                    "the same and no units are added."
                    if correcting and assay
                    else " A correction that keeps the laboratory and the report keeps the "
                    "approval already relied on."
                    if correcting
                    else ""
                ),
            ),
        ],
    )


def batch_offer(test):
    """(refusal, batches): why the test cannot be added to a QC batch ("" when it can), and the
    open batches the locked add would accept (same predicates; rechecked on submit). The test
    record's header and test_batch both read it, so the header never offers an add the page then
    refuses."""
    method = test.spec.method
    refusal = (
        services.subject_refusal(test)
        or services.batching_refusal(test)
        or services.supplier_refusal(test)
    )
    if not refusal and not method.requires_batch:
        refusal = "This test cannot be added to a QC batch."
    if refusal:
        return refusal, QCBatch.objects.none()
    batches = QCBatch.objects.filter(state="open", method_code=method.code).order_by("-pk")
    return "", batches.filter(
        pk__in=[
            b.pk for b in batches if b.method_spec == method and not services.batch_join_refusal(b)
        ]
    )


def no_open_batch(method):
    return f"No open QC batch accepting tests uses {method.code} revision {method.revision}."


@login_required
@require_http_methods(["GET", "POST"])
def test_batch(request, pk):
    require_role(request.user, "analyst")
    test = get_test(pk)
    method = test.spec.method
    back = reverse("analytical:test_detail", args=[test.pk])
    refusal, batches = batch_offer(test)
    if refusal:
        return unavailable(request, refusal, back)
    if not batches:
        return unavailable(request, f"{no_open_batch(method)} Create one first.", back)
    form = BatchAssignForm(request.POST or None, batches=batches)
    if request.method == "POST" and form.is_valid():
        if perform(
            form,
            lambda: services.assign_to_batch(actor=request.user, test=test, **form.cleaned_data),
        ):
            messages.success(request, "Test added to the QC batch.")
            return redirect("analytical:test_detail", pk=test.pk)
    return action_page(
        request,
        form,
        title=f"Add {test.label} to a QC batch",
        submit="Add to batch",
        crumbs=test_crumbs(test, "Add to QC batch"),
        cancel_url=reverse("analytical:test_detail", args=[test.pk]),
        summary=[*test_summary(test), ("Method", f"{method.code} revision {method.revision}")],
    )


def test_submit(request, test):
    """POST on the test record: submit complete results for independent review."""
    require_role(request.user, "analyst")
    form = RevisionReasonForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter a reason to submit the results.")
        return redirect("analytical:test_detail", pk=test.pk)
    try:
        submitted, investigation = services.submit_test(
            actor=request.user, test=test, **form.cleaned_data
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return redirect("analytical:test_detail", pk=test.pk)
    if investigation:
        held = f"lot {test.lot.number}" if test.lot_id else test.material_text
        messages.warning(
            request,
            f"Out of specification: {investigation.label} opened and {held} is held until "
            "it is concluded.",
        )
        return redirect("analytical:investigation_detail", pk=investigation.pk)
    messages.success(request, "Results submitted for independent review.")
    return redirect("analytical:test_detail", pk=submitted.pk)


@login_required
@require_http_methods(["GET", "POST"])
def test_return(request, pk):
    require_role(request.user, "reviewer")
    test = get_test(pk)
    refusal = services.subject_refusal(test) or services.return_refusal(request.user, test)
    if refusal:
        return unavailable(request, refusal, reverse("analytical:test_detail", args=[test.pk]))
    form = RevisionReasonForm(request.POST or None, initial={"expected_revision": test.revision})
    if request.method == "POST" and form.is_valid():
        if perform(
            form, lambda: services.return_test(actor=request.user, test=test, **form.cleaned_data)
        ):
            messages.success(request, "Test returned to the analyst.")
            return redirect("analytical:test_detail", pk=test.pk)
    return action_page(
        request,
        form,
        title=f"Return {test.label} for correction",
        submit="Return test",
        crumbs=test_crumbs(test, "Return test"),
        cancel_url=reverse("analytical:test_detail", args=[test.pk]),
        summary=[
            *test_summary(test),
            *assay_summary(test),
            ("Reportable", test.reportable_with_unit),
        ],
    )


@login_required
@require_http_methods(["GET", "POST"])
def test_review(request, pk):
    require_role(request.user, "reviewer")
    test = get_test(pk)
    # Preflight with the service's own predicate so no PIN form is offered for an impossible
    # signature; the signing service rechecks everything under lock.
    refusal = services.evidence_refusal(test) or services.review_refusal(request.user, test)
    if refusal:
        return unavailable(request, refusal, reverse("analytical:test_detail", args=[test.pk]))
    form = SigningForm(request.POST or None, initial={"expected_revision": test.revision})
    if request.method == "POST" and form.is_valid():
        data = {k: v for k, v in form.cleaned_data.items() if k != "signature_username"}
        if perform(form, lambda: services.review_test(actor=request.user, test=test, **data)):
            messages.success(request, f"Signed review recorded for {test.label}.")
            return redirect("analytical:test_detail", pk=test.pk)
    return sign_page(
        request,
        form,
        title=f"Sign review · {test.label}",
        submit="Sign and review",
        meaning="reviewed",
        record=test,
        record_label=test.label,
        crumbs=test_crumbs(test, "Sign review"),
        cancel_url=reverse("analytical:test_detail", args=[test.pk]),
        summary=[
            *test_summary(test),
            *inspection_warning(test),
            ("Sample units" if test.spec.unit_plan else "Replicates", readings_text(test)),
            *assay_summary(test),
            *imported_summary(test),
            *readings_summary(test),
            *sample_use_summary(test),
            *(
                [
                    ("Reported by contract laboratory", contract_text(source)),
                    *(
                        [("Approval revoked", notice)]
                        if (notice := contract_notice(source))
                        else []
                    ),
                ]
                if (source := test.contract_source())
                else []
            ),
            *(
                [("Mean", f"{plain(test.mean_value)} {test.spec.unit}")]
                if test.mean_value is not None
                else []
            ),
            (
                "Reportable",
                test.reportable_with_unit
                + (" · conforms" if test.conforms else " · OUT OF SPECIFICATION"),
            ),
        ],
    )


# Batches ------------------------------------------------------------------------------------


def batch_crumbs(batch, current=None):
    crumbs = [("QC batches", reverse("analytical:batch_list"))]
    if current:
        return [
            *crumbs,
            (batch.number, reverse("analytical:batch_detail", args=[batch.pk])),
            (current, None),
        ]
    return [*crumbs, (batch.number, None)]


def requested_method(request, methods, earlier):
    """The method choice named by ?method=<code>&revision=<n> (a test record's "New QC batch"),
    when it is one of the choices offered; else none."""
    code, revision = request.GET.get("method", ""), request.GET.get("revision", "")
    if code in methods and str(methods[code]["revision"]) == revision:
        return code
    if any(c == code and str(r) == revision for c, r in earlier):
        return f"{code}@{revision}"
    return None


@login_required
@require_http_methods(["GET", "POST"])
def batch_new(request):
    require_role(request.user, "analyst")
    methods = batch_methods()
    # Earlier revisions that tests in progress are frozen to: a lot keeps its frozen versions.
    earlier = sorted(services.earlier_batch_methods())
    form = BatchForm(
        request.POST or None,
        methods=sorted(methods.items()),
        earlier=earlier,
        initial={"method_code": requested_method(request, methods, earlier)},
    )
    if request.method == "POST" and form.is_valid():
        batch = perform(
            form, lambda: services.create_batch(actor=request.user, **form.batch_data())
        )
        if batch:
            messages.success(request, f"QC batch {batch.number} created.")
            return redirect("analytical:batch_detail", pk=batch.pk)
    return action_page(
        request,
        form,
        title="New QC batch",
        submit="Create batch",
        crumbs=[("QC batches", reverse("analytical:batch_list")), ("New QC batch", None)],
        cancel_url=reverse("analytical:batch_list"),
        held=""
        if methods or earlier
        else "No approved batch method is available; batches are held.",
    )


@login_required
def batch_detail(request, pk):
    access(request.user)
    batch = get_object_or_404(QCBatch.objects.select_related("created_by"), pk=pk)
    status, checks = batch.qc_status()
    corrections = batch.qc_results.filter(supersedes__isnull=False).select_related(
        "supersedes", "recorded_by"
    )
    user_roles = roles(request.user)
    frozen = qc_frozen(batch)
    return render(
        request,
        "analytical/batch_detail.html",
        {
            "page_title": batch.number,
            "batch": batch,
            "status": status,
            "checks": checks,
            "corrections": corrections,
            "tests": batch.tests.select_related("lot", "sample", *PULL).order_by("pk"),
            "history": history(batch),
            "signatures": signatures(batch),
            "frozen": frozen,
            "can_qc": "analyst" in user_roles and not frozen,
            "can_reject": "reviewer" in user_roles and batch.state == "open" and status == "failed",
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def qc_record(request, pk, code):
    require_role(request.user, "analyst")
    batch = get_object_or_404(QCBatch, pk=pk)
    check = qc_check(batch, code)
    if qc_frozen(batch):
        return unavailable(
            request,
            "QC entries for this batch are closed.",
            reverse("analytical:batch_detail", args=[batch.pk]),
        )
    choices, hold = bench_choices(batch.method_spec)
    if hold:
        return unavailable(request, hold, reverse("analytical:batch_detail", args=[batch.pk]))
    form = ObservationForm(request.POST or None, choices=choices, method=batch.method_spec)
    if request.method == "POST" and form.is_valid():
        if perform(
            form,
            lambda: services.record_qc(
                actor=request.user, batch=batch, check_code=code, **form.cleaned_data
            ),
        ):
            messages.success(request, f"{check.name} recorded.")
            return redirect("analytical:batch_detail", pk=batch.pk)
    return action_page(
        request,
        form,
        title=f"Record {check.name} · {batch.number}",
        submit="Record QC result",
        crumbs=batch_crumbs(batch, "Record QC result"),
        cancel_url=reverse("analytical:batch_detail", args=[batch.pk]),
        summary=[
            ("Batch", batch.number),
            ("QC check", check.name),
            ("Acceptance", limits_text(check)),
            ("Unit", check.unit),
        ],
    )


def qc_frozen(batch):
    return batch.state != "open" or services.results_submitted(batch)


def qc_check(batch, code):
    try:
        return batch.method_spec.check(code)
    except ValidationError as exc:
        raise Http404("Unknown QC check") from exc


@login_required
@require_http_methods(["GET", "POST"])
def qc_correct(request, pk):
    require_role(request.user, "analyst")
    result = get_object_or_404(QCResult.objects.select_related("batch"), pk=pk)
    batch = result.batch
    check = qc_check(batch, result.check_code)
    if qc_frozen(batch) or QCResult.objects.filter(supersedes=result).exists():
        return unavailable(
            request,
            "This QC result can no longer be corrected.",
            reverse("analytical:batch_detail", args=[batch.pk]),
        )
    choices, hold = bench_choices(batch.method_spec)
    if hold:
        return unavailable(request, hold, reverse("analytical:batch_detail", args=[batch.pk]))
    form = CorrectionForm(
        request.POST or None,
        choices=choices,
        method=batch.method_spec,
        initial={"raw_reference": result.raw_reference},
    )
    if request.method == "POST" and form.is_valid():
        if perform(
            form,
            lambda: services.correct_qc(actor=request.user, qc_result=result, **form.cleaned_data),
        ):
            messages.success(request, "QC correction recorded; the original value is preserved.")
            return redirect("analytical:batch_detail", pk=batch.pk)
    return action_page(
        request,
        form,
        title=f"Correct {check.name} · {batch.number}",
        submit="Correct QC result",
        crumbs=batch_crumbs(batch, "Correct QC result"),
        cancel_url=reverse("analytical:batch_detail", args=[batch.pk]),
        summary=[
            ("QC check", check.name),
            ("Acceptance", limits_text(check)),
            ("Value being corrected", f"{result.value_text} {result.unit}"),
        ],
    )


@login_required
@require_http_methods(["GET", "POST"])
def batch_reject(request, pk):
    require_role(request.user, "reviewer")
    batch = get_object_or_404(QCBatch, pk=pk)
    if batch.state != "open" or batch.qc_status()[0] != "failed":
        return unavailable(
            request,
            "Only an open batch with failed QC can be rejected.",
            reverse("analytical:batch_detail", args=[batch.pk]),
        )
    form = SigningForm(request.POST or None, initial={"expected_revision": batch.revision})
    if request.method == "POST" and form.is_valid():
        data = {k: v for k, v in form.cleaned_data.items() if k != "signature_username"}
        if perform(form, lambda: services.reject_batch(actor=request.user, batch=batch, **data)):
            reruns = batch.tests.filter(state=AnalyticalTest.State.INVALIDATED).exists()
            messages.success(
                request,
                f"{batch.number} rejected; linked reruns were created."
                if reruns
                else f"{batch.number} rejected; no test was invalidated, so no rerun was created.",
            )
            return redirect("analytical:batch_detail", pk=batch.pk)
    status, _ = batch.qc_status()
    return sign_page(
        request,
        form,
        title=f"Reject QC batch · {batch.number}",
        submit="Sign and reject",
        meaning="rejected",
        record=batch,
        record_label=batch.number,
        crumbs=batch_crumbs(batch, "Reject batch"),
        cancel_url=reverse("analytical:batch_detail", args=[batch.pk]),
        summary=[
            ("Batch", batch.number),
            ("QC status", status.capitalize()),
            (
                "Tests invalidated",
                batch.tests.exclude(state__in=sorted(services.CLOSED_BY_RECORD))
                .exclude(pull__state="missed")
                .exclude(pull__study__state__in=["completed", "terminated"])
                .exclude(reassessment__state__in=["concluded", "withdrawn"])
                .exclude(cleaning_sample__verification__state="concluded")
                # A rejected lot keeps its tests as the rejection froze them.
                .exclude(lot__state__in=sorted(services.DECIDED_WITHOUT_RELEASE))
                .count(),
            ),
            (
                "Effect",
                "Each test is invalidated with a linked rerun; any out-of-limit "
                "value opens an investigation.",
            ),
        ],
    )


# Investigations -----------------------------------------------------------------------------


def investigation_crumbs(inv, current=None):
    crumbs = [("Investigations", reverse("analytical:investigation_list"))]
    if current:
        return [
            *crumbs,
            (inv.label, reverse("analytical:investigation_detail", args=[inv.pk])),
            (current, None),
        ]
    return [*crumbs, (inv.label, None)]


def get_investigation(pk):
    return get_object_or_404(
        Investigation.objects.select_related(
            "lot", "test", "test__sample", "opened_by", *(f"test__{name}" for name in PULL)
        ),
        pk=pk,
    )


def investigation_summary(inv, recorded=None):
    """The investigation's facts on its action pages; with ``recorded``, its nonconformance."""
    summary = [
        ("Investigation", f"{inv.label} · {inv.get_phase_display()}"),
        (inv.test.subject_heading, inv.test.subject_text)
        if inv.lot_id is None
        else ("Lot", inv.lot.number),
        ("Trigger", inv.trigger),
    ]
    if recorded is not None:
        summary.append(("Nonconformance", nonconformances.label(recorded)))
    return [*summary, ("Record revision", inv.revision)]


@login_required
def investigation_detail(request, pk):
    access(request.user)
    inv = get_investigation(pk)
    user_roles = roles(request.user)
    item = handoff.current(inv)
    original = inv.test
    tests = [original, *inv.tests.select_related("sample", *PULL).order_by("pk")]
    for test in tests:
        test.values = readings_text(test)
    # Quality's signed steps are offered only when the server would accept them: the same
    # refusals authorize and conclude check; otherwise the header says why instead.
    can_decide = "quality" in user_roles and inv.is_open
    authorize_note = conclude_note = ""
    if can_decide:
        subject = services.subject_refusal(original)
        authorize_note = subject or services.authorize_refusal(request.user, inv, original) or ""
        conclude_note = (
            services.evidence_refusal(original)
            or services.conclude_refusal(request.user, inv, original, tests[1:])
            or ""
        )
    return render(
        request,
        "analytical/investigation_detail.html",
        {
            "page_title": inv.label,
            "inv": inv,
            "tests": tests,
            "entries": inv.entries.select_related("author"),
            "history": history(inv, *nonconformances.rows(inv)),
            "signatures": signatures(inv),
            "can_enter": bool(user_roles & {"analyst", "reviewer", "quality"}) and inv.is_open,
            "can_escalate": bool(user_roles & {"reviewer", "quality"})
            and inv.phase == "laboratory",
            "can_decide": can_decide,
            # Quality's next step is the conclusion once nothing refuses it; recording an entry
            # would make them an investigator and bar them from concluding, so it is never
            # quality's primary action.
            "authorize_note": authorize_note,
            "conclude_note": conclude_note,
            "used": services.retests_used(inv),
            "allowed": original.spec.max_retests,
            # The nonconformance recorded, as the signed conclusion kept it once concluded.
            "nonconformance": nonconformances.shown(
                nonconformances.current(inv), inv.nonconformance
            ),
            "lab_ops_request": item,
            "lab_ops_status": lab_ops_views.status_fact(item),
            "can_cancel_handoff": (
                "quality" in user_roles and inv.is_open and item and item.active and not item.number
            ),
            "can_record_nonconformance": (
                bool(user_roles & {"reviewer", "quality"})
                and inv.is_open
                and not (item and item.active)
            ),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def entry_new(request, pk):
    require_role(request.user, "analyst", "reviewer", "quality")
    inv = get_investigation(pk)
    if not inv.is_open:
        return unavailable(
            request,
            "This investigation is closed.",
            reverse("analytical:investigation_detail", args=[inv.pk]),
        )
    form = EntryForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if perform(
            form,
            lambda: services.add_entry(actor=request.user, investigation=inv, **form.cleaned_data),
        ):
            messages.success(request, "Investigation entry recorded.")
            return redirect("analytical:investigation_detail", pk=inv.pk)
    return action_page(
        request,
        form,
        title=f"Record entry · {inv.label}",
        submit="Record entry",
        crumbs=investigation_crumbs(inv, "Record entry"),
        cancel_url=reverse("analytical:investigation_detail", args=[inv.pk]),
        summary=investigation_summary(inv),
    )


@login_required
@require_http_methods(["GET", "POST"])
def escalate(request, pk):
    require_role(request.user, "reviewer", "quality")
    inv = get_investigation(pk)
    if inv.phase != "laboratory":
        return unavailable(
            request,
            "Only a Phase I investigation can be escalated.",
            reverse("analytical:investigation_detail", args=[inv.pk]),
        )
    recorded = nonconformances.current(inv)
    item = handoff.current(inv)
    offer_manual = recorded is None and not (item and item.active)
    form = EscalateForm(
        request.POST or None,
        initial={"expected_revision": inv.revision},
        offer_nonconformance=offer_manual,
        offer_lab_ops=offer_manual
        and not item
        and (
            bool(request.POST.get(nc_forms.SEVERITY))
            if request.method == "POST"
            else lab_ops.enabled()
        ),
    )
    if request.method == "POST" and form.is_valid():
        if perform(
            form,
            lambda: services.escalate(actor=request.user, investigation=inv, **form.cleaned_data),
        ):
            messages.success(request, f"{inv.label} escalated to a full investigation.")
            return redirect("analytical:investigation_detail", pk=inv.pk)
    return action_page(
        request,
        form,
        title=f"Escalate {inv.label}",
        submit="Escalate investigation",
        crumbs=investigation_crumbs(inv, "Escalate"),
        cancel_url=reverse("analytical:investigation_detail", args=[inv.pk]),
        summary=investigation_summary(inv, recorded)
        + ([("Nonconformance", item.summary)] if item and item.active else []),
    )


@login_required
@require_http_methods(["GET", "POST"])
def authorize(request, pk):
    require_role(request.user, "quality")
    inv = get_investigation(pk)
    refusal = services.subject_refusal(inv.test) or services.authorize_refusal(
        request.user, inv, inv.test
    )
    if refusal:
        return unavailable(
            request, refusal, reverse("analytical:investigation_detail", args=[inv.pk])
        )
    if inv.lot_id is None:
        # A stability pull or a reassessment has no other sample: only a retest of the
        # material taken for it.
        samples = None
    else:
        used = AnalyticalTest.objects.filter(sample__lot=inv.lot_id).values("sample_id")
        fresh = Sample.objects.filter(lot_id=inv.lot_id).exclude(pk__in=used)
        # A sample whose receipt holds its tests is not offered: the signature would refuse it.
        allowed = services.replacement_sample_ids(inv.test)
        if allowed is not None:
            fresh = fresh.filter(pk__in=allowed)
        refusals = sample_refusals(inv.lot, list(fresh), set())
        held = [pk for pk, reason in refusals.items() if reason]
        samples = fresh.exclude(pk__in=held).order_by("-pk")
    form = RetestForm(
        request.POST or None,
        samples=samples,
        material=inv.test.material_taken,
        initial={"expected_revision": inv.revision},
    )
    if request.method == "POST" and form.is_valid():
        data = {k: v for k, v in form.cleaned_data.items() if k != "signature_username"}
        if perform(
            form, lambda: services.authorize_retest(actor=request.user, investigation=inv, **data)
        ):
            messages.success(request, "Retest authorized; the linked test is ready to record.")
            return redirect("analytical:investigation_detail", pk=inv.pk)
    return sign_page(
        request,
        form,
        title=f"Authorize retest · {inv.label}",
        submit="Sign and authorize",
        meaning="authorized",
        record=inv,
        record_label=inv.label,
        crumbs=investigation_crumbs(inv, "Authorize retest"),
        cancel_url=reverse("analytical:investigation_detail", args=[inv.pk]),
        summary=[
            *investigation_summary(inv),
            (
                "Allowance",
                f"{services.retests_used(inv)} of "
                f"{inv.test.spec.max_retests} "
                + ("retests used" if inv.lot_id is None else "retests or resamples used"),
            ),
        ],
    )


@login_required
@require_http_methods(["GET", "POST"])
def conclude(request, pk):
    require_role(request.user, "quality")
    inv = get_investigation(pk)
    refusal = services.evidence_refusal(inv.test) or services.conclude_refusal(
        request.user, inv, inv.test, list(inv.tests.all())
    )
    if refusal:
        return unavailable(
            request, refusal, reverse("analytical:investigation_detail", args=[inv.pk])
        )
    recorded = nonconformances.current(inv)
    item = handoff.current(inv)
    if item and item.stopped:
        return unavailable(
            request,
            nonconformances.STOPPED,
            reverse("analytical:investigation_detail", args=[inv.pk]),
        )
    form = ConcludeForm(
        request.POST or None,
        initial={"expected_revision": inv.revision},
        offer_nonconformance=recorded is None and not (item and item.active),
    )
    if request.method == "GET" and not recorded and not item and lab_ops.enabled():
        nc_forms.request_link(
            form,
            reverse("analytical:investigation_nonconformance", args=[inv.pk])
            + "?lab_ops=request&step=conclusion",
        )
    if request.method == "POST" and form.is_valid():
        data = {k: v for k, v in form.cleaned_data.items() if k != "signature_username"}
        if perform(form, lambda: services.conclude(actor=request.user, investigation=inv, **data)):
            messages.success(request, f"{inv.label} concluded.")
            return redirect("analytical:investigation_detail", pk=inv.pk)
    return sign_page(
        request,
        form,
        title=f"Conclude {inv.label}",
        submit="Sign conclusion",
        meaning="concluded",
        record=inv,
        record_label=inv.label,
        crumbs=investigation_crumbs(inv, "Conclude"),
        cancel_url=reverse("analytical:investigation_detail", args=[inv.pk]),
        summary=[
            *investigation_summary(inv, recorded),
            *inspection_warning(inv.test),
            *([("Nonconformance", item.summary)] if item and item.active else []),
        ],
    )


def _request_lab_ops(request, inv):
    detail = reverse("analytical:investigation_detail", args=[inv.pk])
    if not inv.is_open or handoff.current(inv) or nonconformances.current(inv):
        return unavailable(request, "This record cannot request a Lab Ops nonconformance.", detail)
    if request.method == "GET" and not lab_ops.enabled():
        return unavailable(request, lab_ops.UNAVAILABLE, detail)
    form = nc_forms.RequestForm(
        request.POST or None,
        initial={
            "expected_revision": inv.revision,
            "step": nc_forms.request_step(request.GET.get("step")),
        },
    )
    if (
        request.method == "POST"
        and form.is_valid()
        and perform(
            form,
            lambda: handoff.request_from_record(
                actor=request.user, subject=inv, **form.cleaned_data
            ),
        )
    ):
        messages.success(request, "Nonconformance request saved. Waiting for Lab Ops.")
        return redirect(detail)
    return action_page(
        request,
        form,
        title=f"{handoff.REQUEST} · {inv.label}",
        submit=handoff.REQUEST,
        crumbs=investigation_crumbs(inv, handoff.REQUEST),
        cancel_url=detail,
        summary=investigation_summary(inv),
    )


def _cancel_lab_ops(request, inv, item, detail):
    require_role(request.user, "quality")
    if item.number and request.method == "GET":
        return unavailable(request, "A delivered Lab Ops request cannot be cancelled.", detail)
    form = nc_forms.CancelRequestForm(
        request.POST or None, initial={"expected_revision": inv.revision}
    )
    if (
        request.method == "POST"
        and form.is_valid()
        and perform(
            form, lambda: handoff.cancel(actor=request.user, subject=inv, **form.cleaned_data)
        )
    ):
        messages.success(request, "Lab Ops request cancelled. You can enter a reference by hand.")
        return redirect(detail)
    return action_page(
        request,
        form,
        title=f"{handoff.CANCEL} · {inv.label}",
        submit=handoff.CANCEL,
        crumbs=investigation_crumbs(inv, handoff.CANCEL),
        cancel_url=detail,
        summary=[*investigation_summary(inv), ("Nonconformance", item.summary)],
    )


@login_required
@require_http_methods(["GET", "POST"])
def investigation_nonconformance(request, pk):
    """Record the investigation's nonconformance from its record, or correct the one recorded."""
    require_role(request.user, "reviewer", "quality")
    inv = get_investigation(pk)
    if request.GET.get("lab_ops") == "request":
        return _request_lab_ops(request, inv)
    detail = reverse("analytical:investigation_detail", args=[inv.pk])
    if not inv.is_open:
        return unavailable(request, "This investigation is closed.", detail)
    item = handoff.current(inv)
    if item and item.active:
        return _cancel_lab_ops(request, inv, item, detail)
    recorded = nonconformances.current(inv)
    initial = {"expected_revision": inv.revision}
    if recorded is not None:
        initial |= {
            nonconformances.SYSTEM: recorded.system,
            nonconformances.NUMBER: recorded.number,
            nonconformances.LINK: recorded.link,
        }
    form = ReferenceForm(
        request.POST or None,
        initial=initial,
        correcting=recorded is not None,
        initial_system="" if recorded else nonconformance_last_system(),
    )
    if request.method == "GET" and not item and not recorded and lab_ops.enabled():
        nc_forms.request_link(form, request.path + "?lab_ops=request")
    title = "Correct nonconformance" if recorded else "Record nonconformance"
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        if perform(
            form,
            lambda: services.record_nonconformance(
                actor=request.user,
                investigation=inv,
                expected_revision=data["expected_revision"],
                entered=data["nonconformance"],
                reason=data.get("reason", ""),
            ),
        ):
            messages.success(
                request,
                f"Nonconformance of {inv.label} {'corrected' if recorded else 'recorded'}.",
            )
            return redirect(detail)
    return action_page(
        request,
        form,
        title=f"{title} · {inv.label}",
        submit=title,
        crumbs=investigation_crumbs(inv, title),
        cancel_url=detail,
        summary=investigation_summary(inv, recorded),
    )
