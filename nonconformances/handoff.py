"""Queue Lab Ops requests and deliver their immutable bodies, one transaction per attempt."""

import logging
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from accounts.models import LAB_OPS_DELIVERY
from core.audit import record_event
from core.services import require_role

from . import lab_ops, services
from .models import LabOpsRequest

ACCOUNT = LAB_OPS_DELIVERY
ROLE_BY_SUBJECT = {
    "analytical.investigation": ("reviewer", "quality"),
    "impact.assessment": ("quality",),
}
REQUEST = "Request Lab Ops nonconformance"
CANCEL = "Cancel Lab Ops request"
EXCLUSIVE = "Choose a Lab Ops request or enter a reference by hand."
INTERRUPTED = "A delivery attempt could not be recorded here. Delivery will be retried."
RETRY_CAP = timedelta(hours=1)
logger = logging.getLogger(__name__)


def retry_delay(attempts):
    """The wait after the given number of attempts: one minute, doubling up to an hour."""
    return min(timedelta(minutes=2 ** min(max(attempts, 1) - 1, 6)), RETRY_CAP)


def current(subject):
    return (
        LabOpsRequest.objects.select_related("requested_by", "cancelled_by")
        .filter(**{services.SUBJECTS[subject._meta.label_lower]: subject.pk})
        .first()
    )


def _is_open(subject):
    if subject._meta.label_lower == "analytical.investigation":
        return subject.is_open
    return subject.state == "open"


def _check_open(subject):
    if not _is_open(subject):
        raise ValidationError("This record is no longer open.")


def _advance(subject):
    subject.revision += 1
    subject.save(update_fields=["revision"])


def save_request(*, actor, subject, step, severity, entered=None):
    """Called inside the unsigned start/escalation or under the subject lock."""
    require_role(actor, *ROLE_BY_SUBJECT[subject._meta.label_lower])
    _check_open(subject)
    if entered is not None:
        raise ValidationError(EXCLUSIVE)
    if current(subject) or services.current(subject):
        raise ValidationError("This record already has a nonconformance or Lab Ops request.")
    if not (lab_ops.endpoint() and lab_ops.qm_origin()):
        raise ValidationError(lab_ops.UNAVAILABLE)
    step = services.STEP(step)
    item = LabOpsRequest.objects.create(
        **{services.SUBJECTS[subject._meta.label_lower]: subject},
        endpoint=lab_ops.endpoint(),
        requested_by=actor,
        step=step,
        body=lab_ops.body_for(subject, actor, step, severity),
    )
    record_event(
        actor=actor,
        action="nonconformance.lab_ops_requested",
        obj=subject,
        after={**item.frozen(), "proposed_severity": severity},
        reason="Lab Ops nonconformance requested.",
    )
    return item


def _locked(subject, revision):
    locked = type(subject).objects.select_for_update().get(pk=subject.pk)
    _check_open(locked)
    if locked.revision != revision:
        raise ValidationError("Record changed. Reload and review before continuing.")
    return locked


def request_from_record(*, actor, subject, expected_revision, severity, step=services.STEP.RECORD):
    """Save an unsigned request from the record's nonconformance page. ``step`` says where the
    person came from: the record, or its conclusion page."""
    require_role(actor, *ROLE_BY_SUBJECT[subject._meta.label_lower])
    if step not in services.FROM_RECORD:
        raise ValidationError("Request the nonconformance from the record or its conclusion.")
    if not lab_ops.enabled(fresh=True):
        raise ValidationError(lab_ops.UNAVAILABLE)
    with transaction.atomic():
        locked = _locked(subject, expected_revision)
        item = save_request(actor=actor, subject=locked, step=step, severity=severity)
        _advance(locked)
    return item


@transaction.atomic
def cancel(*, actor, subject, expected_revision, reason):
    require_role(actor, "quality")
    locked = _locked(subject, expected_revision)
    item = current(locked)
    if item is None or not item.active:
        raise ValidationError("There is no active Lab Ops request to cancel.")
    if item.number:
        raise ValidationError("A delivered Lab Ops request cannot be cancelled.")
    reason = reason.strip()
    if not reason or len(reason) > 2000:
        raise ValidationError({"reason": "Give a reason of up to 2,000 characters."})
    item.cancelled_at = timezone.now()
    item.cancelled_by = actor
    item.cancellation_reason = reason
    item.next_attempt_at = None
    item.save(
        update_fields=["cancelled_at", "cancelled_by", "cancellation_reason", "next_attempt_at"]
    )
    _advance(locked)
    record_event(
        actor=actor,
        action="nonconformance.lab_ops_cancelled",
        obj=locked,
        after={"request": item.pk},
        reason=reason,
    )
    return item


def _system_actor():
    actor, _ = get_user_model().objects.get_or_create(
        username=ACCOUNT,
        defaults={
            "is_active": False,
            "password": make_password(None),
            "first_name": "Lab Ops delivery",
        },
    )
    if (
        actor.is_active
        or actor.has_usable_password()
        or actor.is_superuser
        or actor.is_staff
        or actor.groups.exists()
        or actor.user_permissions.exists()
    ):
        raise ValidationError("The reserved Lab Ops delivery account is not a system account.")
    return actor


def _attempt(item, run_started_at, actor):
    with transaction.atomic():
        field = "investigation" if item.investigation_id else "assessment"
        subject_model = LabOpsRequest._meta.get_field(field).related_model
        # All mutations lock the subject first. Holding it through delivery also makes a
        # concurrent cancellation or signature see a complete outcome.
        subject = (
            subject_model.objects.select_for_update(skip_locked=True)
            .filter(pk=getattr(item, f"{field}_id"))
            .first()
        )
        if subject is None:
            return False
        item.refresh_from_db()
        if not item.next_attempt_at or item.next_attempt_at > run_started_at:
            return False
        # An older web process may have withdrawn an assessment with delivery still due.
        # A signed conclusion can keep a request awaiting delivery.
        if item.assessment_id and subject.state == subject.State.WITHDRAWN:
            number, link, failure, retry = "", "", "The impact assessment was withdrawn.", False
        else:
            number, link, failure, retry = lab_ops.deliver(item)
            item.attempts += 1
        now = timezone.now()
        item.number = number
        item.link = link
        item.failure = failure
        item.delivered_at = now if number else None
        # A failure that may pass is retried later and later, so a connection that stays
        # broken does not spend the token's request budget every minute.
        item.next_attempt_at = now + retry_delay(item.attempts) if retry else None
        item.save(
            update_fields=[
                "attempts",
                "number",
                "link",
                "failure",
                "delivered_at",
                "next_attempt_at",
            ]
        )
        if number and _is_open(subject):
            _advance(subject)
        record_event(
            actor=actor,
            action="nonconformance.lab_ops_delivery",
            obj=subject,
            after={
                "request": item.pk,
                "outcome": "delivered" if number else "waiting" if retry else "stopped",
                **({"number": number, "link": link} if number else {}),
            },
            reason=failure or "Lab Ops nonconformance delivered.",
        )
        return True


def _postpone(item, run_started_at):
    """After an attempt failed here and its transaction rolled back: count it and move the
    request behind the others, so one failing request cannot hold every run. Lab Ops may have
    created the nonconformance already; the retry sends the same key and gets the same number.
    """
    try:
        due = LabOpsRequest.objects.filter(
            pk=item.pk, number="", cancelled_at__isnull=True, next_attempt_at__lte=run_started_at
        )
        attempts = due.values_list("attempts", flat=True).first()
        if attempts is not None:
            due.update(
                attempts=attempts + 1,
                failure=INTERRUPTED,
                next_attempt_at=timezone.now() + retry_delay(attempts + 1),
            )
    except DatabaseError as exc:
        logger.error("Lab Ops request %s could not be postponed (%s).", item.pk, type(exc).__name__)


def deliver_run(limit=50):
    """Attempt up to ``limit`` due requests, each in its own transaction. Returns how many
    attempts were recorded and how many failed here without being recorded. One failing here
    (a database or audit error) is logged by request id and exception type only, postponed, and
    does not stop the others."""
    started = timezone.now()
    due = list(
        LabOpsRequest.objects.filter(next_attempt_at__lte=started).order_by(
            "next_attempt_at", "pk"
        )[:limit]
    )
    if not due:
        return 0, 0
    actor = _system_actor()
    recorded = failed = 0
    for item in due:
        try:
            recorded += _attempt(item, started, actor)
        except Exception as exc:  # the others must still be attempted
            failed += 1
            logger.error(
                "Lab Ops delivery attempt for request %s could not be recorded (%s).",
                item.pk,
                type(exc).__name__,
            )
            _postpone(item, started)
    return recorded, failed


def deliver_waiting(limit=50):
    """The number of delivery attempts recorded by one run."""
    return deliver_run(limit)[0]
