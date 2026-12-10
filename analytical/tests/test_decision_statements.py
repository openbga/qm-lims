"""Decision rules beyond simple and guarded acceptance with a guard band of U, on PostgreSQL: a
guard band w = r U with a stated multiplier, rounded up to the precision of the results, and the
non-binary statement of ILAC-G8:09/2019 4.2.3 (pass, conditional pass, conditional fail, fail),
under which conformity follows the specification's limits; the statement is shown on the test,
its status and the lot's testing page, recorded in the submission's audit event, named by the
investigation of a conditional fail and frozen into the release evidence; a frozen guard band
that is not r U rounded up is held."""

import copy
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from analytical import gates, services
from analytical.contracts import Reading, parse_requirement
from analytical.fixtures import requirement_payload
from analytical.models import Investigation
from core import decision_rules
from core.decision_rules import CONDITIONAL_FAIL, CONDITIONAL_PASS, FAIL, PASS
from core.models import AuditEvent

from .conftest import fresh, login, record, review, submit

pytestmark = pytest.mark.django_db(transaction=True)


def statement_of(spec, *values):
    return spec.statement([Decimal(v) for v in values])


@pytest.mark.parametrize(
    ("values", "statement"),
    [
        (("100.0", "100.0"), PASS),
        (("95.8", "95.8"), PASS),  # at the pass limit, which the inclusive 95.0 includes
        (("104.2", "104.2"), PASS),
        (("95.7", "95.7"), CONDITIONAL_PASS),
        (("95.0", "95.0"), CONDITIONAL_PASS),  # at the limit itself
        (("105.0", "105.0"), CONDITIONAL_PASS),
        (("94.9", "94.9"), CONDITIONAL_FAIL),
        (("94.2", "94.2"), CONDITIONAL_FAIL),  # beyond the limit by exactly w
        (("105.8", "105.8"), CONDITIONAL_FAIL),
        (("94.1", "94.1"), FAIL),
        (("105.9", "105.9"), FAIL),
        # The reportable 100.1 passes; one replicate is a conditional fail, the line judges both.
        (("95.1", "105.1"), CONDITIONAL_FAIL),
        # Rounded half up before the statement: 95.75 is 95.8, a pass; each replicate is not.
        (("95.75", "95.75"), CONDITIONAL_PASS),
    ],
)
def test_a_non_binary_rule_states_each_result_by_its_guard_band(values, statement):
    spec = parse_requirement(requirement_payload("assay_non_binary"))
    assert spec.is_non_binary and not spec.is_guarded
    # Conformity is judged against the specification's limits, as under simple acceptance.
    assert spec.acceptance_limits == (Decimal("95.0"), Decimal("105.0"))
    assert statement_of(spec, *values) == statement
    conforms = spec.evaluate([Decimal(v) for v in values])[3]
    assert conforms is (statement in decision_rules.CONFORMING)


def test_the_statement_follows_every_value_the_limits_judge():
    payload = requirement_payload("assay_non_binary")
    payload["replicate_limits"] = False
    mean_only = parse_requirement(payload)
    # Only the reportable mean is judged: 95.1 and 105.1 give 100.1, a pass.
    assert statement_of(mean_only, "95.1", "105.1") == PASS
    # Limits that exclude their boundary: a value at the limit is a conditional fail, one at the
    # pass limit a conditional pass.
    payload = requirement_payload("assay_non_binary")
    payload.update(lower_inclusive=False, upper_inclusive=False)
    exclusive = parse_requirement(payload)
    assert statement_of(exclusive, "105.0", "105.0") == CONDITIONAL_FAIL
    assert statement_of(exclusive, "104.2", "104.2") == CONDITIONAL_PASS
    assert statement_of(exclusive, "104.1", "104.1") == PASS
    assert exclusive.evaluate([Decimal("105.0")] * 2)[3] is False


def test_a_less_than_reading_is_stated_by_its_value():
    payload = requirement_payload("assay_non_binary")
    payload.update(lower_limit=None, upper_limit="0.50", reporting_decimals=2)
    payload["decision_rule"].update(uncertainty="0.05", guard_band="0.05")
    impurity = parse_requirement(payload)
    below = Reading(value=Decimal("0.40"), qualifier="<")
    near = Reading(value=Decimal("0.48"), qualifier="<")
    over = Reading(value=Decimal("0.52"), qualifier="<")
    assert impurity.statement([below, below]) == PASS
    assert impurity.statement([below, near]) == CONDITIONAL_PASS
    assert impurity.statement([below, over]) == CONDITIONAL_FAIL
    assert impurity.evaluate([below, over])[3] is False
    # "<0.50" against "less than 0.50" lies below the limit: it conforms, as a conditional pass.
    payload["upper_inclusive"] = False
    exclusive = parse_requirement(payload)
    at_limit = Reading(value=Decimal("0.50"), qualifier="<")
    assert exclusive.evaluate([below, at_limit])[3] is True
    assert exclusive.statement([below, at_limit]) == CONDITIONAL_PASS
    assert exclusive.statement([Reading(value=Decimal("0.45"), qualifier="<")] * 2) == PASS
    # Against a lower limit a less-than reading cannot be shown to conform: a fail.
    assay = parse_requirement(requirement_payload("assay_non_binary"))
    assert assay.statement([Reading(value=Decimal("99"), qualifier="<")] * 2) == FAIL


def test_a_guard_band_other_than_u_moves_the_acceptance_limits_by_w():
    wide = parse_requirement(requirement_payload("assay_guarded_wide"))
    assert wide.acceptance_limits == (Decimal("96.2"), Decimal("103.8"))
    assert wide.acceptance == (
        "95.0 to 105.0 % label claim; guarded acceptance, U = 0.8 % label claim (k = 2), "
        "guard band w = 1.5 U = 1.2 % label claim: accepted from 96.2 to 103.8 % label claim"
    )
    assert wide.evaluate([Decimal("96.2")] * 2)[3] is True
    assert wide.evaluate([Decimal("96.1")] * 2)[3] is False
    # Guarded acceptance with w = U keeps the words and the frozen shape it always had.
    guarded = parse_requirement(requirement_payload("assay_guarded"))
    assert guarded.decision.content().keys() == decision_rules.KEYS
    assert "guard band" not in guarded.acceptance


def test_the_guard_band_is_r_u_rounded_up_to_the_precision_of_the_results():
    rule = decision_rules.make("guarded", "0.8", "2", "UB-1", "0.83", 1)
    assert rule.band == Decimal("0.7")  # 0.664 rounded up
    assert rule.band_text("%") == (
        "guard band w = 0.83 U = 0.7 %, rounded up to the precision of the results"
    )
    exact = decision_rules.make("guarded", "0.8", "2", "UB-1", "0.83", None)
    assert exact.band == Decimal("0.664")
    payload = requirement_payload("assay_guarded")
    payload["decision_rule"].update(multiplier="0.83", guard_band="0.7")
    assert parse_requirement(payload).acceptance_limits == (Decimal("95.7"), Decimal("104.3"))
    # A frozen w that is not r U rounded up to the line's precision is held.
    for band in ("0.6", "0.8", "0.664"):
        broken = copy.deepcopy(payload)
        broken["decision_rule"]["guard_band"] = band
        with pytest.raises(ValidationError, match="guard band w"):
            parse_requirement(broken)


@pytest.mark.parametrize("decimals", [None, 0, 1, 2, 3, 4, 5, 6, 7, 8])
@pytest.mark.parametrize("rule", ["guarded", "non_binary"])
def test_every_rule_the_catalog_makes_is_parsed_back_as_made(rule, decimals):
    places = 8 if decimals is None else decimals
    for uncertainty in (Decimal(1).scaleb(-places), Decimal("1.7"), Decimal("0.25")):
        if decimals is not None and -uncertainty.as_tuple().exponent > decimals:
            continue
        for multiplier in (None, "0.01", "0.83", "1.25", "3"):
            try:
                made = decision_rules.make(rule, uncertainty, "2", "UB-1", multiplier, decimals)
            except decision_rules.DecisionRuleError as exc:
                # Only an exact line can refuse: r U finer than 8 decimal places.
                assert decimals is None and "more than 8 decimal places" in str(exc)
                continue
            parsed = decision_rules.parse(made.content())
            assert parsed == made
            assert decision_rules.band_problem(parsed, decimals) == ""


@pytest.mark.parametrize(
    "rule",
    [
        # Guarded acceptance with w = U has one frozen form: the four keys.
        {"rule": "guarded", "multiplier": "1", "guard_band": "0.8"},
        # Numbers are frozen in their plain form only.
        {"multiplier": "1.0"},
        {"guard_band": "0.80"},
        {"multiplier": "1E0"},
    ],
)
def test_a_rule_frozen_in_another_form_is_held(rule):
    payload = requirement_payload("assay_non_binary")
    payload["decision_rule"].update(rule)
    with pytest.raises(ValidationError):
        parse_requirement(payload)


@pytest.mark.parametrize(
    ("rule", "message"),
    [
        ({"multiplier": "3.01", "guard_band": "2.5"}, "at most 3"),
        ({"multiplier": "0", "guard_band": "0"}, "greater than 0"),
        ({"multiplier": "1.005", "guard_band": "0.9"}, "more than 2 decimal places"),
        ({"rule": "simple"}, "Only a rule with a guard band"),
        ({"guard_band": "x"}, "not a decimal"),
        (
            {"uncertainty": "1.7", "multiplier": "3", "guard_band": "5.1"},
            "leaves no result that could pass",
        ),
    ],
)
def test_a_non_binary_rule_that_cannot_be_applied_is_held(rule, message):
    payload = requirement_payload("assay_non_binary")
    payload["decision_rule"].update(rule)
    with pytest.raises(ValidationError, match=message):
        parse_requirement(payload)


def test_a_non_binary_rule_states_its_guard_band():
    payload = requirement_payload("assay_non_binary")
    payload["decision_rule"] = {
        k: v for k, v in payload["decision_rule"].items() if k not in ("multiplier", "guard_band")
    }
    with pytest.raises(ValidationError, match="non-binary statement states its guard band"):
        parse_requirement(payload)


@pytest.fixture
def statement_lot(people, make_lot):
    lot, sample = make_lot("SYN-NB-1", tests=("assay_non_binary", "assay_guarded_wide"))
    created, holds = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    return lot, {t.test_code: t for t in created}


def test_a_conditional_pass_conforms_and_is_shown_as_such(client, people, statement_lot):
    lot, tests = statement_lot
    test = record(people, tests["assay_non_binary"], "95.4", "95.6")
    # Inside the limits: nothing is outside them before submission.
    assert services.outside_limits(fresh(test)) == []
    submitted, investigation = submit(people, test)
    assert investigation is None
    assert (submitted.reportable_text, submitted.conforms) == ("95.5", True)
    assert submitted.statement == CONDITIONAL_PASS
    event = AuditEvent.objects.get(action="test.submitted", object_id=str(test.pk))
    assert event.after["statement"] == CONDITIONAL_PASS
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "Statement of conformity" in page
    assert "Conditional pass" in page
    assert "guard band w = 0.8 % label claim" in page
    assert "Awaiting review · conditional pass" in page
    review(people, test)
    listing = client.get(reverse("analytical:lot_testing", args=[lot.pk])).content.decode()
    assert "Reviewed · conditional pass" in listing
    (result,) = [
        r for r in gates.lot_evidence(lot)["results"] if r["test_code"] == "assay_non_binary"
    ]
    assert result["decision_rule"] == {
        "rule": "non_binary",
        "uncertainty": "0.8",
        "coverage_factor": "2",
        "basis": "Uncertainty budget UB-SYN-1 rev 2",
        "multiplier": "1",
        "guard_band": "0.8",
        "acceptance_lower": "95.0",
        "acceptance_upper": "105.0",
        "statement": CONDITIONAL_PASS,
    }


def test_a_pass_reads_as_any_conforming_result(client, people, statement_lot):
    _, tests = statement_lot
    test = record(people, tests["assay_non_binary"], "100.0", "100.2")
    submitted, _ = submit(people, test)
    assert submitted.statement == PASS
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "Awaiting review · conditional" not in page
    assert "Statement of conformity" in page


def test_a_conditional_fail_is_out_of_specification_and_investigated(people, statement_lot):
    _, tests = statement_lot
    test = record(people, tests["assay_non_binary"], "105.3", "105.5")
    submitted, investigation = submit(people, test)
    assert (submitted.reportable_text, submitted.conforms) == ("105.4", False)
    assert submitted.statement == CONDITIONAL_FAIL
    assert investigation.trigger == (
        "Out-of-specification assay_non_binary: reportable 105.4 % label claim, stated as a "
        "conditional fail under a non-binary decision rule (guard band w = 0.8 % label claim)"
    )
    assert Investigation.objects.get(test=submitted).is_open


def test_a_replicate_that_fails_is_named_by_the_investigation(people, statement_lot):
    _, tests = statement_lot
    # The reportable 99.7 passes; replicate 1, 105.4, is a conditional fail and replicate 2,
    # 94.0, beyond 95.0 by more than w, a fail: the investigation names the one stated worst.
    test = record(people, tests["assay_non_binary"], "105.4", "94.0")
    submitted, investigation = submit(people, test)
    assert (submitted.reportable_text, submitted.conforms) == ("99.7", False)
    assert submitted.statement == FAIL
    assert investigation.trigger == (
        "Out-of-specification assay_non_binary: replicate 2 94.0 % label claim, stated as a "
        "fail under a non-binary decision rule (guard band w = 0.8 % label claim)"
    )


def test_a_result_inside_a_wide_guard_band_names_w(people, statement_lot):
    _, tests = statement_lot
    test = record(people, tests["assay_guarded_wide"], "96.0", "96.0")
    submitted, investigation = submit(people, test)
    assert submitted.conforms is False and submitted.statement is None
    assert investigation.trigger == (
        "Out-of-specification assay_guarded_wide: reportable 96.0 % label claim not accepted "
        "under guarded acceptance, accepted from 96.2 to 103.8 % label claim (U = 0.8 % label "
        "claim, k = 2, w = 1.5 U)"
    )
