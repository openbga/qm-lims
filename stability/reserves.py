"""Where a reserve sample is, how much is left and when its visual examination is due.

Read helpers shared by the services, which call them under the reserve's lock, and by the pages.
A reserve is where its latest move took it, or where it was placed when it was retained; what is
left is what was retained less every withdrawal. A reserve examined yearly is due twelve months
after its latest examination (a year it was recorded as not examined counts), or after the day it
was retained; a reserve not examined yearly or disposed of is never due.
"""

from datetime import timedelta
from decimal import Decimal

from django.db.models import (
    BigIntegerField,
    DateField,
    DecimalField,
    ExpressionWrapper,
    F,
    Func,
    Max,
    OuterRef,
    Subquery,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import ReserveCustody, ReserveExamination, ReserveSample, add_months

EXAMINATION_MONTHS = 12
# The reserve list's "examination due" filter and the overview count: due within this many days
# or overdue.
EXAMINATION_NOTICE_DAYS = 30


def latest_move(reserve):
    return reserve.custody.filter(kind=ReserveCustody.Kind.MOVED).order_by("-pk").first()


def current_location(reserve):
    """The StorageLocation the reserve is in, or None when it was recorded with its place as text
    and never moved."""
    move = latest_move(reserve)
    if move is not None:
        return move.to_location
    return reserve.location


def place(reserve):
    """Where the reserve is, in words: the location's code and name, or the text recorded."""
    location = current_location(reserve)
    return location.label if location is not None else reserve.storage_location


def withdrawn(reserve):
    total = reserve.custody.filter(kind=ReserveCustody.Kind.WITHDRAWN).aggregate(
        total=Sum("quantity")
    )["total"]
    return total or Decimal(0)


def remaining(reserve):
    return reserve.quantity - withdrawn(reserve)


def meets_minimum(reserve, left=None):
    """Whether what is left is at least the minimum multiple of one test set."""
    left = remaining(reserve) if left is None else left
    return left >= reserve.minimum_multiple * reserve.test_quantity


def next_examination(reserve, latest=None):
    """The day the reserve's next visual examination is due, or None when it is never due.
    ``latest``: the day of its latest examination, when the caller has read it."""
    if reserve.examination != ReserveSample.Examination.YEARLY or not reserve.retained:
        return None
    if latest is None:
        latest = reserve.examinations.aggregate(day=Max("examined_on"))["day"]
    return add_months(latest or reserve.retained_on, EXAMINATION_MONTHS)


def with_custody(queryset):
    """Annotate reserves with ``current_location_id``, ``withdrawn_total``, ``left`` and
    ``last_examined`` so that lists filter and sort on them in the database."""
    moves = ReserveCustody.objects.filter(
        reserve=OuterRef("pk"), kind=ReserveCustody.Kind.MOVED
    ).order_by("-pk")
    withdrawals = (
        ReserveCustody.objects.filter(reserve=OuterRef("pk"), kind=ReserveCustody.Kind.WITHDRAWN)
        .order_by()
        .values("reserve")
        .annotate(total=Sum("quantity"))
        .values("total")
    )
    examined = (
        ReserveExamination.objects.filter(reserve=OuterRef("pk"))
        .order_by()
        .values("reserve")
        .annotate(day=Max("examined_on"))
        .values("day")
    )
    amount = DecimalField(max_digits=14, decimal_places=4)
    return queryset.annotate(
        current_location_id=Coalesce(
            Subquery(moves.values("to_location_id")[:1]),
            F("location_id"),
            output_field=BigIntegerField(),
        ),
        withdrawn_total=Coalesce(Subquery(withdrawals, output_field=amount), Value(Decimal(0))),
        left=ExpressionWrapper(F("quantity") - F("withdrawn_total"), output_field=amount),
        last_examined=Subquery(examined),
    )


def held_at(location, queryset=None):
    """The retained reserves whose current location is ``location``."""
    queryset = ReserveSample.objects.all() if queryset is None else queryset
    return with_custody(queryset.filter(state=ReserveSample.State.RETAINED)).filter(
        current_location_id=location.pk
    )


class _AddMonths(Func):
    """A date plus whole months in PostgreSQL, which clamps the day to the target month's length
    as ``add_months`` does (2028-02-29 plus 12 months is 2029-02-28)."""

    template = "((%(expressions)s) + make_interval(months => %(months)s))::date"
    output_field = DateField()

    def __init__(self, expression, months):
        super().__init__(expression, months=int(months))


def examination_due(queryset, today=None):
    """The retained reserves examined yearly whose examination is due within
    ``EXAMINATION_NOTICE_DAYS`` days or overdue, found in the database."""
    today = today or timezone.localdate()
    horizon = today + timedelta(days=EXAMINATION_NOTICE_DAYS)
    due = (
        with_custody(
            ReserveSample.objects.filter(
                state=ReserveSample.State.RETAINED, examination=ReserveSample.Examination.YEARLY
            )
        )
        .annotate(
            examination_due_on=_AddMonths(
                Coalesce("last_examined", "retained_on"), EXAMINATION_MONTHS
            )
        )
        .filter(examination_due_on__lte=horizon)
    )
    return queryset.filter(pk__in=due.values("pk"))
