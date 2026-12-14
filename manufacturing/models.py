"""The manufacturer's batch identity and its append-only links to lots and shipments."""

from django.conf import settings
from django.db import models
from django.db.models import Q


class Batch(models.Model):
    system = models.CharField("Source system", max_length=80)
    number = models.CharField("Batch number", max_length=120)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "manufacturing batch"
        verbose_name_plural = "manufacturing batches"
        constraints = [
            models.UniqueConstraint(
                fields=["system", "number"], name="manufacturing_batch_identity"
            ),
            models.CheckConstraint(
                condition=~Q(system__regex=r"^\s*$") & ~Q(number__regex=r"^\s*$"),
                name="manufacturing_batch_stated",
            ),
        ]

    def __str__(self):
        return f"{self.system} · {self.number}"


class Link(models.Model):
    """One lot used by this batch or one shipment of it, as the source record says.

    Each change adds a row. Revisions run across the whole batch. A correction replaces the
    source document reference, a withdrawal ends the link and retains the prior reference.
    """

    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="links")
    revision = models.PositiveIntegerField("Batch revision")
    lot = models.ForeignKey(
        "quality.Lot", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    shipment = models.CharField("Shipment number", max_length=120, blank=True, db_index=True)
    document = models.CharField("Source document", max_length=160)
    version = models.CharField("Document version", max_length=80)
    replaces = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="replaced_by"
    )
    withdrawn = models.BooleanField(default=False)
    reason = models.TextField()
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "manufacturing link"
        ordering = ["revision"]
        constraints = [
            models.UniqueConstraint(
                fields=["batch", "revision"], name="manufacturing_batch_revision"
            ),
            models.CheckConstraint(
                condition=Q(lot__isnull=False, shipment="")
                | (Q(lot__isnull=True) & ~Q(shipment__regex=r"^\s*$")),
                name="manufacturing_one_end",
            ),
            models.CheckConstraint(
                condition=~Q(document__regex=r"^\s*$")
                & ~Q(version__regex=r"^\s*$")
                & ~Q(reason__regex=r"^\s*$"),
                name="manufacturing_link_evidence",
            ),
            models.CheckConstraint(
                condition=Q(withdrawn=False) | Q(replaces__isnull=False),
                name="manufacturing_withdrawal_replaces",
            ),
        ]

    @property
    def subject(self):
        return f"Lot {self.lot.number}" if self.lot_id else f"Shipment {self.shipment}"

    @property
    def reference(self):
        return f"{self.document} · {self.version}"

    @property
    def history_title(self):
        action = "Recorded"
        if self.replaces_id:
            action = "Withdrew" if self.withdrawn else "Corrected"
        return f"{self.revision}. {action} · {self.subject}"

    def __str__(self):
        return f"{self.batch} · {self.subject}"
