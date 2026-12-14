"""Follow up on delivered Lab Ops requests without changing laboratory records."""

from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Coalesce
from django.utils import timezone

from core.audit import record_event
from core.services import require_role

from . import handoff, lab_ops
from .models import LabOpsRequest, LabOpsState, LabOpsStatus

ROLES = ("quality", "reviewer")
TITLE = "Open Lab Ops nonconformances"


def reading_for(item):
    """None hides the fact. A delivered receipt can still be waiting for its first check."""
    if not (item and item.number and lab_ops.configured() and item.endpoint == lab_ops.endpoint()):
        return None
    return getattr(item, "reading", None) or LabOpsStatus(request=item)


def open_records(user):
    """The dashboard and list both count only locally concluded, last known open records."""
    require_role(user, *ROLES)
    if not lab_ops.configured():
        return LabOpsStatus.objects.none()
    return (
        LabOpsStatus.objects.filter(request__endpoint=lab_ops.endpoint())
        .exclude(request__number="")
        .exclude(status__in=["", LabOpsState.CLOSED])
        .filter(
            Q(request__investigation__phase="closed") | Q(request__assessment__state="concluded")
        )
        .annotate(
            waiting_since=Coalesce(
                "request__investigation__closed_at", "request__assessment__decided_at"
            )
        )
    )


def _outcome(reading):
    return {"status": reading.status, "check_failed": reading.failed}


@transaction.atomic
def _refresh(pk, started, actor):
    # Serialize only competing refreshes, never lock the investigation or assessment.
    item = (
        LabOpsRequest.objects.select_for_update(skip_locked=True)
        .only("number", "endpoint")
        .filter(pk=pk)
        .first()
    )
    if item is None:
        return None
    reading = reading_for(item)
    if reading is None or (reading.attempted_at and reading.attempted_at >= started):
        return None
    before = _outcome(reading) if reading.attempted_at else {}
    status = lab_ops.read_status(item)
    reading.attempted_at = timezone.now()
    if status:
        reading.status = status
        reading.checked_at = reading.attempted_at
    reading.save()
    after = _outcome(reading)
    # Audit changes and outages on the observation itself. Repeat polls update only its clock.
    if after != before:
        record_event(
            actor=actor,
            action="nonconformance.lab_ops_status",
            obj=reading,
            before=before,
            after=after,
            reason="Lab Ops status checked." if status else "Lab Ops status check failed.",
        )
    return bool(status)


def refresh(limit=5):
    """Check the least recently attempted receipts first, including after failed checks."""
    if not lab_ops.configured():
        return 0, 0
    started = timezone.now()
    due = list(
        LabOpsRequest.objects.filter(endpoint=lab_ops.endpoint())
        .exclude(number="")
        .order_by(Coalesce("reading__attempted_at", "requested_at"), "pk")
        .values_list("pk", flat=True)[:limit]
    )
    if not due:
        return 0, 0
    actor = handoff._system_actor()
    results = [_refresh(pk, started, actor) for pk in due]
    return results.count(True), results.count(False)
