"""One sampling event links the individual samples it created, including any lot sample.

A sampling correction keeps those samples. All counts are from current records, never
from free text, a supplier result, a deviation decision or the number of tests.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F

from catalog.services import _require_reason
from core.audit import record_event, snapshot
from core.services import require_role
from quality.models import Lot, Sample
from quality.services import _collect_locked_sample

from .models import (
    DeviationReview,
    DeviationStatus,
    ReceiptStatus,
    SampleReceipt,
    SampleSource,
    SamplingPurpose,
    SamplingRecord,
)

Kind = SampleSource.Kind
INDIVIDUAL = "Record each individual container sample separately for the marked tests."
FIXED = (
    "A correction keeps the same samples and composite members. "
    "Record additional samples separately."
)
STALE = "The assigned requirements changed. Review the current plan before sampling."
PLAN_CHANGED = (
    "Keep the sampling plan used for the individual samples. "
    "Check the assigned material and stage before continuing."
)
CHANGED = (
    "The individual container requirements changed after sampling. The recorded samples "
    "cannot be reassigned to a different set of marked tests."
)


def check_count(value):
    """Exact integer count in the positive range of the stored field."""
    if type(value) is not int or not 1 <= value <= 2147483647:
        raise ValidationError("Enter a positive whole number of containers.")


def marked(payload):
    return {t["code"] for t in (payload or {}).get("tests", []) if t.get("per_container")}


@dataclass(frozen=True)
class Item:
    """A sample as collected. Composite members are the individual sample references."""

    reference: str
    quantity: Decimal
    storage: str
    identifier: str = ""
    members: tuple = ()

    @property
    def kind(self):
        if self.identifier:
            return Kind.CONTAINER
        return Kind.COMPOSITE if self.members else Kind.LOT


@dataclass
class Coverage:
    """Current sampling facts for a marked lot. Isolated from analytical results."""

    plan: dict
    codes: set
    ordinary: set
    total: int = 0
    individuals: dict = field(default_factory=dict)
    lot_samples: set = field(default_factory=set)
    composites: dict = field(default_factory=dict)
    records: dict = field(default_factory=dict)
    resamples: dict = field(default_factory=dict)
    rejected: set = field(default_factory=set)
    holds: list = field(default_factory=list)

    @property
    def required(self):
        from .services import marked_count

        return marked_count(self.plan, self.total) if self.total else None

    @property
    def shortfall(self):
        return max(0, self.required - len(self.individuals)) if self.total else None

    @property
    def blockers(self):
        reasons = []
        if not self.total:
            reasons.append("Record the lot's container count and the individual samples.")
        elif self.shortfall:
            plural = "" if self.shortfall == 1 else "s"
            reasons.append(
                f"Sample {self.shortfall} more container{plural} for the marked tests. "
                f"The plan requires {self.required} of {self.total} containers."
            )
        for sample, name in self.individuals.items():
            if sample in self.rejected:
                reasons.append(f"Container {name} has a sample rejected on receipt.")
        return reasons


def by_assignment(assignments):
    """One read per table, whatever the number of lots. Only marked lots produce entries."""
    found = {
        lot: Coverage(
            row.payload["sampling_plan"],
            marked(row.payload),
            {
                t["code"]
                for t in row.payload["tests"]
                if t["required"] and not t.get("per_container")
            },
        )
        for lot, row in assignments.items()
        if row and marked(row.payload)
    }
    if not found:
        return {}
    heads = SamplingRecord.objects.filter(
        lot_id__in=found, corrected_by__isnull=True
    ).select_related("deviation_review")
    records = {}
    for head in heads:
        read = found[head.lot_id]
        records[head.pk] = read
        read.total = max(read.total, head.containers_total)
        if head.purpose == SamplingPurpose.RESAMPLE:
            read.resamples[head.sample_id] = head.resample_of_id
        elif head.purpose == SamplingPurpose.LOT:
            read.records[head.sample_id] = head.pk
            read.lot_samples.add(head.sample_id)
    for source in SampleSource.objects.filter(record_id__in=records):
        read = records[source.record_id]
        read.records[source.sample_id] = source.record_id
        if source.kind == Kind.CONTAINER:
            read.individuals[source.sample_id] = source.identifier
        elif source.kind == Kind.COMPOSITE:
            read.composites[source.sample_id] = source.members
        else:
            read.lot_samples.add(source.sample_id)
    for sample, lot, status in Sample.objects.filter(lot_id__in=found).values_list(
        "pk", "lot_id", "receipt__status"
    ):
        read = found[lot]
        if sample not in read.records and sample not in read.resamples:
            read.holds.append("A sample lacks individual sampling provenance.")
        if status == ReceiptStatus.REJECTED:
            read.rejected.add(sample)
        elif status == ReceiptStatus.PENDING:
            read.holds.append("A sample receipt awaits quality assessment.")
    for head in heads:
        read = found[head.lot_id]
        # A rejected standalone sample supplies no evidence. Keep its reported lot total
        # above, and always check a linked event shared by several individual samples.
        if head.sample_id in read.rejected and not head.linked_samples:
            continue
        if head.plan_revision_id != read.plan["revision_id"]:
            read.holds.append("A sampling record uses a different approved plan.")
        if head.deviation:
            review = getattr(head, "deviation_review", None)
            if not review or review.status != DeviationStatus.ACCEPTED:
                read.holds.append("A sampling deviation is not accepted.")
        if (
            head.purpose == SamplingPurpose.RESAMPLE
            and read.individuals.get(head.resample_of_id) != head.container_ids
        ):
            read.holds.append("A resample no longer matches the original container.")
    return found


def coverage(lot):
    from .services import current_assignment

    return by_assignment({lot.pk: current_assignment(lot)}).get(lot.pk)


def current_source(sample):
    return (
        SampleSource.objects.filter(sample=sample, record__corrected_by__isnull=True)
        .select_related("record")
        .first()
    )


def sources(record):
    """The event as typed inputs, for a correction, using reference labels for members."""
    rows = list(record.sources.select_related("sample"))
    refs = {s.sample_id: s.sample.reference for s in rows}
    return [
        Item(
            s.sample.reference,
            s.quantity,
            s.storage,
            s.identifier,
            tuple(refs[m] for m in s.members),
        )
        for s in rows
    ]


def _valid_text(value, limit, optional=False):
    return (
        isinstance(value, str)
        and (optional or bool(value))
        and value == value.strip()
        and len(value) <= limit
        and value.isprintable()
        and "|" not in value
    )


def _validate(items, plan):
    if (
        not isinstance(items, (tuple, list))
        or not items
        or not all(isinstance(item, Item) for item in items)
    ):
        raise ValidationError(INDIVIDUAL)
    containers = {}
    references = set()
    for item in items:
        if not _valid_text(item.reference, 80) or "," in item.reference:
            raise ValidationError(
                "Use a sample reference of up to 80 characters without commas or bars."
            )
        if not _valid_text(item.identifier, 80, optional=True):
            raise ValidationError("Check the container identifier. Use up to 80 characters.")
        if not _valid_text(item.storage, 160):
            raise ValidationError("Enter the place each sample was stored, up to 160 characters.")
        if (
            not isinstance(item.quantity, Decimal)
            or not item.quantity.is_finite()
            or item.quantity <= 0
        ):
            raise ValidationError("Enter each sample quantity as a positive decimal.")
        SampleSource._meta.get_field("quantity").run_validators(item.quantity)
        if item.reference in references:
            raise ValidationError(f"Sample reference {item.reference} is repeated.")
        references.add(item.reference)
        if not isinstance(item.members, (list, tuple)) or not all(
            isinstance(m, str) for m in item.members
        ):
            raise ValidationError("Name the container samples in each composite.")
        if item.identifier:
            key = item.identifier.casefold()
            if item.members or key in containers:
                raise ValidationError("Enter each individual container only once.")
            containers[key] = item.reference
    if not containers:
        raise ValidationError(INDIVIDUAL)
    for item in items:
        if item.kind != Kind.COMPOSITE:
            continue
        limit = plan.get("max_composite")
        if not plan.get("composite_allowed") or not limit:
            raise ValidationError("This plan has no approved composite size.")
        if not 2 <= len(item.members) <= limit:
            raise ValidationError(f"Use 2 to {limit} containers per composite.")
        if len(set(item.members)) != len(item.members) or not set(item.members) <= set(
            containers.values()
        ):
            raise ValidationError(
                "Name distinct container samples from this record for a composite."
            )
    return containers


def _correction(original, items, total, sampled_at):
    from .services import correction_blocker, testing_started

    if blocker := correction_blocker(original):
        raise ValidationError(blocker)
    before = sources(original)
    if not before or [(i.reference, i.kind, i.members) for i in before] != [
        (i.reference, i.kind, i.members) for i in items
    ]:
        raise ValidationError(FIXED)
    if total < original.containers_total:
        raise ValidationError("A correction cannot reduce a recorded container count.")
    if sampled_at != original.sampled_at:
        raise ValidationError("Keep the collection time of the existing samples.")
    if before != items and (
        SampleReceipt.objects.filter(sample__sources__record=original).exists()
        or SamplingRecord.objects.filter(resample_of__sources__record=original).exists()
        or testing_started(original.lot_id)
    ):
        raise ValidationError(
            "Samples have already been received, resampled or tested. Keep their original "
            "sources, amounts and storage. Refer any discrepancy to quality."
        )
    return {s.sample.reference: s.sample for s in original.sources.select_related("sample")}


@transaction.atomic
def record(
    *,
    actor,
    lot,
    items,
    containers_total,
    sampled_at,
    location,
    reason,
    expected_assignment,
    deviation="",
    corrects=None,
):
    """Commit the event, all its samples, any deviation and the audit under the lot lock."""
    from . import services

    require_role(actor, "analyst")
    _require_reason(reason)
    get_user_model().objects.select_for_update(no_key=True).get(pk=actor.pk)
    locked = Lot.objects.select_for_update().get(pk=lot.pk)
    assignment, blocker = services.sampling_preflight(locked)
    if blocker:
        raise ValidationError(blocker)
    if assignment.pk != expected_assignment or not marked(assignment.payload):
        raise ValidationError(STALE)
    check_count(containers_total)
    plan = assignment.payload["sampling_plan"]
    ids = _validate(items, plan)
    items = sorted(
        items, key=lambda item: (item.kind != Kind.CONTAINER, item.kind == Kind.COMPOSITE)
    )
    if not corrects and any(i.kind == Kind.LOT for i in items):
        if not any(
            t["required"] and not t.get("per_container") for t in assignment.payload["tests"]
        ):
            raise ValidationError("Only unmarked tests can use a separate lot sample.")
        if sum(i.kind == Kind.LOT for i in items) > 1:
            raise ValidationError("Record one separate lot sample for unmarked tests.")
    samples = {}
    previous = None
    current = SamplingRecord.objects.filter(lot=locked, corrected_by__isnull=True)
    if corrects is not None:
        previous = (
            SamplingRecord.objects.select_for_update().filter(pk=corrects.pk, lot=locked).first()
        )
        if previous is None:
            raise ValidationError("Correct only a sampling record of this lot.")
        if previous.plan_revision_id != assignment.plan_revision_id:
            raise ValidationError(PLAN_CHANGED)
        samples = _correction(previous, items, containers_total, sampled_at)
        current = current.exclude(pk=previous.pk)
    elif Sample.objects.filter(reference__in=[i.reference for i in items]).exists():
        raise ValidationError("A sample reference already exists.")
    earlier = {
        s.casefold()
        for s in SampleSource.objects.filter(record__in=current, kind=Kind.CONTAINER).values_list(
            "identifier", flat=True
        )
    }
    if earlier.intersection(ids):
        raise ValidationError("A container identifier is already on a current record for this lot.")
    maximum = max([containers_total, *current.values_list("containers_total", flat=True)])
    if len(ids) > containers_total or len(earlier) + len(ids) > maximum:
        raise ValidationError("More distinct containers sampled than the lot contains.")
    required = services.marked_count(plan, maximum)
    if not deviation.strip() and len(earlier) + len(ids) < required:
        raise ValidationError(
            {"deviation": f"Record a deviation. The marked line requires {required} containers."}
        )
    total_quantity = sum(item.quantity for item in items)
    services._check_observation(
        plan_revision=assignment.plan_revision,
        containers_total=maximum,
        containers_sampled=len(earlier) + len(ids),
        quantity=total_quantity,
        quantity_unit=plan["quantity_unit"],
        sampled_at=sampled_at,
        deviation=deviation,
    )
    if not samples:
        for item in items:
            samples[item.reference] = _collect_locked_sample(
                actor=actor,
                lot=locked,
                reference=item.reference,
                collected_at=sampled_at,
                reason=reason,
            )
    else:
        Lot.objects.filter(pk=locked.pk).update(revision=F("revision") + 1)
    first = next(i for i in items if i.identifier)
    event = SamplingRecord(
        lot=locked,
        sample=samples[first.reference],
        linked_samples=len(items),
        assignment=previous.assignment if previous else assignment,
        plan_revision=assignment.plan_revision,
        containers_total=containers_total,
        containers_sampled=len(ids),
        containers_required=required,
        container_ids=", ".join(i.identifier for i in items if i.identifier),
        location=location,
        quantity=total_quantity,
        quantity_unit=plan["quantity_unit"],
        sampled_at=sampled_at,
        sampled_by_id=previous.sampled_by_id if previous else actor.pk,
        recorded_by=actor,
        deviation=deviation,
        reason=reason,
        corrects=previous,
    )
    event.full_clean()
    event.save()
    linked = [
        SampleSource(
            record=event,
            sample=samples[i.reference],
            kind=i.kind,
            identifier=i.identifier,
            members=[samples[m].pk for m in i.members],
            quantity=i.quantity,
            storage=i.storage,
        )
        for i in items
    ]
    SampleSource.objects.bulk_create(linked)
    if event.deviation:
        DeviationReview.objects.create(record=event)
    record_event(
        actor=actor,
        action="sampling.corrected" if previous else "sampling.recorded",
        obj=event,
        reason=reason,
        before=snapshot(previous) if previous else {},
        after={**snapshot(event), "sources": [snapshot(s) for s in linked]},
    )
    return event
