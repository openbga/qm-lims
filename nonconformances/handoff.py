"""Queue Lab Ops requests and deliver their immutable bodies, one transaction per attempt."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.audit import record_event
from core.services import require_role

from . import lab_ops, services
from .models import LabOpsRequest

ACCOUNT = "system.lab_ops_delivery"
ROLE_BY_SUBJECT = {
    "analytical.investigation": ("reviewer", "quality"),
    "impact.assessment": ("quality",),
}
REQUEST = "Request Lab Ops nonconformance"
CANCEL = "Cancel Lab Ops request"
EXCLUSIVE = "Choose a Lab Ops request or enter a reference by hand."


def current(subject):
    return (
        LabOpsRequest.objects.select_related("requested_by")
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


def request_at_conclusion(*, actor, subject, expected_revision, severity):
    require_role(actor, *ROLE_BY_SUBJECT[subject._meta.label_lower])
    if not lab_ops.enabled():
        raise ValidationError(lab_ops.UNAVAILABLE)
    with transaction.atomic():
        locked = _locked(subject, expected_revision)
        item = save_request(
            actor=actor, subject=locked, step=services.STEP.CONCLUSION, severity=severity
        )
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
    item.next_attempt_at = None
    item.save(update_fields=["cancelled_at", "next_attempt_at"])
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
        or actor.groups.exists()
        or actor.is_superuser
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
        number, link, failure, retry = lab_ops.deliver(item)
        item.number = number
        item.link = link
        item.failure = failure
        item.next_attempt_at = timezone.now() + timedelta(minutes=1) if retry else None
        item.save(update_fields=["number", "link", "failure", "next_attempt_at"])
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


def deliver_waiting(limit=50):
    started = timezone.now()
    due = list(
        LabOpsRequest.objects.filter(next_attempt_at__lte=started).order_by(
            "next_attempt_at", "pk"
        )[:limit]
    )
    if not due:
        return 0
    actor = _system_actor()
    return sum(_attempt(item, started, actor) for item in due)
