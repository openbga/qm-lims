"""The lots awaiting a quality decision (quality.services.lots_to_decide, the QC flow's "All
results reviewed" and the lot list's "All results reviewed, awaiting my decision"): readiness is
the release gate's reading of the lot's tests and supplier results
(analytical.gates.nothing_left_to_answer), so a lot answered by accepted supplier results, wholly
or in part, waits too, and stops waiting once an acceptance no longer stands, whatever the
supplier results source; membership is "may decide", the authors of the lot's records left out
(quality.services.disposition_authored_by, the SQL form of disposition_authors), and a release
reserved for a qualification the person lacks leaves them the rejection; the cost stays the
same as ready lots and reserved activities grow (synthetic data only)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from analytical import gates
from analytical import services as analytical
from core.services import approve_rule, save_rule
from planning.tests.test_analyst_dashboard import assert_counts_equal_their_lists
from quality import authority, rejection, reliance
from quality import dates as lot_dates
from quality import services as quality
from quality.dashboard import LOT_QUEUES, lot_queue
from quality.models import Lot, SupplierResultAcceptance
from sampling import receipts
from sampling import services as sampling
from stability import services as stability
from tests.receipts import on_site_receipt
from tests.test_dashboard import linked_queues
from tests.test_decision_authorization import RESERVED, base_policy
from tests.test_decision_authorization import ready as ready_world
from tests.test_integrated_journey import PIN, dispose
from tests.test_result_types_journey import build_world, record, review, submit
from tests.test_supplier_certificates import certify, correct, withdraw
from tests.test_supplier_reliance import (
    RELIED,
    accept,
    build_reliance_world,
    fully_stated,
    propose,
    qualify,
    receive,
    reliance_rules,
    sampled_tests,
)

pytestmark = pytest.mark.django_db(transaction=True)

QUALITY = reverse("quality:quality_dashboard")
MINE = reverse("quality:lot_list") + "?queue=results-reviewed-mine"
FLOW = reverse("quality:flow")
READY = reverse("quality:lot_list") + "?queue=results-reviewed"
LOT_READY = LOT_QUEUES["results-reviewed"]
READINGS = {
    "identity": "conforms",
    "salmonella": "absent",
    "tamc": "<10",
    "impurity": "4.20",
    "assay": "99.60",
}


@pytest.fixture
def world(django_user_model):
    return build_reliance_world(django_user_model)


def decided(user, queryset=None):
    return set(quality.lots_to_decide(user, queryset).values_list("pk", flat=True))


def ready_lots():
    return set(lot_queue("results-reviewed").values_list("pk", flat=True))


def counted(client, user):
    """The dashboard's count of lots awaiting ``user``'s decision and the list's rows."""
    client.force_login(user)
    page = client.get(QUALITY)
    found = [
        (label, url, n)
        for label, url, n in assert_counts_equal_their_lists(client, page)
        if label == "Lots awaiting my decision"
    ]
    assert len(found) == 1, "the queue is shown"
    rows = [lot.pk for lot in client.get(MINE).context["page_obj"]]
    return found[0][2], rows


def everywhere(client, user):
    """Where ``user`` sees lots ready for a decision: (the Quality dashboard's count, the rows
    of the list it opens, QC flow's "All results reviewed" count, the rows of the list it
    opens)."""
    tile, mine = counted(client, user)
    found = [(url, n) for label, url, n in linked_queues(client.get(FLOW)) if label == LOT_READY]
    assert len(found) == 1 and found[0][0] == READY, found
    rows = [lot.pk for lot in client.get(READY).context["page_obj"]]
    return tile, mine, found[0][1], rows


def assert_authors_agree():
    """For every person and every lot, the SQL forms name the same authors as the sets the
    signing services read."""
    lots = list(Lot.objects.all())
    for user in get_user_model().objects.all():
        for sql, python in (
            (quality.disposition_authored_by, quality.disposition_authors),
            (sampling.lot_authored_by, sampling.lot_author_ids),
            (gates.lot_authored_by, gates.lot_author_ids),
        ):
            found = set(Lot.objects.filter(sql(user.pk)).values_list("pk", flat=True))
            expected = {lot.pk for lot in lots if user.pk in python(lot)}
            assert found == expected, (sql.__qualname__, user.get_username())


def assert_ready_lots_pass_the_gate_or_wait_for_everyone():
    """A lot the release gate passes is never left out of the queue."""
    for lot in Lot.objects.filter(state="quarantine", samples__isnull=False).distinct():
        if not gates.lot_blockers(lot) and sampling.current_assignment(lot) is not None:
            assert lot.pk in ready_lots(), lot.number


# --- Supplier results ---------------------------------------------------------------------------


def test_a_lot_answered_entirely_by_supplier_results_waits_for_a_decision(world, client):
    people = world["people"]
    rules = reliance_rules(world, code="synthetic-reliance-all", own=())
    lot = receive(world, rules, "SYN-REL-ALL")
    world["lot"] = lot
    qualify(world, codes=["identity", *RELIED])
    certificate = certify(world, fully_stated(), lot=lot)
    proposals = [propose(world, certificate, code) for code in ("identity", *RELIED)]
    approver = people["approver"]
    # Proposals wait for a reviewer's acceptance, not for quality's decision.
    assert lot.pk not in ready_lots() and decided(approver) == set()
    for proposal in proposals:
        accept(world, proposal)
    # Not sampled: the release refuses a lot without a sampled record.
    assert lot.pk not in ready_lots()
    assert sampled_tests(world, lot) == {}
    assert gates.lot_blockers(lot) == []
    assert lot.pk in ready_lots()
    assert decided(approver) == {lot.pk}
    # The proposer and sampler holds the quality role too, and never decides it.
    assert lot.pk not in decided(people["analyst"])
    assert counted(client, approver) == (1, [lot.pk])
    assert_ready_lots_pass_the_gate_or_wait_for_everyone()
    assert_authors_agree()
    released = dispose(world, approver)
    assert released.state == "released"
    assert decided(approver) == set()


def covered_lot(world):
    """The world's lot sampled, received in the laboratory and its tests assigned, then the
    supplier's assay result accepted: (lot, certificate, {test_code: test})."""
    people, lot = world["people"], world["lot"]
    qualify(world)
    certificate = certify(world, fully_stated(), lot=lot)
    sample = sampling.record_sampling(
        actor=people["analyst"],
        lot=lot,
        reference="SYN-REL-QUEUE-S1",
        sampled_at=timezone.now() - timedelta(minutes=10),
        containers_total=1,
        containers_sampled=1,
        container_ids="SYN-C001",
        quantity=10,
        quantity_unit="g",
        location="Synthetic sampling booth",
        reason="Synthetic controlled sampling",
    ).sample
    # The sample's receipt in the laboratory, by another analyst who also holds quality.
    store = stability.record_location(
        actor=people["analyst"],
        code="SYN-QUEUE-STORE",
        name="Synthetic store",
        condition="2–8 °C",
        reason="Synthetic register",
    )
    receipts.record_receipt(
        actor=people["certifier"],
        sample=sample,
        received_at=timezone.now(),
        quantity=Decimal("10"),
        identity_ok=True,
        container_ok=True,
        quantity_ok=True,
        condition="kept",
        location=store,
    )
    tests, holds = analytical.assign_tests(
        actor=people["analyst"], sample=sample, reason="Assign frozen required tests"
    )
    assert holds == []
    tests = {test.test_code: test for test in tests}
    accept(world, propose(world, certificate, "assay"))
    return lot, certificate, tests


def test_mixed_evidence_with_an_untouched_test_covered_by_a_supplier_result(world, client):
    """Tests assigned before the supplier's assay result was accepted: the untouched assay test
    stays open and is not work left undone; the other requirements are tested here."""
    people = world["people"]
    lot, _, tests = covered_lot(world)
    # Dates recorded by a quality person: an author of the lot from then on.
    lot_dates.record_dates(
        actor=people["quality"],
        lot=lot,
        expected=None,
        reason="Synthetic dates from the supplier's certificate",
        expiry_on=timezone.localdate() + timedelta(days=700),
        retest_on=None,
        basis="Synthetic supplier certificate",
    )
    # A supplier certificate recorded on the other lot and withdrawn by another person.
    other = certify(world, fully_stated(), lot=world["plain_lot"], actor="analyst2")
    withdraw(world, other, actor="certifier")
    approver = people["approver"]
    done = [code for code in tests if code != "assay"]
    for code in done[:-1]:
        record(world, tests[code], READINGS[code])
        submit(world, tests[code])
        review(world, tests[code])
    last = tests[done[-1]]
    record(world, last, READINGS[last.test_code])
    assert lot.pk not in ready_lots()  # a test in progress
    submit(world, last)
    assert lot.pk not in ready_lots()  # a test awaiting review
    review(world, last)
    assert gates.lot_blockers(lot) == []
    assert lot.pk in ready_lots()
    assert decided(approver) == {lot.pk}
    for author in ("analyst", "certifier", "quality"):  # each holds quality
        assert decided(people[author]) == set(), author
    assert_ready_lots_pass_the_gate_or_wait_for_everyone()
    assert_authors_agree()
    assert counted(client, approver) == (1, [lot.pk])
    assert dispose(world, approver).state == "released"


def review_all_but_the_assay(world, tests):
    for code, test in tests.items():
        if code != "assay":
            record(world, test, READINGS[code])
            submit(world, test)
            review(world, test)


def test_a_corrected_certificate_takes_the_covered_lot_out_of_every_ready_queue(world, client):
    """The acceptance stays accepted after its certificate record is corrected but no longer
    stands: the gate counts the untouched assay test as incomplete again, and so do the
    queues."""
    approver = world["people"]["approver"]
    lot, certificate, tests = covered_lot(world)
    review_all_but_the_assay(world, tests)
    assert gates.lot_blockers(lot) == []
    assert everywhere(client, approver) == (1, [lot.pk], 1, [lot.pk])
    correct(world, certificate, fully_stated(), notes="Notes added")
    acceptance = SupplierResultAcceptance.objects.get(lot=lot, test_code="assay")
    assert acceptance.state == "accepted" and reliance.standing_problems(acceptance)
    assert any("assay is incomplete" in blocker for blocker in gates.lot_blockers(lot))
    assert lot.pk not in ready_lots() and decided(approver) == set()
    assert everywhere(client, approver) == (0, [], 0, [])
    with pytest.raises(ValidationError):
        dispose(world, approver)


def test_a_lot_answered_only_by_an_acceptance_that_no_longer_stands_is_not_ready(world, client):
    approver = world["people"]["approver"]
    rules = reliance_rules(world, code="synthetic-reliance-all", own=())
    lot = receive(world, rules, "SYN-REL-STALE")
    world["lot"] = lot
    qualify(world, codes=["identity", *RELIED])
    certificate = certify(world, fully_stated(), lot=lot)
    for code in ("identity", *RELIED):
        accept(world, propose(world, certificate, code))
    assert sampled_tests(world, lot) == {}
    assert gates.lot_blockers(lot) == []
    assert everywhere(client, approver) == (1, [lot.pk], 1, [lot.pk])
    correct(world, certificate, fully_stated(), notes="Notes added")
    assert gates.lot_blockers(lot)
    assert lot.pk not in ready_lots()
    assert everywhere(client, approver) == (0, [], 0, [])


def supplier_lot(world, rules, name, *, sign=True):
    lot = receive(world, rules, f"SYN-REL-{name}")
    certificate = certify(world, fully_stated(), lot=lot)
    proposals = [propose(world, certificate, code) for code in ("identity", *RELIED)]
    if sign:
        for proposal in proposals:
            accept(world, proposal)
    sampling.record_sampling(
        actor=world["people"]["analyst"],
        lot=lot,
        reference=f"SYN-REL-{name}-S1",
        sampled_at=timezone.now(),
        containers_total=1,
        containers_sampled=1,
        container_ids="SYN-C001",
        quantity=Decimal("10"),
        quantity_unit="g",
        location="Synthetic sampling booth",
        reason="Synthetic controlled sampling",
    )
    return lot, certificate, proposals


def test_batch_supplier_answers_match_the_single_lot_gate(world):
    mixed, _, tests = covered_lot(world)
    review_all_but_the_assay(world, tests)
    rules = reliance_rules(world, code="synthetic-reliance-all", own=())
    qualify(world, codes=["identity", *RELIED])
    standing, _, _ = supplier_lot(world, rules, "STANDING")
    corrected, certificate, _ = supplier_lot(world, rules, "CORRECTED")
    correct(world, certificate, fully_stated(), notes="Notes added")
    unsigned, _, proposals = supplier_lot(world, rules, "UNSIGNED", sign=False)
    # Simulate acceptance records missing their corresponding signatures.
    SupplierResultAcceptance.objects.filter(pk__in=[row.pk for row in proposals]).update(
        state="accepted", accepted_at=timezone.now()
    )
    changed, _, _ = supplier_lot(world, rules, "CHANGED")
    sampling.assign_requirements(
        actor=world["people"]["analyst"],
        lot=changed,
        material=world["material"],
        stage="incoming",
        reason="Freeze a new assignment for the same specification",
    )
    proposed, _, _ = supplier_lot(world, rules, "PROPOSED", sign=False)
    laboratory = another_ready_lot(world, 1)
    lots = [standing, corrected, unsigned, changed, proposed, mixed, laboratory]
    supplier_codes = {lot.pk: set() for lot in lots} | {
        standing.pk: {"identity", *RELIED},
        mixed.pk: {"assay"},
    }
    single = {lot.pk: set(gates._status(lot)[4]) for lot in lots}
    assert single == supplier_codes
    assert gates._supplier_answers_by_lot(lots) == {
        lot.pk: (single[lot.pk] if lot in (standing, mixed, laboratory) else None) for lot in lots
    }
    assert decided(world["people"]["approver"]) == {standing.pk, mixed.pk, laboratory.pk}


class LegacySupplierResults:
    """A deployment's supplier results source with only the documented methods."""

    def lot(self, lot):
        return reliance.lot_reliance(lot)

    def standing(self, lot):
        return reliance.standing_codes(lot)

    def standing_by_lot(self, lot_ids):
        return reliance.standing_by_lot(lot_ids)


class UnsignedSupplierResults(LegacySupplierResults):
    """A source that reports its acceptances without their signature."""

    def lot(self, lot):
        relied = super().lot(lot)
        for entry in relied["accepted"].values():
            entry["signature"] = None
        return relied


class OtherRequirementSupplierResults(LegacySupplierResults):
    """A source that reports its acceptances for another requirement than the lot's."""

    def lot(self, lot):
        relied = super().lot(lot)
        for entry in relied["accepted"].values():
            entry["requirement_hash"] = "0" * 64
        return relied


@pytest.mark.parametrize(
    "source, ready",
    [
        (LegacySupplierResults, True),
        (UnsignedSupplierResults, False),
        (OtherRequirementSupplierResults, False),
    ],
)
def test_a_source_with_only_the_documented_methods_is_read_as_the_gate_reads_it(
    world, client, settings, source, ready
):
    """QC flow, both lists and the Decisions section calculate with a source that has only
    ``lot``, ``standing`` and ``standing_by_lot``; an acceptance the gate does not count (not
    signed, or for another requirement) covers no open test there either."""
    settings.ANALYTICAL_SUPPLIER_RESULTS = f"{__name__}.{source.__name__}"
    approver = world["people"]["approver"]
    lot, _, tests = covered_lot(world)
    review_all_but_the_assay(world, tests)
    assert (gates.lot_blockers(lot) == []) is ready
    shown = [lot.pk] if ready else []
    assert everywhere(client, approver) == (len(shown), shown, len(shown), shown)
    client.force_login(approver)
    assert client.get(FLOW).status_code == 200


# --- A release reserved for a qualification ------------------------------------------------------


@pytest.fixture
def reserved(django_user_model):
    return ready_world(build_world(django_user_model, extra_policy=RESERVED))


def test_a_reserved_release_still_leaves_the_rejection_to_an_unqualified_person(reserved, client):
    people, lot = reserved["people"], Lot.objects.get(pk=reserved["lot"].pk)
    approver = people["approver"]  # holds no release qualification
    assert authority.refusal(approver, lot, authority.RELEASE)
    assert counted(client, approver) == (1, [lot.pk])
    # The release keeps its qualification check; the rejection takes none.
    with pytest.raises(ValidationError, match="reserves release decisions"):
        dispose(reserved, approver)
    assert rejection.rejection_denial(approver, lot) == ""
    assert rejection.rejection_refusals(lot) == []
    rejected = rejection.reject_lot(
        actor=approver,
        pin=PIN,
        lot=lot,
        expected_revision=lot.revision,
        grounds="results",
        reason="Synthetic rejection without a release qualification",
        reference="NCR-SYN-QUEUE",
        basis=rejection.rejection_preview(lot).basis,
    )
    assert rejected.state == "rejected" and decided(approver) == set()


def another_ready_lot(world, n):
    """One more lot of the world's material, sampled, tested and reviewed."""
    people = world["people"]
    lot = quality.receive_lot(
        actor=people["analyst"],
        number=f"SYN-RT-Q{n:02d}",
        material=world["material"].name,
        rules=world["lot"].rules,
        reason="Synthetic receipt",
        receipt=on_site_receipt(),
    )
    sampling.assign_requirements(
        actor=people["analyst"],
        lot=lot,
        material=world["material"],
        stage="incoming",
        reason="Assign approved synthetic policy",
    )
    sample = sampling.record_sampling(
        actor=people["analyst"],
        lot=lot,
        reference=f"SYN-RT-Q{n:02d}-S1",
        sampled_at=timezone.now(),
        containers_total=1,
        containers_sampled=1,
        container_ids="SYN-C001",
        quantity=Decimal("10"),
        quantity_unit="g",
        location="Synthetic sampling booth",
        reason="Synthetic controlled sampling",
    ).sample
    tests, holds = analytical.assign_tests(
        actor=people["analyst"], sample=sample, reason="Assign frozen required tests"
    )
    assert holds == []
    for test in tests:
        record(world, test, READINGS[test.test_code])
        submit(world, test)
        review(world, test)
    return lot


def test_the_cost_does_not_grow_with_ready_lots_or_reserved_activities(reserved, client):
    people = reserved["people"]
    approver = people["approver"]
    client.force_login(approver)
    client.get(QUALITY)  # the first visit keeps What's new as read
    with CaptureQueriesContext(connection) as few:
        page = client.get(QUALITY)
    with CaptureQueriesContext(connection) as queue_few:
        assert len(decided(approver)) == 1
    # Another rule set reserving its own activity applies to the lots received from now on.
    start = timezone.now() - timedelta(days=1)
    site = save_rule(
        actor=people["author"],
        code="synthetic-site-reserved",
        segment="chemical",
        policy=base_policy(
            applies_to={"materials": ["synthetic-rt-material"]},
            authorization={"release": "synthetic-site-release"},
        ),
        effective_from=start,
        effective_until=start + timedelta(days=365),
        reason="Synthetic site rule set",
    )
    approve_rule(
        actor=people["approver"],
        pin=PIN,
        rule=site,
        expected_revision=site.revision,
        reason="Independent synthetic policy review",
    )
    added = [another_ready_lot(reserved, n) for n in range(2, 5)]
    assert len(authority.reserved(added[0], authority.RELEASE)) == 2
    with CaptureQueriesContext(connection) as more:
        page = client.get(QUALITY)
    with CaptureQueriesContext(connection) as queue_more:
        assert len(decided(approver)) == 4
    # The role check, the lots that may be ready, which of them rely on a supplier's result,
    # the queue.
    assert len(queue_more) == len(queue_few) <= 4, [q["sql"] for q in queue_more]
    assert len(more) == len(few), (len(few), len(more))
    assert counted(client, approver)[0] == 4
    assert page.status_code == 200


def test_supplier_backed_decision_queue_query_budget(world):
    people = world["people"]
    approver = people["approver"]
    with CaptureQueriesContext(connection) as empty:
        assert decided(approver) == set()
    rules = reliance_rules(world, code="synthetic-reliance-all", own=())
    qualify(world, codes=["identity", *RELIED])
    first, _, _ = supplier_lot(world, rules, "BUDGET-1")
    with CaptureQueriesContext(connection) as one:
        assert decided(approver) == {first.pk}
    more = [supplier_lot(world, rules, f"BUDGET-{n}")[0] for n in range(2, 5)]
    with CaptureQueriesContext(connection) as four:
        assert decided(approver) == {first.pk, *(lot.pk for lot in more)}
    with CaptureQueriesContext(connection) as authored:
        assert decided(people["analyst"]) == set()
    with CaptureQueriesContext(connection) as excluded:
        assert decided(approver, Lot.objects.exclude(number__startswith="SYN-REL-BUDGET")) == set()
    mixed, _, tests = covered_lot(world)
    review_all_but_the_assay(world, tests)
    with CaptureQueriesContext(connection) as one_acceptance:
        assert decided(approver, Lot.objects.filter(pk=mixed.pk)) == {mixed.pk}
    counts = tuple(map(len, (empty, one, four, authored, excluded, one_acceptance)))
    print(f"Queue SQL counts (empty, one, four, authored, excluded, one acceptance): {counts}")
    assert len(one) == len(four) == len(one_acceptance), counts
    assert len(authored) == len(excluded) == len(empty), counts
