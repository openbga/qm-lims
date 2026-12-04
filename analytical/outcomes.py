"""What the tests of a stability pull or a reassessment show, once they are decided.

A pull and a reassessment hold tests of their own that name no lot. Each is concluded with a
signature once every test it requires has a reviewed result and no investigation is open, and
that signature freezes the outcome those results give against the acceptance criteria frozen on
them. This module reads the tests and investigations a caller passes and judges them the same
way for both; the caller decides which test codes are required and what else it freezes. A
failing result that an investigation confirmed is an outcome, not an obstacle. A conforming
result does not count while a lot it rests on blocks it (``lots``), and an isolate picked from a
test that has no reviewed current identification is work still to do (``isolates``).
"""

from core.models import ElectronicSignature

from . import isolates as test_isolates
from . import lots as reagent_lots
from . import mass_variation
from .contracts import reported_source
from .models import AnalyticalTest, Investigation, Observation, PlateSet, RawDataFile

STATE = AnalyticalTest.State
CONFORMS, FAILS = "conforms", "fails"


def signature(object_type, object_id, meaning):
    """The latest signature of a record with this meaning, as frozen evidence, or None."""
    found = (
        ElectronicSignature.objects.filter(
            object_type=object_type, object_id=str(object_id), meaning=meaning
        )
        .order_by("-signed_at", "-pk")
        .first()
    )
    if found is None:
        return None
    return {
        "id": found.pk,
        "signer": found.signer_name,
        "meaning": found.meaning,
        "signed_at": found.signed_at.isoformat(),
        "revision": found.revision,
        "content_hash": found.content_hash,
    }


def code_outcome(lineage, investigations):
    """(outcome, the tests whose results are reported, blockers) for one test code.

    ``lineage`` is the code's original test with its reruns, retests and repeats. The outcome
    is ``conforms`` when a reviewed conforming result stands (its own investigation, if any,
    invalidated the original), ``fails`` when an investigation confirmed an
    out-of-specification result, and "" while that is not decided.
    """
    blockers = []
    for test in lineage:
        if test.state == STATE.OPEN:
            blockers.append(f"{test.label} {test.test_code} is incomplete.")
        elif test.state == STATE.SUBMITTED:
            blockers.append(f"{test.label} {test.test_code} awaits independent review.")
    reviewed = [test for test in lineage if test.state == STATE.REVIEWED]
    related = {
        inv.pk: inv
        for inv in investigations
        if inv.test_id in {test.pk for test in lineage}
        or inv.pk in {test.investigation_id for test in lineage}
    }
    if any(inv.outcome == Investigation.Outcome.CONFIRMED for inv in related.values()):
        # Every reviewed result of the lineage stands with the confirmed failure.
        return FAILS, reviewed, blockers
    standing = [
        test
        for test in reviewed
        if test.conforms
        and (
            test.investigation_id is None
            or related[test.investigation_id].outcome == Investigation.Outcome.INVALIDATED
        )
    ]
    if standing:
        return CONFORMS, standing, blockers
    if not blockers and not any(inv.is_open for inv in related.values()):
        blockers.append(f"{lineage[0].test_code}: no reviewed result.")
    return "", reviewed, blockers


def results(codes, tests, investigations, lot_findings=None, isolates=None):
    """(blockers, rows, outcome) for the required test ``codes``.

    ``rows`` has one entry for each code: its ``outcome``, the ``tests`` whose results are
    reported and the whole ``lineage``. ``outcome`` is ``conforms`` or ``fails`` once every
    code is decided and nothing blocks, else "". A code of mass variation whose assay failed
    and that has no result is ``not_judged`` (with the reason): no assay result A can ever count
    for it, so it neither blocks nor decides; the failing assay decides. ``lot_findings`` are
    ``lots.findings`` and ``isolates`` the ``isolates.isolates_of`` of the tests when the caller
    read them for several subjects at once.
    """
    blockers = [f"{inv.label} is open: {inv.trigger}." for inv in investigations if inv.is_open]
    rows, reasons_of = [], {}
    for code in codes:
        lineage = [test for test in tests if test.test_code == code]
        if not lineage:
            reasons_of[code] = [f"{code}: no test is assigned."]
            rows.append({"test_code": code, "outcome": "", "tests": [], "lineage": []})
            continue
        outcome, reported, reasons = code_outcome(lineage, investigations)
        reasons_of[code] = reasons
        rows.append({"test_code": code, "outcome": outcome, "tests": reported, "lineage": lineage})
    failed = {row["test_code"] for row in rows if row["outcome"] == FAILS}
    for row in rows if failed else ():
        assay = row["lineage"][0].spec.assay_code if row["lineage"] else ""
        if assay in failed and row["outcome"] == "" and not row["tests"]:
            row["not_judged"] = (
                f"{row['test_code']} is not judged: its assay result A comes from {assay}, "
                "which failed."
            )
            reasons_of[row["test_code"]] = []
    for row in rows:
        blockers.extend(reasons_of[row["test_code"]])
    # A conforming result counts only while every lot it rests on stands checked again.
    blockers.extend(
        reagent_lots.gate_blockers(
            (test for row in rows if row["outcome"] == CONFORMS for test in row["tests"]),
            lot_findings,
        )
    )
    # A result of mass variation counts only while the assay result A it was judged with does.
    standing = {
        row["test_code"]: {test.pk for test in row["tests"]}
        for row in rows
        if row["outcome"] == CONFORMS
    }
    for row in rows:
        if row["outcome"] != CONFORMS:
            continue
        for test in row["tests"]:
            if reason := mass_variation.blocker(test, standing):
                blockers.append(reason)
    # Every isolate picked from the tests has a reviewed identification first.
    if isolates is None:
        isolates = test_isolates.isolates_of_tests(tests)
    blockers.extend(test_isolates.blockers(isolates))
    outcomes = {row["outcome"] for row in rows if not row.get("not_judged")}
    if "" in outcomes or blockers:
        overall = ""
    else:
        overall = FAILS if FAILS in outcomes else CONFORMS
    return blockers, rows, overall


def excluded(test):
    """A test of the lineage whose result is not reported. One recorded as not completed
    carries the readings and cause its record froze, so a failure found only there is kept."""
    row = {"test": test.pk, "kind": test.kind, "state": test.state}
    if test.state == STATE.NOT_COMPLETED:
        record = test.not_completed_record
        row["not_completed"] = {
            "cause": record["cause"],
            "recorded": record["recorded"],
            "outside_limits": record["outside_limits"],
            "corrections": record.get("corrections", []),
            "follow_up": record["follow_up"],
            "signature": signature("analytical.analyticaltest", test.pk, "not_completed"),
        }
    return row


def reported(test):
    """A reviewed result as frozen evidence: the reportable value with the criterion, the
    requirement and the method frozen on the test, its review and its contract laboratory."""
    spec = test.spec
    source = reported_source(list(test.current_observations()))
    return {
        "test": test.pk,
        "kind": test.kind,
        "reportable": test.reportable_display,
        "unit": spec.unit,
        "conforms": test.conforms,
        "acceptance": spec.acceptance,
        "requirement_source": spec.source,
        "requirement_hash": test.requirement_hash,
        "method": {"code": spec.method.code, "revision": spec.method.revision},
        "review": signature("analytical.analyticaltest", test.pk, "reviewed"),
        **(
            {
                "contract_laboratory": {
                    "code": source["laboratory"].get("code"),
                    "name": source["laboratory"].get("name"),
                    "report_number": source["report"].get("number"),
                    "report_date": source["report"].get("date"),
                }
            }
            if source
            else {}
        ),
        # Present only for a result judged in stages: the stage it was decided at.
        **({"stage": stage} if (stage := test.stage_record()) else {}),
    }


def frozen_rows(rows):
    """The ``rows`` of ``results`` as frozen evidence, one entry for each required code."""
    return [
        {
            "test_code": row["test_code"],
            "name": row["lineage"][0].spec.name if row["lineage"] else "",
            "outcome": row["outcome"],
            "tests": [reported(test) for test in row["tests"]],
            "excluded_tests": [excluded(t) for t in row["lineage"] if t not in row["tests"]],
            # Present only for a code of mass variation left unjudged by its failing assay.
            **({"not_judged": row["not_judged"]} if row.get("not_judged") else {}),
        }
        for row in rows
    ]


def frozen_investigations(investigations):
    return [
        {
            "investigation": inv.label,
            "test": inv.test_id,
            "trigger": inv.trigger,
            "outcome": inv.outcome,
            "assignable_cause": inv.assignable_cause,
            "closed_at": inv.closed_at.isoformat() if inv.closed_at else None,
            "conclusion": signature("analytical.investigation", inv.pk, "concluded"),
        }
        for inv in investigations
    ]


def work_in_progress(tests, investigations):
    """Why the tests' evidence is still in progress, one reason each, or []: a test awaits
    review, an open one already holds an observation, plates or a raw-data file, an
    investigation is open, or an isolate picked from a test awaits identification or its review.
    An open test that holds nothing is not work in progress, also when it has a place in a QC
    batch: batch rejection leaves such a test of a closed subject as it is."""
    tests = list(tests.order_by("pk"))
    worked = (
        set(Observation.objects.filter(test__in=tests).values_list("test_id", flat=True))
        | set(RawDataFile.objects.filter(test__in=tests).values_list("test_id", flat=True))
        | set(PlateSet.objects.filter(test__in=tests).values_list("test_id", flat=True))
    )
    reasons = []
    for test in tests:
        if test.state == STATE.SUBMITTED:
            reasons.append(f"{test.label} {test.test_code} awaits independent review.")
        elif test.state == STATE.OPEN and test.pk in worked:
            reasons.append(
                f"{test.label} {test.test_code} holds results or raw data that were not submitted."
            )
    open_investigations = investigations.filter(
        phase__in=[Investigation.Phase.LABORATORY, Investigation.Phase.FULL]
    ).order_by("pk")
    reasons += [f"{inv.label} is open: {inv.trigger}." for inv in open_investigations]
    return reasons + test_isolates.blockers(test_isolates.isolates_of_tests(tests))


def failed(rows):
    """Whether a reviewed result of the rows does not conform, or an investigation confirmed a
    failure: such a result is never left unconcluded."""
    return any(
        row["outcome"] == FAILS or any(test.conforms is False for test in row["tests"])
        for row in rows
    )
