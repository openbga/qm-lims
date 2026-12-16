"""One enrolment calculation for protocol records, Reminders and product reviews.

A line is identified by protocol code, local year of manufacture and primary packaging type.
Its rule comes from one version. Its evidence can come from any approved version of the code
for that material. The study's time zero still sets the pull schedule.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from itertools import groupby

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from core.models import AuditEvent

from .enrolment import APPROVED, INELIGIBLE, confirmations, lots_with_material, packaging_key
from .models import NoProduction, ProductionFacts, Protocol, Study

DEMO_YEAR_ACTION = "demo.stability_year"


def _history(today, code="", material_id=None):
    """Include intervening approvals that changed material or ended yearly enrolment."""
    yearly = Protocol.objects.filter(material__isnull=False)
    if material_id:
        yearly = yearly.filter(material_id=material_id)
    versions = Protocol.objects.filter(
        state__in=APPROVED,
        approved_at__date__lte=today,
        code__in=yearly.values("code"),
    )
    if code:
        versions = versions.filter(code=code)
    return versions.select_related("material").order_by("code", "-approved_at", "-version")


def _annual_versions(today, versions, material_id=None):
    """Use the rule in force on each local December 31, or today in the current year."""
    # Only a first demo version can illustrate the prior year. The approval and its
    # signature always keep their real instants. No ordinary protocol is backdated.
    scenarios = {
        pk: year
        for pk, year in AuditEvent.objects.filter(
            object_type=Protocol._meta.label_lower,
            action=DEMO_YEAR_ACTION,
            object_id__in=[str(v.pk) for v in versions if v.version == 1],
        ).values_list("object_id", "after__year")
    }
    found = {}
    for name, history in groupby(versions, key=lambda p: p.code):
        stop = today.year + 1
        for version in history:
            first = timezone.localdate(version.approved_at).year
            if scenarios.get(str(version.pk)) == first - 1:
                first -= 1
            if version.material_id and (not material_id or version.material_id == material_id):
                for year in reversed(range(first, stop)):
                    found[name, year] = version
            stop = first
    return found


def annual_versions(today, *, code):
    return _annual_versions(today, _history(today, code))


@dataclass
class Placement:
    study: Study
    facts: ProductionFacts | None
    issue: str = ""

    @property
    def late(self):
        return self.facts is not None and self.study.start_date.year > self.facts.year

    @property
    def explanation(self):
        reasons = []
        if self.study.additional_reason:
            reasons.append(f"Additional study · {self.study.get_additional_reason_display()}")
        if self.issue:
            reasons.append(self.issue)
        return ". ".join(reasons) or "Counts"


@dataclass
class Line:
    protocol: Protocol
    year: int
    position: int
    packaging: str
    required: int
    today: date
    active: Protocol | None
    has_facts: bool
    unplaced: list
    confirmation: NoProduction | None
    candidates: list = field(default_factory=list)
    studies: list = field(default_factory=list)
    counted: set = field(default_factory=set)

    @property
    def total(self):
        return len(self.counted)

    @property
    def eligible(self):
        return bool(self.candidates)

    @property
    def scenario(self):
        return self.year < timezone.localdate(self.protocol.approved_at).year

    @property
    def outstanding(self):
        return max(self.required - self.total, 0) if self.eligible else 0

    @property
    def status(self):
        if self.confirmation:
            return "No production confirmed"
        if not self.eligible:
            return "No eligible lots recorded"
        if not self.outstanding:
            return "Complete"
        return "Overdue" if self.year < self.today.year else "Due"

    @property
    def tone(self):
        if self.outstanding:
            return "danger" if self.year < self.today.year else "warning"
        return "success" if self.total else "neutral"

    @property
    def current_packaging(self):
        """A late start needs a matching type on today's approved version."""
        if self.active:
            for item in self.active.annual_batches:
                if packaging_key(item["type"]) == packaging_key(self.packaging):
                    return item["type"]
        return ""

    @property
    def note(self):
        parts = []
        if self.scenario:
            parts.append("Synthetic scenario year. Approval keeps its actual date.")
        if self.unplaced:
            parts.append(f"Lots to place: {len(self.unplaced)}.")
        if self.has_facts and not self.eligible:
            parts.append("Production is recorded only on lots no longer eligible for this line.")
        if self.outstanding and not self.current_packaging:
            parts.append("No current version permits a start in this packaging.")
        for row in self.studies:
            if row.issue:
                parts.append(f"{row.study.identifier}: {row.issue}.")
        return " ".join(parts)


@dataclass
class Programme:
    lines: list = field(default_factory=list)
    outside: list = field(default_factory=list)
    unplaced: dict = field(default_factory=dict)


def programme(today=None, *, code="", material_id=None):
    today = today or timezone.localdate()
    history = _history(today, code, material_id)
    # A study can belong to a version that spans no year end. Keep it visible even
    # when the code switches to a different material in the same year.
    applicable = [
        p for p in history if p.material_id and (not material_id or p.material_id == material_id)
    ]
    result = Programme()
    if not applicable:
        return result
    versions = _annual_versions(today, history, material_id)
    materials = {p.material_id for p in applicable}
    studies = (
        Study.objects.filter(protocol__in=applicable)
        .select_related("lot", "protocol")
        .order_by("start_date", "pk")
    )
    facts = {
        item.lot_id: item
        for item in ProductionFacts.objects.filter(correction__isnull=True).filter(
            Q(material_id__in=materials) | Q(lot_id__in=studies.order_by().values("lot_id"))
        )
    }
    recorded = {
        (f.material_id, f.year, packaging_key(pack)) for f in facts.values() for pack in f.packaging
    }
    lots = (
        lots_with_material().filter(programme_material__in=materials).exclude(state__in=INELIGIBLE)
    )
    lots = lots.annotate(ever_placed=Exists(ProductionFacts.objects.filter(lot=OuterRef("pk"))))
    lots = lots.only("pk", "number", "state", "material", "created_at").order_by(
        "-created_at", "-pk"
    )
    eligible = defaultdict(list)
    unplaced = defaultdict(list)
    placed_ids = set()
    for lot in lots:
        item = facts.get(lot.pk)
        material = lot.programme_material
        if item and item.material_id == material:
            eligible[material, item.year].append((lot, item))
            placed_ids.add(lot.pk)
        else:
            lot.programme_conflict = lot.ever_placed
            unplaced[material].append(lot)
    result.unplaced = unplaced
    none = confirmations(materials)
    lines = {}
    for (name, year), version in versions.items():
        material = version.material_id
        active = versions.get((name, today.year))
        approved = active if active and active.material_id == material else None
        cohort = eligible[material, year]
        # A known date sorts newest first. The order of recording breaks ties and
        # orders lots known only to the year, without inferring a manufacture date.
        cohort.sort(key=lambda pair: pair[1].manufactured_on or date.min, reverse=True)
        for index, rule in enumerate(version.annual_batches, 1):
            key = packaging_key(rule["type"])
            candidates = [
                (lot, item) for lot, item in cohort if key in map(packaging_key, item.packaging)
            ]
            line = Line(
                protocol=version,
                year=year,
                position=index,
                packaging=rule["type"],
                required=rule["batches"],
                today=today,
                active=approved,
                has_facts=(material, year, key) in recorded,
                unplaced=unplaced[material],
                confirmation=none.get((name, material, year, key)),
                candidates=candidates,
            )
            result.lines.append(line)
            lines[name, material, year, key] = line

    for study in studies:
        item = facts.get(study.lot_id)
        placement = Placement(study, item)
        material = study.protocol.material_id
        key = packaging_key(study.packaging)
        line = lines.get((study.protocol.code, material, item.year, key)) if item else None
        if not item:
            placement.issue = "No production facts recorded"
        elif item.material_id != material:
            line = None
            placement.facts = None
            placement.issue = "Production facts now name a different material"
        elif study.lot_id not in placed_ids:
            placement.issue = "Lot no longer eligible or material differs from the recorded facts"
        elif study.start_date.year < item.year or (
            item.manufactured_on and study.start_date < item.manufactured_on
        ):
            # A correction can move production after an existing study's time zero.
            # Keep that study visible without taking credit from a later valid start.
            placement.issue = "Time zero precedes the recorded manufacture date or year"
        elif key not in map(packaging_key, item.packaging):
            placement.issue = "Production facts do not list this packaging type"
        elif line is None:
            placement.issue = (
                "No yearly rule for this material and packaging in the manufacture year"
            )
        elif not study.additional_reason:
            if study.lot_id in line.counted:
                placement.issue = "Lot already counted"
            else:
                line.counted.add(study.lot_id)
        if line:
            line.studies.append(placement)
        else:
            result.outside.append(placement)
    return result
