"""Independent comparison of a supplier certificate with the laboratory's own reviewed work.

No tolerance is inferred. Only exact numeric results in the same unit have a difference.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Prefetch
from django.views.decorators.debug import sensitive_variables

from analytical.contracts import (
    canonical_hash,
    container_records,
    content_hash,
    reported_source,
    samples_out_of_testing,
)
from analytical.gates import EXCLUDED, tests_author_ids
from analytical.models import AnalyticalTest, Observation
from catalog.units import plain
from core import plate_counts
from core.audit import record_event, snapshot
from core.models import ElectronicSignature
from core.services import sign_transition
from quality import certificates
from quality.models import Lot, Sample
from quality.services import current_receipt, receipt_author_ids
from sampling.services import current_assignment

from . import intervals
from .models import Reconfirmation, SupplierQualification
from .qualification import qualification_evidence

STATE = Reconfirmation.State
TRIGGER = Reconfirmation.Trigger
INDEPENDENT = (
    "Another quality person must sign. You recorded the receipt or certificate, "
    "worked on a compared test or reviewed it."
)
STALE = "The comparison changed. Reload the lot and review the evidence again."
REVIEW = "The laboratory must complete and independently review every covered test."


def candidate(item, receipt):
    if item.trigger == TRIGGER.INITIAL:
        return str(receipt.lot_id) in item.basis["counted"]
    if item.trigger != TRIGGER.RECOVERY:
        return receipt.lot_id == item.basis["due_lot"]
    return receipt.lot_id != item.basis["after_lot"] and (
        receipt.received_on,
        receipt.recorded_at,
        receipt.pk,
    ) > (
        date.fromisoformat(item.basis["after_day"]),
        datetime.fromisoformat(item.basis["after_recorded"]),
        item.basis["after_receipt"],
    )


def difference(test, line):
    if (
        test.reportable_value is None
        or line.value is None
        or line.qualifier
        or test.reportable_display.lstrip().startswith(("<", ">", plate_counts.ESTIMATED))
        or test.spec.unit != line.requirement["unit"]
    ):
        return None
    return plain(test.reportable_value - line.value)


@dataclass
class Preview:
    evidence: dict
    reasons: list

    @property
    def basis(self):
        return canonical_hash(self.evidence)

    def denial(self, actor):
        if self.reasons:
            return " ".join(self.reasons)
        return INDEPENDENT if actor.pk in self.evidence["author_ids"] else ""


def _current_lines(lot):
    found = defaultdict(list)
    for chain in certificates.lot_chains(lot):
        head = chain[-1]
        if not certificates.is_withdrawn(head):
            for line in head.results.all():
                found[line.test_code].append((head, line, chain))
    return found


def _reviewed(tests):
    signatures = ElectronicSignature.objects.filter(
        object_type="analytical.analyticaltest",
        object_id__in=[str(test.pk) for test in tests],
        meaning="reviewed",
    )
    return {(s.object_id, s.revision): s for s in signatures}


def _container_tests(lot, marked, codes, answers):
    """Compare individuals per marked line and other results once per lot.

    The provider must account for all individual samples. Neither a supplementary
    composite result nor an unrelated resample can stand for an individual.
    """
    read = container_records([lot.pk]).get(lot.pk)
    if (
        not read
        or read.codes != marked
        or not codes <= read.codes | read.ordinary
        or read.holds
        or read.blockers
        or not read.individuals
    ):
        return [], True
    needed = {(pk, code) for pk in read.individuals for code in codes & marked}
    lot_tests = codes - marked
    lot_sources = read.lot_samples | read.composites.keys()
    tests = []
    for original, test in answers:
        code, sample = test.test_code, test.sample_id
        if code not in codes or original in read.rejected or sample in read.rejected:
            continue
        if code in marked:
            if original not in read.individuals:
                continue
            if sample != original and read.resamples.get(sample) != original:
                continue
            needed.discard((original, code))
        else:
            if original not in lot_sources or sample not in lot_sources:
                continue
            lot_tests.discard(code)
        tests.append(test)
    return tests, bool(needed or lot_tests)


def _covered_tests(lot, codes, requirements):
    """Every sample that contributes its own work needs the answers that apply to it.

    As in the lot gate, a repeat answers for its original sample. A sample rejected on
    receipt contributes nothing. A reviewed nonconforming result still needs comparison.
    """
    all_tests = list(
        AnalyticalTest.objects.filter(lot=lot)
        .select_related("sample")
        .prefetch_related(
            Prefetch(
                "observations",
                queryset=Observation.objects.filter(correction__isnull=True).only(
                    "test_id", "eligibility"
                ),
                to_attr="readings",
            )
        )
        .order_by("pk")
    )
    by_pk = {t.pk: t for t in all_tests}
    answers = []
    for test in all_tests:
        if test.test_code not in codes or test.state in EXCLUDED:
            continue
        root = test
        while root.kind != AnalyticalTest.Kind.ORIGINAL:
            root = by_pk[root.parent_id]
        answers.append((root.sample_id, test))
    marked = {code for code, (payload, _) in requirements.items() if payload.get("per_container")}
    if marked:
        return _container_tests(lot, marked, set(codes), answers)

    sampled = {t.sample_id for t in all_tests}
    original = {t.sample_id for t in all_tests if t.kind == AnalyticalTest.Kind.ORIGINAL}
    samples = Sample.objects.filter(lot=lot).exclude(pk__in=samples_out_of_testing(lot))
    required = {
        (pk, code)
        for pk in samples.values_list("pk", flat=True)
        if pk not in sampled or pk in original
        for code in codes
    }
    required.difference_update((pk, test.test_code) for pk, test in answers)
    return [test for _, test in answers], bool(required)


def preview(item, lot):
    """Read the lot and all covered results again at signing, under the same writer locks."""
    receipt = current_receipt(lot)
    assignment = current_assignment(lot)
    q = item.qualification
    if (
        not item.active
        or lot.state == "cancelled"
        or not receipt
        or receipt.supplier_id != q.supplier_id
        or not candidate(item, receipt)
        or not assignment
        or assignment.material_id != q.material_id
        or q.reconfirmations.filter(lot=lot).exists()
    ):
        return Preview({}, ["This lot is not due for this comparison."])
    required, problems = certificates.lot_requirements(lot)
    if problems or not set(q.test_codes) <= required.keys():
        return Preview({}, ["The lot needs current requirements for every covered test."])
    tests, missing = _covered_tests(lot, q.test_codes, required)
    if missing:
        return Preview({}, [REVIEW])
    reviews = _reviewed(tests)
    by_code = defaultdict(list)
    authors = receipt_author_ids(lot) | tests_author_ids(tests) | {lot.created_by_id}
    for test in tests:
        by_code[test.test_code].append(test)
    stated = _current_lines(lot)
    rows, reasons = [], []
    for code in q.test_codes:
        payload, spec = required[code]
        if len(stated[code]) != 1:
            reasons.append(f"{code} needs one current certificate result. Check the records.")
            continue
        certificate, line, chain = stated[code][0]
        if line.requirement_hash != canonical_hash(payload):
            reasons.append(f"{code} was stated against a different requirement.")
            continue
        authors.update(record.recorded_by_id for record in chain)
        if not by_code[code]:
            reasons.append(f"{code} · {REVIEW}")
        for test in by_code[code]:
            review = reviews.get((str(test.pk), test.revision))
            if (
                test.state != AnalyticalTest.State.REVIEWED
                or not review
                or content_hash(test.requirement) != content_hash(payload)
                or test.conforms is None
                or not test.readings
                or reported_source(test.readings)
            ):
                reasons.append(f"{test.label} {code} · {REVIEW}")
                continue
            authors.add(review.signer_id)
            rows.append(
                {
                    "test": test.pk,
                    "label": test.label,
                    "sample": test.sample.reference,
                    "revision": test.revision,
                    "code": code,
                    "name": spec.name,
                    "unit": spec.unit,
                    "requirement_hash": line.requirement_hash,
                    "specification": spec.acceptance,
                    "certificate": certificate.pk,
                    "number": certificate.number,
                    "document": certificate.document_ref,
                    "stated_result": line.pk,
                    "supplier": certificates.result_content(line),
                    "lab": test.reportable_display,
                    "lab_conforms": test.conforms,
                    "difference": difference(test, line),
                    "review": review.pk,
                    "reviewer": review.signer_name,
                    "review_hash": review.content_hash,
                }
            )
    return Preview(
        {
            "schema": "suppliers.comparison/1",
            "duty": item.pk,
            "count": item.basis,
            "supplier": q.supplier_id,
            "qualification": qualification_evidence(q),
            "qualification_revision": q.revision,
            "lot": lot.pk,
            "lot_number": lot.number,
            "lot_revision": lot.revision,
            "receipt": receipt.pk,
            "received_on": receipt.received_on.isoformat(),
            "receipt_recorded": receipt.recorded_at.isoformat(),
            "assignment": assignment.pk,
            "author_ids": sorted(authors),
            "rows": rows,
        },
        reasons,
    )


@sensitive_variables("pin")
def sign(*, actor, item, lot, expected_revision, basis, outcome, reason, pin):
    """The failed comparison is also the authority for revocation. No second signature."""
    if outcome not in intervals.SIGNED:
        raise ValidationError("Choose Confirmed or Not confirmed.")
    held = {}

    def prepare():
        # Test writers and replacement of the lot's requirements lock tests before the lot.
        list(
            AnalyticalTest.objects.select_for_update()
            .filter(lot=lot)
            .order_by("pk")
            .values_list("pk", flat=True)
        )
        held["lot"] = Lot.objects.select_for_update().get(pk=lot.pk)
        qualification_id = Reconfirmation.objects.values_list("qualification_id", flat=True).get(
            pk=item.pk
        )
        intervals.lock_for_qualification(qualification_id)
        held["qualification"] = SupplierQualification.objects.select_for_update().get(
            pk=qualification_id
        )

    def apply(locked):
        if not locked.active or locked.qualification_id != held["qualification"].pk:
            raise ValidationError(STALE)
        qualification = held["qualification"]
        locked.qualification = qualification
        plan = intervals.schedules(qualification.supplier).get(qualification.pk)
        if not plan or plan.threshold != (locked.trigger, locked.due_on, locked.basis):
            raise ValidationError(STALE)
        view = preview(locked, held["lot"])
        if view.reasons:
            raise ValidationError(view.reasons)
        if view.denial(actor):
            raise PermissionDenied(INDEPENDENT)
        if view.basis != basis:
            raise ValidationError(STALE)
        locked.lot = held["lot"]
        locked.state = outcome
        locked.active = None
        locked.reason = reason
        locked.signed_by = actor
        locked.signed_at = locked._signing_timestamp
        locked.evidence = view.evidence
        if outcome == STATE.FAILED and qualification.state == qualification.State.APPROVED:
            before = snapshot(qualification)
            qualification.state = qualification.State.REVOKED
            qualification.revoked_at = locked.signed_at
            qualification.revision += 1
            qualification.full_clean()
            qualification.save()
            locked.evidence["revocation"] = {
                "qualification": qualification.pk,
                "revision": qualification.revision,
                "revoked_at": qualification.revoked_at.isoformat(),
            }
            record_event(
                actor=actor,
                obj=qualification,
                action="supplier_qualification.revoked",
                reason=reason,
                before=before,
                after={**snapshot(qualification), "comparison": locked.pk},
            )
        intervals.reconcile(actor, qualification.supplier, signing=locked)

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=item,
        expected_revision=expected_revision,
        permission="quality",
        reason=reason,
        meaning=f"supplier_{outcome}",
        prepare=prepare,
        apply=apply,
    )
