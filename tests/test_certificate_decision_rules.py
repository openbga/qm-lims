"""Certificates of results judged under a decision rule that states the laboratory's expanded
measurement uncertainty: each specification's statement is judged with its own rule (a guard band
of U moves its limits inside), the certificate prints how conformity is judged whenever a result
carries a rule, and the certificate data states the rule beside the limits. Frozen values only;
the testing path that freezes them is in analytical/tests/test_decision_rules.py."""

from decimal import Decimal
from types import SimpleNamespace

from django.template.loader import render_to_string

from analytical.contracts import Reading
from reporting import certificate_data, conformity
from tests.test_customer_certificates import FROZEN, SPEC, _line, _stated

RULE = {
    "rule": "guarded",
    "uncertainty": "0.8",
    "coverage_factor": "2",
    "basis": "Uncertainty budget UB-12 rev 3",
}


def _guarded(**changes):
    stated = {
        "lower_limit": "95.0",
        "upper_limit": "105.0",
        "replicates": 2,
        "replicate_limits": False,
        "decision_rule": dict(RULE),
    }
    return _line(**(stated | changes))


def _test():
    return SimpleNamespace(reportable_display="95.5", spec=None, investigation_id=None)


def test_a_statement_with_guarded_acceptance_judges_the_result_with_its_guard_band():
    readings = [Reading(value=Decimal("95.4")), Reading(value=Decimal("95.6"))]
    line = _guarded()
    statement = conformity._statement(SPEC, line, applied=False)
    assert statement["requirement"] == (
        "95.0 – 105.0 %; guarded acceptance, U = 0.8 % (k = 2): accepted from 95.8 to 104.2 % "
        "· rounded to 1 decimals"
    )
    judged = conformity._judge_test(_test(), readings, FROZEN, statement, line, SPEC, False)
    assert (judged["outcome"], judged["result"]) == (conformity.FAILS, "95.5 %")
    # The same statement without the rule accepts the result: the limits are as stated.
    plain = {k: v for k, v in line.items() if k != "decision_rule"}
    judged = conformity._judge_test(_test(), readings, FROZEN, statement, plain, SPEC, False)
    assert judged["outcome"] == conformity.CONFORMS
    # Simple acceptance states U and does not move the limits.
    simple = _guarded(decision_rule={**RULE, "rule": "simple"})
    judged = conformity._judge_test(_test(), readings, FROZEN, statement, simple, SPEC, False)
    assert judged["outcome"] == conformity.CONFORMS


def test_a_suppliers_result_is_judged_with_the_statements_guard_band():
    line = _guarded()
    statement = conformity._statement(SPEC, line, applied=False)
    for value, outcome in (("95.5", conformity.FAILS), ("95.8", conformity.CONFORMS)):
        judged = conformity._judge_stated(_stated(value), FROZEN, statement, line, SPEC, False)
        assert judged["outcome"] == outcome, judged


def _result(**changes):
    return {
        "test": 1,
        "test_code": "assay",
        "name": "Assay",
        "sample": "SYN-S1",
        "method": {"code": "synthetic-m", "revision": 1},
        "replicates": [{"value": "100.0"}, {"value": "100.4"}],
        "reportable": "100.2",
        "unit": "%",
        "lower_limit": "95.0",
        "upper_limit": "105.0",
        "lower_inclusive": True,
        "upper_inclusive": True,
        "acceptance": "95.0 to 105.0 %; guarded acceptance, U = 0.8 % (k = 2): accepted from "
        "95.8 to 104.2 %",
        "review": None,
        "decision_rule": {**RULE, "acceptance_lower": "95.8", "acceptance_upper": "104.2"},
        **changes,
    }


def _snapshot(*results):
    return {
        "lot": {"number": "SYN-MU-LOT", "material": "Synthetic", "received_at": None},
        "rules": {"code": "syn", "version": 1, "required_tests": ["assay"]},
        "native": {"analytical": {"results": list(results)}},
    }


def _printed(snapshot):
    return " ".join(render_to_string("reporting/_certificate.html", {"snapshot": snapshot}).split())


def test_the_certificate_prints_the_rule_and_how_conformity_is_judged():
    text = _printed(_snapshot(_result()))
    assert "guarded acceptance, U = 0.8 % (k = 2): accepted from 95.8 to 104.2 %" in text
    assert "How conformity is judged." in text
    assert "Measurement uncertainty is taken into account only where" in text
    without = _result(acceptance="95.0 to 105.0 %")
    del without["decision_rule"]
    assert "How conformity is judged." not in _printed(_snapshot(without))


def test_the_certificate_data_states_the_rule_beside_the_limits():
    item = certificate_data._laboratory_result(_result())
    assert item["limits"]["decision_rule"] == {
        **RULE,
        "acceptance_lower": "95.8",
        "acceptance_upper": "104.2",
    }
    without = _result()
    del without["decision_rule"]
    assert "decision_rule" not in certificate_data._laboratory_result(without)["limits"]
