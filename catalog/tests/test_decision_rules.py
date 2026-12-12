"""The laboratory's expanded measurement uncertainty U and the decision rule on a specification
line: entered on the add-test form, checked by the services, the database and again at approval,
audited, frozen into the oq.test-requirement/7 payload, told apart from a statement without it,
and shown on the specification's pages. A line that states none keeps its content and payload."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.urls import reverse

from analytical.contracts import parse_requirement
from catalog import forms as catalog_forms
from catalog import services
from catalog.models import SpecificationTest
from core import stage_tests
from core.models import AuditEvent
from sampling.templatetags.sampling_tags import decision_text

from .factories import PASSWORD, approve, material, method_revision, numeric_line, specification

pytestmark = pytest.mark.django_db(transaction=True)

GUARDED = {
    "decision_rule": "guarded",
    "uncertainty": Decimal("0.8"),
    "coverage_factor": Decimal("2"),
    "uncertainty_basis": "Uncertainty budget UB-12 rev 3",
}


@pytest.fixture
def draft(people):
    method = method_revision(people["author"], code="hplc-assay")
    approved = approve(method, people["approver"])
    mat = material(people["author"], code="syn-chem-001", kind="finished_product")
    _, revision = specification(people["author"], mat, code="spec-chem", stage="finished")
    return mat, revision, approved.method


def guarded_line(people, revision, method, low="95.0", high="105.0", **changes):
    return numeric_line(
        people["author"],
        revision,
        method,
        low=low,
        high=high,
        **({"reporting_decimals": 1} | GUARDED | changes),
    )


def form_data(method, **changes):
    data = {
        "code": "assay",
        "name": "Assay",
        "method": str(method.pk),
        "position": "1",
        "result_type": "numeric",
        "unit": "%",
        "lower_limit": "95.0",
        "lower_inclusive": "on",
        "upper_limit": "105.0",
        "upper_inclusive": "on",
        "reporting_decimals": "1",
        "required": "on",
        "replicates": "2",
        "replicate_limits": "on",
        "max_retests": "1",
        "decision_rule": "guarded",
        "uncertainty": "0.8",
        "coverage_factor": "2",
        "uncertainty_basis": "Uncertainty budget UB-12 rev 3",
        "reason": "Assay agreed with the customer under guarded acceptance",
    }
    data.update(changes)
    return data


def test_the_form_takes_the_rule_and_refuses_an_incomplete_one(draft):
    _, _, method = draft
    form = catalog_forms.TestLineForm(form_data(method))
    assert form.is_valid(), form.errors
    assert {k: form.cleaned_data[k] for k in GUARDED} == GUARDED
    plain = catalog_forms.TestLineForm(
        form_data(
            method, decision_rule="simple", uncertainty="", coverage_factor="", uncertainty_basis=""
        )
    )
    assert plain.is_valid(), plain.errors
    assert plain.cleaned_data["uncertainty"] is None
    for changes, field, message in [
        ({"uncertainty": ""}, "uncertainty", "Guarded acceptance needs"),
        (
            {"decision_rule": "simple", "uncertainty": ""},
            "coverage_factor",
            "only with the expanded uncertainty",
        ),
        ({"coverage_factor": ""}, "coverage_factor", "Enter the coverage factor"),
        ({"uncertainty_basis": "  "}, "uncertainty_basis", "Name the record"),
    ]:
        form = catalog_forms.TestLineForm(form_data(method, **changes))
        assert not form.is_valid()
        assert message in " ".join(form.errors[field]), form.errors


def test_a_guarded_line_is_added_audited_approved_and_frozen(people, draft):
    mat, revision, method = draft
    line = guarded_line(people, revision, method)
    rule = {
        "rule": "guarded",
        "uncertainty": "0.8",
        "coverage_factor": "2",
        "basis": "Uncertainty budget UB-12 rev 3",
    }
    assert line.content()["decision_rule"] == rule
    event = AuditEvent.objects.filter(action="specification_revision.test_added").latest(
        "occurred_at"
    )
    assert event.after["decision_rule"] == rule
    assert line.limit_text == (
        "95 – 105 %; guarded acceptance, U = 0.8 % (k = 2): accepted from 95.8 to 104.2 %"
    )
    approved = approve(revision, people["approver"])
    assert approved.approved_content["tests"][0]["decision_rule"] == rule
    (frozen,) = services.resolve_requirements(material=mat, stage="finished")["tests"]
    payload = services.test_requirement(frozen, "catalog:spec-chem@v1")
    assert payload["schema"] == "oq.test-requirement/7" and payload["decision_rule"] == rule
    spec = parse_requirement(payload)
    assert spec.acceptance_limits == (Decimal("95.8"), Decimal("104.2"))
    # The approved line, and its rule, cannot change.
    with pytest.raises(DatabaseError), transaction.atomic():
        SpecificationTest.objects.filter(pk=line.pk).update(uncertainty=Decimal("0.5"))


def test_a_line_without_uncertainty_keeps_its_content_and_payload(people, draft):
    _, revision, method = draft
    line = numeric_line(people["author"], revision, method, code="assay")
    assert "decision_rule" not in line.content()
    assert (line.decision_rule, line.uncertainty, line.decision) == ("simple", None, None)
    payload = services.test_requirement(
        line.content()
        | {"method": {"code": method.code, "version": 1, "requires_batch": False, "qc_checks": []}},
        "x",
    )
    assert payload["schema"] == "oq.test-requirement/1" and "decision_rule" not in payload


def test_simple_acceptance_states_u_without_moving_the_limits(people, draft):
    _, revision, method = draft
    line = guarded_line(people, revision, method, decision_rule="simple")
    assert line.limit_text == "95 – 105 %; simple acceptance, U = 0.8 % (k = 2)"
    spec = parse_requirement(
        services.test_requirement(
            line.content()
            | {
                "method": {
                    "code": method.code,
                    "version": 1,
                    "requires_batch": False,
                    "qc_checks": [],
                }
            },
            "x",
        )
    )
    assert spec.acceptance_limits == (Decimal("95.0"), Decimal("105.0"))


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"uncertainty": Decimal("5.1")}, "uncertainty", "leaves no result"),
        ({"uncertainty": Decimal("0")}, "uncertainty", "greater than zero"),
        ({"coverage_factor": Decimal("0.5")}, "coverage_factor", "from 1 to 10"),
        ({"coverage_factor": None}, "coverage_factor", "Enter the coverage factor"),
        ({"uncertainty_basis": ""}, "uncertainty_basis", "Name the record"),
        (
            {"decision_rule": "rejection"},
            "decision_rule",
            "Choose simple acceptance, guarded acceptance or a non-binary",
        ),
        ({"uncertainty": Decimal("0.85")}, "uncertainty", "at most the 1 decimal place"),
        (
            {"result_type": "count", "unit": "CFU/g", "low": None, "high": "100"},
            "uncertainty",
            "Only a numeric test",
        ),
    ],
)
def test_the_services_refuse_a_rule_that_cannot_be_applied(people, draft, changes, field, message):
    _, revision, method = draft
    limits = {key: changes.pop(key) for key in ("low", "high") if key in changes}
    with pytest.raises(ValidationError) as caught:
        guarded_line(people, revision, method, **limits, **changes)
    assert message in " ".join(caught.value.message_dict[field])
    assert not revision.tests.exists()


def test_the_database_refuses_a_rule_without_its_uncertainty(people, draft):
    _, revision, method = draft
    line = numeric_line(people["author"], revision, method, code="assay")
    rule = {"uncertainty": Decimal("0.8"), "coverage_factor": 2, "uncertainty_basis": "UB"}
    for changes in (
        {"decision_rule": "guarded"},
        {"uncertainty": Decimal("0.8")},  # without k and where it was evaluated
        {**rule, "uncertainty": Decimal("-1")},
        {**rule, "coverage_factor": Decimal("10.5")},
        {**rule, "stages": {"schema": "oq.stage-table/1"}},
        {
            **rule,
            "result_type": "qualitative",
            "unit": "",
            "lower_limit": None,
            "upper_limit": None,
            "expected_result": "conforms",
            "expected_text": "Conforms",
        },
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            SpecificationTest.objects.filter(pk=line.pk).update(**changes)


def test_a_line_judged_in_stages_states_no_rule(people, draft):
    _, revision, method = draft
    stages = stage_tests.preset(stage_tests.IMMEDIATE, Decimal("80"), None, "%")
    with pytest.raises(ValidationError) as caught:
        guarded_line(
            people,
            revision,
            method,
            low="80",
            high=None,
            reporting_decimals=0,
            replicates=6,
            replicate_limits=False,
            stages=stages,
            uncertainty=Decimal("1"),
        )
    assert "judged by its table" in " ".join(caught.value.message_dict["decision_rule"])


def test_the_payload_helper_judges_against_the_acceptance_limits(people, draft):
    _, revision, method = draft
    content = guarded_line(people, revision, method).content()
    # The lot's requirements page states the rule of a frozen line, and nothing for another.
    assert decision_text(content) == (
        "guarded acceptance, U = 0.8 % (k = 2): accepted from 95.8 to 104.2 %"
    )
    assert decision_text({"code": "assay"}) == ""
    assert not services.conforms(content, "95.7") and services.conforms(content, "95.8")
    plain = {k: v for k, v in content.items() if k != "decision_rule"}
    assert services.conforms(plain, "95.7")


def test_a_method_that_counts_plates_states_no_uncertainty(people, draft):
    _, revision, _ = draft
    counting = method_revision(people["author"], code="tamc-plates")
    services.set_plate_count(
        actor=people["author"],
        revision=counting,
        reason="Plates",
        medium="Synthetic agar",
        plates=2,
        rule="harmonised",
        count_limit=250,
        temperature_low=Decimal("30"),
        temperature_high=Decimal("35"),
        min_hours=72,
        max_hours=120,
    )
    approved = approve(counting, people["approver"])
    with pytest.raises(ValidationError) as caught:
        guarded_line(people, revision, approved.method)
    assert "counted on plates or in tubes" in " ".join(caught.value.message_dict["method"])


def test_statements_that_differ_in_their_rule_say_so(people, draft):
    _, revision, method = draft
    guarded_line(people, revision, method)
    approve(revision, people["approver"])
    line = revision.tests.get().content() | {
        "method": {"code": method.code, "version": 1, "requires_batch": False, "qc_checks": []},
        "required": True,
    }
    without = {k: v for k, v in line.items() if k != "decision_rule"}
    assert services._differences([line, without]) == ["measurement uncertainty and decision rule"]
    assert not services.same_requirement(line, without)
    elsewhere = {**line, "decision_rule": {**line["decision_rule"], "basis": "UB-12 rev 4"}}
    assert not services.same_requirement(line, elsewhere)
    # Two statements that read alike are told apart by where U was evaluated.
    statements = [
        {"name": "Assay", "text": services.statement_text(item), "required": True}
        for item in (line, elsewhere)
    ]
    services._tell_apart(statements, [line, elsewhere])
    assert statements[0]["text"].endswith(
        "measurement uncertainty: U = 0.8 (k = 2), Uncertainty budget UB-12 rev 3"
    )
    assert statements[1]["text"].endswith("UB-12 rev 4")


def test_the_add_test_page_adds_a_guarded_line_and_the_version_page_shows_it(client, people, draft):
    _, revision, method = draft
    client.login(username=people["author"].username, password=PASSWORD)
    url = reverse("catalog:test_new", args=[revision.pk])
    page = client.get(url).content.decode()
    assert "Measurement uncertainty and decision rule" in page
    assert "Expanded uncertainty U" in page and "Where U was evaluated" in page
    response = client.post(url, form_data(method))
    assert response.status_code == 302, response.content.decode()[:2000]
    line = revision.tests.get()
    assert (line.decision_rule, line.uncertainty, line.coverage_factor) == (
        "guarded",
        Decimal("0.8"),
        Decimal("2"),
    )
    text = client.get(reverse("catalog:specification_revision", args=[revision.pk])).content
    assert "guarded acceptance, U = 0.8 % (k = 2): accepted from 95.8 to 104.2 %" in text.decode()
    refused = client.post(url, form_data(method, code="assay-2", uncertainty="5.1"))
    assert refused.status_code == 422
    assert "leaves no result that could be accepted" in refused.content.decode()


def test_limits_that_no_rounded_result_can_meet_are_refused(people, draft):
    """Exclusive limits one rounding step apart leave no rounded result inside them, with or
    without a guard band; one step more leaves one."""
    from core import decision_rules

    between = decision_rules.rounded_values_between
    assert not between(Decimal("95.0"), Decimal("95.1"), False, False, 1)
    assert between(Decimal("95.0"), Decimal("95.2"), False, False, 1)
    assert between(Decimal("95.0"), Decimal("95.1"), False, False, 2)
    assert between(Decimal("95.0"), Decimal("95.1"), False, False, None)
    assert not between(Decimal("95.05"), Decimal("95.05"), True, True, 1)
    assert between(Decimal("95.05"), Decimal("95.15"), True, True, 1)
    _, revision, method = draft
    exclusive = {"lower_inclusive": False, "upper_inclusive": False}
    with pytest.raises(ValidationError, match="No result rounded to 1 decimal place"):
        numeric_line(
            people["author"],
            revision,
            method,
            low="95.0",
            high="95.1",
            reporting_decimals=1,
            **exclusive,
        )
    with pytest.raises(ValidationError, match="no result rounded to 1 decimal place"):
        guarded_line(
            people,
            revision,
            method,
            low="95.0",
            high="95.3",
            uncertainty=Decimal("0.1"),
            **exclusive,
        )
    guarded_line(
        people, revision, method, low="95.0", high="95.4", uncertainty=Decimal("0.1"), **exclusive
    )
