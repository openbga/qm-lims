"""Read-only citations of the existing evidence for one assigned lot test.

A worksheet writer takes its own record before the batch and test. Testing follows
that same order when recording an observation from a reviewed worksheet.
"""

from dataclasses import dataclass

from django.core.exceptions import ValidationError

from analytical import gates, holding, lots, mass_variation
from analytical import services as testing
from analytical.contracts import canonical_hash, content_hash, sample_refusal
from analytical.models import AnalyticalTest, QCBatch
from catalog.models import MethodRevision
from catalog.services import digest
from core.models import AuditEvent
from laboratory import services as laboratory
from laboratory.models import Equipment
from quality.models import Lot
from sampling import services as sampling
from sampling.models import LotAssignment

DIRECT = "Choose an assigned test of a lot sample."
METHOD = "The checklist does not match the approved method version assigned to this test."
REQUIREMENT = "The test no longer matches the lot's assigned requirement."
STALE = "The linked test or its evidence changed. Reload this page and check it again."
OPEN = "Choose an open test for a new guided worksheet."
BATCH = "The QC batch does not match this test's approved method version."
AUTHOR = "You recorded or submitted data for this test or its QC batch. Another reviewer is needed."


def lock_method(method_id):
    return (
        MethodRevision.objects.select_related("method")
        .select_for_update(of=("self",))
        .get(pk=method_id)
    )


def _test(pk, lock):
    tests = AnalyticalTest.objects
    if not lock:
        return tests.select_related(
            "lot", "sample", "batch", "investigation", "triggered_investigation"
        ).get(pk=pk)
    # As in submit_test: take the batch before the test and verify the association
    # after waiting. The lot serializes changes to its assignment and other test evidence.
    batch_id = tests.values_list("batch_id", flat=True).get(pk=pk)
    batch = QCBatch.objects.select_for_update().get(pk=batch_id) if batch_id else None
    test = tests.select_for_update().get(pk=pk)
    if test.batch_id != batch_id:
        raise ValidationError(STALE)
    test.batch = batch
    if test.lot_id:
        test.lot = Lot.objects.select_for_update().get(pk=test.lot_id)
    return test


def _assignment_refusal(test, checklist, assignment):
    """Check the two distinct digests and the line, including the approved revision ID.

    assignment_test_requirements checks the same ready assignment as current_requirements,
    without fetching a second version of it. A source-only replacement can carry a test over.
    """
    if not assignment or digest(assignment.payload) != assignment.payload_hash:
        return REQUIREMENT
    if canonical_hash(test.requirement) != test.requirement_hash:
        return REQUIREMENT
    try:
        expected = sampling.assignment_test_requirements(assignment).get(test.test_code)
        lines = [
            row
            for row in assignment.payload["tests"]
            if row["required"] and row["code"] == test.test_code
        ]
        if (
            len(lines) != 1
            or not expected
            or content_hash(expected) != content_hash(test.requirement)
        ):
            return REQUIREMENT
        method = lines[0]["method"]
        revision = checklist.method
        frozen = test.spec.method
        if (
            method["revision_id"] != revision.pk
            or method["approved_hash"] != revision.approved_hash
            or checklist.method_hash != revision.approved_hash
            or digest(revision.approved_content) != revision.approved_hash
            or frozen.code != revision.method.code
            or frozen.revision != revision.version
        ):
            return METHOD
    except ValidationError, KeyError, TypeError:
        return REQUIREMENT
    return ""


def _batch(test):
    """Capture the current checks verbatim, never infer success from a checklist or a note."""
    method = test.spec.method
    batch = test.batch
    if not batch and not method.requires_batch:
        return {"status": "not required"}, "", ""
    if not batch:
        return (
            {"status": "missing"},
            "",
            "A QC batch is required. Add the test to a batch in Testing.",
        )
    record = {
        "id": batch.pk,
        "number": batch.number,
        "revision": batch.revision,
        "method_hash": batch.method_hash,
        "state": batch.state,
    }
    if (
        not method.requires_batch
        or batch.method_code != method.code
        or canonical_hash(batch.method) != batch.method_hash
        or batch.method_hash != canonical_hash(test.requirement["method"])
    ):
        return record | {"status": "mismatched"}, BATCH, ""
    status, rows = batch.qc_status()
    record.update(status=status, checks=[])
    for row in rows:
        check, result = row["check"], row["result"]
        record["checks"].append(
            {
                "code": check.code,
                "name": check.name,
                "result": result.pk if result else None,
                "value": result.value_text if result else "",
                "unit": result.unit if result else check.unit,
                "conforms": row["conforms"],
            }
        )
    if batch.state != QCBatch.State.OPEN:
        return record, "The linked QC batch is closed.", ""
    if status == "failed":
        return record, "Batch QC failed. Check the batch in Testing.", ""
    if status != "passed":
        return record, "", "Batch QC is incomplete. Complete the checks in Testing."
    return record, "", ""


def _resource_refusal(test, *, lock, equipment_ids, reagent_ids):
    if lock and (equipment_ids or reagent_ids):
        # A new step can cite a test's existing resources and record different
        # ones. Follow the bench order for their union before checking either.
        # Otherwise a step could lock a cited lot before equipment, or an older
        # lot before a newer lot selected for this step.
        used = lots.uses([test]).get(test.pk, [])
        if not used:
            return ""
        list(Equipment.objects.select_for_update().filter(pk__in=equipment_ids).order_by("pk"))
        laboratory._lock_lineage([*reagent_ids, *(pk for pk, _ in used)])
    return lots.review_refusal(test, lots.findings([test], lock=lock).get(test.pk, []))


def _native_refusal(test, current, *, lock, equipment_ids, reagent_ids):
    held = holding.of(test)
    if held and held.passed():
        return "The sample holding time ended before testing started. Check the test in Testing."
    return (
        (holding.review_refusal(test, held) if held else "")
        or testing.stage_refusal(test, current)
        or mass_variation.review_refusal(test)
        or mass_variation.recording_refusal(test, current)
        or _resource_refusal(test, lock=lock, equipment_ids=equipment_ids, reagent_ids=reagent_ids)
        or ""
    )


def _exceptions(test, current, batch):
    """Additional review facts, separate from the assignment and the native verdict."""
    evidence = {}
    if current:
        # A submitted result judged only on its mean can pass despite readings
        # outside the limits. Never present a passing result as a failure.
        evaluated = test.state in (AnalyticalTest.State.SUBMITTED, AnalyticalTest.State.REVIEWED)
        if not (evaluated and test.conforms):
            spec = test.judged_spec
            outside = [
                {"replicate": row.replicate, "value": row.value_text, "observation": row.pk}
                for row in current
                if spec.fails_alone(row.reading, row.replicate)
            ]
            if outside:
                evidence["outside"] = outside
        if corrections := testing.corrections(test):
            evidence["corrections"] = corrections
        # The reportable result stays in linked_test. A corrected mass, for example,
        # is recorded in the weighing unit even when the result is a percentage.
        if evidence and test.spec.reading_unit != test.spec.unit:
            evidence["reading_unit"] = test.spec.reading_unit
    if batch.get("checks"):
        checks = {check.code: check for check in test.batch.method_spec.qc_checks}
        earlier = test.batch.qc_results.filter(correction__isnull=False).select_related(
            "correction"
        )
        changes = []
        for row in earlier.order_by("check_code", "pk"):
            check = checks[row.check_code]
            changes.append(
                {
                    "name": check.name,
                    "original": row.pk,
                    "replacement": row.correction.pk,
                    "recorded": row.value_text,
                    "corrected_to": row.correction.value_text,
                    "unit": row.unit,
                    "outside_limits": not check.conforms(row.value),
                    "reason": row.correction.reason,
                }
            )
        if changes:
            evidence["qc_corrections"] = changes
    return evidence


@dataclass(frozen=True)
class Source:
    test: AnalyticalTest
    record: dict
    assignment: LotAssignment | None
    exceptions: dict

    def signing_evidence(self):
        # Keep the original reference shape. Existing approved reading links
        # still compare that full reference, including the exact QC revision.
        evidence = {"linked_test": self.record}
        if self.exceptions:
            evidence["linked_exceptions"] = self.exceptions
        return evidence

    def exact_requirement(self):
        """After the standard checks, distinguish a match from a source-only carry-over."""
        expected = sampling.assignment_test_requirements(self.assignment).get(self.test.test_code)
        return expected == self.test.requirement

    @property
    def token(self):
        return canonical_hash(self.signing_evidence() if self.exceptions else self.record)

    def refusal(self, action):
        if action in ("return", "cancel"):
            return ""
        if action == "open" and self.test.state != AnalyticalTest.State.OPEN:
            return OPEN
        if self.record["blocked"]:
            return self.record["blocked"]
        if self.test.state == AnalyticalTest.State.REVIEWED and action != "review":
            return "This test has already been reviewed."
        if action in ("submit", "review"):
            return self.record["preparation"]
        return ""

    def check(self, expected):
        if self.token != expected:
            raise ValidationError(STALE)

    def at_entry(self):
        """Retain the status at original entry, even if QC is completed later."""
        # The step form cites the batch and its status. The full checks are
        # shown and frozen when signing, once per signature.
        batch = self.record["batch"]
        return {
            "id": self.test.pk,
            "revision": self.test.revision,
            "batch": {key: value for key, value in batch.items() if key != "checks"},
            "preparation": {
                "missing": "A QC batch is required. None was assigned at this step.",
                "incomplete": "Batch QC was incomplete at this step.",
            }.get(batch["status"], ""),
        }


def _authors(test):
    # A return clears submitted_by. The worksheet still cites the same test
    # and can include notes from before that return.
    ids = gates.data_author_ids(test)
    ids.update(
        AuditEvent.objects.filter(
            object_type=test._meta.label_lower, object_id=str(test.pk), action="test.submitted"
        ).values_list("actor_id", flat=True)
    )
    return sorted(ids)


def read(test_id, checklist, *, lock=False, equipment_ids=(), reagent_ids=()):
    if checklist is None:
        raise ValidationError("A linked worksheet requires an approved checklist.")
    try:
        test = _test(test_id, lock)
    except AnalyticalTest.DoesNotExist as exc:
        raise ValidationError(DIRECT) from exc
    if not test.lot_id or not test.sample_id or test.sample.lot_id != test.lot_id:
        raise ValidationError(DIRECT)
    if lock:
        # Guided steps also take the method before any resource or qualification lock.
        checklist.method = lock_method(checklist.method_id)
    assignment = sampling.current_assignment(test.lot)
    mismatch = _assignment_refusal(test, checklist, assignment)
    batch, failed, preparation = _batch(test)
    current = list(test.current_observations())
    blocked = (
        testing.subject_refusal(test)
        or (
            f"This test is {test.get_state_display().lower()}."
            if test.state not in testing.COUNTING_STATES
            else ""
        )
        or mismatch
        or sample_refusal(test.sample, tested=True)
        or testing.supplier_refusal(test)
        or (
            "This test was reported by a contract laboratory."
            if any(o.contract for o in current)
            else ""
        )
        or failed
        or _native_refusal(
            test, current, lock=lock, equipment_ids=equipment_ids, reagent_ids=reagent_ids
        )
    )
    investigation = getattr(test, "triggered_investigation", None) or test.investigation
    record = {
        "id": test.pk,
        "revision": test.revision,
        "state": test.state,
        "code": test.test_code,
        "sample": test.sample_id,
        "lot": test.lot_id,
        "lot_revision": test.lot.revision,
        "lot_state": test.lot.state,
        "source": test.spec.source,
        "requirement_hash": test.requirement_hash,
        "assignment": assignment.pk if assignment else None,
        "assignment_hash": assignment.payload_hash if assignment else "",
        "method_id": checklist.method_id,
        "method_hash": checklist.method_hash,
        "method_code": test.spec.method.code,
        "method_version": test.spec.method.revision,
        "checklist": checklist.pk,
        "checklist_revision": checklist.revision,
        "checklist_version": checklist.version,
        "batch": batch,
        "blocked": blocked,
        "preparation": preparation,
        "reportable": test.reportable_display,
        **({"unit_plan": test.requirement["unit_plan"]} if test.spec.unit_plan else {}),
        "unit": test.spec.unit,
        "conforms": test.conforms,
        "statement": test.statement_label,
        "evaluated_at": test.evaluated_at.isoformat() if test.evaluated_at else None,
        "authors": _authors(test),
    }
    if investigation:
        record["investigation"] = {
            "id": investigation.pk,
            "revision": investigation.revision,
            "phase": investigation.phase,
            "outcome": investigation.outcome,
        }
    return Source(test, record, assignment, _exceptions(test, current, batch))
