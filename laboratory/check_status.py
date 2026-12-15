"""Read the approved checks for the bench, equipment lists and reminders."""

from django.db.models import (
    Case,
    DateField,
    Exists,
    ExpressionWrapper,
    F,
    OuterRef,
    Subquery,
    When,
)
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from core.models import ElectronicSignature

from .models import CheckReading, InstrumentCheck, InstrumentCheckPlan


def current_plans(at=None):
    """One version per instrument. The first check falls due on the approval day.

    A correction changes the judgement of the original check. It can never start
    a new interval or carry a pass forward to the next version.
    """
    at = at or timezone.now()
    approved = InstrumentCheckPlan.objects.filter(approved_at__lte=at)
    later = approved.filter(equipment_id=OuterRef("equipment_id"), version__gt=OuterRef("version"))
    last = (
        InstrumentCheck.objects.filter(plan=OuterRef("pk"), recorded_at__lte=at)
        .exclude(correction__recorded_at__lte=at)
        .order_by("-checked_at", "-pk")
        .annotate(
            due=Case(
                When(
                    passed=True,
                    then=ExpressionWrapper(
                        TruncDate("checked_at") + F("plan__interval_days"), output_field=DateField()
                    ),
                ),
                default=TruncDate("checked_at"),
            )
        )
    )
    return approved.filter(~Exists(later)).annotate(
        due_on=Coalesce(Subquery(last.values("due")[:1]), TruncDate("approved_at")),
        last_entry=Subquery(last.values("pk")[:1]),
    )


def last_return(equipment):
    return (
        ElectronicSignature.objects.filter(
            object_type="laboratory.equipment", object_id=str(equipment.pk), meaning="approved"
        )
        .order_by("-signed_at")
        .values_list("signed_at", flat=True)
        .first()
    )


def failed_checks(equipment):
    """(Description, original time, analyst) for every failure still to assess.

    A subsequent correction or pass cannot clear a failure. Even a reading
    taken from a device but left off a completed check needs assessment.
    """
    entries = InstrumentCheck.objects.filter(plan__equipment=equipment, passed=False)
    readings = CheckReading.objects.filter(plan__equipment=equipment, passed=False)
    returned = last_return(equipment)
    if returned:
        entries = entries.filter(recorded_at__gt=returned)
        readings = readings.filter(read_at__gt=returned)
    return [
        (f"Check {pk}", at, who)
        for pk, at, who in entries.values_list("pk", "checked_at", "recorded_by_id")
    ] + [
        (f"Device reading {pk}", at, who)
        for pk, at, who in readings.values_list("pk", "read_at", "read_by_id")
    ]


def affected_since(equipment, failures):
    """Last effective pass before the earliest failed check, or all uses."""
    first = min(at for _, at, _ in failures)
    return (
        InstrumentCheck.objects.filter(
            plan__equipment=equipment,
            checked_at__lt=first,
            passed=True,
            correction__isnull=True,
            recorded_at__lt=first,
        )
        .order_by("-checked_at")
        .values_list("checked_at", flat=True)
        .first()
    )
