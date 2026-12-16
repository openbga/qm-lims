"""The dashboard comparison uses the same periods, figures and evidence as Planning."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from core.services import sign_transition
from laboratory.tests.helpers import PIN
from planning import figures

from .conftest import lot_tests
from .test_analyst_dashboard import tab_labels
from .test_figures import record, review, set_target, submit, url
from .test_quality_figures import received, sign_lot
from .test_quality_figures import rules as rules

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("plain_static")]
DASHBOARD = reverse("quality:quality_dashboard")
NEW_YORK = ZoneInfo("America/New_York")


def shown(response):
    assert response.status_code == 200
    section = response.context["sections"][-1]
    assert section.section.key == "figures"
    return section


def values(row):
    return [cell["value"] for cell in row["cells"]]


def resolved_failure(people, case, outcome):
    """Prepare a signed investigation outcome without exercising its separate workflow gates."""

    def resolve(locked):
        locked.phase = "closed"
        locked.outcome = outcome
        locked.closed_at = timezone.now()
        locked.conclusion = "Synthetic investigation outcome"
        if outcome == "confirmed":
            locked.nonconformance = {
                "kind": "not_needed",
                "reason": "Synthetic exercise",
            }

    sign_transition(
        actor=people["quality"],
        pin=PIN,
        obj=case,
        expected_revision=case.revision,
        meaning="concluded",
        reason="Synthetic fixture for figure comparisons",
        permission="quality",
        apply=resolve,
    )


def add_test(people, index, at, assigned_days, outcome=None):
    assigned = at.astimezone(timezone.get_current_timezone()) - timedelta(days=assigned_days)
    with patch("django.utils.timezone.now", return_value=assigned):
        test = lot_tests(people, f"SYN-DASH-FIG-TEST-{index}", codes=("identity",))["identity"]
        record(people, test, "1.30" if outcome is not None else "1.00")
    with patch("django.utils.timezone.now", return_value=at):
        _, case = submit(people, test)
        review(people, test)
        if outcome:
            resolved_failure(people, case, outcome)


@pytest.mark.parametrize(
    "now",
    [datetime(2026, 11, 2, 5, 15, tzinfo=UTC), datetime(2026, 11, 3, 3, tzinfo=UTC)],
    ids=["just-after-midnight", "utc-already-tomorrow"],
)
def test_figures_equal_linked_pages_at_local_midnights_across_dst(client, people, rules, now):
    # These are both November 2 in New York. The second is already November 3 in UTC.
    # New York midnight advances from 04:00 UTC to 05:00 UTC during the latest period.
    earliest = datetime(2026, 5, 6, 4, tzinfo=UTC)
    latest = datetime(2026, 8, 4, 4, tzinfo=UTC)
    today = datetime(2026, 11, 2, 5, tzinfo=UTC)
    instant = timedelta(microseconds=1)
    evidence = (
        (earliest - instant, "rejected", 20, "confirmed"),
        (earliest, "released", 1, "invalidated"),
        (latest - instant, "released", 2, ""),
        (latest, "released", 1, "invalidated"),
        (today - instant, "rejected", 9, "confirmed"),
        (today, "released", 21, "invalidated"),
    )
    with timezone.override(NEW_YORK):
        with patch("django.utils.timezone.now", return_value=now):
            set_target(people, 2)
        for index, (at, state, days, outcome) in enumerate(evidence):
            lot = received(
                people,
                rules,
                f"SYN-DASH-FIG-LOT-{index}",
                at,
                receipt_on=timezone.localdate(at) - timedelta(days=days),
            )
            sign_lot(people, lot, at, state)
            add_test(people, index, at, days, outcome)

        client.force_login(people["quality"])
        with patch("django.utils.timezone.now", return_value=now):
            dashboard = client.get(DASHBOARD)
            section = shown(dashboard)
            assert section.at == now and not section.failed
            body = section.body
            assert [(period["start"], period["end"]) for period in body.periods] == [
                (date(2026, 8, 4), date(2026, 11, 1)),
                (date(2026, 5, 6), date(2026, 8, 3)),
            ]
            releases, qc_time, reviews, invalidations = body.measures
            for row, key, expected in (
                (releases, "released_share", [50, 100]),
                (qc_time, "median", [Decimal("5.0"), Decimal("1.5")]),
                (invalidations, "invalidated_share", [50, 100]),
            ):
                assert row["url"] == url("quality_figures", start="2026-08-04", end="2026-11-01")
                linked = client.get(row["url"])
                assert linked.status_code == 200
                assert values(row) == [
                    period["measures"][key] for period in linked.context["periods"]
                ]
                assert values(row) == expected
                assert escape(row["url"]) in dashboard.content.decode()
            for cell, period, expected in zip(
                reviews["cells"], body.periods, (50, 100), strict=True
            ):
                assert cell["url"] == url("figures", start=period["start"], end=period["end"])
                linked = client.get(cell["url"])
                assert linked.status_code == 200
                assert linked.context["totals"]["reviewed"] == 2
                assert linked.context["on_time_share"] == f"{cell['value']}%" == f"{expected}%"
                assert escape(cell["url"]) in dashboard.content.decode()
            html = dashboard.content.decode().split('id="section-figures"', 1)[1]
            for value in ("50%", "100%", "5.0", "1.5", "Calculated"):
                assert value in html


def test_empty_or_incomparable_figures_have_no_value(client, people, rules):
    client.force_login(people["quality"])
    empty = client.get(DASHBOARD)
    assert all(values(row) == [None, None] for row in shown(empty).body.measures)
    html = empty.content.decode().split('id="section-figures"', 1)[1]
    assert html.count(">No figure<") == 8
    assert "There is nothing to compare." in html and "0%" not in html
    assert "Calculated" in html and "Not calculated" not in html

    # A genuine zero is distinct from an empty denominator. An open OOS case and a reviewed
    # test without a due date are insufficient to calculate their respective shares.
    at = timezone.now() - timedelta(days=1)
    lot = received(people, rules, "SYN-DASH-ZERO", at, receipt_on=timezone.localdate(at))
    sign_lot(people, lot, at, "rejected")
    add_test(people, "NO-DUE", at, 1, "")
    partial = client.get(DASHBOARD)
    section = shown(partial)
    assert [values(row) for row in section.body.measures] == [
        [0, None],
        [Decimal("0.0"), None],
        [None, None],
        [None, None],
    ]
    assert section.body.note == "There is nothing to compare."


def test_a_figures_database_failure_is_local(client, people, monkeypatch):
    def fail(*args, **kwargs):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 / 0")

    monkeypatch.setattr(figures, "reviewed_tests", fail)
    client.force_login(people["quality"])
    dashboard = client.get(DASHBOARD)
    assert shown(dashboard).failed
    html = dashboard.content.decode()
    assert html.count("Not calculated") == 1
    assert "Not calculated" in html.split('id="section-figures"', 1)[1]
    assert all(not section.failed for section in dashboard.context["sections"][:-1])
    assert "Dates that block work" in html


def test_figures_are_only_on_the_quality_tab(client, people, django_user_model):
    no_role = django_user_model.objects.create_user("synthetic-no-role", is_superuser=True)
    for role, user in [*people.items(), ("no-role", no_role)]:
        client.force_login(user)
        page = client.get(DASHBOARD)
        if role in ("quality", "quality2"):
            assert not shown(page).failed
            assert client.get(url("quality_figures")).status_code == 200
        else:
            assert page.status_code == 403
            home = client.get(reverse("quality:dashboard"), follow=True)
            assert "Quality" not in tab_labels(home)
            assert b'id="section-figures"' not in home.content
    client.force_login(people["reviewer"])
    assert client.get(url("quality_figures")).status_code == 200


def test_dashboard_query_count_is_fixed_as_decided_lots_and_results_grow(client, people, rules):
    now = timezone.now()
    day = timezone.localdate(now)
    at = now - timedelta(days=1)

    def add(index, state, outcome):
        lot = received(
            people,
            rules,
            f"SYN-DASH-COST-{index}",
            at,
            receipt_on=day - timedelta(days=2),
        )
        sign_lot(people, lot, at, state)
        add_test(people, index, at, 1, outcome)

    def read():
        with CaptureQueriesContext(connection) as queries:
            page = client.get(DASHBOARD)
        section = shown(page)
        assert not section.failed
        return len(queries), [values(row)[0] for row in section.body.measures]

    client.force_login(people["quality"])
    add("baseline", "released", "invalidated")
    client.get(DASHBOARD)  # Warm the shell before taking the baseline.
    baseline, measures = read()
    assert measures == [100, Decimal("1.0"), None, 100]
    for index in range(4):
        add(index, "rejected", "confirmed")
    assert read() == (baseline, [20, Decimal("1.0"), None, 20])


def test_review_scenario_alone_labels_the_dashboard_and_matches_the_linked_period(client, people):
    from core.demo_laboratory.context import Context
    from core.demo_laboratory.history import _review_days

    from .test_figures import done

    ctx = Context(people=people, pins={})
    marked = done(people, lot_tests(people, "SYN-REVIEW-ONLY")["identity"])
    _review_days(ctx, marked, assigned=-121, due=-119, reviewed=-120)
    client.force_login(people["quality"])
    dashboard = client.get(DASHBOARD)
    body = shown(dashboard).body
    assert body.has_demo and b"synthetic scenario days" in dashboard.content
    releases, qc_time, reviews, invalidations = body.measures
    assert all(values(row) == [None, None] for row in (releases, qc_time, invalidations))
    assert values(reviews) == [None, 100]
    previous = client.get(reviews["cells"][1]["url"])
    assert previous.context["on_time_share"] == "100%"
    assert previous.context["totals"]["reviewed"] == 1
    assert previous.context["totals"]["has_demo"]
