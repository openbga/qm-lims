from django.conf import settings
from django.db import models
from django.db.models import Q

from catalog.models import ControlledRevision, Stage
from catalog.units import QUANTITY_UNITS, plain


class SamplingBasis(models.TextChoices):
    FIXED = "fixed", "Fixed number of containers"
    SQRT_PLUS_ONE = "sqrt_plus_one", "1 + √N containers, rounded up"
    ALL = "all", "Every container"
    PERCENT = "percent", "Percentage of containers, rounded up"


PARAMETER_BASES = (SamplingBasis.FIXED, SamplingBasis.PERCENT)


class SamplingPlan(models.Model):
    """Identity of the sampling plan for one material at one stage."""

    code = models.SlugField(max_length=60, unique=True)
    title = models.CharField(max_length=200)
    material = models.ForeignKey(
        "catalog.Material", on_delete=models.PROTECT, related_name="sampling_plans"
    )
    stage = models.CharField(max_length=16, choices=Stage.choices)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["material", "stage"], name="sampling_plan_unique")
        ]

    def __str__(self):
        return f"{self.code} · {self.title}"


class SamplingPlanRevision(ControlledRevision):
    PARENT_FIELD = "plan"

    plan = models.ForeignKey(SamplingPlan, on_delete=models.PROTECT, related_name="revisions")
    basis = models.CharField(max_length=16, choices=SamplingBasis.choices)
    parameter = models.DecimalField(
        max_digits=8,
        decimal_places=3,
        null=True,
        blank=True,
        help_text="Container count for a fixed plan, or percentage for a percentage plan.",
    )
    minimum_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        help_text="Minimum total amount to collect, including any reserve.",
    )
    quantity_unit = models.CharField(max_length=8, choices=QUANTITY_UNITS)
    validated_procedure = models.CharField(max_length=200, blank=True, db_default="")
    composite_allowed = models.BooleanField(default=False)
    max_composite = models.PositiveIntegerField(blank=True, null=True)
    instructions = models.TextField(
        help_text="Sampling tools, location, precautions and labelling."
    )
    rationale = models.TextField(
        help_text="Why this plan is representative; required for reduced or subset sampling."
    )

    class Meta(ControlledRevision.Meta):
        constraints = ControlledRevision.Meta.constraints + [
            models.UniqueConstraint(
                fields=["plan", "version"], name="sampling_plan_version_unique"
            ),
            models.CheckConstraint(
                # Existing versions may have allowed composites without setting a maximum.
                # They keep their signature and cannot create a composite.
                condition=Q(max_composite__isnull=True)
                | Q(composite_allowed=True, max_composite__gte=2),
                name="sampling_plan_composite_limit",
            ),
            models.CheckConstraint(
                condition=Q(minimum_quantity__gt=0), name="sampling_plan_quantity_positive"
            ),
            models.CheckConstraint(
                condition=(Q(basis__in=["fixed", "percent"]) & Q(parameter__gt=0))
                | (Q(basis__in=["sqrt_plus_one", "all"]) & Q(parameter__isnull=True)),
                name="sampling_plan_parameter_shape",
            ),
        ]

    def __str__(self):
        return f"{self.plan.code} v{self.version}"

    @property
    def marked_basis_label(self):
        if not self.validated_procedure:
            return str(SamplingBasis.ALL.label)
        label = self.get_basis_display()
        if self.parameter is not None:
            label += f" · {plain(self.parameter)}"
            if self.basis == SamplingBasis.PERCENT:
                label += " %"
        return label

    def content(self):
        return {
            "schema": "oq.sampling_plan/1",
            "plan": {
                "id": self.plan_id,
                "code": self.plan.code,
                "title": self.plan.title,
                "material": self.plan.material.code,
                "stage": self.plan.stage,
            },
            "version": self.version,
            "basis": self.basis,
            "parameter": plain(self.parameter),
            "minimum_quantity": plain(self.minimum_quantity),
            "quantity_unit": self.quantity_unit,
            "composite_allowed": self.composite_allowed,
            **(
                {"validated_procedure": self.validated_procedure}
                if self.validated_procedure
                else {}
            ),
            **({"max_composite": self.max_composite} if self.max_composite is not None else {}),
            "instructions": self.instructions,
            "rationale": self.rationale,
            "effective_from": self.effective_from.isoformat(),
            "effective_until": self.effective_until.isoformat(),
        }


class AssignmentStatus(models.TextChoices):
    READY = "ready", "Requirements assigned"
    HOLD = "hold", "Applicability hold"


class AssignmentOrigin(models.TextChoices):
    ASSIGNED = "assigned", "Assigned"
    REPLACED = "replaced", "Replaced during testing"
    DECIDED = "decided", "Conflict decided by quality"


class LotAssignment(models.Model):
    """Frozen requirements applied to a lot, or an explicit hold. Append-only; latest is current.

    Before testing starts an analyst or quality assigns requirements, and assigns them again
    when needed. Once testing has started only a signed replacement adds an assignment
    (``origin`` replaced): ``replacement`` keeps what it changed, which tests carried over and
    which were superseded, and the lot revision its signature is bound to.

    A lot is assigned under one or more scopes (``scopes``; ``scope`` is the first, and the
    only one on rows written before several could be named). When the specifications that
    apply state a test differently the assignment is a hold, and quality's signed decision
    adds the next one (``origin`` decided): ``decision`` keeps what was chosen for each test,
    what it was chosen over, and the lot revision its signature is bound to.
    """

    lot = models.ForeignKey("quality.Lot", on_delete=models.PROTECT, related_name="qc_assignments")
    material = models.ForeignKey("catalog.Material", on_delete=models.PROTECT, related_name="+")
    stage = models.CharField(max_length=16, choices=Stage.choices)
    scope = models.SlugField(max_length=60, default="general")
    # The database keeps the default, so a release that does not know the column can still
    # insert while both are running.
    scopes = models.JSONField(default=list, db_default=[], blank=True)
    status = models.CharField(max_length=8, choices=AssignmentStatus.choices)
    hold_reasons = models.JSONField(default=list, blank=True)
    specification_revision = models.ForeignKey(
        "catalog.SpecificationRevision",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    plan_revision = models.ForeignKey(
        SamplingPlanRevision, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    payload = models.JSONField(null=True, blank=True)
    payload_hash = models.CharField(max_length=64, blank=True)
    supersedes = models.OneToOneField(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="superseded_by"
    )
    origin = models.CharField(
        max_length=10, choices=AssignmentOrigin.choices, default=AssignmentOrigin.ASSIGNED
    )
    replacement = models.JSONField(null=True, blank=True)
    decision = models.JSONField(null=True, blank=True)
    reason = models.TextField()
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-assigned_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(status="ready")
                    & Q(payload__isnull=False)
                    & Q(specification_revision__isnull=False)
                    & Q(plan_revision__isnull=False)
                )
                | (Q(status="hold") & Q(payload__isnull=True)),
                name="lot_assignment_shape",
            ),
            # A replacement and a decided conflict always yield complete requirements, follow
            # an assignment and keep their own evidence; an ordinary assignment carries none.
            models.CheckConstraint(
                condition=Q(origin="assigned", replacement__isnull=True, decision__isnull=True)
                | Q(
                    origin="replaced",
                    replacement__isnull=False,
                    decision__isnull=True,
                    status="ready",
                    supersedes__isnull=False,
                )
                | Q(
                    origin="decided",
                    replacement__isnull=True,
                    decision__isnull=False,
                    status="ready",
                    supersedes__isnull=False,
                ),
                name="lot_assignment_origin",
            ),
        ]

    @property
    def is_replacement(self):
        return self.origin == AssignmentOrigin.REPLACED

    @property
    def is_decision(self):
        return self.origin == AssignmentOrigin.DECIDED

    @property
    def scope_list(self):
        """The scopes the lot was assigned under; rows written before several could be named
        hold one."""
        return list(self.scopes) or [self.scope]

    def __str__(self):
        return f"{self.lot} requirements #{self.pk}"


class SamplingPurpose(models.TextChoices):
    ROUTINE = "routine", "Routine sampling"
    LOT = "lot", "Separate lot sample for unmarked tests"
    RESAMPLE = "resample", "Resample for an investigation"


class SamplingRecord(models.Model):
    """What was actually sampled, by whom, against which approved plan. Corrections add a record."""

    lot = models.ForeignKey(
        "quality.Lot", on_delete=models.PROTECT, related_name="sampling_records"
    )
    sample = models.ForeignKey(
        "quality.Sample", on_delete=models.PROTECT, related_name="sampling_records"
    )
    assignment = models.ForeignKey(LotAssignment, on_delete=models.PROTECT, related_name="+")
    plan_revision = models.ForeignKey(
        SamplingPlanRevision, on_delete=models.PROTECT, related_name="+"
    )
    # Legacy records describe just their sample. A structured record links all its
    # samples through SampleSource, including that first sample, in the same transaction.
    linked_samples = models.PositiveIntegerField(default=0, db_default=0)
    containers_total = models.PositiveIntegerField()
    containers_required = models.PositiveIntegerField()
    containers_sampled = models.PositiveIntegerField()
    container_ids = models.TextField(help_text="Identifiers of the containers sampled.")
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    quantity_unit = models.CharField(max_length=8, choices=QUANTITY_UNITS)
    location = models.CharField(max_length=160)
    sampled_at = models.DateTimeField()
    sampled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    deviation = models.TextField(blank=True)
    reason = models.TextField()
    corrects = models.OneToOneField(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="corrected_by"
    )
    purpose = models.CharField(
        max_length=12, choices=SamplingPurpose.choices, default=SamplingPurpose.ROUTINE
    )
    resample_of = models.ForeignKey(
        "quality.Sample", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["recorded_at", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="sampling_quantity_positive"),
            models.CheckConstraint(
                condition=Q(linked_samples=0)
                | Q(purpose="routine", linked_samples__gte=models.F("containers_sampled")),
                name="sampling_linked_sample_count",
            ),
            models.CheckConstraint(
                condition=Q(containers_sampled__gte=1)
                & Q(containers_sampled__lte=models.F("containers_total")),
                name="sampling_containers_within_lot",
            ),
            models.CheckConstraint(
                condition=(Q(purpose__in=["routine", "lot"]) & Q(resample_of__isnull=True))
                | (Q(purpose="resample") & Q(resample_of__isnull=False)),
                name="sampling_resample_link",
            ),
        ]

    def __str__(self):
        return f"Sampling of {self.sample}"

    @property
    def deviates(self):
        return bool(self.deviation)


class SampleSource(models.Model):
    """One sample of an individual sampling record. A correction copies the same samples.

    The identifier belongs only to a container sample. A composite names its individual
    samples by their primary keys, fixed with the record. Storage is the place at collection.
    Laboratory custody starts separately at sample receipt.
    """

    class Kind(models.TextChoices):
        CONTAINER = "container", "Individual container"
        LOT = "lot", "Lot sample"
        COMPOSITE = "composite", "Composite"

    record = models.ForeignKey(SamplingRecord, on_delete=models.PROTECT, related_name="sources")
    sample = models.ForeignKey("quality.Sample", on_delete=models.PROTECT, related_name="sources")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    identifier = models.CharField(max_length=80, blank=True)
    members = models.JSONField(default=list, blank=True)
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    storage = models.CharField(max_length=160)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["record", "sample"], name="sampling_one_source"),
            models.UniqueConstraint(
                fields=["record", "identifier"],
                condition=Q(kind="container"),
                name="sampling_one_container",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0)
                & ~Q(storage__regex=r"^\s*$")
                & (
                    Q(kind="container", members=[]) & ~Q(identifier__regex=r"^\s*$")
                    | Q(kind="lot", identifier="", members=[])
                    | Q(kind="composite", identifier="") & ~Q(members=[])
                ),
                name="sampling_source_shape",
            ),
        ]

    def __str__(self):
        return self.identifier or self.get_kind_display()


class DeviationStatus(models.TextChoices):
    PENDING = "pending", "Awaiting quality assessment"
    ACCEPTED = "accepted", "Accepted by quality"
    REJECTED = "rejected", "Rejected by quality"


class DeviationReview(models.Model):
    """Independent signed quality assessment of one sampling record's deviation."""

    record = models.OneToOneField(
        SamplingRecord, on_delete=models.PROTECT, related_name="deviation_review"
    )
    status = models.CharField(
        max_length=10, choices=DeviationStatus.choices, default=DeviationStatus.PENDING
    )
    revision = models.PositiveIntegerField(default=1)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(Q(status="pending") & Q(decided_by__isnull=True))
                | (
                    ~Q(status="pending") & Q(decided_by__isnull=False) & Q(decided_at__isnull=False)
                ),
                name="deviation_review_decided",
            )
        ]

    def __str__(self):
        return f"Deviation review of {self.record.sample}"


class ReceiptStatus(models.TextChoices):
    ACCEPTED = "accepted", "Accepted"
    PENDING = "pending", "Awaiting quality assessment"
    REJECTED = "rejected", "Rejected"


class TransportCondition(models.TextChoices):
    KEPT = "kept", "Kept"
    NOT_KEPT = "not_kept", "Not kept"
    NOT_STATED = "not_stated", "No condition stated"


# Every check found as expected: the receipt is accepted as recorded. Anything else is a deviation
# that quality assesses with a signature.
RECEIPT_AS_EXPECTED = Q(identity_ok=True, container_ok=True, quantity_ok=True) & ~Q(
    condition=TransportCondition.NOT_KEPT
)


class SampleReceipt(models.Model):
    """The receipt of a lot's sample in the laboratory: when it arrived, how much, what the checks
    on receipt found and where it was put. Fixed once recorded. A receipt whose checks found a
    deviation awaits the signed assessment of quality, its only change: accepted for testing
    with the deviation, or rejected (the sample then takes no tests)."""

    sample = models.OneToOneField(
        "quality.Sample", on_delete=models.PROTECT, related_name="receipt"
    )
    received_at = models.DateTimeField()
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    quantity_unit = models.CharField(max_length=8, choices=QUANTITY_UNITS)
    identity_ok = models.BooleanField("The label matches the sampling record")
    container_ok = models.BooleanField("The container is intact and closed")
    quantity_ok = models.BooleanField("There is enough for the tests")
    condition = models.CharField(
        "Storage condition in transport", max_length=12, choices=TransportCondition.choices
    )
    temperature = models.DecimalField(
        "Temperature on receipt", max_digits=6, decimal_places=2, null=True, blank=True
    )
    observations = models.TextField(blank=True)
    location = models.ForeignKey(
        "stability.StorageLocation", on_delete=models.PROTECT, related_name="+"
    )
    status = models.CharField(max_length=10, choices=ReceiptStatus.choices)
    revision = models.PositiveIntegerField(default=1)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "sample receipt"
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="sample_receipt_quantity_positive"
            ),
            models.CheckConstraint(
                condition=(
                    RECEIPT_AS_EXPECTED
                    & Q(status="accepted", decided_by__isnull=True, decided_at__isnull=True)
                )
                | (
                    ~RECEIPT_AS_EXPECTED
                    & ~Q(observations="")
                    & (
                        Q(status="pending", decided_by__isnull=True, decided_at__isnull=True)
                        | Q(
                            status__in=["accepted", "rejected"],
                            decided_by__isnull=False,
                            decided_at__isnull=False,
                        )
                    )
                ),
                name="sample_receipt_checks_decide",
            ),
        ]

    @property
    def identifier(self):
        return self.sample.reference

    @property
    def deviates(self):
        return not (
            self.identity_ok
            and self.container_ok
            and self.quantity_ok
            and self.condition != TransportCondition.NOT_KEPT
        )

    def findings(self):
        """The checks that did not find what was expected, in words."""
        found = []
        if not self.identity_ok:
            found.append("the label does not match the sampling record")
        if not self.container_ok:
            found.append("the container is not intact and closed")
        if not self.quantity_ok:
            found.append("there is not enough for the tests")
        if self.condition == TransportCondition.NOT_KEPT:
            found.append("the storage condition was not kept in transport")
        return found

    def __str__(self):
        return f"Receipt of {self.sample}"


class SampleCustody(models.Model):
    """One step in the custody of a received lot sample, append-only: a move to another storage
    location, or its disposal (once). Where the sample is follows from its receipt and its latest
    move."""

    class Kind(models.TextChoices):
        MOVED = "moved", "Moved"
        DISPOSED = "disposed", "Disposed of"

    sample = models.ForeignKey("quality.Sample", on_delete=models.PROTECT, related_name="custody")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    from_location = models.ForeignKey(
        "stability.StorageLocation",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    to_location = models.ForeignKey(
        "stability.StorageLocation",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    method = models.CharField(max_length=200, blank=True)
    reason = models.TextField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "sample custody record"
        verbose_name_plural = "sample custody records"
        ordering = ["recorded_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=(Q(kind="moved") & Q(to_location__isnull=False) & Q(method=""))
                | (Q(kind="disposed") & Q(to_location__isnull=True) & ~Q(method="")),
                name="sample_custody_kind_fields",
            ),
            models.CheckConstraint(condition=~Q(reason=""), name="sample_custody_reason"),
            models.UniqueConstraint(
                fields=["sample"],
                condition=Q(kind="disposed"),
                name="sample_disposed_once",
            ),
        ]

    @property
    def identifier(self):
        return f"{self.sample.reference} {self.get_kind_display().lower()}"

    def __str__(self):
        return f"{self.get_kind_display()} {self.sample}"


# An aliquot's identifier is at most this long: its sample's reference and "-A<number>" for
# each step from the sample.
ALIQUOT_IDENTIFIER_MAX = 120


class SampleAliquot(models.Model):
    """A portion of a received lot sample put in a container of its own: the sample it came from,
    or the aliquot of that sample it was taken from (``parent``), how much was taken, what it is
    for and the storage location it was put in. Fixed once recorded; where it is now and how it
    ended follow from its append-only custody records."""

    sample = models.ForeignKey("quality.Sample", on_delete=models.PROTECT, related_name="aliquots")
    # The aliquot it was taken from; None for one taken from the sample itself. Either way it is
    # an aliquot of the same sample.
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="aliquots",
        verbose_name="taken from",
    )
    # The aliquot's place among the aliquots taken from the same sample or the same aliquot,
    # from 1; never reused, even when one is withdrawn as recorded in error. The identifier is
    # the identifier of what it was taken from and "-A<number>".
    number = models.PositiveIntegerField()
    identifier = models.CharField(max_length=ALIQUOT_IDENTIFIER_MAX, unique=True)
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    quantity_unit = models.CharField(max_length=8, choices=QUANTITY_UNITS)
    purpose = models.TextField(help_text="What the aliquot is for.")
    container = models.CharField(max_length=200, blank=True)
    location = models.ForeignKey(
        "stability.StorageLocation", on_delete=models.PROTECT, related_name="+"
    )
    taken_at = models.DateTimeField()
    taken_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "sample aliquot"
        verbose_name_plural = "sample aliquots"
        ordering = ["sample_id", "number"]
        constraints = [
            models.UniqueConstraint(
                fields=["sample", "number"],
                condition=Q(parent__isnull=True),
                name="sample_aliquot_number",
            ),
            models.UniqueConstraint(
                fields=["parent", "number"],
                condition=Q(parent__isnull=False),
                name="sample_aliquot_parent_number",
            ),
            models.CheckConstraint(condition=Q(number__gte=1), name="sample_aliquot_number_from_1"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="sample_aliquot_quantity"),
            models.CheckConstraint(condition=~Q(purpose=""), name="sample_aliquot_purpose"),
        ]

    @property
    def amount(self):
        return f"{plain(self.quantity)} {self.quantity_unit}"

    def __str__(self):
        return self.identifier


class AliquotCustody(models.Model):
    """One step in the custody of an aliquot, append-only: a move to another storage location,
    or how it ended (once): used up, disposed of, or withdrawn as recorded in error."""

    class Kind(models.TextChoices):
        MOVED = "moved", "Moved"
        USED_UP = "used_up", "Used up"
        DISPOSED = "disposed", "Disposed of"
        WITHDRAWN = "withdrawn", "Withdrawn as recorded in error"

    aliquot = models.ForeignKey(SampleAliquot, on_delete=models.PROTECT, related_name="custody")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    from_location = models.ForeignKey(
        "stability.StorageLocation",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    to_location = models.ForeignKey(
        "stability.StorageLocation",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    method = models.CharField(max_length=200, blank=True)
    reason = models.TextField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "aliquot custody record"
        verbose_name_plural = "aliquot custody records"
        ordering = ["recorded_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=(Q(kind="moved") & Q(to_location__isnull=False) & Q(method=""))
                | (Q(kind="disposed") & Q(to_location__isnull=True) & ~Q(method=""))
                | (
                    Q(kind__in=["used_up", "withdrawn"])
                    & Q(to_location__isnull=True)
                    & Q(method="")
                ),
                name="aliquot_custody_kind_fields",
            ),
            models.CheckConstraint(condition=~Q(reason=""), name="aliquot_custody_reason"),
            models.UniqueConstraint(
                fields=["aliquot"], condition=~Q(kind="moved"), name="aliquot_ended_once"
            ),
        ]

    @property
    def identifier(self):
        return f"{self.aliquot.identifier} {self.get_kind_display().lower()}"

    def __str__(self):
        return f"{self.get_kind_display()} {self.aliquot}"


class SamplePreparation(models.Model):
    """Work on a received lot sample or one of its aliquots, independent of quantity used.

    Each correction or withdrawal is a new record attributed to its recorder. The person
    who prepared the material stays the same throughout the chain.
    """

    sample = models.ForeignKey(
        "quality.Sample", on_delete=models.PROTECT, related_name="preparations"
    )
    aliquot = models.ForeignKey(
        SampleAliquot, on_delete=models.PROTECT, null=True, blank=True, related_name="preparations"
    )
    procedure = models.CharField(max_length=160)
    procedure_version = models.CharField(max_length=60)
    work = models.TextField(max_length=2000)
    prepared_at = models.DateTimeField()
    prepared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    reason = models.TextField(max_length=2000)
    corrects = models.OneToOneField(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="corrected_by"
    )
    withdrawn = models.BooleanField(default=False)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=~(Q(procedure="") | Q(procedure_version="") | Q(work="") | Q(reason="")),
                name="sample_preparation_details",
            ),
            models.CheckConstraint(
                condition=Q(corrects__isnull=False)
                | Q(withdrawn=False, prepared_by=models.F("recorded_by")),
                name="sample_preparation_origin",
            ),
        ]

    @property
    def identifier(self):
        return f"PREP-{self.pk}"

    def __str__(self):
        return self.identifier
