"""What each label carries, and which records an identifier names.

A label prints a record's own identifier (a sample's reference, an aliquot's, a reserve's or a
reagent lot's identifier, a storage location's code, an asset number) beside a QR code that
holds exactly that text, so a scanner finds the record from the Scan page or types the same text
into any search field. Each label repeats only what the record holds, read when it is printed;
nothing is stored or changed by printing.

What the labels carry follows the sources noted in docs/regulations.md (2026-12-04, labels and
scanning; 2026-12-07, aliquots): a sample the material, the lot, the containers sampled, when
and by whom (21 CFR 211.84(c)(5), EU GMP 6.13); an aliquot the sample it was taken from (WHO
TRS 957 Annex 1 14.9); a reagent, standard or solution its dates, the person who prepared it,
its expiry and storage, and a volumetric solution its factor and when it was standardized (EU
GMP 6.21-6.22, WHO TRS 957 Annex 1 10.4-10.6); equipment its calibration status and the date it
is due again (WHO 12.2).
"""

from collections.abc import Callable
from dataclasses import dataclass

from django.apps import apps
from django.urls import reverse
from django.utils import timezone

from catalog.units import plain
from core.people import person

PER_KIND = 20  # records of one kind listed for one identifier (case-insensitive matches)


@dataclass(frozen=True)
class Label:
    title: str
    identifier: str
    lines: tuple  # (name, value) pairs; empty values are left out
    # The lines printed instead when ``lines`` do not fit the stock (a long list shortened to a
    # count that the record details), or None.
    short: tuple | None = None


@dataclass(frozen=True)
class Kind:
    key: str
    title: str
    model: str  # app_label.Model
    field: str  # the identifier
    url: str  # the record page, taking the primary key
    describe: Callable
    related: tuple = ()
    label: Callable | None = None

    def queryset(self):
        return apps.get_model(self.model).objects.select_related(*self.related)

    def record_url(self, obj):
        return reverse(getattr(obj, "detail_name", self.url), args=[obj.pk])


@dataclass(frozen=True)
class Match:
    kind: Kind
    record: object

    @property
    def identifier(self):
        return getattr(self.record, self.kind.field)

    @property
    def url(self):
        return self.kind.record_url(self.record)

    @property
    def description(self):
        return self.kind.describe(self.record)


def _day(value):
    return value.isoformat() if value else ""


def _moment(value):
    return timezone.localtime(value).strftime("%Y-%m-%d %H:%M") if value else ""


def _lines(lines):
    return tuple((name, value) for name, value in lines if value)


def _label(title, identifier, lines, short=None):
    return Label(title, identifier, _lines(lines), _lines(short) if short is not None else None)


def sample_label(sample):
    """A lot sample: material, lot, the containers sampled, when and by whom, from the sampling
    record in force (a sample recorded without one prints when it was collected), and its
    state when it takes no more tests (rejected on receipt, disposed of). A list of containers
    too long for the label is printed as a count, the record listing them."""
    from sampling import receipts
    from sampling.models import SamplingPurpose

    lot = sample.lot
    record = receipts.current_record(sample)
    status = {
        receipts.State.REJECTED: "Rejected on receipt",
        receipts.State.DISPOSED: "Disposed of",
    }.get(receipts.state(sample), "")
    lines = [("Material", lot.material), ("Lot", lot.number)]
    if record is None:
        lines += [("Collected", _moment(sample.collected_at)), ("Status", status)]
        return _label("Sample", sample.reference, lines)
    after = [
        ("Sampled", _moment(record.sampled_at)),
        ("By", person(record.sampled_by)),
        ("Status", status),
    ]
    counted = f"{record.containers_sampled} of {record.containers_total}, listed in the record"
    title = {
        SamplingPurpose.RESAMPLE: "Resample",
        SamplingPurpose.LOT: "Lot sample",
    }.get(record.purpose, "Sample")
    if record.linked_samples:
        source = record.sources.get(sample=sample)
        if source.identifier:
            lines.append(("Container", source.identifier))
        title = source.get_kind_display()
        return _label(title, sample.reference, [*lines, *after])
    return _label(
        title,
        sample.reference,
        [*lines, ("Containers", record.container_ids), *after],
        short=[*lines, ("Containers", counted), *after],
    )


def aliquot_label(aliquot):
    """An aliquot of a lot sample: material, lot, the sample it was taken from, the quantity,
    when and by whom, and what it is for (left out when the label is too small for it); its
    state once it ended (used up, disposed of, withdrawn)."""
    from sampling import aliquots

    sample = aliquot.sample
    lot = sample.lot
    key = aliquots.state(aliquot)
    status = "" if key == aliquots.State.STORED else aliquots.State.LABELS[key][0]
    lines = [
        ("Material", lot.material),
        ("Lot", lot.number),
        ("Sample", sample.reference),
        ("Quantity", aliquot.amount),
        ("Taken", _moment(aliquot.taken_at)),
        ("By", person(aliquot.taken_by)),
    ]
    return _label(
        "Aliquot",
        aliquot.identifier,
        [*lines, ("For", aliquot.purpose), ("Status", status)],
        short=[*lines, ("Status", status)],
    )


def reserve_label(reserve):
    """A reserve sample: material, lot, packaging and quantity as retained, the day it was
    retained and the condition of the location it is kept in now; once disposed of, that
    instead of a storage condition."""
    from stability.models import ReserveSample
    from stability.reserves import current_location

    lot = reserve.lot
    disposed = reserve.state == ReserveSample.State.DISPOSED
    location = None if disposed else current_location(reserve)
    return _label(
        "Reserve sample",
        reserve.identifier,
        [
            ("Material", lot.material),
            ("Lot", lot.number),
            ("Container", reserve.container_description),
            ("Quantity", f"{plain(reserve.quantity)} {reserve.quantity_unit}"),
            ("Retained", _day(reserve.retained_on)),
            ("Storage", location.condition if location is not None else ""),
            ("Status", reserve.get_state_display() if disposed else ""),
        ],
    )


# Reagent statuses (laboratory.eligibility.reagent_status) in which a lot is not to be used:
# printed on its label, as the record page shows them.
REAGENT_UNUSABLE = ("Awaiting release", "Rejected", "Used up", "Failed in use", "Expired")


def cleaning_sample_label(sample):
    """A swab or rinse sample taken after cleaning: the production equipment, the location and
    technique, the cleaning record, when and by whom."""
    verification = sample.verification
    return _label(
        "Cleaning sample",
        sample.reference,
        [
            ("Equipment", verification.version.plan.equipment),
            ("Location", f"{sample.location.code} · {sample.location.get_technique_display()}"),
            ("Cleaning", verification.cleaning_reference),
            ("Taken", _moment(sample.taken_at)),
            ("By", person(sample.taken_by)),
        ],
    )


def reagent_label(lot):
    """A reagent, reference standard or prepared solution lot. A purchased lot: supplier, the
    day it was received and, once recorded, opened. A prepared solution: the day it was
    prepared and who recorded the preparation. Then the assigned purity, a volumetric
    solution's factor in force with the day it was standardized, the expiry date, the last day
    of use where it is earlier or later, the storage condition, and the lot's status when it is
    not to be used (awaiting release, rejected, used up, expired)."""
    from laboratory.eligibility import factor_text, reagent_status, standardization_at
    from laboratory.models import ReagentLot

    prepared = lot.kind == ReagentLot.Kind.PREPARED
    lines = [("Name", lot.name), ("Lot", lot.lot_number)]
    if prepared:
        lines += [("Prepared", _day(lot.received_on)), ("Recorded by", person(lot.recorded_by))]
    else:
        supplier = lot.registered_supplier.name if lot.registered_supplier_id else lot.supplier
        lines += [
            ("Supplier", supplier),
            ("Received", _day(lot.received_on)),
            ("Opened", _day(lot.opened_on)),
        ]
    if lot.assigned_purity is not None:
        lines.append(("Purity", f"{plain(lot.assigned_purity)} {lot.purity_unit}"))
    if lot.volumetric and (standardization := standardization_at(lot)) is not None:
        lines.append(
            (
                "Factor",
                f"{factor_text(standardization)} · {_day(standardization.standardized_on)}",
            )
        )
    lines.append(("Expiry", _day(lot.expiry_date)))
    if lot.last_use_on and lot.last_use_on != lot.expiry_date:
        lines.append(("Use until", _day(lot.last_use_on)))
    lines.append(("Storage", lot.storage_condition))
    status, _tone = reagent_status(lot, timezone.localdate())
    if status in REAGENT_UNUSABLE:
        lines.append(("Status", status))
    title = "Volumetric solution" if lot.volumetric else lot.get_kind_display()
    return _label(title, lot.identifier, lines)


def location_label(location):
    return _label(
        "Storage location",
        location.code,
        [
            ("Name", location.name),
            ("Condition", location.condition),
            ("Equipment", location.equipment.asset_id if location.equipment_id else ""),
            ("Status", location.get_state_display() if location.retired_at else ""),
        ],
    )


def equipment_label(item):
    """An instrument: what it is, where it is kept and its calibration status as it stands
    when the label is printed (the latest passing calibration accepted, with the day it is due
    again, a failed one, or none accepted), and out of service when it is."""
    from laboratory.eligibility import latest_calibration
    from laboratory.models import Calibration, Equipment

    latest = latest_calibration(item)
    lines = [
        ("Description", item.description),
        ("Category", item.category),
        ("Location", item.location),
    ]
    if latest is not None and latest.outcome == Calibration.Outcome.PASS:
        lines += [
            ("Calibrated", _day(timezone.localdate(latest.performed_at))),
            ("Due", _day(latest.due_date)),
        ]
    elif latest is not None:
        lines.append(("Calibration", f"failed {_day(timezone.localdate(latest.performed_at))}"))
    else:
        lines.append(("Calibration", "none accepted"))
    if item.state != Equipment.State.IN_SERVICE:
        lines.append(("Status", item.get_state_display()))
    return _label("Equipment", item.asset_id, lines)


KINDS = (
    Kind(
        "lot",
        "Lot",
        "quality.Lot",
        "number",
        "quality:lot_detail",
        lambda lot: f"{lot.material} · {lot.get_state_display()}",
    ),
    Kind(
        "sample",
        "Sample",
        "quality.Sample",
        "reference",
        "sampling:sample_detail",
        lambda sample: f"Lot {sample.lot.number} · {sample.lot.material}",
        related=("lot",),
        label=sample_label,
    ),
    Kind(
        "aliquot",
        "Aliquot",
        "sampling.SampleAliquot",
        "identifier",
        "sampling:aliquot_detail",
        lambda aliquot: f"Sample {aliquot.sample.reference} · lot {aliquot.sample.lot.number}",
        related=("sample", "sample__lot", "taken_by"),
        label=aliquot_label,
    ),
    Kind(
        "reassessment",
        "Reassessment or additional testing sample",
        "quality.Reassessment",
        "sample_reference",
        "quality:reassessment_detail",
        lambda item: f"Lot {item.lot.number} · {item.get_state_display()}",
        related=("lot",),
    ),
    Kind(
        "cleaning_sample",
        "Cleaning sample",
        "cleaning.Sample",
        "reference",
        "cleaning:sample_detail",
        lambda sample: f"{sample.verification.version.plan.equipment} · {sample.location.name}",
        related=("verification__version__plan", "location", "taken_by"),
        label=cleaning_sample_label,
    ),
    Kind(
        "reserve",
        "Reserve sample",
        "stability.ReserveSample",
        "identifier",
        "stability:reserve_detail",
        lambda reserve: f"Lot {reserve.lot.number} · {reserve.get_state_display()}",
        related=("lot", "location"),
        label=reserve_label,
    ),
    Kind(
        "study",
        "Stability study",
        "stability.Study",
        "identifier",
        "stability:study_detail",
        lambda study: f"Lot {study.lot.number} · {study.get_state_display()}",
        related=("lot",),
    ),
    Kind(
        "location",
        "Storage location",
        "stability.StorageLocation",
        "code",
        "stability:location_detail",
        lambda location: f"{location.name} · {location.condition}",
        related=("equipment",),
        label=location_label,
    ),
    Kind(
        "reagent",
        "Reagent or standard lot",
        "laboratory.ReagentLot",
        "identifier",
        "laboratory:reagent_detail",
        lambda lot: f"{lot.get_kind_display()} · {lot.name} · lot {lot.lot_number}",
        related=("registered_supplier", "recorded_by"),
        label=reagent_label,
    ),
    Kind(
        "equipment",
        "Equipment",
        "laboratory.Equipment",
        "asset_id",
        "laboratory:equipment_detail",
        lambda item: f"{item.description} · {item.get_state_display()}",
        label=equipment_label,
    ),
    Kind(
        "batch",
        "QC batch",
        "analytical.QCBatch",
        "number",
        "analytical:batch_detail",
        lambda batch: f"{batch.method_code} · {batch.get_state_display()}",
    ),
)
BY_KEY = {kind.key: kind for kind in KINDS}
LABELS = {kind.key: kind for kind in KINDS if kind.label is not None}


def find(code):
    """The records whose identifier is ``code``, in the order of ``KINDS``: exact matches, or,
    when there are none, matches that differ only in case (a code typed by hand)."""
    code = code.strip()
    if not code:
        return []
    for lookup in ("exact", "iexact"):
        found = [
            Match(kind, record)
            for kind in KINDS
            for record in kind.queryset()
            .filter(**{f"{kind.field}__{lookup}": code})
            .order_by(kind.field, "pk")[:PER_KIND]
        ]
        if found:
            return found
    return []
