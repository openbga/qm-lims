"""The home page and its tabs. QC flow: the QC flow as work queues (lot, samples, results,
review, disposition, certificate). The role dashboards' frame is quality/role_dashboards.py.

Each queue aggregates its count and oldest date over the queryset used by its linked list.
All results reviewed evaluates candidate lots and checks their standing supplier evidence in
Python before aggregation. The default source reads that evidence in batches. QC flow counts
are lab-wide for every reader role. The services decide who may act. A lot can sit in two
queues. A stage total is the sum of its queues.
"""

from dataclasses import dataclass

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Exists, Min, OuterRef, Q, Subquery
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from core.services import require_role

from . import role_dashboards
from .models import Lot, LotReceipt, Sample, SupplierCertificate, SupplierResultAcceptance
from .role_dashboards import Queue


@dataclass
class Lane:
    key: str
    label: str
    icon: str
    queues: list

    @property
    def total(self):
        return sum(queue.count for queue in self.queues)


def queue(label, queryset, oldest_field, *, tone, status="", url=""):
    """One aggregate query: the count and, when the queue has a date, its oldest."""
    if oldest_field is None:
        return Queue(label, queryset.count(), None, tone, status, url)
    values = queryset.aggregate(n=Count("pk"), oldest=Min(oldest_field))
    return Queue(label, values["n"], values["oldest"], tone, status, url)


# The lot queues, by the key the material lot list filters on (?queue=<key>): the dashboard
# counts lot_queue(key) and links to the list filtered by the same queryset.
LOT_QUEUES = {
    "not-assigned": "Requirements not assigned",
    "applicability-hold": "Applicability hold",
    "no-supplier-certificate": "Supplier certificate not recorded",
    "awaiting-sampling": "Awaiting sampling",
    "untested-samples": "Samples without assigned tests",
    "supplier-results": "Supplier results awaiting acceptance",
    "results-reviewed": "All results reviewed",
    "investigation": "Blocked by an investigation",
    "certificate": "Certificates to issue",
}


def _quarantine(lots=None):
    from sampling.models import LotAssignment

    latest = LotAssignment.objects.filter(lot=OuterRef("pk")).order_by("-assigned_at", "-id")
    lots = Lot.objects.all() if lots is None else lots
    return lots.filter(state="quarantine").annotate(
        requirement_status=Subquery(latest.values("status")[:1])
    )


def _not_assigned():
    return _quarantine().filter(requirement_status__isnull=True)


def _applicability_hold():
    return _quarantine().filter(requirement_status="hold")


def _no_supplier_certificate():
    supplied = LotReceipt.objects.filter(
        lot=OuterRef("pk"), corrected_by__isnull=True, source="supplier"
    )
    certificate = SupplierCertificate.objects.filter(
        lot=OuterRef("pk"), corrected_by__isnull=True, withdrawal__isnull=True
    )
    return _quarantine().filter(Exists(supplied), ~Exists(certificate))


def _awaiting_sampling():
    from sampling.models import SamplingRecord

    return _quarantine().filter(
        ~Exists(Sample.objects.filter(lot=OuterRef("pk"))),
        ~Exists(SamplingRecord.objects.filter(lot=OuterRef("pk"))),
        requirement_status="ready",
    )


def _untested_samples():
    from analytical.models import AnalyticalTest

    # A sample whose receipt awaits assessment or was rejected takes no tests yet or ever.
    return _quarantine().filter(
        Exists(
            Sample.objects.filter(lot=OuterRef("pk"))
            .filter(~Exists(AnalyticalTest.objects.filter(sample=OuterRef("pk"))))
            .exclude(receipt__status__in=("pending", "rejected"))
        )
    )


def _supplier_results():
    return _quarantine().filter(
        Exists(SupplierResultAcceptance.objects.filter(lot=OuterRef("pk"), state="proposed"))
    )


def lots_with_results_reviewed(lots=None):
    from analytical.gates import nothing_left_to_answer

    # The release gate's own reading of the lot's tests and supplier results: every result
    # reviewed or answered by a supplier's result the gate counts, nothing in progress or
    # awaiting a reviewer, no open investigation (analytical.gates.nothing_left_to_answer).
    return nothing_left_to_answer(_quarantine(lots).filter(requirement_status="ready"))


def _investigation():
    from analytical.models import Investigation

    return _quarantine().filter(
        Exists(
            Investigation.objects.filter(lot=OuterRef("pk")).filter(
                ~Q(phase="closed") | Q(outcome="confirmed")
            )
        )
    )


def _certificate():
    from reporting.models import Report

    from . import dates

    # Lots that can take a certificate: not expired, not due for retest, still in use.
    return dates.usable(
        dates.annotate_in_force(Lot.objects.filter(state="released")), dates.today()
    ).filter(~Exists(Report.objects.filter(lot=OuterRef("pk"), state="issued")))


_BUILDERS = {
    "not-assigned": _not_assigned,
    "applicability-hold": _applicability_hold,
    "no-supplier-certificate": _no_supplier_certificate,
    "awaiting-sampling": _awaiting_sampling,
    "untested-samples": _untested_samples,
    "supplier-results": _supplier_results,
    "results-reviewed": lots_with_results_reviewed,
    "investigation": _investigation,
    "certificate": _certificate,
}


def lot_queue(key):
    """The Lot queryset of one of LOT_QUEUES (lazy, except that "results-reviewed" reads which
    lots rely on a supplier's result when built). Each reads only the modules it needs:
    the certificate queue reporting, the tests and investigation queues testing, and so on."""
    return _BUILDERS[key]()


def lot_queues():
    """{key: Lot queryset} for every one of LOT_QUEUES (as lazy as ``lot_queue``)."""
    return {key: lot_queue(key) for key in LOT_QUEUES}


def lanes():
    from analytical.models import AnalyticalTest, Investigation
    from analytical.views import TEST_FILTERS
    from reporting.models import RecipientNotification, Report
    from sampling.sample_views import receipts_to_assess
    from sampling.views import deviation_to_assess

    lots = lot_queues()
    lot_list = reverse("quality:lot_list")
    tests = reverse("analytical:test_list")

    def lot_queue(key, oldest="created_at", **options):
        return queue(LOT_QUEUES[key], lots[key], oldest, url=f"{lot_list}?queue={key}", **options)

    def test_queue(key, label, oldest, **options):
        return queue(
            label,
            AnalyticalTest.objects.filter(TEST_FILTERS[key][1]),
            oldest,
            url=f"{tests}?state={key}",
            **options,
        )

    return [
        Lane(
            "lots",
            "Lots",
            "box-seam",
            [
                lot_queue("not-assigned", tone="warning", status="Not assigned"),
                lot_queue("applicability-hold", tone="warning", status="Applicability hold"),
                lot_queue("no-supplier-certificate", tone="info"),
            ],
        ),
        Lane(
            "samples",
            "Samples",
            "eyedropper",
            [
                lot_queue("awaiting-sampling", tone="neutral", status="Requirements assigned"),
                queue(
                    "Sampling deviations to assess",
                    deviation_to_assess(),
                    "created_at",
                    tone="warning",
                    status="Awaiting quality assessment",
                    url=reverse("sampling:lots") + "?status=deviation",
                ),
                # The sample list's own "Awaiting quality assessment" filter: receipts whose
                # checks found a deviation, of samples not disposed of, of lots in quarantine.
                queue(
                    "Sample receipts to assess",
                    receipts_to_assess(),
                    "waiting_since",
                    tone="warning",
                    status="Awaiting quality assessment",
                    url=reverse("sampling:sample_list") + "?status=pending",
                ),
                lot_queue("untested-samples", tone="neutral"),
            ],
        ),
        Lane(
            "results",
            "Results",
            "clipboard2-data",
            [
                test_queue("open", "Tests open", "created_at", tone="neutral", status="Open"),
                queue(
                    "Out of specification, investigation open",
                    Investigation.objects.exclude(phase="closed"),
                    "opened_at",
                    tone="danger",
                    status="Investigation open",
                    url=reverse("analytical:investigation_list") + "?state=open",
                ),
                test_queue(
                    "repeats",
                    "Retests and resamples not done",
                    "created_at",
                    tone="progress",
                ),
            ],
        ),
        Lane(
            "review",
            "Review",
            "clipboard2-check",
            [
                test_queue(
                    "submitted",
                    "Awaiting review",
                    "evaluated_at",
                    tone="info",
                    status="Awaiting review",
                ),
                lot_queue("supplier-results", tone="info", status="Awaiting acceptance"),
            ],
        ),
        Lane(
            "disposition",
            "Disposition",
            "clipboard-check",
            [
                lot_queue("results-reviewed", tone="success", status="Complete"),
                lot_queue("investigation", tone="warning", status="Blocked"),
            ],
        ),
        Lane(
            "certificates",
            "Certificates",
            "file-earmark-check",
            [
                lot_queue("certificate", tone="neutral", status="Not issued"),
                # The certificate list's own "Awaiting notification" filter, over the same base.
                queue(
                    "Withdrawn, no recipient notification recorded",
                    Report.objects.filter(state="withdrawn").filter(
                        ~Exists(RecipientNotification.objects.filter(report=OuterRef("pk")))
                    ),
                    "withdrawn_at",
                    tone="warning",
                    status="Awaiting notification",
                    url=reverse("reporting:list") + "?status=awaiting_notification",
                ),
            ],
        ),
    ]


def gates():
    """Retest, stability and laboratory queues, from the same base and filters as the lists
    they link to."""
    from impact.models import Assessment
    from laboratory.eligibility import equipment_filter, equipment_queryset
    from laboratory.models import ReagentLot
    from planning.services import due_filter, open_work
    from stability.models import Hold, Pull
    from stability.views import _pull_filter

    from . import dates

    today = timezone.localdate()
    pulls = Pull.objects.all()  # the pull list's own base: its filters decide what is due
    pull_list = reverse("stability:pull_list")
    # The material lot list's own base and Dates filter, on the same local date.
    lots = dates.annotate_in_force(Lot.objects.all())
    lot_list = reverse("quality:lot_list")
    on = dates.today()
    return [
        queue(
            "Retest due",
            dates.filter_in_force(lots, dates.RETEST_DUE, on),
            "date_retest",
            tone="warning",
            status="Retest due",
            url=f"{lot_list}?dates={dates.RETEST_DUE}",
        ),
        queue(
            "Reassessments open",
            dates.filter_in_force(lots, dates.REASSESSING, on),
            "created_at",
            tone="progress",
            status="Reassessment open",
            url=f"{lot_list}?dates={dates.REASSESSING}",
        ),
        queue(
            "Impact assessments open",
            Assessment.objects.filter(state=Assessment.State.OPEN),
            "started_at",
            tone="progress",
            status="Open",
            url=reverse("impact:list") + "?status=open",
        ),
        queue(
            "Tests overdue",
            due_filter(open_work(), "overdue", today),
            "due",
            tone="danger",
            status="Overdue",
            url=reverse("planning:work_list") + "?due=overdue",
        ),
        queue(
            "Pulls overdue",
            _pull_filter(pulls, "overdue", today),
            "due_date",
            tone="danger",
            status="Overdue",
            url=f"{pull_list}?status=overdue",
        ),
        queue(
            "Pulls due now",
            _pull_filter(pulls, "due", today),
            "due_date",
            tone="warning",
            status="Due now",
            url=f"{pull_list}?status=due",
        ),
        queue(
            "Pulls awaiting acceptance",
            _pull_filter(pulls, "pulled", today),
            "due_date",
            tone="info",
            status="Awaiting acceptance",
            url=f"{pull_list}?status=pulled",
        ),
        queue(
            "Active holds",
            Hold.objects.filter(state=Hold.State.ACTIVE),
            "placed_at",
            tone="hold",
            status="Active",
            url=reverse("stability:hold_list") + "?status=active",
        ),
        queue(
            "Calibration overdue",
            equipment_filter(equipment_queryset(today), "overdue", today),
            None,
            tone="danger",
            status="Calibration overdue",
            url=reverse("laboratory:equipment_list") + "?status=overdue",
        ),
        queue(
            "Reagent lots awaiting release",
            ReagentLot.objects.filter(state="received"),
            "received_on",
            tone="info",
            status=ReagentLot.State.RECEIVED.label,
            url=reverse("laboratory:reagent_list") + "?status=received",
        ),
    ]


def has_reader_role(user):
    from accounts.services import ROLES

    return user.groups.filter(name__in=ROLES).exists()


@login_required
@require_GET
def home(request):
    """The home page: the tab chosen (``?tab=``, from the tabs) or last chosen while it is still
    offered, else the first role dashboard the person holds, else QC flow. An account with no
    role goes to Account access."""
    if not has_reader_role(request.user):
        return redirect("accounts:access")
    chosen = role_dashboards.choose(request, request.GET.get("tab", ""))
    return redirect(chosen or role_dashboards.home_url(request))


@login_required
@require_GET
def flow(request):
    """QC flow: the QC flow's queues, recently received lots, stability and lab gates."""
    from . import route
    from .views import access

    if not has_reader_role(request.user):
        return redirect("accounts:access")
    access(request.user)
    held = role_dashboards.held_roles(request.user)
    lanes_found = lanes()
    recent = list(
        route.annotate_route(Lot.objects.select_related("rules").order_by("-created_at", "-pk"))[:8]
    )
    for lot in recent:
        lot.route = route.list_route(lot)
        lot.route_summary = route.summary(lot.route)
        lot.hold_labels = route.hold_labels(lot)
    return render(
        request,
        "quality/dashboard.html",
        {
            "page_title": "QC flow",
            "tabs": role_dashboards.tabs(request.user, role_dashboards.FLOW, held),
            "lanes": lanes_found,
            "total": sum(lane.total for lane in lanes_found),
            "recent": recent,
            "gates": gates(),
            "can_receive": "analyst" in held,
        },
    )


@login_required
@require_GET
def analyst(request):
    """The analyst's dashboard, served only to a holder of the analyst role."""
    from .analyst_dashboard import SECTIONS

    require_role(request.user, "analyst")
    held = role_dashboards.held_roles(request.user)
    return render(
        request,
        "quality/role_dashboard.html",
        {
            "page_title": "Analyst dashboard",
            "tabs": role_dashboards.tabs(request.user, "analyst", held),
            "sections": role_dashboards.calculate(SECTIONS, request.user, held),
            "can_receive": True,
        },
    )


@login_required
@require_GET
def reviewer(request):
    """The reviewer's dashboard, served only to a holder of the reviewer role."""
    from .reviewer_dashboard import SECTIONS

    require_role(request.user, "reviewer")
    held = role_dashboards.held_roles(request.user)
    return render(
        request,
        "quality/role_dashboard.html",
        {
            "page_title": "Reviewer dashboard",
            "tabs": role_dashboards.tabs(request.user, "reviewer", held),
            "sections": role_dashboards.calculate(SECTIONS, request.user, held),
            "can_receive": "analyst" in held,
        },
    )


@login_required
@require_GET
def quality(request):
    """The quality dashboard, served only to a holder of the quality role."""
    from .quality_dashboard import SECTIONS

    require_role(request.user, "quality")
    held = role_dashboards.held_roles(request.user)
    return render(
        request,
        "quality/role_dashboard.html",
        {
            "page_title": "Quality dashboard",
            "tabs": role_dashboards.tabs(request.user, "quality", held),
            "sections": role_dashboards.calculate(SECTIONS, request.user, held),
            "can_receive": "analyst" in held,
        },
    )


@login_required
@require_GET
def auditor(request):
    """The auditor's read-only oversight dashboard."""
    from .oversight_dashboard import AUDITOR_SECTIONS

    require_role(request.user, "auditor")
    held = role_dashboards.held_roles(request.user)
    return render(
        request,
        "quality/role_dashboard.html",
        {
            "page_title": "Auditor dashboard",
            "tabs": role_dashboards.tabs(request.user, "auditor", held),
            "sections": role_dashboards.calculate(AUDITOR_SECTIONS, request.user, held),
        },
    )


@login_required
@require_GET
def administrator(request):
    """The administrator's read-only oversight dashboard."""
    from .oversight_dashboard import ADMIN_SECTIONS

    require_role(request.user, "admin")
    held = role_dashboards.held_roles(request.user)
    return render(
        request,
        "quality/role_dashboard.html",
        {
            "page_title": "Administrator dashboard",
            "tabs": role_dashboards.tabs(request.user, "admin", held),
            "sections": role_dashboards.calculate(ADMIN_SECTIONS, request.user, held),
            "can_receive": "analyst" in held,
        },
    )
