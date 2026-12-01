"""Sampling schedules: their periods, how each period stands, who adds and ends a schedule, the
reasons recorded for missed samples, the database guards and the reminders. Synthetic data."""

from datetime import date, timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone

from core.models import AuditEvent
from monitoring import schedules as plan
from monitoring import services
from monitoring.models import EVERY_DAY, Missed, Schedule
from planning import reminders

from .conftest import log, make_point

pytestmark = pytest.mark.django_db(transaction=True)

DAILY = {
    "occupancy": "in_operation",
    "every": 1,
    "unit": "day",
    "weekdays": EVERY_DAY,
    "basis": "Synthetic sampling plan SP-01, table 2",
}


def add(people, point, who="author", **values):
    data = {**DAILY, "starts_on": timezone.localdate(), **values}
    return services.create_schedule(
        actor=people[who], point=point, reason="Synthetic monitoring programme", **data
    )


def backdated(people, point, days, **values):
    """A schedule whose first day is ``days`` ago: the service only starts schedules today or
    later, so the row is written directly (the database guard allows a new row in use)."""
    data = {**DAILY, **values}
    return Schedule.objects.create(
        point=point,
        created_by=people["author"],
        starts_on=timezone.localdate() - timedelta(days=days),
        **data,
    )


def states(periods):
    return [(p.start, p.state) for p in periods]


# Periods -------------------------------------------------------------------------------------


def unsaved(**values):
    data = {**DAILY, "starts_on": date(2027, 1, 4), **values}  # a Monday
    return Schedule(**data)


def test_weekly_periods_follow_each_other_from_the_first_day():
    found = list(plan.periods(unsaved(unit="week", every=2), date(2027, 2, 1)))
    assert found == [
        (date(2027, 1, 4), date(2027, 1, 18)),
        (date(2027, 1, 18), date(2027, 2, 1)),
    ]


def test_monthly_periods_end_on_the_last_day_of_a_shorter_month_and_keep_the_first_day():
    schedule = unsaved(unit="month", every=1, starts_on=date(2027, 1, 31))
    found = list(plan.periods(schedule, date(2027, 5, 1)))
    assert found == [
        (date(2027, 1, 31), date(2027, 2, 28)),
        (date(2027, 2, 28), date(2027, 3, 31)),
        (date(2027, 3, 31), date(2027, 4, 30)),
        (date(2027, 4, 30), date(2027, 5, 31)),
    ]


def test_a_schedule_in_days_skips_the_days_of_the_week_it_does_not_sample():
    weekdays = unsaved(weekdays="12345")
    starts = [start for start, _ in plan.periods(weekdays, date(2027, 1, 18))]
    assert [d.isoweekday() for d in starts] == [1, 2, 3, 4, 5, 1, 2, 3, 4, 5]
    assert all(end - start == timedelta(days=1) for start, end in plan.periods(weekdays, starts[3]))


def test_frequency_text_names_the_unit_and_the_days_sampled():
    assert plan.frequency_text(unsaved()) == "Every day"
    assert plan.frequency_text(unsaved(unit="week", every=2)) == "Every 2 weeks"
    assert plan.frequency_text(unsaved(unit="month", every=1)) == "Every month"
    assert plan.frequency_text(unsaved(weekdays="135")) == "Every day (Mon, Wed, Fri)"


# Adding and ending ---------------------------------------------------------------------------


def test_quality_adds_a_schedule_and_the_audit_trail_records_it(people):
    point, _ = make_point(people)
    schedule = add(people, point, unit="week", weekdays="135")
    assert schedule.revision == 1
    assert schedule.weekdays == EVERY_DAY  # days of the week apply to schedules in days only
    event = AuditEvent.objects.get(action="monitoring_schedule.created")
    assert event.actor == people["author"]
    assert event.object_id == str(schedule.pk)
    assert event.reason == "Synthetic monitoring programme"


@pytest.mark.parametrize("who", ["analyst", "reviewer", "admin", "auditor"])
def test_only_quality_adds_a_schedule(people, who):
    point, _ = make_point(people)
    with pytest.raises(PermissionDenied):
        add(people, point, who=who)
    assert not Schedule.objects.exists()


@pytest.mark.parametrize(
    ("values", "field"),
    [
        ({"every": 0}, "every"),
        ({"every": 367}, "every"),
        ({"unit": "week", "every": 53}, "every"),
        ({"unit": "month", "every": 25}, "every"),
        ({"unit": "fortnight"}, "unit"),
        ({"occupancy": "sometimes"}, "occupancy"),
        ({"weekdays": "8"}, "weekdays"),
        ({"basis": "  "}, "basis"),
    ],
)
def test_a_schedule_states_a_valid_frequency(people, values, field):
    point, _ = make_point(people)
    with pytest.raises(ValidationError) as refused:
        add(people, point, **values)
    assert field in refused.value.message_dict


def test_a_schedule_in_days_starts_its_periods_on_a_day_it_samples(people):
    point, _ = make_point(people)
    today = timezone.localdate()
    other = str(today.isoweekday() % 7 + 1)
    with pytest.raises(ValidationError) as refused:
        add(people, point, every=7, weekdays=other)
    assert "weekdays" in refused.value.message_dict
    with pytest.raises(ValidationError):
        add(people, point, weekdays="")
    add(people, point, every=7, weekdays=str(today.isoweekday()))


def test_a_schedule_starts_today_or_later(people):
    point, _ = make_point(people)
    with pytest.raises(ValidationError) as refused:
        add(people, point, starts_on=timezone.localdate() - timedelta(days=1))
    assert "starts_on" in refused.value.message_dict
    add(people, point, starts_on=timezone.localdate() + timedelta(days=7))


def test_a_schedule_needs_a_reason(people):
    point, _ = make_point(people)
    with pytest.raises(ValidationError):
        services.create_schedule(
            actor=people["author"],
            point=point,
            reason=" ",
            starts_on=timezone.localdate(),
            **DAILY,
        )


def test_a_schedule_needs_limits_that_judge_its_samples(people):
    unapproved, _ = make_point(people, code="SYN-DRAFT", approved=False)
    with pytest.raises(ValidationError, match="no approved limits"):
        add(people, unapproved)
    at_rest_only, _ = make_point(people, code="SYN-REST", lines=[{"occupancy": "at_rest"}])
    with pytest.raises(ValidationError) as refused:
        add(people, at_rest_only)
    assert "occupancy" in refused.value.message_dict
    add(people, at_rest_only, occupancy="at_rest")


def test_one_schedule_in_use_for_each_point_and_state(people):
    point, _ = make_point(people)
    add(people, point)
    with pytest.raises(ValidationError) as refused:
        add(people, point, unit="week")
    assert "occupancy" in refused.value.message_dict
    add(people, point, occupancy="at_rest", unit="week")
    assert point.schedules.count() == 2


def test_a_retired_point_takes_no_schedule_and_retiring_one_ends_its_schedules(people):
    point, _ = make_point(people)
    schedule = add(people, point)
    point.refresh_from_db()
    services.retire_point(
        actor=people["author"],
        point=point,
        expected_revision=point.revision,
        reason="Synthetic room decommissioned",
    )
    schedule.refresh_from_db()
    assert schedule.ended_at is not None
    assert schedule.ended_by == people["author"]
    assert schedule.end_reason == "The point was retired: Synthetic room decommissioned"
    assert schedule.revision == 2
    assert AuditEvent.objects.filter(action="monitoring_schedule.ended").count() == 1
    with pytest.raises(ValidationError, match="retired"):
        add(people, point)


def test_quality_ends_a_schedule_once_with_the_revision_shown(people):
    point, _ = make_point(people)
    schedule = add(people, point)
    with pytest.raises(PermissionDenied):
        services.end_schedule(
            actor=people["analyst"], schedule=schedule, expected_revision=1, reason="Synthetic"
        )
    with pytest.raises(ValidationError, match="Reload"):
        services.end_schedule(
            actor=people["author"], schedule=schedule, expected_revision=7, reason="Synthetic"
        )
    services.end_schedule(
        actor=people["author"],
        schedule=schedule,
        expected_revision=1,
        reason="Synthetic change of frequency",
    )
    with pytest.raises(ValidationError, match="already ended"):
        services.end_schedule(
            actor=people["author"], schedule=schedule, expected_revision=2, reason="Synthetic"
        )
    # Its state is free for a new schedule.
    add(people, point, unit="week")


# How periods stand ---------------------------------------------------------------------------


def test_a_sample_in_the_schedules_state_meets_its_period_and_another_state_does_not(people):
    point, _ = make_point(people)
    schedule = add(people, point)
    today = timezone.localdate()
    assert plan.standing(schedule, today).due
    log(people, point, occupancy="at_rest")
    assert plan.standing(schedule, today).due
    sample = log(people, point, occupancy="in_operation")
    found = plan.standing(schedule, today)
    assert not found.due
    assert found.current.state == plan.MET
    assert found.current.sample_id == sample.pk
    assert found.following.start == today + timedelta(days=1)


def test_periods_that_end_with_no_sample_are_missed_until_a_reason_is_recorded(people):
    point, _ = make_point(people)
    schedule = add(people, point)
    today = timezone.localdate()
    log(people, point)
    later = today + timedelta(days=3)
    assert states(plan.history(schedule, later)) == [
        (today, plan.MET),
        (today + timedelta(days=1), plan.MISSED),
        (today + timedelta(days=2), plan.MISSED),
        (later, plan.DUE),
    ]
    Missed.objects.create(
        schedule=schedule,
        period_start=today + timedelta(days=1),
        reason="Synthetic: no production",
        recorded_by=people["analyst"],
    )
    found = plan.standing(schedule, later)
    assert [p.start for p in found.unexplained] == [today + timedelta(days=2)]
    assert plan.history(schedule, later)[1].state == plan.EXPLAINED


def test_ending_a_schedule_ends_the_period_under_way_but_keeps_earlier_missed_ones(people):
    point, _ = make_point(people)
    weekly = add(people, point, unit="week")
    services.end_schedule(
        actor=people["author"], schedule=weekly, expected_revision=1, reason="Synthetic"
    )
    weekly.refresh_from_db()
    later = timezone.localdate() + timedelta(days=30)
    assert plan.history(weekly, later) == []
    found = plan.standing(weekly, later)
    assert found.current is None and found.following is None and not found.unexplained

    old = backdated(people, point, 3, occupancy="at_rest")
    services.end_schedule(actor=people["author"], schedule=old, expected_revision=1, reason="S")
    old.refresh_from_db()
    found = plan.standing(old, later)
    assert [p.start for p in found.unexplained] == [
        timezone.localdate() - timedelta(days=d) for d in (3, 2, 1)
    ]


def test_no_period_is_due_on_a_day_the_schedule_does_not_sample(people):
    point, _ = make_point(people)
    today = timezone.localdate()
    others = "".join(str(d) for d in range(1, 8) if d != today.isoweekday())
    schedule = add(people, point, weekdays=others)
    found = plan.standing(schedule, today)
    assert found.current is None and not found.due
    assert found.following.start == today + timedelta(days=1)


# Missed samples ------------------------------------------------------------------------------


def test_an_analyst_records_why_samples_were_missed(people):
    point, _ = make_point(people)
    schedule = backdated(people, point, 3)
    today = timezone.localdate()
    starts = [today - timedelta(days=3), today - timedelta(days=2)]
    created = services.record_missed(
        actor=people["analyst"],
        schedule=schedule,
        periods=starts,
        reason="Synthetic: no production on those days",
        quality_reference="DEV-SYN-1",
    )
    assert [m.period_start for m in created] == starts
    assert {m.recorded_by for m in created} == {people["analyst"]}
    events = AuditEvent.objects.filter(action="monitoring_missed_sample.recorded")
    assert events.count() == 2
    assert {e.after["quality_reference"] for e in events} == {"DEV-SYN-1"}
    assert [p.start for p in plan.missed_periods(schedule, today)] == [today - timedelta(days=1)]
    # Quality records one too.
    services.record_missed(
        actor=people["author"],
        schedule=schedule,
        periods=[today - timedelta(days=1)],
        reason="Synthetic sampler fault",
    )
    assert plan.missed_periods(schedule, today) == []


def test_a_reason_is_recorded_only_for_a_period_missed_without_one(people):
    point, _ = make_point(people)
    schedule = backdated(people, point, 2)
    today = timezone.localdate()

    def record(*starts, who="analyst", reason="Synthetic"):
        return services.record_missed(
            actor=people[who], schedule=schedule, periods=list(starts), reason=reason
        )

    with pytest.raises(PermissionDenied):
        record(today - timedelta(days=2), who="reviewer")
    with pytest.raises(ValidationError):
        record(today - timedelta(days=2), reason=" ")
    with pytest.raises(ValidationError):
        record()
    with pytest.raises(ValidationError, match="No longer missed"):
        record(today)  # under way, not missed
    with pytest.raises(ValidationError, match="No longer missed"):
        record(today - timedelta(days=9))  # before the first day
    record(today - timedelta(days=2))
    with pytest.raises(ValidationError, match="No longer missed"):
        record(today - timedelta(days=2))
    assert Missed.objects.count() == 1


# Database guards -----------------------------------------------------------------------------


def test_the_database_keeps_schedules_and_missed_samples(people):
    point, _ = make_point(people)
    schedule = backdated(people, point, 1)
    missed = Missed.objects.create(
        schedule=schedule,
        period_start=schedule.starts_on,
        reason="Synthetic",
        recorded_by=people["analyst"],
    )
    for change in (
        lambda: Schedule.objects.filter(pk=schedule.pk).update(every=2, revision=2),
        lambda: Schedule.objects.filter(pk=schedule.pk).delete(),
        lambda: Missed.objects.filter(pk=missed.pk).update(reason="Changed"),
        lambda: Missed.objects.filter(pk=missed.pk).delete(),
        lambda: Schedule.objects.create(
            point=point,
            created_by=people["author"],
            starts_on=timezone.localdate(),
            revision=2,
            **{**DAILY, "occupancy": "at_rest"},
        ),
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            change()
    # Ending without a new revision is refused too.
    with pytest.raises(DatabaseError), transaction.atomic():
        Schedule.objects.filter(pk=schedule.pk).update(
            ended_at=timezone.now(), ended_by=people["author"], end_reason="Synthetic"
        )


def test_the_database_holds_one_schedule_in_use_for_each_point_and_state(people):
    point, _ = make_point(people)
    backdated(people, point, 1)
    with pytest.raises(IntegrityError), transaction.atomic():
        backdated(people, point, 2)


# Reminders -----------------------------------------------------------------------------------


def sampling(today, within=30):
    return [r for r in reminders.reminders(today, within, "sampling")]


def test_the_reminders_list_samples_due_and_missed_until_their_reason_is_recorded(people):
    point, _ = make_point(people)
    today = timezone.localdate()
    daily = backdated(people, point, 2)
    monthly = add(
        people,
        point,
        occupancy="at_rest",
        unit="month",
        starts_on=today + timedelta(days=10),
    )
    found = sampling(today)
    assert [(r.on, r.status, r.tone) for r in found] == [
        (today - timedelta(days=2), "Missed, no reason recorded", "danger"),
        (today - timedelta(days=1), "Missed, no reason recorded", "danger"),
        (today, "Due today", "warning"),
        (
            today + timedelta(days=10),
            f"Due from {(today + timedelta(days=10)).isoformat()}",
            "neutral",
        ),
    ]
    assert found[0].label == f"{point.code} · {daily.identifier}"
    assert found[-1].href.endswith(f"/schedules/{monthly.pk}/")
    # A window that ends before the monthly period starts leaves it out; missed ones stay.
    assert len(sampling(today, within=7)) == 3
    services.record_missed(
        actor=people["analyst"],
        schedule=daily,
        periods=[today - timedelta(days=2), today - timedelta(days=1)],
        reason="Synthetic",
    )
    log(people, point)
    found = sampling(today, within=7)
    assert [(r.on, r.status) for r in found] == [
        (today + timedelta(days=1), f"Due from {(today + timedelta(days=1)).isoformat()}")
    ]


def test_an_ended_weekly_schedule_keeps_the_weeks_missed_before_it_ended(people):
    point, _ = make_point(people)
    weekly = backdated(people, point, 15, unit="week")
    services.end_schedule(actor=people["author"], schedule=weekly, expected_revision=1, reason="S")
    weekly.refresh_from_db()
    today = timezone.localdate()
    found = plan.standing(weekly, today + timedelta(days=60))
    assert [(p.start, p.end) for p in found.unexplained] == [
        (today - timedelta(days=15), today - timedelta(days=8)),
        (today - timedelta(days=8), today - timedelta(days=1)),
    ]
    assert found.current is None and found.following is None


@pytest.mark.parametrize("zone", ["Pacific/Kiritimati", "Etc/GMT+12"])
def test_a_sample_meets_the_period_of_its_local_day(people, zone):
    from zoneinfo import ZoneInfo

    point, _ = make_point(people)
    sample = log(people, point)
    with timezone.override(ZoneInfo(zone)):
        schedule = Schedule(point=point, created_by=people["author"], **DAILY)
        schedule.starts_on = timezone.localdate(sample.taken_at) - timedelta(days=1)
        days = plan._sampled_days([schedule])[point.pk, "in_operation"]
        assert days == [(timezone.localdate(sample.taken_at), sample.pk)]
