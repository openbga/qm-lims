"""Period, evidence, access and drill-down checks for Lots and investigations."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext, override_settings
from django.urls import reverse
from django.utils import timezone

from analytical import services as analytical
from core.models import RuleSet
from core.services import sign_transition
from laboratory.tests.helpers import PIN
from planning import figures
from quality import rejection
from quality.models import Lot
from quality.services import correct_receipt, receive_lot
from stability.tests import helpers as stability
from tests.overview_counts import listed
from tests.receipts import on_site_receipt
from tests.test_reassessment import begin, released_world, submit_all

from .conftest import fresh, lot_tests
from .test_figures import record, review, submit, url

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("plain_static")]
PAGE = "quality_figures"
LISTS = ("decided_lots", "oos_results")


@pytest.fixture
def rules(people):
    return RuleSet.objects.create(
        code="syn-quality-figures",
        status="approved",
        segment="chemical",
        effective_from=datetime(2020, 1, 1, tzinfo=UTC),
        effective_until=datetime(2040, 1, 1, tzinfo=UTC),
        author=people["quality"],
        policy={
            "required_tests": ["identity"],
            "review_meaning": "reviewed",
            "disposition_meaning": "approved",
        },
    )


def received(people, rules, number, at, receipt_on=None):
    with mock.patch("django.utils.timezone.now", return_value=at):
        if receipt_on is None:
            return Lot.objects.create(
                number=number,
                material="Synthetic powder",
                rules=rules,
                created_by=people["analyst"],
            )
        return receive_lot(
            actor=people["analyst"],
            number=number,
            material="Synthetic powder",
            rules=rules,
            reason="Synthetic receipt",
            receipt=on_site_receipt(received_on=receipt_on),
        )


def sign_lot(people, lot, at, state):
    """Use the signature contract to isolate the figures from release prerequisites."""

    def apply(locked):
        locked.state = state

    with mock.patch("django.utils.timezone.now", return_value=at):
        if state == "rejected":
            return rejection.reject_lot(
                actor=people["quality"],
                pin=PIN,
                lot=lot,
                expected_revision=lot.revision,
                grounds="receipt",
                reason="Synthetic signed rejection",
                basis=rejection.rejection_preview(lot).basis,
            )
        return sign_transition(
            actor=people["quality"],
            pin=PIN,
            obj=lot,
            expected_revision=lot.revision,
            meaning="approved" if state == "released" else state,
            reason="Synthetic signed decision",
            permission="quality",
            apply=apply,
        )


def values(response):
    return [period["measures"] for period in response.context["periods"]]


def check_count_links(client, response):
    for row in response.context["summary"]:
        for cell in row["cells"]:
            if cell["url"]:
                target = client.get(cell["url"])
                assert target.status_code == 200, cell["url"]
                assert listed(target) == cell["value"], (row["label"], cell)
                assert cell["url"].replace("&", "&amp;") in response.content.decode()


def test_lot_decisions_use_local_signature_days_across_dst(client, people, rules):
    day = date(2026, 3, 8)  # New York jumps from 01:59 to 03:00.
    with timezone.override(ZoneInfo("America/New_York")):
        start, until = figures.period_bounds(day, day)
        assert (start.utcoffset(), until.utcoffset()) == (timedelta(hours=-5), timedelta(hours=-4))
        start, until = start.astimezone(UTC), until.astimezone(UTC)
        instant = timedelta(microseconds=1)
        prior = received(people, rules, "SYN-PREVIOUS", start - timedelta(days=3))
        released = received(people, rules, "SYN-RELEASED", start - timedelta(minutes=4))
        rejected = received(
            people, rules, "SYN-REJECTED", start - timedelta(days=1), day - timedelta(days=4)
        )
        after = received(people, rules, "SYN-AFTER", start)
        cancelled = received(people, rules, "SYN-CANCELLED", start, receipt_on=day)
        sign_lot(people, prior, start - instant, "released")
        sign_lot(people, released, start, "released")
        sign_lot(people, rejected, until - instant, "rejected")
        sign_lot(people, after, until, "released")
        with mock.patch("django.utils.timezone.now", return_value=start):
            rejection.cancel_receipt(
                actor=people["quality"],
                pin=PIN,
                lot=cancelled,
                expected_revision=cancelled.revision,
                reason="Synthetic lot received in error",
                basis=rejection.cancellation_preview(cancelled).basis,
            )

        client.force_login(people["auditor"])
        response = client.get(url(PAGE, start=day, end=day))
        current, previous = values(response)
        assert (current["decided"], current["released"], current["rejected"]) == (2, 1, 1)
        assert current["released_share"] == Decimal("50")
        assert (current["median"], current["ninth"]) == (Decimal("2.5"), 4)
        assert (previous["decided"], previous["released_share"]) == (1, Decimal("100"))
        check_count_links(client, response)
        drilldown = client.get(url("decided_lots", start=day, end=day))
        assert [(lot.number, lot.qc_days) for lot in drilldown.context["page_obj"]] == [
            (released.number, 1),
            (rejected.number, 4),
        ]
        assert "Creation day used" in drilldown.content.decode()


def test_lot_decisions_include_both_occurrences_of_the_fall_back_hour(client, people, rules):
    day = date(2026, 11, 1)
    since = datetime(2026, 11, 1, 4, tzinfo=UTC)
    until = datetime(2026, 11, 2, 5, tzinfo=UTC)
    instant = timedelta(microseconds=1)
    decisions = (
        ("PREVIOUS", since - instant),
        ("FIRST", since),
        ("EARLY-0130", since + timedelta(hours=1, minutes=30)),
        ("LATE-0130", since + timedelta(hours=2, minutes=30)),
        ("LAST", until - instant),
        ("NEXT", until),
    )
    with timezone.override(ZoneInfo("America/New_York")):
        for label, at in decisions:
            lot = received(people, rules, f"SYN-{label}", since - timedelta(days=2))
            sign_lot(people, lot, at, "released")
        client.force_login(people["auditor"])
        response = client.get(url(PAGE, start=day, end=day))
        assert [period["decided"] for period in values(response)] == [4, 1]
        for period, labels in (
            (day, ("FIRST", "EARLY-0130", "LATE-0130", "LAST")),
            (day - timedelta(days=1), ("PREVIOUS",)),
        ):
            rows = client.get(url("decided_lots", start=period, end=period)).context["page_obj"]
            assert {lot.number for lot in rows} == {f"SYN-{label}" for label in labels}


def test_spring_forward_week_compares_calendar_weeks_and_ranks_qc_time(client, people, rules):
    start, end = date(2026, 3, 8), date(2026, 3, 14)
    previous_start, previous_end = date(2026, 3, 1), date(2026, 3, 7)
    decisions = (
        (datetime(2026, 3, 1, 4, 59, 59, tzinfo=UTC), previous_start - timedelta(days=2)),
        (datetime(2026, 3, 1, 5, tzinfo=UTC), date(2026, 2, 28)),
        (datetime(2026, 3, 8, 4, 59, 59, tzinfo=UTC), date(2026, 3, 2)),
        (datetime(2026, 3, 8, 5, tzinfo=UTC), start),
        (datetime(2026, 3, 11, 12, tzinfo=UTC), date(2026, 3, 8)),
        (datetime(2026, 3, 15, 3, 59, 59, tzinfo=UTC), date(2026, 3, 5)),
        (datetime(2026, 3, 15, 4, tzinfo=UTC), end),
    )
    with timezone.override(ZoneInfo("America/New_York")):
        for index, (at, receipt_on) in enumerate(decisions):
            lot = received(people, rules, f"SYN-WEEK-{index}", at, receipt_on=receipt_on)
            sign_lot(people, lot, at, "released")
        client.force_login(people["auditor"])
        response = client.get(url(PAGE, start=start, end=end))
        assert [(p["start"], p["end"]) for p in response.context["periods"]] == [
            (start, end),
            (previous_start, previous_end),
        ]
        assert [(p["decided"], p["median"], p["ninth"]) for p in values(response)] == [
            (3, Decimal("3.0"), 9),
            (2, Decimal("3.0"), 5),
        ]
        check_count_links(client, response)


def test_qc_time_uses_the_corrected_receipt_day(client, people, rules):
    at = timezone.now()
    day = timezone.localdate(at)
    lot = received(people, rules, "SYN-CORRECTED", at, receipt_on=day - timedelta(days=9))
    corrected_day = day - timedelta(days=4)
    receipt = correct_receipt(
        actor=people["analyst"],
        receipt=lot.receipts.get(),
        reason="Synthetic correction to the received date",
        **on_site_receipt(received_on=corrected_day),
    )
    sign_lot(people, fresh(lot), at, "released")
    client.force_login(people["auditor"])
    response = client.get(url(PAGE, start=day, end=day))
    current, _ = values(response)
    assert (current["median"], current["ninth"]) == (Decimal("4.0"), 4)
    rows = client.get(url("decided_lots", start=day, end=day)).context["page_obj"]
    assert [(row.pk, row.receipt_on, row.qc_days) for row in rows] == [(lot.pk, corrected_day, 4)]
    assert receipt.corrects.received_on == day - timedelta(days=9)


@pytest.mark.parametrize(
    "failing_retest", [False, True], ids=["originals", "failing-linked-retest"]
)
def test_oos_uses_submission_day_and_outcome_at_reading(client, people, failing_retest):
    today = timezone.localdate()
    day = today - timedelta(days=1)
    zone = ZoneInfo("America/New_York")
    with timezone.override(zone):
        since, until = figures.period_bounds(day, day)
        tests = lot_tests(people, "SYN-OOS", codes=("identity", "water"))
        another = lot_tests(people, "SYN-OOS-2", codes=("identity",))
        later = lot_tests(people, "SYN-OOS-3", codes=("identity",))
        open_test = lot_tests(people, "SYN-OOS-4", codes=("identity",))["identity"]
        confirmed = tests["identity"]
        invalidated = another["identity"]
        for test in (confirmed, invalidated, later["identity"], open_test):
            record(people, test, "1.30")
        record(people, tests["water"], "0.20")
        with mock.patch("django.utils.timezone.now", return_value=since):
            _, confirmed_case = submit(people, confirmed)
            submit(people, tests["water"])
            submit(people, open_test)
        with mock.patch(
            "django.utils.timezone.now",
            return_value=until.astimezone(UTC) - timedelta(microseconds=1),
        ):
            _, invalidated_case = submit(people, invalidated)
        with mock.patch("django.utils.timezone.now", return_value=until):
            submit(people, later["identity"])

        client.force_login(people["reviewer"])
        address = url(PAGE, start=day, end=day)
        response = client.get(address)
        check_count_links(client, response)
        current, previous = values(response)
        assert (current["oos"], current["open"], current["invalidated_share"]) == (3, 3, None)
        assert previous["oos"] == 0

        for test, case in ((confirmed, confirmed_case), (invalidated, invalidated_case)):
            review(people, test)
            analytical.add_entry(
                actor=people["analyst"],
                investigation=case,
                kind="assessment",
                text="Synthetic investigation checked the source data.",
            )
        confirmed_tests = {confirmed.pk}
        for case, value in [(invalidated_case, "1.00")] + (
            [(confirmed_case, "1.30")] if failing_retest else []
        ):
            case = fresh(case)
            analytical.authorize_retest(
                actor=people["quality"],
                pin=PIN,
                investigation=case,
                expected_revision=case.revision,
                kind="retest",
                reason="Synthetic retest authorized",
            )
            retest = case.tests.get()
            record(people, retest, value)
            with mock.patch("django.utils.timezone.now", return_value=since):
                submitted, new_case = submit(people, retest)
            assert new_case is None and submitted.investigation_id == case.pk
            review(people, retest)
            if not submitted.conforms:
                confirmed_tests.add(retest.pk)
        open_rows = client.get(url("oos_results", start=day, end=day, outcome="open"))
        assert {row.pk for row in open_rows.context["page_obj"]} == (
            confirmed_tests | {invalidated.pk, open_test.pk}
        )
        for case, outcome, cause in (
            (confirmed_case, "confirmed", ""),
            (invalidated_case, "invalidated", "Synthetic documented setup error"),
        ):
            case = fresh(case)
            analytical.conclude(
                actor=people["quality"],
                pin=PIN,
                investigation=case,
                expected_revision=case.revision,
                outcome=outcome,
                assignable_cause=cause,
                reason="Synthetic conclusion",
                no_nonconformance_reason="Synthetic exercise",
            )
        response = client.get(address)
        current, _ = values(response)
        assert (current["oos"], current["open"], current["confirmed"], current["invalidated"]) == (
            4 if failing_retest else 3,
            1,
            2 if failing_retest else 1,
            1,
        )
        assert current["invalidated_share"] == Decimal("33" if failing_retest else "50")
        assert b"The figures can change as cases conclude." in response.content
        check_count_links(client, response)
        confirmed_rows = client.get(url("oos_results", start=day, end=day, outcome="confirmed"))
        assert {row.pk for row in confirmed_rows.context["page_obj"]} == confirmed_tests
        wording = {
            "share label": b"Invalidated share of concluded results" in response.content,
            "list note": b"Each failing test appears once, including a failing linked retest."
            in confirmed_rows.content,
        }
        assert wording == {"share label": True, "list note": True}


def test_period_validation_empty_values_and_all_links(client, people):
    client.force_login(people["admin"])
    today = timezone.localdate()
    for name in (PAGE, *LISTS):
        valid = client.get(url(name, start=today - timedelta(days=365), end=today))
        assert valid.status_code == 200 and not valid.context["invalid"]
        for start, end in (
            (today - timedelta(days=366), today),
            (today, "bad"),
            ("9998-12-31", today),
        ):
            invalid = client.get(url(name, start=start, end=end))
            assert invalid.status_code == 200 and invalid.context["invalid"]
            if name != PAGE:
                assert listed(invalid) == 0
    first_day = date(1900, 1, 1)
    response = client.get(url(PAGE, start=first_day, end=date(1901, 1, 1)))
    assert not response.context["invalid"]
    check_count_links(client, response)
    for period in values(response):
        assert all(period[key] == 0 for key in ("decided", "oos", "released", "open"))
        assert all(
            period[key] is None
            for key in ("median", "ninth", "released_share", "invalidated_share")
        )


def test_figures_and_drilldowns_require_a_reader_role(client, people, django_user_model):
    for name in (PAGE, *LISTS):
        assert client.get(url(name)).status_code == 302
    for role in ("analyst", "admin", "auditor", "reviewer", "quality"):
        client.force_login(people[role])
        status = 403 if role == "analyst" else 200
        for name in (PAGE, *LISTS):
            assert client.get(url(name)).status_code == status
        page = client.get(reverse("planning:work_list"))
        assert (url(PAGE) in [tab["url"] for tab in page.context["tabs"]]) == (status == 200)
        changelog = client.get(reverse("whatsnew:index")).content.decode()
        assert (f'href="{url(PAGE)}"' in changelog) == (status == 200)

    no_role = django_user_model.objects.create_user("synthetic_no_role", is_superuser=True)
    client.force_login(no_role)
    for name in (PAGE, *LISTS):
        assert client.get(url(name)).status_code == 403


def test_query_count_is_fixed_and_figures_do_not_name_people(client, people, rules):
    at = timezone.now()
    day = timezone.localdate(at)
    client.force_login(people["reviewer"])

    def fetch(name, start):
        with CaptureQueriesContext(connection) as queries:
            response = client.get(url(name, start=start, end=day))
        for person in people.values():
            assert person.get_full_name() not in response.content.decode().split("<main", 1)[1]
        assert response.status_code == 200
        return len(queries), values(response)[0]["decided"] if name == PAGE else listed(response)

    def decide(index):
        lot = received(people, rules, f"SYN-DECIDED-{index}", at)
        sign_lot(people, lot, at, "released")

    decide(0)
    names = (PAGE, "decided_lots")
    fetch(PAGE, day)  # Warm the shell before measuring.
    budgets = {name: fetch(name, day)[0] for name in names}
    for name in names:
        assert fetch(name, day) == fetch(name, day - timedelta(days=365)) == (budgets[name], 1)
    for index in range(1, 30):
        decide(index)
    for name in names:
        assert fetch(name, day) == fetch(name, day - timedelta(days=365)) == (budgets[name], 30)
    response = client.get(url("decided_lots", start=day, end=day))
    assert (len(response.context["page_obj"]), listed(response)) == (25, 30)


def test_oos_list_query_count_is_fixed_for_lots_pulls_and_reassessments(
    client, people, django_user_model
):
    day = timezone.localdate()
    direct = lot_tests(people, "SYN-OOS-BUDGET", codes=("identity",))["identity"]
    record(people, direct, "1.30")
    submit(people, direct)
    client.force_login(people["reviewer"])

    def fetch(start, expected):
        with CaptureQueriesContext(connection) as queries:
            response = client.get(url("oos_results", start=start, end=day))
        assert response.status_code == 200 and listed(response) == len(expected)
        assert {row.pk for row in response.context["page_obj"]} == set(expected)
        html = response.content.decode()
        for lot_number, work in expected.values():
            assert f"<td>{lot_number}</td>" in html and f"<td>{work}</td>" in html
        return len(queries)

    expected = {direct.pk: (direct.lot.number, "Lot")}
    fetch(day, expected)  # Warm the shell before measuring.
    budget = fetch(day, expected)
    earliest = day - timedelta(days=365)
    assert fetch(earliest, expected) == budget

    # Grow the direct lot rows too. Otherwise a missing eager load of test.lot costs one
    # query in both measurements, so the more varied list would still meet the budget.
    second = lot_tests(people, "SYN-OOS-SECOND", codes=("identity",))["identity"]
    record(people, second, "1.30")
    submit(people, second)
    expected[second.pk] = (second.lot.number, "Lot")
    study, _ = stability.specified_study(people)
    (pull_test,) = stability.assign(people, stability.pulled(people, study))
    stability.observe(people, pull_test, "91.0")
    stability.submit(people, pull_test)
    with override_settings(
        ANALYTICAL_REQUIREMENT_PROVIDER="config.integrations.CatalogRequirementProvider"
    ):
        world = released_world(django_user_model)
        test, _ = submit_all(world, begin(world), impurity="5.50")["impurity"]
    expected[pull_test.pk] = (study.lot.number, "Stability pull")
    expected[test.pk] = (world["lot"].number, "Reassessment")
    assert fetch(day, expected) == fetch(earliest, expected) == budget
