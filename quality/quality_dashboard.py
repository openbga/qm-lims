"""The quality dashboard: which decisions, assessments and approvals wait for me, which
investigations are open, which signals nobody has picked up, which dates block work, and the
laboratory figures for the last two complete 90-day periods.

Every queue counts through the function its linked list filters with, so each count is the rows
the list shows when it is opened (planning/tests/test_quality_dashboard.py); the approvals total
is the sum of its kinds and opens no list. Lots and approvals count only what this person may
decide or sign, by the rule of the signing itself: a lot is left out when both its release and
its rejection would refuse them (an author of its records; a release reserved for a
qualification they lack still leaves them the rejection), and a draft when its approval would
(its author or editor, a recorder, the person qualified). Refusals that apply to everyone (a
missing reference, an active hold, the rest of the release gate) are not applied: the record
still waits. Certificates to issue and withdrawn certificates are the laboratory's, not
filtered by person: issuing checks its signer when it is signed. Assessments, investigations
and impact assessments show how many wait longer than their attention threshold
(planning.Threshold); without one, only ages. A queue of a module the deployment does not
install is left out.
"""

from dataclasses import dataclass
from datetime import timedelta

from django.apps import apps
from django.db.models import Count, F, Min, Q
from django.urls import reverse

from core.display import display_number
from planning.services import FIGURE_READERS

from .reviewer_dashboard import _days, link
from .role_dashboards import Body, Queue, Section

QUALITY = ("quality",)


def _threshold(kind):
    from planning.services import threshold_days

    return threshold_days(kind)


def _cutoff(days, today, dated):
    """Waiting since before this is waiting more than ``days`` calendar days."""
    from .reviewer_dashboard import _start

    cutoff = today - timedelta(days=days)
    return cutoff if dated else _start(cutoff)


def counted(
    label,
    rows,
    url,
    *,
    today=None,
    days=None,
    oldest_label="Oldest",
    dated=False,
    empty="",
    tone="neutral",
    status="",
):
    """One queue row over ``rows`` annotated with ``waiting_since``: one aggregate query of its
    count, its oldest and, with a threshold of ``days``, the part waiting longer."""
    extra = {}
    if days:
        extra["too_long"] = Count("pk", filter=Q(waiting_since__lt=_cutoff(days, today, dated)))
    found = rows.aggregate(n=Count("pk"), oldest=Min("waiting_since"), **extra)
    parts = ()
    if days and found["too_long"]:
        parts = ((f"{display_number(found['too_long'])} waiting over {_days(days)}", "warning"),)
    return Queue(
        label,
        found["n"],
        found["oldest"],
        tone=tone,
        status=status,
        url=url,
        parts=parts,
        oldest_label=oldest_label,
        oldest_format="Y-m-d" if dated else "Y-m-d H:i T",
        empty=empty,
    )


def listed(label, rows, url, *, oldest=None, oldest_label="Oldest", empty="", dated=True):
    """One queue row over rows the list builds in Python (a list or a queryset already
    evaluated): their number and the oldest of ``oldest`` (rows -> date)."""
    rows = list(rows)
    times = [t for t in (oldest(r) for r in rows) if t is not None] if oldest else []
    return Queue(
        label,
        len(rows),
        min(times) if times else None,
        url=url,
        oldest_label=oldest_label,
        oldest_format="Y-m-d" if dated else "Y-m-d H:i T",
        empty=empty,
    )


def _no_threshold(*kinds):
    from planning.models import Waiting

    names = [Waiting(kind).label.lower() for kind in kinds]
    if not names:
        return ""
    which = " or ".join(names)
    return f"No attention threshold for {which} is set, so only ages are shown."


def installed(module):
    return apps.is_installed(module)


# --- Decisions waiting --------------------------------------------------------------------------


def decisions(user, today, now):
    from .dashboard import lot_queue
    from .services import lots_to_decide
    from .views import MY_DECISIONS

    queues = [
        counted(
            "Lots awaiting my decision",
            lots_to_decide(user),
            link("quality:lot_list", queue=MY_DECISIONS),
            oldest_label="Oldest lot recorded",
            tone="success",
            status="All results reviewed",
            empty="No lot with every result reviewed awaits your decision.",
        ),
    ]
    if installed("reporting"):
        from reporting.models import Report
        from reporting.views import STATUS_FILTERS

        queues += [
            counted(
                "Certificates to issue",
                lot_queue("certificate").annotate(waiting_since=F("created_at")),
                link("quality:lot_list", queue="certificate"),
                oldest_label="Oldest lot recorded",
                empty="Every released lot in use has its certificate.",
            ),
            counted(
                "Withdrawn certificates, no recipient notification recorded",
                Report.objects.annotate(**_notified())
                .filter(STATUS_FILTERS["awaiting_notification"])
                .annotate(waiting_since=F("withdrawn_at")),
                link("reporting:list", status="awaiting_notification"),
                oldest_label="Oldest withdrawal",
                tone="warning",
                status="Awaiting notification",
                empty="Every withdrawn certificate has a recipient notification recorded.",
            ),
        ]
    return Body(queues)


def _notified():
    from django.db.models import Exists, OuterRef

    from reporting.models import RecipientNotification

    return {"notified": Exists(RecipientNotification.objects.filter(report=OuterRef("pk")))}


# --- Assessments waiting ------------------------------------------------------------------------


def assessments(user, today, now):
    from planning.models import Waiting

    days = _threshold(Waiting.QUALITY_ASSESSMENT)
    queues = []
    if installed("sampling"):
        from sampling.sample_views import receipts_to_assess
        from sampling.views import deviation_to_assess

        queues += [
            counted(
                "Sampling deviations to assess",
                deviation_to_assess(),
                link("sampling:lots", status="deviation"),
                today=today,
                days=days,
                oldest_label="Oldest deviation recorded",
                tone="warning",
                status="Awaiting quality assessment",
                empty="No sampling deviation awaits assessment.",
            ),
            counted(
                "Sample receipts to assess",
                receipts_to_assess(),
                link("sampling:sample_list", status="pending"),
                today=today,
                days=days,
                oldest_label="Oldest receipt",
                tone="warning",
                status="Awaiting quality assessment",
                empty="No sample receipt awaits assessment.",
            ),
        ]
    if installed("stability"):
        from stability.excursions import awaiting

        queues.append(
            counted(
                "Storage excursions to review",
                awaiting().annotate(waiting_since=F("recorded_at")),
                link("stability:excursion_list", status="awaiting"),
                today=today,
                days=days,
                oldest_label="Oldest recorded",
                tone="warning",
                status="Awaiting review",
                empty="No storage excursion awaits review.",
            )
        )
    if installed("stability") and installed("planning"):
        from planning import reminders

        # The Reminders list of summary reviews within "Today": due now or overdue.
        due = reminders.reminders(today, 0, "stability_summary", user=user)
        queues.append(
            Queue(
                "Stability summaries due for review",
                len(due),
                min((r.on for r in due), default=None),
                tone="danger" if any(r.on < today for r in due) else "warning",
                status="Due today or overdue",
                url=link("planning:reminders", kind="stability_summary", within=0),
                oldest_label="Earliest due",
                oldest_format="Y-m-d",
                empty="No stability summary is due for review.",
            )
        )
    return Body(queues, note="" if days else _no_threshold(Waiting.QUALITY_ASSESSMENT))


# --- Approvals waiting for me -------------------------------------------------------------------


@dataclass(frozen=True)
class Approval:
    """One kind of record awaiting approval: the list it opens with Awaiting my approval and the
    function that list filters with ((user) -> rows annotated with waiting_since)."""

    key: str
    label: str
    module: str
    rows: str  # "app.module.function"
    url_name: str

    def queryset(self, user):
        from importlib import import_module

        path, name = self.rows.rsplit(".", 1)
        return getattr(import_module(path), name)(user)


APPROVALS = (
    Approval(
        "specifications",
        "Specifications",
        "catalog",
        "catalog.views.specifications_to_approve",
        "catalog:specifications",
    ),
    Approval(
        "methods", "Methods", "catalog", "catalog.views.methods_to_approve", "catalog:methods"
    ),
    Approval(
        "plans", "Sampling plans", "sampling", "sampling.views.plans_to_approve", "sampling:plans"
    ),
    Approval("rules", "Rule sets", "core", "core.views.rules_to_approve", "core:rules"),
    Approval(
        "suitability",
        "Method suitability",
        "catalog",
        "catalog.evidence_views.evidence_to_approve",
        "catalog:evidence_list",
    ),
    Approval(
        "monitoring-limits",
        "Monitoring limits",
        "monitoring",
        "monitoring.views.points_to_approve",
        "monitoring:point_list",
    ),
    Approval(
        "trend-limits",
        "Trend limits",
        "trending",
        "trending.views.charts_to_approve",
        "trending:chart_list",
    ),
    Approval(
        "protocols",
        "Stability protocols",
        "stability",
        "stability.views.protocols_to_approve",
        "stability:protocol_list",
    ),
    Approval(
        "stability-reports",
        "Stability reports",
        "stability",
        "stability.report_views.reports_to_sign",
        "stability:report_list",
    ),
    Approval(
        "staff",
        "Staff and equipment qualifications",
        "laboratory",
        "laboratory.views.qualifications_to_approve",
        "laboratory:qualification_list",
    ),
    Approval(
        "suppliers",
        "Supplier qualifications",
        "suppliers",
        "suppliers.views.suppliers_to_approve",
        "suppliers:list",
    ),
    Approval(
        "contract",
        "Contract laboratory approvals",
        "laboratory",
        "laboratory.contract_views.laboratories_to_approve",
        "laboratory:contract_laboratory_list",
    ),
    Approval(
        "use",
        "Intended use",
        "validation",
        "validation.views.uses_to_accept",
        "validation:use_list",
    ),
    Approval(
        "rehearsals",
        "Rehearsals",
        "validation",
        "validation.views.rehearsals_to_accept",
        "validation:rehearsal_list",
    ),
)


def approvals(user, today, now):
    """One count of everything awaiting this person's approval, then each kind that has some."""
    kinds = []
    for approval in APPROVALS:
        if not installed(approval.module):
            continue
        kinds.append(
            counted(
                approval.label,
                approval.queryset(user),
                link(approval.url_name, status="mine"),
            )
        )
    waiting = [queue for queue in kinds if queue.count]
    oldest = [queue.oldest for queue in waiting if queue.oldest is not None]
    # The total is the sum of the kinds below it; no single list holds them all, so it opens
    # none (docs/pages/quality-quality-dashboard.md).
    total = Queue(
        "Awaiting my approval",
        sum(queue.count for queue in waiting),
        min(oldest) if oldest else None,
        oldest_label="Oldest",
        oldest_format="Y-m-d H:i T",
        empty="Nothing awaits your approval.",
    )
    return Body([total, *waiting])


# --- Open investigations ------------------------------------------------------------------------


def investigations(user, today, now):
    from planning.models import Waiting

    days = _threshold(Waiting.INVESTIGATION)
    impact_days = _threshold(Waiting.IMPACT_ASSESSMENT)
    queues = []
    unset = []
    if installed("analytical"):
        from analytical.models import Investigation
        from analytical.views import filter_investigations

        for phase, label in (
            (Investigation.Phase.LABORATORY, "Out of specification, phase I laboratory"),
            (Investigation.Phase.FULL, "Out of specification, phase II full-scale"),
        ):
            queues.append(
                counted(
                    label,
                    filter_investigations(Investigation.objects.all(), "open", phase).annotate(
                        waiting_since=F("opened_at")
                    ),
                    link("analytical:investigation_list", state="open", phase=phase),
                    today=today,
                    days=days,
                    oldest_label="Oldest opened",
                    tone="danger",
                    status="Investigation open",
                    empty="No investigation is open in this phase.",
                )
            )
    if installed("impact"):
        from impact.models import Assessment

        queues.append(
            counted(
                "Impact assessments open",
                Assessment.objects.filter(state=Assessment.State.OPEN).annotate(
                    waiting_since=F("started_at")
                ),
                link("impact:list", status="open"),
                today=today,
                days=impact_days,
                oldest_label="Oldest started",
                tone="progress",
                status="Open",
                empty="No impact assessment is open.",
            )
        )
        if not impact_days:
            unset.append(Waiting.IMPACT_ASSESSMENT)
    if installed("monitoring"):
        from monitoring.models import Investigation as MonitoringInvestigation

        queues.append(
            counted(
                "Monitoring investigations open",
                MonitoringInvestigation.objects.filter(
                    state=MonitoringInvestigation.State.OPEN
                ).annotate(waiting_since=F("opened_at")),
                link("monitoring:investigation_list", status="open"),
                today=today,
                days=days,
                oldest_label="Oldest opened",
                tone="danger",
                status="Investigation open",
                empty="No investigation of an excursion or a trend alert is open.",
            )
        )
    if installed("trending"):
        from trending.models import Evaluation

        queues.append(
            counted(
                "Out-of-trend evaluations open",
                Evaluation.objects.filter(state=Evaluation.State.OPEN).annotate(
                    waiting_since=F("opened_at")
                ),
                link("trending:evaluation_list", status="open"),
                today=today,
                days=days,
                oldest_label="Oldest opened",
                tone="warning",
                status="Evaluation open",
                empty="No out-of-trend evaluation is open.",
            )
        )
    from .events import due_events

    queues.append(
        counted(
            "Deviations and corrective actions due",
            due_events(today).annotate(waiting_since=F("due_on")),
            reverse("quality:events_due"),
            oldest_label="Earliest due date",
            dated=True,
            tone="warning",
            status="Due",
            empty="No linked deviation or corrective action is due.",
        )
    )

    if all(installed(m) for m in ("nonconformances", "analytical", "impact")):
        from nonconformances import followup, lab_ops

        if lab_ops.configured():
            queues.append(
                counted(
                    followup.TITLE,
                    followup.open_records(user),
                    reverse("impact:lab_ops_open"),
                    oldest_label="Oldest conclusion",
                    status="Open at last check",
                    empty="No concluded record has a nonconformance last checked as open.",
                )
            )
    if not days and any(installed(m) for m in ("analytical", "monitoring", "trending")):
        unset.insert(0, Waiting.INVESTIGATION)
    return Body(queues, note=_no_threshold(*unset))


# --- Unassigned signals -------------------------------------------------------------------------


def signals(user, today, now):
    queues = []
    if installed("trending"):
        from trending.views import charts_with_open_alerts

        queues.append(
            counted(
                "Charts with out-of-trend alerts not evaluated",
                _plain(charts_with_open_alerts()),
                link("trending:chart_list", status="alerts"),
                empty="Every out-of-trend alert has an evaluation.",
            )
        )
    if installed("monitoring"):
        from monitoring import services as monitoring
        from monitoring import trends
        from monitoring.plan_views import schedules_missed

        queues.append(
            counted(
                "Monitoring excursions without an investigation",
                monitoring.open_excursions().annotate(waiting_since=F("sample__taken_at")),
                link("monitoring:excursion_list", status="open"),
                oldest_label="Oldest sample taken",
                tone="danger",
                status="No investigation",
                empty="Every monitoring excursion has an investigation.",
            )
        )
        queues.append(
            listed(
                "Trend alerts without an investigation",
                trends.open_alerts().values(),
                link("monitoring:trend_list", status="open"),
                oldest=lambda alert: alert.taken_at,
                oldest_label="Oldest sample taken",
                dated=False,
                empty="Every monitoring trend alert has an investigation.",
            )
        )
        queues.append(
            counted(
                "Schedules with missed samples without a reason",
                schedules_missed(today=today),
                link("monitoring:schedule_list", status="missed"),
                oldest_label="Earliest missed",
                dated=True,
                empty="No missed monitoring sample lacks a reason.",
            )
        )
    return Body(queues)


def _plain(rows):
    """Rows without an age of their own: counted, with no oldest."""
    from django.db.models import DateTimeField, Value

    return rows.annotate(waiting_since=Value(None, output_field=DateTimeField()))


# --- Dates that block work ----------------------------------------------------------------------


def blocking_dates(user, today, now):
    from . import dates
    from .models import Lot

    lots = dates.annotate_in_force(Lot.objects.all())
    on = dates.today()
    horizon = f"Retest or expiry within {dates.SOON_DAYS} days"
    queues = [
        counted(
            "Retest due",
            dates.filter_in_force(lots, dates.RETEST_DUE, on).annotate(
                waiting_since=F("date_retest")
            ),
            link("quality:lot_list", dates=dates.RETEST_DUE),
            oldest_label="Earliest retest date",
            dated=True,
            tone="warning",
            status="Retest due",
            empty="No lot is due for retest.",
        ),
        counted(
            "Expired",
            dates.filter_in_force(lots, dates.EXPIRED, on).annotate(waiting_since=F("date_expiry")),
            link("quality:lot_list", dates=dates.EXPIRED),
            oldest_label="Earliest expiry date",
            dated=True,
            tone="danger",
            status="Expired",
            empty="No lot in quarantine or released has expired.",
        ),
        counted(
            horizon,
            _plain(dates.filter_in_force(lots, dates.SOON, on)),
            link("quality:lot_list", dates=dates.SOON),
            empty=f"No lot's retest or expiry date falls within {dates.SOON_DAYS} days.",
        ),
    ]
    if installed("stability"):
        from stability.models import Hold

        queues.append(
            counted(
                "Active holds",
                Hold.objects.filter(state=Hold.State.ACTIVE).annotate(waiting_since=F("placed_at")),
                link("stability:hold_list", status="active"),
                oldest_label="Oldest placed",
                tone="hold",
                status="Active",
                empty="No hold is active.",
            )
        )
    if installed("laboratory"):
        from laboratory.eligibility import equipment_filter, equipment_queryset
        from laboratory.views import reagents_past_use_with_stock

        queues += [
            counted(
                "Equipment overdue for calibration",
                equipment_filter(equipment_queryset(today), "overdue", today).annotate(
                    waiting_since=F("last_due")
                ),
                link("laboratory:equipment_list", status="overdue"),
                oldest_label="Earliest due",
                dated=True,
                tone="danger",
                status="Calibration overdue",
                empty="No equipment in service is overdue for calibration.",
            ),
            counted(
                "Reagent lots past their last day of use, stock left",
                reagents_past_use_with_stock(today).annotate(waiting_since=F("last_use_on")),
                link("laboratory:reagent_list", status="expired_stock"),
                oldest_label="Earliest last day of use",
                dated=True,
                tone="danger",
                status="Past last day of use",
                empty="No released reagent lot past its last day of use has stock left.",
            ),
        ]
    return Body(queues)


@dataclass
class FiguresBody(Body):
    periods: tuple = ()
    measures: tuple = ()
    has_demo: bool = False


def figures(user, today, now):
    """Compare complete local days with the same calculations as the linked Planning pages."""
    from planning import figures as rules

    start, end = today - timedelta(days=90), today - timedelta(days=1)
    previous_start, previous_end = rules.previous_period(start, end)
    periods = (
        {"label": "Latest 90 days", "start": start, "end": end},
        {"label": "Previous 90 days", "start": previous_start, "end": previous_end},
    )
    lot_url = link("planning:quality_figures", start=start, end=end)
    lot_measures = rules.quality_comparison(start, end)
    has_demo = any(measures["has_demo"] for measures in lot_measures)
    reviewed_cells = []
    for period in periods:
        span = {"start": period["start"], "end": period["end"]}
        reviews = rules.totals(rules.reviewed_tests(**span))
        has_demo = has_demo or reviews["has_demo"]
        reviewed_cells.append(
            {
                "value": rules.reviewed_on_time_share(reviews),
                "url": link("planning:figures", **span),
                "period": period["label"],
            }
        )

    def lot_row(label, key, unit=""):
        return {
            "label": label,
            "url": lot_url,
            "unit": unit,
            "cells": [{"value": measures[key]} for measures in lot_measures],
        }

    measures = (
        lot_row("Lots released", "released_share", "%"),
        lot_row("Median lot QC time (days)", "median"),
        {"label": "Tests reviewed on time", "cells": reviewed_cells, "unit": "%"},
        lot_row("Out-of-specification results invalidated", "invalidated_share", "%"),
    )
    comparable = any(all(cell["value"] is not None for cell in row["cells"]) for row in measures)
    return FiguresBody(
        queues=[],
        periods=periods,
        measures=measures,
        note="" if comparable else "There is nothing to compare.",
        has_demo=has_demo,
    )


SECTIONS = (
    Section("decisions", "Decisions waiting", "work", QUALITY, ("quality",), decisions),
    Section("assessments", "Assessments waiting", "work", QUALITY, ("planning",), assessments),
    Section("approvals", "Approvals waiting for me", "work", QUALITY, (), approvals),
    Section(
        "investigations", "Open investigations", "risk", QUALITY, ("planning",), investigations
    ),
    Section("signals", "Unassigned signals", "risk", QUALITY, (), signals),
    Section("dates", "Dates that block work", "risk", QUALITY, ("quality",), blocking_dates),
    Section(
        "figures",
        "Figures",
        "figures",
        tuple(role for role in QUALITY if role in FIGURE_READERS),
        ("planning", "analytical"),
        figures,
    ),
)
