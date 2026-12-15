"""Synthetic molded components. Site-authored bands, signatures, assignments and corrections."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from analytical import services as analytical
from catalog import services as catalog
from catalog.models import InspectionDecision
from catalog.tests.test_attribute_schemes import ROWS, scheme
from core import stage_tests
from core.models import AuditEvent, ElectronicSignature
from core.services import approve_rule, save_rule, set_pin
from laboratory import services as laboratory
from quality import services as quality
from quality.models import Lot
from reporting import lot_record
from sampling import inspections
from sampling import services as sampling
from suppliers.services import create_supplier
from tests.receipts import on_site_receipt, supplier_receipt
from tests.test_integrated_journey import PASSWORD, PIN, dispose
from tests.test_result_types_journey import record, review, submit

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("approved_issuer")]
ROLES = {
    "author": ["quality"],
    "approver": ["quality"],
    "analyst": ["analyst", "quality"],
    "reviewer": ["reviewer"],
    "independent": ["quality"],
    "closer": ["quality"],
}


def build(people, pin, *, draft=False, holding_hours=None):
    author, approver = people["author"], people["approver"]
    window = {
        "effective_from": timezone.now() - timedelta(days=1),
        "effective_until": timezone.now() + timedelta(days=100),
    }

    def approve(revision):
        revision.refresh_from_db()
        return catalog.approve_revision(
            actor=approver,
            pin=pin,
            revision=revision,
            expected_revision=revision.revision,
            reason="Independent review of the synthetic site procedure",
        )

    rule = save_rule(
        actor=author,
        code="syn-inspection-parts",
        segment="chemical",
        policy={
            "required_tests": ["finish"],
            "review_meaning": "reviewed",
            "disposition_meaning": "approved",
        },
        reason="Synthetic part inspection",
        **window,
    )
    rules = approve_rule(
        actor=approver,
        pin=pin,
        rule=rule,
        expected_revision=rule.revision,
        reason="Independent review",
    )
    material = catalog.create_material(
        actor=author,
        code="syn-molded-part",
        name="Synthetic molded cap",
        kind="component",
        reason="Synthetic master data",
    )
    method, revision = catalog.create_method(
        actor=author,
        code="syn-cap-finish",
        title="Synthetic cap finish inspection",
        technique="Visual inspection",
        document_ref="SYN-VIS-1",
        suitability_kind="validation",
        suitability_ref="SYN-VAL-1",
        requires_batch=False,
        requires_equipment=False,
        requires_reagent=False,
        reason="Synthetic method",
        **(
            {"holding_hours": holding_hours, "holding_condition": "Synthetic station"}
            if holding_hours
            else {}
        ),
        **window,
    )
    approve(revision)
    _, plan = sampling.create_plan(
        actor=author,
        code="syn-caps-carton",
        title="Synthetic cap sampling",
        material=material,
        stage="incoming",
        basis="all",
        minimum_quantity=Decimal(1),
        quantity_unit="units",
        instructions="Identify the carton. Use the inspection selected for this lot.",
        rationale="Synthetic one-carton lots",
        reason="Synthetic controlled sampling",
        **window,
    )
    approve(plan)
    qualification = laboratory.record_qualification(
        actor=author,
        user=people["analyst"],
        activity=method.code,
        evidence_ref="SYN-QUAL-1",
        valid_from=window["effective_from"].date(),
        valid_until=window["effective_until"].date(),
        reason="Synthetic training evidence",
    )
    laboratory.approve_qualification(
        actor=approver,
        pin=pin,
        qualification=qualification,
        expected_revision=qualification.revision,
        reason="Independent training review",
    )
    data = {
        "people": people,
        "method": method,
        "material": material,
        "rules": rules,
        "window": window,
    }
    data["spec"] = specification(data, pin, draft=draft)
    return data


def specification(data, pin, *, scope="general", draft=False, rows=ROWS):
    people = data["people"]
    _, revision = catalog.create_specification(
        actor=people["author"],
        code=f"syn-cap-{scope}",
        title="Synthetic cap appearance",
        material=data["material"],
        stage="incoming",
        scope=scope,
        basis="Synthetic inspection bands",
        reason="Synthetic control",
        **data["window"],
    )
    if draft:
        return revision
    catalog.add_test_line(
        actor=people["author"],
        revision=revision,
        reason="Approve the bands as one scheme",
        code="finish",
        name="Finish defects",
        method=data["method"],
        required=True,
        unit="count",
        result_type="count",
        replicates=1,
        replicate_limits=False,
        stages=scheme(rows),
    )
    revision.refresh_from_db()
    return catalog.approve_revision(
        actor=people["approver"],
        pin=pin,
        revision=revision,
        expected_revision=revision.revision,
        reason="Check bands and procedure",
    )


def people_for(django_user_model):
    people = {}
    for name, roles in ROLES.items():
        person = django_user_model.objects.create_user(
            username=f"syn_parts_{name}",
            password=PASSWORD,
            first_name="Synthetic",
            last_name=name.title(),
        )
        person.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        set_pin(actor=person, pin=PIN, password=PASSWORD)
        people[name] = person
    return people


@pytest.fixture
def world(django_user_model):
    return build(people_for(django_user_model), PIN)


def receipt(size=21, **kwargs):
    return (
        on_site_receipt(
            quantity=Decimal(size), quantity_unit="units", container_description="Synthetic carton"
        )
        | kwargs
    )


def receive(data, number="SYN-CAP-01", size=21, *, scopes=None, **kwargs):
    actor = data["people"]["analyst"]
    lot = quality.receive_lot(
        actor=actor,
        number=number,
        material=data["material"].name,
        rules=data["rules"],
        reason="Synthetic identified components",
        receipt=receipt(size, **kwargs),
    )
    assignment = sampling.assign_requirements(
        actor=actor,
        lot=lot,
        material=data["material"],
        stage="incoming",
        scopes=scopes,
        reason="Assign synthetic component inspection",
    )
    assert assignment.status == "hold"
    lot.refresh_from_db()
    return lot


def choose(data, lot, severity="normal", who="approver", **changes):
    preview = inspections.preview(lot)
    options = {
        "actor": data["people"][who],
        "pin": PIN,
        "lot": lot,
        "expected_revision": lot.revision,
        "basis": preview.basis,
        "whole_lot": True,
        "evidence": "SYN-REVIEW-31",
        "choices": {request.key: severity for request in preview.requests},
        "reason": "Site review of this series and the full item count",
    }
    return inspections.choose(**(options | changes))


def start(data, lot, *, sampled_at=None):
    actor = data["people"]["analyst"]
    sample = sampling.record_sampling(
        actor=actor,
        lot=lot,
        reference=f"{lot.number}-S",
        sampled_at=sampled_at or timezone.now(),
        containers_total=1,
        containers_sampled=1,
        container_ids="SYN-BOX-01",
        quantity=Decimal(15),
        quantity_unit="units",
        location="Synthetic inspection station",
        reason="Sample the assigned component lot",
    ).sample
    (test,), holds = analytical.assign_tests(actor=actor, sample=sample, reason="Inspect finish")
    assert holds == []
    return test


def correct(data, lot, size=21, **kwargs):
    quality.correct_receipt(
        actor=data["people"]["analyst"],
        receipt=quality.current_receipt(lot),
        reason="Correct synthetic receipt",
        **receipt(size, **kwargs),
    )
    lot.refresh_from_db()


def test_choose_before_testing_then_carry_the_same_plan_through_review_and_release(world):
    people = world["people"]
    lot = receive(world)
    with pytest.raises(catalog.ApplicabilityHold, match="signed inspection"):
        sampling.test_requirements(lot)
    before = world["spec"].approved_hash
    lot = choose(world, lot)
    assignment = sampling.current_assignment(lot)
    (selected,) = assignment.payload["inspections"]
    item = InspectionDecision.objects.get()
    assert selected["decision"] == item.pk
    assert selected["receipt"] == item.receipt_id
    assert selected["sequence"] == 1 and selected["minimum"] == 21
    assert selected["severity"] == "normal" and selected["population"] == 21
    assert assignment.payload_hash == catalog.digest(assignment.payload)
    assert ElectronicSignature.objects.get(meaning=inspections.MEANING).revision == lot.revision
    assert AuditEvent.objects.get(action="lot.inspection_selected").after["population"] == 21
    assert sampling.test_requirements(lot)["finish"]["stages"] == stage_tests.attribute_plan(
        stage_tests.ITEMS, 7, 2, (8, 0, 3)
    )
    assert quality.disposition_denial(people["approver"], lot)
    assert Lot.objects.filter(
        quality.disposition_authored_by(people["approver"].pk), pk=lot.pk
    ).exists()
    test = start(world, lot)
    assert analytical.subject_refusal(test) is None
    record(world, test, "1")
    record(world, test, "1")
    submit(world, test)
    review(world, test)
    with pytest.raises(ValidationError) as refused:
        dispose({**world, "lot": lot}, people["approver"])
    assert refused.value.messages == [quality.SELF_DISPOSITION]
    released = dispose({**world, "lot": lot}, people["author"])
    assert released.state == "released"
    assert (
        sampling.requirements_in_force(released)["finish"]["stages"] == test.requirement["stages"]
    )
    assert list(lot_record.collect(released).records("inspections")) == [item]
    world["spec"].refresh_from_db()
    assert world["spec"].approved_hash == before
    with pytest.raises(DatabaseError), transaction.atomic():
        InspectionDecision.objects.update(severity="reduced")
    with pytest.raises(DatabaseError), transaction.atomic():
        InspectionDecision.objects.all().delete()


def test_decisions_are_prospective_ordered_and_never_reinterpreted(world):
    first = receive(world, size=20)
    second = receive(world, number="SYN-CAP-02")
    stale = inspections.preview(second).basis
    choose(world, first)
    initial = sampling.current_requirements(first)
    with pytest.raises(ValidationError, match="series"):
        choose(world, second, "tightened", basis=stale)
    choose(world, second, "tightened")
    third = receive(world, number="SYN-CAP-03")
    choose(world, third, "reduced")
    decisions = list(InspectionDecision.objects.order_by("sequence"))
    assert [d.severity for d in decisions] == ["normal", "tightened", "reduced"]
    assert [d.previous_id for d in decisions] == [None, decisions[0].pk, decisions[1].pk]
    assert sampling.current_requirements(first) == initial
    assert sampling.test_requirements(second)["finish"]["upper_limit"] == "0"
    with pytest.raises(ValidationError):
        choose(world, third, "normal")
    with pytest.raises(PermissionDenied):
        sampling.assign_requirements(
            actor=world["people"]["reviewer"],
            lot=first,
            material=world["material"],
            stage="incoming",
            reason="Attempt",
        )


@pytest.mark.parametrize(
    "size,changes", [("20.5", {}), (21, {"quantity_unit": "kg"}), (101, {}), (9, {})]
)
def test_unusable_population_leaves_an_explicit_hold_and_no_decision(world, size, changes):
    lot = receive(world, size=size, **changes)
    assert inspections.preview(lot).blocker
    with pytest.raises(ValidationError):
        choose(world, lot)
    assert not InspectionDecision.objects.exists()
    with pytest.raises(catalog.ApplicabilityHold, match="whole units|No approved inspection band"):
        sampling.current_requirements(lot)


def test_unsigned_or_unauthorized_choices_never_bind_and_pin_failure_survives(world):
    lot = receive(world)
    for who in ("reviewer", "analyst"):
        with pytest.raises(PermissionDenied):
            choose(world, lot, who=who)
    for change in (
        {"whole_lot": False},
        {"whole_lot": 1},
        {"evidence": " "},
        {"choices": {}},
        {"severity": "minor"},
        {"expected_revision": lot.revision - 1},
    ):
        with pytest.raises(ValidationError):
            choose(world, lot, **change)
    for _ in range(5):
        with pytest.raises(ValidationError, match="not accepted"):
            choose(world, lot, pin="00000000")
    with pytest.raises(ValidationError, match="temporarily locked"):
        choose(world, lot)
    assert AuditEvent.objects.filter(action="signature.denied").count() == 6
    assert not InspectionDecision.objects.exists()
    assert sampling.current_assignment(lot).status == "hold"
    assert not ElectronicSignature.objects.filter(meaning=inspections.MEANING).exists()


def test_simultaneous_choices_advance_a_series_once(world):
    lots = [receive(world, number=f"SYN-CAP-{n}") for n in range(2)]
    tokens = [inspections.preview(lot).basis for lot in lots]

    def attempt(i):
        try:
            return choose(world, lots[i], who=("author", "approver")[i], basis=tokens[i]).pk
        except ValidationError as exc:
            assert inspections.STALE in exc.messages
            return None
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, range(2)))
    assert results.count(None) == 1
    assert InspectionDecision.objects.count() == 1
    assert ElectronicSignature.objects.filter(meaning=inspections.MEANING).count() == 1


def test_correction_before_testing_requires_a_new_attestation_and_preserves_the_first(world):
    lot = receive(world)
    lot = choose(world, lot)
    previous = sampling.current_assignment(lot)
    correct(world, lot, size=20)
    with pytest.raises(catalog.ApplicabilityHold, match="receipt changed"):
        sampling.current_requirements(lot)
    assert sampling.sampling_blocker(lot) == inspections.CORRECTED
    assert inspections.CORRECTED in sampling.lot_blockers(lot)
    new = sampling.assign_requirements(
        actor=world["people"]["author"],
        lot=lot,
        material=world["material"],
        stage="incoming",
        reason="Reconfirm the corrected case count",
    )
    assert new.status == "hold"
    lot.refresh_from_db()
    with pytest.raises(PermissionDenied, match="Another quality person"):
        choose(world, lot)
    choose(world, lot, severity="tightened", who="author")
    new = sampling.current_requirements(lot)["inspections"][0]
    previous.refresh_from_db()
    old = previous.payload["inspections"][0]
    assert new["population"] == 20 and old["population"] == 21
    assert new["receipt"] != old["receipt"]
    assert new["previous"] == old["decision"]
    notices = sampling.decision_notices(lot)
    assert any("Outside the current assignment" in n and "21 items" in n for n in notices)
    assert any("Applied" in n and "20 items" in n for n in notices)


def test_correction_in_testing_with_the_same_basis_needs_signed_reconciliation(world):
    lot = choose(world, receive(world))
    original = sampling.current_assignment(lot)
    test = start(world, lot)
    correct(world, lot, container_description="Synthetic single carton, description corrected")
    assert analytical.subject_refusal(test) == inspections.CORRECTED
    assert not any("does not block" in n for n in sampling.replacement_notices(lot))
    with pytest.raises(ValidationError, match="receipt changed"):
        record(world, test, "0")
    preview = sampling.replacement_preview(lot)
    assert preview.possible and preview.versions[0]["kind"] == "inspection"
    assert preview.carried and not preview.superseded
    actual = sampling.replace_requirements(
        actor=world["people"]["author"],
        lot=lot,
        pin=PIN,
        expected_revision=lot.revision,
        reason="Confirm the unchanged source, item count and decision",
        basis=preview.basis,
    )
    current = sampling.current_requirements(actual)["inspections"][0]
    old = original.payload["inspections"][0]
    assert current["signed_receipt"] == old["receipt"]
    assert current["receipt"] == quality.current_receipt(lot).pk
    assert current["severity"] == old["severity"]
    assert current["decision"] == old["decision"]
    assert any("reconciled with receipt" in n for n in sampling.decision_notices(actual))
    assert analytical.subject_refusal(test) is None
    record(world, test, "0")


@pytest.mark.parametrize("changes", [{"size": 23}, {"shipment_ref": "DIFFERENT-DOCUMENT"}])
def test_a_changed_population_or_source_cannot_be_reinterpreted_during_testing(world, changes):
    lot = choose(world, receive(world))
    test = start(world, lot)
    correct(world, lot, **changes)
    assert sampling.replacement_preview(lot).reasons == [inspections.CANNOT_RECONCILE]
    assert sampling.sampling_blocker(lot) == inspections.CANNOT_RECONCILE
    for action in [
        lambda: sampling.requirements_in_force(lot),
        lambda: sampling.test_requirements(lot),
        lambda: dispose({**world, "lot": lot}, world["people"]["author"]),
        lambda: record(world, test, "0"),
    ]:
        with pytest.raises(ValidationError, match="changes the population or source"):
            action()
    with pytest.raises(ValidationError, match="before testing"):
        choose(world, lot)
    assert not test.observations.exists()


def test_scope_conflicts_survive_selection_and_certificates_compare_the_frozen_statements(world):
    from reporting import certificate_data, conformity
    from reporting import services as reporting
    from tests.test_customer_certificates import flat, issue

    specification(world, PIN, scope="overlay", rows=ROWS.replace("8 0 3 7 2 3", "11 1 2"))
    lot = choose(world, receive(world, scopes=["general", "overlay"]))
    assert sampling.current_assignment(lot).status == "hold"
    preview = sampling.decision_preview(lot)
    assert preview.possible and {c["code"] for c in preview.conflicts} == {"finish"}
    assert sampling.decision_denial(world["people"]["approver"], lot)
    lot = sampling.decide_conflicts(
        actor=world["people"]["author"],
        pin=PIN,
        lot=lot,
        expected_revision=lot.revision,
        reason="The general statement applies to this synthetic market",
        choices={"finish": "general"},
        basis=preview.basis,
    )
    payload = sampling.current_requirements(lot)
    assert {row["scope"] for row in payload["inspections"]} == {"general", "overlay"}
    assert payload["tests"][0]["sources"] == ["general"]
    assert any("Alternative" in n and "overlay" in n for n in sampling.decision_notices(lot))
    test = start(world, lot)
    record(world, test, "0")
    submit(world, test)
    review(world, test)
    released = dispose({**world, "lot": lot}, world["people"]["author"])
    evidence, _, _ = reporting.preview(released)
    native = evidence["native"]
    assert len(native["inspections"]) == 2
    assert [i["applied"] for i in native["inspections"]] == [True, False]
    statements = native["conformity"][0]["statements"]
    assert [s["outcome"] for s in statements] == [conformity.CONFORMS, conformity.NOT_JUDGED]
    assert "11 units" in statements[1]["requirement"]
    assert not conformity.scope_blockers(evidence, "general")
    assert conformity.scope_blockers(evidence, "overlay")
    version = issue(world, released, scope="general").versions.get()
    encoded = bytes(version.data)
    (reported,) = json.loads(encoded)["inspections"]
    assert "applied" not in reported
    assert {**reported, "applied": True} == native["inspections"][0]
    assert b"SYN-REVIEW-31" not in encoded and b"overlay" not in encoded
    assert "normal inspection" in flat(version.snapshot)
    assert "alternative statement" not in flat(version.snapshot)
    full = {**version.snapshot, "report": {**version.snapshot["report"], "scope": ""}}
    assert certificate_data.build(full)["inspections"] == native["inspections"]
    assert "alternative statement" in flat(full)


def test_failed_commit_rolls_back_every_decision_its_audit_and_the_assignment(world, monkeypatch):
    specification(world, PIN, scope="overlay")
    lot = receive(world, scopes=["general", "overlay"])
    current = sampling.current_assignment(lot)
    before = AuditEvent.objects.count()

    def refuse(*args, **kwargs):
        raise ValidationError("Assignment refused")

    monkeypatch.setattr(sampling, "_store_assignment", refuse)
    with pytest.raises(ValidationError, match="Assignment refused"):
        choose(world, lot)
    assert not InspectionDecision.objects.exists()
    assert sampling.current_assignment(lot) == current
    assert AuditEvent.objects.count() == before
    assert not ElectronicSignature.objects.filter(meaning=inspections.MEANING).exists()


def test_the_signing_page_checks_authorship_and_clears_failed_credentials(world, client):
    from django.urls import reverse

    lot = receive(world)
    url = reverse("sampling:inspection", args=[lot.pk])
    back = reverse("sampling:lot", args=[lot.pk])
    people = world["people"]
    for who in ["reviewer", "analyst"]:
        client.force_login(people[who])
        assert "Select inspection" not in client.get(back).content.decode()
        denied = client.get(url)
        assert denied.status_code == 403
        assert 'name="pin"' not in denied.content.decode()
        assert 'name="signature_username"' not in denied.content.decode()
        assert 'name="whole_lot"' not in denied.content.decode()
    signer = people["approver"]
    client.force_login(signer)
    assert "Select inspection" in client.get(back).content.decode()
    page = client.get(url)
    assert page.status_code == 200
    preview = page.context["preview"]
    key = preview.requests[0].key
    data = {
        key: "reduced",
        "expected_revision": str(lot.revision),
        "basis": preview.basis,
        "signature_username": signer.username,
        "whole_lot": "on",
        "pin": PIN,
        "reason": "Series reviewed independently",
        "evidence": "SYN-31",
    }
    for invalid in [{"whole_lot": ""}, {key: ["normal", "reduced"]}, {"pin": "00000000"}]:
        failed = client.post(url, data | invalid)
        assert failed.status_code == 422
        assert 'value="00000000"' not in failed.content.decode()
        assert not InspectionDecision.objects.exists()
    response = client.post(url, data)
    assert response.status_code == 302 and response.url == back
    record_page = client.get(back).content.decode()
    assert "finish · Reduced" in record_page and "SYN-31" in record_page
    assert 'data-signature-meaning="inspection_selected"' in record_page
    assert "Select inspection" not in record_page


@pytest.mark.parametrize("action", ["disposition", "lot_reject"])
def test_inspection_signer_sees_every_author_exclusion_before_signing(world, client, action):
    from django.urls import reverse

    lot = choose(world, receive(world))
    client.force_login(world["people"]["approver"])
    page = client.get(reverse(f"quality:{action}", args=[lot.pk]))
    assert page.status_code == 403
    assert b"own receipt, supplier certificate, sampling or test data" in page.content
    assert b"an inspection selection you signed" in page.content
    assert b"expiry and retest dates you recorded" in page.content
    assert b"a supplier result you proposed in place of a test" in page.content
    assert b'name="pin"' not in page.content
    assert b'name="signature_username"' not in page.content


def test_corrected_receipt_is_held_everywhere_and_the_replacement_clears_the_hold(world, client):
    from django.urls import reverse

    from quality import dashboard, route

    lot = choose(world, receive(world))
    test = start(world, lot)
    client.force_login(world["people"]["author"])
    queue = dashboard.lot_queue("applicability-hold")
    annotated = route.annotate_route(Lot.objects.filter(pk=lot.pk))
    assert not queue.filter(pk=lot.pk).exists()
    assert annotated.get().route_assignment == "ready"
    correct(world, lot, container_description="Corrected case description")
    assert annotated.get().route_assignment == "hold"
    assert queue.filter(pk=lot.pk).exists()
    assert not dashboard.lot_queue("awaiting-sampling").filter(pk=lot.pk).exists()
    held = client.get(reverse("sampling:lots"), {"status": "hold"})
    assert [row.pk for row in held.context["page_obj"]] == [lot.pk]
    assert (
        lot.number not in client.get(reverse("sampling:lots"), {"status": "ready"}).content.decode()
    )
    detail = client.get(reverse("quality:lot_detail", args=[lot.pk]))
    assert detail.context["route"][0]["state"] == "held"
    assert "The receipt changed after the inspection" in detail.content.decode()
    assert (
        "The receipt changed after the inspection"
        in client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    )
    preview = sampling.replacement_preview(lot)
    sampling.replace_requirements(
        actor=world["people"]["author"],
        lot=lot,
        pin=PIN,
        expected_revision=lot.revision,
        reason="Reconcile identical population",
        basis=preview.basis,
    )
    assert not queue.filter(pk=lot.pk).exists()
    assert annotated.get().route_assignment == "ready"
    assert (
        client.get(reverse("quality:lot_detail", args=[lot.pk])).context["route"][0]["state"]
        == "done"
    )


def revise(data):
    return catalog.new_specification_revision(
        actor=data["people"]["author"],
        specification=data["spec"].specification,
        basis="Next review of the synthetic site policy",
        reason="Reapprove the same bands for a new version",
        **data["window"],
    )


def test_catalog_approval_invalidates_an_open_selection_and_never_rebinds_a_started_lot(world):
    first = choose(world, receive(world))
    original = sampling.current_requirements(first)
    test = start(world, first)
    lot = receive(world, number="SYN-CAP-02")
    reviewed = inspections.preview(lot)
    draft = revise(world)
    assert draft.tests.get().stages == scheme()
    assert inspections.preview(lot).basis == reviewed.basis

    def approve(person):
        return catalog.approve_revision(
            actor=world["people"][person],
            pin=PIN,
            revision=draft,
            expected_revision=draft.revision,
            reason="Check the full copied scheme",
        )

    with pytest.raises(PermissionDenied, match="another quality approver"):
        approve("author")
    current = approve("approver")
    with pytest.raises(ValidationError, match="approved requirements changed"):
        choose(world, lot, basis=reviewed.basis)
    decision = inspections.preview(lot).requests[0]
    assert decision.revision == current and decision.previous is None
    choose(world, lot)
    assert InspectionDecision.objects.filter(specification_revision=current, sequence=1).exists()
    assert sampling.current_requirements(first) == original
    assert test.requirement["stages"] == sampling.test_requirements(first)["finish"]["stages"]
    assert inspections.NO_NEW_PLAN in sampling.replacement_preview(first).reasons
    with pytest.raises(catalog.ApplicabilityHold, match="new inspection"):
        sampling.requirements_in_force(first)


def test_an_inspection_requires_the_exact_lot_signature_and_controlled_line_at_commit(world):
    lot = choose(world, receive(world))
    decision = InspectionDecision.objects.get()
    draft = revise(world)
    for changes in (
        {"lot_revision": lot.revision + 1, "test_code": "unsigned"},
        {"test_code": "outside-approval"},
        {"specification_revision": draft},
    ):
        forged = copy(decision)
        forged.pk = None
        forged.series = catalog.digest("synthetic attempted second decision")
        for name, value in changes.items():
            setattr(forged, name, value)
        with pytest.raises(DatabaseError, match="linked lot signature"), transaction.atomic():
            forged.save(force_insert=True)
    assert list(InspectionDecision.objects.all()) == [decision]


def test_series_are_separate_for_distinct_suppliers_and_manufacturing_sites(world):
    lots = []
    for n in (1, 2):
        supplier = create_supplier(
            actor=world["people"]["author"],
            code=f"syn-cap-supplier-{n}",
            name=f"Synthetic molded cap supplier {n}",
            location="Exampletown",
            reason="Synthetic supplier",
        )
        for location in ("Synthetic Site A", "Synthetic Site B", "Synthetic Site A"):
            data = supplier_receipt(
                supplier,
                manufacturer="Synthetic molding",
                manufacturer_location=location,
                manufacturer_lot=f"SYN-MFG-{len(lots)}",
                supplier_lot=f"SYN-S-{len(lots)}",
                quantity=Decimal(21),
                quantity_unit="units",
            )
            lot = receive(world, number=f"SYN-SUP-{len(lots)}", **data)
            lots.append(choose(world, lot))
    decisions = [InspectionDecision.objects.get(lot=lot) for lot in lots]
    assert [d.sequence for d in decisions] == [1, 1, 2, 1, 1, 2]
    assert [d.previous_id for d in decisions[2::3]] == [decisions[0].pk, decisions[3].pk]
    assert len({d.series for d in decisions}) == 4


def test_an_analyst_cannot_set_aside_a_signed_inspection(world):
    lot = choose(world, receive(world))
    current = sampling.current_assignment(lot)
    actor = world["people"]["analyst"]
    actor.groups.remove(Group.objects.get(name="quality"))
    with pytest.raises(PermissionDenied, match="inspection is signed"):
        sampling.assign_requirements(
            actor=actor,
            lot=lot,
            material=world["material"],
            stage="incoming",
            reason="Try to override the signed selection",
        )
    assert sampling.current_assignment(lot) == current


@pytest.mark.parametrize("submitted", [True, False])
def test_a_correction_holds_new_tests_without_stranding_a_failing_result(world, client, submitted):
    from django.urls import reverse

    from analytical.models import Investigation
    from quality import rejection
    from tests.test_lot_rejection import reject

    people = world["people"]
    lot = choose(world, receive(world))
    test = start(world, lot)
    record(world, test, "3")
    if submitted:
        _, investigation = submit(world, test)
    correct(world, lot, size=23)
    test.refresh_from_db()
    assert analytical.subject_refusal(test) == inspections.CANNOT_RECONCILE
    client.force_login(people["reviewer" if submitted else "closer"])
    action = "analytical:test_review" if submitted else "analytical:test_not_completed"
    page = client.get(reverse(action, args=[test.pk]))
    assert page.status_code == 200 and "Inspection held" in page.content.decode()
    if submitted:
        review(world, test)
    else:
        with pytest.raises(ValidationError, match="changes the population"):
            submit(world, test)
        analytical.record_not_completed(
            actor=people["closer"],
            pin=PIN,
            test=test,
            expected_revision=test.revision,
            cause="other",
            reason="Cannot continue inspection after the population changed",
        )
        investigation = Investigation.objects.get(test=test)
    assert not rejection.rejection_preview(lot).possible
    analytical.add_entry(
        actor=people["reviewer"],
        investigation=investigation,
        kind="assessment",
        text="Review synthetic counts against the original held inspection",
    )
    investigation.refresh_from_db()
    with pytest.raises(ValidationError, match="changes the population"):
        analytical.authorize_retest(
            actor=people["author"],
            pin=PIN,
            investigation=investigation,
            expected_revision=investigation.revision,
            kind="retest",
            reason="Attempt",
        )
    client.force_login(people["independent"])
    conclude = client.get(reverse("analytical:conclude", args=[investigation.pk]))
    assert conclude.status_code == 200 and "Inspection held" in conclude.content.decode()
    analytical.conclude(
        actor=people["independent"],
        pin=PIN,
        investigation=investigation,
        expected_revision=investigation.revision,
        outcome="confirmed",
        assignable_cause="",
        reason="Failure confirmed on the original frozen record",
        no_nonconformance_reason="Synthetic investigation only",
    )
    assert inspections.CANNOT_RECONCILE in sampling.lot_blockers(lot)
    assert quality.disposition_denial(people["approver"], lot)
    rejected = reject({**world, "lot": lot}, who="author")
    assert rejected.state == "rejected"
    assert rejected.disposition_evidence["investigations"][0]["outcome"] == "confirmed"


def test_a_receipt_hold_cannot_be_bypassed_by_recording_an_unfinished_repeat(world):
    lot = choose(world, receive(world))
    test = start(world, lot)
    correct(world, lot, size=23)
    with pytest.raises(ValidationError, match="changes the population"):
        analytical.record_not_completed(
            actor=world["people"]["independent"],
            pin=PIN,
            test=test,
            expected_revision=test.revision,
            cause="other",
            repeat="same",
            reason="Try to close and repeat the test while held",
        )
    assert not test.children.exists()


def test_a_late_submitted_result_still_needs_acceptance_and_review_while_held(
    django_user_model, client
):
    from django.urls import reverse

    from analytical import holding

    people = people_for(django_user_model)
    world = build(people, PIN, holding_hours=1)
    lot = choose(world, receive(world))
    test = start(world, lot, sampled_at=timezone.now() - timedelta(hours=2))
    record(world, test, "0")
    submit(world, test)
    correct(world, lot, size=24)
    with pytest.raises(ValidationError, match="accepts the late start"):
        review(world, test)
    test.refresh_from_db()
    client.force_login(people["independent"])
    page = client.get(reverse("analytical:test_late_start", args=[test.pk]))
    assert page.status_code == 200 and "Inspection held" in page.content.decode()
    holding.accept_late_start(
        actor=people["independent"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Review the recorded timing only",
    )
    client.force_login(people["reviewer"])
    detail = client.get(reverse("analytical:test_detail", args=[test.pk]))
    assert detail.context["can_review"] and not detail.context["can_return"]
    with pytest.raises(ValidationError, match="changes the population"):
        test.refresh_from_db()
        analytical.return_test(
            actor=people["reviewer"],
            test=test,
            expected_revision=test.revision,
            reason="Attempt a return",
        )
    review(world, test)
    with pytest.raises(ValidationError, match="changes the population"):
        dispose({**world, "lot": lot}, people["author"])


def test_inspections_resolve_in_a_single_queue_read(world, django_assert_num_queries):
    from config.integrations import CatalogRequirementProvider

    lots = [choose(world, receive(world, number=f"SYN-QUEUE-{i}")) for i in range(3)]
    correct(world, lots[1], size=20)
    provider = CatalogRequirementProvider()
    with django_assert_num_queries(1):
        results = provider.requirements_by_lot(lots)
    assert [bool(results[lot.pk]) for lot in lots] == [True, False, True]


def _mixed_lot(world):
    people = world["people"]
    revision = specification(world, PIN, scope="individual", draft=True)
    catalog.add_test_line(
        actor=people["author"],
        revision=revision,
        reason="Synthetic identity control",
        code="identity",
        name="Identity",
        method=world["method"],
        result_type="qualitative",
        expected_text="Matches drawing",
        expected_result="conforms",
        required=True,
        per_container=True,
    )
    revision.refresh_from_db()
    catalog.approve_revision(
        actor=people["approver"],
        pin=PIN,
        revision=revision,
        expected_revision=revision.revision,
        reason="Individual mark",
    )
    return receive(world, scopes=["general", "individual"], containers=2)


def test_signed_lot_inspection_and_individual_identity_use_distinct_samples(world):
    from sampling.tests.container_cases import assign, collect, complete, item

    people = world["people"]
    lot = choose(world, _mixed_lot(world))
    inputs = sampling.test_requirements(lot)
    assert inputs["identity"]["per_container"]
    assert inputs["finish"]["stages"] == stage_tests.attribute_plan(
        stage_tests.ITEMS, 7, 2, (8, 0, 3)
    )
    event = collect(world, lot, "C1", "C2", total=2, extra=[item(lot, "LOT")])
    (one, two), holds = assign(world, lot)
    assert not holds
    for test in (one, two):
        assert test.test_code == "identity"
        complete(world, test, pin=PIN)
    (inspection,), holds = analytical.assign_tests(
        actor=people["analyst"],
        sample=event.sources.get(kind="lot").sample,
        reason="Inspect the lot",
    )
    assert not holds and inspection.test_code == "finish"
    assert quality.disposition_blockers(lot)
    record(world, inspection, "1")
    record(world, inspection, "1")
    submit(world, inspection)
    review(world, inspection)
    lot.refresh_from_db()
    assert not quality.disposition_blockers(lot)
    with pytest.raises(ValidationError) as refused:
        dispose({**world, "lot": lot}, people["approver"])
    assert refused.value.messages == [quality.SELF_DISPOSITION]
    released = dispose({**world, "lot": lot}, people["independent"])
    assert released.state == "released"
    facts = released.disposition_evidence["analytical"]
    assert sorted(row["test_code"] for row in facts["results"]) == [
        "finish",
        "identity",
        "identity",
    ]
    (line,) = facts["container_checks"]
    assert line["count"] == line["total"] == 2
    assert list(lot_record.collect(released).records("inspections")) == [
        InspectionDecision.objects.get()
    ]


@pytest.mark.parametrize("stage", ["pending", "signed", "corrected"])
def test_add_sample_cannot_leave_an_inspection_without_sampling_provenance(world, client, stage):
    from django.urls import reverse

    actor = world["people"]["analyst"]
    lot = receive(world)
    if stage != "pending":
        lot = choose(world, lot)
    if stage == "corrected":
        correct(world, lot, container_description="Corrected case description")
    collected_at = timezone.now()
    before = AuditEvent.objects.count(), lot.revision
    data = {"reference": "SYN-UNLINKED", "reason": "Synthetic sample"}
    with pytest.raises(ValidationError, match="sampling"):
        quality.add_sample(actor=actor, lot=lot, collected_at=collected_at, **data)

    direct = reverse("quality:sample_new", args=[lot.pk])
    record = reverse("sampling:sampling_new", args=[lot.pk])
    requirements = reverse("sampling:lot", args=[lot.pk])
    client.force_login(actor)
    detail = client.get(reverse("quality:lot_detail", args=[lot.pk])).content.decode()
    assert direct not in detail
    assert (f'href="{record}"' in detail) == (stage == "signed")
    assert requirements in detail
    expected = record if stage == "signed" else requirements
    submitted = data | {"collected_at": collected_at.strftime("%Y-%m-%dT%H:%M")}
    for response in (client.get(direct, follow=True), client.post(direct, submitted, follow=True)):
        assert response.status_code == 200 and response.redirect_chain[-1][0] == expected
    lot.refresh_from_db()
    assert not lot.samples.exists()
    assert (AuditEvent.objects.count(), lot.revision) == before
    if stage == "signed":
        test = start(world, lot)
        record = sampling.current_records(lot)[test.sample_id]
        assert record.assignment == sampling.current_assignment(lot)
        assert not sampling.lot_blockers(lot)


def test_an_open_sample_form_cannot_race_the_initial_inspection_hold(world, monkeypatch):
    from laboratory.tests.helpers import run_interleaved

    people = world["people"]
    lot = quality.receive_lot(
        actor=people["analyst"],
        number="SYN-BEFORE-HOLD",
        material=world["material"].name,
        rules=world["rules"],
        receipt=receipt(),
        reason="Synthetic lot before assignment",
    )
    assert sampling.current_assignment(lot) is None
    results = run_interleaved(
        monkeypatch,
        sampling,
        "record_event",
        lambda: sampling.assign_requirements(
            actor=people["author"],
            lot=lot,
            material=world["material"],
            stage="incoming",
            reason="Approved lot-size scheme",
        ),
        lambda: quality.add_sample(
            actor=people["analyst"],
            lot=lot,
            reference="SYN-RACING",
            collected_at=timezone.now(),
            reason="Stale sample form",
        ),
    )
    assert results["first"].status == "hold" and results["first"].payload is None
    assert isinstance(results["second"], ValidationError)
    assert not lot.samples.exists()
    assert not AuditEvent.objects.filter(action="sample.collected").exists()


def test_assignment_action_tracks_the_receipt_hold_and_returns_after_selection(world, client):
    from django.urls import reverse

    from analytical.models import AnalyticalTest

    actor = world["people"]["analyst"]
    lot = choose(world, receive(world))
    collected = sampling.record_sampling(
        actor=actor,
        lot=lot,
        reference="SYN-RECONCILE",
        sampled_at=timezone.now(),
        containers_total=1,
        containers_sampled=1,
        container_ids="SYN-BOX-01",
        quantity=Decimal("15"),
        quantity_unit="units",
        location="Synthetic inspection station",
        reason="Sample before receipt correction",
    )
    path = reverse("analytical:lot_testing", args=[lot.pk])
    client.force_login(actor)
    assign = b"Assign required tests"
    assert assign in client.get(path).content
    correct(world, lot, container_description="Corrected carton")
    held = client.get(path)
    assert inspections.CORRECTED in held.content.decode()
    assert assign not in held.content
    post = {"sample": collected.sample_id, "reason": "Check with prior form open"}
    refused = client.post(path, post, follow=True)
    assert inspections.CORRECTED in refused.content.decode()
    assert not AnalyticalTest.objects.filter(lot=lot).exists()
    sampling.assign_requirements(
        actor=world["people"]["author"],
        lot=lot,
        material=world["material"],
        stage="incoming",
        reason="Verify corrected carton",
    )
    lot.refresh_from_db()
    assert assign not in client.get(path).content
    lot = choose(world, lot, who="author")
    assert assign in client.get(path).content
    assert client.post(path, post).status_code == 302
    assert AnalyticalTest.objects.get(lot=lot).sample_id == collected.sample_id


def test_receipt_correction_holds_both_sampling_and_individual_assignment(world, client):
    from django.urls import reverse

    from analytical.models import AnalyticalTest
    from sampling.tests.container_cases import collect, item

    people = world["people"]
    client.force_login(people["analyst"])
    lot = _mixed_lot(world)
    direct = reverse("quality:sample_new", args=[lot.pk])
    record = reverse("sampling:sampling_new", args=[lot.pk])
    plan = reverse("sampling:lot", args=[lot.pk])
    detail = reverse("quality:lot_detail", args=[lot.pk])
    testing = reverse("analytical:lot_testing", args=[lot.pk])
    assert client.get(direct).url == plan
    assert record not in client.get(detail).content.decode()
    with pytest.raises(ValidationError, match="requirements"):
        quality.add_sample(
            actor=people["analyst"],
            lot=lot,
            reference="SYN-EARLY",
            collected_at=timezone.now(),
            reason="Entry opened before selection",
        )
    assert not lot.samples.exists()
    lot = choose(world, lot)
    assert client.get(direct).url == record
    assert f'href="{record}"' in client.get(detail).content.decode()
    event = collect(world, lot, "C1", "C2", total=2, extra=[item(lot, "LOT")])
    separate = event.sources.get(kind="lot").sample
    group = {"assign": "containers", "expected_revision": lot.revision, "reason": "Containers"}
    individual = {"sample": separate.pk, "reason": "Inspection"}
    active = client.get(testing).content
    assert b"Assign container tests" in active
    assert b"Assign required tests" in active
    correct(world, lot, containers=2, container_description="Corrected case")
    assert client.get(direct, follow=True).redirect_chain[-1][0] == plan
    for url in (detail, plan):
        held = client.get(url).content.decode()
        assert f'href="{record}"' not in held and f'href="{direct}"' not in held
        assert inspections.CORRECTED in held
    for page in (
        client.get(testing),
        client.post(testing, group, follow=True),
        client.post(testing, group | {"expected_revision": lot.revision}, follow=True),
        client.post(testing, individual, follow=True),
    ):
        assert inspections.CORRECTED in page.content.decode()
        assert b"Assign container tests" not in page.content
        assert b"Assign required tests" not in page.content
    assert not AnalyticalTest.objects.filter(lot=lot).exists()
    assert lot.samples.count() == 3
    pending = sampling.assign_requirements(
        actor=people["author"],
        lot=lot,
        material=world["material"],
        stage="incoming",
        scopes=["general", "individual"],
        reason="Reconcile container plan and corrected receipt",
    )
    assert pending.status == "hold"
    lot.refresh_from_db()
    lot = choose(world, lot, who="author")
    recovered = client.get(testing).content
    assert b"Assign container tests" in recovered and b"Assign required tests" in recovered
    assert client.post(testing, group | {"expected_revision": lot.revision}).status_code == 302
    assert client.post(testing, individual).status_code == 302
    tests = AnalyticalTest.objects.filter(lot=lot)
    assert tests.count() == 3
    assert tests.get(test_code="finish").sample == separate
    assert set(tests.filter(test_code="identity").values_list("sample_id", flat=True)) == set(
        lot.samples.exclude(pk=separate.pk).values_list("pk", flat=True)
    )
