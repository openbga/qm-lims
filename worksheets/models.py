"""Supplemental notes. A checklist belongs to exactly one approved catalog method version."""

from django.conf import settings
from django.db import models
from django.db.models import Q


class Checklist(models.Model):
    method = models.ForeignKey("catalog.MethodRevision", on_delete=models.PROTECT, related_name="+")
    method_hash = models.CharField(max_length=64)
    version = models.PositiveIntegerField()
    steps = models.JSONField()
    allow_reading = models.BooleanField(default=False, db_default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["method_id", "-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["method", "version"], name="worksheet_checklist_version"
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1) & ~Q(steps=[]) & ~Q(method_hash=""),
                name="worksheet_checklist_content",
            ),
            models.CheckConstraint(
                condition=Q(approved_at__isnull=True, revision=1)
                | Q(approved_at__isnull=False, revision=2),
                name="worksheet_checklist_approval",
            ),
        ]

    @property
    def identifier(self):
        return f"CL-{self.pk}"

    def __str__(self):
        return f"{self.method} · checklist v{self.version}"


class Worksheet(models.Model):
    class State(models.TextChoices):
        OPEN = "open", "Open"
        SUBMITTED = "submitted", "Awaiting review"
        RETURNED = "returned", "Returned"
        REVIEWED = "reviewed", "Reviewed"
        CANCELLED = "cancelled", "Cancelled"

    title = models.CharField(max_length=160)
    checklist = models.ForeignKey(Checklist, null=True, blank=True, on_delete=models.PROTECT)
    sample = models.ForeignKey(
        "quality.Sample", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    test = models.ForeignKey(
        "analytical.AnalyticalTest",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=12, choices=State, default=State.OPEN)
    revision = models.PositiveIntegerField(default=1)
    # sign_transition freezes these values in the signature even after a return and resubmission.
    submission = models.JSONField(default=dict, blank=True)
    review_evidence = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-pk"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(title__regex=r"^\s*$") & Q(revision__gt=0),
                name="worksheet_identified",
            ),
            models.CheckConstraint(
                condition=Q(test__isnull=True) | Q(checklist__isnull=False, sample__isnull=False),
                name="worksheet_test_needs_checklist_sample",
            ),
            models.CheckConstraint(
                condition=Q(state="open", submission={})
                | (
                    Q(state__in=["submitted", "returned", "reviewed", "cancelled"])
                    & ~Q(submission={})
                ),
                name="worksheet_signed_content",
            ),
        ]

    @property
    def identifier(self):
        return f"WS-{self.pk}"

    @property
    def editable(self):
        return self.state in (self.State.OPEN, self.State.RETURNED)

    @property
    def mode(self):
        return "Guided" if self.checklist_id else "Free-form"

    def __str__(self):
        return self.identifier


class ReadingOrigin(models.Model):
    """Link one reviewed revision to its first observation, even after a correction."""

    worksheet = models.OneToOneField(
        Worksheet, on_delete=models.PROTECT, related_name="reading_origin"
    )
    worksheet_revision = models.PositiveIntegerField()
    observation = models.OneToOneField(
        "analytical.Observation", on_delete=models.PROTECT, related_name="worksheet_origin"
    )


PLAN_FIELDS = ("planned_date", "plan_reference")
CITATION_FIELDS = ("structure_record_id", "archive_record_id", "record_revision", "source_register")
COPY_FIELDS = ("structure_format", "structure_text", "record_sha256")
REFERENCE_FIELDS = PLAN_FIELDS + CITATION_FIELDS + COPY_FIELDS
SHA256_PATTERN = r"^[0-9a-fA-F]{64}$"


class Entry(models.Model):
    """An original entry or an attributed correction. The use of resources stays as recorded."""

    worksheet = models.ForeignKey(Worksheet, on_delete=models.PROTECT, related_name="entries")
    worksheet_revision = models.PositiveIntegerField()
    number = models.PositiveIntegerField()
    note = models.TextField(max_length=4000)
    deviation = models.CharField(max_length=1000, blank=True)
    deviation_reason = models.CharField(max_length=1000, blank=True)
    # Free-form entries may name a plan or one existing site record. These
    # fields are administrative and have no effect on test work or timestamps.
    planned_date = models.DateField(null=True, blank=True)
    plan_reference = models.CharField(max_length=120, blank=True, default="", db_default="")
    structure_record_id = models.CharField(max_length=120, blank=True, default="", db_default="")
    archive_record_id = models.CharField(max_length=120, blank=True, default="", db_default="")
    record_revision = models.CharField(max_length=80, blank=True, default="", db_default="")
    source_register = models.CharField(max_length=120, blank=True, default="", db_default="")
    structure_format = models.CharField(max_length=80, blank=True, default="", db_default="")
    structure_text = models.CharField(max_length=2000, blank=True, default="", db_default="")
    record_sha256 = models.CharField(max_length=64, blank=True, default="", db_default="")
    eligibility = models.JSONField(default=dict, blank=True)
    replaces = models.OneToOneField(
        "self", on_delete=models.PROTECT, related_name="replaced_by", null=True, blank=True
    )
    correction_reason = models.CharField(max_length=2000, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["number", "pk"]
        verbose_name_plural = "entries"
        constraints = [
            models.UniqueConstraint(
                fields=["worksheet", "worksheet_revision"], name="worksheet_entry_revision"
            ),
            models.UniqueConstraint(
                fields=["worksheet", "number"],
                condition=Q(replaces__isnull=True),
                name="worksheet_original_entry",
            ),
            models.CheckConstraint(
                condition=Q(number__gte=1) & ~Q(note__regex=r"^\s*$"),
                name="worksheet_entry_stated",
            ),
            models.CheckConstraint(
                condition=Q(deviation="", deviation_reason="")
                | (~Q(deviation__regex=r"^\s*$") & ~Q(deviation_reason__regex=r"^\s*$")),
                name="worksheet_deviation_explained",
            ),
            models.CheckConstraint(
                condition=Q(planned_date__isnull=True, plan_reference="")
                | (Q(planned_date__isnull=False) & ~Q(plan_reference__regex=r"^\s*$")),
                name="worksheet_plan_pair",
            ),
            models.CheckConstraint(
                condition=Q(
                    structure_record_id="",
                    archive_record_id="",
                    record_revision="",
                    source_register="",
                )
                | (
                    (
                        (Q(structure_record_id="") & ~Q(archive_record_id__regex=r"^\s*$"))
                        | (Q(archive_record_id="") & ~Q(structure_record_id__regex=r"^\s*$"))
                    )
                    & ~Q(record_revision__regex=r"^\s*$")
                    & ~Q(source_register__regex=r"^\s*$")
                ),
                name="worksheet_citation_complete",
            ),
            models.CheckConstraint(
                condition=Q(structure_format="", structure_text="")
                | (
                    ~Q(structure_record_id="")
                    & Q(
                        structure_format__regex=r"^\S(.*\S)?$", structure_text__regex=r"^\S(.*\S)?$"
                    )
                    & ~Q(structure_format__regex=r"[\r\n\t]")
                    & ~Q(structure_text__regex=r"[\r\n\t]")
                ),
                name="worksheet_structure_cited",
            ),
            models.CheckConstraint(
                condition=Q(record_sha256="")
                | (~Q(source_register="") & Q(record_sha256__regex=SHA256_PATTERN)),
                name="worksheet_checksum_cited",
            ),
            models.CheckConstraint(
                condition=Q(replaces__isnull=True, correction_reason="")
                | (Q(replaces__isnull=False) & ~Q(correction_reason__regex=r"^\s*$")),
                name="worksheet_correction_explained",
            ),
        ]

    def __str__(self):
        return f"WS-{self.worksheet_id} · entry {self.number} · revision {self.worksheet_revision}"
