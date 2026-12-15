"""A certificate reports each marked line once, the complete lot record retains every result."""

import json
from copy import deepcopy
from decimal import Decimal

import pytest

from catalog.tests.factories import PIN
from reporting import certificate_data, evidence, services
from sampling.tests.container_cases import (
    assign,
    collect,
    complete,
    configure,
    qualify,
    receive,
    release,
    version,
)
from tests.test_customer_certificates import flat
from tests.test_lot_record_export import export, section, unpack

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("approved_issuer")]


def issued(data, scope=""):
    lot = data["lot"]
    _, digest, blockers = services.preview(lot, scope)
    assert not blockers
    report = services.issue_report(
        actor=data["people"]["author"],
        pin=PIN,
        lot=lot,
        recipient=f"Synthetic {scope or 'general'} packaging",
        evidence_hash=digest,
        reason="Certificate of synthetic evidence",
        scope=scope,
    )
    certificate = report.versions.get()
    assert bytes(certificate.pdf).startswith(b"%PDF-")
    return certificate.snapshot


def prepared(data, scopes=None, total=2):
    qualify(data)
    lot = receive(data, scopes=scopes)
    collect(data, lot, "C1", "C2", total=total)
    tests, holds = assign(data, lot)
    assert tests and not holds
    for test in tests:
        complete(data, test)
    data["lot"] = release(data, lot)
    return data


def test_reduced_count_and_reference_from_disposition_not_the_current_plan(people):
    data = prepared(
        configure(people, basis="fixed", parameter=Decimal("2"), procedure="SYN-VAL-02"),
        total=6,
    )
    snapshot = issued(data)
    text = flat(snapshot)
    assert text.count("Conforms, 2 of 6 containers") == 1
    assert "SYN-VAL-02" in text
    assert "SYN-CAP-01-C1" not in text
    encoded = certificate_data.build(snapshot)
    (result,) = encoded["results"]
    assert result["reportable"] == "Conforms, 2 of 6 containers"
    assert result["container_summary"] == {
        "count": 2,
        "total": 6,
        "required": 2,
        "validated_procedure": "SYN-VAL-02",
    }
    assert result["sample"] is None and not result["replicates"]
    assert len(result["reviews"]) == 2
    assert {r["container"] for r in result["reviews"]} == {"C1", "C2"}
    for label in ("C1", "C2"):
        meaning = f"Test identity reviewed for container {label}"
        assert meaning in text and any(s["meaning"] == meaning for s in encoded["signatures"])
    assert "Plan minimum 2 containers" in text
    assert "SYN-CAP-01-C1" not in json.dumps(encoded)
    assert len(encoded["signatures"]) == 4  # two independent reviews, disposition and issue
    # An incomplete group cannot be certified even with a signed disposition.
    for missing in ("count", "proof", "review", "container"):
        altered = deepcopy(snapshot)
        facts = altered["native"]["analytical"]
        if missing == "count":
            facts["container_checks"][0]["count"] = 1
        elif missing == "proof":
            del facts["container_checks"]
        elif missing == "review":
            del facts["results"][0]["review"]
        else:
            facts["results"][0]["container"] = "C2"
        assert evidence.blockers(altered), missing


def test_two_scopes_state_only_the_lines_they_cover_and_the_full_lot_keeps_both(people):
    data = configure(people)
    version(data, scope="market", code="finish", name="Finish")
    prepared(data, ["general", "market"])
    snapshot = issued(data)
    assert flat(snapshot).count("Conforms, 2 of 2 containers") == 2
    encoded = certificate_data.build(snapshot)
    assert {r["test"] for r in encoded["results"]} == {"identity", "finish"}
    assert len(encoded["results"]) == len(encoded["conformity"]) == 2
    one = issued(data, "market")
    assert flat(one).count("Conforms, 2 of 2 containers") == 1
    assert "syn-caps-general" not in flat(one)
    encoded = certificate_data.build(one)
    (result,) = encoded["results"]
    assert result["test"] == "finish"
    assert result["conformity"]["result"] == "Conforms, 2 of 2 containers"
    assert len(encoded["signatures"]) == 4
    assert "syn-caps-general" not in json.dumps(encoded)


def test_export_preserves_the_link_from_each_container_to_its_own_results(people):
    data = prepared(configure(people))
    _, _, files = unpack(export(data))
    record = json.loads(files["record.json"])
    sources = section(record, "sample_sources")["records"]
    assert {row["fields"]["identifier"] for row in sources} == {"C1", "C2"}
    lot = section(record, "lot")["records"][0]["fields"]
    facts = lot["disposition_evidence"]["analytical"]
    assert {r["container"] for r in facts["results"]} == {"C1", "C2"}
    assert len(facts["container_checks"][0]["containers"]) == 2


def test_a_scope_checks_each_numeric_result_before_grouping_the_count(people):
    from catalog.tests.factories import approve, numeric_line, specification
    from sampling import services as sampling

    data = configure(people)
    qualify(data)
    for scope, upper in [("site", "102.0"), ("market", "101.0")]:
        _, revision = specification(
            people["author"], data["material"], code=f"syn-cap-{scope}", scope=scope
        )
        numeric_line(
            people["author"],
            revision,
            data["method"],
            code="finish",
            high=upper,
            per_container=True,
            reporting_decimals=1,
            decision_rule="non_binary",
            uncertainty=Decimal("0.5"),
            coverage_factor=Decimal("2"),
            uncertainty_basis="Synthetic uncertainty reference",
        )
        approve(revision, people["approver"])
    lot = receive(data, scopes=["general", "site", "market"])
    decision = sampling.decision_preview(lot)
    sampling.decide_conflicts(
        actor=people["approver"],
        pin=PIN,
        lot=lot,
        expected_revision=lot.revision,
        reason="Apply the site statement",
        choices={"finish": "site"},
        basis=decision.basis,
    )
    collect(data, lot, "C1", "C2", total=2)
    tests, holds = assign(data, lot)
    assert not holds and len(tests) == 4
    for test in tests:
        value = Decimal("101.8") if test.sample.reference.endswith("-C1") else Decimal("100")
        complete(data, test, value=value)
    data["lot"] = release(data, lot)
    _, _, refused = services.preview(data["lot"], "market")
    assert any("C1 finish" in issue and "does not meet" in issue for issue in refused)
    snapshot = issued(data)
    encoded = certificate_data.build(snapshot)
    row = next(r for r in encoded["results"] if r["test"] == "finish")
    assert row["limits"]["decision_rule"]["statement"] == "conditional_pass"
    assert "Conditional pass" in flat(snapshot) and "Does not conform" in flat(snapshot)
    scoped = issued(data, "site")
    (row,) = certificate_data.build(scoped)["results"]
    assert row["conformity"]["statement"] == "conditional_pass"
    assert row["conformity"]["result"] == "Conforms, 2 of 2 containers"
    assert "market" not in json.dumps(row)


def test_information_only_scope_counts_containers_without_claiming_conformity(people):
    from catalog import services as catalog
    from catalog.tests.factories import approve, specification
    from reporting.models import ReportVersion
    from reporting.tests.test_certificate_pdf import pdf_text
    from sampling import services as sampling

    data = configure(people, basis="fixed", parameter=Decimal("2"), procedure="SYN-TEST")
    qualify(data)
    author = people["author"]
    _, info = specification(author, data["material"], code="syn-info", scope="info")
    catalog.add_test_line(
        actor=author,
        revision=info,
        reason="Informational line",
        code="identity",
        name="Identity",
        method=data["method"],
        result_type="qualitative",
        expected_text="Matches drawing",
        expected_result="conforms",
        required=False,
        max_retests=2,
    )
    approve(info, people["approver"])
    lot = receive(data, scopes=["general", "info"])
    preview = sampling.decision_preview(lot)
    sampling.decide_conflicts(
        actor=people["approver"],
        pin=PIN,
        lot=lot,
        expected_revision=lot.revision,
        reason="Apply the general requirement",
        choices={"identity": "general"},
        basis=preview.basis,
    )
    collect(data, lot, "C1", "C2", total=6)
    tests, holds = assign(data, lot)
    assert len(tests) == 2 and not holds
    for test in tests:
        complete(data, test)
    data["lot"] = release(data, lot)
    snapshot = issued(data, "info")
    (result,) = certificate_data.build(snapshot)["results"]
    assert result["conformity"]["outcome"] == "information"
    assert result["conformity"]["result"] == "2 of 6 containers"
    assert result["reportable"] is None
    pdf = bytes(ReportVersion.objects.get().pdf)
    for text in [flat(snapshot), " ".join(pdf_text(pdf).split())]:
        assert "For information" in text
        assert "2 of 6 containers" in text
        assert "Conforms, 2 of 6" not in text
