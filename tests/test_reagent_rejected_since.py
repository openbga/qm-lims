"""A lot checked again at review and approval, and a lot found defective after use: the signed
rejection of a used lot, the hold on the results recorded with it until an impact assessment of
the lot decides them, and what review, disposition and the pages say (synthetic data only)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from analytical import gates, lots
from analytical import services as analytical
from analytical.models import AnalyticalTest
from config.integrations import LaboratoryBench
from core.models import AuditEvent, ElectronicSignature
from impact import services as impact
from impact.models import Assessment, Item
from laboratory import services as laboratory
from laboratory.eligibility import first_use, reagent_fitness
from laboratory.models import ReagentLot
from laboratory.tests.helpers import run_interleaved
from tests.test_calculation_bench_journey import (
    REPLICATES,
    assign_water,
    build_world,
    qualify,
    receive_standard,
    record,
)
from tests.test_integrated_journey import PIN, dispose

pytestmark = pytest.mark.django_db(transaction=True)


def today():
    return timezone.localdate()


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


@pytest.fixture
def world(django_user_model):
    return build_world(django_user_model)


def submitted(data, standard=None):
    """The water test recorded with the standard lot (two replicates) and submitted."""
    test = assign_water(data)
    reagent_ids = [(standard or data["standard"]).pk]
    for replicate in REPLICATES:
        record(data, test, replicate, reagent_ids=reagent_ids)
    test, investigation = analytical.submit_test(
        actor=data["people"]["analyst"],
        test=test,
        expected_revision=test.revision,
        reason="Results complete",
    )
    assert investigation is None and test.conforms
    return test


def review(data, test, who="reviewer"):
    test = fresh(test)
    return analytical.review_test(
        actor=data["people"][who],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Independent original-data review",
    )


def reject(data, lot, who="approver", pin=PIN):
    lot = fresh(lot)
    return laboratory.reject_used_reagent(
        actor=data["people"][who],
        pin=pin,
        reagent=lot,
        expected_revision=lot.revision,
        reason="Synthetic: the titrant failed its standardization check.",
    )


def assess(data, lot, decision=Item.Decision.NOT_AFFECTED, conclude=True):
    """An impact assessment of the lot started and decided by ``author``, concluded by
    ``approver``: neither produced the work it assesses."""
    people = data["people"]
    assessment = impact.start(
        actor=people["author"],
        cause=Assessment.Cause.REAGENT,
        reagent_lot=lot,
        title=f"Lot {lot.identifier} rejected",
        description="Synthetic: standardization failed.",
        found_on=today(),
        period_from=first_use(lot),
        period_until=today(),
    )
    for item in fresh(assessment).items.all():
        item = fresh(item)
        impact.decide(
            actor=people["author"],
            item=item,
            expected_revision=item.revision,
            decision=decision,
            rationale="Synthetic: the replicates agree with the control within its margin.",
            follow_up="Corrected with another lot" if decision == Item.Decision.AFFECTED else "",
        )
    if conclude:
        assessment = impact.conclude(
            actor=people["approver"],
            pin=PIN,
            assessment=fresh(assessment),
            expected_revision=fresh(assessment).revision,
            reason="Synthetic conclusion",
            no_nonconformance_reason="Synthetic: handled in the laboratory's deviation."
            if decision == Item.Decision.AFFECTED
            else "",
        )
    return assessment


# --- Rejecting a lot that has been used ---------------------------------------------------------


def test_a_used_lot_is_rejected_only_by_quality_with_a_signature(world):
    data, people = world, world["people"]
    standard = data["standard"]
    unused = receive_standard(people, "SYN-KF-TITRANT-UNUSED")
    assert first_use(unused) is None
    submitted(data)
    assert first_use(standard) == today()
    revision = fresh(standard).revision
    # Without a signature it is refused, whoever asks.
    for who in ("analyst", "reviewer", "approver"):
        with pytest.raises(ValidationError, match="A quality person rejects it with a signature"):
            laboratory.reject_reagent(actor=people[who], reagent=standard, reason="Synthetic")
    # The signature is quality's: a reviewer or an analyst cannot sign it.
    for who in ("analyst", "reviewer"):
        with pytest.raises((PermissionDenied, ValidationError)):
            reject(data, standard, who=who)
    # A wrong PIN is refused, and the failed attempt is kept.
    with pytest.raises(ValidationError):
        reject(data, standard, pin="00000000")
    assert AuditEvent.objects.filter(action="signature.denied", actor=people["approver"]).exists()
    # A stale page is refused.
    with pytest.raises(ValidationError, match="Record changed"):
        laboratory.reject_used_reagent(
            actor=people["approver"],
            pin=PIN,
            reagent=standard,
            expected_revision=revision - 1,
            reason="Synthetic",
        )
    assert fresh(standard).state == ReagentLot.State.RELEASED
    rejected = reject(data, standard)
    assert rejected.state == ReagentLot.State.REJECTED and rejected.revision == revision + 1
    signature = ElectronicSignature.objects.get(
        object_type="laboratory.reagentlot", object_id=str(standard.pk), meaning="rejected"
    )
    assert signature.signer == people["approver"]
    assert AuditEvent.objects.filter(action="signed.rejected", object_id=str(standard.pk)).exists()
    with pytest.raises(ValidationError, match="already rejected"):
        reject(data, standard)
    # A lot never used is still rejected with a reason, by any scientific role.
    laboratory.reject_reagent(actor=people["analyst"], reagent=unused, reason="Synthetic damage")
    assert fresh(unused).state == ReagentLot.State.REJECTED


def test_a_lot_used_only_through_a_solution_prepared_from_it_counts_as_used(world):
    data, people = world, world["people"]
    source = data["standard"]
    laboratory.prepare_solution(
        actor=people["analyst"],
        identifier="SYN-KF-DILUTION-01",
        name="Synthetic diluted titrant",
        lot_number="PREP-1",
        storage_condition="15–25 °C",
        received_on=today(),
        expiry_date=today() + timedelta(days=30),
        period_days=31,
        components=[{"lot": source, "quantity": Decimal("5"), "unit": "mL"}],
        reason="Synthetic preparation",
    )
    assert first_use(source) == today()
    with pytest.raises(ValidationError, match="A quality person rejects it with a signature"):
        laboratory.reject_reagent(actor=people["analyst"], reagent=source, reason="Synthetic")


def test_a_rejection_waits_for_a_review_being_signed(world, monkeypatch):
    """The review locks the lots its result rests on: a rejection signed meanwhile waits and
    follows it, so the review relied on what was true when it was signed."""
    data = world
    test = submitted(data)
    outcome = run_interleaved(
        monkeypatch,
        analytical,
        "_locked_reviewer_evidence",
        lambda: review(data, test),
        lambda: reject(data, data["standard"]),
    )
    assert not isinstance(outcome["first"], Exception), outcome
    assert not isinstance(outcome["second"], Exception), outcome
    reviewed = ElectronicSignature.objects.get(
        object_type="analytical.analyticaltest", object_id=str(test.pk), meaning="reviewed"
    )
    rejection = ElectronicSignature.objects.get(
        object_type="laboratory.reagentlot", meaning="rejected"
    )
    assert rejection.signed_at > reviewed.signed_at


def test_an_unsigned_rejection_waits_for_a_use_being_recorded_and_is_then_refused(
    world, monkeypatch
):
    """A use locks the lot until it commits; a rejection without a signature asked meanwhile
    waits for it, then finds the lot used and is refused."""
    data, people = world, world["people"]
    test = assign_water(data)
    lot = receive_standard(people, "SYN-KF-TITRANT-RACE")
    outcome = run_interleaved(
        monkeypatch,
        laboratory,
        "record_event",
        lambda: record(data, test, REPLICATES[0], reagent_ids=[lot.pk]),
        lambda: laboratory.reject_reagent(
            actor=people["reviewer"], reagent=lot, reason="Synthetic: seal broken"
        ),
    )
    assert not isinstance(outcome["first"], Exception), outcome
    assert isinstance(outcome["second"], ValidationError), outcome
    assert "A quality person rejects it with a signature" in str(outcome["second"])
    assert fresh(lot).state == ReagentLot.State.RELEASED


# --- The hold at review --------------------------------------------------------------------------


def test_a_result_recorded_with_a_lot_rejected_since_waits_for_its_assessment(world):
    data, people = world, world["people"]
    test = submitted(data)
    reject(data, data["standard"])
    held = "rejected since. It is reviewed once a concluded impact assessment"
    assert held in analytical.review_refusal(people["reviewer"], fresh(test))
    with pytest.raises(ValidationError, match=held):
        review(data, test)
    assert fresh(test).state == AnalyticalTest.State.SUBMITTED
    # The refusal is kept, with the lot that held it, though the review rolled back.
    refused = AuditEvent.objects.get(action="test.review_refused")
    assert refused.actor == people["reviewer"] and held in refused.reason
    assert refused.after["lots"][0]["kind"] == "pending"
    assert refused.after["lots"][0]["rejected"] == data["standard"].identifier
    assert not ElectronicSignature.objects.filter(
        object_type="analytical.analyticaltest", object_id=str(test.pk), meaning="reviewed"
    )
    # An open assessment does not decide it yet.
    assessment = assess(data, data["standard"], conclude=False)
    item = assessment.items.get(test=test)
    assert item.origin == Item.Origin.FOUND
    with pytest.raises(ValidationError, match=held):
        review(data, test)
    # Concluded, not affected: the review goes ahead and the lot can be dispositioned.
    impact.conclude(
        actor=people["approver"],
        pin=PIN,
        assessment=fresh(assessment),
        expected_revision=fresh(assessment).revision,
        reason="Synthetic conclusion",
    )
    assert lots.findings([test])[test.pk][0]["kind"] == "cleared"
    assert review(data, test).state == AnalyticalTest.State.REVIEWED
    assert gates.lot_blockers(data["lot"]) == []
    assert dispose(data, people["approver"]).state == "released"


def test_a_conforming_result_found_affected_is_returned_and_corrected(world):
    data, people = world, world["people"]
    test = submitted(data)
    reject(data, data["standard"])
    assess(data, data["standard"], decision=Item.Decision.AFFECTED)
    with pytest.raises(ValidationError, match="found this result affected. Return the test"):
        review(data, test)
    # Returning it stays open to the reviewer; the analyst corrects with a lot fit for use.
    test = analytical.return_test(
        actor=people["reviewer"],
        test=fresh(test),
        expected_revision=fresh(test).revision,
        reason="Recorded with a lot found defective",
    )
    replacement = receive_standard(people, "SYN-KF-TITRANT-02")
    for observation, replicate in zip(test.current_observations(), REPLICATES, strict=True):
        analytical.correct_observation(
            actor=people["analyst"],
            observation=observation,
            raw_reference="RAW-SYN-CB rev 2",
            reason="Repeated with a lot fit for use",
            inputs=replicate,
            equipment_ids=[data["equipment"].pk],
            reagent_ids=[replacement.pk],
        )
    test = fresh(test)
    analytical.submit_test(
        actor=people["analyst"], test=test, expected_revision=test.revision, reason="Corrected"
    )
    assert lots.findings([test]) == {}
    assert review(data, test).state == AnalyticalTest.State.REVIEWED


def test_a_failing_result_found_affected_is_reviewed_for_its_investigation(world):
    data, people = world, world["people"]
    test = assign_water(data)
    high = {"titrant_volume": "5.00", "titer": "4.98", "sample_mass": "2500.0"}
    for _ in REPLICATES:
        record(data, test, high)
    test, investigation = analytical.submit_test(
        actor=people["analyst"], test=test, expected_revision=test.revision, reason="Complete"
    )
    assert investigation is not None and not test.conforms
    reject(data, data["standard"])
    with pytest.raises(ValidationError, match="rejected since"):
        review(data, test)
    assess(data, data["standard"], decision=Item.Decision.AFFECTED)
    # Its investigation decides it once it is reviewed: the finding is there to be seen.
    assert review(data, test).state == AnalyticalTest.State.REVIEWED
    assert lots.findings([test])[test.pk][0]["kind"] == "affected"


def test_a_solution_whose_source_lot_is_rejected_holds_its_results(world):
    data, people = world, world["people"]
    source = data["standard"]
    solution = laboratory.prepare_solution(
        actor=people["analyst"],
        identifier="SYN-KF-DILUTION-02",
        name="Synthetic diluted titrant",
        lot_number="PREP-2",
        storage_condition="15–25 °C",
        received_on=today(),
        expiry_date=today() + timedelta(days=30),
        period_days=31,
        components=[{"lot": source, "quantity": Decimal("5"), "unit": "mL"}],
        reason="Synthetic preparation",
    )
    laboratory.release_reagent(
        actor=people["reviewer"],
        pin=PIN,
        reagent=solution,
        expected_revision=solution.revision,
        reason="Independent release",
    )
    test = submitted(data, standard=solution)
    reject(data, source)
    with pytest.raises(ValidationError, match=r"SYN-KF-TITRANT-01 \(the source of"):
        review(data, test)
    # The assessment of the source finds the test through the solution, and decides it.
    assess(data, source)
    assert review(data, test).state == AnalyticalTest.State.REVIEWED


def test_the_current_qc_of_its_batch_counts_among_the_lots_a_result_rests_on(world):
    data, people = world, world["people"]
    analyst = people["analyst"]
    qualify(people, "synthetic-lc")
    batch = analytical.create_batch(
        actor=analyst, number="SYN-RS-B001", method_code="synthetic-lc", reason="Synthetic run"
    )
    qc = analytical.record_qc(
        actor=analyst,
        batch=batch,
        check_code="control",
        value=Decimal("100.2"),
        raw_reference="RAW-SYN-RS-QC rev 1",
        reason="Synthetic batch QC",
        equipment_ids=[data["equipment"].pk],
        reagent_ids=[data["standard"].pk],
    )
    test = assign_water(data)
    test.batch_id = batch.pk  # read as a test of the batch: its QC is the batch's
    assert lots.uses([test]) == {test.pk: [(data["standard"].pk, qc.recorded_at)]}
    other = receive_standard(people, "SYN-KF-TITRANT-QC")
    corrected = analytical.correct_qc(
        actor=analyst,
        qc_result=qc,
        value=Decimal("100.1"),
        raw_reference="RAW-SYN-RS-QC rev 2",
        reason="Transcription error",
        equipment_ids=[data["equipment"].pk],
        reagent_ids=[other.pk],
    )
    # Only the current QC counts: the corrected entry's lot no longer does.
    assert lots.uses([test]) == {test.pk: [(other.pk, corrected.recorded_at)]}
    reject(data, other)
    (finding,) = lots.findings([test])[test.pk]
    assert (finding["kind"], finding["rejected"]) == ("pending", other.identifier)


# --- The hold at approval ------------------------------------------------------------------------


def test_a_reviewed_result_whose_lot_is_rejected_since_blocks_the_disposition(world):
    data, people = world, world["people"]
    test = review(data, submitted(data))
    assert gates.lot_blockers(data["lot"]) == []
    reject(data, data["standard"])
    blockers = gates.lot_blockers(data["lot"])
    held = "rejected since: it counts once a concluded impact assessment"
    assert any(held in blocker for blocker in blockers), blockers
    with pytest.raises(ValidationError, match="rejected since"):
        dispose(data, people["approver"])
    assessment = assess(data, data["standard"], decision=Item.Decision.AFFECTED)
    blockers = gates.lot_blockers(data["lot"])
    assert any(f"{assessment.label} found it affected" in b for b in blockers), blockers
    assert gates.lot_evidence(fresh(data["lot"]))["complete"] is False
    # A later assessment concluded not affected is the one that stands.
    assess(data, data["standard"])
    assert gates.lot_blockers(data["lot"]) == []
    assert fresh(test).state == AnalyticalTest.State.REVIEWED


def test_stability_and_reassessment_results_wait_for_the_same_check(monkeypatch):
    """Pull acceptance and reassessment conclusion read ``outcomes.results``; a pull linked to
    a sample of its lot reads ``sample_evidence``: a conforming result held for its lots does
    not count in either."""
    from analytical import outcomes
    from stability import evidence

    class Test:
        pk, label, test_code, state, conforms = 7, "T-7", "assay", "reviewed", True
        investigation_id, kind, assay_result = None, "original", {}

    held = {7: [{"kind": "pending", "lot": "RG-1", "lot_id": 1, "day": "2026-12-01"}]}
    held[7][0] |= {"rejected": "RG-1", "rejected_id": 1, "assessment": None}
    monkeypatch.setattr(lots, "findings", lambda tests, lock=False: held)
    blockers, rows, overall = outcomes.results(["assay"], [Test()], [])
    assert overall == "" and any("rejected since" in b for b in blockers)
    assert rows[0]["outcome"] == "conforms"
    monkeypatch.setattr(lots, "findings", lambda tests, lock=False: {})
    assert outcomes.results(["assay"], [Test()], [])[2] == "conforms"
    assert evidence.reagent_blockers is lots.gate_blockers


# --- Checked again for the day it was used -------------------------------------------------------


def test_a_lot_is_judged_again_for_the_day_it_was_used(world):
    data, people = world, world["people"]
    standard = fresh(data["standard"])
    released_at = standard.released_at
    assert reagent_fitness(standard, released_at) == ([], [])
    reasons, rejected = reagent_fitness(standard, released_at - timedelta(minutes=1))
    assert reasons == ["It had not been released for use."] and rejected == []
    later = released_at + timedelta(days=181)
    assert reagent_fitness(standard, later)[0] == [
        f"Its last day of use was {standard.expiry_date.isoformat()}."
    ]
    laboratory.use_up_reagent(
        actor=people["analyst"],
        reagent=standard,
        expected_revision=standard.revision,
        reason="Synthetic: bottle empty",
    )
    used_up = fresh(standard)
    assert reagent_fitness(used_up, released_at)[0] == []
    assert "recorded as used up" in reagent_fitness(used_up, timezone.now())[0][0]
    # The bench says so for a piece of work, once for each lot and day used.
    early = released_at - timedelta(minutes=1)
    found = LaboratoryBench().recheck_lots({99: [(standard.pk, early), (standard.pk, early)]})
    (finding,) = found[99]
    assert finding["kind"] == "unfit" and finding["lot_id"] == standard.pk
    assert finding["day"] == timezone.localdate(early).isoformat()
    assert "It had not been released for use." in finding["reasons"]
    message = lots.review_refusal(object(), found[99])
    assert message.startswith(f"Lot {standard.identifier} was not fit for use on")


# --- Pages ---------------------------------------------------------------------------------------


def test_the_pages_offer_the_signed_rejection_and_the_assessment(world):
    data, people = world, world["people"]
    standard = data["standard"]
    test = submitted(data)
    analyst, quality = Client(), Client()
    analyst.force_login(people["analyst"])
    quality.force_login(people["approver"])
    url = reverse("laboratory:reagent_reject", args=[standard.pk])
    detail = reverse("laboratory:reagent_detail", args=[standard.pk])
    # The analyst no longer sees the action, and the page refuses them.
    assert url not in analyst.get(detail).content.decode()
    refused = analyst.get(url)
    assert refused.status_code == 403
    assert "A quality person rejects it with a signature" in refused.content.decode()
    page = quality.get(url).content.decode()
    assert url in quality.get(detail).content.decode()
    assert "Sign and reject" in page and "First used" in page
    response = quality.post(
        url,
        {
            "expected_revision": fresh(standard).revision,
            "reason": "Synthetic: standardization failed",
            "signature_username": people["approver"].get_username(),
            "pin": PIN,
        },
    )
    assert response.status_code == 302
    start = reverse("impact:new") + f"?reagent_lot={standard.pk}"
    assert response["Location"] == start
    assert fresh(standard).state == ReagentLot.State.REJECTED
    # The assessment is offered from the lot's first use with the rejection's reason.
    form = quality.get(start).content.decode()
    assert f'value="{today().isoformat()}"' in form
    assert f"Lot {standard.identifier} rejected" in form
    assert "Synthetic: standardization failed" in form
    assert detail in form  # cancel goes back to the lot
    lot_page = quality.get(detail).content.decode()
    assert "No assessment of this lot has been started." in lot_page
    assert "No impact assessment names this lot as its cause." in lot_page
    # The test says why it is held and where to assess it.
    reviewer = Client()
    reviewer.force_login(people["reviewer"])
    test_page = reviewer.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "Lots checked again" in test_page
    assert "No impact assessment of it names this test yet." in test_page
    assert "It is reviewed once a concluded impact assessment" in test_page
    assessment = assess(data, standard)
    lot_page = quality.get(detail).content.decode()
    assert assessment.label in lot_page
    test_page = reviewer.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "found this result not affected" in test_page
    assert reverse("analytical:test_review", args=[test.pk]) in test_page
