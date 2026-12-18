"""Uniformity of dosage units by mass variation: the assay result A a test's units are judged with.

A line of mass variation (``core.stage_tests``, ``oq.stage-table/5``) names the line whose result
is A, the content of the drug substance in percent of the label claim found by the assay of a
representative sample. Testing takes A from the assay result that counts for the same material:
the same sample's lineage for the testing of a lot (the sample a resample answers for), the same
stability pull or the same reassessment. It counts when it is reviewed and conforms, its own
investigation (if any) invalidated the original, and no investigation of that lineage is open or
confirmed a failure; exactly one such result must exist. Until then units weighed here can be
recorded but not judged, and the test cannot be submitted. For a contract report the stated A
must match this result at entry. The assay checked against the report stays with each mass.

The submission freezes A on the test (``assay_result``) with the result; review judges the units
with the frozen value and refuses a conforming result whose A no longer counts, so that it is
returned and judged again. The lot's gate and the outcome of a pull or a reassessment do not
count a reviewed result of mass variation whose A no longer counts (``blocker``), and replacing a
lot's requirements supersedes a result whose assay test it supersedes (``analytical.replacement``).
Every change to an assay result locks the lot, pull or reassessment the submission and the review
lock too, so A is read consistently under that lock.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Q

from . import lots as reagent_lots
from .contracts import entered_number
from .models import AnalyticalTest, Investigation

STATE = AnalyticalTest.State


def _root(test, by_pk):
    while test.kind != AnalyticalTest.Kind.ORIGINAL:
        test = by_pk[test.parent_id]
    return test


def _material(test):
    """The material the test answers for and, for a lot, the tests of its lineage's codes:
    (words, [tests of the subject]) with the sample's lineage resolved by the caller."""
    if test.pull_id is not None:
        return f"stability pull {test.pull.label}", AnalyticalTest.objects.filter(
            pull_id=test.pull_id
        )
    if test.reassessment_id is not None:
        return test.material_text, AnalyticalTest.objects.filter(
            reassessment_id=test.reassessment_id
        )
    if test.cleaning_sample_id is not None:
        return test.material_text, AnalyticalTest.objects.filter(
            cleaning_sample_id=test.cleaning_sample_id
        )
    return "", AnalyticalTest.objects.filter(lot_id=test.lot_id)


def lineage(test, code):
    """(the tests of ``code`` that answer for the same material as ``test``, the material in
    words)."""
    words, found = _material(test)
    tests = list(found.select_related("sample").order_by("pk"))
    if test.lot_id is None:
        return [t for t in tests if t.test_code == code], words
    by_pk = {t.pk: t for t in tests}
    root = _root(by_pk.get(test.pk, test), by_pk)
    same = [t for t in tests if t.test_code == code and _root(t, by_pk).sample_id == root.sample_id]
    return same, f"sample {root.sample.reference}"


def _counting(tests):
    """(the tests that count, the reason none can yet) among one lineage of the assay code."""
    ids = [t.pk for t in tests]
    parents = {t.investigation_id for t in tests if t.investigation_id}
    related = {
        inv.pk: inv
        for inv in Investigation.objects.filter(Q(test_id__in=ids) | Q(pk__in=parents)).order_by(
            "pk"
        )
    }
    for inv in related.values():
        if inv.is_open:
            return [], f"{inv.label} is open on it"
        if inv.outcome == Investigation.Outcome.CONFIRMED:
            return [], f"{inv.label} confirmed an out-of-specification result"
    counting = [
        t
        for t in tests
        if t.state == STATE.REVIEWED
        and t.conforms
        and t.reportable_value is not None
        and (
            t.investigation_id is None
            or related[t.investigation_id].outcome == Investigation.Outcome.INVALIDATED
        )
    ]
    return counting, ""


def assay_source(test):
    """(the test whose result is A, None), or (None, why no assay result counts for ``test``).
    A result held for a reagent or standard lot it rests on (``lots.gate_blockers``) does not
    count, as at the lot's disposition."""
    spec = test.spec
    code = spec.assay_code
    tests, material = lineage(test, code)
    counting, why = _counting(tests)
    if why:
        return None, (
            f"The assay result A of {material} cannot be used yet: {code} {why}. The content "
            "of each unit is estimated from it."
        )
    if not counting:
        return None, (
            f"No reviewed conforming {code} result counts for {material} yet. The content of each "
            "unit is estimated from it (the assay result A); the units are judged once it does."
        )
    if len(counting) > 1:
        labels = ", ".join(f"{t.label} ({t.reportable_display})" for t in counting)
        return None, (
            f"More than one {code} result counts for {material}: {labels}. The assay result A is "
            "one result, so the units cannot be judged."
        )
    source = counting[0]
    if held := reagent_lots.gate_blockers([source]):
        return None, (
            f"The assay result A of {material} cannot be used yet: {' '.join(held)} The content "
            "of each unit is estimated from it."
        )
    assay = source.spec
    if assay.result_type != "numeric" or assay.is_staged or assay.unit != spec.unit:
        return None, (
            f"{source.label} {code} is not a numeric result in {spec.unit} judged on its "
            "replicates, so it cannot be the assay result A."
        )
    return source, None


def frozen(source):
    """The assay result A as frozen on the test at submission."""
    return {
        "test": source.pk,
        "label": source.label,
        "test_code": source.test_code,
        "value": source.spec.format_value(source.reportable_value),
        "unit": source.spec.unit,
    }


def report_assay(record, expected_assay_id, reported_assay):
    """Bind the reviewed test shown at entry to A as printed on the outside report."""
    if type(expected_assay_id) is not int or expected_assay_id != record["test"]:
        raise ValidationError("The assay result changed. Reload and check the report again.")
    try:
        value, text = entered_number(reported_assay, "the assay result A on the report")
    except ValidationError as exc:
        raise ValidationError({"reported_assay": exc.messages}) from exc
    if value != Decimal(record["value"]):
        raise ValidationError(
            {
                "reported_assay": f"The assay result on the report must match {described(record)} "
                "exactly. Check which assay the laboratory used."
            }
        )
    return {"result": record, "reported": text}


def assay_for_units(test, current):
    """The assay to judge these units with. Never apply a replacement assay to a report
    that was checked against the previous one, even if they have the same value."""
    source, refusal = assay_source(test)
    if refusal:
        return None, refusal
    record = frozen(source)
    for observation in current:
        contract = observation.contract
        if contract is not None and contract.get("assay", {}).get("result") != record:
            return None, (
                "The assay result used for this report changed. Check the report against "
                f"{described(record)} and correct the contract laboratory result."
            )
    return record, None


def assay_value(test):
    """A as the test's units are judged with it: frozen at submission, or the one that counts
    now; None while none does."""
    if test.assay_result:
        return Decimal(test.assay_result["value"])
    if test.state != STATE.OPEN:
        # Closed before submission (or evaluated without one): judged with no assay result.
        return None
    record, _ = assay_for_units(test, test.current_observations())
    return None if record is None else Decimal(record["value"])


def recording_refusal(test, current):
    """Why no further mass is recorded on a test of mass variation now, or None: while no assay
    result A counts, only the units of the first stage are weighed, since whether more are
    needed depends on the acceptance value of the first. Shared by the page and the locked
    service."""
    spec = test.judged_spec
    if not spec.is_mass_variation or spec.assay is not None:
        return None
    first = spec.stages.stages[0].units
    if len(current) < first:
        return None
    return (
        f"The {first} units of stage 1 are recorded. Whether more are weighed depends on their "
        f"acceptance value, which needs the assay result A of {spec.assay_code}: record further "
        "units once it counts."
    )


def described(record):
    """The frozen assay result in words, e.g. "T-12 assay 99.2 % of label claim"."""
    return f"{record['label']} {record['test_code']} {record['value']} {record['unit']}".strip()


def review_refusal(test):
    """Why a conforming result of mass variation cannot be reviewed: the assay result A it was
    judged with no longer counts, or another does. A failing result is reviewed as any other;
    its investigation decides it."""
    if not test.spec.is_mass_variation or not test.assay_result or not test.conforms:
        return None
    source, why = assay_source(test)
    record = test.assay_result
    if source is not None and frozen(source) == record:
        return None
    now = why or f"{described(frozen(source))} counts now"
    return (
        f"This result was judged with the assay result A of {described(record)}, which no "
        f"longer counts: {now.rstrip('.')}. Return it for correction, so that its units are "
        "judged again."
    )


def blocker(test, counting):
    """Why a reviewed conforming result of mass variation does not count, or None: the assay
    result A frozen on it is not among ``counting`` ({test code: ids of the results that count
    for the same material}). Only a result of mass variation has an assay result frozen."""
    record = test.assay_result
    if not record or record["test"] in counting.get(record["test_code"], ()):
        return None
    return (
        f"{test.label} {test.test_code} was judged with the assay result A of "
        f"{described(record)}, which no longer counts."
    )
