"""Stability studies, reserve samples, retention obligations and holds.

Protocols, studies and pulls reuse the foundation lot identity. Native scheduling is
deliberately thin: a controlled protocol and the pulls it implies. A pull is tested in the
system (its tests belong to the pull, never to the lot's record), or it links a sample of a lot
still in quarantine or an external stability system. Controlled fields are frozen by PostgreSQL
triggers (migration 0002); every lifecycle change bumps `revision`.
"""

import calendar
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from catalog.units import plain
from laboratory.models import evidence_url


def add_months(day, months):
    """Calendar-month arithmetic; the day is clamped to the target month's length."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    month += 1
    return day.replace(
        year=year, month=month, day=min(day.day, calendar.monthrange(year, month)[1])
    )


class Protocol(models.Model):
    class State(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"
        SUPERSEDED = "superseded", "Superseded"
        # A draft that will not be approved; the next version of its code can then be drafted.
        WITHDRAWN = "withdrawn", "Withdrawn"

    code = models.CharField(max_length=60)
    version = models.PositiveIntegerField(default=1)
    title = models.CharField(max_length=160)
    product = models.CharField(max_length=160, help_text="Product or material under study.")
    material = models.ForeignKey(
        "catalog.Material", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    # Part of the immutable header. Each line states a packaging type and a distinct lot count.
    annual_batches = models.JSONField(default=list, db_default=[], blank=True)
    document_ref = models.CharField(
        max_length=200, help_text="Approved protocol document and revision in the QMS."
    )
    document_url = evidence_url()
    test_profile_ref = models.CharField(
        max_length=200, blank=True, help_text="Stable specification/test-profile revision."
    )
    specification = models.ForeignKey(
        "catalog.Specification",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="The specification whose approved version in force states the acceptance "
        "criteria of the protocol's tests. Without one, pulls are not tested in the system.",
    )
    basis = models.TextField(
        help_text="Why these conditions and schedule apply. No universal defaults are assumed."
    )
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=12, choices=State, default=State.DRAFT)
    content_digest = models.CharField(
        max_length=64,
        blank=True,
        help_text="SHA-256 over the conditions and timepoints, so the approval signature binds "
        "the complete protocol, not only its header.",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["code", "-version"]
        constraints = [
            models.UniqueConstraint(fields=["code", "version"], name="protocol_version"),
            models.CheckConstraint(
                condition=models.Q(material__isnull=True, annual_batches=[])
                | (models.Q(material__isnull=False) & ~models.Q(annual_batches=[])),
                name="stability_annual_material",
            ),
        ]

    def clean(self):
        from .enrolment import validate_rule

        validate_rule(self)

    @property
    def identifier(self):
        return f"{self.code} v{self.version}"

    def __str__(self):
        return self.identifier


class ProtocolCondition(models.Model):
    protocol = models.ForeignKey(Protocol, on_delete=models.PROTECT, related_name="conditions")
    label = models.CharField(max_length=80, help_text="For example long-term, accelerated.")
    setpoint = models.CharField(max_length=200, help_text="Storage condition as approved.")
    temperature_c = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    humidity_pct = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["protocol", "label"], name="protocol_condition_label")
        ]

    def __str__(self):
        return f"{self.protocol} · {self.label}"


class ProtocolTimepoint(models.Model):
    protocol = models.ForeignKey(Protocol, on_delete=models.PROTECT, related_name="timepoints")
    condition = models.ForeignKey(
        ProtocolCondition, on_delete=models.PROTECT, related_name="timepoints"
    )
    label = models.CharField(max_length=40, help_text="For example 3 months.")
    interval_days = models.PositiveIntegerField(help_text="Days from time zero; 0 is time zero.")
    window_days = models.PositiveIntegerField(
        default=0, help_text="Allowed deviation before and after the due date, in days."
    )
    test_codes = models.JSONField(default=list)

    class Meta:
        ordering = ["condition_id", "interval_days"]
        constraints = [
            models.UniqueConstraint(
                fields=["condition", "interval_days"], name="protocol_timepoint_interval"
            )
        ]

    def clean(self):
        codes = self.test_codes
        if (
            not isinstance(codes, list)
            or not codes
            or any(not isinstance(c, str) or not c.strip() for c in codes)
            or len(set(codes)) != len(codes)
        ):
            raise ValidationError({"test_codes": "List one or more distinct test codes."})

    def __str__(self):
        return f"{self.condition.label} {self.label}"


class Study(models.Model):
    class Additional(models.TextChoices):
        CHANGE = "change", "Significant change"
        DEVIATION = "deviation", "Significant deviation"
        REWORKING = "reworking", "Reworking"
        REPROCESSING = "reprocessing", "Reprocessing"
        RECOVERY = "recovery", "Recovery"

    class State(models.TextChoices):
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"
        TERMINATED = "terminated", "Terminated"

    identifier = models.CharField(max_length=60, unique=True)
    protocol = models.ForeignKey(Protocol, on_delete=models.PROTECT, related_name="studies")
    lot = models.ForeignKey("quality.Lot", on_delete=models.PROTECT, related_name="+")
    packaging = models.CharField(max_length=120, blank=True, default="", db_default="")
    additional_reason = models.CharField(
        max_length=16, choices=Additional, blank=True, default="", db_default=""
    )
    container_closure = models.CharField(
        max_length=200, help_text="Marketed or proposed container/closure system."
    )
    start_date = models.DateField(help_text="Time zero.")
    rule_basis = models.CharField(
        max_length=120, help_text="Lot rule revision in force when the study started."
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=12, choices=State, default=State.ACTIVE)
    closed_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "studies"
        constraints = [
            models.UniqueConstraint(
                fields=["protocol", "lot", "container_closure"],
                condition=models.Q(packaging=""),
                name="study_unique_scope",
                # The conditional index no longer supplies Django's legacy message by default.
                violation_error_code="unique_together",
                violation_error_message=(
                    "Study with this Protocol, Lot and Container closure already exists."
                ),
            ),
            models.CheckConstraint(
                condition=models.Q(additional_reason="")
                | (
                    ~models.Q(packaging="")
                    & models.Q(
                        additional_reason__in=[
                            "change",
                            "deviation",
                            "reworking",
                            "reprocessing",
                            "recovery",
                        ]
                    )
                ),
                name="stability_additional_reason",
            ),
        ]

    def __str__(self):
        return self.identifier


class ProductionFacts(models.Model):
    """One append-only chain for a lot, shared by all programmes for its material."""

    lot = models.ForeignKey("quality.Lot", on_delete=models.PROTECT, related_name="+")
    material = models.ForeignKey("catalog.Material", on_delete=models.PROTECT, related_name="+")
    year = models.PositiveSmallIntegerField()
    manufactured_on = models.DateField(null=True, blank=True)
    packaging = models.JSONField()
    basis = models.CharField(max_length=500)
    reason = models.TextField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    corrects = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="correction"
    )

    class Meta:
        ordering = ["-pk"]
        verbose_name_plural = "production facts"
        constraints = [
            models.UniqueConstraint(
                fields=["lot"],
                condition=models.Q(corrects__isnull=True),
                name="stability_production_original",
            ),
            models.CheckConstraint(
                # Separate bounds keep pg_get_constraintdef stable after pg_restore.
                condition=models.Q(year__gte=1, year__lte=9999)
                & (
                    models.Q(manufactured_on__isnull=True)
                    | models.Q(manufactured_on__year=models.F("year"))
                )
                & ~models.Q(packaging=[])
                & ~models.Q(basis__regex=r"^\s*$")
                & ~models.Q(reason__regex=r"^\s*$"),
                name="stability_production_stated",
            ),
        ]

    @property
    def manufactured(self):
        """Keep the precision recorded on the lot. A year has no day to format."""
        return self.manufactured_on or str(self.year)


class NoProduction(models.Model):
    """A quality statement for one protocol code, material, year and packaging type."""

    protocol = models.ForeignKey(Protocol, on_delete=models.PROTECT, related_name="+")
    year = models.PositiveSmallIntegerField()
    packaging = models.CharField(max_length=120)
    # A later manufacturing record retires the statement even if that record is later
    # corrected. The material lock serializes records even when timestamps coincide.
    observed_through = models.PositiveBigIntegerField()
    reason = models.TextField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]
        constraints = [
            models.CheckConstraint(
                # Separate bounds keep pg_get_constraintdef stable after pg_restore.
                condition=models.Q(year__gte=1, year__lte=9999)
                & ~models.Q(reason__regex=r"^\s*$")
                & ~models.Q(packaging__regex=r"^\s*$"),
                name="stability_no_production_stated",
            ),
        ]


class Pull(models.Model):
    class State(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        PULLED = "pulled", "Pulled"
        ACCEPTED = "accepted", "Accepted"
        MISSED = "missed", "Missed"

    class Outcome(models.TextChoices):
        CONFORMS = "conforms", "Meets the acceptance criteria"
        FAILS = "fails", "Does not meet the acceptance criteria"

    study = models.ForeignKey(Study, on_delete=models.PROTECT, related_name="pulls")
    timepoint = models.ForeignKey(ProtocolTimepoint, on_delete=models.PROTECT, related_name="+")
    due_date = models.DateField()
    state = models.CharField(max_length=12, choices=State, default=State.SCHEDULED)
    pulled_on = models.DateField(null=True, blank=True)
    pulled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    quantity_unit = models.CharField(max_length=20, blank=True)
    storage_location = models.CharField(max_length=120, blank=True)
    chamber = models.ForeignKey(
        "laboratory.Equipment", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    sample = models.ForeignKey(
        "quality.Sample", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    external_sample_ref = models.CharField(
        max_length=120, blank=True, help_text="Sample or study ID in the external stability system."
    )
    evidence_ref = models.CharField(max_length=200, blank=True)
    evidence_url = evidence_url()
    evidence_recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    deviation_reason = models.TextField(blank=True)
    missed_reason = models.TextField(blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    # Set when a pull tested in the system is accepted: how its reviewed results compare with
    # the acceptance criteria frozen on its tests, and the results the signature rests on.
    # Blank for a pull accepted on a linked sample or on external evidence.
    # The database keeps both defaults, so a release that does not know the columns can still
    # insert pulls while both are running.
    outcome = models.CharField(max_length=8, choices=Outcome, blank=True, db_default="")
    result_evidence = models.JSONField(default=dict, db_default={}, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["due_date", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["study", "timepoint"], name="pull_unique_timepoint"),
            models.UniqueConstraint(
                fields=["sample"],
                condition=models.Q(sample__isnull=False),
                name="pull_sample_unique",
            ),
            # An outcome and its evidence belong to an accepted pull, together or not at all.
            models.CheckConstraint(
                condition=models.Q(outcome="", result_evidence={})
                | (
                    models.Q(state="accepted")
                    & ~models.Q(outcome="")
                    & ~models.Q(result_evidence={})
                ),
                name="pull_outcome_when_accepted",
            ),
        ]

    @property
    def window(self):
        days = timedelta(days=self.timepoint.window_days)
        return self.due_date - days, self.due_date + days

    def timing(self, today=None):
        """('on_time'|'due'|'overdue'|'late'|'early', label) for display and queues."""
        today = today or timezone.localdate()
        opens, closes = self.window
        if self.state == self.State.SCHEDULED:
            if today > closes:
                return "overdue", "Overdue"
            if today >= opens:
                return "due", "Due"
            return "upcoming", "Upcoming"
        return "closed", self.get_state_display()

    @property
    def label(self):
        return f"{self.study.identifier} · {self.timepoint}"

    def __str__(self):
        return self.label


class StorageLocation(models.Model):
    """A place where reserve samples are kept (a room, cabinet, shelf, refrigerator or freezer),
    with the storage condition it keeps. Fixed once recorded, apart from its retirement; a
    location that holds a retained reserve sample is not retired (migration 0008)."""

    class State(models.TextChoices):
        IN_USE = "in_use", "In use"
        RETIRED = "retired", "Retired"

    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=160)
    condition = models.CharField(
        max_length=120,
        help_text="The storage condition the location keeps, for example 15–25 °C, 2–8 °C or "
        "−20 °C, protected from light.",
    )
    equipment = models.ForeignKey(
        "laboratory.Equipment",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="The refrigerator, freezer or chamber that keeps the condition, when it is in "
        "the equipment register.",
    )
    state = models.CharField(max_length=12, choices=State, default=State.IN_USE)
    retired_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(state="in_use", retired_at__isnull=True)
                | models.Q(state="retired", retired_at__isnull=False),
                name="storage_location_retired_time",
            )
        ]

    @property
    def label(self):
        return f"{self.code} · {self.name}"

    def __str__(self):
        return self.label


class ReserveSample(models.Model):
    """Identified reserve/retain sample. What was retained is fixed once recorded; where it is
    now and how much is left follow from its custody records, and its only change is its
    disposal, signed once every retention obligation and hold has cleared. Custody records,
    examinations, retention and holds sit in separate append-only records, and each custody
    record or examination advances the reserve's revision."""

    class State(models.TextChoices):
        RETAINED = "retained", "Retained"
        DISPOSED = "disposed", "Disposed of"

    class Examination(models.TextChoices):
        YEARLY = "yearly", "Every year"
        NONE = "none", "Not examined yearly"

    identifier = models.CharField(max_length=60, unique=True)
    lot = models.ForeignKey("quality.Lot", on_delete=models.PROTECT, related_name="+")
    container_description = models.CharField(
        max_length=200, help_text="Packaging as retained (for example full marketed package)."
    )
    # The place as text, for a reserve recorded before the register of storage locations.
    storage_location = models.CharField(max_length=120, blank=True)
    quantity = models.DecimalField(
        max_digits=14, decimal_places=4, validators=[MinValueValidator(0)]
    )
    test_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        validators=[MinValueValidator(0)],
        help_text="Quantity needed for one complete set of required tests.",
    )
    quantity_unit = models.CharField(max_length=20)
    minimum_multiple = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=2,
        validators=[MinValueValidator(0)],
        help_text="Minimum multiple of the test quantity to keep. The default 2 reflects "
        "researched drug and supplement reserve rules; the quality owner confirms applicability.",
    )
    retained_on = models.DateField()
    # Where the reserve was placed when it was retained, from the register; a reserve recorded
    # before the register has only the text of ``storage_location``.
    location = models.ForeignKey(
        StorageLocation, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    examination = models.CharField(
        "Visual examination",
        max_length=8,
        choices=Examination,
        default=Examination.YEARLY,
        help_text="Every year for the lots the laboratory selects (21 CFR 211.170(b) for drug "
        "products), unless the examination would affect the sample's integrity.",
    )
    examination_basis = models.CharField(
        "Why it is not examined yearly",
        max_length=200,
        blank=True,
        help_text="For example: not selected under the laboratory's procedure, or the "
        "examination would affect the sample's integrity.",
    )
    state = models.CharField(max_length=12, choices=State, default=State.RETAINED)
    revision = models.PositiveIntegerField(default=1)
    disposed_at = models.DateTimeField(null=True, blank=True)
    disposal_method = models.CharField(max_length=200, blank=True)
    disposal_reference = models.CharField(max_length=200, blank=True)
    # The retention obligations and holds as they stood when the disposal was signed, all clear.
    disposal_basis = models.JSONField(null=True, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-recorded_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(test_quantity__gt=0), name="reserve_test_quantity_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    state="retained",
                    disposed_at__isnull=True,
                    disposal_method="",
                    disposal_reference="",
                    disposal_basis__isnull=True,
                )
                | (
                    models.Q(
                        state="disposed",
                        disposed_at__isnull=False,
                        disposal_basis__isnull=False,
                    )
                    & ~models.Q(disposal_method="")
                ),
                name="reserve_disposal_complete",
            ),
            models.CheckConstraint(
                condition=models.Q(examination="yearly") | ~models.Q(examination_basis=""),
                name="reserve_examination_basis",
            ),
            models.CheckConstraint(
                condition=models.Q(location__isnull=False) | ~models.Q(storage_location=""),
                name="reserve_location_named",
            ),
        ]

    @property
    def multiple(self):
        return self.quantity / self.test_quantity

    @property
    def meets_minimum(self):
        return self.multiple >= self.minimum_multiple

    @property
    def retained(self):
        return self.state == self.State.RETAINED

    def clean(self):
        if self.examination == self.Examination.NONE and not self.examination_basis.strip():
            raise ValidationError(
                {"examination_basis": "Say why this reserve sample is not examined yearly."}
            )
        if not self.storage_location.strip() and self.location_id is None:
            raise ValidationError({"location": "Choose where the reserve sample is kept."})

    def __str__(self):
        return self.identifier


class RetentionObligation(models.Model):
    """One retention deadline from its own anchor. Append-only; the anchor may be set once when
    unknown at recording (for example last distribution). Every obligation must clear."""

    class Anchor(models.TextChoices):
        EXPIRY = "expiry", "Expiry or shelf-life date"
        LAST_DISTRIBUTION = "last_distribution", "Last associated batch distribution"
        PREPARATION = "preparation", "Preparation or record date"
        DISCONTINUED = "discontinued_use", "Discontinued use"

    lot = models.ForeignKey("quality.Lot", on_delete=models.PROTECT, related_name="+")
    reserve = models.ForeignKey(
        ReserveSample, null=True, blank=True, on_delete=models.PROTECT, related_name="obligations"
    )
    anchor_kind = models.CharField(max_length=24, choices=Anchor)
    anchor_date = models.DateField(null=True, blank=True)
    offset_months = models.PositiveIntegerField(help_text="Months retained after the anchor.")
    basis = models.CharField(
        max_length=200,
        help_text="Controlled basis, for example the regulatory-matrix row confirmed by quality.",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    anchor_set_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    anchor_set_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["lot_id", "pk"]

    @property
    def retain_until(self):
        if self.anchor_date is None:
            return None
        return add_months(self.anchor_date, self.offset_months)

    def clean(self):
        if self.anchor_date is not None and self.offset_months is not None:
            try:
                self.retain_until  # noqa: B018
            except ValueError, OverflowError:
                raise ValidationError(
                    {"offset_months": "The retention date falls outside the supported calendar."}
                ) from None

    def blocker(self, today=None):
        today = today or timezone.localdate()
        if self.anchor_date is None:
            return f"{self.get_anchor_kind_display()} is not yet known."
        if today <= self.retain_until:
            return f"Retention under {self.basis} runs through {self.retain_until.isoformat()}."
        return ""

    def __str__(self):
        return f"{self.lot} retention {self.get_anchor_kind_display()}"


class Hold(models.Model):
    class Kind(models.TextChoices):
        INVESTIGATION = "investigation", "Investigation"
        REGULATORY = "regulatory", "Regulatory"
        LEGAL = "legal", "Legal"
        QUALITY = "quality", "Quality"

    class State(models.TextChoices):
        ACTIVE = "active", "Active"
        RELEASED = "released", "Released"

    lot = models.ForeignKey("quality.Lot", on_delete=models.PROTECT, related_name="+")
    reserve = models.ForeignKey(
        ReserveSample, null=True, blank=True, on_delete=models.PROTECT, related_name="holds"
    )
    kind = models.CharField(max_length=16, choices=Kind)
    reason = models.TextField()
    reference = models.CharField(
        max_length=200, blank=True, help_text="Investigation, CAPA or legal-matter ID."
    )
    placed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    placed_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=12, choices=State, default=State.ACTIVE)
    released_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-placed_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(state="active", released_at__isnull=True)
                | models.Q(state="released", released_at__isnull=False),
                name="hold_release_time",
            )
        ]

    @property
    def identifier(self):
        return f"HOLD-{self.pk}"

    def __str__(self):
        return self.identifier


class ReserveCustody(models.Model):
    """One step in the custody of a reserve sample: moved to another storage location, or a
    quantity withdrawn from it. Append-only (migration 0008); ``from_location`` and
    ``remaining`` are what the reserve showed when the step was recorded."""

    class Kind(models.TextChoices):
        MOVED = "moved", "Moved"
        WITHDRAWN = "withdrawn", "Withdrawn"

    class Purpose(models.TextChoices):
        INVESTIGATION = "investigation", "An investigation"
        COMPLAINT = "complaint", "A complaint"
        AUTHORITY = "authority", "A request of an authority"
        OTHER = "other", "Another purpose, stated in the reason"

    reserve = models.ForeignKey(ReserveSample, on_delete=models.PROTECT, related_name="custody")
    kind = models.CharField(max_length=12, choices=Kind)
    # Where the reserve was: null for a reserve recorded with its place as text only.
    from_location = models.ForeignKey(
        StorageLocation, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    to_location = models.ForeignKey(
        StorageLocation, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    quantity = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    remaining = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    purpose = models.CharField(max_length=16, choices=Purpose, blank=True)
    reference = models.CharField(
        max_length=200, blank=True, help_text="Investigation, complaint or request ID."
    )
    reason = models.TextField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["reserve_id", "pk"]
        verbose_name = "custody record"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    kind="moved",
                    to_location__isnull=False,
                    quantity__isnull=True,
                    remaining__isnull=True,
                    purpose="",
                )
                | models.Q(
                    kind="withdrawn",
                    to_location__isnull=True,
                    quantity__gt=0,
                    remaining__gte=0,
                )
                & ~models.Q(purpose=""),
                name="reserve_custody_kind",
            )
        ]

    @property
    def identifier(self):
        return f"CUS-{self.pk}"

    def __str__(self):
        return self.identifier


class ReserveExamination(models.Model):
    """A visual examination of a reserve sample for evidence of deterioration, or the record
    that it was not examined that year and why. Append-only (migration 0008). Evidence of
    deterioration places an investigation hold on the reserve in the same transaction."""

    class Finding(models.TextChoices):
        NO_DETERIORATION = "no_deterioration", "No evidence of deterioration"
        DETERIORATION = "deterioration", "Evidence of deterioration"
        NOT_EXAMINED = "not_examined", "Not examined"

    reserve = models.ForeignKey(
        ReserveSample, on_delete=models.PROTECT, related_name="examinations"
    )
    examined_on = models.DateField()
    finding = models.CharField(max_length=20, choices=Finding)
    observations = models.TextField(
        blank=True,
        help_text="What was seen; required for evidence of deterioration, and the reason when "
        "it was not examined.",
    )
    hold = models.OneToOneField(
        Hold, null=True, blank=True, on_delete=models.PROTECT, related_name="examination"
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["reserve_id", "-examined_on", "-pk"]
        verbose_name = "visual examination"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(finding="no_deterioration", hold__isnull=True)
                | models.Q(finding="deterioration", hold__isnull=False) & ~models.Q(observations="")
                | models.Q(finding="not_examined", hold__isnull=True) & ~models.Q(observations=""),
                name="reserve_examination_finding",
            )
        ]

    @property
    def identifier(self):
        return f"EXA-{self.pk}"

    def __str__(self):
        return self.identifier


class ShelfLifeEvaluation(models.Model):
    """A statistical evaluation of the shelf life (or retest period) that one test supports at
    one storage condition, from the results of the studies of one protocol and container
    closure (ICH Q1E, Appendix B; ``stability.regression``).

    Quality drafts it: the test's acceptance criterion is taken from the version in force of the
    protocol's specification and kept with the draft, and quality chooses the studies and the
    direction the attribute is expected to change in. The results and the figures are worked
    out from the record whenever a draft is read. A quality person who neither drafted nor
    changed it, and who produced none of its results' data, concludes it with a signature that
    freezes the results, the figures and the shelf life recorded. A draft that will not be
    concluded is withdrawn. Nothing is deleted, and a concluded or withdrawn evaluation never
    changes (migration 0007).
    """

    class State(models.TextChoices):
        DRAFT = "draft", "Draft"
        CONCLUDED = "concluded", "Concluded"
        WITHDRAWN = "withdrawn", "Withdrawn"

    class Direction(models.TextChoices):
        DECREASES = "decreases", "Expected to decrease"
        INCREASES = "increases", "Expected to increase"
        EITHER = "either", "Could change either way, or not known"

    class Outcome(models.TextChoices):
        SUPPORTED = "supported", "Shelf life supported"
        NOT_SUPPORTED = "not_supported", "No shelf life supported"

    protocol_code = models.CharField("Protocol", max_length=60)
    product = models.CharField(max_length=160)
    container_closure = models.CharField(max_length=200)
    condition = models.CharField("Storage condition", max_length=80)
    specification = models.ForeignKey(
        "catalog.Specification", on_delete=models.PROTECT, related_name="+"
    )
    specification_version = models.PositiveIntegerField()
    test_code = models.SlugField("Test code", max_length=80)
    name = models.CharField("Test", max_length=160)
    unit = models.CharField(max_length=24)
    decimals = models.PositiveSmallIntegerField("Reporting decimals", null=True, blank=True)
    lower_limit = models.DecimalField(max_digits=20, decimal_places=8, null=True, blank=True)
    upper_limit = models.DecimalField(max_digits=20, decimal_places=8, null=True, blank=True)
    direction = models.CharField(
        "Expected change",
        max_length=12,
        choices=Direction.choices,
        help_text="Decides which confidence limit is compared with the acceptance criterion: "
        "the lower one-sided limit for a decrease, the upper for an increase, two-sided limits "
        "otherwise.",
    )
    purpose = models.TextField(
        help_text="Why the shelf life is evaluated now, for example the data for a proposed "
        "shelf life or the annual review of the studies."
    )
    drafted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    drafted_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=12, choices=State.choices, default=State.DRAFT)
    outcome = models.CharField(max_length=16, choices=Outcome.choices, blank=True)
    shelf_life_months = models.PositiveSmallIntegerField(
        "Shelf life (months)", null=True, blank=True
    )
    conclusion = models.TextField(blank=True)
    concluded_at = models.DateTimeField(null=True, blank=True)
    content = models.JSONField(null=True, blank=True)
    content_hash = models.CharField(max_length=64, blank=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "shelf-life evaluation"
        ordering = ["-drafted_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["protocol_code", "container_closure", "condition", "test_code"],
                condition=models.Q(state="draft"),
                name="stability_shelf_life_one_draft",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    state="draft",
                    outcome="",
                    shelf_life_months__isnull=True,
                    conclusion="",
                    concluded_at__isnull=True,
                    content__isnull=True,
                    content_hash="",
                    withdrawn_at__isnull=True,
                )
                | models.Q(
                    ~models.Q(conclusion=""),
                    ~models.Q(content_hash=""),
                    models.Q(outcome="supported", shelf_life_months__gt=0)
                    | models.Q(outcome="not_supported", shelf_life_months__isnull=True),
                    state="concluded",
                    concluded_at__isnull=False,
                    content__isnull=False,
                    withdrawn_at__isnull=True,
                )
                | models.Q(
                    state="withdrawn",
                    outcome="",
                    shelf_life_months__isnull=True,
                    conclusion="",
                    concluded_at__isnull=True,
                    content__isnull=True,
                    content_hash="",
                    withdrawn_at__isnull=False,
                ),
                name="stability_shelf_life_states",
            ),
            models.CheckConstraint(
                condition=models.Q(direction="decreases", lower_limit__isnull=False)
                | models.Q(direction="increases", upper_limit__isnull=False)
                | models.Q(
                    models.Q(lower_limit__isnull=False) | models.Q(upper_limit__isnull=False),
                    direction="either",
                ),
                name="stability_shelf_life_criterion",
            ),
            models.CheckConstraint(
                condition=models.Q(lower_limit__isnull=True)
                | models.Q(upper_limit__isnull=True)
                | models.Q(lower_limit__lt=models.F("upper_limit")),
                name="stability_shelf_life_ordered",
            ),
            models.CheckConstraint(
                condition=~models.Q(purpose__regex=r"^\s*$"), name="stability_shelf_life_purpose"
            ),
        ]

    @property
    def identifier(self):
        return f"SLE-{self.pk}"

    @property
    def title(self):
        return f"{self.name} · {self.protocol_code} · {self.condition}"

    def __str__(self):
        return f"{self.identifier} {self.title}"


class ShelfLifeStudy(models.Model):
    """A study whose results a shelf-life evaluation uses: a study of the evaluation's protocol
    code and container closure. Added and removed only while the evaluation is a draft."""

    evaluation = models.ForeignKey(
        ShelfLifeEvaluation, on_delete=models.PROTECT, related_name="study_links"
    )
    study = models.ForeignKey(Study, on_delete=models.PROTECT, related_name="shelf_life_links")

    class Meta:
        verbose_name = "study of a shelf-life evaluation"
        ordering = ["study_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["evaluation", "study"], name="stability_shelf_life_study_unique"
            )
        ]

    def __str__(self):
        return f"{self.study} in {self.evaluation.identifier}"


class StabilityReport(models.Model):
    """A report of the results of one stability study (interim or final), or a summary of the
    results of every study of a protocol, with a conclusion (EU GMP Part I 6.29 and 6.36).

    A quality person writes it: what the record holds at that moment (the protocol version, the
    lots and container closures, every reviewed result by condition and time point with its
    criterion, the time points not yet tested or reviewed, missed pulls, investigations,
    out-of-trend alerts and the shelf-life evaluations that use the studies) is frozen with the
    conclusion and never worked out again, so results reviewed later appear only in a later
    report. A second quality person who did not write it signs it, or it is withdrawn. A final
    report is of a closed study. Each report names the previous signed report of its study or
    protocol. Nothing is deleted, and a signed or withdrawn report never changes (migration
    0013). A report holds no lot and no study: closing a study does not need one.
    """

    class Kind(models.TextChoices):
        INTERIM = "interim", "Interim report"
        FINAL = "final", "Final report"
        SUMMARY = "summary", "Protocol summary"

    class State(models.TextChoices):
        AWAITING = "awaiting", "Awaiting signature"
        SIGNED = "signed", "Signed"
        WITHDRAWN = "withdrawn", "Withdrawn"

    kind = models.CharField(max_length=8, choices=Kind.choices)
    protocol = models.ForeignKey(Protocol, on_delete=models.PROTECT, related_name="+")
    protocol_code = models.CharField("Protocol", max_length=60)
    study = models.ForeignKey(
        Study, null=True, blank=True, on_delete=models.PROTECT, related_name="reports"
    )
    previous = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    conclusion = models.TextField(
        help_text="Whether the product remains within its criteria under the stored conditions "
        "and whether the results still support the shelf life or retest period."
    )
    content = models.JSONField()
    content_hash = models.CharField(max_length=64)
    written_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    written_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=10, choices=State.choices, default=State.AWAITING)
    signed_at = models.DateTimeField(null=True, blank=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "stability report"
        ordering = ["-written_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(kind__in=["interim", "final"], study__isnull=False)
                | models.Q(kind="summary", study__isnull=True),
                name="stability_report_scope",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    state="awaiting", signed_at__isnull=True, withdrawn_at__isnull=True
                )
                | models.Q(state="signed", signed_at__isnull=False, withdrawn_at__isnull=True)
                | models.Q(state="withdrawn", signed_at__isnull=True, withdrawn_at__isnull=False),
                name="stability_report_states",
            ),
            models.CheckConstraint(
                condition=~models.Q(conclusion__regex=r"^\s*$") & ~models.Q(content_hash=""),
                name="stability_report_conclusion",
            ),
            models.UniqueConstraint(
                fields=["study"],
                condition=models.Q(state="awaiting", study__isnull=False),
                name="stability_report_one_awaiting_per_study",
            ),
            models.UniqueConstraint(
                fields=["protocol_code"],
                condition=models.Q(state="awaiting", kind="summary"),
                name="stability_report_one_awaiting_summary",
            ),
        ]

    @property
    def identifier(self):
        return f"SR-{self.pk}"

    @property
    def subject(self):
        if self.study_id:
            return self.study.identifier
        return f"Every study of {self.protocol_code}"

    def __str__(self):
        return f"{self.identifier} {self.get_kind_display()}"


class StabilityReportStudy(models.Model):
    """A study whose results a report holds, written with the report and never changed: the lot
    export and the study's page find their reports through it."""

    report = models.ForeignKey(
        StabilityReport, on_delete=models.PROTECT, related_name="study_links"
    )
    study = models.ForeignKey(Study, on_delete=models.PROTECT, related_name="report_links")

    class Meta:
        verbose_name = "study of a stability report"
        ordering = ["study_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["report", "study"], name="stability_report_study_unique"
            )
        ]

    def __str__(self):
        return f"{self.study} in {self.report.identifier}"


class SummarySchedule(models.Model):
    """How often quality reviews the summary of a protocol's studies: each setting is a new row,
    and the latest for the protocol code is in force. No summary is due until one is set; an
    empty interval stops the reviews. Never changed or deleted (migration 0013)."""

    protocol_code = models.CharField("Protocol", max_length=60)
    interval_months = models.PositiveSmallIntegerField(
        "Review every (months)",
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(120)],
    )
    reason = models.TextField()
    set_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    set_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "summary review interval"
        ordering = ["-set_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(interval_months__isnull=True)
                | models.Q(interval_months__gte=1, interval_months__lte=120),
                name="stability_summary_interval_range",
            ),
            models.CheckConstraint(
                condition=~models.Q(reason__regex=r"^\s*$"), name="stability_summary_reason"
            ),
        ]

    def __str__(self):
        return f"{self.protocol_code} every {self.interval_months} months"


class StorageExcursion(models.Model):
    """A time a storage location was outside the condition it keeps: when it began and ended,
    what went outside it and how far, and the evidence of the monitoring system. The records it
    may have affected (the lot samples and reserve samples held there then and, for a stability
    chamber, the studies and pulls stored in it) are found from the custody records
    (``stability.excursions``), shown while it awaits review and frozen with its conclusion.

    Anyone in the laboratory records it, and its end once known if it was still going on. A
    quality person who recorded neither concludes it with a signature: no effect on what was
    stored, or the effect assessed in a concluded impact assessment of it; or withdraws it,
    recorded in error. What was recorded is fixed and a closed excursion never changes
    (migration 0009)."""

    class Parameter(models.TextChoices):
        TEMPERATURE = "temperature", "Temperature"
        HUMIDITY = "humidity", "Relative humidity"
        OTHER = "other", "Another condition"

    class State(models.TextChoices):
        AWAITING = "awaiting", "Awaiting review"
        CONCLUDED = "concluded", "Concluded"
        WITHDRAWN = "withdrawn", "Withdrawn"

    class Outcome(models.TextChoices):
        NO_EFFECT = "no_effect", "No effect on what was stored"
        ASSESSED = "assessed", "Effect assessed in an impact assessment"

    UNITS = {Parameter.TEMPERATURE: "°C", Parameter.HUMIDITY: "% RH"}

    location = models.ForeignKey(
        StorageLocation, on_delete=models.PROTECT, related_name="excursions"
    )
    started_at = models.DateTimeField("Began")
    ended_at = models.DateTimeField("Ended", null=True, blank=True)
    parameter = models.CharField("What went outside", max_length=12, choices=Parameter)
    extreme = models.DecimalField(
        "Most extreme reading", max_digits=9, decimal_places=3, null=True, blank=True
    )
    unit = models.CharField(max_length=20, blank=True)
    description = models.TextField("What happened")
    monitoring_system = models.CharField(
        "Monitoring system",
        max_length=200,
        help_text="The monitoring system, data logger or sensor that shows the excursion.",
    )
    monitoring_reference = models.CharField(
        "Evidence reference",
        max_length=200,
        help_text="The alarm, report or export of the monitoring system that shows it.",
    )
    monitoring_url = evidence_url()
    immediate_action = models.TextField("Action taken", blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    # Set when the end is recorded after the excursion was: who recorded it and when.
    end_recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    end_recorded_at = models.DateTimeField(null=True, blank=True)
    state = models.CharField(max_length=12, choices=State, default=State.AWAITING)
    outcome = models.CharField(max_length=12, choices=Outcome, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_reason = models.TextField(blank=True)
    # The excursion and the records it found, as concluded (stability.storage-excursion/1).
    evidence = models.JSONField(default=dict, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-started_at", "-pk"]
        verbose_name = "storage excursion"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ended_at__isnull=True)
                | models.Q(ended_at__gt=models.F("started_at")),
                name="storage_excursion_ordered",
            ),
            models.CheckConstraint(
                condition=models.Q(parameter="other")
                | models.Q(extreme__isnull=False) & ~models.Q(unit=""),
                name="storage_excursion_reading",
            ),
            models.CheckConstraint(
                condition=models.Q(extreme__isnull=True) | ~models.Q(unit=""),
                name="storage_excursion_unit",
            ),
            models.CheckConstraint(
                condition=models.Q(end_recorded_by__isnull=True, end_recorded_at__isnull=True)
                | models.Q(
                    ended_at__isnull=False,
                    end_recorded_by__isnull=False,
                    end_recorded_at__isnull=False,
                ),
                name="storage_excursion_end_recorded",
            ),
            models.CheckConstraint(
                condition=models.Q(state="awaiting", outcome="", decided_at__isnull=True)
                | models.Q(
                    state="concluded",
                    outcome__in=["no_effect", "assessed"],
                    decided_at__isnull=False,
                    ended_at__isnull=False,
                )
                | models.Q(state="withdrawn", outcome="", decided_at__isnull=False),
                name="storage_excursion_state",
            ),
        ]

    @property
    def identifier(self):
        return f"EXC-{self.pk}"

    @property
    def label(self):
        return self.identifier

    @property
    def awaiting(self):
        return self.state == self.State.AWAITING

    @property
    def reading(self):
        """The most extreme reading with its unit, or "" when none was recorded."""
        if self.extreme is None:
            return ""
        return f"{plain(self.extreme)} {self.unit}".strip()

    def __str__(self):
        return self.identifier
