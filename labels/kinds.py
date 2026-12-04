"""What each label carries, and which records an identifier names.

A label prints a record's own identifier (a sample's reference, a reserve's identifier, a reagent
lot's identifier, a storage location's code, an asset number) beside a QR code that holds exactly
that text, so a scanner finds the record from the Scan page or types the same text into any
search field. Each label repeats only what the record holds, read when it is printed; nothing is
stored or changed by printing.

What the labels carry follows the sources noted in docs/regulations.md (2026-12-04, labels and
scanning): a sample the material, the lot, the containers sampled, when and by whom (21 CFR
211.84(c)(5), EU GMP 6.13); a reagent, standard or solution its dates, the person who prepared
it, its expiry and storage, and a volumetric solution its factor and when it was standardized
(EU GMP 6.21-6.22, WHO TRS 957 Annex 1 10.4-10.6); equipment its calibration status and the date
it is due again (WHO 12.2).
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
        return reverse(self.url, args=[obj.pk])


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


def _label(title, identifier, lines):
    return Label(title, identifier, tuple((name, value) for name, value in lines if value))


def sample_label(sample):
    """A lot sample: material, lot, the containers sampled, when and by whom, from the sampling
    record in force (a sample recorded without one prints when it was collected)."""
    from sampling.receipts import current_record

    lot = sample.lot
    record = current_record(sample)
    lines = [("Material", lot.material), ("Lot", lot.number)]
    if record is None:
        lines.append(("Collected", _moment(sample.collected_at)))
        return _label("Sample", sample.reference, lines)
    lines += [
        ("Containers", record.container_ids),
        ("Sampled", _moment(record.sampled_at)),
        ("By", person(record.sampled_by)),
    ]
    from sampling.models import SamplingPurpose

    title = "Resample" if record.purpose == SamplingPurpose.RESAMPLE else "Sample"
    return _label(title, sample.reference, lines)


def reserve_label(reserve):
    """A reserve sample: material, lot, packaging and quantity as retained, the day it was
    retained and the condition of the location it is kept in now."""
    from stability.reserves import current_location

    lot = reserve.lot
    location = current_location(reserve)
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
        ],
    )


def reagent_label(lot):
    """A reagent, reference standard or prepared solution lot. A purchased lot: supplier, the
    day it was received and, once recorded, opened. A prepared solution: the day it was
    prepared and who recorded it. Then the assigned purity, a volumetric solution's factor in
    force with the day it was standardized, the expiry date, the last day of use where it is
    earlier or later, and the storage condition."""
    from laboratory.eligibility import factor_text, standardization_at
    from laboratory.models import ReagentLot

    prepared = lot.kind == ReagentLot.Kind.PREPARED
    lines = [("Name", lot.name), ("Lot", lot.lot_number)]
    if prepared:
        lines.append(("Prepared", f"{_day(lot.received_on)} · {person(lot.recorded_by)}"))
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
        ],
    )


def equipment_label(item):
    """An instrument: what it is, where it is kept and its calibration status as it stands
    when the label is printed (the latest passing calibration accepted, with the day it is due
    again, or a failed one), and out of service when it is."""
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
        "reassessment",
        "Reassessment sample",
        "quality.Reassessment",
        "sample_reference",
        "quality:reassessment_detail",
        lambda item: f"Lot {item.lot.number} · {item.get_state_display()}",
        related=("lot",),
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
