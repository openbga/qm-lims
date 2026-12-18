"""One coverage rule for the locked disposition, its evidence and read-only queues."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from analytical import gates
from analytical import services as testing
from analytical.models import AnalyticalTest
from catalog.tests.factories import PIN
from quality import services as quality
from quality.dashboard import lots_with_results_reviewed
from quality.models import Lot
from sampling import receipts, services
from sampling.tests.container_cases import (
    assess,
    assign,
    collect,
    complete,
    configure,
    item,
    qualify,
    receive,
    release,
    review,
    version,
)
from sampling.tests.test_sample_receipt import deviating, place
from tests.test_test_not_completed import assess as investigate

pytestmark = pytest.mark.django_db(transaction=True)


def authorize(data, investigation, kind, sample):
    investigation.refresh_from_db()
    testing.authorize_retest(
        actor=data["people"]["approver"],
        pin=PIN,
        investigation=investigation,
        expected_revision=investigation.revision,
        kind=kind,
        sample=sample,
        reason="Investigate this container",
    )
    return investigation.tests.get()


def ready(lot):
    return lots_with_results_reviewed(Lot.objects.filter(pk=lot.pk)).exists()


def test_every_container_reviewed_with_its_own_result(people):
    data = configure(people)
    qualify(data)
    lot = receive(data)
    collect(data, lot, "C1", "C2", "C3", total=3)
    (first, second, third), holds = assign(data, lot)
    assert not holds
    complete(data, first)
    complete(data, second)
    complete(data, third, review=False)
    assert not ready(lot)
    message = " ".join(quality.disposition_blockers(lot))
    assert "Container C3" in message and "review" in message
    with pytest.raises(ValidationError, match="Container C3"):
        release(data, lot)
    review(data, third)
    assert ready(lot) and not quality.disposition_blockers(lot)
    released = release(data, lot)
    evidence = gates.lot_evidence(released)
    assert evidence["complete"]
    assert {row["container"] for row in evidence["results"]} == {"C1", "C2", "C3"}
    (summary,) = evidence["container_checks"]
    assert (summary["count"], summary["required"], summary["total"]) == (3, 3, 3)
    assert summary["test_code"] == "identity"
    assert released.disposition_evidence["analytical"]["container_checks"] == [summary]


def test_later_sampling_needs_tests_even_when_a_validated_reduction_is_met(people):
    data = configure(people, basis="fixed", parameter=Decimal("1"), procedure="SYN-VAL-3")
    qualify(data)
    lot = receive(data)
    collect(data, lot, "C1")
    (first,), _ = assign(data, lot)
    complete(data, first)
    assert ready(lot)
    collect(data, lot, "C2")
    assert not ready(lot)
    assert any("Container C2" in why for why in gates.lot_blockers(lot))
    (second,), _ = assign(data, lot)
    complete(data, second)
    assert ready(lot) and not gates.lot_blockers(lot)
    (check,) = gates.lot_evidence(lot)["container_checks"]
    assert check["count"] == 2 and check["required"] == 1 and check["total"] == 6
    assert check["validated_procedure"] == "SYN-VAL-3"


def test_an_accepted_shortfall_and_a_rejected_sample_never_count(people):
    data = configure(people)
    qualify(data)
    lot = receive(data)
    first = collect(data, lot, "C1", total=2, deviation="Need a second visit")
    assess(data, first)
    lot.refresh_from_db()
    (test,), _ = assign(data, lot)
    complete(data, test)
    assert not ready(lot) and any("1 more" in why for why in gates.lot_blockers(lot))
    second = collect(data, lot, "C2", total=2)
    receipt = deviating(people, second.sample, place(people))
    receipts.assess_receipt(
        actor=people["approver"],
        pin=PIN,
        receipt=receipt,
        expected_revision=receipt.revision,
        accept=False,
        reason="Rejected at receipt",
    )
    assert not ready(lot)
    assert any("Container C2" in why and "rejected" in why for why in gates.lot_blockers(lot))
    with pytest.raises(ValidationError, match="rejected"):
        release(data, lot)


def test_failure_names_the_container_and_resampling_cannot_change_it(people):
    data = configure(people)
    qualify(data)
    lot = receive(data)
    collect(data, lot, "C1", "C2", total=2)
    (first, second), _ = assign(data, lot)
    investigation = complete(data, first, fail=True)
    assert "Container C1" in investigation.trigger
    complete(data, second)
    investigate(data, investigation)
    replacements = []
    for number, test in enumerate((first, second), 1):
        record = services.record_sampling(
            actor=people["analyst"],
            lot=lot,
            reference=f"SYN-REPLACEMENT-{number}",
            purpose="resample",
            resample_of=test.sample,
            containers_total=2,
            containers_sampled=1,
            container_ids=f"C{number}",
            quantity=Decimal("2.5"),
            quantity_unit="g",
            location="Synthetic store",
            sampled_at=timezone.now(),
            deviation="Investigation resample of one identified container",
            reason="Repeat collection",
        )
        assess(data, record)
        replacements.append(record.sample)
    with pytest.raises(ValidationError, match="same container"):
        authorize(data, investigation, kind="resample", sample=replacements[1])
    child = authorize(data, investigation, kind="resample", sample=replacements[0])
    complete(data, child)
    assert not ready(lot)
    investigation.refresh_from_db()
    testing.conclude(
        actor=people["author"],
        pin=PIN,
        investigation=investigation,
        expected_revision=investigation.revision,
        outcome="invalidated",
        assignable_cause="Synthetic observation error",
        reason="Independent conclusion",
    )
    assert ready(lot) and not gates.lot_blockers(lot)
    evidence = gates.lot_evidence(lot)
    assert evidence["container_checks"][0]["count"] == 2
    replacement = next(t for t in evidence["results"] if t["test"] == child.pk)
    assert replacement["container"] == "C1" and replacement["for_sample"] == first.sample.reference


def test_a_repeat_and_a_second_scope_still_need_each_marked_test(people):
    data = configure(people)
    qualify(data)
    version(data, scope="overlay", code="drawing", name="Drawing")
    lot = receive(data, scopes=["general", "overlay"])
    collect(data, lot, "C1", "C2", total=2)
    tests, _ = assign(data, lot)
    first, *others = tests
    testing.record_not_completed(
        actor=people["approver"],
        pin=PIN,
        test=first,
        expected_revision=first.revision,
        cause="sample",
        repeat="same",
        reason="Repeat the same sample",
    )
    for test in others:
        complete(data, test)
    assert not ready(lot)
    complete(data, AnalyticalTest.objects.get(parent=first))
    assert ready(lot) and not gates.lot_blockers(lot)
    assert {
        line["test_code"]: line["count"] for line in gates.lot_evidence(lot)["container_checks"]
    } == {"identity": 2, "drawing": 2}


def test_decision_queue_and_gate_agree_for_mixed_lots_in_a_fixed_query_count(people):
    data = configure(people, mixed=True)
    qualify(data)
    expected = set()
    checked = []
    for number in range(8):
        lot = receive(data, number=f"SYN-COUNT-{number}")
        record = collect(
            data,
            lot,
            "C1",
            total=2 if number % 2 else 1,
            deviation="Additional container required" if number % 2 else "",
            extra=[item(lot, "LOT")],
        )
        if record.deviation:
            assess(data, record)
            lot.refresh_from_db()
        (identity,), _ = assign(data, lot)
        complete(data, identity)
        (finish,), _ = testing.assign_tests(
            actor=people["analyst"],
            sample=record.sources.get(kind="lot").sample,
            reason="Finish once per lot",
        )
        complete(data, finish)
        if not quality.disposition_blockers(lot):
            expected.add(lot.pk)
        if number in (0, 7):
            with CaptureQueriesContext(connection) as captured:
                assert set(lots_with_results_reviewed().values_list("pk", flat=True)) == expected
            checked.append(len(captured))
    assert len(expected) == 4
    assert checked[0] == checked[1] and checked[1] <= 12


def test_a_rejected_individual_cannot_be_replaced_by_sampling_another_container(people, client):
    from django.urls import reverse

    data = configure(people)
    lot = receive(data)
    sample = collect(data, lot, "C1", total=1).sample
    receipt = deviating(people, sample, place(people))
    client.force_login(people["approver"])
    assessment = client.get(reverse("sampling:receipt_assess", args=[sample.pk])).content.decode()
    assert "Container C1" in assessment and "prevents QC release" in assessment
    receipts.assess_receipt(
        actor=people["approver"],
        pin=PIN,
        receipt=receipt,
        expected_revision=receipt.revision,
        accept=False,
        reason="Synthetic sample discrepancy",
    )
    assert "Container C1" in " ".join(services.lot_blockers(lot))
    assert "Sample the lot again" not in " ".join(quality.disposition_blockers(lot))
    client.force_login(people["analyst"])
    for page, pk in [("sampling:sample_detail", sample.pk), ("analytical:lot_testing", lot.pk)]:
        shown = client.get(reverse(page, args=[pk])).content.decode()
        assert "prevents QC release" in shown and "Sample the lot again" not in shown
    reason = receipts.testing_refusal(sample, tested=False)
    assert "prevents QC release" in reason


@pytest.mark.parametrize("assessment", ["pending", "rejected"])
def test_rejected_separate_sample_does_not_hold_replacement_lot_evidence(people, assessment):
    from sampling.tests.test_sample_receipt import assess as assess_receipt

    data = configure(people, mixed=True)
    qualify(data)
    lot = receive(data)
    old = services.record_sampling(
        actor=people["analyst"],
        lot=lot,
        reference=f"{lot.number}-EXTRA",
        sampled_at=timezone.now(),
        purpose="lot",
        containers_total=1,
        containers_sampled=1,
        container_ids="C1",
        quantity=Decimal("1.5"),
        quantity_unit="g",
        location="Synthetic shelf",
        reason="Record extra sample",
        deviation="Synthetic entry needs assessment",
    )
    if assessment == "rejected":
        assess(data, old, accept=False)
    arrival = deviating(people, old.sample, place(people))
    assess_receipt(people, arrival, accept=False)
    fresh = collect(data, lot, "C1", total=1, extra=[item(lot, "NEW")])
    (identity,), holds = assign(data, lot)
    assert not holds
    complete(data, identity)
    assert not ready(lot) and quality.disposition_blockers(lot)
    (ordinary,), holds = testing.assign_tests(
        actor=people["analyst"],
        sample=fresh.sources.get(kind="lot").sample,
        reason="Review the replacement lot sample",
    )
    assert not holds
    complete(data, ordinary)
    lot.refresh_from_db()
    assert not services.lot_blockers(lot)
    assert not quality.disposition_blockers(lot)
    assert ready(lot)
    release(data, lot)
