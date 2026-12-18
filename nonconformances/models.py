"""The nonconformance an out-of-specification investigation or an impact assessment raised.

The investigation or the assessment stays the laboratory's own record and is concluded here; the
corrective action it leads to is followed in the quality system that holds the nonconformance.
This row says which nonconformance that is: the system, its number and, where the system has
one, a link. Each investigation and each assessment carries at most one. It is recorded or
corrected while the investigation or assessment is open, with an audit event, and its signed
conclusion keeps a copy (``services.frozen``), so what was signed never depends on this row.
"""

from uuid import uuid4

from django.conf import settings
from django.core.validators import URLValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

http_url = URLValidator(schemes=["http", "https"])


class Nonconformance(models.Model):
    class Step(models.TextChoices):
        RECORD = "record", "From the record"
        ESCALATION = "escalation", "At the escalation"
        START = "start", "At the start"
        CONCLUSION = "conclusion", "At the conclusion"

    investigation = models.OneToOneField(
        "analytical.Investigation",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    assessment = models.OneToOneField(
        "impact.Assessment",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="impact assessment",
    )
    system = models.CharField(
        "Quality system", max_length=80, help_text="The system that holds the nonconformance."
    )
    number = models.CharField(
        "Nonconformance number", max_length=60, help_text="Its number in that system."
    )
    link = models.URLField(
        "Link",
        max_length=500,
        blank=True,
        validators=[http_url],
        help_text="The address of the nonconformance in that system, if it has one.",
    )
    step = models.CharField(max_length=12, choices=Step, help_text="Where it was first recorded.")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    corrected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    corrected_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(investigation__isnull=False, assessment__isnull=True)
                | Q(investigation__isnull=True, assessment__isnull=False),
                name="nonconformances_one_subject",
            ),
            models.CheckConstraint(
                condition=~Q(system__regex=r"^\s*$") & ~Q(number__regex=r"^\s*$"),
                name="nonconformances_named",
            ),
            models.CheckConstraint(
                condition=Q(link="") | Q(link__iregex=r"^https?://"),
                name="nonconformances_web_link",
            ),
            models.CheckConstraint(
                condition=Q(corrected_at__isnull=True, corrected_by__isnull=True, revision=1)
                | Q(corrected_at__isnull=False, corrected_by__isnull=False, revision__gt=1),
                name="nonconformances_corrected",
            ),
        ]

    def __str__(self):
        return f"{self.system} {self.number}"

    @property
    def subject(self):
        return self.investigation or self.assessment


class LabOpsRequest(models.Model):
    """An immutable outgoing request with a separately recorded delivery outcome.

    Undelivered and not cancelled, it is *waiting* while ``next_attempt_at`` is set and *stopped*
    once delivery was refused for good (``next_attempt_at`` empty). Only a waiting or delivered
    request can be kept by a signed conclusion.
    """

    SYSTEM = "OpenBGA Lab Ops"

    investigation = models.OneToOneField(
        "analytical.Investigation", null=True, on_delete=models.PROTECT, related_name="+"
    )
    assessment = models.OneToOneField(
        "impact.Assessment",
        null=True,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="impact assessment",
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    requested_at = models.DateTimeField(auto_now_add=True)
    step = models.CharField(
        max_length=12, choices=Nonconformance.Step, help_text="Where it was requested."
    )
    endpoint = models.URLField("Lab Ops address", max_length=500)
    key = models.UUIDField("Idempotency key", default=uuid4, unique=True, editable=False)
    body = models.TextField("Request sent", help_text="The exact content sent on every attempt.")
    next_attempt_at = models.DateTimeField(
        "Next delivery attempt", default=timezone.now, null=True, db_index=True
    )
    attempts = models.PositiveIntegerField("Delivery attempts", default=0)
    failure = models.CharField("Last delivery failure", max_length=200, blank=True)
    number = models.CharField("Nonconformance number", max_length=60, blank=True)
    link = models.URLField("Link", max_length=500, blank=True)
    delivered_at = models.DateTimeField("Delivered", null=True)
    cancelled_at = models.DateTimeField("Cancelled", null=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    cancellation_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "Lab Ops nonconformance request"
        constraints = [
            models.CheckConstraint(
                condition=Q(investigation__isnull=False, assessment__isnull=True)
                | Q(investigation__isnull=True, assessment__isnull=False),
                name="lab_ops_request_one_subject",
            ),
            models.CheckConstraint(
                condition=Q(number="", link="", delivered_at__isnull=True)
                | (
                    ~Q(number="")
                    & ~Q(link="")
                    & Q(
                        delivered_at__isnull=False,
                        next_attempt_at__isnull=True,
                        cancelled_at__isnull=True,
                        failure="",
                    )
                ),
                name="lab_ops_request_delivery",
            ),
            models.CheckConstraint(
                condition=Q(
                    cancelled_at__isnull=True, cancelled_by__isnull=True, cancellation_reason=""
                )
                | (
                    Q(
                        cancelled_at__isnull=False,
                        cancelled_by__isnull=False,
                        next_attempt_at__isnull=True,
                    )
                    & ~Q(cancellation_reason__regex=r"^\s*$")
                ),
                name="lab_ops_request_cancellation",
            ),
        ]

    def __str__(self):
        return f"Lab Ops request {self.pk}" + (f" · {self.number}" if self.number else "")

    @property
    def active(self):
        return self.cancelled_at is None

    @property
    def waiting(self):
        """Undelivered with another attempt due."""
        return self.active and not self.number and self.next_attempt_at is not None

    @property
    def stopped(self):
        """Undelivered and refused for good: only cancellation moves it."""
        return self.active and not self.number and self.next_attempt_at is None

    @property
    def state(self):
        """One of delivered, cancelled, stopped or waiting, as lists and exports state it."""
        if self.number:
            return "delivered"
        if self.cancelled_at:
            return "cancelled"
        return "stopped" if self.next_attempt_at is None else "waiting"

    @property
    def summary(self):
        if self.number:
            return self.number
        if self.cancelled_at:
            return "Lab Ops request cancelled"
        if self.next_attempt_at is None:
            return f"Lab Ops delivery stopped. {self.failure}"
        return f"Waiting for Lab Ops. {self.failure}".strip()

    def frozen(self):
        evidence = {
            "kind": "lab_ops_request",
            "request": self.pk,
            "step": self.step,
            "requested_by": self.requested_by_id,
            "requested_at": self.requested_at.isoformat(),
        }
        if self.number:
            return {
                **evidence,
                "kind": "reference",
                "system": self.SYSTEM,
                "number": self.number,
                "link": self.link,
            }
        return evidence


class LabOpsState(models.TextChoices):
    OPEN = "open", "Open"
    INVESTIGATING = "investigating", "Investigating"
    CORRECTIVE_ACTION = "corrective_action", "Corrective action"
    VERIFICATION = "verification", "Verification"
    CLOSED = "closed", "Closed"


class LabOpsStatus(models.Model):
    """A replaceable observation, separate from the immutable request and signed reference."""

    request = models.OneToOneField(
        LabOpsRequest, primary_key=True, on_delete=models.PROTECT, related_name="reading"
    )
    status = models.CharField(max_length=17, blank=True, choices=LabOpsState)
    checked_at = models.DateTimeField(null=True)
    attempted_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(status="", checked_at__isnull=True)
                | Q(
                    status__in=LabOpsState.values,
                    checked_at__isnull=False,
                    checked_at__lte=models.F("attempted_at"),
                ),
                name="lab_ops_status_valid_check",
            ),
        ]

    @property
    def failed(self):
        return self.attempted_at != self.checked_at
