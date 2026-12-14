"""The receipt of a lot's samples in the laboratory, where they are kept and their disposal.

An analyst records the receipt of a sample before its first tests: when it arrived, how much,
what the checks on receipt found and the storage location it was put in. A receipt whose checks
all found what was expected is accepted as recorded; any other is a deviation that a quality
person who neither received nor sampled the sample assesses with a signature: accepted for
testing with the deviation, or rejected. A rejected sample takes no tests and answers for nothing
in the lot's testing. A rejected individual from a marked lot blocks release even if other
containers are sampled. A rule set may require the receipt
(``sample_receipt``): a sample of its lots then takes its first tests only once received and
accepted.

Where a received sample is follows from its receipt and its latest move; it is disposed of once,
when nothing may still need it. Sampling never imports testing: whether a sample has tests and
which investigations are open on a lot come from ``settings.SAMPLING_TESTING``.
"""

from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured, PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import (
    BigIntegerField,
    Case,
    CharField,
    Exists,
    F,
    OuterRef,
    Q,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.module_loading import import_string
from django.views.decorators.debug import sensitive_variables

from catalog.units import plain
from core.audit import record_event, snapshot
from core.services import SAMPLE_RECEIPT, require_role, sign_transition
from quality.models import Lot, Sample
from stability.models import StorageLocation

from .models import (
    ReceiptStatus,
    SampleCustody,
    SampleReceipt,
    SampleSource,
    SamplingRecord,
)

RECEIVERS = ("analyst",)
KEEPERS = ("analyst", "quality")
ASSESSOR = "quality"

RECEIPT_STALE = "Record changed. Reload and review the receipt before signing."


class State:
    """A lot sample's place in its handling, as the pages and the list filter name it."""

    NOT_RECEIVED = "not_received"
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    DISPOSED = "disposed"

    LABELS = {
        NOT_RECEIVED: ("Not received", "neutral"),
        PENDING: ("Awaiting quality assessment", "warning"),
        ACCEPTED: ("Received", "success"),
        REJECTED: ("Rejected on receipt", "danger"),
        DISPOSED: ("Disposed of", "neutral"),
    }
    CHOICES = [(key, label) for key, (label, _) in LABELS.items()]


def _testing():
    """The testing module as sampling sees it (settings.SAMPLING_TESTING): ``tested(sample)``
    and ``open_investigations(lot)``. Without it nothing is received or disposed of: sampling
    cannot tell what testing still needs."""
    path = getattr(settings, "SAMPLING_TESTING", "")
    if not path:
        raise ImproperlyConfigured("No testing adapter is configured for sample handling.")
    return import_string(path)()


def _lock_account(actor):
    # The account first, the order of signing and of every other lot writer; NO KEY UPDATE stays
    # compatible with the deferred foreign-key checks of the rows that name it.
    get_user_model().objects.select_for_update(no_key=True).get(pk=actor.pk)


def _usable_location(location):
    """Lock a storage location a sample is put in or moved to; it must be in use. FOR NO KEY
    UPDATE, as stability locks it for reserves, lets the key checks of other custody records
    naming it through, so crossing moves never deadlock; a retirement still waits for it."""
    location = StorageLocation.objects.select_for_update(no_key=True).get(pk=location.pk)
    if location.state != StorageLocation.State.IN_USE:
        raise ValidationError(f"Storage location {location.code} is retired.")
    return location


def _need_reason(reason):
    if not (reason or "").strip():
        raise ValidationError("A reason is required.")


# --- Reading ---------------------------------------------------------------------------------


def with_individual_source():
    """Use one query for a lot's receipts, including any rejected individual."""
    identifier = SampleSource.objects.filter(
        sample_id=OuterRef("sample_id"),
        kind=SampleSource.Kind.CONTAINER,
        record__corrected_by__isnull=True,
    ).values("identifier")[:1]
    return SampleReceipt.objects.annotate(container_identifier=Subquery(identifier))


def rejection_advice(receipt):
    if receipt.container_identifier:
        return (
            f"Rejection of container {receipt.container_identifier} prevents QC release. "
            "Another sample cannot replace this individual. Refer the discrepancy to quality."
        )
    return "Sample the lot again."


def receipt_of(sample):
    return SampleReceipt.objects.filter(sample_id=sample.pk).select_related("location").first()


def current_record(sample):
    """The latest sampling record of the sample's correction chain, or None for a sample
    recorded without sampling provenance."""
    return (
        SamplingRecord.objects.filter(
            Q(sample_id=sample.pk) | Q(sources__sample_id=sample.pk), corrected_by__isnull=True
        )
        .order_by("-recorded_at", "-pk")
        .first()
    )


def latest_move(sample):
    return (
        SampleCustody.objects.filter(sample_id=sample.pk, kind=SampleCustody.Kind.MOVED)
        .select_related("to_location")
        .order_by("-pk")
        .first()
    )


def disposal_of(sample):
    return (
        SampleCustody.objects.filter(sample_id=sample.pk, kind=SampleCustody.Kind.DISPOSED)
        .select_related("from_location", "recorded_by")
        .first()
    )


def current_location(sample, receipt=None):
    """The StorageLocation the sample is in: where its latest move took it, or where it was put
    on receipt. None when it was never received or was disposed of."""
    if disposal_of(sample) is not None:
        return None
    move = latest_move(sample)
    if move is not None:
        return move.to_location
    receipt = receipt if receipt is not None else receipt_of(sample)
    return receipt.location if receipt is not None else None


def state(sample, receipt=None):
    if SampleCustody.objects.filter(sample_id=sample.pk, kind=SampleCustody.Kind.DISPOSED).exists():
        return State.DISPOSED
    receipt = receipt if receipt is not None else receipt_of(sample)
    if receipt is None:
        return State.NOT_RECEIVED
    return {
        ReceiptStatus.PENDING: State.PENDING,
        ReceiptStatus.REJECTED: State.REJECTED,
    }.get(receipt.status, State.ACCEPTED)


def with_handling(queryset):
    """Annotate samples with ``handling`` (a ``State`` value) and ``location_now_id`` (where a
    received sample not disposed of is) so that the list filters and sorts in the database."""
    moves = SampleCustody.objects.filter(
        sample=OuterRef("pk"), kind=SampleCustody.Kind.MOVED
    ).order_by("-pk")
    disposed = SampleCustody.objects.filter(sample=OuterRef("pk"), kind=SampleCustody.Kind.DISPOSED)
    receipt = SampleReceipt.objects.filter(sample=OuterRef("pk"))
    return queryset.annotate(
        is_disposed=Exists(disposed),
        receipt_status=Subquery(receipt.values("status")[:1]),
        received_at=Subquery(receipt.values("received_at")[:1]),
        handling=Case(
            When(is_disposed=True, then=Value(State.DISPOSED)),
            When(receipt_status__isnull=True, then=Value(State.NOT_RECEIVED)),
            When(receipt_status=ReceiptStatus.PENDING, then=Value(State.PENDING)),
            When(receipt_status=ReceiptStatus.REJECTED, then=Value(State.REJECTED)),
            default=Value(State.ACCEPTED),
            output_field=CharField(),
        ),
        location_now_id=Case(
            When(is_disposed=True, then=Value(None)),
            default=Coalesce(
                Subquery(moves.values("to_location_id")[:1]),
                Subquery(receipt.values("location_id")[:1]),
            ),
            output_field=BigIntegerField(),
        ),
    )


def held_at(location):
    """The lot samples not disposed of whose current place is ``location``."""
    return (
        with_handling(Sample.objects.all())
        .filter(location_now_id=location.pk)
        .exclude(handling=State.DISPOSED)
    )


def receipt_rules(lot):
    """The rule set versions the lot is under that require the receipt of its samples."""
    from .services import applied_rules

    return [
        rule
        for rule in applied_rules(lot)
        if isinstance(rule.policy, dict) and rule.policy.get(SAMPLE_RECEIPT) == "required"
    ]


def testing_refusal(sample, tested):
    """Why this sample takes no tests now, or None. ``tested``: whether it already has tests
    (testing knows; a receipt comes before the first). Read-only: testing calls it under its
    lock on the lot, which every receipt and assessment takes too."""
    receipt = with_individual_source().filter(sample_id=sample.pk).first()
    rules = receipt_rules(Lot.objects.get(pk=sample.lot_id)) if not receipt and not tested else []
    return _testing_refusal(sample, receipt, rules)


def testing_refusals(lot, samples, tested):
    """The single-sample preflight, reading the lot's receipts and rules once."""
    received = {r.sample_id: r for r in with_individual_source().filter(sample__lot=lot)}
    rules = (
        receipt_rules(lot)
        if any(s.pk not in tested and s.pk not in received for s in samples)
        else []
    )
    return {
        s.pk: _testing_refusal(s, received.get(s.pk), [] if s.pk in tested else rules)
        for s in samples
    }


def _testing_refusal(sample, receipt, rules):
    if receipt is not None:
        if receipt.status == ReceiptStatus.PENDING:
            return (
                f"The receipt of sample {sample.reference} found a deviation that awaits "
                "quality assessment. It takes no tests until quality accepts it."
            )
        if receipt.status == ReceiptStatus.REJECTED:
            return (
                f"Sample {sample.reference} was rejected on receipt and takes no tests. "
                + rejection_advice(receipt)
            )
        return None
    if rules:
        return (
            f"Rule set {rules[0]} requires the receipt of each sample in the laboratory before "
            f"its first tests. Record the receipt of sample {sample.reference}."
        )
    return None


def rejected_samples(lot):
    """Ids of the lot's samples rejected on receipt: they answer for nothing in its testing."""
    return set(
        SampleReceipt.objects.filter(
            sample__lot_id=lot.pk, status=ReceiptStatus.REJECTED
        ).values_list("sample_id", flat=True)
    )


def lot_blockers(lot, samples):
    """Reasons the receipts of the lot's samples hold its QC disposition: a receipt awaiting
    quality assessment, and every sample rejected on receipt. Read-only, under the lot lock."""
    receipts = {r.sample_id: r for r in with_individual_source().filter(sample__lot_id=lot.pk)}
    reasons = [
        f"The receipt of sample {s.reference} awaits quality assessment."
        for s in samples
        if (r := receipts.get(s.pk)) is not None and r.status == ReceiptStatus.PENDING
    ]
    if samples and all(
        (r := receipts.get(s.pk)) is not None and r.status == ReceiptStatus.REJECTED
        for s in samples
    ):
        reason = "Every sample of the lot was rejected on receipt."
        if not any(r.container_identifier for r in receipts.values()):
            reason += " Sample the lot again."
        reasons.append(reason)
    return reasons


def receiver_ids(lot):
    """Who received any sample of the lot: they recorded lot data, so they do not sign its
    QC disposition."""
    return set(
        SampleReceipt.objects.filter(sample__lot_id=lot.pk).values_list("received_by_id", flat=True)
    )


def receipt_refusal(sample, tested=None):
    """Why the receipt of this sample cannot be recorded now, or None."""
    lot = Lot.objects.get(pk=sample.lot_id)
    if lot.state != "quarantine":
        return f"Lot {lot.number} is no longer in quarantine; its samples are not received now."
    if SampleReceipt.objects.filter(sample_id=sample.pk).exists():
        return f"The receipt of sample {sample.reference} is already recorded."
    if current_record(sample) is None:
        return f"Sample {sample.reference} has no sampling record. Record its sampling first."
    if tested is None:
        tested = _testing().tested(sample)
    if tested:
        return (
            f"Sample {sample.reference} already has tests. A receipt is recorded before a "
            "sample's first tests."
        )
    return None


def assessment_refusal(receipt, actor=None):
    """(reason, is_permission) why this receipt cannot be assessed now, or (None, False)."""
    sample = Sample.objects.get(pk=receipt.sample_id)
    if Lot.objects.get(pk=sample.lot_id).state != "quarantine":
        return "Only the receipts of samples of quarantined lots are assessed.", False
    if receipt.status != ReceiptStatus.PENDING:
        return "This receipt has already been assessed.", False
    if actor is not None and actor.pk in assessment_authors(receipt):
        return (
            "You received or sampled this sample; another quality person assesses its receipt.",
            True,
        )
    return None, False


def assessment_authors(receipt):
    from .services import record_author_ids

    ids = {receipt.received_by_id}
    if record := current_record(receipt.sample):
        ids |= record_author_ids(record)
    return ids


def open_pulls(sample):
    """Stability pulls whose material is this lot sample and that may still be tested: pulled
    and not yet accepted, in a study that is still active (their tests and investigations name
    no lot, so the lot's state says nothing about them)."""
    from stability.models import Pull

    return list(
        Pull.objects.filter(
            sample_id=sample.pk, state=Pull.State.PULLED, study__state="active"
        ).select_related("study", "timepoint")
    )


def move_refusal(sample):
    if disposal_of(sample) is not None:
        return f"Sample {sample.reference} was disposed of."
    if not SampleReceipt.objects.filter(sample_id=sample.pk).exists():
        return f"Sample {sample.reference} was not received; record its receipt first."
    return None


def disposal_blockers(sample, lot=None):
    """Everything that keeps the sample from being disposed of now: it was disposed of already;
    its lot is still in quarantine, or an investigation is open on it (an accepted sample may
    still be retested); an active hold on the lot. A sample rejected on receipt took no tests:
    only a hold keeps it."""
    lot = lot or Lot.objects.get(pk=sample.lot_id)
    if disposal_of(sample) is not None:
        return [f"Sample {sample.reference} was disposed of."]
    receipt = receipt_of(sample)
    rejected = receipt is not None and receipt.status == ReceiptStatus.REJECTED
    blockers = [] if rejected else retest_blockers(lot, "sample")
    blockers += [
        f"Stability pull {pull} takes its material from this sample and is not accepted yet."
        for pull in open_pulls(sample)
    ]
    return blockers + hold_blockers(lot)


def retest_blockers(lot, what):
    """Why material of the lot's accepted samples (``what``: "sample" or "aliquot") is kept:
    the lot is in quarantine, or an investigation is open on it, so its tests may still be
    repeated on the same material."""
    blockers = []
    if lot.state == "quarantine":
        blockers.append(
            f"Lot {lot.number} is in quarantine: its tests may still be repeated on this {what}."
        )
    blockers += [
        f"{label} is open on lot {lot.number}: its tests may be repeated on this {what}."
        for label in _testing().open_investigations(lot)
    ]
    return blockers


def hold_blockers(lot):
    """The active holds on the lot (not those on one reserve sample), each keeping its samples."""
    from stability.gates import active_holds

    return [
        f"{hold.identifier} ({hold.get_kind_display().lower()} hold) is active on lot "
        f"{lot.number}: {hold.reason}"
        for hold in active_holds(lot).filter(reserve__isnull=True)
    ]


# --- Recording -------------------------------------------------------------------------------


@transaction.atomic
def record_receipt(
    *,
    actor,
    sample,
    received_at,
    quantity,
    identity_ok,
    container_ok,
    quantity_ok,
    condition,
    location,
    temperature=None,
    observations="",
):
    """Record that a lot sample arrived in the laboratory, what the checks on receipt found and
    the storage location it was put in. Every check as expected accepts it; any other awaits
    the signed assessment of quality."""
    require_role(actor, *RECEIVERS)
    _lock_account(actor)
    lot = Lot.objects.select_for_update().get(pk=sample.lot_id)
    sample = Sample.objects.select_for_update(no_key=True).get(pk=sample.pk)
    if refusal := receipt_refusal(sample):
        raise ValidationError(refusal)
    location = _usable_location(location)
    record = current_record(sample)
    if received_at < record.sampled_at:
        raise ValidationError({"received_at": "A sample is not received before it was sampled."})
    if received_at > timezone.now():
        raise ValidationError({"received_at": "The time received cannot be in the future."})
    quantity = Decimal(quantity)
    if not quantity.is_finite() or quantity <= 0:
        raise ValidationError({"quantity": "Enter the quantity received, more than zero."})
    if temperature is not None and not Decimal(temperature).is_finite():
        raise ValidationError({"temperature": "Enter the temperature as a number."})
    receipt = SampleReceipt(
        sample=sample,
        received_at=received_at,
        received_by=actor,
        quantity=quantity,
        quantity_unit=record.quantity_unit,
        identity_ok=identity_ok,
        container_ok=container_ok,
        quantity_ok=quantity_ok,
        condition=condition,
        temperature=temperature,
        observations=(observations or "").strip(),
        location=location,
        status=ReceiptStatus.ACCEPTED,
    )
    if receipt.deviates:
        if not receipt.observations:
            raise ValidationError({"observations": "Describe what the checks on receipt found."})
        receipt.status = ReceiptStatus.PENDING
    receipt.full_clean()
    receipt.save()
    # A disposition page opened before the receipt is stale: a receipt awaiting assessment
    # holds the lot.
    lot.revision += 1
    lot.save(update_fields=["revision"])
    record_event(
        actor=actor,
        action="sample.received",
        obj=receipt,
        after={**snapshot(receipt), "lot": lot.number, "sample": sample.reference},
        reason=receipt.observations
        or f"Received {plain(quantity)} {receipt.quantity_unit}; every check as expected",
    )
    return receipt


@sensitive_variables("pin")
def assess_receipt(*, actor, pin, receipt, expected_revision, accept, reason):
    """Quality signs whether a sample whose receipt found a deviation is accepted for testing
    with it, or rejected (it then takes no tests). The signer neither received nor sampled it."""

    def prepare():
        sample_lot = Sample.objects.filter(pk=receipt.sample_id).values_list("lot_id", flat=True)
        Lot.objects.select_for_update().get(pk=sample_lot.get())

    def apply(locked):
        refusal, is_permission = assessment_refusal(locked, actor)
        if refusal:
            raise (PermissionDenied if is_permission else ValidationError)(refusal)
        locked.status = ReceiptStatus.ACCEPTED if accept else ReceiptStatus.REJECTED
        locked.decided_by = actor
        locked.decided_at = locked._signing_timestamp
        Lot.objects.filter(pk=locked.sample.lot_id).update(revision=F("revision") + 1)

    try:
        return sign_transition(
            actor=actor,
            pin=pin,
            obj=receipt,
            expected_revision=expected_revision,
            meaning="accepted" if accept else "rejected",
            reason=reason,
            permission=ASSESSOR,
            apply=apply,
            prepare=prepare,
        )
    except ValidationError as exc:
        if "Record changed" in " ".join(exc.messages):
            raise ValidationError(RECEIPT_STALE) from exc
        raise


def _lock_sample(sample):
    """Lock the sample's lot, then the sample: the order of receipt and of testing."""
    lot = Lot.objects.select_for_update().get(pk=sample.lot_id)
    return lot, Sample.objects.select_for_update(no_key=True).get(pk=sample.pk)


@transaction.atomic
def move_sample(*, actor, sample, to_location, reason):
    """Record that a received sample was moved to another storage location in use."""
    require_role(actor, *KEEPERS)
    _need_reason(reason)
    _lock_account(actor)
    lot, sample = _lock_sample(sample)
    if refusal := move_refusal(sample):
        raise ValidationError(refusal)
    to_location = _usable_location(to_location)
    here = current_location(sample)
    if here is not None and here.pk == to_location.pk:
        raise ValidationError(f"Sample {sample.reference} is already in {here.code}.")
    step = SampleCustody(
        sample=sample,
        kind=SampleCustody.Kind.MOVED,
        from_location=here,
        to_location=to_location,
        reason=reason.strip(),
        recorded_by=actor,
    )
    step.full_clean()
    step.save()
    record_event(
        actor=actor,
        action="sample.moved",
        obj=step,
        after={**snapshot(step), "lot": lot.number, "sample": sample.reference},
        reason=reason,
    )
    return step


@transaction.atomic
def dispose_sample(*, actor, sample, method, reason):
    """Record that a lot sample was disposed of, once nothing may still need it. Its lot is
    locked first, as testing, holds and the disposition lock it, so a quarantine, an
    investigation or a hold found here is the one in force."""
    require_role(actor, *KEEPERS)
    _need_reason(reason)
    if not (method or "").strip():
        raise ValidationError({"method": "Say how the sample was disposed of."})
    _lock_account(actor)
    lot, sample = _lock_sample(sample)
    if blockers := disposal_blockers(sample, lot):
        raise ValidationError(
            f"Sample {sample.reference} cannot be disposed of yet: " + " ".join(blockers)
        )
    step = SampleCustody(
        sample=sample,
        kind=SampleCustody.Kind.DISPOSED,
        from_location=current_location(sample),
        method=method.strip(),
        reason=reason.strip(),
        recorded_by=actor,
    )
    step.full_clean()
    step.save()
    record_event(
        actor=actor,
        action="sample.disposed",
        obj=step,
        after={**snapshot(step), "lot": lot.number, "sample": sample.reference},
        reason=reason,
    )
    return step


def received_quantity(receipt):
    return f"{plain(receipt.quantity)} {receipt.quantity_unit}"
