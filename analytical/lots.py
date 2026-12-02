"""The reagent and standard lots a result rests on, checked again when it is reviewed and when it
counts toward a decision.

A result rests on the lots recorded with its current replicates (or with the plates they were
counted on) and with the current QC of its batch, each used at a known moment. The configured
bench (``contracts.bench``) checks each lot again for the day it was used, from the lot's record
as it stands now: a lot that was not fit for use that day never supports a result, and a lot
rejected since holds the result until a concluded impact assessment of that lot decides it.

- Review: refused while a lot was not fit or an assessment is pending; a conforming result found
  affected is returned for correction instead; a failing one is reviewed, so that its
  investigation can decide it. A refused review is audited (``test.review_refused``).
- Lot disposition, the acceptance of a stability pull and the conclusion of a reassessment: a
  conforming result that counts toward them blocks while a lot was not fit, an assessment is
  pending or one found it affected.

Without a bench, or with one that does not recheck lots, nothing is said.
"""

from django.core.exceptions import ValidationError
from django.db import transaction

from core.audit import record_event

from .contracts import bench
from .models import Observation, PlateSet, QCResult


class Refused(ValidationError):
    """A review refused for the lots the result rests on; ``findings`` say which."""

    def __init__(self, message, findings):
        super().__init__(message)
        self.findings = findings


def record_refusal(actor, test, refused):
    """Audit a review refused for its lots in its own transaction, after the review rolled
    back, so the refusal is kept (``test.review_refused``)."""
    with transaction.atomic():
        record_event(
            actor=actor,
            action="test.review_refused",
            obj=test,
            after={"lots": refused.findings},
            reason=refused.messages[0],
        )


def _reagents(evidence):
    items = evidence.get("reagents") if isinstance(evidence, dict) else None
    if not isinstance(items, list):
        return []
    found = []
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("id"), int):
            found.append(item["id"])
    return found


def uses(tests):
    """{test pk: [(reagent id, moment), ...]} of the lots the tests' results rest on: those
    recorded with their current replicates (with the plates a count was read from, when they
    went in) and with the current QC of their batches."""
    tests = list(tests)
    found = {test.pk: [] for test in tests}
    current = Observation.objects.filter(test__in=tests, correction__isnull=True).values_list(
        "test_id", "eligibility", "recorded_at", "plate_set_id"
    )
    plate_ids = {}
    for test_id, evidence, recorded_at, plate_set_id in current:
        if plate_set_id:
            # A count read from plates repeats the lots of the plates in its own evidence: they
            # were used when the plates went in, not when they were read.
            plate_ids[plate_set_id] = test_id
        else:
            found[test_id] += [(pk, recorded_at) for pk in _reagents(evidence)]
    for pk, evidence, started_at in PlateSet.objects.filter(pk__in=plate_ids).values_list(
        "pk", "eligibility", "started_at"
    ):
        found[plate_ids[pk]] += [(reagent, started_at) for reagent in _reagents(evidence)]
    by_batch = {}
    for test in tests:
        if test.batch_id:
            by_batch.setdefault(test.batch_id, []).append(test.pk)
    qc = QCResult.objects.filter(batch_id__in=by_batch, correction__isnull=True).values_list(
        "batch_id", "eligibility", "recorded_at"
    )
    for batch_id, evidence, recorded_at in qc:
        for test_id in by_batch[batch_id]:
            found[test_id] += [(pk, recorded_at) for pk in _reagents(evidence)]
    return {pk: pairs for pk, pairs in found.items() if pairs}


def findings(tests, lock=False):
    """{test pk: [finding, ...]} from the bench's ``recheck_lots`` for the tests with something
    to say (see ``config.integrations.LaboratoryBench.recheck_lots``). ``lock`` holds the lots
    until the caller's transaction ends."""
    used = uses(tests)
    if not used:
        return {}
    try:
        desk = bench()
    except ValidationError:
        return {}
    recheck = getattr(desk, "recheck_lots", None)
    return recheck(used, lock=lock) if recheck else {}


def _unfit(finding, whom):
    return (
        f"Lot {finding['lot']} was not fit for use on {finding['day']}, when {whom}: "
        + " ".join(finding["reasons"])
    )


def _via(finding):
    """The rejected lot, and the lot used when it was a solution prepared from it."""
    if finding["rejected"] == finding["lot"]:
        return f"lot {finding['rejected']}"
    return f"lot {finding['rejected']} (the source of {finding['lot']})"


def review_refusal(test, found):
    """Why the test's result is not reviewed for the lots it rests on, or None."""
    for finding in found:
        if finding["kind"] == "unfit":
            return _unfit(finding, "it was used for this result") + (
                " Return the test: the replicates are corrected with a lot fit for use."
            )
    for finding in found:
        if finding["kind"] == "pending":
            return (
                f"This result was recorded with {_via(finding)}, rejected since. It is reviewed "
                f"once a concluded impact assessment of {finding['rejected']} decides whether it "
                "was affected."
            )
    for finding in found:
        if finding["kind"] == "affected" and test.conforms:
            return (
                f"{finding['assessment']['label']}, the impact assessment of lot "
                f"{finding['rejected']}, found this result affected. Return the test: the "
                "replicates are corrected with a lot fit for use, or quality records that the "
                "test cannot be completed."
            )
    return None


def blockers(test, found):
    """Why a conforming result that counts toward a decision does not count yet, for the lots
    it rests on; empty when nothing stands in the way."""
    name = f"{test.label} {test.test_code}"
    problems = []
    for finding in found:
        if finding["kind"] == "unfit":
            problems.append(f"{name}: " + _unfit(finding, "it was used for the result"))
        elif finding["kind"] == "pending":
            problems.append(
                f"{name} was recorded with {_via(finding)}, rejected since: it counts once a "
                f"concluded impact assessment of {finding['rejected']} decides it was not "
                "affected."
            )
        elif finding["kind"] == "affected":
            problems.append(
                f"{name}: {finding['assessment']['label']} found it affected by "
                f"{_via(finding)}, rejected since. It does not count."
            )
    return problems


def gate_blockers(tests, found=None):
    """``blockers`` of several conforming results together, in test order. ``found`` are the
    ``findings`` of these tests (or more) when the caller read them already."""
    tests = sorted(tests, key=lambda test: test.pk)
    if found is None:
        found = findings(tests)
    return [problem for test in tests for problem in blockers(test, found.get(test.pk, []))]
