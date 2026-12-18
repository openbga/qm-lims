"""Laboratory operations evidence: equipment fitness, analyst qualification, reagents/standards.

Records are append-oriented. Controlled fields are frozen by PostgreSQL triggers (see migration
0002); only the lifecycle columns named there can change, and every change bumps `revision`.
Dates named `*_date`/`valid_*` are inclusive calendar days in the deployment time zone.
"""

from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, URLValidator
from django.db import models
from django.db.models import Case, F, Func, Q, When
from django.db.models.functions import Lower, Now
from django.utils import timezone

from core import device_formats

from .stock import STOCK_UNITS

http_url = URLValidator(schemes=["http", "https"])


def evidence_url():
    """External controlled-document link. Untrusted text: only http(s) is accepted."""
    return models.URLField(blank=True, max_length=500, validators=[http_url])


class Equipment(models.Model):
    class State(models.TextChoices):
        IN_SERVICE = "in_service", "In service"
        OUT_OF_SERVICE = "out_of_service", "Out of service"

    asset_id = models.CharField(max_length=60, unique=True)
    description = models.CharField(max_length=160)
    category = models.CharField(max_length=80, help_text="For example balance, HPLC, chamber.")
    location = models.CharField(max_length=120, blank=True)
    manufacturer = models.CharField(max_length=160, blank=True, default="", db_default="")
    model = models.CharField(max_length=120, blank=True, default="", db_default="")
    serial_number = models.CharField(max_length=120, blank=True, default="", db_default="")
    requires_qualification = models.BooleanField(
        default=True,
        help_text="Require approved installation/operational/performance qualification evidence.",
    )
    state = models.CharField(max_length=20, choices=State, default=State.IN_SERVICE)
    status_changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    status_changed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["asset_id"]
        verbose_name_plural = "equipment"

    def __str__(self):
        return self.asset_id

    @property
    def connection(self):
        """The current data connection, or None (from a prefetch of ``connections`` when made)."""
        return next((c for c in self.connections.all() if c.ended_at is None), None)


class ServiceReport(models.Model):
    """Immutable service evidence. A correction can retain the exact original file."""

    filename = models.CharField(max_length=200)
    content_type = models.CharField(max_length=100, blank=True)
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    content = models.BinaryField()
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    # The database's clock, not the application's: the database compares it with the start of
    # the transaction to accept a report only with the work it supports.
    uploaded_at = models.DateTimeField(db_default=Now(), editable=False)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(size__gt=0), name="service_report_not_empty")
        ]

    def __str__(self):
        return self.filename


class EquipmentWork(models.Model):
    """Maintenance or repair. Correction chains preserve the original work and evidence."""

    class Kind(models.TextChoices):
        MAINTENANCE = "maintenance", "Maintenance"
        REPAIR = "repair", "Repair"

    equipment = models.ForeignKey(Equipment, on_delete=models.PROTECT, related_name="work_entries")
    kind = models.CharField(max_length=12, choices=Kind)
    performed_at = models.DateTimeField()
    description = models.TextField(max_length=2000)
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True, blank=True
    )
    provider = models.CharField(max_length=160, blank=True)
    requires_check = models.BooleanField()
    report = models.ForeignKey(
        ServiceReport, on_delete=models.PROTECT, null=True, blank=True, related_name="work_entries"
    )
    corrects = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="correction"
    )
    correction_reason = models.TextField(max_length=2000, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-performed_at", "-pk"]
        indexes = [models.Index(fields=["equipment", "-performed_at", "-id"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=["maintenance", "repair"])
                & Q(performed_at__lte=F("recorded_at"))
                & ~Q(description__regex=r"^\s*$"),
                name="equipment_work_complete",
            ),
            models.CheckConstraint(
                condition=Q(performed_by__isnull=False, provider="")
                | (Q(performed_by__isnull=True) & ~Q(provider__regex=r"^\s*$")),
                name="equipment_work_one_performer",
            ),
            models.CheckConstraint(
                condition=Q(corrects__isnull=True, correction_reason="")
                | (Q(corrects__isnull=False) & ~Q(correction_reason__regex=r"^\s*$")),
                name="equipment_work_correction_reason",
            ),
        ]

    @property
    def label(self):
        return f"{self.get_kind_display()} {self.pk}"

    def __str__(self):
        return self.label


class DeviceConnection(models.Model):
    """How readings are taken from a balance or meter connected to the analyst's computer.

    The device's output format and serial settings, and the serial number the device reports when
    its format reports one. Recorded by quality; append-only. Setting a new connection ends the
    current one, and an ended connection stays in the record with the readings taken through it.
    Only ``ended_at``, ``ended_by`` and ``revision`` change, once (migration 0005).
    """

    equipment = models.ForeignKey(Equipment, on_delete=models.PROTECT, related_name="connections")
    device_format = models.CharField(
        "Output format", max_length=20, choices=device_formats.FORMAT_CHOICES
    )
    baud_rate = models.PositiveIntegerField(
        choices=[(rate, str(rate)) for rate in device_formats.BAUD_RATES]
    )
    data_bits = models.PositiveSmallIntegerField(choices=[(7, "7"), (8, "8")])
    parity = models.CharField(
        max_length=4, choices=[(p, p.title()) for p in device_formats.PARITIES]
    )
    stop_bits = models.PositiveSmallIntegerField(choices=[(1, "1"), (2, "2")])
    flow_control = models.CharField(
        max_length=8,
        choices=[("none", "None"), ("hardware", "Hardware (RTS/CTS)")],
        default="none",
    )
    serial_number = models.CharField(
        max_length=device_formats.MAX_SERIAL,
        blank=True,
        help_text="As the device reports it. Required for a format that reports one: a reading "
        "from a device with another serial number is refused.",
    )
    verification_ref = models.CharField(
        "Verification record",
        max_length=200,
        help_text="Where the check that readings arrive unchanged through this connection is "
        "recorded, with its revision.",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    ended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    ended_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-recorded_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["equipment"],
                condition=models.Q(ended_at__isnull=True),
                name="device_connection_one_current",
            ),
            models.CheckConstraint(
                condition=models.Q(ended_at__isnull=True, ended_by__isnull=True)
                | models.Q(ended_at__isnull=False, ended_by__isnull=False),
                name="device_connection_ended_by",
            ),
            models.CheckConstraint(
                condition=~models.Q(verification_ref__regex=r"^\s*$"),
                name="device_connection_verified",
            ),
        ]

    @property
    def format(self):
        return device_formats.get(self.device_format)

    @property
    def settings_text(self):
        """Serial settings in the usual short form, e.g. "9600 baud, 8N1, no flow control"."""
        flow = "hardware flow control" if self.flow_control == "hardware" else "no flow control"
        frame = f"{self.data_bits}{self.parity[0].upper()}{self.stop_bits}"
        return f"{self.baud_rate} baud, {frame}, {flow}"

    def clean(self):
        if not self.device_format:
            return
        identifies = self.format.identifies
        if identifies and not self.serial_number.strip():
            raise ValidationError(
                {
                    "serial_number": "Enter the serial number the device reports; this format "
                    "reports it with every reading."
                }
            )
        if not identifies and self.serial_number:
            raise ValidationError(
                {"serial_number": "This format does not report a serial number; leave it empty."}
            )
        if self.serial_number != self.serial_number.strip():
            raise ValidationError(
                {"serial_number": "Enter the serial number without spaces around it."}
            )

    def evidence(self):
        """What a reading keeps of the connection it was taken through."""
        return {
            "id": self.pk,
            "equipment": self.equipment_id,
            "asset_id": self.equipment.asset_id,
            "format": self.device_format,
            "settings": self.settings_text,
            "serial_number": self.serial_number,
            "verification_ref": self.verification_ref,
        }

    def browser(self):
        """What the analyst's browser needs to take a reading through this connection."""
        return {
            "equipment": self.equipment_id,
            "asset_id": self.equipment.asset_id,
            "description": self.equipment.description,
            "connection": self.pk,
            "format": self.device_format,
            "kind": self.format.kind,
            "open": {
                "baudRate": self.baud_rate,
                "dataBits": self.data_bits,
                "parity": self.parity,
                "stopBits": self.stop_bits,
                "flowControl": self.flow_control,
            },
            "steps": self.format.browser(),
        }

    def __str__(self):
        return f"{self.equipment.asset_id} · {self.format.label}"


class Calibration(models.Model):
    """One calibration/verification event. Failed events block use as soon as recorded;
    passing events count only after independent signed acceptance."""

    class Outcome(models.TextChoices):
        PASS = "pass", "Pass"
        FAIL = "fail", "Fail"

    class State(models.TextChoices):
        RECORDED = "recorded", "Awaiting acceptance"
        ACCEPTED = "accepted", "Accepted"

    equipment = models.ForeignKey(Equipment, on_delete=models.PROTECT, related_name="calibrations")
    performed_at = models.DateTimeField()
    due_date = models.DateField(help_text="Last day the calibration remains valid (inclusive).")
    outcome = models.CharField(max_length=8, choices=Outcome)
    standard_ref = models.CharField(
        max_length=200, help_text="Reference standard or certificate providing traceability."
    )
    certificate_ref = models.CharField(max_length=200, blank=True)
    certificate_url = evidence_url()
    tolerance_note = models.TextField(blank=True, help_text="As-found/as-left values and limits.")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=12, choices=State, default=State.RECORDED)
    accepted_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-performed_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(state="recorded", accepted_at__isnull=True)
                | models.Q(state="accepted", accepted_at__isnull=False),
                name="calibration_acceptance_time",
            )
        ]

    def clean(self):
        if self.performed_at and self.due_date:
            # Dates are calendar days in the deployment (laboratory) time zone, not UTC.
            performed_on = (
                timezone.localdate(self.performed_at)
                if timezone.is_aware(self.performed_at)
                else self.performed_at.date()
            )
            if self.due_date < performed_on:
                raise ValidationError("The due date cannot precede the calibration date.")

    def __str__(self):
        return f"{self.equipment} calibration {self.performed_at:%Y-%m-%d}"


class TrainingRecord(models.Model):
    """A person's training in a method, procedure or activity, as evidence for their
    qualifications. Someone else records it; the trainee acknowledges it with a signature. The
    record is immutable apart from that acknowledgement (database guard, migration 0006)."""

    class Kind(models.TextChoices):
        READ = "read", "Read and understood"
        INSTRUCTION = "instruction", "Instruction or demonstration"
        SUPERVISED = "supervised", "Supervised practice"
        ASSESSMENT = "assessment", "Assessment of competence"

    class Outcome(models.TextChoices):
        COMPLETED = "completed", "Completed"
        COMPETENT = "competent", "Competent"
        NOT_YET_COMPETENT = "not_yet_competent", "Not yet competent"

    class State(models.TextChoices):
        RECORDED = "recorded", "Awaiting acknowledgement"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"

    trainee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    activity = models.CharField(
        max_length=120, help_text="Method or activity code, as qualifications name it."
    )
    document_ref = models.CharField(
        "Procedure or course",
        max_length=200,
        help_text="The controlled procedure, method or course trained on, with its revision.",
    )
    kind = models.CharField(max_length=16, choices=Kind)
    outcome = models.CharField(max_length=20, choices=Outcome)
    trainer = models.CharField(
        "Trainer or assessor",
        max_length=160,
        help_text="Who gave the training or assessed it, or the provider of an outside course.",
    )
    completed_on = models.DateField(help_text="The day the training or assessment was completed.")
    evidence_ref = models.CharField(
        "Evidence reference",
        max_length=200,
        blank=True,
        help_text="Where the signed training record, test or certificate is kept.",
    )
    evidence_url = evidence_url()
    note = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=14, choices=State, default=State.RECORDED)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-completed_on", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(kind="assessment", outcome__in=["competent", "not_yet_competent"])
                    | (~models.Q(kind="assessment") & models.Q(outcome="completed"))
                ),
                name="training_outcome_of_kind",
            ),
            models.CheckConstraint(
                condition=models.Q(state="recorded", acknowledged_at__isnull=True)
                | models.Q(state="acknowledged", acknowledged_at__isnull=False),
                name="training_acknowledged_when_signed",
            ),
        ]

    @property
    def identifier(self):
        return f"TRN-{self.pk}"

    @property
    def supports_qualification(self):
        """Acknowledged, and not an assessment that found the trainee not yet competent."""
        return (
            self.state == self.State.ACKNOWLEDGED and self.outcome != self.Outcome.NOT_YET_COMPETENT
        )

    def __str__(self):
        return f"{self.identifier} · {self.activity}"


class Qualification(models.Model):
    """Approved evidence that an analyst is qualified for an activity/method, or that an
    instrument is qualified for its intended use. Exactly one subject.

    A person's qualification is for performing the work, for reviewing its results, or for
    authorizing a decision that a rule set reserves for qualified people: the release of a lot or
    the certificates issued for it (``work``); an instrument's is always for performing. It may
    cite the person's acknowledged training records (``training``, their ids), frozen with the
    record and bound by its approval."""

    class State(models.TextChoices):
        RECORDED = "recorded", "Awaiting approval"
        APPROVED = "approved", "Approved"
        REVOKED = "revoked", "Revoked"

    class Work(models.TextChoices):
        PERFORM = "perform", "Performing the work"
        REVIEW = "review", "Reviewing results"
        RELEASE = "release", "Release decisions"
        CERTIFY = "certify", "Issuing certificates"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    equipment = models.ForeignKey(
        Equipment, null=True, blank=True, on_delete=models.PROTECT, related_name="qualifications"
    )
    activity = models.CharField(
        max_length=120,
        help_text="Method, activity or qualification stage (e.g. IQ/OQ/PQ), or the activity a "
        "rule set names for the decisions it reserves.",
    )
    work = models.CharField("Qualified for", max_length=8, choices=Work, default=Work.PERFORM)
    scope_note = models.TextField(blank=True)
    evidence_ref = models.CharField(
        max_length=200, help_text="Controlled training or qualification record and revision."
    )
    evidence_url = evidence_url()
    training = models.JSONField(
        default=list,
        blank=True,
        help_text="Ids of the person's acknowledged training records this evidence relies on.",
    )
    valid_from = models.DateField()
    valid_until = models.DateField(help_text="Last day of validity (inclusive).")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=12, choices=State, default=State.RECORDED)
    approved_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-recorded_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(user__isnull=False, equipment__isnull=True)
                | models.Q(user__isnull=True, equipment__isnull=False),
                name="qualification_one_subject",
            ),
            models.CheckConstraint(
                condition=models.Q(user__isnull=False) | models.Q(work="perform", training=[]),
                name="qualification_equipment_performs",
            ),
            models.CheckConstraint(
                condition=models.Q(valid_until__gte=models.F("valid_from")),
                name="qualification_interval_ordered",
            ),
        ]

    @property
    def subject(self):
        return self.user or self.equipment

    def __str__(self):
        return f"{self.subject} · {self.activity}"


# Longest in-use period after opening a laboratory may set: ten years, a typing guard only.
IN_USE_DAYS_MAX = 3650


def last_day_of_use():
    """The lot's last day of use, computed by the database: the expiry date, or the last day of
    the in-use period when that comes first. The opening day counts as the first day of the
    period, so a lot opened on 1 March with 30 days is last used on 30 March.

    An approved requalification (``requalified_until``, approved at ``requalified_at``) is the
    new last day of use. It takes the place of the expiry date; for a lot whose opening was
    recorded by then it also takes the place of the in-use period's end, and a lot opened after
    it still ends its in-use period first. ``eligibility.last_day_at`` mirrors this for a past
    moment."""
    period_end = Func(
        F("opened_on"),
        F("in_use_days"),
        template="(%(expressions)s - 1)",
        arg_joiner=" + ",
        output_field=models.DateField(),
    )
    opened = Q(opened_on__isnull=False, in_use_days__isnull=False)
    requalified = Q(requalified_until__isnull=False)
    return Case(
        When(
            requalified & opened & Q(opened_at__lte=F("requalified_at")),
            then=F("requalified_until"),
        ),
        When(
            requalified & opened,
            then=Func(F("requalified_until"), period_end, function="LEAST"),
        ),
        When(requalified, then=F("requalified_until")),
        When(opened, then=Func(F("expiry_date"), period_end, function="LEAST")),
        default=F("expiry_date"),
        output_field=models.DateField(),
    )


def last_day_with(lot, requalified, opened):
    """The lot's last day of use and what sets it (``expiry``, ``in_use`` or ``requalified``),
    as ``last_day_of_use`` computes it, for the requalification ``requalified`` (its new last
    day and the moment it was approved, or None) and whether the lot's opening counts
    (``opened``)."""
    period_end = None
    if opened and lot.in_use_days and lot.opened_on is not None:
        period_end = lot.opened_on + timedelta(days=lot.in_use_days - 1)
    if requalified is not None:
        until, approved_at = requalified
        if period_end is not None and lot.opened_at <= approved_at:
            return until, "requalified"
        if period_end is not None and period_end < until:
            return period_end, "in_use"
        return until, "requalified"
    if period_end is not None and period_end < lot.expiry_date:
        return period_end, "in_use"
    return lot.expiry_date, "expiry"


class ReagentKind(models.TextChoices):
    REAGENT = "reagent", "Reagent"
    STANDARD = "reference_standard", "Reference standard"
    PREPARED = "prepared_solution", "Prepared solution"


class StockItemKind(models.TextChoices):
    """The kinds of stock item: a reagent lot's kinds, and consumables (vials, filters, pipette
    tips, swabs ...), whose lots are ``ConsumableLot`` rows rather than reagent lots."""

    REAGENT = ReagentKind.REAGENT.value, ReagentKind.REAGENT.label
    STANDARD = ReagentKind.STANDARD.value, ReagentKind.STANDARD.label
    PREPARED = ReagentKind.PREPARED.value, ReagentKind.PREPARED.label
    CONSUMABLE = "consumable", "Consumable"


class StockItem(models.Model):
    """A reagent, reference standard, prepared solution or consumable the laboratory keeps in
    stock, whatever the lot: its lots (``lots``, or ``consumable_lots`` for a consumable) name
    it, and what is left of them is added up in its unit (``stock_items.item_stock``). Planning
    reminds the laboratory to reorder, or prepare again, once that is at or below the reorder
    level. Never deleted (trigger of migration 0015); its kind never changes, and its unit only
    while no lot names it (migration 0016)."""

    code = models.CharField(
        max_length=60, help_text="The laboratory's code for it, for example RG-ACN-HPLC."
    )
    name = models.CharField(max_length=160, help_text="For example acetonitrile, HPLC grade.")
    kind = models.CharField(max_length=24, choices=StockItemKind)
    unit = models.CharField(
        "unit the stock is added up in",
        max_length=8,
        choices=STOCK_UNITS,
        help_text="Its lots are counted in this unit or another of the same kind (mass, volume "
        "or units), which is converted exactly.",
    )
    reorder_level = models.DecimalField(
        max_digits=22,
        decimal_places=9,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        help_text="Planning reminds the laboratory once this much or less is in stock across "
        "the item's lots, in the item's unit.",
    )
    catalogue_number = models.CharField(
        max_length=120, blank=True, help_text="The supplier's catalogue or article number."
    )
    note = models.TextField(blank=True, help_text="For example the usual supplier or pack size.")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["code", "pk"]
        constraints = [
            models.UniqueConstraint(Lower("code"), name="stock_item_code_unique"),
            models.CheckConstraint(
                condition=Q(reorder_level__isnull=True) | Q(reorder_level__gt=0),
                name="stock_item_reorder_level_positive",
            ),
        ]

    def __str__(self):
        return f"{self.code} · {self.name}"

    @property
    def identifier(self):
        return self.code


class ReagentLot(models.Model):
    """Reagent, reference standard or prepared solution with provenance and independent release.

    A purchased lot (a reagent or a reference standard) names its supplier from the register and
    may have an in-use period: its opening is then recorded before it is used, and its last day
    of use (``last_use_on``) becomes the earlier of the expiry date and the end of that period.
    A lot recorded as used up takes no further use. Its status follows from the state and these
    dates (``eligibility.reagent_status``): expired is never set by hand.

    A prepared solution lists the lots it was made from (``components``) and is used for its
    period from preparation, never beyond the earliest last day of use of its components; its
    expiry date is that last day, or an earlier one the analyst set. A volumetric solution is
    used only once a standardization with its factor is recorded (``standardizations``).

    A purchased lot can be requalified (``requalifications``): a quality person signs a new
    last day of use on evidence another person recorded, and the lot keeps its own dates.

    A culture medium (a reagent bought ready to use, or a solution prepared in the laboratory)
    is released only once a growth-promotion check of it passed (``growth_checks``)."""

    Kind = ReagentKind

    class State(models.TextChoices):
        RECEIVED = "received", "Awaiting release"
        RELEASED = "released", "Released for use"
        REJECTED = "rejected", "Rejected"

    identifier = models.CharField(max_length=60, unique=True)
    kind = models.CharField(max_length=24, choices=Kind)
    name = models.CharField(max_length=160)
    supplier = models.CharField(
        max_length=160,
        blank=True,
        help_text="Supplier's name: from the register for a lot recorded with one, typed by "
        "hand for an earlier lot.",
    )
    registered_supplier = models.ForeignKey(
        "suppliers.Supplier",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reagent_lots",
        verbose_name="supplier",
        help_text="The supplier of a purchased lot, from the supplier register.",
    )
    # The stock item the lot is a lot of: what is left of it is added up with the item's other
    # lots. Changed only on a lot neither rejected nor used up (trigger of migration 0015).
    item = models.ForeignKey(
        StockItem,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="lots",
        verbose_name="stock item",
    )
    lot_number = models.CharField(max_length=80)
    received_on = models.DateField(help_text="Receipt or preparation date.")
    expiry_date = models.DateField(help_text="Expiry date from the label or the preparation.")
    storage_condition = models.CharField(
        max_length=200,
        blank=True,
        # A database default, so the previous release can still insert lots while a deployment
        # migrates (it leaves the column out).
        db_default="",
        help_text="For example 2–8 °C, protected from light. Empty only on lots recorded before "
        "it was asked for.",
    )
    in_use_days = models.PositiveSmallIntegerField(
        "in-use period (days)",
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(IN_USE_DAYS_MAX)],
        help_text="Days the lot may be used once opened, the opening day being the first.",
    )
    opened_on = models.DateField(null=True, blank=True, help_text="Day the lot was opened.")
    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    opened_at = models.DateTimeField(null=True, blank=True)
    # The approved requalification in force: its new last day of use and the moment it was
    # signed. Set only with an approval (``services.approve_requalification``).
    requalified_until = models.DateField("requalified last day of use", null=True, blank=True)
    requalified_at = models.DateTimeField("requalification approved", null=True, blank=True)
    last_use_on = models.GeneratedField(
        expression=last_day_of_use(),
        output_field=models.DateField(),
        db_persist=True,
        verbose_name="last day of use",
    )
    used_up_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    used_up_at = models.DateTimeField(null=True, blank=True)
    # A lot's stock is the balance of its latest stock entry (``stock_entries``), in their unit.
    stock_reminder = models.DecimalField(
        "stock reminder level",
        max_digits=22,
        decimal_places=9,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        help_text="Planning reminds the laboratory once this much or less is left in stock, in "
        "the unit the lot's stock is counted in.",
    )
    assigned_purity = models.DecimalField(
        max_digits=12, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(0)]
    )
    purity_unit = models.CharField(max_length=20, blank=True, help_text="For example % w/w.")
    # The lots a prepared solution was made from are its components (``PreparationComponent``).
    # The single source-lot column of earlier releases stays in the table for the previous
    # release while a deployment migrates (migration 0009), outside the model.
    period_days = models.PositiveSmallIntegerField(
        "period from preparation (days)",
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(IN_USE_DAYS_MAX)],
        help_text="Days a prepared solution may be used, the preparation day being the first. "
        "Empty on solutions recorded before it was asked for.",
    )
    volumetric = models.BooleanField(
        "volumetric solution",
        default=False,
        db_default=False,
        help_text="A solution of known concentration used for titration: it is used only once "
        "its standardization, with its factor, is recorded.",
    )
    culture_medium = models.BooleanField(
        default=False,
        db_default=False,
        help_text="A microbiological culture medium: it is released only once a "
        "growth-promotion check of it passed.",
    )
    preparation_note = models.TextField(blank=True, help_text="Diluent, amounts and calculation.")
    certificate_ref = models.CharField(max_length=200, blank=True)
    certificate_url = evidence_url()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=12, choices=State, default=State.RECEIVED)
    released_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-recorded_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(expiry_date__gte=models.F("received_on")),
                name="reagent_expiry_after_receipt",
            ),
            models.CheckConstraint(
                condition=models.Q(assigned_purity__isnull=True, purity_unit="")
                | models.Q(assigned_purity__isnull=False) & ~models.Q(purity_unit=""),
                name="reagent_purity_has_unit",
            ),
            # A prepared solution has no supplier from the register and no in-use period, and is
            # never opened: its preparation date and expiry date are its dates.
            models.CheckConstraint(
                condition=~Q(kind="prepared_solution")
                | Q(
                    registered_supplier__isnull=True,
                    in_use_days__isnull=True,
                    opened_on__isnull=True,
                ),
                name="reagent_prepared_not_purchased",
            ),
            models.CheckConstraint(
                condition=Q(in_use_days__isnull=True)
                | Q(in_use_days__gte=1, in_use_days__lte=IN_USE_DAYS_MAX),
                name="reagent_in_use_days_range",
            ),
            # Only a prepared solution has a period from preparation or is volumetric.
            models.CheckConstraint(
                condition=Q(kind="prepared_solution")
                | Q(period_days__isnull=True, volumetric=False),
                name="reagent_preparation_fields",
            ),
            models.CheckConstraint(
                condition=Q(period_days__isnull=True)
                | Q(period_days__gte=1, period_days__lte=IN_USE_DAYS_MAX),
                name="reagent_period_days_range",
            ),
            models.CheckConstraint(
                condition=Q(opened_on__isnull=True, opened_by__isnull=True, opened_at__isnull=True)
                | Q(
                    opened_on__isnull=False,
                    opened_by__isnull=False,
                    opened_at__isnull=False,
                    opened_on__gte=F("received_on"),
                ),
                name="reagent_opening_complete",
            ),
            models.CheckConstraint(
                condition=Q(used_up_at__isnull=True, used_up_by__isnull=True)
                | Q(used_up_at__isnull=False, used_up_by__isnull=False, released_at__isnull=False),
                name="reagent_used_up_complete",
            ),
            # A requalification is set whole, and only on a reagent or reference standard.
            models.CheckConstraint(
                condition=Q(requalified_until__isnull=True, requalified_at__isnull=True)
                | Q(requalified_until__isnull=False, requalified_at__isnull=False)
                & ~Q(kind="prepared_solution"),
                name="reagent_requalification_complete",
            ),
            models.CheckConstraint(
                condition=Q(stock_reminder__isnull=True) | Q(stock_reminder__gt=0),
                name="reagent_stock_reminder_positive",
            ),
            # A culture medium is a reagent or a prepared solution, never a reference standard
            # or a volumetric solution.
            models.CheckConstraint(
                condition=Q(culture_medium=False)
                | ~Q(kind="reference_standard") & Q(volumetric=False),
                name="reagent_culture_medium_kind",
            ),
        ]

    def __str__(self):
        return f"{self.identifier} {self.name}"

    @property
    def purchased(self):
        return self.kind != self.Kind.PREPARED

    @property
    def last_use_set_by(self):
        """What sets the lot's last day of use now: ``expiry``, ``in_use`` (the end of its
        in-use period) or ``requalified``."""
        requalified = (self.requalified_until, self.requalified_at) if self.requalified_at else None
        return last_day_with(self, requalified, opened=True)[1]

    @property
    def in_use_ends_first(self):
        """Whether the in-use period sets the last day of use."""
        return self.last_use_set_by == "in_use"

    @property
    def own_period_ends_on(self):
        """The last day of a prepared solution's period from preparation, the preparation day
        being the first; None without a period."""
        if self.period_days is None:
            return None
        return self.received_on + timedelta(days=self.period_days - 1)

    @property
    def supplier_name(self):
        return self.registered_supplier.name if self.registered_supplier_id else self.supplier


# At most this many lots in one preparation: a typing guard only.
COMPONENTS_MAX = 10


class PreparationComponent(models.Model):
    """One lot a prepared solution was made from, with the quantity taken, that lot's last day
    of use on the day of preparation (which bounds the solution's) and, for a volumetric lot,
    the factor in force then. Rows are append-only (trigger of migration 0009). Rows carried
    over from the single source lot of earlier releases have no quantity and no last day."""

    solution = models.ForeignKey(ReagentLot, on_delete=models.PROTECT, related_name="components")
    source = models.ForeignKey(
        ReagentLot,
        on_delete=models.PROTECT,
        related_name="in_preparations",
        verbose_name="lot used",
    )
    position = models.PositiveSmallIntegerField()
    quantity = models.DecimalField(
        max_digits=16, decimal_places=6, null=True, blank=True, help_text="Quantity taken."
    )
    unit = models.CharField(max_length=20, blank=True, help_text="For example g, mL or µL.")
    source_last_use_on = models.DateField("last day of use at preparation", null=True, blank=True)
    # For a volumetric lot used: the standardization in force at preparation.
    source_factor = models.DecimalField(
        "factor at preparation", max_digits=12, decimal_places=6, null=True, blank=True
    )
    source_standardized_on = models.DateField("standardized on", null=True, blank=True)

    class Meta:
        ordering = ["solution_id", "position", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["solution", "source"], name="preparation_component_once"
            ),
            models.UniqueConstraint(
                fields=["solution", "position"], name="preparation_component_position"
            ),
            models.CheckConstraint(
                condition=~Q(solution=F("source")), name="preparation_component_not_itself"
            ),
            models.CheckConstraint(
                condition=Q(quantity__isnull=True, unit="") | Q(quantity__gt=0) & ~Q(unit=""),
                name="preparation_component_quantity",
            ),
        ]

    def __str__(self):
        return f"{self.source_id} in {self.solution_id}"


class StockEntry(models.Model):
    """One change to the quantity in stock of a lot, in the unit its stock is counted in
    (``laboratory.stock``). Append-only (trigger of migration 0014): the first entry of a lot is
    the quantity received, prepared or first counted; each later one follows the previous one,
    in the same unit, and its balance is the previous balance plus its change, never below
    zero. A quantity given in another unit is kept as given (``entered_quantity`` and
    ``entered_unit``) beside its conversion."""

    class Kind(models.TextChoices):
        RECEIVED = "received", "Received"
        PREPARED = "prepared", "Prepared"
        COUNTED = "counted", "Stock count"
        USED = "used", "Used"
        TAKEN = "taken", "Taken for a preparation"
        WRITTEN_OFF = "written_off", "Written off"

    lot = models.ForeignKey(ReagentLot, on_delete=models.PROTECT, related_name="stock_entries")
    position = models.PositiveIntegerField()
    kind = models.CharField(max_length=12, choices=Kind)
    change = models.DecimalField(max_digits=22, decimal_places=9)
    balance = models.DecimalField(max_digits=22, decimal_places=9)
    unit = models.CharField(max_length=8, choices=STOCK_UNITS)
    entered_quantity = models.DecimalField(
        "quantity as given", max_digits=16, decimal_places=6, null=True, blank=True
    )
    entered_unit = models.CharField("unit as given", max_length=20, blank=True)
    # For a quantity taken for a preparation: the preparation's line naming this lot.
    component = models.OneToOneField(
        PreparationComponent,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="stock_entry",
    )
    note = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "stock entries"
        ordering = ["lot_id", "position"]
        constraints = [
            models.UniqueConstraint(fields=["lot", "position"], name="stock_entry_position"),
            models.CheckConstraint(condition=Q(position__gte=1), name="stock_entry_position_set"),
            models.CheckConstraint(
                condition=Q(balance__gte=0), name="stock_entry_balance_not_negative"
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind__in=["received", "prepared"], position=1, change__gt=0)
                    & Q(balance=F("change"), component__isnull=True)
                )
                | (
                    Q(kind="counted", component__isnull=True)
                    & (Q(position__gt=1) | Q(change__gt=0, balance=F("change")))
                )
                | Q(kind="used", change__lt=0, component__isnull=True)
                | Q(kind="taken", change__lt=0, component__isnull=False)
                | Q(kind="written_off", change__lt=0, balance=0, component__isnull=True),
                name="stock_entry_kind",
            ),
            models.CheckConstraint(
                condition=Q(kind__in=["received", "prepared", "taken"]) | ~Q(note=""),
                name="stock_entry_note",
            ),
            models.CheckConstraint(
                condition=Q(entered_quantity__isnull=True, entered_unit="")
                | Q(entered_quantity__gte=0) & ~Q(entered_unit=""),
                name="stock_entry_entered",
            ),
        ]

    @property
    def identifier(self):
        return f"{self.lot.identifier} stock {self.position}"

    def __str__(self):
        return f"{self.get_kind_display()} {self.lot_id} #{self.position}"


class ConsumableLot(models.Model):
    """A lot of a consumable received into stock (``laboratory.consumables``): a delivery, or one
    supplier lot of it, of a stock item of the consumable kind. Its identifier is the item's code
    and a number never reused among the item's lots. It needs no release; it is used, counted
    and written off from stock until nothing is left, when it is recorded as used up, and it is
    not used after its expiry date, when it has one. Never deleted; only its used-up columns
    change, once, each change advancing its revision (trigger of migration 0016)."""

    item = models.ForeignKey(
        StockItem, on_delete=models.PROTECT, related_name="consumable_lots", verbose_name="item"
    )
    number = models.PositiveIntegerField()
    identifier = models.CharField(max_length=80, unique=True)
    lot_number = models.CharField(
        "supplier lot", max_length=80, blank=True, help_text="The lot number on the packaging."
    )
    supplier = models.CharField(max_length=200, blank=True)
    received_on = models.DateField()
    expiry_date = models.DateField(
        null=True, blank=True, help_text="From the packaging, when it has one."
    )
    location = models.CharField(
        "where it is kept",
        max_length=160,
        blank=True,
        help_text="For example the store room, a cupboard or a shelf.",
    )
    note = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    used_up_at = models.DateTimeField(null=True, blank=True)
    used_up_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["identifier", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["item", "number"], name="consumable_lot_number"),
            models.CheckConstraint(condition=Q(number__gte=1), name="consumable_lot_number_set"),
            models.CheckConstraint(
                condition=Q(expiry_date__isnull=True) | Q(expiry_date__gte=F("received_on")),
                name="consumable_lot_expiry_after_receipt",
            ),
            models.CheckConstraint(
                condition=Q(used_up_at__isnull=True, used_up_by__isnull=True)
                | Q(used_up_at__isnull=False, used_up_by__isnull=False),
                name="consumable_lot_used_up_by",
            ),
        ]

    def __str__(self):
        return f"{self.identifier} · {self.item.name}"

    def expired(self, today):
        """Whether its expiry date has passed on ``today``."""
        return self.expiry_date is not None and self.expiry_date < today


class ConsumableStockEntry(models.Model):
    """One change to what is left of a consumable lot, in the unit it was received in. Append-only
    (trigger of migration 0016): the first entry is the quantity received; each later one
    follows the previous one, in the same unit, and its balance is the previous balance plus its
    change, never below zero. A quantity given in another unit is kept as given beside its
    conversion. Nothing is added to a lot used up."""

    class Kind(models.TextChoices):
        RECEIVED = "received", "Received"
        COUNTED = "counted", "Stock count"
        USED = "used", "Used"
        WRITTEN_OFF = "written_off", "Written off"

    lot = models.ForeignKey(ConsumableLot, on_delete=models.PROTECT, related_name="stock_entries")
    position = models.PositiveIntegerField()
    kind = models.CharField(max_length=12, choices=Kind)
    change = models.DecimalField(max_digits=22, decimal_places=9)
    balance = models.DecimalField(max_digits=22, decimal_places=9)
    unit = models.CharField(max_length=8, choices=STOCK_UNITS)
    entered_quantity = models.DecimalField(
        "quantity as given", max_digits=16, decimal_places=6, null=True, blank=True
    )
    entered_unit = models.CharField("unit as given", max_length=20, blank=True)
    note = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "consumable stock entries"
        ordering = ["lot_id", "position"]
        constraints = [
            models.UniqueConstraint(
                fields=["lot", "position"], name="consumable_stock_entry_position"
            ),
            models.CheckConstraint(
                condition=Q(position__gte=1), name="consumable_stock_entry_position_set"
            ),
            models.CheckConstraint(
                condition=Q(balance__gte=0), name="consumable_stock_entry_balance_not_negative"
            ),
            models.CheckConstraint(
                condition=Q(kind="received", position=1, change__gt=0, balance=F("change"))
                | Q(kind="counted", position__gt=1)
                | Q(kind="used", position__gt=1, change__lt=0)
                | Q(kind="written_off", position__gt=1, change__lt=0, balance=0),
                name="consumable_stock_entry_kind",
            ),
            models.CheckConstraint(
                condition=Q(kind="received") | ~Q(note=""), name="consumable_stock_entry_note"
            ),
            models.CheckConstraint(
                condition=Q(entered_quantity__isnull=True, entered_unit="")
                | Q(entered_quantity__gte=0) & ~Q(entered_unit=""),
                name="consumable_stock_entry_entered",
            ),
        ]

    @property
    def identifier(self):
        return f"{self.lot.identifier} stock {self.position}"

    def __str__(self):
        return f"{self.get_kind_display()} {self.lot_id} #{self.position}"


class Standardization(models.Model):
    """A standardization of a volumetric solution: the day it was done, the factor found and
    how. The latest one recorded by the time of a use gives the factor kept with that use.
    Rows are append-only (trigger of migration 0009)."""

    lot = models.ForeignKey(ReagentLot, on_delete=models.PROTECT, related_name="standardizations")
    standardized_on = models.DateField("standardized on")
    factor = models.DecimalField(
        max_digits=12,
        decimal_places=6,
        help_text="Actual concentration divided by the nominal one, for example 1.0023.",
    )
    note = models.TextField(
        help_text="Primary standard and its lot, amounts, titrant volumes and calculation, or "
        "the worksheet that holds them."
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-standardized_on", "-recorded_at", "-pk"]
        constraints = [
            models.CheckConstraint(condition=Q(factor__gt=0), name="standardization_factor"),
        ]

    def __str__(self):
        return f"{self.lot_id} {self.standardized_on} {self.factor}"


class Requalification(models.Model):
    """The requalification of a reagent or reference standard lot, where the laboratory's
    procedure allows one: the evidence that the lot is still fit for use and the later last day
    of use it supports. An analyst or quality person records it; a quality person who did not
    record it approves it with a signature (meaning ``requalified``), and from that moment the
    lot's last day of use is the new day (``ReagentLot.requalified_until``). It is a separate
    record, not an override: the lot keeps its own dates, a check made for a moment before the
    approval uses the dates in force then, and solutions already prepared from the lot keep
    their own last day. One requalification of a lot awaits approval at a time; one recorded in
    error is withdrawn with a reason. What it records never changes (trigger of migration
    0010)."""

    class State(models.TextChoices):
        PROPOSED = "proposed", "Awaiting approval"
        APPROVED = "approved", "Approved"
        WITHDRAWN = "withdrawn", "Withdrawn"

    lot = models.ForeignKey(ReagentLot, on_delete=models.PROTECT, related_name="requalifications")
    tested_on = models.DateField(
        "tested on", help_text="The day the lot was tested or examined for its requalification."
    )
    procedure = models.CharField(
        max_length=200,
        help_text="The laboratory's procedure that allows the lot to be requalified, with its "
        "version.",
    )
    evidence = models.TextField(
        help_text="What was tested or examined and the results against the procedure's "
        "acceptance criteria, or the record that holds them."
    )
    new_last_use_on = models.DateField("new last day of use")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=12, choices=State, default=State.PROPOSED)
    # Kept with the approval: the lot's last day of use until then.
    previous_last_use_on = models.DateField("last day of use before", null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    withdrawn_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    withdrawal_reason = models.TextField(blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-recorded_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["lot"], condition=Q(state="proposed"), name="requalification_one_proposed"
            ),
            models.CheckConstraint(
                condition=~Q(procedure__regex=r"^\s*$") & ~Q(evidence__regex=r"^\s*$"),
                name="requalification_stated",
            ),
            models.CheckConstraint(
                condition=Q(new_last_use_on__gte=F("tested_on")),
                name="requalification_after_testing",
            ),
            # Whoever recorded the evidence never approves it.
            models.CheckConstraint(
                condition=Q(approved_by__isnull=True) | ~Q(approved_by=F("recorded_by")),
                name="requalification_independent",
            ),
            # Each state carries exactly the marks of the step that reached it.
            models.CheckConstraint(
                condition=Q(
                    state="proposed",
                    previous_last_use_on__isnull=True,
                    approved_by__isnull=True,
                    approved_at__isnull=True,
                    withdrawn_by__isnull=True,
                    withdrawn_at__isnull=True,
                    withdrawal_reason="",
                )
                | Q(
                    state="approved",
                    previous_last_use_on__isnull=False,
                    approved_by__isnull=False,
                    approved_at__isnull=False,
                    withdrawn_by__isnull=True,
                    withdrawn_at__isnull=True,
                    withdrawal_reason="",
                )
                | Q(
                    state="withdrawn",
                    previous_last_use_on__isnull=True,
                    approved_by__isnull=True,
                    approved_at__isnull=True,
                    withdrawn_by__isnull=False,
                    withdrawn_at__isnull=False,
                )
                & ~Q(withdrawal_reason__regex=r"^\s*$"),
                name="requalification_state_marks",
            ),
        ]

    def __str__(self):
        return f"Requalification of {self.lot_id} to {self.new_last_use_on}"

    @property
    def label(self):
        """How pages name it: "Requalification of RG-1 to 2027-06-30"."""
        return f"of {self.lot.identifier} to {self.new_last_use_on.isoformat()}"


class GrowthPromotionCheck(models.Model):
    """A growth-promotion check of a culture medium lot: the procedure, the day the media were
    read, the approved lot compared with and the reference medium, if any, and one result per
    test organism and property (``results``, evaluated by ``growth.evaluate``). The check passed
    when every result did. What it records never changes (triggers of migrations 0012 and 0017).

    A check for release (``purpose`` release) is recorded while the lot awaits release; a check
    of the medium in use (``in_use``), after storage or handling, while the lot is released and
    not used up, and a failed one in force stops the lot's use. A quality person who did not
    record a check may set it aside, with a signature and the reason, while the lot is in the
    state it was recorded in, when the test itself was not valid."""

    class State(models.TextChoices):
        RECORDED = "recorded", "Recorded"
        SET_ASIDE = "set_aside", "Set aside"

    class Purpose(models.TextChoices):
        RELEASE = "release", "For release"
        IN_USE = "in_use", "Medium in use"

    lot = models.ForeignKey(ReagentLot, on_delete=models.PROTECT, related_name="growth_checks")
    purpose = models.CharField(
        max_length=12,
        choices=Purpose,
        default=Purpose.RELEASE,
        db_default=Purpose.RELEASE,
        help_text="For the lot's release, or a check of the medium in use after storage or "
        "handling.",
    )
    read_on = models.DateField("read on", help_text="The day the inoculated media were read.")
    procedure = models.CharField(
        max_length=200, help_text="The laboratory's procedure for the check, with its version."
    )
    compared_with = models.ForeignKey(
        ReagentLot,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="approved lot compared with",
    )
    reference_medium = models.ForeignKey(
        ReagentLot,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="The culture medium inoculated alongside that a productivity ratio or a "
        "selectivity factor is calculated against.",
    )
    results = models.JSONField(help_text="One result per organism and property, as evaluated.")
    passed = models.BooleanField()
    note = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=12, choices=State, default=State.RECORDED)
    set_aside_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    set_aside_at = models.DateTimeField(null=True, blank=True)
    set_aside_reason = models.TextField(blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-recorded_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(procedure__regex=r"^\s*$"), name="growth_check_procedure_stated"
            ),
            models.CheckConstraint(
                condition=Q(compared_with__isnull=True) | ~Q(compared_with=F("lot")),
                name="growth_check_compared_with_another_lot",
            ),
            models.CheckConstraint(
                condition=Q(reference_medium__isnull=True) | ~Q(reference_medium=F("lot")),
                name="growth_check_reference_another_lot",
            ),
            # Whoever recorded the check never sets it aside.
            models.CheckConstraint(
                condition=Q(set_aside_by__isnull=True) | ~Q(set_aside_by=F("recorded_by")),
                name="growth_check_independent",
            ),
            models.CheckConstraint(
                condition=Q(
                    state="recorded",
                    set_aside_by__isnull=True,
                    set_aside_at__isnull=True,
                    set_aside_reason="",
                )
                | Q(state="set_aside", set_aside_by__isnull=False, set_aside_at__isnull=False)
                & ~Q(set_aside_reason__regex=r"^\s*$"),
                name="growth_check_state_marks",
            ),
        ]

    def __str__(self):
        return f"Growth-promotion check of {self.lot_id} read {self.read_on}"

    @property
    def in_force(self):
        """Not set aside: it counts for the lot's release, or its use."""
        return self.state == self.State.RECORDED

    @property
    def of_medium_in_use(self):
        return self.purpose == self.Purpose.IN_USE

    @property
    def label(self):
        """How pages name it: "of MED-1 read 2026-12-02"."""
        return f"of {self.lot.identifier} read {self.read_on.isoformat()}"


class ReagentCertificate(models.Model):
    """A file of a lot's certificate (the supplier's certificate of analysis, for example), kept
    exactly as received with its checksum. Rows are append-only (trigger of migration 0008)."""

    lot = models.ForeignKey(ReagentLot, on_delete=models.PROTECT, related_name="certificates")
    filename = models.CharField(max_length=200, help_text="Base name of the uploaded file")
    content_type = models.CharField(
        max_length=100, blank=True, help_text="Type declared by the browser; informational only"
    )
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    content = models.BinaryField()
    description = models.CharField(max_length=200, help_text="What the file is")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["uploaded_at", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["lot", "sha256"], name="reagent_certificate_unique"),
            models.CheckConstraint(condition=Q(size__gt=0), name="reagent_certificate_not_empty"),
        ]

    def __str__(self):
        return self.filename


class ResourceUse(models.Model):
    """Append-only evidence that an eligible resource was used for a piece of work."""

    equipment = models.ForeignKey(
        Equipment, null=True, blank=True, on_delete=models.PROTECT, related_name="uses"
    )
    reagent_lot = models.ForeignKey(
        ReagentLot, null=True, blank=True, on_delete=models.PROTECT, related_name="uses"
    )
    context_type = models.CharField(max_length=60, help_text="For example quality.sample.")
    context_id = models.CharField(max_length=64)
    activity = models.CharField(max_length=120)
    test_code = models.CharField(max_length=80, blank=True)
    profile_ref = models.CharField(
        max_length=120, blank=True, help_text="Stable test-profile revision, when known."
    )
    used_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    used_at = models.DateTimeField(auto_now_add=True)
    eligibility = models.JSONField(default=dict)

    class Meta:
        ordering = ["-used_at", "-id"]
        indexes = [models.Index(fields=["context_type", "context_id"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(equipment__isnull=False, reagent_lot__isnull=True)
                | models.Q(equipment__isnull=True, reagent_lot__isnull=False),
                name="resource_use_one_resource",
            )
        ]

    @property
    def resource(self):
        return self.equipment or self.reagent_lot


class ContractLaboratory(models.Model):
    """Identity of an outside laboratory that tests for this one. Immutable once created.

    The register says who the laboratory is. Whether its results may be relied on for a method
    is a separate approved record (`ContractApproval`), never a flag here.
    """

    code = models.SlugField(max_length=60, unique=True)
    name = models.CharField(max_length=160)
    location = models.CharField(
        max_length=160, help_text="Site that performs the testing: town and country."
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]
        verbose_name_plural = "contract laboratories"

    def __str__(self):
        return f"{self.code} · {self.name}"


class ContractApproval(models.Model):
    """Approved evidence that a contract laboratory may perform one method for this laboratory.

    Recorded by one quality person and approved by another with a signature. A result reported
    by the laboratory is accepted only under an approval whose dates include the date of its
    report; a revoked approval is relied on no further.
    """

    class State(models.TextChoices):
        RECORDED = "recorded", "Awaiting approval"
        APPROVED = "approved", "Approved"
        REVOKED = "revoked", "Revoked"

    laboratory = models.ForeignKey(
        ContractLaboratory, on_delete=models.PROTECT, related_name="approvals"
    )
    method_code = models.CharField(
        max_length=80, help_text="Code of the test method the laboratory is approved to perform."
    )
    scope_note = models.TextField(blank=True)
    evidence_ref = models.CharField(
        max_length=200,
        help_text="Quality agreement, audit report or accreditation certificate, with its "
        "revision.",
    )
    evidence_url = evidence_url()
    valid_from = models.DateField()
    valid_until = models.DateField(help_text="Last day of validity (inclusive).")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=12, choices=State, default=State.RECORDED)
    approved_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-recorded_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(valid_until__gte=models.F("valid_from")),
                name="contract_approval_interval_ordered",
            ),
            models.CheckConstraint(
                condition=~models.Q(method_code__regex=r"^\s*$")
                & ~models.Q(evidence_ref__regex=r"^\s*$"),
                name="contract_approval_stated",
            ),
            # Each state carries exactly the timestamps of the signatures behind it.
            models.CheckConstraint(
                condition=models.Q(
                    state="recorded", approved_at__isnull=True, revoked_at__isnull=True
                )
                | models.Q(state="approved", approved_at__isnull=False, revoked_at__isnull=True)
                | models.Q(state="revoked", approved_at__isnull=False, revoked_at__isnull=False),
                name="contract_approval_signed",
            ),
        ]

    @property
    def label(self):
        return f"CLA-{self.pk}"

    def __str__(self):
        return f"{self.laboratory.code} · {self.method_code}"


class ContractUse(models.Model):
    """Append-only evidence that a contract laboratory's report was accepted for a piece of work,
    and under which approval."""

    approval = models.ForeignKey(ContractApproval, on_delete=models.PROTECT, related_name="uses")
    context_type = models.CharField(max_length=60, help_text="analytical.analyticaltest.")
    context_id = models.CharField(max_length=64)
    method_code = models.CharField(max_length=80)
    test_code = models.CharField(max_length=80, blank=True)
    report_number = models.CharField(max_length=120)
    report_date = models.DateField()
    used_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    used_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-used_at", "-id"]
        indexes = [models.Index(fields=["context_type", "context_id"], name="contract_use_context")]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(report_number__regex=r"^\s*$"),
                name="contract_use_report_stated",
            ),
        ]


class InstrumentCheckPlan(models.Model):
    """The ordered points and use rule signed together for one instrument.

    Each draft is a new version. Approval is the only change permitted on a row.
    The latest approved version takes effect immediately.
    """

    equipment = models.ForeignKey(Equipment, on_delete=models.PROTECT, related_name="check_plans")
    version = models.PositiveIntegerField()
    interval_days = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    blocks_use = models.BooleanField()
    points = models.JSONField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now)
    approved_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["equipment", "version"], name="instrument_plan_version"
            ),
            models.CheckConstraint(condition=Q(interval_days__gte=1), name="instrument_plan_days"),
        ]

    @property
    def interval(self):
        return "Each day of use" if self.interval_days == 1 else f"Every {self.interval_days} days"

    def __str__(self):
        return f"{self.equipment} v{self.version}"


class InstrumentCheck(models.Model):
    """One complete set of readings. A correction retains the original check time."""

    plan = models.ForeignKey(InstrumentCheckPlan, on_delete=models.PROTECT, related_name="checks")
    checked_at = models.DateTimeField()
    readings = models.JSONField()
    passed = models.BooleanField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(default=timezone.now)
    corrects = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="correction"
    )
    reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-checked_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(corrects__isnull=True) | ~Q(reason__regex=r"^\s*$"),
                name="instrument_check_correction_reason",
            )
        ]

    def __str__(self):
        return f"Check {self.pk}"


class CheckReading(models.Model):
    """One original device answer, retained even if the check form is abandoned."""

    plan = models.ForeignKey(InstrumentCheckPlan, on_delete=models.PROTECT, related_name="captures")
    position = models.PositiveSmallIntegerField()
    connection = models.JSONField()
    request = models.CharField(max_length=200)
    response = models.TextField()
    value_text = models.CharField(max_length=40)
    unit = models.CharField(max_length=40)
    serial_number = models.CharField(max_length=device_formats.MAX_SERIAL, blank=True)
    passed = models.BooleanField()
    read_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    read_at = models.DateTimeField(default=timezone.now)
    entry = models.ForeignKey(
        InstrumentCheck, on_delete=models.PROTECT, related_name="captures", null=True, blank=True
    )

    class Meta:
        ordering = ["-read_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["entry", "position"], name="instrument_point_reading")
        ]

    @property
    def asset_id(self):
        return self.connection["asset_id"]

    @property
    def response_text(self):
        return device_formats.visible(self.response)
