"""The periods of sampling schedules and how each stands on a given day, worked out from the
samples logged and the missed samples recorded; nothing here is stored.

A schedule's periods follow each other from its first day: every so many days or weeks, or
every so many months (a period starting on the 31st ends on the last day of a shorter month,
then starts again on the 31st where there is one). A schedule in days skips the periods that
would start on a day of the week it does not sample. Days are the deployment's local days.

One sample is due in each period: any sample of the point logged in the schedule's occupancy
and taken on a day of the period meets it. A period is upcoming before its first day, due from
its first day until a sample meets it, met once one does, and missed once it ended with none,
until someone records why (explained). A schedule that ends stops making periods due: only the
periods that ended by the day it ended count, so the period under way when it ended is neither
due nor missed. A sample logged later for a period already explained still meets it.
"""

from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from django.contrib.postgres.fields import ArrayField
from django.db.models import BigIntegerField, BooleanField, CharField, F, Func, Min, Value
from django.db.models.functions import TruncDate
from django.utils import timezone

from stability.models import add_months

from .models import Missed, Sample, Schedule

UPCOMING, DUE, MET, MISSED, EXPLAINED = "upcoming", "due", "met", "missed", "explained"
STATE_LABELS = {
    UPCOMING: "Upcoming",
    DUE: "Due",
    MET: "Sampled",
    MISSED: "Missed",
    EXPLAINED: "Missed, reason recorded",
}
UNIT_WORDS = {"day": ("day", "days"), "week": ("week", "weeks"), "month": ("month", "months")}
WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


@dataclass(frozen=True)
class Period:
    start: date
    end: date  # the first day after it
    state: str
    sample_id: int | None = None
    missed: Missed | None = None

    @property
    def last(self):
        return self.end - timedelta(days=1)

    @property
    def label(self):
        if self.end - self.start == timedelta(days=1):
            return self.start.isoformat()
        return f"{self.start.isoformat()} to {self.last.isoformat()}"

    @property
    def state_label(self):
        return STATE_LABELS[self.state]


@dataclass
class Standing:
    """How one schedule stands on ``today``: the period under way (None between periods, before
    the first or once ended), the next period still to come, and the missed periods whose
    reason is not recorded yet."""

    schedule: Schedule
    current: Period | None = None
    following: Period | None = None
    unexplained: list = field(default_factory=list)

    @property
    def due(self):
        return self.current is not None and self.current.state == DUE

    @property
    def next_due(self):
        """The period whose sample is awaited next: the one under way if still due, else the
        next one to come."""
        if self.due:
            return self.current
        return self.following


def frequency_text(schedule):
    one, many = UNIT_WORDS[schedule.unit]
    text = f"Every {one}" if schedule.every == 1 else f"Every {schedule.every} {many}"
    if schedule.unit == Schedule.Unit.DAY and schedule.weekdays != "1234567":
        days = ", ".join(WEEKDAY_NAMES[int(d) - 1] for d in schedule.weekdays)
        text += f" ({days})"
    return text


def end_day(schedule):
    """The local day a schedule ended, or None while it is in use."""
    return timezone.localdate(schedule.ended_at) if schedule.ended_at else None


def periods(schedule, until):
    """(start, end) of the schedule's periods that start before ``until``, in order, skipping
    those of a schedule in days that would start on a day of the week it does not sample."""
    start, every, step = schedule.starts_on, schedule.every, 0
    while True:
        if schedule.unit == Schedule.Unit.MONTH:
            first = add_months(start, step * every)
            following = add_months(start, (step + 1) * every)
        else:
            length = every * (7 if schedule.unit == Schedule.Unit.WEEK else 1)
            first = start + timedelta(days=step * length)
            following = first + timedelta(days=length)
        if first >= until:
            return
        if schedule.unit != Schedule.Unit.DAY or str(first.isoweekday()) in schedule.weekdays:
            yield first, following
        step += 1


def array(values, base):
    """``values`` as one PostgreSQL array parameter of ``base`` (a field instance), so that the
    SQL stays the same size however many values there are."""
    return Value(list(values), output_field=ArrayField(base))


def any_of(field, values, base):
    """A condition that ``field`` is one of ``values`` (``field = ANY(array)``): one parameter,
    where ``__in`` writes one per value."""
    return Func(
        F(field),
        array(values, base),
        arg_joiner=" = ANY(",
        template="%(expressions)s)",
        output_field=BooleanField(),
    )


def _local_start(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def _sampled_days(schedules):
    """{(point id, occupancy): sorted [(local day, sample id)]} of the samples that can meet a
    period of ``schedules``: one row for each point, state and day, read in the database."""
    if not schedules:
        return {}
    earliest = min(s.starts_on for s in schedules)
    rows = (
        Sample.objects.filter(
            any_of("point_id", {s.point_id for s in schedules}, BigIntegerField()),
            any_of("occupancy", {s.occupancy for s in schedules}, CharField()),
            taken_at__gte=_local_start(earliest),
        )
        # The deployment's local day (the current time zone), as the periods count days.
        .annotate(day=TruncDate("taken_at"))
        .values_list("point_id", "occupancy", "day")
        .annotate(first=Min("pk"))
        .order_by()
    )
    found = defaultdict(list)
    for point_id, occupancy, day, pk in rows:
        found[point_id, occupancy].append((day, pk))
    for days in found.values():
        days.sort()
    return found


def _missed(schedules):
    found = defaultdict(dict)
    if not schedules:
        return found
    ids = any_of("schedule_id", [s.pk for s in schedules], BigIntegerField())
    for missed in Missed.objects.filter(ids).select_related("recorded_by"):
        found[missed.schedule_id][missed.period_start] = missed
    return found


def _sample_in(days, start, end):
    index = bisect_left(days, (start, 0))
    if index < len(days) and days[index][0] < end:
        return days[index][1]
    return None


def _walk(schedule, today, sampled, missed):
    """(periods started by ``today``, oldest first, with how each stands; the next period to
    come, or None once ended). An ended schedule keeps only the periods that ended by its end
    day."""
    days = sampled.get((schedule.point_id, schedule.occupancy), [])
    explained = missed.get(schedule.pk, {})
    stop = end_day(schedule)
    found = []
    # Far enough for the next start of any schedule: 366 days, skipping weekdays, or 24 months.
    for start, end in periods(schedule, today + timedelta(days=3000)):
        if stop is not None and end > stop:
            return found, None
        if start > today:
            return found, Period(start, end, UPCOMING)
        sample_id = _sample_in(days, start, end)
        record = explained.get(start)
        if sample_id is not None:
            state = MET
        elif end > today:
            state = DUE
        else:
            state = EXPLAINED if record else MISSED
        found.append(Period(start, end, state, sample_id, record))
    return found, None


def history(schedule, today):
    """Every period of ``schedule`` that has started by ``today`` (and, once ended, only those
    that ended by its end day), oldest first, with how it stands."""
    return _walk(schedule, today, _sampled_days([schedule]), _missed([schedule]))[0]


def standings(schedules, today):
    """{schedule id: Standing} of ``schedules`` on ``today``, read in two queries."""
    schedules = list(schedules)
    sampled = _sampled_days(schedules)
    missed = _missed(schedules)
    result = {}
    for schedule in schedules:
        found, following = _walk(schedule, today, sampled, missed)
        standing = Standing(
            schedule,
            following=following,
            unexplained=[p for p in found if p.state == MISSED],
        )
        if found and found[-1].end > today:
            standing.current = found[-1]
        result[schedule.pk] = standing
    return result


def standing(schedule, today):
    return standings([schedule], today)[schedule.pk]


def missed_periods(schedule, today):
    """The periods of ``schedule`` that ended with no sample and no reason recorded yet."""
    return [p for p in history(schedule, today) if p.state == MISSED]
