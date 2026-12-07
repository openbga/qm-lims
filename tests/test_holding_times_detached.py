"""Sample holding times of tests that belong to a stability pull or a reassessment: the clock runs
from the start of the day the material was pulled or sampled, the records that keep only that
day, and the late start is accepted before the review as for a lot's test.

Uses the production adapters for requirements and the synthetic holding-time source.
"""

from datetime import UTC, datetime, time, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from analytical import fixtures, holding
from analytical.models import AnalyticalTest
from laboratory.tests.conftest import people  # noqa: F401  (shared synthetic role users)
from stability.tests import helpers as stb
from tests.test_reassessment import READINGS, assign, begin
from tests.test_reassessment import world as released  # noqa: F401  (shared fixture)
from tests.test_result_types_journey import record, review, submit

pytestmark = pytest.mark.django_db(transaction=True)

DAY = {"hours": 24, "condition": ""}


@pytest.fixture(autouse=True)
def about_noon(settings):
    """A deployment time zone in which it is about noon now, so that the start of today is
    hours behind whenever the test runs."""
    offset = 12 - timezone.now().astimezone(UTC).hour  # -11 to 12 hours east of UTC
    settings.TIME_ZONE = f"Etc/GMT{-offset:+d}" if offset else "Etc/GMT"


@pytest.fixture(autouse=True)
def holding_source(settings):
    settings.ANALYTICAL_HOLDING_TIMES = "analytical.fixtures.SyntheticHoldingTimes"
    yield
    fixtures.SyntheticHoldingTimes.TIMES = {}


def held_by(test, held=DAY):
    """Give the test's frozen method version a holding time (one day by default)."""
    method = test.requirement["method"]
    fixtures.SyntheticHoldingTimes.TIMES = {(method["code"], method["revision"]): held}


def day_start(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def test_a_pull_without_a_sample_runs_from_the_start_of_the_day_it_was_pulled(
    people,  # noqa: F811
):
    study, _ = stb.specified_study(people)
    pull = stb.pulled(people, study)
    (test,) = stb.assign(people, pull)
    held_by(test)
    found = holding.of(test)
    assert found.from_day and found.held_from == day_start(pull.pulled_on)
    assert found.start_by == day_start(pull.pulled_on) + timedelta(hours=24)
    assert found.held_from_text.startswith(f"pulled on {pull.pulled_on.isoformat()}")


def test_a_reassessment_runs_from_the_start_of_the_day_sampled_and_holds_a_late_review(
    released,  # noqa: F811
):
    item = begin(released, sampled_on=timezone.localdate())
    tests = {code: test.pk for code, test in assign(released, item).items()}
    first = AnalyticalTest.objects.get(pk=next(iter(tests.values())))
    held_by(first, {"hours": 1, "condition": ""})  # ended about 11 hours ago
    found = holding.of(first)
    assert found.from_day and found.held_from == day_start(item.sampled_on)
    assert found.passed() and found.held_from_text.startswith("sampled on")
    code = first.test_code
    record(released, first, READINGS[code])
    submit(released, first)
    first = AnalyticalTest.objects.get(pk=first.pk)
    assert holding.of(first).late
    with pytest.raises(ValidationError, match="accepts the late start"):
        review(released, first)
