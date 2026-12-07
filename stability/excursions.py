"""What a storage excursion may have affected, read from the custody records.

Read-only, shared by the services, which call it under the excursion's lock, by the gates and by
the pages. An excursion runs from when it began to when it ended, or to now while it goes on.
A sample counts as held at the location during it when one of its stays there overlaps it:

- a lot sample stays where it was received from the time received, then where each move took it
  from the time the move was recorded, until its disposal was recorded; a sample rejected on
  receipt answers for nothing in its lot's testing and is left out;
- an aliquot of a lot sample stays where it was put from the time it was taken, then where each
  move took it, until it was used up or disposed of; an aliquot withdrawn as recorded in error
  never existed and is left out;
- a reserve sample stays where it was placed from the start of the day it was retained, then
  where each move took it, until its disposal; a reserve recorded with its place as text only is
  found from its first move into the register;
- for a location whose equipment is a stability chamber: the studies with pulls stored in that
  chamber that were not closed before it began and had started by the day it ended, and of
  those studies the pulls of the same storage conditions that were not missed or accepted
  before it began, and that are held in the chamber (the chamber recorded with the pull is where
  the pulled material is held until it is accepted) or had not been pulled before the day it
  began. A study with no pull recorded in the chamber yet is not found.

Moves are dated when they were recorded, so a move recorded late counts from then.
"""

import datetime
import hashlib
from dataclasses import dataclass, field

from django.utils import timezone

from .models import Pull, ReserveCustody, ReserveSample, StorageExcursion

SCHEMA = "stability.storage-excursion/1"
AWAITING = StorageExcursion.State.AWAITING


@dataclass(frozen=True)
class Stay:
    location_id: int
    start: datetime.datetime
    end: datetime.datetime | None  # None: still there

    def overlaps(self, start, end):
        return (end is None or self.start < end) and (self.end is None or self.end > start)


@dataclass
class Held:
    """The records an excursion found: (record, stay) pairs, and the studies with their pulls."""

    samples: list = field(default_factory=list)
    aliquots: list = field(default_factory=list)
    reserves: list = field(default_factory=list)
    studies: list = field(default_factory=list)  # (study, [pulls])

    @property
    def pulls(self):
        return [pull for _, pulls in self.studies for pull in pulls]

    @property
    def count(self):
        return len(self.samples) + len(self.aliquots) + len(self.reserves) + len(self.studies)

    def token(self):
        """A fingerprint of the records found, carried by a signing page so that the signature
        is refused when they changed since the page was opened."""
        keys = sorted(
            [f"s{sample.pk}" for sample, _ in self.samples]
            + [f"a{aliquot.pk}" for aliquot, _ in self.aliquots]
            + [f"r{reserve.pk}" for reserve, _ in self.reserves]
            + [f"t{study.pk}" for study, _ in self.studies]
            + [f"p{pull.pk}" for pull in self.pulls]
        )
        return hashlib.sha256(",".join(keys).encode()).hexdigest()[:32]


def window(excursion):
    """[start, end) of the excursion; the end is None while it goes on."""
    return excursion.started_at, excursion.ended_at


def _day_start(day):
    return datetime.datetime.combine(day, datetime.time.min, timezone.get_current_timezone())


# --- Lot samples -----------------------------------------------------------------------------


def sample_stays(sample_ids):
    """{sample id: [Stay]} from the receipt, moves and disposal of each received sample that was
    not rejected on receipt."""
    from sampling.models import ReceiptStatus, SampleCustody, SampleReceipt

    receipts = SampleReceipt.objects.filter(sample_id__in=sample_ids).exclude(
        status=ReceiptStatus.REJECTED
    )
    current = {r.sample_id: (r.location_id, r.received_at) for r in receipts}
    stays = {pk: [] for pk in current}
    steps = SampleCustody.objects.filter(sample_id__in=list(current)).order_by(
        "sample_id", "recorded_at", "pk"
    )
    for step in steps:
        here = current.get(step.sample_id)
        if here is None:
            continue
        stays[step.sample_id].append(Stay(here[0], here[1], step.recorded_at))
        if step.kind == SampleCustody.Kind.MOVED:
            current[step.sample_id] = (step.to_location_id, step.recorded_at)
        else:
            current[step.sample_id] = None
    for pk, here in current.items():
        if here is not None:
            stays[pk].append(Stay(here[0], here[1], None))
    return stays


def _samples_at(location_id, start, end, only=None):
    """Ids of the lot samples received at, or moved to, the location before ``end`` (None: now)
    and not disposed of before ``start``: the only ones that can have been there between."""
    from sampling.models import SampleCustody, SampleReceipt

    received = SampleReceipt.objects.filter(location_id=location_id)
    moved = SampleCustody.objects.filter(to_location_id=location_id, kind=SampleCustody.Kind.MOVED)
    if end is not None:
        received = received.filter(received_at__lt=end)
        moved = moved.filter(recorded_at__lt=end)
    if only is not None:
        received = received.filter(sample_id__in=only)
        moved = moved.filter(sample_id__in=only)
    gone = SampleCustody.objects.filter(
        kind=SampleCustody.Kind.DISPOSED, recorded_at__lte=start
    ).values("sample_id")
    return set(received.exclude(sample_id__in=gone).values_list("sample_id", flat=True)) | set(
        moved.exclude(sample_id__in=gone).values_list("sample_id", flat=True)
    )


def held_samples(excursion, only=None):
    """[(sample, stay)] of the lot samples held at the location during the excursion; ``only``
    limits the search to these sample ids."""
    from quality.models import Sample

    start, end = window(excursion)
    ids = _samples_at(excursion.location_id, start, end, only)
    if not ids:
        return []
    found = {}
    for pk, stays in sample_stays(ids).items():
        for stay in stays:
            if stay.location_id == excursion.location_id and stay.overlaps(start, end):
                found.setdefault(pk, stay)
    samples = Sample.objects.filter(pk__in=found).select_related("lot").order_by("reference")
    return [(sample, found[sample.pk]) for sample in samples]


# --- Aliquots of lot samples -----------------------------------------------------------------


def aliquot_stays(aliquot_ids):
    """{aliquot id: [Stay]} from where each aliquot was put when taken, its moves and how it
    ended; an aliquot withdrawn as recorded in error has none."""
    from sampling.models import AliquotCustody, SampleAliquot

    aliquots = SampleAliquot.objects.filter(pk__in=aliquot_ids).exclude(
        custody__kind=AliquotCustody.Kind.WITHDRAWN
    )
    current = {a.pk: (a.location_id, a.taken_at) for a in aliquots}
    stays = {pk: [] for pk in current}
    steps = AliquotCustody.objects.filter(aliquot_id__in=list(current)).order_by(
        "aliquot_id", "recorded_at", "pk"
    )
    for step in steps:
        here = current.get(step.aliquot_id)
        if here is None:
            continue
        stays[step.aliquot_id].append(Stay(here[0], here[1], step.recorded_at))
        if step.kind == AliquotCustody.Kind.MOVED:
            current[step.aliquot_id] = (step.to_location_id, step.recorded_at)
        else:
            current[step.aliquot_id] = None
    for pk, here in current.items():
        if here is not None:
            stays[pk].append(Stay(here[0], here[1], None))
    return stays


def _aliquots_at(location_id, start, end, only=None):
    """Ids of the aliquots put in, or moved to, the location before ``end`` (None: now) and not
    ended before ``start``."""
    from sampling.models import AliquotCustody, SampleAliquot

    put = SampleAliquot.objects.filter(location_id=location_id)
    moved = AliquotCustody.objects.filter(
        to_location_id=location_id, kind=AliquotCustody.Kind.MOVED
    )
    if end is not None:
        put = put.filter(taken_at__lt=end)
        moved = moved.filter(recorded_at__lt=end)
    if only is not None:
        put = put.filter(pk__in=only)
        moved = moved.filter(aliquot_id__in=only)
    gone = (
        AliquotCustody.objects.exclude(kind=AliquotCustody.Kind.MOVED)
        .filter(recorded_at__lte=start)
        .values("aliquot_id")
    )
    return set(put.exclude(pk__in=gone).values_list("pk", flat=True)) | set(
        moved.exclude(aliquot_id__in=gone).values_list("aliquot_id", flat=True)
    )


def held_aliquots(excursion, only=None):
    """[(aliquot, stay)] of the aliquots of lot samples held at the location during the
    excursion; ``only`` limits the search to these aliquot ids."""
    from sampling.models import SampleAliquot

    start, end = window(excursion)
    ids = _aliquots_at(excursion.location_id, start, end, only)
    if not ids:
        return []
    found = {}
    for pk, stays in aliquot_stays(ids).items():
        for stay in stays:
            if stay.location_id == excursion.location_id and stay.overlaps(start, end):
                found.setdefault(pk, stay)
    aliquots = (
        SampleAliquot.objects.filter(pk__in=found)
        .select_related("sample", "sample__lot")
        .order_by("identifier")
    )
    return [(aliquot, found[aliquot.pk]) for aliquot in aliquots]


# --- Reserve samples -------------------------------------------------------------------------


def reserve_stays(reserves):
    """{reserve id: [Stay]} from where each reserve was placed, its moves and its disposal. A
    reserve recorded with its place as text has no stay in the register before its first move."""
    current = {
        r.pk: (r.location_id, _day_start(r.retained_on)) if r.location_id else None
        for r in reserves
    }
    stays = {pk: [] for pk in current}
    ended = {r.pk: r.disposed_at for r in reserves}
    moves = ReserveCustody.objects.filter(
        reserve_id__in=list(current), kind=ReserveCustody.Kind.MOVED
    ).order_by("reserve_id", "recorded_at", "pk")
    for move in moves:
        if (here := current[move.reserve_id]) is not None:
            stays[move.reserve_id].append(Stay(here[0], here[1], move.recorded_at))
        current[move.reserve_id] = (move.to_location_id, move.recorded_at)
    for pk, here in current.items():
        if here is not None:
            stays[pk].append(Stay(here[0], here[1], ended[pk]))
    return stays


def held_reserves(excursion, only=None):
    """[(reserve, stay)] of the reserve samples held at the location during the excursion."""
    start, end = window(excursion)
    location_id = excursion.location_id
    moved = ReserveCustody.objects.filter(
        to_location_id=location_id, kind=ReserveCustody.Kind.MOVED
    )
    placed = ReserveSample.objects.filter(location_id=location_id)
    if end is not None:
        moved = moved.filter(recorded_at__lt=end)
        placed = placed.filter(retained_on__lte=timezone.localdate(end))
    # Placed there, or moved there, before it ended; not disposed of before it began.
    reserves = (placed | ReserveSample.objects.filter(pk__in=moved.values("reserve_id"))).exclude(
        disposed_at__lte=start
    )
    if only is not None:
        reserves = reserves.filter(pk__in=only)
    reserves = list(reserves.select_related("lot").order_by("identifier"))
    found = []
    stays = reserve_stays(reserves)
    for reserve in reserves:
        for stay in stays.get(reserve.pk, []):
            if stay.location_id == location_id and stay.overlaps(start, end):
                found.append((reserve, stay))
                break
    return found


# --- Stability studies and pulls -------------------------------------------------------------


def stored_studies(excursion):
    """[(study, [pulls])] stored in the location's chamber during the excursion."""
    chamber_id = excursion.location.equipment_id
    if chamber_id is None:
        return []
    start, end = window(excursion)
    stored = (
        Pull.objects.filter(chamber_id=chamber_id)
        .exclude(study__closed_at__lt=start)
        .select_related("timepoint")
    )
    if end is not None:
        stored = stored.exclude(study__start_date__gt=timezone.localdate(end))
    conditions = {}
    for pull in stored:
        conditions.setdefault(pull.study_id, set()).add(pull.timepoint.condition_id)
    if not conditions:
        return []
    began = timezone.localdate(start)
    pulls = {}
    candidates = (
        Pull.objects.filter(study_id__in=conditions)
        .exclude(state=Pull.State.MISSED)
        .exclude(accepted_at__lt=start)
        .select_related("study", "timepoint", "timepoint__condition")
        .order_by("study_id", "due_date", "pk")
    )
    for pull in candidates:
        if pull.timepoint.condition_id not in conditions[pull.study_id]:
            continue
        if pull.chamber_id is None:
            if pull.pulled_on is not None and pull.pulled_on < began:
                continue
        elif pull.chamber_id != chamber_id:
            continue
        pulls.setdefault(pull.study_id, []).append(pull)
    from .models import Study

    studies = Study.objects.filter(pk__in=conditions).order_by("identifier")
    return [(study, pulls.get(study.pk, [])) for study in studies]


def held(excursion):
    """Everything the excursion found."""
    return Held(
        samples=held_samples(excursion),
        aliquots=held_aliquots(excursion),
        reserves=held_reserves(excursion),
        studies=stored_studies(excursion),
    )


# --- Frozen evidence -------------------------------------------------------------------------


def pull_identifier(pull):
    """A pull as its page names it."""
    return f"{pull.study.identifier}-P{pull.pk}"


def _iso(moment):
    return moment.isoformat() if moment else None


def frozen(excursion, found, assessment=None):
    """The excursion and what it found, as the conclusion keeps them."""
    location = excursion.location
    return {
        "schema": SCHEMA,
        "location": {
            "code": location.code,
            "name": location.name,
            "condition": location.condition,
            "equipment": location.equipment.asset_id if location.equipment_id else None,
        },
        "began": _iso(excursion.started_at),
        "ended": _iso(excursion.ended_at),
        "parameter": excursion.parameter,
        "reading": excursion.reading,
        "monitoring": {
            "system": excursion.monitoring_system,
            "reference": excursion.monitoring_reference,
            "link": excursion.monitoring_url,
        },
        "assessment": assessment.label if assessment is not None else None,
        "lot_samples": [
            {
                "sample": sample.reference,
                "lot": sample.lot.number,
                "from": _iso(stay.start),
                "until": _iso(stay.end),
            }
            for sample, stay in found.samples
        ],
        # Added with aliquots: evidence frozen before has no such key, and is read as none.
        "aliquots": [
            {
                "aliquot": aliquot.identifier,
                "sample": aliquot.sample.reference,
                "lot": aliquot.sample.lot.number,
                "from": _iso(stay.start),
                "until": _iso(stay.end),
            }
            for aliquot, stay in found.aliquots
        ],
        "reserves": [
            {
                "reserve": reserve.identifier,
                "lot": reserve.lot.number,
                "from": _iso(stay.start),
                "until": _iso(stay.end),
            }
            for reserve, stay in found.reserves
        ],
        "studies": [
            {
                "study": study.identifier,
                "pulls": [{"pull": pull_identifier(pull), "label": pull.label} for pull in pulls],
            }
            for study, pulls in found.studies
        ],
    }


# --- What waits for a review -----------------------------------------------------------------


def awaiting():
    return StorageExcursion.objects.filter(state=AWAITING).select_related("location")


def lot_blockers(lot):
    """Messages for the excursions awaiting review that held one of the lot's samples or one of
    their aliquots."""
    pending = list(awaiting())
    if not pending:
        return []
    from quality.models import Sample
    from sampling.models import SampleAliquot

    ids = list(Sample.objects.filter(lot_id=lot.pk).values_list("pk", flat=True))
    if not ids:
        return []
    aliquot_ids = list(SampleAliquot.objects.filter(sample_id__in=ids).values_list("pk", flat=True))
    messages = []
    for excursion in pending:
        for sample, _ in held_samples(excursion, only=ids):
            messages.append(
                f"{excursion.identifier} at {excursion.location.code} awaits review: it held "
                f"sample {sample.reference}."
            )
        if aliquot_ids:
            for aliquot, _ in held_aliquots(excursion, only=aliquot_ids):
                messages.append(
                    f"{excursion.identifier} at {excursion.location.code} awaits review: it held "
                    f"aliquot {aliquot.identifier}."
                )
    return messages


def pull_blockers(pull):
    """Messages for the excursions awaiting review that affect the pull."""
    messages = []
    for excursion in awaiting().filter(location__equipment__isnull=False):
        if any(p.pk == pull.pk for p in held_pulls(excursion)):
            messages.append(
                f"{excursion.identifier} at {excursion.location.code} awaits review: the pull "
                "was stored in its chamber."
            )
    return messages


def held_pulls(excursion):
    return [pull for _, pulls in stored_studies(excursion) for pull in pulls]


# --- On the records' pages -------------------------------------------------------------------


def _touching(stays, queryset):
    locations = {stay.location_id for stay in stays}
    if not locations:
        return []
    found = []
    for excursion in queryset.filter(location_id__in=locations).select_related("location"):
        start, end = window(excursion)
        if any(s.location_id == excursion.location_id and s.overlaps(start, end) for s in stays):
            found.append(excursion)
    return found


def _shown():
    return StorageExcursion.objects.exclude(state=StorageExcursion.State.WITHDRAWN)


def for_sample(sample):
    """The excursions, not withdrawn, at a location while the lot sample was held there."""
    return _touching(sample_stays([sample.pk]).get(sample.pk, []), _shown())


def for_aliquot(aliquot):
    """The excursions, not withdrawn, at a location while the aliquot was held there."""
    return _touching(aliquot_stays([aliquot.pk]).get(aliquot.pk, []), _shown())


def for_reserve(reserve):
    return _touching(reserve_stays([reserve]).get(reserve.pk, []), _shown())


def _froze_pull(excursion, identifier):
    return any(
        row.get("pull") == identifier
        for study in excursion.evidence.get("studies", [])
        for row in study.get("pulls", [])
    )


def for_pull(pull):
    """The excursions, not withdrawn, of a chamber that affected the pull: as frozen with the
    conclusion of a concluded one, found now for one awaiting review."""
    chambers = set(
        Pull.objects.filter(study_id=pull.study_id, chamber_id__isnull=False).values_list(
            "chamber_id", flat=True
        )
    )
    if not chambers:
        return []
    shown = _shown().filter(location__equipment_id__in=chambers).select_related("location")
    if pull.accepted_at is not None:
        shown = shown.filter(started_at__lt=pull.accepted_at)
    identifier = pull_identifier(pull)
    return [
        excursion
        for excursion in shown
        if (
            _froze_pull(excursion, identifier)
            if excursion.state == StorageExcursion.State.CONCLUDED
            else any(p.pk == pull.pk for p in held_pulls(excursion))
        )
    ]
