"""Testing a released lot for an event. Only synthetic data."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.db.migrations.loader import MigrationLoader
from django.urls import reverse
from django.utils import timezone

from analytical import services as analytical
from analytical.models import AnalyticalTest
from core.models import AuditEvent, ElectronicSignature
from quality import additional_testing as extra
from quality import dates, events, reassessment
from quality.models import Reassessment
from reporting import services as reporting
from stability import services as stability
from tests.test_integrated_journey import PIN
from tests.test_reassessment import READINGS, begin, fresh, lot_record, released_world
from tests.test_reassessment_views import signed, text
from tests.test_result_types_journey import record, review, submit

pytestmark = pytest.mark.django_db(transaction=True)

REFERENCE = "SYN-CR-216"


@pytest.fixture
def world(django_user_model):
    return released_world(django_user_model, retest_in=None)


def values(lot):
    return {
        "event": "return",
        "event_number": REFERENCE,
        "origin": "returned",
        "sample_reference": "SYN-RETURN-216",
        "sampled_on": timezone.localdate(),
        "quantity": "40",
        "quantity_unit": "g",
        "containers": "SYN-PACK-2",
        "storage": "SYN room 3",
        "selected_tests": ["identity", "impurity"],
        "expected_revision": lot.revision,
        "criteria": analytical.pull_criteria_hash(extra.release_requirements(lot)),
    }


def start(world, **changes):
    return extra.start(
        actor=world["people"]["author"],
        lot=world["lot"],
        **(values(world["lot"]) | changes),
    )


def reviewed(world, item):
    for test in item.tests.all():
        record(world, test, READINGS[test.test_code])
        submit(world, test)
        review(world, test)
    return fresh(item)


def conclude(world, item, who="approver", outcome="agree", pin=PIN, **extras):
    return extra.conclude(
        actor=world["people"][who],
        pin=pin,
        item=item,
        expected_revision=item.revision,
        reason="Synthetic comparison",
        outcome=outcome,
        **extras,
    )


def withdrawal(world, unit="g"):
    actor = world["people"]["analyst"]
    reserve = stability.record_reserve(
        actor=actor,
        lot=world["lot"],
        reason="Synthetic reserve",
        identifier="SYN-RESERVE-216",
        container_description="SYN-PACK-1",
        storage_location="SYN room 2",
        quantity=Decimal("100"),
        quantity_unit=unit,
        test_quantity=Decimal("10"),
        retained_on=timezone.localdate(),
    )
    return stability.withdraw_from_reserve(
        actor=actor,
        reserve=reserve,
        quantity="30",
        purpose="complaint",
        reason="Synthetic",
        reference=REFERENCE,
    )


def from_reserve(world, step):
    return start(
        world,
        origin="reserve",
        event="complaint",
        withdrawal=step,
        sample_reference="",
        sampled_on=None,
        quantity=None,
        quantity_unit="",
        containers="",
        storage="",
    )


def test_additional_tests_preserve_release_dates_and_certificate(world, approved_issuer):
    lot, people = world["lot"], world["people"]
    _, evidence_hash, blockers = reporting.preview(lot)
    assert not blockers
    certificate = reporting.issue_report(
        actor=people["approver"],
        pin=PIN,
        lot=lot,
        evidence_hash=evidence_hash,
        reason="Synthetic issue",
        recipient="Synthetic quality recipient",
    ).versions.get(number=1)
    original = reporting.read_pdf(actor=people["reviewer"], version=certificate)
    before = lot_record(lot)
    item = start(world)
    assert item.label == f"AT-{item.pk}"
    assert item.tests.count() == 2
    for test in item.tests.all():
        assert test.sample_id is None and test.lot_id is None
        assert (
            test.requirement
            == AnalyticalTest.objects.get(lot=lot, test_code=test.test_code).requirement
        )
    assert not reassessment.open_reassessment(lot)
    assert not dates.annotate_in_force(type(lot).objects.filter(pk=lot.pk)).get().date_reassessing
    assert not reporting.preview(lot)[2]
    concluded = conclude(world, reviewed(world, item))
    assert concluded.outcome == "agree"
    assert concluded.result_evidence["at_release"]["impurity"]
    assert (
        concluded.result_evidence["assignment_hash"] == lot.disposition_evidence["assignment_hash"]
    )
    signature = ElectronicSignature.objects.get(meaning=extra.MEANING)
    assert signature.signer == people["approver"]
    assert signature.audit_event.action == "signed.results_compared"
    assert signature.content["outcome"] == "agree"
    assert lot_record(lot) == before
    assert not dates.in_force(lot).retest_on
    assert reporting.preview(lot)[1] == evidence_hash
    assert reporting.read_pdf(actor=people["reviewer"], version=fresh(certificate)) == original


def test_reserve_uses_the_recorded_portion_once_and_shows_current_lot_link(world):
    lot, people = world["lot"], world["people"]
    step = withdrawal(world)
    link = events.record_link(
        actor=people["author"],
        subject=lot,
        expected_revision=lot.revision,
        reason="Synthetic complaint",
        kind="complaint",
        system="SYN",
        number=REFERENCE,
    )
    item = from_reserve(world, step)
    assert item.quantity == step.quantity and item.quantity_unit == "g"
    assert item.sample_reference == step.identifier
    assert item.containers == "SYN-PACK-1" and item.storage == "SYN room 2"
    assert list(extra.linked_events(item)) == [link]
    with pytest.raises(ValidationError, match="unused withdrawal"):
        from_reserve(world, step)
    assert item.withdrawal_id == step.pk
    assert fresh(step) == step
    assert AuditEvent.objects.filter(action="lot.additional_testing_started").count() == 1


def test_previous_version_can_still_start_a_routine_reassessment(django_user_model):
    """The previous instance can finish a request after the new schema takes effect."""
    world = released_world(django_user_model)
    lot = world["lot"]
    state = MigrationLoader(connection).project_state([("quality", "0016_quality_event_deadlines")])
    previous = state.apps.get_model("quality", "Reassessment")
    entry = previous.objects.create(
        lot_id=lot.pk,
        reason="Synthetic scheduled reassessment during upgrade",
        sample_reference="SYN-RA-OVERLAP",
        sampled_on=timezone.localdate(),
        quantity=1,
        quantity_unit="g",
        containers="SYN-C001",
        dates_basis=reassessment._basis(lot),
        started_by_id=world["people"]["analyst"].pk,
    )
    current = reassessment.open_reassessment(lot)
    assert current.pk == entry.pk and current.selected_tests == []
    assert current.event == current.event_number == current.origin == ""
    assert current.storage == current.no_assessment_reason == ""


def test_service_checks_the_purpose_source_version_and_role_even_for_direct_calls(world):
    from tests.test_requirement_replacement import new_specification_version

    lot, people = world["lot"], world["people"]
    user = people["reviewer"]
    user.is_superuser = user.is_staff = True
    user.save()
    with pytest.raises(PermissionDenied):
        extra.start(actor=user, lot=lot, **values(lot))
    for invalid in (
        {"expected_revision": lot.revision - 1},
        {"criteria": "0" * 64},
        {"selected_tests": []},
        {"selected_tests": ["identity", "identity"]},
        {"selected_tests": ["unknown"]},
        {"event": "future"},
        {"event_number": " "},
        {"origin": "unknown"},
        {"sampled_on": timezone.localdate() + timedelta(days=1)},
        {"storage": " "},
        {"containers": " "},
        {"quantity": "0"},
        {"quantity": "5.11111"},
        {"quantity_unit": "other"},
        {"sample_reference": ""},
        {"origin": "reserve"},
    ):
        with pytest.raises(ValidationError):
            start(world, **invalid)
    new_specification_version(world)
    with pytest.raises(ValidationError, match="specification at release"):
        start(world, selected_tests=["assay"])
    assert not Reassessment.objects.exists()
    item = start(world, origin="stored", event="other")
    assert all("synthetic-rt-spec@v1" in test.spec.source for test in item.tests.all())
    assert reviewed(world, item).state == "open"
    assert conclude(world, fresh(item)).state == "concluded"


def test_conclusion_forbids_every_participant_even_across_roles_and_is_immutable(
    world, approved_issuer
):
    from core.models import PINCredential

    people = world["people"]
    item = start(world)
    with pytest.raises(ValidationError, match="Complete the selected"):
        conclude(world, item)
    completed = reviewed(world, item)
    with pytest.raises(ValidationError, match="Record changed"):
        conclude(world, item)
    with pytest.raises(PermissionDenied):
        conclude(world, completed, who="reviewer")
    people["reviewer"].groups.add(Group.objects.get(name="quality"))
    for who in ("author", "analyst", "reviewer"):
        with pytest.raises(PermissionDenied, match="Another quality person"):
            conclude(world, completed, who=who)
    with pytest.raises(ValidationError, match="PIN was not accepted"):
        conclude(world, completed, pin="invalid")
    assert PINCredential.objects.get(user=people["approver"]).failures == 1
    assert not ElectronicSignature.objects.filter(meaning=extra.MEANING).exists()
    assert fresh(item).state == "open"
    with pytest.raises(ValidationError, match="only when the results differ"):
        conclude(world, completed, no_assessment_reason="Not a difference")
    with pytest.raises(ValidationError, match="impact assessment"):
        conclude(world, completed, outcome="differ", no_assessment_reason="  ")
    for attempt in [
        {"selected_tests": ["impurity"]},
        {"event": ""},
        {"storage": "Other room"},
        {
            "state": "concluded",
            "outcome": "suitable",
            "retest_on": timezone.localdate(),
            "result_evidence": {"synthetic": 1},
            "decided_at": timezone.now(),
            "decision_reason": "Synthetic",
        },
    ]:
        with pytest.raises(DatabaseError), transaction.atomic():
            Reassessment.objects.filter(pk=item.pk).update(**attempt)
    decision = conclude(world, completed, outcome="differ", no_assessment_reason="Synthetic reason")
    assert decision.no_assessment_reason == "Synthetic reason"
    with pytest.raises(DatabaseError, match="immutable"), transaction.atomic():
        Reassessment.objects.filter(pk=item.pk).update(decision_reason="Other")
    with pytest.raises(ValidationError, match="open additional"):
        conclude(world, decision)
    assert not reporting.preview(world["lot"])[2]


def test_separate_from_retest_assessments_even_when_expired(client, django_user_model, monkeypatch):
    world = released_world(django_user_model, retest_in=4, expiry_in=5)
    lot, actor = world["lot"], world["people"]["approver"]
    ordinary = begin(world)
    later = timezone.localdate() + timedelta(days=30)
    monkeypatch.setattr(dates, "today", lambda: later)
    item = start(world)
    assert reassessment.open_reassessment(lot) == ordinary
    assert extra.release_requirements(lot)
    client.force_login(actor)
    assert (
        client.get(reverse("quality:additional_testing_detail", args=[ordinary.pk])).status_code
        == 404
    )
    for name in ("detail", "conclude", "withdraw"):
        assert (
            client.get(reverse(f"quality:reassessment_{name}", args=[item.pk])).status_code == 404
        )
    with pytest.raises(ValidationError, match="Only open additional"):
        conclude(world, ordinary)
    with pytest.raises(ValidationError, match="cannot change"):
        reassessment.conclude(
            actor=actor,
            pin=PIN,
            reassessment=item,
            expected_revision=item.revision,
            outcome="not_suitable",
            reason="Synthetic",
            retest_on=None,
        )
    with pytest.raises(ValidationError, match="cannot change"):
        reassessment.withdraw(
            actor=actor,
            pin=PIN,
            reassessment=item,
            expected_revision=item.revision,
            reason="Synthetic",
        )
    with pytest.raises(ValidationError, match="agree"):
        conclude(world, reviewed(world, item), outcome="suitable")
    assert fresh(item).state == "open" and not dates.in_force(lot).use_ended


def test_a_failure_opens_an_investigation_then_requires_follow_up(world, client, approved_issuer):
    from impact import services as impact
    from tests.test_reassessment import assess

    people, lot = world["people"], world["lot"]
    item = start(world, selected_tests=["impurity"])
    test = item.tests.get()
    record(world, test, "5.50")
    test, inv = submit(world, test)
    assert inv.lot_id is None
    assert not reporting.preview(lot)[2]
    client.force_login(people["analyst"])
    body = text(client.get(reverse("analytical:investigation_detail", args=[inv.pk])))
    assert "Additional testing held" in body and "end of the lot's use" not in body
    with pytest.raises((ValidationError, PermissionDenied)):
        analytical.review_test(
            actor=people["analyst"],
            pin=PIN,
            test=test,
            expected_revision=test.revision,
            reason="Attempt to self-review",
        )
    review(world, test)
    with pytest.raises(ValidationError, match="is open"):
        conclude(world, fresh(item))
    assess(world, inv)
    inv.refresh_from_db()
    analytical.conclude(
        actor=people["author"],
        pin=PIN,
        investigation=inv,
        expected_revision=inv.revision,
        outcome="confirmed",
        no_nonconformance_reason="Synthetic reason",
        assignable_cause="",
        reason="Confirmed failure",
    )
    item.refresh_from_db()
    with pytest.raises(ValidationError, match="confirmed failure"):
        conclude(world, item)
    with pytest.raises(ValidationError, match="impact assessment"):
        conclude(world, item, outcome="differ")
    day = timezone.localdate()
    assessment = impact.start(
        actor=people["author"],
        cause="other",
        title="Synthetic impact",
        description="Synthetic comparison",
        period_from=day,
        period_until=day,
        found_on=day,
    )
    with pytest.raises(ValidationError, match="Choose one"):
        conclude(
            world,
            item,
            outcome="differ",
            impact_assessment=assessment,
            no_assessment_reason="Unused",
        )
    decision = conclude(world, item, outcome="differ", impact_assessment=assessment)
    assert decision.impact_assessment == assessment
    assert decision.result_evidence["investigations"][0]["investigation"] == inv.label
    assert not dates.in_force(lot).use_ended
    assert not reporting.preview(lot)[2]
    body = text(client.get(reverse("quality:additional_testing_detail", args=[item.pk])))
    assert "Results differ" in body and assessment.label in body


def test_a_withdrawal_cannot_be_assigned_twice_in_parallel(world, monkeypatch):
    from laboratory.tests.helpers import run_interleaved

    step = withdrawal(world)
    outcomes = run_interleaved(
        monkeypatch,
        extra,
        "record_event",
        lambda: from_reserve(world, step),
        lambda: from_reserve(world, step),
    )
    assert outcomes["first"].withdrawal == step
    assert isinstance(outcomes["second"], ValidationError)
    assert Reassessment.objects.filter(withdrawal=step).count() == 1


def test_lot_record_and_product_review_keep_additional_tests_out_of_release_statistics(
    world, client
):
    import json

    from tests.test_lot_record_export import export, section, unpack
    from trending import review as product_review

    actor = world["people"]["approver"]
    day = timezone.localdate()
    before = product_review.summarize(actor, world["material"], day, day)
    item = conclude(world, reviewed(world, start(world)))
    data = product_review.summarize(actor, world["material"], day, day)
    rows = data.table("additional_testing").rows
    assert len(rows) == 1 and rows[0]["record"] == item.label
    assert rows[0]["outcome"] == "Results agree" and rows[0]["event_number"] == REFERENCE
    client.force_login(actor)
    page = client.get(
        reverse("trending:product_review"),
        {"material": world["material"].pk, "start": day, "end": day, "per_page": "50"},
    )
    assert page.status_code == 200
    assert page.context["additional_testing"].paginator.per_page == 50
    assert reverse("quality:additional_testing_detail", args=[item.pk]) in page.text
    assert REFERENCE in page.text and "Results agree" in page.text
    assert data.table("by_test").rows == before.table("by_test").rows
    assert not data.table("reassessments").rows
    assert (
        len(
            [
                r
                for r in data.table("results").rows
                if r["work"] == f"Additional testing {item.label}"
            ]
        )
        == 2
    )
    _, _, files = unpack(export(world, actor=actor))
    package = json.loads(files["record.json"])
    rows = section(package, "additional_testing")["records"]
    assert rows[0]["fields"]["event_number"] == REFERENCE
    assert rows[0]["fields"]["outcome"] == "agree"
    tests = set(item.tests.values_list("pk", flat=True))
    assert {r["id"] for r in section(package, "additional_tests")["records"]} == tests
    assert tests.isdisjoint({r["id"] for r in section(package, "tests")["records"]})
    assert tests <= {r["fields"]["test"] for r in section(package, "observations")["records"]}
    assert all(c["outcome"] == "intact" for c in package["checks"])


def test_pages_require_quality_and_independence_and_show_the_signed_comparison(world, client):
    lot, people = world["lot"], world["people"]
    url = reverse("quality:additional_testing_new", args=[lot.pk])
    lot_url = reverse("quality:lot_detail", args=[lot.pk])
    client.force_login(people["reviewer"])
    assert client.get(url).status_code == 403
    assert client.post(url, values(lot)).status_code == 403
    assert "Open additional testing" not in text(client.get(lot_url))
    client.force_login(people["author"])
    assert "Open additional testing" in text(client.get(lot_url))
    assert "synthetic-rt-spec v1" in text(client.get(url))
    assert client.post(url, values(lot) | {"criteria": "0" * 64}).status_code == 422
    response = client.post(url, values(lot))
    assert response.status_code == 302, text(response)
    item = Reassessment.objects.get(lot=lot)
    detail = reverse("quality:additional_testing_detail", args=[item.pk])
    signing = reverse("quality:additional_testing_conclude", args=[item.pk])
    assert response.url == detail
    assert client.get(reverse("labels:scan"), {"code": item.sample_reference}).url == detail
    assert "Another quality person" in text(client.get(detail))
    for test in item.tests.all():
        assert (
            detail in client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
        )
    assert "additional testing" in text(client.get(reverse("analytical:test_list")))
    item = reviewed(world, item)
    for role in ["author", "analyst", "reviewer"]:
        client.force_login(people[role])
        denied = client.get(signing)
        assert denied.status_code == 403 and 'name="pin"' not in denied.content.decode()
    client.force_login(people["approver"])
    assert "Sign and conclude" in text(client.get(signing))
    fields = signed(people["approver"], outcome="differ", expected_revision=item.revision)
    refused = client.post(signing, fields)
    assert refused.status_code == 422 and "link an impact assessment" in text(refused)
    assert f'value="{PIN}"' not in refused.content.decode()
    response = client.post(signing, fields | {"no_assessment_reason": "Synthetic comparison"})
    assert response.status_code == 302 and response.url == detail
    body = text(client.get(detail))
    assert "Results differ" in body and "Synthetic comparison" in body
    assert "Results differ" in text(client.get(lot_url))


@pytest.mark.parametrize("state", ["quarantine", "cancelled", "rejected"])
def test_nonreleased_lots_have_no_start_action_and_refuse_direct_requests(
    django_user_model, client, state
):
    from tests.test_lot_rejection import cancel, reject
    from tests.test_result_types_journey import build_world

    data = build_world(django_user_model)
    lot = data["lot"]
    if state == "cancelled":
        lot = cancel(data)
    elif state == "rejected":
        lot = reject(data, grounds="receipt")
    lot.refresh_from_db()
    assert lot.state == state
    actor = data["people"]["author"]
    client.force_login(actor)
    url = reverse("quality:additional_testing_new", args=[lot.pk])
    lot_url = reverse("quality:lot_detail", args=[lot.pk])
    assert "Open additional testing" not in text(client.get(lot_url))
    for request in (client.get, client.post):
        response = request(url, follow=True)
        assert response.redirect_chain == [(lot_url, 302)]
        assert "Only a released lot can have additional testing" in text(response)
    with pytest.raises(ValidationError, match="Only a released lot"):
        extra.start(
            actor=actor,
            lot=lot,
            event="complaint",
            event_number=REFERENCE,
            selected_tests=["identity"],
            origin="stored",
            expected_revision=lot.revision,
            criteria="0" * 64,
        )
    assert not Reassessment.objects.exists()


def test_preserves_nonstandard_reserve_units_without_inventing_a_conversion(world):
    from analytical import sample_use

    item = from_reserve(world, withdrawal(world, unit="sealed packs"))
    assert item.quantity_unit == "sealed packs"
    assert item.quantity == Decimal("30")
    held = sample_use.held(reassessment=item)
    assert held.left is None and held.recorded == "30 sealed packs"
    assert conclude(world, reviewed(world, item)).quantity_unit == "sealed packs"


def test_missing_signed_basis_and_failed_assignment_never_leave_partial_testing(world, monkeypatch):
    lot = world["lot"]
    data = values(lot)
    actor = world["people"]["author"]
    with monkeypatch.context() as patch:
        patch.setattr(extra, "frozen_assignment_payload", lambda _: None)
        with pytest.raises(ValidationError, match="cannot be verified"):
            extra.start(actor=actor, lot=lot, **data)

    def fail(**kwargs):
        raise ValidationError("Synthetic assignment refusal")

    with monkeypatch.context() as patch:
        patch.setattr(analytical, "assign_reassessment_tests", fail)
        with pytest.raises(ValidationError, match="assignment refusal"):
            extra.start(actor=actor, lot=lot, **data)
    assert not Reassessment.objects.exists()
    assert not AuditEvent.objects.filter(action="lot.additional_testing_started").exists()
    completed = reviewed(world, start(world))
    with monkeypatch.context() as patch:
        patch.setattr(extra, "frozen_assignment_payload", lambda _: None)
        with pytest.raises(ValidationError, match="cannot be verified"):
            conclude(world, completed)
    assert fresh(completed).state == "open"
    assert not ElectronicSignature.objects.filter(meaning=extra.MEANING).exists()


def test_identification_reviewers_cannot_sign_even_after_a_replacement(
    world, client, django_user_model
):
    from tests.test_reassessment_isolates import identify, pick, sign
    from tests.test_supplier_reliance import person

    people = world["people"]
    reviewers = ["first_id_review", "next_id_review"]
    for name in reviewers:
        people[name] = person(django_user_model, name, "reviewer", "quality")

    item = start(world, selected_tests=["tamc"])
    test = item.tests.get()
    record(world, test, "40")
    submit(world, test)
    review(world, test)
    isolate = pick(world, test)
    sign(world, identify(world, isolate), who=reviewers[0])
    replacement = identify(world, isolate, note="Synthetic note", reason="Add missing note")
    sign(world, replacement, who=reviewers[1])

    item = fresh(item)
    signing = reverse("quality:additional_testing_conclude", args=[item.pk])
    for name in reviewers:
        with pytest.raises(PermissionDenied, match="Another quality person"):
            conclude(world, item, who=name)
        client.force_login(people[name])
        fields = signed(people[name], outcome="agree", expected_revision=item.revision)
        for denied in (client.get(signing), client.post(signing, fields)):
            assert denied.status_code == 403
            assert "Another quality person" in text(denied)
            assert 'name="pin"' not in denied.content.decode()

    assert fresh(item).state == "open"
    assert not ElectronicSignature.objects.filter(meaning=extra.MEANING).exists()
    conclusion = conclude(world, item)
    assert {people[name].pk for name in reviewers} <= set(
        conclusion.result_evidence["participant_ids"]
    )


def test_a_reviewer_who_returned_an_earlier_submission_cannot_sign(world):
    item = start(world, selected_tests=["identity"])
    test = item.tests.get()
    record(world, test, "conforms")
    submitted, _ = submit(world, test)
    previous = world["people"]["approver"]
    previous.groups.add(Group.objects.get(name="reviewer"))
    returned = analytical.return_test(
        actor=previous,
        test=submitted,
        expected_revision=submitted.revision,
        reason="Synthetic clarification",
    )
    submit(world, returned)
    review(world, returned)
    with pytest.raises(PermissionDenied, match="Another quality person"):
        conclude(world, fresh(item))
    assert fresh(item).state == "open"


def test_a_released_supplier_result_is_compared_with_actual_new_testing(django_user_model):
    from tests.test_integrated_journey import dispose
    from tests.test_supplier_reliance import (
        accepted_lot,
        build_reliance_world,
        sample_and_test,
    )

    data = build_reliance_world(django_user_model)
    accepted_lot(data)
    sample_and_test(data)
    data["lot"] = dispose(data, data["people"]["approver"])
    item = start(data, selected_tests=["assay"])
    test = item.tests.get()
    assert test.test_code == "assay"
    assert not AnalyticalTest.objects.filter(lot=data["lot"], test_code="assay").exists()
    assert extra.release_results(data["lot"], item.selected_tests) == {
        "assay": ["Supplier certificate COA-SYN-0001 · 99.60 %"]
    }
    record(data, test, "99.60")
    submit(data, test)
    review(data, test)
    signed_item = conclude(data, fresh(item))
    assert signed_item.result_evidence["at_release"]["assay"][0].startswith("Supplier certificate")
