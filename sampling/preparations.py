"""Preparation records for received lot samples and their aliquots.

A preparation describes work on material already accounted for. Only aliquoting and
test use deduct quantities. A corrected or withdrawn preparation keeps its predecessor,
and all its recorders count as authors of the lot's sampling evidence.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.audit import record_event, snapshot
from core.services import require_role
from quality.models import LotState

from . import aliquots, receipts
from .models import ReceiptStatus, SampleAliquot, SamplePreparation

ANALYST = "analyst"
DETAILS = ("procedure", "procedure_version", "work", "prepared_at")
STALE = "The lot changed. Reload the record and check the preparation before saving."


def refusal(sample, aliquot=None, *, rows=None):
    """Why no new work can be recorded on this material."""
    if sample.lot.state != LotState.QUARANTINE:
        return "Preparation records are added only while the lot is in quarantine."
    receipt = receipts.receipt_of(sample)
    if not receipt or receipt.status != ReceiptStatus.ACCEPTED:
        return "Preparation requires an accepted sample receipt."
    if receipts.disposal_of(sample):
        return f"Sample {sample.reference} was disposed of."
    if aliquot is None:
        if aliquots.left(sample, receipt, rows) <= 0:
            return f"Nothing is left of sample {sample.reference}."
    else:
        if stop := aliquots.end_refusal(aliquot):
            return stop
        if aliquots.aliquot_left(aliquot, rows) <= 0:
            return f"Nothing is left of aliquot {aliquot.identifier}."
    return None


def change_refusal(preparation):
    """Correcting the record is possible even after the last portion was used."""
    if preparation.sample.lot.state != LotState.QUARANTINE:
        return "Only preparation records of lots in quarantine can be corrected or withdrawn."
    if preparation.withdrawn:
        return "This preparation was withdrawn."
    if SamplePreparation.objects.filter(corrects=preparation).exists():
        return "This preparation was already corrected or withdrawn. Check the latest record."
    return None


def _lock(actor, sample, aliquot_id, expected_revision):
    receipts._lock_account(actor)
    require_role(actor, ANALYST)
    lot, sample = receipts._lock_sample(sample)
    if sample.lot_id != lot.pk or lot.revision != expected_revision:
        raise ValidationError(STALE)
    sample.lot = lot
    aliquot = None
    if aliquot_id is not None:
        aliquot = (
            SampleAliquot.objects.select_for_update(no_key=True)
            .filter(pk=aliquot_id, sample=sample)
            .first()
        )
        if not aliquot:
            raise ValidationError("The aliquot must belong to this sample.")
    return sample, aliquot


def _save(actor, sample, aliquot, reason, *, previous=None, withdrawn=False, **details):
    lot = sample.lot
    for field in ("procedure", "procedure_version", "work"):
        details[field] = (details[field] or "").strip()
    prepared_at = details["prepared_at"]
    receipt = receipts.receipt_of(sample)
    # Staff enter local times to the minute. The minute of acceptance or aliquoting counts.
    since = max(
        t for t in (receipt.received_at, receipt.decided_at, aliquot and aliquot.taken_at) if t
    )
    if not prepared_at or timezone.is_naive(prepared_at):
        raise ValidationError({"prepared_at": "Enter the preparation time."})
    if prepared_at < since.replace(second=0, microsecond=0):
        raise ValidationError(
            {"prepared_at": "The preparation precedes receipt, acceptance or aliquoting."}
        )
    if prepared_at > timezone.now():
        raise ValidationError({"prepared_at": "The preparation cannot be in the future."})
    if previous and not withdrawn:
        if prepared_at > previous.prepared_at:
            original = previous
            while original.corrects_id:
                original = original.corrects
            if prepared_at > original.recorded_at:
                raise ValidationError(
                    {"prepared_at": "The preparation cannot be later than its original record."}
                )
        if all(details[key] == getattr(previous, key) for key in DETAILS):
            raise ValidationError("Change a preparation detail or cancel.")
    item = SamplePreparation(
        sample=sample,
        aliquot=aliquot,
        prepared_by=previous.prepared_by if previous else actor,
        recorded_by=actor,
        reason=(reason or "").strip(),
        corrects=previous,
        withdrawn=withdrawn,
        **details,
    )
    item.full_clean()
    item.save()
    lot.revision += 1
    lot.save(update_fields=["revision"])
    step = "withdrawn" if withdrawn else "corrected" if previous else "recorded"
    record_event(
        actor=actor,
        action=f"sample.preparation_{step}",
        obj=item,
        before=snapshot(previous) if previous else None,
        after={**snapshot(item), "lot": lot.number, "lot_revision": lot.revision},
        reason=item.reason,
    )
    return item


@transaction.atomic
def record(
    *,
    actor,
    sample,
    expected_revision,
    procedure,
    procedure_version,
    work,
    prepared_at,
    reason,
    aliquot_id=None,
):
    """The signed-in analyst records their own work."""
    require_role(actor, ANALYST)
    sample, aliquot = _lock(actor, sample, aliquot_id, expected_revision)
    if stop := refusal(sample, aliquot):
        raise ValidationError(stop)
    return _save(
        actor,
        sample,
        aliquot,
        reason,
        procedure=procedure,
        procedure_version=procedure_version,
        work=work,
        prepared_at=prepared_at,
    )


def _previous(actor, preparation, expected_revision):
    require_role(actor, ANALYST)
    previous = SamplePreparation.objects.select_related("sample", "prepared_by").get(
        pk=preparation.pk
    )
    sample, aliquot = _lock(actor, previous.sample, previous.aliquot_id, expected_revision)
    previous.sample = sample
    if stop := change_refusal(previous):
        raise ValidationError(stop)
    return previous, sample, aliquot


@transaction.atomic
def correct(
    *,
    actor,
    preparation,
    expected_revision,
    procedure,
    procedure_version,
    work,
    prepared_at,
    reason,
):
    previous, sample, aliquot = _previous(actor, preparation, expected_revision)
    return _save(
        actor,
        sample,
        aliquot,
        reason,
        previous=previous,
        procedure=procedure,
        procedure_version=procedure_version,
        work=work,
        prepared_at=prepared_at,
    )


@transaction.atomic
def withdraw(*, actor, preparation, expected_revision, reason):
    previous, sample, aliquot = _previous(actor, preparation, expected_revision)
    return _save(
        actor,
        sample,
        aliquot,
        reason,
        previous=previous,
        withdrawn=True,
        **{key: getattr(previous, key) for key in DETAILS},
    )
