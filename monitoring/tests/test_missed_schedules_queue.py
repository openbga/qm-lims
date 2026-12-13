"""The schedules with a missed sample and no reason recorded: the list's "Missed, no reason
recorded" choice shows exactly the rows of ``schedules_missed``, which the quality dashboard
counts. Synthetic data."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from monitoring.models import Schedule
from monitoring.plan_views import schedules_missed

from .test_plan_views import plain_static, planned  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def test_the_missed_list_shows_the_missed_schedules(client, planned):  # noqa: F811
    today = timezone.localdate()
    missed = schedules_missed()
    assert list(missed) == [planned["daily"]]
    # The earliest period missed with no reason recorded: the schedule's first day.
    assert missed.get().waiting_since == today - timedelta(days=2)
    assert not schedules_missed(Schedule.objects.exclude(pk=planned["daily"].pk)).exists()
    assert not schedules_missed(today=today - timedelta(days=2)).exists()
    client.force_login(planned["people"]["reviewer"])
    page = client.get(reverse("monitoring:schedule_list"), {"status": "missed"}).context["page_obj"]
    assert page.paginator.count == missed.count()
    assert list(page.object_list) == list(missed)
