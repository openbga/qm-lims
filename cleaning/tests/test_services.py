"""Cleaning verification through the services on PostgreSQL: the plan and its independent
approval, samples tested under the frozen limits, a failure investigated, cleaning again, the
independent conclusion, stale and refused transitions, and the database guards (synthetic data
only)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone

from analytical import services as analytical
from analytical.models import AnalyticalTest, Investigation
from catalog import services as catalog
from cleaning import services
from cleaning.models import Location, Residue, Sample, Verification, Version
from core.models import AuditEvent, ElectronicSignature

from .conftest import (
    MET,
    NOT_MET,
    PIN,
    add_location,
    add_residue,
    approve,
    by_key,
    conclude,
    fresh,
    log_all,
    make_method,
    make_plan,
    result,
    review,
    start,
    visual,
)

pytestmark = pytest.mark.django_db(transaction=True)


def passing(people, verification):
    """Record, submit and review a conforming result for every test of the verification."""
    for (location, _), test in by_key(verification).items():
        result(people, test, "450" if location == "rinse" else "2.1")
        review(people, test)


def test_the_acceptance_journey_failure_investigated_then_cleaning_again_passes(people, plan):
    version = services.in_force(plan)
    assert version.version == 1 and version.content["schema"] == "oq.cleaning-plan/1"
    assert [loc["code"] for loc in version.content["locations"]] == ["bowl", "impeller", "rinse"]

    # The first cleaning: two swabs and a final rinse, each tested under the frozen limits.
    first = start(people, plan)
    log_all(people, first)
    tests = by_key(first)
    assert set(tests) == {("bowl", "api"), ("impeller", "api"), ("rinse", "toc")}
    bowl = tests[("bowl", "api")]
    assert bowl.lot_id is None and bowl.cleaning_sample.location.code == "bowl"
    assert bowl.requirement["upper_limit"] == "10" and bowl.requirement["unit"] == "µg/swab"
    assert bowl.requirement["source"].startswith("cleaning:CV-GRAN-01@v1#")
    assert bowl.requirement["method"]["code"] == "syn-cv-hplc"

    # A result above its limit opens an investigation; the others pass.
    _, investigation = result(people, bowl, "12.4")
    assert investigation is not None and investigation.lot_id is None
    assert "Out-of-specification api" in investigation.trigger
    for key in (("impeller", "api"), ("rinse", "toc")):
        result(people, tests[key], "450" if key[0] == "rinse" else "3.0")
        review(people, tests[key])
    review(people, bowl)
    visual(people, first)

    found = services.Review(fresh(first))
    assert found.not_met == [f"{first.identifier}-bowl: a result is above its limit."]
    assert any("INV-" in reason for reason in found.in_progress)
    with pytest.raises(ValidationError, match="Work is in progress"):
        conclude(people, first, NOT_MET)

    analytical.add_entry(
        actor=people["analyst"],
        investigation=investigation,
        kind="assessment",
        text="Laboratory assessment: no laboratory error found",
    )
    investigation.refresh_from_db()
    analytical.conclude(
        actor=people["approver"],
        pin=PIN,
        investigation=investigation,
        expected_revision=investigation.revision,
        outcome=Investigation.Outcome.CONFIRMED,
        assignable_cause="",
        no_nonconformance_reason="Synthetic: the cleaning is repeated under the plan",
        reason="Residue above the limit confirmed",
    )
    with pytest.raises(ValidationError, match="The plan is not met"):
        conclude(people, first, MET)
    conclude(people, first, NOT_MET)
    first = fresh(first)
    assert first.state == "concluded" and first.outcome == NOT_MET
    assert first.content["outcome"] == NOT_MET and first.content_hash
    frozen_bowl = next(loc for loc in first.content["locations"] if loc["location"] == "bowl")
    assert frozen_bowl["outcome"] == "fails"
    assert frozen_bowl["results"][0]["tests"][0]["reportable"] == "12.4"
    assert first.content["investigations"][0]["outcome"] == "confirmed"

    # The concluded verification takes no more work on its tests.
    assert "concluded" in analytical.subject_refusal(fresh(bowl))

    # Cleaning again: a new verification linked to the failed one, which passes.
    second = start(people, plan, follows=first)
    assert second.follows_id == first.pk
    log_all(people, second)
    passing(people, second)
    visual(people, second)
    assert services.Review(fresh(second)).meets
    conclude(people, second, MET)
    second = fresh(second)
    assert (second.outcome, second.content["follows"]) == (MET, first.identifier)
    signature = ElectronicSignature.objects.get(
        object_type="cleaning.verification", object_id=str(second.pk), meaning="concluded"
    )
    assert signature.signer_id == people["concluder"].pk

    # The failed verification stays as it was concluded.
    assert fresh(first).outcome == NOT_MET and fresh(first).content == first.content
    with pytest.raises(ValidationError, match="already followed"):
        start(people, plan, follows=first)


def test_the_plan_is_approved_only_by_another_quality_person(people, method):
    plan = services.create_plan(
        actor=people["author"],
        code="CV-SYN-02",
        equipment="SYN-BLENDER-02",
        title="Synthetic blender",
        basis="Synthetic basis",
        visual_inspection="No visible residue.",
        reason="Synthetic plan",
    )
    version = services.draft_of(plan)
    assert services.approval_denial(people["approver"], version).startswith("Not ready")
    location = add_location(people, version, "lid")
    add_residue(people, location, method, who="approver")
    # Whoever changed the draft cannot approve it, also with several roles.
    for who in ("author", "approver"):
        with pytest.raises(PermissionDenied):
            approve(people, version, who=who)
    with pytest.raises(PermissionDenied):
        approve(people, version, who="analyst")
    approved = approve(people, version, who="concluder")
    assert approved.state == Version.State.APPROVED
    assert AuditEvent.objects.filter(
        object_type="cleaning.version", object_id=str(version.pk), action="signed.approved"
    ).exists()
    # An approved version never changes: a new version is drafted from it.
    with pytest.raises(ValidationError, match="is approved"):
        add_location(people, version, "spout")
    draft = services.draft_version(actor=people["author"], plan=plan, reason="Synthetic change")
    assert draft.version == 2 and draft.locations.get().residues.get().code == "api"
    with pytest.raises(ValidationError, match="has a draft"):
        services.draft_version(actor=people["author"], plan=plan, reason="Twice")
    approve(people, draft, who="concluder")
    assert fresh(version).superseded_at is not None
    assert services.in_force(plan).pk == draft.pk


def test_the_conclusion_is_signed_by_a_quality_person_who_did_none_of_the_work(people, plan):
    verification = start(people, plan, who="quality_analyst")
    log_all(people, verification)
    passing(people, verification)
    visual(people, verification)
    for who in ("quality_analyst", "analyst", "reviewer"):
        assert services.conclusion_denial(people[who], fresh(verification)) or who != (
            "quality_analyst"
        )
        with pytest.raises(PermissionDenied):
            conclude(people, verification, MET, who=who)
    # A wrong PIN is refused and leaves the verification open.
    with pytest.raises(ValidationError):
        conclude(people, verification, MET, pin="00000000")
    assert fresh(verification).state == Verification.State.OPEN
    conclude(people, verification, MET)
    with pytest.raises(ValidationError, match="concluded"):
        conclude(people, verification, NOT_MET, who="author")


def test_a_reviewer_of_a_result_does_not_conclude(people, plan):
    verification = start(people, plan)
    log_all(people, verification)
    for (location, _), test in by_key(verification).items():
        result(people, test, "1.0" if location != "rinse" else "100")
        review(people, test, who="quality_reviewer" if location == "bowl" else "reviewer")
    visual(people, verification)
    assert services.conclusion_denial(people["quality_reviewer"], fresh(verification)) == (
        services.INDEPENDENT_CONCLUSION
    )


def test_a_less_than_value_is_kept_and_meets_the_limit(people, plan):
    verification = start(people, plan)
    log_all(people, verification)
    tests = by_key(verification)
    test, investigation = result(people, tests[("bowl", "api")], "0.5", qualifier="<")
    assert investigation is None and test.reportable_text == "<0.5" and test.conforms


def test_a_result_equal_to_the_limit_passes_and_just_above_fails(people, plan):
    verification = start(people, plan)
    log_all(people, verification)
    tests = by_key(verification)
    at_limit, none = result(people, tests[("bowl", "api")], "10.0")
    assert at_limit.conforms and none is None
    above, opened = result(people, tests[("impeller", "api")], "10.1")
    assert above.reportable_value == Decimal("10.1") and not above.conforms
    assert opened is not None and opened.test_id == above.pk


def test_a_failed_visual_inspection_names_its_investigation_and_cannot_meet(people, plan):
    verification = start(people, plan)
    with pytest.raises(ValidationError):
        visual(people, verification, "failed", note="Residue on the bowl wall")
    visual(
        people,
        verification,
        "failed",
        note="Residue on the bowl wall",
        reference="SYN-DEV-0042",
    )
    with pytest.raises(ValidationError, match="already recorded"):
        visual(people, verification)
    log_all(people, verification)
    passing(people, verification)
    found = services.Review(fresh(verification))
    assert found.not_met == ["The visual inspection failed."] and not found.meets
    with pytest.raises(ValidationError, match="not met"):
        conclude(people, verification, MET)
    conclude(people, verification, NOT_MET)
    assert fresh(verification).content["visual"]["reference"] == "SYN-DEV-0042"


def test_a_sample_beyond_the_clean_hold_time_cannot_meet(people, method):
    plan = make_plan(people, method, code="CV-HOLD", hold=2)
    verification = start(people, plan, cleaned_hours_ago=5)
    log_all(people, verification, taken_hours_ago=1)
    passing(people, verification)
    visual(people, verification)
    found = services.Review(fresh(verification))
    assert len(found.not_met) == 3
    assert "after the clean hold time of 2 hours" in found.not_met[0]


def test_logging_refuses_stale_revisions_wrong_roles_and_bad_times(people, plan):
    verification = start(people, plan)
    location = services.unsampled(verification)[0]
    common = {
        "location": location,
        "taken_at": timezone.now() - timedelta(hours=1),
        "taken_by": people["analyst"],
    }
    with pytest.raises(ValidationError, match="Record changed"):
        services.log_sample(
            actor=people["analyst"], verification=verification, expected_revision=99, **common
        )
    with pytest.raises(PermissionDenied):
        services.log_sample(
            actor=people["reviewer"],
            verification=verification,
            expected_revision=verification.revision,
            **common,
        )
    with pytest.raises(PermissionDenied):
        start(people, plan, who="reviewer")
    with pytest.raises(ValidationError):
        services.log_sample(
            actor=people["analyst"],
            verification=verification,
            expected_revision=verification.revision,
            **{**common, "taken_at": verification.cleaned_at - timedelta(minutes=1)},
        )
    sample = services.log_sample(
        actor=people["analyst"],
        verification=verification,
        expected_revision=verification.revision,
        **common,
    )
    assert sample.reference == f"{verification.identifier}-{location.code}"
    verification = fresh(verification)
    with pytest.raises(ValidationError, match="already sampled"):
        services.log_sample(
            actor=people["analyst"],
            verification=verification,
            expected_revision=verification.revision,
            **common,
        )
    # A result changes the verification's revision: a conclusion page opened before is stale.
    before = fresh(verification).revision
    result(people, AnalyticalTest.objects.get(cleaning_sample=sample), "1.0")
    assert fresh(verification).revision > before


def test_a_revised_method_stops_new_verifications_but_not_open_ones(people, plan, method):
    open_one = start(people, plan)
    revision = catalog.new_method_revision(
        actor=people["author"],
        method=method.method,
        technique="HPLC-UV",
        document_ref="SOP-SYN-syn-cv-hplc rev 2",
        suitability_kind="validation",
        suitability_ref="VAL-SYN-syn-cv-hplc rev 2",
        requires_batch=False,
        effective_from=timezone.now(),
        effective_until=timezone.now() + timedelta(days=365),
        reason="Synthetic method revision",
    )
    revision.refresh_from_db()
    catalog.approve_revision(
        actor=people["approver"],
        pin=PIN,
        revision=revision,
        expected_revision=revision.revision,
        reason="Independent synthetic review",
    )
    assert not fresh(method).is_effective(timezone.now())
    with pytest.raises(ValidationError, match="not in force"):
        start(people, plan)
    # The verification started while the version was in force still takes its samples.
    samples = log_all(people, open_one)
    assert len(samples) == 3


def test_a_residue_the_testing_module_would_hold_is_refused(people, method):
    plan = services.create_plan(
        actor=people["author"],
        code="CV-SYN-COUNT",
        equipment="SYN-TANK-03",
        title="Synthetic tank",
        basis="Synthetic basis",
        visual_inspection="No visible residue.",
        reason="Synthetic plan",
    )
    location = add_location(people, services.draft_of(plan), "outlet")
    with pytest.raises(ValidationError, match="testing module would hold"):
        add_residue(
            people,
            location,
            method,
            code="tamc",
            kind="microbial",
            unit="CFU/swab",
            limit="2.5",
        )
    add_residue(
        people,
        location,
        method,
        code="tamc",
        kind="microbial",
        unit="CFU/swab",
        limit="25",
        reporting_decimals=None,
    )


def test_cleaning_again_follows_only_a_verification_that_did_not_meet(people, plan):
    verification = start(people, plan)
    with pytest.raises(ValidationError, match="not concluded as not meeting"):
        start(people, plan, follows=verification)


def test_the_database_keeps_plans_samples_and_conclusions(people, plan):
    version = services.in_force(plan)
    with pytest.raises(DatabaseError), transaction.atomic():
        Version.objects.filter(pk=version.pk).update(basis="Changed")
    with pytest.raises(DatabaseError), transaction.atomic():
        Residue.objects.filter(location__version=version).delete()
    with pytest.raises(DatabaseError), transaction.atomic():
        Location.objects.create(version=version, code="new", name="New", technique="swab")
    verification = start(people, plan)
    [sample, *_] = log_all(people, verification)
    with pytest.raises(DatabaseError), transaction.atomic():
        Sample.objects.filter(pk=sample.pk).delete()
    # No quantity used is recorded on a cleaning sample's test, even past the services.
    from analytical.models import SampleUse

    open_test = AnalyticalTest.objects.filter(cleaning_sample=sample).first()
    with pytest.raises(DatabaseError, match="no quantity used"), transaction.atomic():
        SampleUse.objects.create(
            test=open_test,
            quantity=Decimal("1"),
            quantity_unit="mL",
            used_at=timezone.now(),
            recorded_by=people["analyst"],
        )
    with pytest.raises(DatabaseError), transaction.atomic():
        Verification.objects.filter(pk=verification.pk).update(product="Changed", revision=99)
    passing(people, verification)
    visual(people, verification)
    conclude(people, verification, MET)
    with pytest.raises(DatabaseError), transaction.atomic():
        Verification.objects.filter(pk=verification.pk).update(conclusion="x", revision=99)
    with pytest.raises((DatabaseError, IntegrityError)), transaction.atomic():
        Verification.objects.filter(pk=verification.pk).delete()
    # A linked test stays with the cleaning sample of the test it follows.
    test = AnalyticalTest.objects.filter(cleaning_sample=sample).first()
    with pytest.raises(DatabaseError), transaction.atomic():
        AnalyticalTest.objects.create(
            lot_id=None,
            pull_id=None,
            reassessment_id=None,
            cleaning_sample=None,
            test_code=test.test_code,
            requirement=test.requirement,
            requirement_hash=test.requirement_hash,
            kind="rerun",
            parent=test,
            created_by=people["analyst"],
        )


def test_the_tests_are_not_linked_to_quality_events_or_isolates(people, plan):
    from analytical import isolates
    from quality import events

    verification = start(people, plan)
    log_all(people, verification)
    test = by_key(verification)[("bowl", "api")]
    result(people, test, "1.0")
    test = fresh(test)
    assert not isolates.takes_isolates(test) and isolates.isolate_refusal(test)
    with pytest.raises(ValidationError, match="no quality event"):
        events.record_link(
            actor=people["author"],
            subject=test,
            expected_revision=test.revision,
            reason="Synthetic",
            kind="deviation",
            system="Synthetic QMS",
            number="SYN-DEV-1",
        )


def test_another_plan_failure_starts_no_new_method_version(people, plan):
    """A second method version in force does not change the frozen requirement of a test."""
    verification = start(people, plan)
    [sample, *_] = log_all(people, verification)
    frozen = AnalyticalTest.objects.filter(cleaning_sample=sample).get().requirement
    make_method(people, code="syn-cv-other")
    assert AnalyticalTest.objects.filter(cleaning_sample=sample).get().requirement == frozen
