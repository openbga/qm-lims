"""The cost of the quality dashboard's Unassigned signals as history accumulates (issue #148).

Each calculation is opened at two sizes of history: the section and every list it opens must run
the same statements (the same number, and the same SQL text before its parameters are bound),
and each count must still equal the rows of its list. History is built with the bulk helpers of
``signal_history`` on records made through the services. Synthetic data only."""

import re
from datetime import timedelta

import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from monitoring import schedules as plan
from quality import quality_dashboard

from .signal_history import (
    earlier_samples,
    ended_long_ago,
    more_reviewed_results,
    sampled_weekly,
)
from .test_quality_dashboard_queues import production_adapters  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)

CHARTS = "Charts with out-of-trend alerts not evaluated"
TRENDS = "Trend alerts without an investigation"
MISSED = "Schedules with missed samples without a reason"
LISTS = {
    CHARTS: ("trending:chart_list", {"status": "alerts"}),
    TRENDS: ("monitoring:trend_list", {"status": "open"}),
    MISSED: ("monitoring:schedule_list", {"status": "missed"}),
}


class Statements:
    """The SQL statements run inside the block, as written before their parameters are bound,
    with the page size Django writes into a LIMIT left out: a page holds up to its size."""

    def __init__(self):
        self.sql = []

    def __call__(self, execute, sql, params, many, context):
        self.sql.append(re.sub(r"\b(LIMIT|OFFSET) \d+", r"\1 n", sql))
        return execute(sql, params, many, context)

    def __enter__(self):
        self._wrapper = connection.execute_wrapper(self)
        self._wrapper.__enter__()
        return self

    def __exit__(self, *exc):
        self._wrapper.__exit__(*exc)


def opened(client, viewer, label):
    """(the queue's count, the statements of the section, the statements and the row count of
    the list it opens)."""
    today, now = timezone.localdate(), timezone.now()
    with Statements() as section:
        body = quality_dashboard.signals(viewer, today, now)
    [queue] = [queue for queue in body.queues if queue.label == label]
    name, params = LISTS[label]
    client.force_login(viewer)
    client.get(reverse(name), params)  # the first visit also stores the person's list settings
    with Statements() as page:
        response = client.get(reverse(name), params)
    assert response.status_code == 200
    return queue.count, section.sql, page.sql, response.context["page_obj"].paginator.count


def assert_same_cost(small, large):
    """Both sizes count what their list shows and run the same statements."""
    for count, _, _, rows in (small, large):
        assert count == rows
    assert small[1] == large[1], "the section's statements changed with the history"
    assert small[2] == large[2], "the list's statements changed with the history"


def test_a_chart_with_a_thousand_reviewed_results_costs_what_one_with_ten_does(
    client,
    django_user_model,
    production_adapters,  # noqa: F811
):
    from trending.tests.conftest import BASELINE, make_trend, reviewed_lot
    from trending.tests.test_services import approved, chart_of, computed

    trend = make_trend(django_user_model)
    for value in BASELINE:
        reviewed_lot(trend, value)
    chart = chart_of(trend)
    approved(trend, computed(trend, chart))
    within = reviewed_lot(trend, "100.0")
    reviewed_lot(trend, "103.0")  # beyond the limits: an alert no evaluation covers
    viewer = trend["people"]["approver"]
    more_reviewed_results(within, 10 - 1)
    small = opened(client, viewer, CHARTS)
    more_reviewed_results(within, 1000 - 10)
    large = opened(client, viewer, CHARTS)
    assert small[0] == large[0] == 1
    assert_same_cost(small, large)
    from trending.series import series_of

    assert len(series_of(chart).points) == len(BASELINE) + 1000 + 1


def test_a_point_with_a_thousand_readings_costs_what_one_with_ten_does(client, django_user_model):
    from monitoring.tests.conftest import make_people
    from monitoring.tests.test_trend_views import ruled

    people = make_people(django_user_model)
    viewer = people["approver"]
    _, _, first, _, _ = ruled(people)  # two excursions in a row: one trend alert

    def readings_before(count, offset=0):
        start = first.taken_at - timedelta(hours=offset)
        return earlier_samples(first, [start - timedelta(hours=n + 1) for n in range(count)])

    readings_before(10 - 2)
    small = opened(client, viewer, TRENDS)
    readings_before(1000 - 10, offset=10 - 2)
    large = opened(client, viewer, TRENDS)
    assert small[0] == large[0] == 1
    assert_same_cost(small, large)


def missed_schedule(people, code, *, weeks, skip):
    """A weekly schedule at a new point that started ``weeks`` ago, sampled every week but the
    weeks in ``skip`` (missed, with no reason)."""
    from monitoring.tests.test_schedules import backdated
    from monitoring.tests.test_trend_views import ruled

    point, _, first, _, _ = ruled(people, code=code)
    schedule = backdated(people, point, weeks * 7, unit="week")
    sampled_weekly(schedule, first, skip=skip)
    return schedule


def test_a_schedule_of_three_years_costs_what_one_of_a_month_does(client, django_user_model):
    from monitoring.tests.conftest import make_people
    from monitoring.tests.test_schedules import backdated

    people = make_people(django_user_model)
    viewer = people["approver"]
    month = missed_schedule(people, "SYN-SQC-MONTH", weeks=5, skip={1})
    small = opened(client, viewer, MISSED)
    years = missed_schedule(people, "SYN-SQC-YEARS", weeks=3 * 52, skip={0, 100})
    point = years.point
    ended = backdated(people, point, 3 * 365, unit="week", occupancy="at_rest")
    ended = ended_long_ago(ended, people["author"], 2 * 365)
    large = opened(client, viewer, MISSED)
    assert (small[0], large[0]) == (1, 3)
    assert_same_cost(small, large)
    # The earliest period missed, as the dashboard's oldest and the list's waiting date.
    from monitoring.plan_views import schedules_missed

    waiting = dict(schedules_missed().values_list("pk", "waiting_since"))
    assert waiting[month.pk] == month.starts_on + timedelta(weeks=1)
    assert waiting[years.pk] == years.starts_on
    assert waiting[ended.pk] == ended.starts_on


def test_an_ended_schedule_is_not_walked_past_its_end(django_user_model, monkeypatch):
    from monitoring.tests.conftest import make_people, make_point
    from monitoring.tests.test_schedules import backdated

    people = make_people(django_user_model)
    point, _ = make_point(people, code="SYN-SQC-ENDED")
    ended = ended_long_ago(
        backdated(people, point, 3 * 365, unit="week"), people["author"], 2 * 365
    )
    walked = []
    periods = plan.periods

    def counted(schedule, until):
        for found in periods(schedule, until):
            walked.append(found)
            yield found

    monkeypatch.setattr(plan, "periods", counted)
    standing = plan.standings([ended], timezone.localdate())[ended.pk]
    stop = plan.end_day(ended)
    # Every period that ended by the end day, and the one under way then, which stops the walk.
    assert [end for _, end in walked if end > stop] == [walked[-1][1]]
    assert standing.following is None and standing.current is None
    assert len(standing.unexplained) == len(walked) - 1


def test_fifty_schedules_with_missed_samples_run_the_statements_one_does(client, django_user_model):
    from monitoring.tests.conftest import make_people

    people = make_people(django_user_model)
    viewer = people["approver"]
    missed_schedule(people, "SYN-SQC-000", weeks=8, skip={2})
    one = opened(client, viewer, MISSED)
    for index in range(1, 50):
        missed_schedule(people, f"SYN-SQC-{index:03d}", weeks=8, skip={2})
    fifty = opened(client, viewer, MISSED)
    assert (one[0], fifty[0]) == (1, 50)
    assert_same_cost(one, fifty)
    assert not any("CASE WHEN" in sql for sql in fifty[1] + fifty[2])
