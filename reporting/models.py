from django.conf import settings
from django.db import models
from django.db.models import (
    BooleanField,
    Count,
    Exists,
    ExpressionWrapper,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
)
from django.db.models.functions import Coalesce


class Report(models.Model):
    """Identity and mutable head of one certificate of analysis (CoA) series.

    The head only advances through signed transitions (`revision` is the signed record revision).
    All issued content lives in immutable `ReportVersion` rows. A signed withdrawal ends the
    series for good: its versions and their PDF bytes stay as issued, and a later certificate
    for the same lot and recipient is a new series with its own number.
    """

    lot = models.ForeignKey("quality.Lot", on_delete=models.PROTECT, related_name="reports")
    recipient = models.CharField(max_length=160, blank=True)
    # The scope (a customer or a market) whose specification the certificate reports, or ""
    # for all of the lot's requirements. Set when the series is opened and never changed (the
    # head guard keeps every identity column).
    scope = models.CharField(
        "certificate for",
        max_length=60,
        blank=True,
        help_text="The scope of the lot whose specification the certificate reports; blank for "
        "all of the lot's requirements.",
    )
    sequence = models.PositiveIntegerField()
    number = models.CharField(max_length=100, unique=True)
    state = models.CharField(max_length=16, default="draft")
    # Number of issued versions; the stale-check counter shown to the signer.
    version_count = models.PositiveIntegerField(default=0)
    current_snapshot_hash = models.CharField(max_length=64, blank=True)
    current_pdf_sha256 = models.CharField(max_length=64, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    revision = models.PositiveIntegerField(default=1)
    # Set once, by the signed withdrawal (database-guarded, migrations/0003).
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    withdrawal_reason = models.TextField("reason for withdrawal", blank=True)
    withdrawal_reference = models.CharField(
        "withdrawal reference",
        max_length=200,
        blank=True,
        help_text="The impact assessment, deviation or other quality-system record behind the "
        'withdrawal, e.g. "IA-3".',
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            # One current series per lot and recipient; a withdrawn one leaves room for a new one.
            models.UniqueConstraint(
                fields=["lot", "recipient"],
                condition=~Q(state="withdrawn"),
                name="report_lot_recipient_current",
            ),
            models.UniqueConstraint(fields=["lot", "sequence"], name="report_lot_sequence"),
            models.CheckConstraint(
                condition=Q(state__in=["draft", "issued", "withdrawn"]), name="report_state"
            ),
            # The withdrawal details exist exactly when the certificate is withdrawn.
            models.CheckConstraint(
                condition=(
                    Q(state="withdrawn", withdrawn_at__isnull=False) & ~Q(withdrawal_reason="")
                )
                | (
                    ~Q(state="withdrawn")
                    & Q(withdrawn_at__isnull=True, withdrawal_reason="", withdrawal_reference="")
                ),
                name="report_withdrawal_details",
            ),
        ]

    def __str__(self):
        return self.number

    @property
    def tone(self):
        if self.state == "withdrawn":
            return "danger"
        return "success" if self.state == "issued" else "neutral"

    @property
    def status_label(self):
        if self.state == "withdrawn":
            return "Withdrawn"
        if self.state != "issued":
            return "Not issued"
        return "Issued" if self.version_count == 1 else "Amended"

    @property
    def recipients_waiting(self):
        """How many listed recipients of a withdrawn certificate have neither a notice nor a
        signed statement that they cannot be notified. A queryset from `with_waiting()` answers
        without a query per row."""
        if self.state != "withdrawn":
            return 0
        waiting = getattr(self, "waiting", None)
        if waiting is None:
            waiting = unsettled_recipients().filter(report=self).count()
        return waiting

    @property
    def awaiting_notification(self):
        """The one rule (`AWAITING_NOTIFICATION`) for this certificate."""
        if self.state != "withdrawn":
            return False
        awaiting = getattr(self, "awaiting", None)
        if awaiting is None:
            awaiting = with_waiting(Report.objects.filter(pk=self.pk)).get().awaiting
        return awaiting


class ReportVersion(models.Model):
    """One issued certificate: frozen evidence snapshot, issued bytes and checksums."""

    report = models.ForeignKey(Report, on_delete=models.PROTECT, related_name="versions")
    number = models.PositiveIntegerField()
    kind = models.CharField(max_length=16)
    supersedes = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="superseded_by"
    )
    reason = models.TextField()
    remarks = models.TextField(blank=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    issued_at = models.DateTimeField()
    lot_revision = models.PositiveIntegerField()
    # Signed `Report.revision` that carries this version's electronic signature.
    report_revision = models.PositiveIntegerField()
    evidence_hash = models.CharField(max_length=64)
    snapshot = models.JSONField()
    snapshot_hash = models.CharField(max_length=64)
    pdf = models.BinaryField()
    pdf_sha256 = models.CharField(max_length=64)
    pdf_size = models.PositiveIntegerField()
    # What the PDF declares itself to be ("PDF/A-3a, PDF/UA-1"); blank for a version issued
    # before certificates were written as archival PDF.
    pdf_format = models.CharField(max_length=40, blank=True)
    # The certificate data (reporting/certificate_data.py): the exact bytes embedded in the PDF
    # and offered beside it. Null for a version issued before certificate data was produced.
    data = models.BinaryField(null=True, blank=True)
    data_sha256 = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["report_id", "number"]
        # A certificate check finds the version by either checksum (reporting/checks.py).
        indexes = [
            models.Index(fields=["pdf_sha256"], name="reportversion_pdf_sha256"),
            models.Index(fields=["data_sha256"], name="reportversion_data_sha256"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["report", "number"], name="reportversion_number"),
            models.UniqueConstraint(
                fields=["report", "report_revision"], name="reportversion_revision"
            ),
            # Certificate data, its checksum and the archival format exist together: a version
            # issued before has none of them, and one issued since has all three.
            models.CheckConstraint(
                condition=Q(data__isnull=True, data_sha256="", pdf_format="")
                | (Q(data__isnull=False) & ~Q(data_sha256="") & ~Q(pdf_format="")),
                name="reportversion_data",
            ),
        ]

    def __str__(self):
        return f"{self.report.number} v{self.number}"

    @property
    def is_current(self):
        return self.number == self.report.version_count

    @property
    def has_data(self):
        return bool(self.data_sha256)


class RecipientNotification(models.Model):
    """Evidence that a recipient was told that a certificate is withdrawn: who, when, how, and
    where the notice and any acknowledgement are kept. Append-only (database-guarded,
    migrations/0003); it never changes the certificate's head or its signed revision."""

    class Means(models.TextChoices):
        EMAIL = "email", "Email"
        LETTER = "letter", "Letter"
        TELEPHONE = "telephone", "Telephone"
        IN_PERSON = "in_person", "In person"
        OTHER = "other", "Other"

    report = models.ForeignKey(Report, on_delete=models.PROTECT, related_name="notifications")
    recipient = models.CharField("recipient notified", max_length=160)
    notified_on = models.DateField("date notified")
    means = models.CharField(max_length=16, choices=Means.choices)
    evidence_ref = models.CharField(
        "evidence reference",
        max_length=200,
        help_text="Where the notice and any acknowledgement are kept.",
    )
    note = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["notified_on", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(means__in=["email", "letter", "telephone", "in_person", "other"]),
                name="recipientnotification_means",
            ),
            models.CheckConstraint(
                condition=~Q(means="other") | ~Q(note=""), name="recipientnotification_other_note"
            ),
        ]

    def __str__(self):
        return f"Notification of {self.recipient} on {self.notified_on.isoformat()}"


class RecipientList(models.Model):
    """Who a withdrawn certificate must be withdrawn from: one per withdrawn certificate,
    written by the signed withdrawal (or by migrations/0008 for one withdrawn before). Its
    recipients are `ListedRecipient` rows. When none is listed, ``no_recipient_reason`` says why
    no one outside the laboratory needs a notice: given with the withdrawal, or signed later
    (revision 2) for a certificate withdrawn before lists existed. Database-guarded
    (migrations/0008)."""

    report = models.OneToOneField(Report, on_delete=models.PROTECT, related_name="recipient_list")
    revision = models.PositiveIntegerField(default=1)
    no_recipient_reason = models.TextField("why no recipient needs a notice", blank=True)
    no_recipient_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(no_recipient_reason="", no_recipient_at__isnull=True)
                | (~Q(no_recipient_reason="") & Q(no_recipient_at__isnull=False)),
                name="recipientlist_no_recipient",
            ),
        ]

    def __str__(self):
        return f"Recipients of withdrawn certificate {self.report_id}"


class ListedRecipient(models.Model):
    """One recipient a withdrawn certificate was sent to. Listed with the signed withdrawal,
    added later by quality with a reason, or listed by the upgrade that introduced lists (no
    person). Never changed or deleted, except that one signed statement (revision 2) may record
    that the recipient cannot be notified. Database-guarded (migrations/0008)."""

    class Origin(models.TextChoices):
        WITHDRAWAL = "withdrawal", "Listed at withdrawal"
        ADDED = "added", "Added later"
        UPGRADE = "upgrade", "Listed by the upgrade"

    report = models.ForeignKey(Report, on_delete=models.PROTECT, related_name="listed_recipients")
    name = models.CharField("recipient", max_length=160)
    origin = models.CharField(max_length=16, choices=Origin.choices)
    reason = models.TextField("reason for adding", blank=True)
    listed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    listed_at = models.DateTimeField()
    revision = models.PositiveIntegerField(default=1)
    unreachable_reason = models.TextField("why the recipient cannot be notified", blank=True)
    unreachable_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["listed_at", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["report", "name"], name="listedrecipient_name"),
            models.CheckConstraint(
                condition=Q(origin__in=["withdrawal", "added", "upgrade"]),
                name="listedrecipient_origin",
            ),
            # A person lists every recipient but the upgrade's; one added later gives a reason.
            models.CheckConstraint(
                condition=Q(origin="upgrade", listed_by__isnull=True, reason="")
                | Q(origin="withdrawal", listed_by__isnull=False, reason="")
                | (Q(origin="added", listed_by__isnull=False) & ~Q(reason="")),
                name="listedrecipient_listed",
            ),
            models.CheckConstraint(
                condition=Q(revision=1, unreachable_reason="", unreachable_at__isnull=True)
                | (Q(revision=2, unreachable_at__isnull=False) & ~Q(unreachable_reason="")),
                name="listedrecipient_unreachable",
            ),
        ]

    def __str__(self):
        return f"{self.name} (recipient of withdrawn certificate {self.report_id})"

    @property
    def unreachable(self):
        return self.unreachable_at is not None


def _notified(recipient):
    notices = RecipientNotification.objects.filter(
        report=OuterRef("report"), recipient=OuterRef(recipient)
    )
    return Exists(notices)


def unsettled_recipients():
    """Listed recipients with neither a notice nor a signed statement that they cannot be
    notified. A notice names its recipient exactly as listed (the database guards both)."""
    return ListedRecipient.objects.filter(unreachable_at__isnull=True).filter(~_notified("name"))


def with_waiting(reports):
    """Annotate ``waiting`` (listed recipients still waiting) and ``awaiting`` (the one rule:
    `AWAITING_NOTIFICATION`) on a queryset of certificates."""
    waiting = (
        unsettled_recipients()
        .filter(report=OuterRef("pk"))
        .order_by()
        .values("report")
        .annotate(n=Count("pk"))
        .values("n")
    )
    listed = ListedRecipient.objects.filter(report=OuterRef("pk"))
    reports = reports.annotate(
        waiting=Coalesce(Subquery(waiting, output_field=IntegerField()), 0),
        has_listed=Exists(listed),
        no_recipient_stated=Exists(
            RecipientList.objects.filter(report=OuterRef("pk")).exclude(no_recipient_reason="")
        ),
    )
    return reports.annotate(
        awaiting=ExpressionWrapper(AWAITING_NOTIFICATION, output_field=BooleanField())
    )


# A withdrawn certificate awaits notification while a listed recipient is waiting, or while it
# lists no one and no reason says why no one needs a notice. Used by the certificate page, the
# list filter, the QC flow and the quality dashboard (over `with_waiting`).
AWAITING_NOTIFICATION = Q(state="withdrawn") & (
    Q(waiting__gt=0) | Q(has_listed=False, no_recipient_stated=False)
)


class CertificateCheck(models.Model):
    """A check that found an issued version (reporting/checks.py): when, how it was made, which
    file matched and what the check answered. ``checked_by`` is the signed-in person, or null for
    a recipient without an account, of whom nothing is kept. Append-only (database-guarded,
    migrations/0006). A check that found nothing names no certificate and is not kept, and checks
    without an account are kept once a day for each version and answer (reporting/checks.py)."""

    class Matched(models.TextChoices):
        PDF = "pdf", "Certificate PDF"
        DATA = "data", "Certificate data"

    class Answer(models.TextChoices):
        CURRENT = "current", "Current"
        SUPERSEDED = "superseded", "Superseded"
        WITHDRAWN = "withdrawn", "Withdrawn"

    version = models.ForeignKey(ReportVersion, on_delete=models.PROTECT, related_name="checks")
    checked_at = models.DateTimeField()
    checked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    matched = models.CharField(max_length=8, choices=Matched.choices)
    answer = models.CharField(max_length=16, choices=Answer.choices)

    class Meta:
        ordering = ["-checked_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(matched__in=["pdf", "data"]), name="certificatecheck_matched"
            ),
            models.CheckConstraint(
                condition=Q(answer__in=["current", "superseded", "withdrawn"]),
                name="certificatecheck_answer",
            ),
        ]

    def __str__(self):
        # Its own fields only: the lot record names every record, and a version is large.
        return f"Check of certificate version {self.version_id} at {self.checked_at.isoformat()}"

    @property
    def without_account(self):
        return self.checked_by_id is None


class CheckWindow(models.Model):
    """The one-minute window that bounds the checks made without an account
    (``CERTIFICATE_CHECK_RATE``). A single row, id 1, created on first use and reset when its
    minute has passed; it holds a count and a time, nothing about who checked."""

    id = models.PositiveSmallIntegerField(primary_key=True)
    started_at = models.DateTimeField()
    count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(id=1), name="checkwindow_single")]


class IssuingLaboratory(models.Model):
    """One site's certificate details. Approval is the only update to a version."""

    version = models.PositiveIntegerField(unique=True)
    revision = models.PositiveIntegerField(default=1)
    name = models.CharField(max_length=160)
    address = models.CharField(max_length=400)
    telephone = models.CharField(max_length=60)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-version"]
        constraints = [
            models.CheckConstraint(
                condition=Q(approved_by=None, approved_at=None, revision=1)
                | (
                    Q(approved_by__isnull=False, approved_at__isnull=False, revision=2)
                    & ~Q(author=models.F("approved_by"))
                ),
                name="issuer_independent_approval",
            ),
        ]

    def __str__(self):
        return f"Issuing laboratory version {self.version}"
