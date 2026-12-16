"""Investigation closures, period-end waits and calibration deadlines. Read only.

A result's outcome today and an investigation's state at a past date answer different
questions. Only the latter depends on the threshold that was in force then.
"""

from calendar import monthrange
from datetime import timedelta
from decimal import Decimal

from django.db.models import (
    Case,
    CharField,
    DateField,
    Exists,
    F,
    OuterRef,
    Q,
    Subquery,
    Value,
    When,
)
from django.db.models.fields.json import KT
from django.db.models.functions import Cast, Coalesce, TruncDate
from django.utils import timezone

from analytical.models import Investigation
from core.models import AuditEvent, ElectronicSignature
from laboratory.models import Calibration, Equipment

from . import figures
from .display import display_number
from .models import Threshold, Waiting

ONE_DAY = timedelta(days=1)
REMOVED = "equipment.out_of_service"
RETURNED = "signed.approved"


def months(start, end):
    """The selected days in each calendar month, including partial first and last months."""
    while start <= end:
        last = min(end, start.replace(day=monthrange(start.year, start.month)[1]))
        yield start, last
        start = last + ONE_DAY


def _scenario(model, key="day"):
    # Only the demonstration seed writes separate scenario dates.
    return Subquery(
        AuditEvent.objects.filter(
            object_type=model._meta.label_lower,
            object_id=Cast(OuterRef("pk"), CharField()),
            action=figures.DEMO_DAY_ACTION,
        ).values(day=Cast(KT(f"after__{key}"), DateField()))[:1]
    )


def thresholds(end):
    """Last change on each day, newest first. A cleared threshold supersedes earlier values."""
    return (
        Threshold.objects.filter(queue=Waiting.INVESTIGATION)
        .annotate(demo_on=_scenario(Threshold))
        .annotate(effective=Coalesce("demo_on", TruncDate("set_at")))
        .filter(effective__lte=end)
        .order_by("-effective", "-set_at", "-pk")
        .distinct("effective")
        # At most one change per selected day plus the last change before the start
        # suffices for all month ends and the previous period end.
        .values_list("effective", "days", "demo_on")[: figures.MAX_PERIOD_DAYS + 1]
    )


def threshold_at(changes, end):
    return next(((days, marker) for day, days, marker in changes if day <= end), (None, None))


def cases(start, end):
    """Cases that closed in the window or were open at some time during it."""
    signed = ElectronicSignature.objects.filter(
        audit_event__object_type=Investigation._meta.label_lower,
        audit_event__object_id=Cast(OuterRef("pk"), CharField()),
        meaning="concluded",
    ).order_by("signed_at", "pk")
    since, _ = figures.period_bounds(start, end)
    return (
        Investigation.objects.filter(Q(closed_at__isnull=True) | Q(closed_at__gte=since))
        .annotate(
            demo_on=_scenario(Investigation),
            signed_on=TruncDate(Subquery(signed.values("signed_at")[:1])),
        )
        .annotate(
            opened_on=Coalesce("demo_on", TruncDate("opened_at")),
            concluded_on=Case(
                When(
                    signed_on__isnull=False,
                    then=Coalesce(_scenario(Investigation, "concluded"), "signed_on"),
                ),
                output_field=DateField(),
            ),
        )
        .filter(opened_on__lte=end)
        .filter(Q(concluded_on__isnull=True) | Q(concluded_on__gte=start))
    )


def investigation_records(start, end, result):
    records = cases(start, end)
    if result == "beyond":
        records = records.annotate(figure_on=Value(end))
        days, _ = threshold_at(thresholds(end), end)
        if days is None or end > timezone.localdate():
            return records.none()
        return records.filter(opened_on__lt=end - timedelta(days=days)).filter(
            Q(concluded_on__isnull=True) | Q(concluded_on__gt=end)
        )
    if result:
        records = records.filter(outcome=result)
    return records.filter(concluded_on__range=(start, end)).annotate(figure_on=F("concluded_on"))


def calibrations(start, end):
    """One deadline per accepted pass that covered equipment in service.

    Use performance dates for passes and the audit trail for changes of service.
    A failure does not renew a calibration. It can remove equipment from service.
    """
    passes = Calibration.objects.filter(
        outcome=Calibration.Outcome.PASS, state=Calibration.State.ACCEPTED
    )
    # Match latest_calibration for both renewals and the start of coverage.
    following = passes.filter(
        Q(performed_at__gt=OuterRef("performed_at"))
        | Q(performed_at=OuterRef("performed_at"), pk__gt=OuterRef("pk")),
        equipment_id=OuterRef("equipment_id"),
    )
    later = following.filter(performed_at__date__lte=OuterRef("due_date")).order_by(
        "performed_at", "pk"
    )
    changes = AuditEvent.objects.filter(
        object_type=Equipment._meta.label_lower,
        object_id=Cast(OuterRef("equipment_id"), CharField()),
        action__in=(REMOVED, RETURNED),
    )

    def last_change(field):
        prior = changes.filter(occurred_at__lte=OuterRef(field)).order_by("-occurred_at", "-id")
        return Subquery(prior.values("action")[:1])

    # A pass performed during maintenance can first cover the equipment at
    # acceptance if already back in service, otherwise at the next return.
    in_service = Q(at_performance__isnull=True) | Q(at_performance=RETURNED)
    returned = changes.filter(action=RETURNED, occurred_at__gt=OuterRef("accepted_at")).order_by(
        "occurred_at", "id"
    )
    superseded = following.filter(accepted_at__lte=OuterRef("coverage_at"))
    removed = changes.filter(
        action=REMOVED,
        occurred_at__gt=OuterRef("coverage_at"),
        occurred_at__date__lte=OuterRef("due_date"),
    ).order_by("occurred_at", "id")
    return (
        passes.filter(due_date__range=(start, min(end, timezone.localdate())))
        .alias(
            at_performance=last_change("performed_at"),
            at_acceptance=last_change("accepted_at"),
        )
        .alias(
            coverage_at=Case(
                When(in_service, then="performed_at"),
                When(at_acceptance=RETURNED, then="accepted_at"),
                default=Subquery(returned.values("occurred_at")[:1]),
            )
        )
        .filter(in_service | (Q(coverage_at__date__lte=F("due_date")) & ~Exists(superseded)))
        .annotate(
            figure_on=F("due_date"),
            renewed_on=TruncDate(Subquery(later.values("performed_at")[:1])),
            removed_on=TruncDate(Subquery(removed.values("occurred_at")[:1])),
        )
        .annotate(
            timely=Case(
                When(Q(renewed_on__isnull=False) | Q(removed_on__isnull=False), then=Value(True)),
                default=Value(False),
            )
        )
    )


def calibration_records(start, end, result):
    records = (
        calibrations(start, end)
        .select_related("equipment")
        .annotate(performed_on=TruncDate("performed_at"))
    )
    if result:
        records = records.filter(timely=result == "on_time")
    return records


def period_measures(start, end):
    """Selected and preceding periods followed by each month, in five queries."""
    prior = figures.previous_period(start, end)
    periods = [(start, end), prior, *months(start, end)]
    totals = figures.quality_periods(periods)
    changes = thresholds(end)
    investigations = (
        cases(prior[0], end)
        .order_by()
        .values_list("opened_on", "concluded_on", "outcome", "demo_on")
    )
    deadlines = calibrations(prior[0], end).order_by().values_list("due_date", "timely")

    today = timezone.localdate()
    for (first, last), values in zip(periods, totals, strict=True):
        threshold, demo_threshold = threshold_at(changes, last)
        durations = []
        confirmed = 0
        beyond = None if threshold is None or last > today else 0
        for opened, closed, outcome, demo in investigations:
            if opened > last or (closed is not None and closed < first):
                continue
            if demo is not None:
                values["has_demo"] = True
            if closed is not None and closed <= last:
                confirmed += outcome == Investigation.Outcome.CONFIRMED
                durations.append((closed - opened).days)
            elif beyond is not None and (last - opened).days > threshold:
                beyond += 1
        durations.sort()
        due = [timely for day, timely in deadlines if first <= day <= last]
        values.update(
            concluded=len(durations),
            case_confirmed=confirmed,
            case_invalidated=len(durations) - confirmed,
            case_median=figures.median(durations),
            case_ninth=figures.ninth_decile(durations),
            threshold=threshold,
            future_end=last > today,
            beyond=beyond,
            calibrations=len(due),
            calibrated=sum(due),
            missed=len(due) - sum(due),
            calibration_share=figures.share(sum(due), len(due)),
            has_demo=values["has_demo"] or demo_threshold is not None,
        )
    return [
        {"start": first, "end": last, "measures": values}
        for (first, last), values in zip(periods, totals, strict=True)
    ]


def monthly_line(label, key, periods):
    """A compact trend_chart alongside the monthly values. Gaps break the path."""
    values = [period["measures"][key] for period in periods]
    available = [Decimal(value) for value in values if value is not None]
    if not available:
        return None
    ceiling = Decimal(100) if key.endswith("_share") else (max(available) or Decimal(1))
    path, markers = [], []
    command = "M"
    for i, (value, period) in enumerate(zip(values, periods, strict=True)):
        if value is None:
            command = "M"
            continue
        x = Decimal(6) + Decimal(108) * i / (len(values) - 1) if len(values) > 1 else Decimal(60)
        y = 32 - Decimal(26) * value / ceiling
        title = f"{period['label']} · {display_number(value)}" + (
            "%" if key.endswith("_share") else ""
        )
        markers.append({"x": f"{x:.1f}", "y": f"{y:.1f}", "title": title, "kind": "result"})
        path.append(f"{command}{x:.1f},{y:.1f}")
        command = "L"
    return {"compact": True, "title": label, "markers": markers, "path": " ".join(path)}
