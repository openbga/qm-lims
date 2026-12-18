"""Turnaround and right-first-time figures of the tests reviewed in a period. Read-only: the
figures are derived from the records the testing keeps (the review signature, the audited
returns, the corrected readings and the repeats), so they need no table of their own and can
never disagree with the record.

Except in labelled demo history, a test counts on the local day its review was signed. Its
turnaround is the number of calendar days from the local day it was assigned to that day, and
it is on time when it was reviewed on or before its due date (the planner's date, else the
turnaround target in force when it was assigned, ``services.with_due``). It is right first time
when it was never returned for correction, none of its readings was corrected, and it is neither
a repeat of an earlier test (a retest, resample, rerun after a QC failure or repeat of a test
not completed) nor followed by one. A repeat under replaced requirements is new work under new
requirements, not a repeat of failed work, so it counts neither way.
"""

from datetime import datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.contrib.postgres.expressions import ArraySubquery
from django.db.models import (
    Aggregate,
    BigIntegerField,
    BooleanField,
    Case,
    CharField,
    Count,
    DateField,
    DecimalField,
    Exists,
    F,
    Func,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
    Value,
    When,
)
from django.db.models.fields.json import KT
from django.db.models.functions import Cast, Coalesce, NullIf, Round, TruncDate, TruncMonth
from django.utils import timezone

from analytical.models import AnalyticalTest, Investigation, Observation
from core.models import AuditEvent, ElectronicSignature
from quality.models import Lot, LotReceipt, LotState

from .models import Work
from .services import WORK_SUBJECT, with_due

TEST_TYPE = AnalyticalTest._meta.label_lower
DEMO_REVIEW_ACTION = "demo.review_days"
REVIEWED = "reviewed"  # the meaning of the review signature (analytical.services.review_test)
RETURNED = "test.returned"  # the audit action of a return for correction
Kind = AnalyticalTest.Kind
REPEAT_KINDS = (Kind.RETEST, Kind.RESAMPLE, Kind.RERUN, Kind.REPEAT)
MAX_PERIOD_DAYS = 366
DEFAULT_PERIOD_DAYS = 30

ON_TIME, LATE, NO_DUE = "on_time", "late", "no_due"
TIMELINESS = [(ON_TIME, "On time"), (LATE, "Late"), (NO_DUE, "No due date")]
FIRST_TIME, NOT_FIRST_TIME = "yes", "no"
RETURNED_KEY, CORRECTED_KEY, REPEAT_KEY = "returned", "corrected", "repeat"
FIRST_TIME_CHOICES = [
    (FIRST_TIME, "Right first time"),
    (NOT_FIRST_TIME, "Not right first time"),
    (RETURNED_KEY, "Returned for correction"),
    (CORRECTED_KEY, "A reading corrected"),
    (REPEAT_KEY, "A repeat, or repeated"),
]

RESULTS = [
    ("oos", "Out of specification"),
    ("invalidated", "Invalidated after investigation"),
]

GROUPS = [
    ("work", "Kind of work"),
    ("material", "Material"),
    ("method", "Method"),
    ("analyst", "Analyst"),
    ("month", "Month reviewed"),
]


class DaysBetween(Func):
    """PostgreSQL ``date - date``: the whole number of days between two dates."""

    arg_joiner = " - "
    template = "(%(expressions)s)"
    output_field = IntegerField()


def _pk_text():
    return Cast(OuterRef("pk"), CharField())


def _reviews():
    """Review signatures of tests, reached through their audit events (indexed by record)."""
    return ElectronicSignature.objects.filter(meaning=REVIEWED, audit_event__object_type=TEST_TYPE)


def _count(queryset):
    return Coalesce(
        Subquery(
            queryset.order_by().values(group=Value(1)).annotate(n=Count("pk")).values("n")[:1],
            output_field=IntegerField(),
        ),
        0,
    )


def period_bounds(start, end):
    """The aware datetimes of the local days ``start`` to ``end`` inclusive: [from, until)."""
    zone = timezone.get_current_timezone()
    return (
        timezone.make_aware(datetime.combine(start, time.min), zone),
        timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), zone),
    )


def default_period(today):
    return today - timedelta(days=DEFAULT_PERIOD_DAYS - 1), today


def _review_calendar(start, end):
    """Restrict the cohort before looking up each signature. A demonstration marker
    moves a signed review to its scenario day, never into both periods. The planner
    and test record keep their real dates.
    """
    since, until = period_bounds(start, end)
    reviews = _reviews().filter(signed_at__gte=since, signed_at__lt=until)
    ids = reviews.order_by().values(test_id=Cast("audit_event__object_id", BigIntegerField()))
    # Only the actual reviewer can mark an already signed test. A marker
    # recorded before review cannot move a later signature into a past period.
    reviewed = _reviews().filter(
        audit_event__object_id=OuterRef("object_id"),
        signer_id=OuterRef("actor_id"),
        signed_at__lte=OuterRef("occurred_at"),
    )
    markers = AuditEvent.objects.filter(
        Exists(reviewed), object_type=TEST_TYPE, action=DEMO_REVIEW_ACTION
    )
    zone = timezone.get_current_timezone()
    signature = Subquery(
        _reviews()
        .filter(audit_event__object_id=_pk_text())
        .order_by("signed_at")
        .values("signed_at")[:1]
    )
    if not markers.exists():
        return with_due(AnalyticalTest.objects.filter(pk__in=Subquery(ids))).annotate(
            reviewed_at=signature,
            demo_review_on=Value(None, output_field=DateField()),
            reviewed_on=TruncDate("reviewed_at", tzinfo=zone),
        )

    dated = markers.annotate(day=Cast(KT("after__reviewed"), DateField()))
    scenario_ids = (
        dated.filter(day__range=(start, end))
        .order_by()
        .values(test_id=Cast("object_id", BigIntegerField()))
    )
    candidates = AnalyticalTest.objects.filter(pk__in=Subquery(ids.union(scenario_ids, all=True)))
    marker = markers.filter(object_id=_pk_text())

    def day(field):
        return Subquery(marker.values(value=Cast(KT(f"after__{field}"), DateField()))[:1])

    # The actual review may be outside this window. Always require the signature,
    # and count marked tests only on their scenario date.
    return (
        with_due(candidates)
        .annotate(
            reviewed_at=signature,
            demo_review_on=day("reviewed"),
            assigned_on=Coalesce(day("assigned"), F("assigned_on")),
            due=Coalesce(day("due"), F("due")),
            reviewed_on=Coalesce("demo_review_on", TruncDate("reviewed_at", tzinfo=zone)),
        )
        .filter(reviewed_at__isnull=False, reviewed_on__range=(start, end))
    )


def reviewed_tests(start, end):
    """Tests with a signed review counted on a local day from ``start`` to ``end``, annotated
    with what the figures count: ``reviewed_at``, ``reviewed_on``, ``assigned_on``, ``due``,
    ``turnaround`` (days), ``timeliness``, ``returns``, ``corrections``, ``is_repeat``,
    ``repeated``, ``invalidated`` (an investigation of its result concluded that it was invalid),
    ``first_time``, ``work``, ``material``, ``method`` and ``month``."""
    tests = _review_calendar(start, end).select_related(
        "lot",
        "sample",
        "pull__study__lot",
        "pull__timepoint__condition",
        "reassessment__lot",
        "cleaning_sample__verification__version__plan",
        "submitted_by",
        "plan",
    )
    tests = tests.annotate(
        month=TruncMonth("reviewed_on"),
        turnaround=DaysBetween(F("reviewed_on"), F("assigned_on")),
        timeliness=Case(
            When(due__isnull=True, then=Value(NO_DUE)),
            When(reviewed_on__lte=F("due"), then=Value(ON_TIME)),
            default=Value(LATE),
        ),
        returns=_count(
            AuditEvent.objects.filter(object_type=TEST_TYPE, object_id=_pk_text(), action=RETURNED)
        ),
        corrections=_count(
            Observation.objects.filter(test=OuterRef("pk"), supersedes__isnull=False)
        ),
        is_repeat=Case(
            When(kind__in=REPEAT_KINDS, then=Value(True)),
            default=Value(False),
            output_field=BooleanField(),
        ),
        repeated=Exists(
            AnalyticalTest.objects.filter(parent=OuterRef("pk"), kind__in=REPEAT_KINDS)
        ),
        invalidated=Exists(
            Investigation.objects.filter(
                test=OuterRef("pk"), outcome=Investigation.Outcome.INVALIDATED
            )
        ),
        work=Case(
            *(When(subject, then=Value(work.value)) for work, subject in WORK_SUBJECT.items()),
            output_field=CharField(),
        ),
        material=Coalesce(
            "lot__material", "pull__study__lot__material", "reassessment__lot__material"
        ),
        method=KT("requirement__method__code"),
    )
    return tests.annotate(
        first_time=Case(
            When(Q(returns=0, corrections=0, is_repeat=False, repeated=False), then=Value(True)),
            default=Value(False),
            output_field=BooleanField(),
        )
    )


def first_time_filter(tests, key):
    match key:
        case "yes":
            return tests.filter(first_time=True)
        case "no":
            return tests.filter(first_time=False)
        case "returned":
            return tests.filter(returns__gt=0)
        case "corrected":
            return tests.filter(corrections__gt=0)
        case "repeat":
            return tests.filter(Q(is_repeat=True) | Q(repeated=True))
    return tests


def filter_reviewed(tests, data):
    """The Reviewed tests list's filters (the figures' links set the same keys)."""
    if data.get("work"):
        tests = tests.filter(WORK_SUBJECT[data["work"]])
    if data.get("material"):
        tests = tests.filter(material=data["material"])
    if data.get("method"):
        tests = tests.filter(method=data["method"])
    match data.get("analyst"):
        case "" | None:
            pass
        case "none":
            tests = tests.filter(submitted_by__isnull=True)
        case analyst:
            tests = tests.filter(submitted_by_id=int(analyst))
    if data.get("timeliness"):
        tests = tests.filter(timeliness=data["timeliness"])
    if data.get("first_time"):
        tests = first_time_filter(tests, data["first_time"])
    match data.get("result"):
        case "oos":
            tests = tests.filter(conforms=False)
        case "invalidated":
            tests = tests.filter(invalidated=True)
    return tests


# What one row of the figures reads of each test (reviewed_tests annotations).
MEASURED = (
    "demo_review_on",
    "turnaround",
    "timeliness",
    "first_time",
    "returns",
    "corrections",
    "is_repeat",
    "repeated",
    "conforms",
    "invalidated",
)

GROUP_FIELD = {
    "work": "work",
    "material": "material",
    "method": "method",
    "analyst": "submitted_by",
    "month": "month",
}


def median(days):
    """The median of sorted whole days, halfway between the two middle ones for an even count,
    exactly (Decimal to one place); None for no days."""
    n = len(days)
    if not n:
        return None
    middle = Decimal(days[n // 2]) if n % 2 else (Decimal(days[n // 2 - 1]) + days[n // 2]) / 2
    return middle.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def ninth_decile(days):
    """The fewest days that at least nine in ten of the sorted ``days`` did not exceed."""
    if not days:
        return None
    return days[-(-9 * len(days) // 10) - 1]


def measure(rows):
    """The figures of rows of MEASURED values (dicts)."""
    days = sorted(row["turnaround"] for row in rows)
    count = {
        "reviewed": len(rows),
        "on_time": 0,
        "late": 0,
        "no_due": 0,
        "first_time": 0,
        "returned": 0,
        "corrected": 0,
        "repeat": 0,
        "oos": 0,
        "invalidated": 0,
    }
    for row in rows:
        count[row["timeliness"]] += 1
        count["first_time"] += row["first_time"]
        count["returned"] += row["returns"] > 0
        count["corrected"] += row["corrections"] > 0
        count["repeat"] += row["is_repeat"] or row["repeated"]
        count["oos"] += row["conforms"] is False
        count["invalidated"] += row["invalidated"]
    return {
        **count,
        "has_demo": any(row["demo_review_on"] is not None for row in rows),
        "with_due": count["on_time"] + count["late"],
        "median": median(days),
        "ninth": ninth_decile(days),
    }


def rows_of(tests, group=None):
    """One row of MEASURED values per test (and its ``key`` in ``group``), in one query."""
    extra = {"key": F(GROUP_FIELD[group])} if group else {}
    return list(tests.order_by().values(*MEASURED, **extra))


def grouped(rows, group):
    """[{key, **figures}] for each value of ``key`` in ``rows`` (rows_of with ``group``):
    months in order, anything else most reviewed first."""
    found = {}
    for row in rows:
        found.setdefault(row["key"], []).append(row)
    groups = [{"key": key, **measure(items)} for key, items in found.items()]
    if group == "month":
        return sorted(groups, key=lambda item: item["key"])
    return sorted(groups, key=lambda item: (-item["reviewed"], str(item["key"] or "")))


def totals(tests):
    """The figures of every test in ``tests``."""
    return measure(rows_of(tests))


def by_group(tests, group):
    """[{key, **figures}] for each value of the group (GROUPS)."""
    return grouped(rows_of(tests, group), group)


def share(part, whole):
    """``part`` of ``whole`` as a whole percentage, rounded half up; None without a whole."""
    if not whole:
        return None
    return (Decimal(part) * 100 / Decimal(whole)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def reviewed_on_time_share(totals):
    """The share of reviewed tests that met their due date, among those with a due date."""
    return share(totals["on_time"], totals["with_due"])


WORK_LABELS = dict(Work.choices)


def filter_options(tests):
    """The materials, method codes and analysts (ids) of ``tests``: the choices of the Reviewed
    tests filters, so they stay as short as the period's own work."""
    materials, methods, analysts = set(), set(), set()
    for material, method, analyst in (
        tests.order_by().values_list("material", "method", "submitted_by").distinct()
    ):
        materials.add(material)
        methods.add(method)
        analysts.add(analyst)
    return {
        "material": sorted(m for m in materials if m),
        "method": sorted(m for m in methods if m),
        "analyst": analysts - {None},
    }


# Quality figures use the same calendar and statistics as the reviewed-test figures.
DECISIONS = (
    (LotState.RELEASED, "Released"),
    (LotState.REJECTED, "Rejected"),
)
DECISION_SIGNATURES = ("approved", "rejected")
OOS_OUTCOMES = (
    (Investigation.Outcome.INVALIDATED, "Invalidated"),
    (Investigation.Outcome.CONFIRMED, "Confirmed"),
    ("open", "Under investigation"),
)
DEMO_DAY_ACTION = "demo.figures_day"


def previous_period(start, end):
    """The adjacent period of the same number of inclusive calendar days."""
    previous_end = start - timedelta(days=1)
    return previous_end - (end - start), previous_end


def _dated_evidence(records, evidence, object_field, date_field, start, end):
    """Look up the first event only for IDs with evidence or a scenario day in the period.

    The range limits candidate IDs, never the search for the *first* matching evidence.
    A second submission in this period must not move an old failure into it. Conversely
    a labelled scenario day can bring in a record whose real signature is outside it.
    """
    since, until = period_bounds(start, end)
    in_period = evidence.filter(**{f"{date_field}__gte": since, f"{date_field}__lt": until})
    markers = AuditEvent.objects.filter(
        object_type=records.model._meta.label_lower, action=DEMO_DAY_ACTION
    ).annotate(scenario_day=Cast(KT("after__day"), DateField()))
    # PostgreSQL builds the candidate array once and probes the primary key. An IN
    # subquery can be joined after all the related records on the failing-result list.
    ids = in_period.order_by().values(candidate=Cast(object_field, BigIntegerField()))
    marked = markers.filter(scenario_day__range=(start, end)).order_by()
    ids = ids.union(marked.values(candidate=Cast("object_id", BigIntegerField())), all=True)
    candidates = Func(
        F("pk"),
        ArraySubquery(ids),
        arg_joiner=" = ANY(",
        template="%(expressions)s)",
        output_field=BooleanField(),
    )
    first = evidence.filter(**{object_field: _pk_text()}).values(date_field)[:1]
    marker = markers.filter(object_id=_pk_text()).values("scenario_day")[:1]
    return (
        records.filter(candidates)
        .alias(evidence_at=Subquery(first))
        # Uncorrelated EXISTS runs once, avoiding per-record marker lookups outside the demo.
        .annotate(demo_on=Case(When(Exists(markers), then=Subquery(marker))))
        .filter(evidence_at__isnull=False)
        .annotate(
            figure_on=Coalesce(
                "demo_on", TruncDate("evidence_at", tzinfo=timezone.get_current_timezone())
            )
        )
        .filter(figure_on__range=(start, end))
    )


def decided_lots(start, end):
    """A row per lot whose original signed release or rejection falls in the period."""
    decisions = ElectronicSignature.objects.filter(
        meaning__in=DECISION_SIGNATURES,
        audit_event__object_type=Lot._meta.label_lower,
    ).order_by("signed_at", "pk")
    receipts = LotReceipt.objects.filter(lot=OuterRef("pk"), corrected_by__isnull=True)
    lots = Lot.objects.filter(state__in=(LotState.RELEASED, LotState.REJECTED))
    return _dated_evidence(
        lots, decisions, "audit_event__object_id", "signed_at", start, end
    ).annotate(
        receipt_on=Subquery(receipts.values("received_on")[:1]),
        qc_days=DaysBetween(
            F("figure_on"),
            Coalesce("receipt_on", TruncDate("created_at", tzinfo=timezone.get_current_timezone())),
        ),
    )


def oos_results(start, end):
    """One row per test first submitted as failing in the period, with its outcome now."""
    submissions = AuditEvent.objects.filter(
        object_type=TEST_TYPE,
        action="test.submitted",
        after__conforms=False,
    )
    tests = AnalyticalTest.objects.all()
    return _dated_evidence(tests, submissions, "object_id", "occurred_at", start, end).annotate(
        oos_outcome=Coalesce(
            "triggered_investigation__outcome", "investigation__outcome", Value("")
        ),
    )


class _Rank(Aggregate):
    """Discrete rank of whole days. No interpolation or conversion of durations to floats."""

    template = "PERCENTILE_DISC(%(rank)s) WITHIN GROUP (ORDER BY %(expressions)s %(order)s)"
    output_field = IntegerField()

    def __init__(self, period, *, ninth=False, reverse=False):
        super().__init__(
            "qc_days",
            filter=period,
            rank="0.9" if ninth else "0.5",
            order="DESC" if reverse else "ASC",
        )


def _share(part, whole):
    # Both counts are nonnegative. PostgreSQL rounds numeric halves up and
    # NULLIF leaves an empty denominator without a value, just as share() does.
    percent = Cast(Value(100), DecimalField(max_digits=3, decimal_places=0))
    return Round(part * percent / NullIf(whole, 0))


def _lot_counts(period):
    released = Count("pk", filter=period & Q(state=LotState.RELEASED))
    rejected = Count("pk", filter=period & Q(state=LotState.REJECTED))
    # The middle ranks from opposite ends coincide for odd counts. For even
    # counts they select the two central days. Take their exact mean.
    middle = _Rank(period) + _Rank(period, reverse=True)
    return {
        "decided": Count("pk", filter=period),
        "released": released,
        "rejected": rejected,
        "released_share": _share(released, released + rejected),
        "median": middle * Value(Decimal("0.5")),
        "ninth": _Rank(period, ninth=True),
        "demo_lots": Count("demo_on", filter=period),
    }


def _failure_counts(period):
    invalidated = Count("pk", filter=period & Q(oos_outcome=Investigation.Outcome.INVALIDATED))
    confirmed = Count("pk", filter=period & Q(oos_outcome=Investigation.Outcome.CONFIRMED))
    return {
        "oos": Count("pk", filter=period),
        "invalidated": invalidated,
        "confirmed": confirmed,
        "open": Count("pk", filter=period & Q(oos_outcome="")),
        "invalidated_share": _share(invalidated, invalidated + confirmed),
        "demo_tests": Count("demo_on", filter=period),
    }


def _by_period(records, periods, measures):
    # A date may be in both the selected period and one of its month rows.
    # Filter the aggregates independently while scanning the same evidence.
    columns = {}
    groups = []
    for index, interval in enumerate(periods):
        group = {}
        for key, expression in measures(Q(figure_on__range=interval)).items():
            group[key] = f"{key}_{index}"
            columns[group[key]] = expression
        groups.append(group)
    values = records.aggregate(**columns)
    return [{key: values[name] for key, name in group.items()} for group in groups]


def quality_periods(periods):
    """One aggregate query per cohort for the comparison and up to 13 month rows."""
    first = min(start for start, _ in periods)
    last = max(end for _, end in periods)
    # Project a distinct row per ID first. The outer aggregates can then reuse its
    # local day and outcome across filters without repeating the evidence lookups.
    lots = (
        decided_lots(first, last)
        .order_by()
        .values("pk", "state", "figure_on", "demo_on", "qc_days")
        .distinct()
    )
    failures = (
        oos_results(first, last)
        .order_by()
        .values("pk", "oos_outcome", "figure_on", "demo_on")
        .distinct()
    )
    totals = _by_period(lots, periods, _lot_counts)
    outcomes = _by_period(failures, periods, _failure_counts)
    for summary, counts in zip(totals, outcomes, strict=True):
        summary["has_demo"] = bool(summary.pop("demo_lots") + counts.pop("demo_tests"))
        summary.update(counts)
    return totals


def quality_comparison(start, end):
    """The dashboard needs only the lot and failing-result figures."""
    return tuple(quality_periods([(start, end), previous_period(start, end)]))
