"""The schedule period visible in the staff lists uses the same days as its reminder."""

from datetime import date, timedelta

import pytest
from django.urls import reverse
from django.utils import dateformat, timezone

from monitoring import schedules
from monitoring.plan_views import next_text, period_row

from .test_plan_views import plain_static, planned  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def shown(day):
    return dateformat.format(day, "j M Y")


def test_inclusive_last_day_and_a_single_day_keep_the_source_period(settings):
    settings.DISPLAY_DATE_FORMAT = "day-month-year"
    start = date(2024, 2, 29)
    for length, expected in [(1, "29 Feb 2024"), (2, "29 Feb 2024 to 1 Mar 2024")]:
        period = schedules.Period(start, start + timedelta(days=length), schedules.UPCOMING)
        original = period.label
        found = schedules.Standing(schedule=None, following=period)
        assert period_row(period)[0] == expected
        assert next_text(found)["text"] == expected
        assert period.label == original and period.start == start
        assert period.end == start + timedelta(days=length)


def test_list_record_point_route_and_reminder_agree_without_changing_entry(
    client,
    planned,  # noqa: F811
    settings,
):
    settings.DISPLAY_DATE_FORMAT = "day-month-year"
    client.force_login(planned["people"]["analyst"])

    def page(name, target=None, **params):
        args = [planned[target].pk] if target else []
        response = client.get(reverse("monitoring:" + name, args=args), params)
        assert response.status_code == 200
        return response.text

    today = timezone.localdate()
    first = today - timedelta(days=2)
    last = today + timedelta(days=6)
    period = f"{shown(today)} to {shown(last)}"
    weekly = page("schedule_detail", "weekly")
    for html in (weekly, page("schedule_list", status="due"), page("point_detail", "second")):
        assert period in html and f"Due until {shown(last)}" in html
    assert f"One sample due by {shown(last)}." in weekly
    assert f"due until {shown(last)}" in page("route_detail", "route")
    route = page("route_log", "route")
    assert f"due until {last}" in route and f"due until {shown(last)}" not in route
    reminder = client.get(reverse("planning:reminders"), {"kind": "sampling"}).text
    assert period in reminder

    daily = page("schedule_detail", "daily")
    assert f'<time datetime="{first}">{shown(first)}</time>' in daily
    assert f"the first {shown(first)}." in daily
    missed = reverse("monitoring:missed_record", args=[planned["daily"].pk])
    assert f'href="{missed}?period={first}"' in daily
    form = page("missed_record", "daily", period=str(first))
    assert f'value="{first}"' in form and str(first) in form
    assert shown(first) not in form
