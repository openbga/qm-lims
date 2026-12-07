"""Aliquots of lot samples: portions of a received sample, each in a container of its own.

An analyst or a quality person takes an aliquot from a lot sample whose receipt is accepted and
that was not disposed of: how much was taken, in a unit of the same kind as the quantity
received (mass, volume or items, converted exactly), when, what it is for, the container and the
storage location it was put in. It is identified by the sample's reference and "-A" with its
number. Aliquots never take more than is left of the sample: the quantity received less the
aliquots taken, those withdrawn as recorded in error left out. Tests done on the sample itself
are not deducted (the quantity used by a test is not recorded).

An aliquot is moved between storage locations and ends once: used up (in tests, or sent to be
tested elsewhere), disposed of, or withdrawn as recorded in error before it was moved and while
no storage excursion awaiting review found it. Its disposal is kept back as a sample's is: while
the lot is in quarantine or an investigation is open on it (its tests may be repeated on the same
material) and while a hold is active on it. Being used up is a fact and is recorded at any time.
Every step is append-only; the database refuses any other change (migration
``sampling.0007``).
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import (
    BigIntegerField,
    Case,
    CharField,
    Exists,
    Max,
    OuterRef,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from django.utils import timezone

from catalog.units import QUANTITY_UNITS, plain
from core.audit import record_event, snapshot
from core.services import require_role
from laboratory.stock import convert, either, kind_of, quantity_text, units_like

from . import receipts
from .models import AliquotCustody, ReceiptStatus, SampleAliquot

KEEPERS = receipts.KEEPERS
ENDINGS = (
    AliquotCustody.Kind.USED_UP,
    AliquotCustody.Kind.DISPOSED,
    AliquotCustody.Kind.WITHDRAWN,
)


class State:
    """An aliquot's place in its handling."""

    STORED = "stored"
    USED_UP = AliquotCustody.Kind.USED_UP.value
    DISPOSED = AliquotCustody.Kind.DISPOSED.value
    WITHDRAWN = AliquotCustody.Kind.WITHDRAWN.value

    LABELS = {
        STORED: ("Stored", "success"),
        USED_UP: ("Used up", "neutral"),
        DISPOSED: ("Disposed of", "neutral"),
        WITHDRAWN: ("Withdrawn", "neutral"),
    }
    CHOICES = [(key, label) for key, (label, _) in LABELS.items()]


# --- Reading ---------------------------------------------------------------------------------


def ending_of(aliquot):
    return (
        AliquotCustody.objects.filter(aliquot_id=aliquot.pk)
        .exclude(kind=AliquotCustody.Kind.MOVED)
        .select_related("from_location", "recorded_by")
        .first()
    )


def state(aliquot):
    ending = ending_of(aliquot)
    return ending.kind if ending is not None else State.STORED


def current_location(aliquot):
    """Where an aliquot not ended is: where its latest move took it, or where it was put when
    taken. None once it ended."""
    if ending_of(aliquot) is not None:
        return None
    move = (
        AliquotCustody.objects.filter(aliquot_id=aliquot.pk, kind=AliquotCustody.Kind.MOVED)
        .select_related("to_location")
        .order_by("-pk")
        .first()
    )
    return move.to_location if move is not None else aliquot.location


def with_state(queryset):
    """Annotate aliquots with ``handling`` (a ``State`` value) and ``location_now_id`` (where an
    aliquot not ended is), so that lists filter and sort in the database."""
    ending = AliquotCustody.objects.filter(aliquot=OuterRef("pk")).exclude(
        kind=AliquotCustody.Kind.MOVED
    )
    moves = AliquotCustody.objects.filter(
        aliquot=OuterRef("pk"), kind=AliquotCustody.Kind.MOVED
    ).order_by("-pk")
    return queryset.annotate(
        ended=Subquery(ending.values("kind")[:1]),
        handling=Coalesce("ended", Value(State.STORED), output_field=CharField()),
        location_now_id=Case(
            When(Exists(ending), then=Value(None)),
            default=Coalesce(Subquery(moves.values("to_location_id")[:1]), "location_id"),
            output_field=BigIntegerField(),
        ),
    )


def held_at(location):
    """The aliquots not ended whose current place is ``location``."""
    return with_state(SampleAliquot.objects.all()).filter(
        location_now_id=location.pk, handling=State.STORED
    )


def of_sample(sample):
    return list(
        with_state(SampleAliquot.objects.filter(sample_id=sample.pk))
        .select_related("taken_by")
        .order_by("number")
    )


def taken(sample, unit):
    """The quantity taken from the sample in aliquots not withdrawn, in ``unit``, exactly."""
    total = Decimal(0)
    rows = (
        SampleAliquot.objects.filter(sample_id=sample.pk)
        .exclude(custody__kind=AliquotCustody.Kind.WITHDRAWN)
        .values_list("quantity", "quantity_unit")
    )
    for quantity, quantity_unit in rows:
        total += convert(quantity, quantity_unit, unit)
    return total


def left(sample, receipt=None):
    """What is left of the sample after its aliquots, in the unit it was received in, or None
    when it was not received."""
    receipt = receipt if receipt is not None else receipts.receipt_of(sample)
    if receipt is None:
        return None
    return receipt.quantity - taken(sample, receipt.quantity_unit)


def left_text(sample, receipt=None):
    receipt = receipt if receipt is not None else receipts.receipt_of(sample)
    value = left(sample, receipt)
    return quantity_text(value, receipt.quantity_unit) if value is not None else ""


def units_for(receipt):
    """The units an aliquot of a sample received in ``receipt.quantity_unit`` is taken in."""
    like = set(units_like(receipt.quantity_unit))
    return [(unit, label) for unit, label in QUANTITY_UNITS if unit in like]


def take_refusal(sample, receipt=None):
    """Why no aliquot is taken from the sample now, or None."""
    receipt = receipt if receipt is not None else receipts.receipt_of(sample)
    if receipts.disposal_of(sample) is not None:
        return f"Sample {sample.reference} was disposed of."
    if receipt is None:
        return f"Sample {sample.reference} was not received; record its receipt first."
    if receipt.status == ReceiptStatus.PENDING:
        return (
            f"The receipt of sample {sample.reference} awaits quality assessment; aliquots are "
            "taken once it is accepted."
        )
    if receipt.status == ReceiptStatus.REJECTED:
        return f"Sample {sample.reference} was rejected on receipt; no aliquot is taken from it."
    if left(sample, receipt) <= 0:
        return f"Nothing is left of sample {sample.reference} to take an aliquot from."
    return None


def moved_ever(aliquot):
    return AliquotCustody.objects.filter(aliquot_id=aliquot.pk).exists()


def end_refusal(aliquot):
    """Why nothing more is recorded on the aliquot, or None."""
    ending = ending_of(aliquot)
    if ending is not None:
        return f"Aliquot {aliquot.identifier} was {ending.get_kind_display().lower()}."
    return None


def withdraw_refusal(aliquot):
    """Why the aliquot cannot be withdrawn as recorded in error now, or None: it ended, it was
    moved (so it exists), or a storage excursion awaiting review found it (withdrawing it would
    take it out of what the review sees)."""
    from stability.excursions import for_aliquot

    if refusal := end_refusal(aliquot):
        return refusal
    if moved_ever(aliquot):
        return (
            f"Aliquot {aliquot.identifier} was moved, so it exists: record it used up or "
            "dispose of it."
        )
    if waiting := [e for e in for_aliquot(aliquot) if e.awaiting]:
        return (
            f"{waiting[0].identifier} awaits review and found aliquot {aliquot.identifier}: it "
            "is withdrawn only once the excursion is reviewed."
        )
    return None


def disposal_blockers(aliquot, lot=None):
    """Everything that keeps the aliquot from being disposed of now: it ended already; its lot
    is in quarantine or an investigation is open on it; a hold is active on the lot."""
    from quality.models import Lot

    if refusal := end_refusal(aliquot):
        return [refusal]
    lot = lot or Lot.objects.get(pk=aliquot.sample.lot_id)
    return receipts.retest_blockers(lot, "aliquot") + receipts.hold_blockers(lot)


# --- Recording -------------------------------------------------------------------------------


def _quantity(quantity, unit, receipt, sample):
    quantity = Decimal(quantity)
    if not quantity.is_finite() or quantity <= 0:
        raise ValidationError({"quantity": "Enter the quantity taken, more than zero."})
    if unit not in dict(QUANTITY_UNITS) or kind_of(unit) != kind_of(receipt.quantity_unit):
        raise ValidationError(
            {
                "quantity_unit": f"Sample {sample.reference} was received in "
                f"{receipt.quantity_unit}: give the quantity in "
                f"{either([u for u, _ in units_for(receipt)])}."
            }
        )
    if quantity.as_tuple().exponent < -4:
        raise ValidationError({"quantity": "Give the quantity with at most 4 decimals."})
    remaining = left(sample, receipt)
    if convert(quantity, unit, receipt.quantity_unit) > remaining:
        raise ValidationError(
            {
                "quantity": f"Only {quantity_text(remaining, receipt.quantity_unit)} is left of "
                f"sample {sample.reference}."
            }
        )
    return quantity


@transaction.atomic
def take_aliquot(
    *, actor, sample, quantity, quantity_unit, taken_at, purpose, location, container=""
):
    """Record an aliquot taken from a received lot sample into a container of its own and put in
    a storage location in use. Its lot and sample are locked first, so two aliquots taken at
    once never take more than is left and never share a number."""
    require_role(actor, *KEEPERS)
    if not (purpose or "").strip():
        raise ValidationError({"purpose": "Say what the aliquot is for."})
    receipts._lock_account(actor)
    lot, sample = receipts._lock_sample(sample)
    receipt = receipts.receipt_of(sample)
    if refusal := take_refusal(sample, receipt):
        raise ValidationError(refusal)
    quantity = _quantity(quantity, quantity_unit, receipt, sample)
    if taken_at < receipt.received_at:
        raise ValidationError({"taken_at": "An aliquot is not taken before the sample arrived."})
    if taken_at > timezone.now():
        raise ValidationError({"taken_at": "The time taken cannot be in the future."})
    location = receipts._usable_location(location)
    number = (
        SampleAliquot.objects.filter(sample_id=sample.pk).aggregate(last=Max("number"))["last"] or 0
    ) + 1
    aliquot = SampleAliquot(
        sample=sample,
        number=number,
        identifier=f"{sample.reference}-A{number}",
        quantity=quantity,
        quantity_unit=quantity_unit,
        purpose=purpose.strip(),
        container=(container or "").strip(),
        location=location,
        taken_at=taken_at,
        taken_by=actor,
    )
    aliquot.full_clean()
    aliquot.save()
    record_event(
        actor=actor,
        action="aliquot.taken",
        obj=aliquot,
        after={
            **snapshot(aliquot),
            "lot": lot.number,
            "sample": sample.reference,
            "left": plain(left(sample, receipt)),
            "left_unit": receipt.quantity_unit,
        },
        reason=aliquot.purpose,
    )
    return aliquot


def _lock_aliquot(aliquot):
    """Lock the lot, the sample, then the aliquot: the order every writer of a sample takes."""
    lot, sample = receipts._lock_sample(aliquot.sample)
    locked = (
        SampleAliquot.objects.select_for_update(no_key=True)
        .select_related("location")
        .get(pk=aliquot.pk)
    )
    return lot, sample, locked


def _step(actor, lot, sample, aliquot, kind, reason, **fields):
    step = AliquotCustody(
        aliquot=aliquot, kind=kind, reason=reason.strip(), recorded_by=actor, **fields
    )
    step.full_clean()
    step.save()
    record_event(
        actor=actor,
        action=f"aliquot.{kind}",
        obj=step,
        after={
            **snapshot(step),
            "lot": lot.number,
            "sample": sample.reference,
            "aliquot": aliquot.identifier,
        },
        reason=reason,
    )
    return step


@transaction.atomic
def move_aliquot(*, actor, aliquot, to_location, reason):
    """Record that an aliquot was moved to another storage location in use."""
    require_role(actor, *KEEPERS)
    receipts._need_reason(reason)
    receipts._lock_account(actor)
    lot, sample, aliquot = _lock_aliquot(aliquot)
    if refusal := end_refusal(aliquot):
        raise ValidationError(refusal)
    to_location = receipts._usable_location(to_location)
    here = current_location(aliquot)
    if here.pk == to_location.pk:
        raise ValidationError(f"Aliquot {aliquot.identifier} is already in {here.code}.")
    return _step(
        actor,
        lot,
        sample,
        aliquot,
        AliquotCustody.Kind.MOVED,
        reason,
        from_location=here,
        to_location=to_location,
    )


@transaction.atomic
def use_up_aliquot(*, actor, aliquot, reason):
    """Record that an aliquot was used up: in tests, or sent to be tested elsewhere."""
    require_role(actor, *KEEPERS)
    receipts._need_reason(reason)
    receipts._lock_account(actor)
    lot, sample, aliquot = _lock_aliquot(aliquot)
    if refusal := end_refusal(aliquot):
        raise ValidationError(refusal)
    return _step(
        actor,
        lot,
        sample,
        aliquot,
        AliquotCustody.Kind.USED_UP,
        reason,
        from_location=current_location(aliquot),
    )


@transaction.atomic
def dispose_aliquot(*, actor, aliquot, method, reason):
    """Record that an aliquot was disposed of, once nothing may still need it. The lot is locked
    first, as testing, holds and the disposition lock it, so a quarantine, an investigation or a
    hold found here is the one in force."""
    require_role(actor, *KEEPERS)
    receipts._need_reason(reason)
    if not (method or "").strip():
        raise ValidationError({"method": "Say how the aliquot was disposed of."})
    receipts._lock_account(actor)
    lot, sample, aliquot = _lock_aliquot(aliquot)
    if blockers := disposal_blockers(aliquot, lot):
        raise ValidationError(
            f"Aliquot {aliquot.identifier} cannot be disposed of yet: " + " ".join(blockers)
        )
    return _step(
        actor,
        lot,
        sample,
        aliquot,
        AliquotCustody.Kind.DISPOSED,
        reason,
        from_location=current_location(aliquot),
        method=method.strip(),
    )


@transaction.atomic
def withdraw_aliquot(*, actor, aliquot, reason):
    """Withdraw an aliquot recorded in error, before it was moved: its quantity counts as left
    of the sample again. The record stays, marked withdrawn."""
    require_role(actor, *KEEPERS)
    receipts._need_reason(reason)
    receipts._lock_account(actor)
    lot, sample, aliquot = _lock_aliquot(aliquot)
    if refusal := withdraw_refusal(aliquot):
        raise ValidationError(refusal)
    return _step(
        actor,
        lot,
        sample,
        aliquot,
        AliquotCustody.Kind.WITHDRAWN,
        reason,
        from_location=aliquot.location,
    )
