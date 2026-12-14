"""Choose an approved attribute plan before testing and keep its basis through corrections.

A series is the decisions for one source, specification version and defect class in signing
order. The site reviews its evidence and chooses the severity. A decision records no result,
makes no inference about earlier results and never changes the plan of another lot.
"""

from dataclasses import dataclass, field
from functools import cached_property

from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from catalog import attribute_plans as plans
from catalog.models import InspectionDecision
from catalog.services import AUTHOR_ROLE, _lock_config, digest
from core import stage_tests
from core.audit import record_event
from core.models import ElectronicSignature
from core.services import sign_transition
from quality.services import current_receipt, disposition_authors

MEANING = "inspection_selected"
SCHEMA = "oq.lot-inspection/1"
STALE = "The receipt, series or approved requirements changed. Review before signing again."
INDEPENDENT = (
    "You recorded data for this lot. Another quality person must confirm the population "
    "and select the inspection."
)
CORRECTED = (
    "The receipt changed after the inspection was selected. Before testing, have quality "
    "assign requirements again and confirm the new receipt. During testing, quality can "
    "sign a replacement only if the population and source are unchanged."
)
CANNOT_RECONCILE = (
    "The corrected receipt changes the population or source after testing began. The former "
    "inspection cannot be applied to the new basis. Further testing and release are held. "
    "Review the receipt history and follow the site's procedure for affected lots."
)
NO_NEW_PLAN = (
    "A new inspection cannot be selected after testing starts. Keep the frozen requirements "
    "or refer the lot to quality."
)


def _source(receipt):
    return {
        "source": receipt.source,
        "supplier": receipt.supplier_id,
        "manufacturer": receipt.manufacturer,
        "location": receipt.manufacturer_location,
    }


def _identity(receipt):
    """Facts that identify the full population. A corrected note can leave these unchanged."""
    return {
        **_source(receipt),
        "supplier_lot": receipt.supplier_lot,
        "manufacturer_lot": receipt.manufacturer_lot,
        "document": receipt.shipment_ref,
        "received_on": receipt.received_on.isoformat(),
        "containers": receipt.containers,
        "quantity": receipt.quantity_text,
        "unit": receipt.quantity_unit,
    }


def _population(receipt):
    if (
        receipt is None
        or receipt.quantity_unit != "units"
        or receipt.quantity != receipt.quantity.to_integral_value()
        or receipt.quantity <= 0
    ):
        raise ValidationError(
            "Inspection by lot size needs a receipt for the whole lot in whole units (items). "
            "Weights, volumes and container counts cannot supply the population."
        )
    return int(receipt.quantity)


def notices(lot, payload):
    """Distinguish applied choices, conflicting alternatives and superseded attestations."""
    records = list(
        InspectionDecision.objects.filter(lot=lot)
        .select_related("specification_revision__specification")
        .order_by("lot_revision", "pk")
    )
    if not records:
        return []
    signers = dict(
        ElectronicSignature.objects.filter(
            object_type="quality.lot", object_id=str(lot.pk), meaning=MEANING
        ).values_list("revision", "signer_name")
    )
    selected = {item["decision"]: item for item in payload.get("inspections", [])}
    sources = {line["code"]: line.get("sources", [payload["scope"]]) for line in payload["tests"]}
    result = []
    for row in records:
        scope = row.specification_revision.specification.scope
        info = selected.get(row.pk)
        receipt = f"receipt {row.receipt_id}"
        status, procedure = "Outside the current assignment", ""
        if info:
            status = "Applied" if scope in sources.get(row.test_code, []) else "Alternative"
            procedure = f" {info['procedure']}, {info['level']}."
            if info["receipt"] != row.receipt_id:
                receipt += f" reconciled with receipt {info['receipt']}"
        result.append(
            f"{status} · {row.test_code} ({scope}) · {row.severity} inspection of "
            f"{row.population} items, {receipt}.{procedure} Decision {row.sequence} signed "
            f"on {timezone.localtime(row.signed_at):%Y-%m-%d %H:%M %Z} "
            f"by {signers[row.lot_revision]}. Evidence {row.evidence}. Reason {row.reason}"
        )
    return result


def correction(assignment):
    """Why an existing assignment needs reconciliation with a newer receipt, if it does."""
    rows = (assignment.payload or {}).get("inspections")
    if not rows:
        return ""
    receipt = current_receipt(assignment.lot_id)
    if receipt is not None and all(i["receipt"] == receipt.pk for i in rows):
        return ""
    if receipt is None or any(i["identity"] != _identity(receipt) for i in rows):
        from .services import testing_started

        if testing_started(assignment.lot_id):
            return CANNOT_RECONCILE
    return CORRECTED


@dataclass
class Request:
    revision: object
    line: dict
    band: dict
    series: str
    previous: InspectionDecision | None

    @property
    def key(self):
        return f"inspection_{self.revision.pk}_{self.line['code']}"

    @property
    def counted(self):
        return stage_tests.COUNTED[self.line["stages"]["counts"]]

    @property
    def choices(self):
        return plans.summaries(self.line["stages"], self.band)

    @property
    def prompt(self):
        return f"{self.revision} · {self.line['code']} needs a signed inspection by lot size."


class Binding:
    """Resolve once per candidate, before the catalog compares sources. Unbound rows hold."""

    def __init__(self, lot, frozen=None):
        self.lot = lot
        self.frozen = frozen
        self.pending = []
        self.selected = []

    @cached_property
    def receipt(self):
        return current_receipt(self.lot)

    @cached_property
    def decisions(self):
        return {
            (d.specification_revision_id, d.test_code, d.receipt_id): d
            for d in InspectionDecision.objects.filter(lot=self.lot)
        }

    def resolve(self, revision, line):
        receipt = self.receipt
        population = _population(receipt)
        scheme, code = line["stages"], line["code"]
        band = plans.band_for(scheme, population)
        # A specification identifies material, stage and scope. Its version fixes the
        # procedure, inspection level and counting basis used for this class.
        series = digest({"source": _source(receipt), "revision": revision.pk, "test": code})
        original = receipt.pk
        if self.frozen is not None:
            old = next(
                (
                    i
                    for i in self.frozen.get("inspections", [])
                    if i["revision"] == revision.pk and i["code"] == code
                ),
                None,
            )
            if not old:
                raise ValidationError(NO_NEW_PLAN)
            if old["identity"] != _identity(receipt):
                raise ValidationError(CANNOT_RECONCILE)
            original = old["signed_receipt"]
        decision = self.decisions.get((revision.pk, code, original))
        if decision is None:
            if self.frozen is not None:
                raise ValidationError(NO_NEW_PLAN)
            previous = (
                InspectionDecision.objects.filter(series=series)
                .select_related("lot")
                .order_by("-sequence")
                .first()
            )
            pending = Request(revision, line, band, series, previous)
            self.pending.append(pending)
            raise ValidationError(pending.prompt)
        if decision.population != population or decision.series != series:
            raise ValidationError("The inspection decision does not cover the received lot.")
        selected = plans.select(line, population, decision.severity)
        info = {
            "schema": SCHEMA,
            "decision": decision.pk,
            "series": series,
            "sequence": decision.sequence,
            "previous": decision.previous_id,
            "receipt": receipt.pk,
            "signed_receipt": original,
            "identity": _identity(receipt),
            "population": population,
            "revision": revision.pk,
            "scope": revision.specification.scope,
            "code": code,
            "scheme_hash": digest(scheme),
            "procedure": scheme["procedure"],
            "level": scheme["level"],
            "minimum": band["minimum"],
            "maximum": band["maximum"],
            "severity": decision.severity,
            "lot_revision": decision.lot_revision,
            "signed_by": decision.signed_by_id,
            "signed_at": decision.signed_at.isoformat(),
            "reason": decision.reason,
            "evidence": decision.evidence,
        }
        if self.frozen is not None and info != {**old, "receipt": receipt.pk}:
            raise ValidationError("The original inspection decision could not be verified.")
        self.selected.append(info)
        return selected


@dataclass
class Preview:
    current: object
    receipt: object = None
    requests: list = field(default_factory=list)
    basis: str = ""
    blocker: str = ""


def preview(lot, *, at=None):
    """A prospective decision settles only the unbound plans behind an applicability hold."""
    from . import services

    current = services.current_assignment(lot)
    if current is None or current.status != "hold" or services.assignment_blocker(lot):
        return Preview(
            current, blocker="Inspection is selected for a held lot in quarantine before testing."
        )
    resolution = services._resolve(
        lot,
        material=current.material,
        stage=current.stage,
        scopes=current.scope_list,
        at=at or timezone.now(),
    )
    return from_resolution(current, resolution)


def from_resolution(current, resolution):
    """Share the held-lot page's read of the current rules, methods and scopes."""
    result = Preview(current)
    read = resolution.applicable
    binding = read.inspections
    if not binding.pending:
        result.blocker = "No inspection is waiting for selection. Check the assignment."
        return result
    prompts = {item.prompt for item in binding.pending}
    result.blocker = " ".join(reason for reason in resolution.blocking if reason not in prompts)
    result.receipt = binding.receipt
    result.requests = binding.pending
    result.basis = digest(
        {
            "assignment": current.pk,
            "receipt": binding.receipt.pk,
            "identity": _identity(binding.receipt),
            "applied": read.applied,
            "sampling_plan": resolution.plan_revision.pk if resolution.plan_revision else None,
            "series": [
                [r.key, r.series, r.previous.pk if r.previous else None] for r in result.requests
            ],
        }
    )
    return result


def denial(actor, lot):
    return INDEPENDENT if actor.pk in disposition_authors(lot) else ""


@sensitive_variables("pin")
def choose(*, actor, pin, lot, expected_revision, basis, choices, whole_lot, evidence, reason):
    """Sign all pending rows after rechecking the receipt, authority and preceding decisions."""
    from . import services

    def apply(locked):
        # The same transaction lock used to approve catalog revisions serializes even the
        # first decision in a series. A concurrent choice makes the reviewed token stale.
        _lock_config()
        at = timezone.now()
        read = preview(locked, at=at)
        if read.blocker:
            raise ValidationError(read.blocker)
        if blocked := denial(actor, locked):
            raise PermissionDenied(blocked)
        if read.basis != basis:
            raise ValidationError(STALE)
        if whole_lot is not True:
            raise ValidationError("Confirm that the receipt covers the entire inspection lot.")
        if not isinstance(evidence, str) or not evidence.strip() or len(evidence) > 240:
            raise ValidationError("Name the site record supporting inspection of this lot.")
        if not isinstance(choices, dict) or set(choices) != {row.key for row in read.requests}:
            raise ValidationError("Choose one inspection severity for every listed test.")
        for row in read.requests:
            severity = choices[row.key]
            if severity not in plans.SEVERITIES:
                raise ValidationError("Choose normal, tightened or reduced inspection.")
            prior = row.previous
            item = InspectionDecision(
                lot=locked,
                receipt=read.receipt,
                specification_revision=row.revision,
                test_code=row.line["code"],
                series=row.series,
                previous=prior,
                sequence=prior.sequence + 1 if prior else 1,
                severity=severity,
                population=_population(read.receipt),
                evidence=evidence.strip(),
                reason=reason,
                signed_by=actor,
                signed_at=locked._signing_timestamp,
                lot_revision=locked.revision + 1,
            )
            item.full_clean()
            item.save()
            record_event(
                actor=actor,
                action="lot.inspection_selected",
                obj=item,
                reason=reason,
                before={"decision": prior.pk, "severity": prior.severity} if prior else {},
                after={
                    "lot": locked.pk,
                    "lot_revision": item.lot_revision,
                    "receipt": item.receipt_id,
                    "specification_revision": row.revision.pk,
                    "test": item.test_code,
                    "series": row.series,
                    "sequence": item.sequence,
                    "population": item.population,
                    "severity": severity,
                    "evidence": item.evidence,
                    "plan": row.choices[severity],
                },
            )
        current = read.current
        resolution = services._resolve(
            locked,
            material=current.material,
            stage=current.stage,
            scopes=current.scope_list,
            at=at,
        )
        if resolution.blocking:
            raise ValidationError(resolution.blocking)
        services._store_assignment(
            actor,
            locked,
            current.material,
            current.stage,
            current.scope_list,
            reason,
            current,
            resolution,
            signed=True,
        )

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=lot,
        expected_revision=expected_revision,
        meaning=MEANING,
        reason=reason,
        permission=AUTHOR_ROLE,
        apply=apply,
    )
