"""Results of a line that states the laboratory's expanded measurement uncertainty U and its
decision rule (oq.test-requirement/7) on PostgreSQL: under guarded acceptance a result conforms
only when it lies at least U inside every limit, the reportable value after its rounding and each
replicate where the line judges them, and a less-than reading too; a result in the guard band
opens an investigation like any result that does not conform; simple acceptance states U and does
not move the limits; the release evidence and the test's page carry the rule; and a payload the
rule cannot be applied to is held."""

import copy
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from analytical import gates, services
from analytical.contracts import Reading, parse_requirement
from analytical.fixtures import METHODS, requirement_payload
from analytical.models import Investigation

from .conftest import fresh, login, record, review, submit

pytestmark = pytest.mark.django_db(transaction=True)


def test_the_payload_states_the_rule_and_its_acceptance_limits():
    guarded = parse_requirement(requirement_payload("assay_guarded"))
    assert guarded.is_guarded and guarded.acceptance_limits == (Decimal("95.8"), Decimal("104.2"))
    assert guarded.acceptance == (
        "95.0 to 105.0 % label claim; guarded acceptance, U = 0.8 % label claim (k = 2): "
        "accepted from 95.8 to 104.2 % label claim"
    )
    simple = parse_requirement(requirement_payload("assay_simple_u"))
    assert not simple.is_guarded
    assert simple.acceptance_limits == (Decimal("95.0"), Decimal("105.0"))
    assert simple.acceptance == (
        "95.0 to 105.0 % label claim; simple acceptance, U = 0.8 % label claim (k = 2)"
    )
    upper = parse_requirement(requirement_payload("impurity_guarded"))
    assert upper.acceptance_limits == (None, Decimal("0.47"))
    assert upper.acceptance.endswith("accepted at most 0.47 % label claim")
    # A line that states no uncertainty is judged as it always was.
    assay = parse_requirement(requirement_payload("assay"))
    assert assay.decision is None and assay.acceptance_limits == (assay.lower, assay.upper)


@pytest.mark.parametrize(
    ("changes", "rule", "message"),
    [
        ({"result_type": "count"}, {}, "Only a numeric result"),
        ({}, {"uncertainty": "0.85"}, "at most the 1 decimal place results are rounded to"),
        ({}, {"uncertainty": "1" * 21}, "more than 20 digits"),
        ({}, {"uncertainty": "0"}, "greater than zero"),
        ({}, {"uncertainty": "0.123456789"}, "more than 8 decimal places"),
        ({}, {"coverage_factor": "11"}, "coverage factor k is from 1 to 10"),
        ({}, {"coverage_factor": "2.0001"}, "more than 3 decimal places"),
        ({}, {"basis": ""}, "Name the record"),
        (
            {},
            {"rule": "guarded rejection"},
            "Choose simple acceptance, guarded acceptance or a non-binary",
        ),
        ({}, {"uncertainty": "5.1"}, "leaves no result that could be accepted"),
        ({"lower_inclusive": False}, {"uncertainty": "5"}, "leaves no result"),
    ],
)
def test_a_rule_that_cannot_be_applied_is_held(changes, rule, message):
    payload = requirement_payload("assay_guarded")
    payload.update(changes)
    payload["decision_rule"].update(rule)
    with pytest.raises(ValidationError, match=message):
        parse_requirement(payload)


def test_the_rule_is_part_of_the_payload_shape():
    payload = requirement_payload("assay_guarded")
    for broken in (
        {k: v for k, v in payload["decision_rule"].items() if k != "basis"},
        {**payload["decision_rule"], "note": "extra"},
        None,
    ):
        with pytest.raises(ValidationError):
            parse_requirement({**copy.deepcopy(payload), "decision_rule": broken})
    without = {k: v for k, v in payload.items() if k != "decision_rule"}
    with pytest.raises(ValidationError, match="Requirement"):
        parse_requirement(without)
    # A result counted on plates or in tubes states no uncertainty in the unit of its count.
    plates = {**copy.deepcopy(payload), "method": copy.deepcopy(METHODS["SYN-TAMC"])}
    with pytest.raises(ValidationError, match="counted on plates or in tubes"):
        parse_requirement(plates)


def test_guarded_acceptance_judges_every_value_the_limits_judge():
    spec = parse_requirement(requirement_payload("assay_guarded"))
    # Rounded half up to one decimal before the comparison: 95.75 is 95.8, accepted.
    assert spec.evaluate([Decimal("95.8"), Decimal("95.8")])[3] is True
    assert spec.evaluate([Decimal("95.75"), Decimal("95.85")])[3] is False  # 95.75 alone is not
    assert spec.evaluate([Decimal("95.7"), Decimal("95.7")])[3] is False  # inside 95.0, in the band
    assert spec.evaluate([Decimal("104.2"), Decimal("104.2")])[3] is True
    assert spec.evaluate([Decimal("104.3"), Decimal("104.1")])[3] is False  # one replicate
    impurity = parse_requirement(requirement_payload("impurity_guarded"))
    # Judged on the mean only: 0.465 rounds to 0.47, accepted; 0.475 rounds to 0.48, not.
    assert impurity.evaluate([Decimal("0.46"), Decimal("0.47")])[3] is True
    assert impurity.evaluate([Decimal("0.47"), Decimal("0.48")])[3] is False
    # A less-than reading conforms only when its value is within the acceptance limit.
    assert impurity.conforms(Reading(value=Decimal("0.47"), qualifier="<")) is True
    assert impurity.conforms(Reading(value=Decimal("0.48"), qualifier="<")) is False
    # A reading never evaluated fails on its own when it lies in the guard band.
    assert impurity.fails_alone(Reading(value=Decimal("0.49"))) is True
    simple = parse_requirement(requirement_payload("assay_simple_u"))
    assert simple.evaluate([Decimal("95.0"), Decimal("95.0")])[3] is True


@pytest.fixture
def guarded_lot(people, make_lot):
    lot, sample = make_lot("SYN-MU-1", tests=("assay_guarded", "assay_simple_u"))
    created, holds = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    return lot, {t.test_code: t for t in created}


def test_a_result_in_the_guard_band_does_not_conform_and_is_investigated(
    client, people, guarded_lot
):
    _, tests = guarded_lot
    test = record(people, tests["assay_guarded"], "95.4", "95.6")
    # Inside the specification's limits, in the guard band: shown as outside before submission.
    assert services.outside_limits(fresh(test)) == ["95.4", "95.6"]
    submitted, investigation = submit(people, test)
    assert (submitted.reportable_text, submitted.conforms) == ("95.5", False)
    assert investigation.trigger == (
        "Out-of-specification assay_guarded: reportable 95.5 % label claim not accepted under "
        "guarded acceptance, accepted from 95.8 to 104.2 % label claim (U = 0.8 % label claim, "
        "k = 2)"
    )
    assert Investigation.objects.get(test=submitted).is_open
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "guarded acceptance, U = 0.8 % label claim (k = 2)" in page
    assert "accepted from 95.8 to 104.2 % label claim" in page


def test_an_accepted_result_keeps_the_rule_in_the_release_evidence(people, guarded_lot):
    lot, tests = guarded_lot
    for code, values in (("assay_guarded", ("100.0", "100.4")), ("assay_simple_u", ("95.0",) * 2)):
        test = record(people, tests[code], *values)
        submitted, investigation = submit(people, test)
        assert investigation is None and submitted.conforms is True
        review(people, test)
    results = {r["test_code"]: r for r in gates.lot_evidence(lot)["results"]}
    assert results["assay_guarded"]["decision_rule"] == {
        "rule": "guarded",
        "uncertainty": "0.8",
        "coverage_factor": "2",
        "basis": "Uncertainty budget UB-SYN-1 rev 2",
        "acceptance_lower": "95.8",
        "acceptance_upper": "104.2",
    }
    assert results["assay_guarded"]["lower_limit"] == "95.0"  # the specification's limit
    assert results["assay_simple_u"]["decision_rule"]["acceptance_lower"] == "95.0"
    assert results["assay_simple_u"]["acceptance"].endswith(
        "simple acceptance, U = 0.8 % label claim (k = 2)"
    )


def test_evidence_of_a_line_without_a_rule_keeps_its_shape(people, make_lot):
    lot, sample = make_lot("SYN-MU-2", tests=("water",))
    (test,), _ = services.assign_tests(actor=people["analyst"], sample=sample, reason="Required")
    record(people, test, "0.42")
    submit(people, test)
    review(people, test)
    (result,) = gates.lot_evidence(lot)["results"]
    assert "decision_rule" not in result


def test_a_replicate_in_the_guard_band_is_named_by_the_investigation(people, guarded_lot):
    _, tests = guarded_lot
    # The reportable 104.2 is accepted; replicate 1, 104.3, lies in the guard band.
    test = record(people, tests["assay_guarded"], "104.3", "104.1")
    submitted, investigation = submit(people, test)
    assert (submitted.reportable_text, submitted.conforms) == ("104.2", False)
    assert investigation.trigger.startswith(
        "Out-of-specification assay_guarded: replicate 1 104.3 % label claim not accepted under "
        "guarded acceptance, accepted from 95.8 to 104.2 % label claim"
    )


def test_a_line_compared_exactly_takes_a_u_of_any_precision():
    payload = requirement_payload("assay_guarded")
    payload.update(reporting_decimals=None)
    payload["decision_rule"].update(uncertainty="0.85")
    spec = parse_requirement(payload)
    assert spec.acceptance_limits == (Decimal("95.85"), Decimal("104.15"))
