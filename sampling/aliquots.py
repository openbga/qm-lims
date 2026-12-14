"""Aliquots of lot samples: portions of a received sample, each in a container of its own.

An analyst or a quality person takes an aliquot from a lot sample whose receipt is accepted and
that was not disposed of: how much was taken, in a unit of the same kind as the quantity
received (mass, volume or items, converted exactly), when, what it is for, the container and the
storage location it was put in. It is identified by the sample's reference and "-A" with its
number. An aliquot is also taken from a stored aliquot of the sample, in a unit of the aliquot's
kind, no earlier than that aliquot was taken; it is identified by that aliquot's identifier and
"-A" with its number among the aliquots taken from it, so the identifier shows the lineage.
Aliquots never take more than is left of what they are taken from: of the sample, the quantity
received less the aliquots taken from it directly and the quantities its tests used from it
directly; of an aliquot, its quantity less the aliquots taken from it and what tests used from
it; those withdrawn as recorded in error left out. Testing
records what each test used (``analytical.sample_use``) and is read only through
``settings.SAMPLING_TESTING`` (``uses``); it learns what it may take from (``sources``) and locks
it (``lock_source``) through ``config.integrations.SampleMaterial``.

An aliquot is moved between storage locations and ends once: used up (in tests, or sent to be
tested elsewhere), disposed of, or withdrawn as recorded in error before it was moved and while
no storage excursion awaiting review found it. Its disposal is kept back as a sample's is: while
the lot is in quarantine or an investigation is open on it (its tests may be repeated on the same
material) and while a hold is active on it. Being used up is a fact and is recorded at any time.
An aliquot a test used, or another aliquot was taken from, is not withdrawn while that use or
that aliquot stands.
Every step is append-only; the database refuses any other change (migration
``sampling.0007``).
"""

from dataclasses import dataclass
from datetime import datetime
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
from laboratory.stock import (
    convert,
    either,
    kind_of,
    portion_refusal,
    portion_units,
    quantity_text,
    units_like,
)

from . import receipts
from .models import ALIQUOT_IDENTIFIER_MAX, AliquotCustody, ReceiptStatus, SampleAliquot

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


def in_lineage(found):
    """The aliquots of one sample in the order of their lineage: each aliquot taken from the
    sample by its number, followed by the aliquots taken from it, by theirs."""
    by_pk = {item.pk: item for item in found}

    def path(item):
        steps = []
        while item is not None:
            steps.append(item.number)
            item = by_pk.get(item.parent_id)
        return steps[::-1]

    return sorted(found, key=path)


def of_sample(sample):
    """Every aliquot of the sample, those taken from its aliquots included, annotated as
    ``with_state`` does, in the order of their lineage."""
    return in_lineage(
        list(
            with_state(SampleAliquot.objects.filter(sample_id=sample.pk)).select_related("taken_by")
        )
    )


def taken_from(aliquot):
    """The aliquots taken from the aliquot, annotated as ``with_state`` does, by number."""
    return list(
        with_state(SampleAliquot.objects.filter(parent_id=aliquot.pk))
        .select_related("taken_by")
        .order_by("number")
    )


def _taken(rows, unit):
    total = Decimal(0)
    for quantity, quantity_unit in rows:
        total += convert(quantity, quantity_unit, unit)
    return total


def _standing(queryset):
    return queryset.exclude(custody__kind=AliquotCustody.Kind.WITHDRAWN)


def taken(sample, unit):
    """The quantity taken from the sample itself in aliquots not withdrawn, in ``unit``,
    exactly. Aliquots taken from its aliquots come out of those aliquots, not out of it."""
    return _taken(
        _standing(
            SampleAliquot.objects.filter(sample_id=sample.pk, parent__isnull=True)
        ).values_list("quantity", "quantity_unit"),
        unit,
    )


def taken_out_of(aliquot, unit=None):
    """The quantity taken from the aliquot in aliquots not withdrawn, in ``unit`` (the
    aliquot's own by default), exactly."""
    return _taken(
        _standing(SampleAliquot.objects.filter(parent_id=aliquot.pk)).values_list(
            "quantity", "quantity_unit"
        ),
        unit or aliquot.quantity_unit,
    )


def uses(sample):
    """What the tests of the sample used from it and from its aliquots, withdrawn uses included
    (each with ``aliquot_id``, ``quantity``, ``unit`` and ``withdrawn``), as testing reports them
    (``uses`` of settings.SAMPLING_TESTING); none from a testing module without that door."""
    found = getattr(receipts._testing(), "uses", None)
    return list(found(sample)) if found is not None else []


def _used(rows, unit, aliquot_id=None):
    """The quantity the uses not withdrawn took from the sample itself (``aliquot_id`` None) or
    from one aliquot, in ``unit``, exactly."""
    total = Decimal(0)
    for row in rows:
        if not row.withdrawn and row.aliquot_id == aliquot_id:
            total += convert(row.quantity, row.unit, unit)
    return total


def left(sample, receipt=None, rows=None):
    """What is left of the sample after its aliquots and what its tests used from it directly,
    in the unit it was received in, or None when it was not received."""
    receipt = receipt if receipt is not None else receipts.receipt_of(sample)
    if receipt is None:
        return None
    rows = uses(sample) if rows is None else rows
    return (
        receipt.quantity - taken(sample, receipt.quantity_unit) - _used(rows, receipt.quantity_unit)
    )


def aliquot_left(aliquot, rows=None, found=None):
    """What is left of the aliquot after the aliquots taken from it and what tests used from it,
    in the unit it was taken in. ``found``, the sample's aliquots as ``of_sample`` reads them,
    saves reading the aliquots taken from it again."""
    rows = uses(aliquot.sample) if rows is None else rows
    if found is None:
        out = taken_out_of(aliquot)
    else:
        out = _taken(
            (
                (item.quantity, item.quantity_unit)
                for item in found
                if item.parent_id == aliquot.pk and item.handling != State.WITHDRAWN
            ),
            aliquot.quantity_unit,
        )
    return aliquot.quantity - out - _used(rows, aliquot.quantity_unit, aliquot.pk)


def aliquot_left_text(aliquot, rows=None):
    return quantity_text(aliquot_left(aliquot, rows), aliquot.quantity_unit)


def left_text(sample, receipt=None, rows=None):
    receipt = receipt if receipt is not None else receipts.receipt_of(sample)
    value = left(sample, receipt, rows)
    return quantity_text(value, receipt.quantity_unit) if value is not None else ""


def units_of_kind(counted_in):
    """The units of the kind of ``counted_in`` (mass, volume or items): those an aliquot of
    something counted in it is taken in."""
    like = set(units_like(counted_in))
    return [(unit, label) for unit, label in QUANTITY_UNITS if unit in like]


def units_for(receipt):
    """The units an aliquot of a sample received in ``receipt.quantity_unit`` is taken in."""
    return units_of_kind(receipt.quantity_unit)


def identifier_of(parent, number):
    """The identifier of the aliquot numbered ``number`` among those taken from ``parent``."""
    return f"{parent.identifier}-A{number}"


def take_from_refusal(parent, rows=None):
    """Why no aliquot is taken from the aliquot ``parent`` now, or None."""
    if refusal := end_refusal(parent):
        return refusal
    if aliquot_left(parent, rows) <= 0:
        return f"Nothing is left of aliquot {parent.identifier} to take an aliquot from."
    if len(identifier_of(parent, 99)) > ALIQUOT_IDENTIFIER_MAX:
        return (
            f"An aliquot of {parent.identifier} would have an identifier longer than "
            f"{ALIQUOT_IDENTIFIER_MAX} characters: take it from the aliquot this one was taken "
            "from, or from the sample."
        )
    return None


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
    """An ending, move, current preparation, use by a test, child aliquot or storage excursion
    awaiting review prevents withdrawal. A withdrawn entry remains in the history."""
    from stability.excursions import for_aliquot

    if refusal := end_refusal(aliquot):
        return refusal
    if moved_ever(aliquot):
        return (
            f"Aliquot {aliquot.identifier} was moved, so it exists: record it used up or "
            "dispose of it."
        )
    if aliquot.preparations.filter(corrected_by__isnull=True, withdrawn=False).exists():
        return (
            f"Aliquot {aliquot.identifier} has a preparation record. "
            "Only withdraw a preparation if it was recorded in error."
        )
    rows = uses(aliquot.sample)
    if standing := [r for r in rows if r.aliquot_id == aliquot.pk and not r.withdrawn]:
        return (
            f"{standing[0].test_label} used aliquot {aliquot.identifier}, so it exists: record "
            "it used up or dispose of it."
        )
    child = _standing(SampleAliquot.objects.filter(parent_id=aliquot.pk)).order_by("number")
    if child := child.first():
        return (
            f"Aliquot {child.identifier} was taken from aliquot {aliquot.identifier}, so it "
            "exists: record it used up or dispose of it."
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


# --- What a test takes its portion from ------------------------------------------------------


@dataclass(frozen=True)
class Source:
    """What a test of a lot sample takes its portion from: the sample itself or one of its
    aliquots, with what is left of it and why nothing is taken from it now, if so."""

    key: str  # "sample" or "aliquot-<id>": the form's choice
    sample_id: int
    aliquot_id: int | None
    identifier: str
    unit: str  # the unit it is counted in; "" for a sample not received
    left: Decimal | None  # None for a sample not received: nothing is deducted from it
    since: datetime  # nothing was used from it before
    since_words: str
    ended: str  # "Used up" for an aliquot recorded used up, otherwise ""
    refusal: str | None

    @property
    def label(self):
        what = f"Aliquot {self.identifier}" if self.aliquot_id else f"Sample {self.identifier}"
        if self.ended:
            what += f" ({self.ended.lower()})"
        if self.left is None:
            return f"{what} · quantity received not recorded"
        return f"{what} · {quantity_text(self.left, self.unit)} left"

    @property
    def left_text(self):
        return quantity_text(self.left, self.unit) if self.left is not None else ""

    def units(self):
        """The units a portion of it is given in: of the kind it is counted in, or any."""
        return portion_units(self.unit)

    def quantity_refusal(self, quantity, unit):
        """{field: message} when ``quantity`` in ``unit`` cannot be taken from it, else {}."""
        return portion_refusal(self.identifier, self.unit, self.left, quantity, unit)


def _sample_source(sample, receipt, rows):
    refusal = None
    if receipts.disposal_of(sample) is not None:
        refusal = f"Sample {sample.reference} was disposed of."
    elif receipt is not None and receipt.status != ReceiptStatus.ACCEPTED:
        refusal = f"The receipt of sample {sample.reference} is not accepted."
    value = left(sample, receipt, rows) if receipt is not None else None
    if refusal is None and value is not None and value <= 0:
        refusal = f"Nothing is left of sample {sample.reference}."
    return Source(
        key="sample",
        sample_id=sample.pk,
        aliquot_id=None,
        identifier=sample.reference,
        unit=receipt.quantity_unit if receipt is not None else "",
        left=value,
        since=receipt.received_at if receipt is not None else sample.collected_at,
        since_words="the sample was received" if receipt is not None else "the sample was taken",
        ended="",
        refusal=refusal,
    )


def _aliquot_source(aliquot, kind, rows, found=None):
    value = aliquot_left(aliquot, rows, found)
    refusal = None
    if kind in (State.DISPOSED, State.WITHDRAWN):
        refusal = f"Aliquot {aliquot.identifier} was {State.LABELS[kind][0].lower()}."
    elif value <= 0:
        refusal = f"Nothing is left of aliquot {aliquot.identifier}."
    return Source(
        key=f"aliquot-{aliquot.pk}",
        sample_id=aliquot.sample_id,
        aliquot_id=aliquot.pk,
        identifier=aliquot.identifier,
        unit=aliquot.quantity_unit,
        left=value,
        since=aliquot.taken_at,
        since_words="the aliquot was taken",
        ended=State.LABELS[kind][0] if kind == State.USED_UP else "",
        refusal=refusal,
    )


def sources(sample):
    """What a test of the sample may take its portion from now: the sample, then each aliquot
    not disposed of or withdrawn (one used up may still have a use to record), each with why
    nothing is taken from it, if so."""
    receipt = receipts.receipt_of(sample)
    rows = uses(sample)
    found = [_sample_source(sample, receipt, rows)]
    every = of_sample(sample)
    for aliquot in every:
        if aliquot.handling not in (State.DISPOSED, State.WITHDRAWN):
            found.append(_aliquot_source(aliquot, aliquot.handling, rows, every))
    return found


def lock_source(sample, aliquot_id=None):
    """Lock the sample (after its lot) and the aliquot named, and return what is left of the
    one a portion is taken from, read under those locks. Aliquots are taken and withdrawn under
    the same locks, so what is left cannot change before the caller's transaction ends."""
    _, sample = receipts._lock_sample(sample)
    rows = uses(sample)
    if aliquot_id is None:
        return _sample_source(sample, receipts.receipt_of(sample), rows)
    aliquot = (
        SampleAliquot.objects.select_for_update(no_key=True)
        .filter(pk=aliquot_id, sample_id=sample.pk)
        .first()
    )
    if aliquot is None:
        raise ValidationError(
            {"source": f"Choose sample {sample.reference} or one of its aliquots."}
        )
    return _aliquot_source(aliquot, state(aliquot), rows)


# --- Recording -------------------------------------------------------------------------------


def _quantity(quantity, unit, *, counted_in, what, verb, remaining):
    """``quantity`` in ``unit`` checked against what it is taken from: ``what`` (for example
    "sample S-1"), which ``verb`` (received or taken) in ``counted_in``, and of which
    ``remaining`` is left."""
    quantity = Decimal(quantity)
    if not quantity.is_finite() or quantity <= 0:
        raise ValidationError({"quantity": "Enter the quantity taken, more than zero."})
    if unit not in dict(QUANTITY_UNITS) or kind_of(unit) != kind_of(counted_in):
        units = [u for u, _ in units_of_kind(counted_in)]
        raise ValidationError(
            {
                "quantity_unit": f"{what[:1].upper()}{what[1:]} was {verb} in {counted_in}: "
                f"give the quantity in {either(units)}."
            }
        )
    if quantity.as_tuple().exponent < -4:
        raise ValidationError({"quantity": "Give the quantity with at most 4 decimals."})
    if convert(quantity, unit, counted_in) > remaining:
        raise ValidationError(
            {"quantity": f"Only {quantity_text(remaining, counted_in)} is left of {what}."}
        )
    return quantity


@transaction.atomic
def take_aliquot(
    *,
    actor,
    quantity,
    quantity_unit,
    taken_at,
    purpose,
    location,
    container="",
    sample=None,
    parent=None,
):
    """Record an aliquot taken from a received lot sample, or from a stored aliquot of it
    (``parent``), into a container of its own and put in a storage location in use. Its lot and
    sample are locked first, then the aliquot it is taken from, so two aliquots taken at once
    never take more than is left and never share a number."""
    require_role(actor, *KEEPERS)
    if (sample is None) == (parent is None):
        raise ValueError("Take an aliquot from a sample or from an aliquot.")
    if not (purpose or "").strip():
        raise ValidationError({"purpose": "Say what the aliquot is for."})
    receipts._lock_account(actor)
    if parent is not None:
        lot, sample, parent = _lock_aliquot(parent)
    else:
        lot, sample = receipts._lock_sample(sample)
    receipt = receipts.receipt_of(sample)
    if parent is None:
        if refusal := take_refusal(sample, receipt):
            raise ValidationError(refusal)
        quantity = _quantity(
            quantity,
            quantity_unit,
            counted_in=receipt.quantity_unit,
            what=f"sample {sample.reference}",
            verb="received",
            remaining=left(sample, receipt),
        )
        if taken_at < receipt.received_at:
            raise ValidationError(
                {"taken_at": "An aliquot is not taken before the sample arrived."}
            )
        siblings = SampleAliquot.objects.filter(sample_id=sample.pk, parent__isnull=True)
    else:
        rows = uses(sample)
        if refusal := take_from_refusal(parent, rows):
            raise ValidationError(refusal)
        quantity = _quantity(
            quantity,
            quantity_unit,
            counted_in=parent.quantity_unit,
            what=f"aliquot {parent.identifier}",
            verb="taken",
            remaining=aliquot_left(parent, rows),
        )
        # The form gives the time to the minute: within the minute the aliquot was taken is
        # not before it.
        if taken_at < parent.taken_at.replace(second=0, microsecond=0):
            raise ValidationError(
                {
                    "taken_at": f"An aliquot is not taken before aliquot {parent.identifier} "
                    "was taken."
                }
            )
        siblings = SampleAliquot.objects.filter(parent_id=parent.pk)
    if taken_at > timezone.now():
        raise ValidationError({"taken_at": "The time taken cannot be in the future."})
    location = receipts._usable_location(location)
    number = (siblings.aggregate(last=Max("number"))["last"] or 0) + 1

    def named(number):
        return identifier_of(parent, number) if parent else f"{sample.reference}-A{number}"

    # Sample references are typed, so an identifier may already name an aliquot of another
    # sample (aliquot A1 of sample "X-A1" and aliquot A1 of aliquot "X-A1" are both "X-A1-A1"):
    # the number goes on to the next free one rather than block the sample or the aliquot.
    while SampleAliquot.objects.filter(identifier=named(number)).exists():
        number += 1
    if len(named(number)) > ALIQUOT_IDENTIFIER_MAX:
        raise ValidationError(
            f"The aliquot's identifier would be longer than {ALIQUOT_IDENTIFIER_MAX} characters."
        )
    aliquot = SampleAliquot(
        sample=sample,
        parent=parent,
        number=number,
        identifier=named(number),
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
    if parent is None:
        remaining = {"left": plain(left(sample, receipt)), "left_unit": receipt.quantity_unit}
    else:
        remaining = {
            "taken_from": parent.identifier,
            "left": plain(aliquot_left(parent)),
            "left_unit": parent.quantity_unit,
        }
    record_event(
        actor=actor,
        action="aliquot.taken",
        obj=aliquot,
        after={**snapshot(aliquot), "lot": lot.number, "sample": sample.reference, **remaining},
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
    of the sample, or of the aliquot it was taken from, again. The record stays, marked
    withdrawn."""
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
