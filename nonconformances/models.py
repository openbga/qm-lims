"""The nonconformance an out-of-specification investigation or an impact assessment raised.

The investigation or the assessment stays the laboratory's own record and is concluded here; the
corrective action it leads to is followed in the quality system that holds the nonconformance.
This row says which nonconformance that is: the system, its number and, where the system has
one, a link. Each investigation and each assessment carries at most one. It is recorded or
corrected while the investigation or assessment is open, with an audit event, and its signed
conclusion keeps a copy (``services.frozen``), so what was signed never depends on this row.
"""

from django.conf import settings
from django.core.validators import URLValidator
from django.db import models
from django.db.models import Q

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
