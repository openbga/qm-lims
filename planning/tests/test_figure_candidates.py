"""The evidence to inspect for a short period does not grow with the entire history."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.db import connection, transaction
from django.utils import timezone

from analytical.contracts import canonical_hash
from analytical.fixtures import requirement_payload
from analytical.models import AnalyticalTest
from core.audit import record_event
from core.services import sign_transition
from laboratory.tests.helpers import PIN
from planning import figures
from planning.views import _figure_page
from quality.models import Lot, Sample

from .conftest import lot_tests
from .test_figures import record, submit
from .test_quality_figures import received, sign_lot
from .test_quality_figures import rules as rules

pytestmark = pytest.mark.django_db(transaction=True)
NOW = datetime(2026, 10, 15, 12, tzinfo=UTC)


def history(people, rules, count, at, label):
    """Synthetic read fixture. Give each lot five tests with an audited submission.
    Put all rows of a cohort on the same day, to keep the period's size independent of its age.
    """
    actor = people["analyst"]
    payload = requirement_payload("identity")
    digest = canonical_hash(payload)
    with patch("django.utils.timezone.now", return_value=at), transaction.atomic():
        lots = Lot.objects.bulk_create(
            Lot(
                number=f"SYN-{label}-{i}",
                material="Synthetic powder",
                rules=rules,
                created_by=actor,
            )
            for i in range(count)
        )
        samples = Sample.objects.bulk_create(
            Sample(lot=lot, reference=f"{lot.number}-{n}", collected_at=at, created_by=actor)
            for lot in lots
            for n in range(5)
        )
        tests = AnalyticalTest.objects.bulk_create(
            AnalyticalTest(
                lot=sample.lot,
                sample=sample,
                test_code="identity",
                requirement=payload,
                requirement_hash=digest,
                created_by=actor,
                submitted_by=actor,
                state=AnalyticalTest.State.SUBMITTED,
                conforms=i % 5 != 0,
                evaluated_at=at,
            )
            for i, sample in enumerate(samples)
        )
        for test in tests:
            record_event(
                actor=actor,
                obj=test,
                action="test.submitted",
                after={"conforms": test.conforms},
                reason="Synthetic period example",
            )
    for lot in lots:
        sign_lot(people, lot, at, "released")
    return lots, tests


def update_statistics():
    with connection.cursor() as cursor:
        for table in (
            "core_auditevent",
            "core_electronicsignature",
            "quality_lot",
            "analytical_analyticaltest",
            "analytical_investigation",
        ):
            cursor.execute(f"ANALYZE {table}")


def queries_during(read):
    captured = []

    def capture(execute, sql, params, many, context):
        captured.append((sql, params))
        return execute(sql, params, many, context)

    with connection.execute_wrapper(capture):
        result = read()
    return result, captured


def explain(query):
    sql, params = query
    with connection.cursor() as cursor:
        cursor.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, params)
        return cursor.fetchone()[0][0]


def nodes(plan):
    yield plan
    for child in plan.get("Plans", ()):
        yield from nodes(child)


def submitted_failure(people, number, at):
    with patch("django.utils.timezone.now", return_value=at):
        test = lot_tests(people, number, codes=("identity",))["identity"]
        record(people, test, "1.30")
        submit(people, test)
    return test


def test_short_period_only_probes_its_candidates(people, rules, rf):
    day = timezone.localdate(NOW)
    start = day - timedelta(days=29)
    current = received(people, rules, "SYN-CURRENT", NOW)
    sign_lot(people, current, NOW, "released")
    failure = submitted_failure(people, "SYN-FAIL", NOW)
    prior = NOW - timedelta(days=35)
    previous = received(people, rules, "SYN-PRIOR", prior)
    sign_lot(people, previous, prior, "released")
    submitted_failure(people, "SYN-PRIOR-FAIL", prior)

    def read():
        # Include the real first-page count and the joins on the failing-results list.
        def page(records):
            return [
                row.pk for row in _figure_page(rf.get("/"), records.order_by("-figure_on", "pk"))
            ]

        counts = figures.quality_comparison(start, day)
        lots = page(figures.decided_lots(start, day))
        failures = page(
            figures.oos_results(start, day).select_related(
                "lot", "pull__study__lot", "reassessment__lot"
            )
        )
        return counts, lots, failures

    def measure():
        update_statistics()
        result, queries = queries_during(read)
        assert len(queries) == 4
        # Allow PostgreSQL to choose any plan. No operation should have to repeat
        # for each of the 64 old decisions or 320 old tests for just two days of work.
        for query in queries:
            assert max(node["Actual Loops"] for node in nodes(explain(query)["Plan"])) < 32
        return result

    before = measure()
    counts, lots, failures = before
    assert [(c["decided"], c["oos"], c["has_demo"]) for c in counts] == [(1, 1, False)] * 2
    assert (lots, failures) == ([current.pk], [failure.pk])

    old, tests = history(people, rules, 64, NOW - timedelta(days=365), "OUTSIDE")
    assert measure() == before

    # Move real events out and old ones in. The prior lot qualifies by both dates.
    # A scenario day on a passing result cannot make it a failure.
    with transaction.atomic():
        for obj, date in (
            (current, start - timedelta(days=90)),
            (failure, start - timedelta(days=90)),
            (old[0], day),
            (tests[0], day),
            (tests[1], day),
            (previous, timezone.localdate(prior)),
        ):
            record_event(
                actor=people["quality"],
                obj=obj,
                action=figures.DEMO_DAY_ACTION,
                after={"day": date.isoformat()},
                reason="Synthetic scenario day",
            )
    counts, lots, failures = measure()
    assert [(c["decided"], c["oos"], c["has_demo"]) for c in counts] == [(1, 1, True)] * 2
    assert (lots, failures) == ([old[0].pk], [tests[0].pk])


def test_later_matching_evidence_does_not_move_the_first_decision_or_failure(people, rules):
    then = NOW - timedelta(days=365)
    test = submitted_failure(people, "SYN-EARLY-FAIL", then)
    lot = received(people, rules, "SYN-EARLY-APPROVAL", then)
    # Model two matching signatures through the signature contract. Only the second
    # closes the lot, so the immutable released record is never reopened or changed.
    with patch("django.utils.timezone.now", return_value=then):
        lot = sign_transition(
            actor=people["quality"],
            pin=PIN,
            obj=lot,
            expected_revision=lot.revision,
            permission="quality",
            meaning="approved",
            apply=lambda locked: None,
            reason="Synthetic first approval",
        )
    sign_lot(people, lot, NOW, "released")
    with patch("django.utils.timezone.now", return_value=NOW), transaction.atomic():
        record_event(
            actor=people["analyst"],
            obj=test,
            action="test.submitted",
            after={"conforms": False},
            reason="Synthetic later submission",
        )
    for source, obj in ((figures.decided_lots, lot), (figures.oos_results, test)):
        first = timezone.localdate(then)
        last = timezone.localdate(NOW)
        assert not source(last, last).exists()
        assert source(first, first).get().pk == obj.pk
        assert source(first, last).get().figure_on == first


def test_overlapping_periods_keep_half_day_medians_and_round_half_percentages_up(people, rules):
    day = timezone.localdate(NOW)
    last = day + timedelta(days=1)
    for index in range(8):
        start = NOW - timedelta(days=index)
        lot = received(people, rules, f"SYN-DECISION-{index}", start)
        sign_lot(people, lot, NOW, "released" if index == 0 else "rejected")

    first, empty, both = figures.quality_periods([(day, day), (last, last), (day, last)])
    assert first == both
    assert first["released_share"] == Decimal("13")  # 1/8 = 12.5%
    assert first["median"] == Decimal("3.5")
    assert first["ninth"] == 7
    assert first["invalidated_share"] is None
    assert empty["decided"] == 0 and empty["released_share"] is None
    assert empty["median"] is None and empty["ninth"] is None
