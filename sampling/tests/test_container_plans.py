"""Controlled line and plan choices stay with the exact approved revisions."""

from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction

from analytical.contracts import parse_requirement
from catalog import services as catalog
from catalog.models import SpecificationTest
from catalog.tests.factories import (
    approve,
    approved_rules,
    material,
    method_revision,
    numeric_line,
    specification,
)
from core.models import ElectronicSignature
from quality.services import receive_lot
from sampling import services
from sampling.models import SamplingPlanRevision
from sampling.tests.test_services import plan_revision
from tests.receipts import on_site_receipt

pytestmark = pytest.mark.django_db(transaction=True)


def draft(people):
    author, approver = people["author"], people["approver"]
    mat = material(author, code="syn-colour-chips")
    method = approve(method_revision(author, code="syn-match"), approver).method
    _, version = specification(author, mat)
    return mat, method, version


def test_signatures_cover_the_mark_procedure_and_composite_limit(people):
    author, approver = people["author"], people["approver"]
    mat, method, version = draft(people)
    line = numeric_line(author, version, method, code="identity", per_container=True)
    plan = plan_revision(
        author, mat, validated_procedure="SYN-VAL-23", composite_allowed=True, max_composite=3
    )
    for record in (version, plan):
        with pytest.raises(PermissionDenied):
            approve(record, author)
    version = approve(version, approver)
    plan = approve(plan, approver)
    assert version.approved_content["tests"][0]["per_container"] is True
    assert plan.approved_content["validated_procedure"] == "SYN-VAL-23"
    assert plan.approved_content["max_composite"] == 3
    for record in (version, plan):
        sig = ElectronicSignature.objects.get(
            object_type=record._meta.label_lower, object_id=str(record.pk)
        )
        assert (
            sig.content["approved_hash"] == record.approved_hash == catalog.digest(record.content())
        )
    for model, pk, changes in [
        (SpecificationTest, line.pk, {"per_container": False}),
        (SamplingPlanRevision, plan.pk, {"validated_procedure": ""}),
        (SamplingPlanRevision, plan.pk, {"max_composite": 12}),
    ]:
        with pytest.raises(DatabaseError), transaction.atomic():
            model.objects.filter(pk=pk).update(**changes)
    with pytest.raises(ValidationError):
        numeric_line(author, version, method, code="extra", per_container=True)
    lot = receive_lot(
        actor=people["analyst"],
        number="SYN-CHIPS-01",
        material=mat.name,
        rules=approved_rules(author),
        reason="Synthetic lot",
        receipt=on_site_receipt(),
    )
    assigned = services.assign_requirements(
        actor=people["analyst"], lot=lot, material=mat, stage="incoming", reason="Use the plan"
    )
    payload = assigned.payload
    assert assigned.payload_hash == catalog.digest(payload)
    assert payload["tests"][0]["per_container"] is True
    assert payload["sampling_plan"]["validated_procedure"] == "SYN-VAL-23"
    assert payload["sampling_plan"]["max_composite"] == 3
    requirement = services.test_requirements(lot)["identity"]
    assert parse_requirement(requirement).per_container
    assert requirement["schema"] == "oq.test-requirement/8"
    for alteration in [
        {"per_container": False},
        {"per_container": 1},
        {"result_schema": "unknown"},
        {"result_schema": "oq.test-requirement/8"},
        {"unknown": "value"},
    ]:
        with pytest.raises(ValidationError):
            parse_requirement({**requirement, **alteration})


def test_no_new_keys_when_options_are_absent(people):
    author, approver = people["author"], people["approver"]
    mat, method, version = draft(people)
    numeric_line(author, version, method, code="identity")
    version = approve(version, approver)
    plan = approve(plan_revision(author, mat), approver)
    assert "per_container" not in version.approved_content["tests"][0]
    assert "max_composite" not in plan.approved_content
    assert "validated_procedure" not in plan.approved_content
    assert version.approved_hash == catalog.digest(version.content())
    assert plan.approved_hash == catalog.digest(plan.content())
    payload = catalog.resolve_requirements(
        material=mat, stage="incoming", scope="general", rules=approved_rules(author)
    )
    (line,) = payload["tests"]
    requirement = catalog.test_requirement(line, "synthetic")
    assert requirement["schema"] == "oq.test-requirement/1"
    assert not parse_requirement(requirement).per_container
    assert not catalog.same_requirement(line, {**line, "per_container": True})
    with pytest.raises(ValidationError):
        parse_requirement({**requirement, "per_container": True})


def test_information_only_is_incompatible_with_a_per_container_requirement(people):
    _, method, version = draft(people)
    with pytest.raises(ValidationError, match="required"):
        numeric_line(people["author"], version, method, per_container=True, required=False)


@pytest.mark.parametrize(
    "fields",
    [
        {"composite_allowed": True},
        {"composite_allowed": True, "max_composite": 1},
        {"composite_allowed": True, "max_composite": Decimal("2.5")},
        {"max_composite": 4},
        {"validated_procedure": "   "},
    ],
)
def test_approval_cannot_infer_a_number_or_a_procedure(people, fields):
    author = people["author"]
    with pytest.raises(ValidationError):
        plan_revision(author, material(author), **fields)
    assert not SamplingPlanRevision.objects.exists()


@pytest.mark.parametrize(
    "basis,parameter,total,expected",
    [
        ("all", None, 17, 17),
        ("fixed", "3", 17, 3),
        ("fixed", "20", 17, 17),
        ("percent", "12.5", 17, 3),
        ("sqrt_plus_one", None, 17, 6),
        ("sqrt_plus_one", None, 16, 5),
    ],
)
def test_marked_lines_require_all_unless_a_validated_procedure_is_named(
    basis, parameter, total, expected
):
    plan = {"basis": basis, "parameter": parameter}
    assert services.marked_count(plan, total) == total
    assert services.marked_count({**plan, "validated_procedure": "SYN-TEST"}, total) == expected
    assert services.containers_required(basis, parameter, total) == expected


def test_the_draft_and_approval_pages_show_exactly_what_quality_signs(people, client):
    from django.urls import reverse

    from sampling.tests.test_views import _plan_data

    mat, method, version = draft(people)
    client.force_login(people["author"])
    add = reverse("catalog:test_new", args=[version.pk])
    assert "For each sampled container" in client.get(add).content.decode()
    line = {
        "code": "identity",
        "name": "Identity",
        "method": method.pk,
        "position": 1,
        "result_type": "qualitative",
        "expected_result": "conforms",
        "expected_text": "Matches",
        "replicates": 1,
        "max_retests": 0,
        "per_container": "on",
        "reason": "Synthetic per-container plan",
    }
    assert client.post(add, line).status_code == 422
    assert client.post(add, {**line, "required": "on"}).status_code == 302
    plan_url = reverse("sampling:plan_new")
    fields = {
        **_plan_data("syn-chip-plan", mat),
        "composite_allowed": "on",
        "validated_procedure": "SYN-COLLECT-91",
    }
    assert client.post(plan_url, fields).status_code == 422
    assert client.post(plan_url, {**fields, "max_composite": "3"}).status_code == 302
    plan = SamplingPlanRevision.objects.get()
    client.force_login(people["approver"])
    for name in ["specification_revision", "specification_approve"]:
        response = client.get(reverse("catalog:" + name, args=[version.pk]))
        assert "Required for each sampled container" in response.content.decode()
    for url in [
        reverse("sampling:plan", args=[plan.plan_id]),
        reverse("sampling:plan_approve", args=[plan.pk]),
    ]:
        text = client.get(url).content.decode()
        assert "SYN-COLLECT-91" in text and "Up to 3 containers each" in text
        assert "For each sampled container" in text


def test_an_independent_pull_or_reassessment_cannot_replace_individual_sources(people):
    from django.utils import timezone

    from analytical import contracts
    from quality.models import Reassessment
    from sampling.tests.container_cases import configure, receive
    from stability import testing

    data = configure(people)
    lot = receive(data)
    accepted, problems = contracts.resolve_reassessment(Reassessment(lot=lot))
    assert not accepted and any("each sampled container" in message for message in problems)
    spec = data["spec"].specification
    read, revision = testing._read(spec, timezone.now())
    line, refusal = testing._line(read, revision, spec, "identity")
    assert line is None and "each sampled container" in refusal


def test_a_signed_scope_decision_cannot_discard_an_individual_requirement(people):
    from catalog.tests.factories import PIN
    from sampling.tests.container_cases import configure, receive, version

    data = configure(people)
    version(data, scope="alternative", marked=False)
    lot = receive(data, scopes=["general", "alternative"])
    preview = services.decision_preview(lot)
    assert [item["code"] for item in preview.conflicts] == ["identity"]

    def decide(scope):
        return services.decide_conflicts(
            actor=people["approver"],
            pin=PIN,
            lot=lot,
            expected_revision=lot.revision,
            reason="Choose a controlled statement",
            choices={"identity": scope},
            basis=preview.basis,
        )

    with pytest.raises(ValidationError, match="each sampled container"):
        decide("alternative")
    assert services.current_assignment(lot).status == "hold"
    decide("general")
    assert services.test_requirements(lot)["identity"]["per_container"] is True


def test_new_assignment_cannot_drop_the_mark_after_sampling(people):
    from sampling.tests.container_cases import collect, configure, receive, version

    data = configure(people)
    version(data, scope="alternative", marked=False)
    lot = receive(data)
    collect(data, lot, "C1", total=1)
    with pytest.raises(ValidationError, match="marked tests"):
        services.assign_requirements(
            actor=people["analyst"],
            lot=lot,
            material=data["material"],
            stage="incoming",
            scope="alternative",
            reason="No retroactive change",
        )
    assert services.test_requirements(lot)["identity"]["per_container"] is True


@pytest.mark.parametrize("total", [True, "3", Decimal("3.5"), 0, -1, 2147483648])
def test_individual_count_uses_positive_integers_within_the_record_range(total):
    for plan in [
        {"basis": "all"},
        {"basis": "fixed", "parameter": "3", "validated_procedure": "SYN-COUNT"},
    ]:
        with pytest.raises(ValidationError):
            services.marked_count(plan, total)


@pytest.mark.parametrize("signed", [False, True])
def test_plan_change_cannot_strand_individual_samples_before_testing(people, client, signed):
    from django.urls import reverse

    from catalog.tests.factories import PIN
    from sampling.tests.container_cases import assign, collect, configure, receive

    data = configure(people)
    author, approver = people["author"], people["approver"]
    material = data["material"]
    for scope in ["general", "alternative"]:
        _, revision = specification(
            author, material, code=f"syn-stage-{scope}", stage="in_process", scope=scope
        )
        catalog.add_test_line(
            actor=author,
            revision=revision,
            reason="Review synthetic stage",
            code="identity",
            name="Identity",
            method=data["method"],
            result_type="qualitative",
            expected_text="Matches drawing",
            expected_result="conforms",
            per_container=scope == "general",
            max_retests=2,
        )
        approve(revision, approver)
    approve(
        plan_revision(
            author, material, stage="in_process", basis="all", minimum_quantity=Decimal("1")
        ),
        approver,
    )
    lot = receive(data)
    original = collect(data, lot, "C1", total=1)
    actor = people["analyst"]
    if signed:
        held = services.assign_requirements(
            actor=actor,
            lot=lot,
            material=material,
            stage="in_process",
            scopes=["general", "alternative"],
            reason="Two conflicting scopes",
        )
        lot.refresh_from_db()
        preview = services.decision_preview(lot)
        assert [item["code"] for item in preview.conflicts] == ["identity"]
        signatures = ElectronicSignature.objects.count()
        with pytest.raises(ValidationError, match="sampling plan"):
            services.decide_conflicts(
                actor=approver,
                pin=PIN,
                lot=lot,
                expected_revision=lot.revision,
                reason="Use the individual requirement",
                choices={"identity": "general"},
                basis=preview.basis,
            )
        assert ElectronicSignature.objects.count() == signatures
        assert services.current_assignment(lot) == held
    else:
        client.force_login(actor)
        response = client.post(
            reverse("sampling:assign", args=[lot.pk]),
            {
                "stage": "in_process",
                "material": material.pk,
                "scopes": "general",
                "reason": "Check stage",
            },
        )
        assert response.status_code == 422
        assert "sampling plan" in response.content.decode()
        assert services.current_assignment(lot) == original.assignment

    # The original plan still supports an assignment, a correction and testing.
    services.assign_requirements(
        actor=actor, lot=lot, material=material, stage="incoming", reason="Confirm original plan"
    )
    corrected = collect(
        data,
        lot,
        "C1",
        total=1,
        corrects=original,
        sampled_at=original.sampled_at,
        location="Synthetic corrected location",
    )
    assert corrected.plan_revision == original.plan_revision
    assert corrected.assignment == original.assignment
    (test,), holds = assign(data, lot)
    assert test.sample_id == original.sample_id and not holds
