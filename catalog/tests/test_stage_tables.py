"""Acceptance tables in stages on specification lines: built by the add-test form from a harmonised
table and the line's limits, checked by the services and again at approval, frozen into the
oq.test-requirement/6 payload, and shown on the specification's pages."""

from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.urls import reverse

from analytical.contracts import parse_requirement
from catalog import forms as catalog_forms
from catalog import services
from catalog.models import SpecificationTest
from core import stage_tests
from core.models import AuditEvent, ElectronicSignature

from .factories import PASSWORD, approve, material, method_revision, numeric_line, specification

pytestmark = pytest.mark.django_db(transaction=True)


def table(kind=stage_tests.IMMEDIATE, lower=Decimal("80"), upper=None, unit="%"):
    return stage_tests.preset(kind, lower, upper, unit)


def staged_line(actor, revision, method, code="dissolution", low="80", high=None, **extra):
    fields = {
        "unit": "%",
        "reporting_decimals": 0,
        "replicates": 6,
        "replicate_limits": False,
        "stages": table(lower=None if low is None else Decimal(low)),
        **extra,
    }
    return numeric_line(actor, revision, method, code=code, low=low, high=high, **fields)


@pytest.fixture
def draft(people):
    method = method_revision(people["author"], code="diss-uv")
    approved = approve(method, people["approver"])
    mat = material(people["author"], code="syn-tablet-001", kind="finished_product")
    _, revision = specification(people["author"], mat, code="spec-tablet", stage="finished")
    return mat, revision, approved.method


def form_data(method, **changes):
    data = {
        "code": "dissolution",
        "name": "Dissolution, 30 minutes",
        "method": str(method.pk),
        "position": "1",
        "result_type": "numeric",
        "unit": "%",
        "lower_limit": "80",
        "lower_inclusive": "on",
        "upper_limit": "",
        "upper_inclusive": "on",
        "reporting_decimals": "0",
        "stage_table": stage_tests.IMMEDIATE,
        "required": "on",
        "replicates": "1",
        "replicate_limits": "on",
        "max_retests": "1",
        "reason": "Dissolution of the tablet",
    }
    data.update(changes)
    return data


def test_the_form_builds_the_table_and_sets_the_replicates(draft):
    _, _, method = draft
    form = catalog_forms.TestLineForm(form_data(method))
    assert form.is_valid(), form.errors
    data = form.cleaned_data
    assert "stage_table" not in data
    assert data["stages"] == table()
    assert (data["replicates"], data["replicate_limits"]) == (6, False)
    plain = catalog_forms.TestLineForm(form_data(method, stage_table=""))
    assert plain.is_valid(), plain.errors
    assert plain.cleaned_data["stages"] is None and plain.cleaned_data["replicates"] == 1


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"unit": "mg/g"}, "percent of the labelled content"),
        ({"upper_limit": "100"}, "Q as the lower limit"),
        ({"stage_table": stage_tests.ACID}, "acid-stage limit as the upper limit"),
        (
            {"result_type": "count", "unit": "count"},
            "Only a numeric test is judged in stages",
        ),
    ],
)
def test_the_form_refuses_a_table_the_limits_do_not_fit(draft, changes, message):
    _, _, method = draft
    form = catalog_forms.TestLineForm(form_data(method, **changes))
    assert not form.is_valid()
    assert message in " ".join(form.errors["stage_table"])


def test_a_staged_line_is_added_audited_approved_and_frozen(people, draft):
    mat, revision, method = draft
    line = staged_line(people["author"], revision, method)
    event = AuditEvent.objects.filter(action="specification_revision.test_added").latest(
        "occurred_at"
    )
    assert event.after["stages"] == table()
    assert line.content()["stages"] == table()
    assert line.stage_lines[0] == ("Stage 1", "6 units: each unit ≥ 85 %")
    assert line.limit_text == "Quantity Q = 80 % (acceptance table in stages)"
    approved = approve(revision, people["approver"])
    assert approved.approved_content["tests"][0]["stages"] == table()
    (frozen,) = services.resolve_requirements(material=mat, stage="finished")["tests"]
    payload = services.test_requirement(frozen, "catalog:spec-tablet@v1")
    assert payload["schema"] == "oq.test-requirement/6"
    spec = parse_requirement(payload)
    assert spec.is_staged and spec.stages.totals == (6, 12, 24)
    assert spec.units_text == "6, up to 24 in stages"
    assert spec.acceptance.startswith("Quantity Q = 80 %. Stage 1, 6 units: each unit ≥ 85 %.")
    # An approved line, and its table, cannot change.
    with pytest.raises(DatabaseError), transaction.atomic():
        SpecificationTest.objects.filter(pk=line.pk).update(stages=None)


def test_a_line_without_a_table_keeps_its_content_and_payload(people, draft):
    _, revision, method = draft
    line = numeric_line(people["author"], revision, method, code="assay")
    assert "stages" not in line.content()
    approve(revision, people["approver"])
    payload = services.test_requirement(
        line.content()
        | {"method": {"code": method.code, "version": 1, "requires_batch": False, "qc_checks": []}},
        "x",
    )
    assert payload["schema"] == "oq.test-requirement/1" and "stages" not in payload


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"reporting_decimals": None}, "reporting_decimals", "enter the decimals"),
        ({"replicates": 2}, "replicates", "6 units of its first stage"),
        ({"replicate_limits": True}, "replicates", "judged by the table only"),
        ({"upper_limit": Decimal("100")}, "lower_limit", "mean at its last stage"),
        ({"lower_inclusive": False}, "lower_limit", "both inclusive"),
        ({"stages": {"schema": "x"}}, "stages", "not one this product can judge"),
    ],
)
def test_the_services_refuse_a_line_that_does_not_fit_its_table(
    people, draft, changes, field, message
):
    _, revision, method = draft
    with pytest.raises(ValidationError) as caught:
        staged_line(people["author"], revision, method, **changes)
    assert message in " ".join(caught.value.message_dict[field])
    assert not revision.tests.exists()


def test_a_method_that_counts_plates_is_not_judged_in_stages(people, draft):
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
        staged_line(people["author"], revision, approved.method)
    assert "not judged in stages" in " ".join(caught.value.message_dict["method"])


def test_statements_that_differ_in_their_table_say_so(people, draft):
    _, revision, method = draft
    staged_line(people["author"], revision, method)
    approve(revision, people["approver"])
    line = revision.tests.get().content() | {
        "method": {"code": method.code, "version": 1, "requires_batch": False, "qc_checks": []},
        "required": True,
    }
    other = {**line, "stages": table(lower=Decimal("75")), "lower_limit": "75"}
    assert "acceptance table in stages" in services._differences([line, other])
    assert services.same_requirement(line, line)
    assert not services.same_requirement(line, other)


def test_the_add_test_page_adds_a_staged_line_and_the_version_page_shows_it(client, people, draft):
    _, revision, method = draft
    client.login(username=people["author"].username, password=PASSWORD)
    url = reverse("catalog:test_new", args=[revision.pk])
    page = client.get(url)
    assert page.status_code == 200 and "Acceptance table in stages" in page.content.decode()
    response = client.post(url, form_data(method))
    assert response.status_code == 302, response.content.decode()[:2000]
    line = revision.tests.get()
    assert line.replicates == 6 and line.stages == table()
    page = client.get(reverse("catalog:specification_revision", args=[revision.pk])).content
    text = page.decode()
    assert "Quantity Q = 80 % (acceptance table in stages)" in text
    assert "6 more units: mean of 12 units ≥ 80 %; no unit &lt; 65 %" in text
    assert "6 units, more in stages" in text


# Uniformity of dosage units by content uniformity: the table of the acceptance value.

LABEL = "% of label claim"


def uniformity_data(method, **changes):
    defaults = {
        "code": "uniformity",
        "name": "Uniformity of dosage units",
        "unit": LABEL,
        "lower_limit": "",
        "upper_limit": "15.0",
        "reporting_decimals": "1",
        "stage_table": stage_tests.UNIFORMITY,
    }
    return form_data(method, **(defaults | changes))


def test_the_form_builds_the_content_uniformity_table_with_t_and_l2(draft):
    _, _, method = draft
    form = catalog_forms.TestLineForm(uniformity_data(method))
    assert form.is_valid(), form.errors
    data = form.cleaned_data
    assert "stage_target" not in data and "stage_deviation" not in data
    assert data["stages"] == stage_tests.preset(stage_tests.UNIFORMITY, None, Decimal("15"), LABEL)
    assert (data["replicates"], data["replicate_limits"]) == (10, False)
    stated = catalog_forms.TestLineForm(
        uniformity_data(method, stage_target="102.0", stage_deviation="20")
    )
    assert stated.is_valid(), stated.errors
    assert stated.cleaned_data["stages"]["reference"]["target"] == "102.0"
    assert stated.cleaned_data["stages"]["name"].endswith("L2 = 20.0, T = 102.0 % of label claim")


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"lower_limit": "85"}, "stage_table", "L1, the largest acceptance value allowed"),
        ({"upper_limit": ""}, "stage_table", "L1, the largest acceptance value allowed"),
        ({"stage_target": "0"}, "stage_target", "greater than 0 and at most 200"),
        ({"stage_deviation": "100"}, "stage_deviation", "L2 must be greater than 0"),
        ({"upper_limit": "150"}, "stage_table", "L1 must be greater than 0 and at most 100"),
        (
            {"stage_table": stage_tests.IMMEDIATE, "stage_target": "100"},
            "stage_target",
            "only to the tables of content uniformity and mass variation",
        ),
        ({"stage_table": "", "stage_deviation": "25"}, "stage_deviation", "only to the table"),
    ],
)
def test_the_form_refuses_a_content_uniformity_table_that_does_not_fit(
    draft, changes, field, message
):
    _, _, method = draft
    form = catalog_forms.TestLineForm(uniformity_data(method, **changes))
    assert not form.is_valid()
    assert message in " ".join(form.errors[field])


def test_a_content_uniformity_line_needs_a_decimal_place(people, draft):
    _, revision, method = draft
    stages = stage_tests.preset(stage_tests.UNIFORMITY, None, Decimal("15.0"), LABEL)
    fields = {
        "unit": LABEL,
        "replicates": 10,
        "replicate_limits": False,
        "stages": stages,
    }
    with pytest.raises(ValidationError) as caught:
        numeric_line(
            people["author"],
            revision,
            method,
            code="uniformity",
            low=None,
            high="15.0",
            reporting_decimals=0,
            **fields,
        )
    assert "at least 1 decimal place" in " ".join(caught.value.message_dict["reporting_decimals"])
    with pytest.raises(ValidationError) as caught:
        numeric_line(
            people["author"],
            revision,
            method,
            code="uniformity",
            low=None,
            high="20",
            reporting_decimals=1,
            **fields,
        )
    assert "acceptance value at its last stage" in " ".join(
        caught.value.message_dict["lower_limit"]
    )


def test_a_content_uniformity_line_is_approved_frozen_and_shown(client, people, draft):
    mat, revision, method = draft
    client.login(username=people["author"].username, password=PASSWORD)
    response = client.post(reverse("catalog:test_new", args=[revision.pk]), uniformity_data(method))
    assert response.status_code == 302, response.content.decode()[:2000]
    line = revision.tests.get()
    assert line.limit_text == (
        "Content uniformity: acceptance value L1 = 15.0, L2 = 25.0, T = 100.0 % of label claim "
        "(acceptance table in stages)"
    )
    text = client.get(reverse("catalog:specification_revision", args=[revision.pk])).content
    assert "acceptance value of 30 units ≤ 15.0 (k = 2.0); no unit below 0.75 M" in text.decode()
    approve(revision, people["approver"])
    (frozen,) = services.resolve_requirements(material=mat, stage="finished")["tests"]
    spec = parse_requirement(services.test_requirement(frozen, "catalog:spec-tablet@v1"))
    assert spec.stages.by_acceptance_value and spec.stages.totals == (10, 30)
    assert (spec.lower, spec.upper, spec.reporting_decimals) == (None, Decimal("15.0"), 1)


def test_l1_with_two_decimals_needs_two(people, draft):
    _, revision, method = draft
    stages = stage_tests.preset(stage_tests.UNIFORMITY, None, Decimal("15.00"), LABEL)
    with pytest.raises(ValidationError) as caught:
        numeric_line(
            people["author"],
            revision,
            method,
            code="uniformity",
            low=None,
            high="15.00",
            unit=LABEL,
            reporting_decimals=1,
            replicates=10,
            replicate_limits=False,
            stages=stages,
        )
    assert "at least 2 decimal places" in " ".join(caught.value.message_dict["reporting_decimals"])
    payload = {
        **services.test_requirement(
            {
                "code": "uniformity",
                "name": "Uniformity",
                "result_type": "numeric",
                "unit": LABEL,
                "lower_limit": None,
                "upper_limit": "15.00",
                "lower_inclusive": True,
                "upper_inclusive": True,
                "expected_text": "",
                "replicates": 10,
                "reporting_decimals": 1,
                "replicate_limits": False,
                "max_retests": 0,
                "stages": stages,
                "method": {
                    "code": method.code,
                    "version": 1,
                    "requires_batch": False,
                    "qc_checks": [],
                },
            },
            "x",
        )
    }
    with pytest.raises(ValidationError, match="at least 2 decimal places"):
        parse_requirement(payload)


def test_a_stated_target_is_frozen_with_the_line(client, people, draft):
    mat, revision, method = draft
    client.login(username=people["author"].username, password=PASSWORD)
    data = uniformity_data(method, stage_target="103.0", stage_deviation="20.0")
    response = client.post(reverse("catalog:test_new", args=[revision.pk]), data)
    assert response.status_code == 302, response.content.decode()[:2000]
    approve(revision, people["approver"])
    (frozen,) = services.resolve_requirements(material=mat, stage="finished")["tests"]
    spec = parse_requirement(services.test_requirement(frozen, "catalog:spec-tablet@v1"))
    assert spec.stages.reference.target == Decimal("103.0")
    assert spec.stages.lines(LABEL)[1][1].endswith("no unit below 0.8 M or above 1.2 M")
    # Ten units at 103: M = 103 when T is 103, so the acceptance value is 0.0.
    progress = spec.progress([Decimal("103.0")] * 10)
    assert progress.value == Decimal("0.0") and progress.conforms is True


# Disintegration: a qualitative line judged by the table of units that conform.

CRITERION = "Disintegrates within 15 minutes in water at 37 °C"


def disintegration_data(method, **changes):
    defaults = {
        "code": "disintegration",
        "name": "Disintegration",
        "result_type": "qualitative",
        "unit": "",
        "lower_limit": "",
        "upper_limit": "",
        "reporting_decimals": "",
        "expected_result": "conforms",
        "expected_text": CRITERION,
        "stage_table": stage_tests.DISINTEGRATION,
    }
    return form_data(method, **(defaults | changes))


def disintegration_line(actor, revision, method, **extra):
    fields = {
        "code": "disintegration",
        "name": "Disintegration",
        "method": method,
        "result_type": "qualitative",
        "expected_result": "conforms",
        "expected_text": CRITERION,
        "replicates": 6,
        "replicate_limits": False,
        "stages": stage_tests.preset(stage_tests.DISINTEGRATION, None, None, ""),
        **extra,
    }
    return services.add_test_line(actor=actor, revision=revision, reason="Add test", **fields)


def test_the_form_builds_the_disintegration_table(draft):
    _, _, method = draft
    form = catalog_forms.TestLineForm(disintegration_data(method))
    assert form.is_valid(), form.errors
    data = form.cleaned_data
    assert data["stages"] == stage_tests.preset(stage_tests.DISINTEGRATION, None, None, "")
    assert (data["replicates"], data["replicate_limits"]) == (6, False)
    assert data["result_type"] == "qualitative" and data["expected_result"] == "conforms"


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"expected_result": "absent"}, "expected outcome is Conforms"),
        (
            {"result_type": "numeric", "unit": "%", "lower_limit": "80", "expected_text": ""},
            "expected outcome is Conforms",
        ),
        ({"stage_table": stage_tests.IMMEDIATE}, "Only a numeric test is judged in stages"),
    ],
)
def test_the_form_refuses_a_disintegration_table_the_line_does_not_fit(draft, changes, message):
    _, _, method = draft
    form = catalog_forms.TestLineForm(disintegration_data(method, **changes))
    assert not form.is_valid()
    assert message in " ".join(form.errors["stage_table"])


def test_a_disintegration_line_is_added_audited_approved_and_frozen(people, draft):
    mat, revision, method = draft
    line = disintegration_line(people["author"], revision, method)
    event = AuditEvent.objects.filter(action="specification_revision.test_added").latest(
        "occurred_at"
    )
    assert event.after["stages"]["schema"] == "oq.stage-table/3"
    assert line.stage_lines == [
        ("Stage 1", "6 units: each unit conforms"),
        ("Stage 2", "12 more units: at least 16 of 18 units conform"),
    ]
    assert line.limit_text == (
        f"Conforms: {CRITERION} · Disintegration: 6 units, then 12 more "
        "(acceptance table in stages)"
    )
    approve(revision, people["approver"])
    (frozen,) = services.resolve_requirements(material=mat, stage="finished")["tests"]
    payload = services.test_requirement(frozen, "catalog:spec-tablet@v1")
    assert payload["schema"] == "oq.test-requirement/6"
    assert (payload["expected_result"], payload["criterion"]) == ("conforms", CRITERION)
    spec = parse_requirement(payload)
    assert (
        spec.is_qualitative
        and spec.stages.by_outcome
        and spec.units_text == ("6, up to 18 in stages")
    )


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"replicates": 1}, "replicates", "6 units of its first stage"),
        ({"replicate_limits": True}, "replicates", "judged by the table only"),
        ({"expected_result": "absent"}, "result_type", "expected outcome is Conforms"),
        (
            {
                "result_type": "numeric",
                "unit": "%",
                "lower_limit": Decimal("80"),
                "expected_result": "",
                "expected_text": "",
                "reporting_decimals": 0,
            },
            "result_type",
            "expected outcome is Conforms",
        ),
    ],
)
def test_the_services_refuse_a_disintegration_line_that_does_not_fit(
    people, draft, changes, field, message
):
    _, revision, method = draft
    with pytest.raises(ValidationError) as caught:
        disintegration_line(people["author"], revision, method, **changes)
    assert message in " ".join(caught.value.message_dict[field])
    assert not revision.tests.exists()


def test_the_add_test_page_adds_a_disintegration_line(client, people, draft):
    _, revision, method = draft
    client.login(username=people["author"].username, password=PASSWORD)
    url = reverse("catalog:test_new", args=[revision.pk])
    assert "a qualitative disintegration test" in client.get(url).content.decode()
    response = client.post(url, disintegration_data(method))
    assert response.status_code == 302, response.content.decode()[:2000]
    line = revision.tests.get()
    assert (line.replicates, line.replicate_limits, line.stages["schema"]) == (
        6,
        False,
        "oq.stage-table/3",
    )
    text = client.get(reverse("catalog:specification_revision", args=[revision.pk])).content
    text = text.decode()
    assert "Disintegration: 6 units, then 12 more (acceptance table in stages)" in text
    assert "12 more units: at least 16 of 18 units conform" in text


def test_large_units_are_an_explicit_choice_bound_to_the_approved_version(client, people, draft):
    mat, revision, method = draft
    url = reverse("catalog:test_new", args=[revision.pk])
    data = disintegration_data(method, stage_table=stage_tests.DISINTEGRATION_B)
    client.login(username=people["admin"].username, password=PASSWORD)
    assert client.post(url, data).status_code == 403
    assert not revision.tests.exists()
    client.login(username=people["author"].username, password=PASSWORD)
    assert client.post(url, data).status_code == 302
    line = revision.tests.get()
    table = stage_tests.TEST_B_TABLE.data()
    assert line.stages == table and (line.replicates, line.replicate_limits) == (6, False)
    event = AuditEvent.objects.get(action="specification_revision.test_added")
    assert event.actor == people["author"] and event.after["stages"] == table
    view = client.get(reverse("catalog:specification_revision", args=[revision.pk]))
    assert stage_tests.TEST_B_NAME in view.content.decode()
    assert "6 units in two groups of 3" in view.content.decode()

    with pytest.raises(ValidationError, match="Record changed"):
        approve(revision, people["approver"], expected_revision=revision.revision)
    with pytest.raises(PermissionDenied, match="another quality approver"):
        approve(revision, people["author"])
    approved = approve(revision, people["approver"])
    assert approved.approved_content["tests"][0]["stages"] == table
    signature = ElectronicSignature.objects.get(object_type="catalog.specificationrevision")
    assert signature.signer == people["approver"]
    assert signature.content["approved_hash"] == approved.approved_hash
    (frozen,) = services.resolve_requirements(material=mat, stage="finished")["tests"]
    requirement = services.test_requirement(frozen, "catalog:spec-tablet@v1")
    assert requirement["schema"] == "oq.test-requirement/6"
    assert requirement["stages"] == table
    assert parse_requirement(requirement).stages == stage_tests.TEST_B_TABLE
    with pytest.raises(DatabaseError), transaction.atomic():
        SpecificationTest.objects.filter(pk=line.pk).update(
            stages=stage_tests.preset(stage_tests.DISINTEGRATION, None, None, "")
        )
    line.refresh_from_db()
    assert line.stages == table


def test_a_large_unit_name_does_not_select_test_b_or_relax_its_requirements(people, draft):
    _, revision, method = draft
    data = disintegration_data(method, name="Large units over 18 mm")
    original = catalog_forms.TestLineForm(data)
    assert original.is_valid()
    assert original.cleaned_data["stages"] == stage_tests.preset(
        stage_tests.DISINTEGRATION, None, None, ""
    )
    data.update(stage_table=stage_tests.DISINTEGRATION_B, expected_result="absent")
    incompatible = catalog_forms.TestLineForm(data)
    assert not incompatible.is_valid()
    assert "expected outcome is Conforms" in " ".join(incompatible.errors["stage_table"])
    with pytest.raises(ValidationError, match="6 units of its first stage"):
        disintegration_line(
            people["author"], revision, method, replicates=3, stages=stage_tests.TEST_B_TABLE.data()
        )
    altered = stage_tests.TEST_B_TABLE.data()
    altered["stages"][0]["units"] = 3
    with pytest.raises(ValidationError, match="Test B name requires"):
        disintegration_line(people["author"], revision, method, replicates=3, stages=altered)
    assert not revision.tests.exists()


# Sampling by attributes: a count in the unit count judged by a single or double plan.


def plan_data(method, **changes):
    defaults = {
        "code": "major_defects",
        "name": "Major defects",
        "result_type": "count",
        "unit": "count",
        "lower_limit": "",
        "upper_limit": "3",
        "upper_inclusive": "on",
        "lower_inclusive": "on",
        "reporting_decimals": "",
        "expected_result": "",
        "expected_text": "",
        "stage_table": stage_tests.DOUBLE,
        "plan_counts": stage_tests.ITEMS,
        "plan_sample": "50",
        "plan_first_accept": "0",
        "plan_first_reject": "3",
        "plan_second_sample": "50",
    }
    return form_data(method, **(defaults | changes))


def plan_line(actor, revision, method, **extra):
    fields = {
        "code": "major_defects",
        "name": "Major defects",
        "method": method,
        "result_type": "count",
        "unit": "count",
        "upper_limit": Decimal(3),
        "replicates": 1,
        "replicate_limits": False,
        "stages": stage_tests.attribute_plan(stage_tests.ITEMS, 50, 3, first=(50, 0, 3)),
        **extra,
    }
    return services.add_test_line(actor=actor, revision=revision, reason="Add test", **fields)


def test_the_form_builds_a_double_plan_from_its_numbers(draft):
    _, _, method = draft
    form = catalog_forms.TestLineForm(plan_data(method))
    assert form.is_valid(), form.errors
    data = form.cleaned_data
    assert data["stages"] == stage_tests.attribute_plan(stage_tests.ITEMS, 50, 3, first=(50, 0, 3))
    assert (data["replicates"], data["replicate_limits"]) == (1, False)
    assert not any(name in data for name in catalog_forms.PLAN_FIELDS)


def test_the_form_builds_a_single_plan_of_nonconformities(draft):
    _, _, method = draft
    form = catalog_forms.TestLineForm(
        plan_data(
            method,
            stage_table=stage_tests.SINGLE,
            plan_counts=stage_tests.NONCONFORMITIES,
            plan_sample="20",
            plan_first_accept="",
            plan_first_reject="",
            plan_second_sample="",
            upper_limit="5",
        )
    )
    assert form.is_valid(), form.errors
    assert form.cleaned_data["stages"] == stage_tests.attribute_plan(
        stage_tests.NONCONFORMITIES, 20, 5
    )


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"unit": "CFU/g"}, "stage_table", "count in the unit count"),
        ({"result_type": "numeric"}, "stage_table", "count in the unit count"),
        ({"lower_limit": "0"}, "upper_limit", "accept number of the last sample"),
        ({"upper_limit": ""}, "upper_limit", "accept number of the last sample"),
        ({"upper_inclusive": ""}, "upper_limit", "accept number of the last sample"),
        ({"reporting_decimals": "0"}, "reporting_decimals", "not rounded"),
        ({"plan_counts": ""}, "plan_counts", "what the plan counts"),
        ({"plan_sample": ""}, "plan_sample", "sample size"),
        ({"plan_first_reject": ""}, "plan_first_reject", "Double sampling states it"),
        ({"upper_limit": "1"}, "stage_table", "could never be accepted"),
        ({"plan_first_reject": "1"}, "stage_table", "plus two"),
        ({"upper_limit": "200"}, "stage_table", "more than the 100 units inspected"),
        ({"upper_limit": "100000"}, "upper_limit", "from 0 to 99999"),
        ({"upper_limit": "2.5"}, "upper_limit", "from 0 to 99999"),
        ({"stage_table": stage_tests.SINGLE}, "plan_first_accept", "only to double sampling"),
        ({"stage_table": stage_tests.IMMEDIATE}, "plan_counts", "only to a plan of sampling"),
        ({"stage_table": ""}, "plan_counts", "only to a plan of sampling"),
    ],
)
def test_the_form_refuses_a_plan_the_line_does_not_fit(draft, changes, field, message):
    _, _, method = draft
    form = catalog_forms.TestLineForm(plan_data(method, **changes))
    assert not form.is_valid()
    assert message in " ".join(form.errors[field]), form.errors


def test_a_plan_line_is_added_audited_approved_and_frozen(people, draft):
    mat, revision, method = draft
    line = plan_line(people["author"], revision, method)
    event = AuditEvent.objects.filter(action="specification_revision.test_added").latest(
        "occurred_at"
    )
    assert event.after["stages"]["schema"] == "oq.stage-table/4"
    assert line.is_sampling_plan and line.stage_lines[0][0] == "Sample 1"
    assert line.limit_text == (
        "Double sampling: 50 units, accept 0, reject 3; then 50 more, accept 3, reject 4 "
        "(sampling by attributes)"
    )
    approve(revision, people["approver"])
    (frozen,) = services.resolve_requirements(material=mat, stage="finished")["tests"]
    payload = services.test_requirement(frozen, "catalog:spec-tablet@v1")
    assert payload["schema"] == "oq.test-requirement/6"
    spec = parse_requirement(payload)
    assert spec.stages.by_count and spec.stages.inspected == (50, 100)


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"replicates": 2}, "replicates", "units of its first stage"),
        ({"upper_limit": Decimal(4)}, "upper_limit", "accept number of its last sample"),
        ({"upper_inclusive": False}, "upper_limit", "accept number of its last sample"),
        ({"reporting_decimals": 0}, "reporting_decimals", "not rounded"),
        ({"unit": "CFU/g"}, "result_type", "count in the unit count"),
    ],
)
def test_the_services_refuse_a_plan_line_that_does_not_fit(people, draft, changes, field, message):
    _, revision, method = draft
    with pytest.raises(ValidationError) as caught:
        plan_line(people["author"], revision, method, **changes)
    assert message in " ".join(caught.value.message_dict[field])
    assert not revision.tests.exists()


def test_the_add_test_page_adds_a_plan_line(client, people, draft):
    _, revision, method = draft
    client.login(username=people["author"].username, password=PASSWORD)
    url = reverse("catalog:test_new", args=[revision.pk])
    page = client.get(url).content.decode()
    assert "a single or double sampling plan" in page
    assert "Reject number of the first sample" in page
    response = client.post(url, plan_data(method))
    assert response.status_code == 302, response.content.decode()[:2000]
    line = revision.tests.get()
    assert (line.replicates, line.replicate_limits, line.stages["schema"]) == (
        1,
        False,
        "oq.stage-table/4",
    )
    page = client.get(reverse("catalog:specification_revision", args=[revision.pk]))
    assert "1 count for each sample" in page.content.decode()


# Uniformity of dosage units by mass variation ---------------------------------------------------


def mass_data(method, **changes):
    """A mass-variation line: L1 as the upper limit, masses in mg, A from the line ``assay``."""
    defaults = {
        "code": "mass-variation",
        "name": "Uniformity of dosage units, mass variation",
        "unit": LABEL,
        "lower_limit": "",
        "upper_limit": "15.0",
        "reporting_decimals": "1",
        "stage_table": stage_tests.MASS_VARIATION,
        "stage_mass_unit": "mg",
        "stage_assay": "assay",
    }
    return form_data(method, **(defaults | changes))


def mass_line(actor, revision, method, assay="assay", unit="mg", **extra):
    stages = stage_tests.preset(
        stage_tests.MASS_VARIATION, None, Decimal("15.0"), LABEL, mass_unit=unit, assay=assay
    )
    fields = {
        "unit": LABEL,
        "replicates": 10,
        "replicate_limits": False,
        "reporting_decimals": 1,
        "stages": stages,
        **extra,
    }
    return numeric_line(
        actor, revision, method, code="mass-variation", low=None, high="15.0", **fields
    )


def test_the_form_builds_the_mass_variation_table(draft):
    _, _, method = draft
    form = catalog_forms.TestLineForm(mass_data(method, stage_target="101.0"))
    assert form.is_valid(), form.errors
    data = form.cleaned_data
    assert "stage_mass_unit" not in data and "stage_assay" not in data
    assert data["stages"]["schema"] == stage_tests.SCHEMA_V5
    assert data["stages"]["mass"] == {"unit": "mg", "assay": "assay"}
    assert data["stages"]["name"] == (
        "Mass variation: acceptance value L1 = 15.0, L2 = 25.0, T = 101.0 % of label claim; "
        "masses in mg, assay result A of test assay"
    )
    assert (data["replicates"], data["replicate_limits"]) == (10, False)


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"stage_mass_unit": ""}, "stage_mass_unit", "Choose the unit the masses"),
        ({"stage_assay": ""}, "stage_assay", "Choose the assay line"),
        (
            {"stage_table": stage_tests.UNIFORMITY},
            "stage_mass_unit",
            "only to the table of mass variation",
        ),
        (
            {"stage_table": stage_tests.UNIFORMITY, "stage_mass_unit": ""},
            "stage_assay",
            "only to the table of mass variation",
        ),
        ({"unit": "mg/g"}, "stage_table", "percent of the labelled content"),
    ],
)
def test_the_form_refuses_a_mass_variation_table_that_does_not_fit(draft, changes, field, message):
    _, _, method = draft
    form = catalog_forms.TestLineForm(mass_data(method, **changes))
    assert not form.is_valid()
    assert message in " ".join(form.errors[field])


def test_a_mass_variation_line_takes_a_from_another_line(people, draft):
    _, revision, method = draft
    with pytest.raises(ValidationError) as caught:
        mass_line(people["author"], revision, method, assay="mass-variation")
    assert "comes from another line" in " ".join(caught.value.message_dict["stages"])


@pytest.mark.parametrize(
    ("assay", "message"),
    [
        (None, "which is not a test of this version"),
        ({"unit": "%"}, f"must be numeric in {LABEL}"),
        ({"required": False}, "its assay line assay must be required too"),
    ],
)
def test_approval_refuses_a_mass_variation_without_a_suitable_assay_line(
    people, draft, assay, message
):
    _, revision, method = draft
    mass_line(people["author"], revision, method)
    if assay is not None:
        numeric_line(
            people["author"],
            revision,
            method,
            code="assay",
            low="95.0",
            high="105.0",
            reporting_decimals=1,
            **({"unit": LABEL} | assay),
        )
    with pytest.raises(ValidationError, match=message):
        approve(revision, people["approver"])


def test_a_mass_variation_is_approved_frozen_and_judged_in_testing(client, people, draft):
    mat, revision, method = draft
    numeric_line(
        people["author"],
        revision,
        method,
        code="assay",
        low="95.0",
        high="105.0",
        reporting_decimals=1,
        unit=LABEL,
    )
    client.login(username=people["author"].username, password=PASSWORD)
    response = client.post(reverse("catalog:test_new", args=[revision.pk]), mass_data(method))
    assert response.status_code == 302, response.content.decode()[:2000]
    page = client.get(reverse("catalog:specification_revision", args=[revision.pk])).content
    assert "masses in mg, assay result A of test assay" in page.decode()
    approve(revision, people["approver"])
    frozen = {
        line["code"]: line
        for line in services.resolve_requirements(material=mat, stage="finished")["tests"]
    }
    spec = parse_requirement(
        services.test_requirement(frozen["mass-variation"], "catalog:spec-tablet@v1")
    )
    assert spec.is_mass_variation and spec.assay_code == "assay" and spec.reading_unit == "mg"
    assert (spec.lower, spec.upper, spec.reporting_decimals) == (None, Decimal("15.0"), 1)


def test_a_method_calculating_the_masses_calculates_in_their_unit(people, draft):
    _, revision, assay_method = draft
    calculated = method_revision(people["author"], code="mv-capsule")
    for code, name in (("gross", "Gross mass"), ("shell", "Shell mass")):
        services.add_calculation_input(
            actor=people["author"],
            revision=calculated,
            reason="Input",
            code=code,
            name=name,
            unit="g",
        )
    services.set_calculation(
        actor=people["author"],
        revision=calculated,
        reason="Net contents",
        formula="gross - shell",
        unit="g",
        decimals=4,
    )
    method = approve(calculated, people["approver"]).method
    numeric_line(
        people["author"],
        revision,
        assay_method,
        code="assay",
        low="95.0",
        high="105.0",
        reporting_decimals=1,
        unit=LABEL,
    )
    line = mass_line(people["author"], revision, method)
    with pytest.raises(ValidationError, match="this mass variation are weighed in mg"):
        approve(revision, people["approver"])
    services.remove_test_line(actor=people["author"], line=line, reason="Weighed in g")
    mass_line(people["author"], revision, method, unit="g")
    approve(revision, people["approver"])
