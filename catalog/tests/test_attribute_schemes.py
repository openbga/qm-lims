"""Synthetic inspection bands approved on a specification. No published plan is assumed."""

from copy import deepcopy
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from catalog import attribute_plans as plans
from catalog import forms, services
from catalog.tests.factories import approve, material, method_revision, specification
from catalog.tests.test_stage_tables import plan_data, plan_line
from core import stage_tests
from core.models import AuditEvent, ElectronicSignature

ROWS = """10 20 normal 5 1 2
10 20 tightened 8 0 1
10 20 reduced 3 1 2
21 100 normal 8 0 3 7 2 3
21 100 tightened 10 0 1
21 100 reduced 6 1 2"""


@pytest.fixture
def draft(people):
    author = people["author"]
    method = approve(method_revision(author, code="synthetic-visual"), people["approver"])
    mat = material(author, code="syn-part", kind="component")
    _, revision = specification(author, mat, code="spec-part", stage="incoming")
    return mat, revision, method.method


def scheme(rows=ROWS, counts=stage_tests.ITEMS):
    return plans.build("SYN-INSPECTION v2", "Synthetic level B", counts, rows)


def test_each_boundary_uses_the_approved_row_and_the_original_count_contract():
    line = {"stages": scheme(), "upper_limit": None}
    resolved = plans.select(line, 21, "normal")
    assert resolved["stages"] == stage_tests.attribute_plan(stage_tests.ITEMS, 7, 2, (8, 0, 3))
    assert resolved["upper_limit"] == "2"
    for amount in [10, 20]:
        assert plans.select(line, amount, "normal")["upper_limit"] == "1"
    for severity, size in [("tightened", 10), ("reduced", 6)]:
        plan = plans.select(line, 100, severity)["stages"]
        assert stage_tests.parse(plan).inspected[-1] == size
    assert line == {"stages": scheme(), "upper_limit": None}
    many = scheme(ROWS.replace("5 1 2", "5 8 9"), stage_tests.NONCONFORMITIES)
    assert plans.select({"stages": many}, 10, "normal")["upper_limit"] == "8"


@pytest.mark.parametrize("amount", [0, 9, 101, 10.0, True, "10", None])
def test_no_rounding_clamping_or_fallback(amount):
    with pytest.raises(ValidationError):
        plans.select({"stages": scheme()}, amount, "normal")


@pytest.mark.parametrize(
    "rows",
    [
        "",
        ROWS + "\n10 20 reduced 4 1 2",
        ROWS.replace("10 20 tightened 8 0 1", ""),
        ROWS.replace("tightened", "urgent"),
        ROWS.replace("5 1 2", "5 1 3"),
        ROWS.replace("5 1 2", "5 1"),
        ROWS.replace("5 1 2", "5.0 1 2"),
        ROWS.replace("5 1 2", "5 5 6"),
        ROWS.replace("21 100", "20 100"),
        ROWS.replace("21 100", "22 100"),
        ROWS.replace("21 100", "100 21"),
        ROWS.replace("8 0 3 7", "8 0 3 14"),
        ROWS.replace("8 0 3 7", "8 0 2 0"),
        ROWS.replace("8 0 3 7 2 3", "8 0 3 7 2 4"),
    ],
)
def test_the_whole_scheme_is_checked_even_when_the_bad_row_is_unused(rows):
    with pytest.raises(ValidationError):
        scheme(rows)


def test_a_malformed_frozen_scheme_is_never_repaired():
    original = scheme()
    for field, value in [("counts", []), ("level", ""), ("procedure", 1), ("extra", 1)]:
        with pytest.raises(ValidationError):
            plans.validate({**original, field: value})
    malformed = deepcopy(original)
    malformed["bands"][1]["reduced"][0] = True
    with pytest.raises(ValidationError):
        plans.select({"stages": malformed}, 10, "normal")
    with pytest.raises(ValidationError):
        plans.select({"stages": original}, 10, "unknown")


def scheme_data(method):
    return plan_data(
        method,
        stage_table=plans.BY_LOT,
        upper_limit="",
        plan_sample="",
        plan_first_accept="",
        plan_first_reject="",
        plan_second_sample="",
        plan_procedure="SYN-INSPECTION v2",
        plan_level="Synthetic level B",
        plan_bands=ROWS,
    )


@pytest.mark.django_db(transaction=True)
def test_form_builds_controlled_bands_without_fixed_limits(draft):
    _, _, method = draft
    data = scheme_data(method)
    form = forms.TestLineForm(data)
    assert form.is_valid(), form.errors
    assert form.cleaned_data["stages"] == scheme()
    assert form.cleaned_data["upper_limit"] is None
    for field, value in [
        ("plan_procedure", ""),
        ("plan_level", ""),
        ("plan_counts", ""),
        ("plan_sample", "1"),
        ("upper_limit", "1"),
        ("stage_table", stage_tests.SINGLE),
        ("reporting_decimals", "1"),
        ("plan_bands", ROWS.replace("5 1 2", "5 1 4")),
    ]:
        assert not forms.TestLineForm({**data, field: value}).is_valid(), field


@pytest.mark.django_db(transaction=True)
def test_whole_lot_scheme_cannot_be_added_for_each_container(draft, people, client):
    _, revision, method = draft
    client.force_login(people["author"])
    response = client.post(
        reverse("catalog:test_new", args=[revision.pk]),
        {**scheme_data(method), "per_container": "on"},
    )
    assert response.status_code == 422
    assert "whole lot" in response.context["form"].errors["per_container"][0]
    assert not revision.tests.exists()
    assert not AuditEvent.objects.filter(action="specification_revision.test_added").exists()


@pytest.mark.django_db(transaction=True)
def test_approval_rechecks_the_population_of_a_whole_lot_scheme(draft, people):
    _, revision, method = draft
    plan_line(people["author"], revision, method, upper_limit=None, stages=scheme())
    # A draft written before the two settings were checked together.
    revision.tests.update(per_container=True)
    with pytest.raises(ValidationError, match="Test major_defects: .*whole lot"):
        approve(revision, people["approver"])
    revision.refresh_from_db()
    assert revision.status == "draft" and not revision.approved_hash
    assert not ElectronicSignature.objects.filter(
        object_type="catalog.specificationrevision", object_id=str(revision.pk)
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_a_separate_fixed_container_plan_can_still_accompany_a_lot_scheme(draft, people):
    _, revision, method = draft
    author = people["author"]
    plan_line(author, revision, method, upper_limit=None, stages=scheme())
    fixed = plan_line(author, revision, method, code="container_finish", per_container=True)
    approved = approve(revision, people["approver"])
    lines = {line["code"]: line for line in approved.approved_content["tests"]}
    assert lines["container_finish"]["per_container"] is True
    assert lines["container_finish"]["stages"] == fixed.stages
    assert lines["major_defects"]["stages"] == scheme()
    assert "per_container" not in lines["major_defects"]


@pytest.mark.django_db(transaction=True)
def test_service_checks_the_scheme_before_saving_and_at_approval(draft, people):
    _, revision, method = draft
    kwargs = {"upper_limit": None, "stages": scheme()}
    for invalid in [
        {"required": False},
        {"upper_limit": Decimal(3)},
        {"unit": "mg/g"},
        {"replicate_limits": True},
        {"stages": {**scheme(), "level": ""}},
    ]:
        with pytest.raises(ValidationError):
            plan_line(people["author"], revision, method, **(kwargs | invalid))
    line = plan_line(people["author"], revision, method, **kwargs)
    assert line.content()["stages"] == scheme()
    with pytest.raises(services.ApplicabilityHold, match="before testing"):
        services.conforms(line.content(), "0")
    assert line.is_sampling_plan
    assert "Synthetic level B" in line.limit_text
    assert len(line.stage_lines) == 6
    line.stages["bands"][1]["normal"][0] = 1000
    with pytest.raises(ValidationError):
        services.validate_test_line(line)
    revision.tests.update(stages=line.stages)
    with pytest.raises(ValidationError, match="Test .*normal|Test .*Normal"):
        approve(revision, people["approver"])
    revision.refresh_from_db()
    assert revision.status == "draft" and not revision.approved_hash


@pytest.mark.django_db(transaction=True)
def test_a_lot_size_cannot_be_guessed_for_a_protocol_or_a_detached_line(draft, people):
    from catalog.tests.factories import PIN
    from stability import services as stability
    from stability.tests.helpers import draft_protocol

    material, incoming, method = draft
    author = people["author"]
    _, stability_version = specification(author, material, code="syn-retain", stage="stability")
    with pytest.raises(ValidationError, match="stability pull"):
        plan_line(author, stability_version, method, upper_limit=None, stages=scheme())
    plan_line(author, incoming, method, upper_limit=None, stages=scheme())
    approved = approve(incoming, people["approver"])
    with pytest.raises(services.ApplicabilityHold, match="signed inspection for a received lot"):
        services.resolve_requirements(material=material, stage="incoming")
    protocol = draft_protocol(
        people, specification=approved.specification, test_codes=("major_defects",)
    )
    with pytest.raises(ValidationError, match="cannot judge a stability pull"):
        stability.approve_protocol(
            actor=people["approver"],
            pin=PIN,
            protocol=protocol,
            expected_revision=protocol.revision,
            reason="Attempt a detached decision",
        )
    protocol.refresh_from_db()
    assert protocol.state == "draft"
