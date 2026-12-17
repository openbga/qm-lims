"""The results a trend chart of release results plots and the alerts they raise, read from the
record (a chart of stability results reads its own in ``trending.studies``, a chart of media
performance in ``trending.media``). Nothing here
writes: a result is plotted, judged and flagged from what testing, sampling and the chart's
approved limits already hold, so the alerts can never disagree with the record.

A chart plots each reviewed test of a lot whose current assignment is the chart's material and
stage, with the chart's test code, a numeric or count result and a reportable value in the
chart's unit, in the order the reviews were signed. A test of a stability pull or of a
reassessment names no lot and is not plotted; neither is an invalidated, superseded or
unfinished test. A reviewed test without a value in the chart's unit (a result below a reporting
limit, a qualitative result, another unit) is listed as not plotted, with the reason.

Each result is judged by the limits version in force when its review was signed (approved at or
before that moment and not yet superseded), together with the results before it. A result that
conforms to its specification and breaks a rule of that version raises an alert; one reviewed
before any version was approved raises none, and one that fails its specification is left to
its out-of-specification investigation. Results are judged as the record stands: when an earlier
result is invalidated, or its lot is assigned to another material, the results after it are
judged again, so an alert can appear or go; a result an evaluation covers keeps what was
evaluated.
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from django.db.models import CharField, Exists, OuterRef, Q, Subquery
from django.db.models.functions import Cast

from analytical.models import AnalyticalTest
from catalog.units import plain
from core.models import ElectronicSignature

from .models import Chart, EvaluationAlert, Limits
from .rules import Judge, broken

TEST_TYPE = AnalyticalTest._meta.label_lower
REVIEWED = "reviewed"  # the meaning of the review signature (analytical.services.review_test)
CHARTED_TYPES = ("numeric", "count")


@dataclass
class Point:
    test: AnalyticalTest
    value: Decimal
    reviewed_at: datetime
    index: int = 0
    limits: Limits | None = None
    rules: list = field(default_factory=list)  # the rules broken under ``limits``
    covered: EvaluationAlert | None = None  # the evaluation that covers its alert

    @property
    def key(self):
        """What names the result among the chart's: its test (``EvaluationAlert.key``)."""
        return self.test.pk

    @property
    def text(self):
        """The result as reported (its reporting precision), else the value exactly."""
        return self.test.reportable_display or plain(self.value)

    @property
    def conforms(self):
        return self.test.conforms is not False

    @property
    def raised(self):
        """Whether the result raises an alert: it broke a rule of the version in force and
        conforms to its specification."""
        return bool(self.rules) and self.conforms

    @property
    def open_alert(self):
        return self.raised and self.covered is None

    @property
    def spec_limits(self):
        requirement = self.test.requirement
        return _decimal(requirement.get("lower_limit")), _decimal(requirement.get("upper_limit"))


@dataclass
class Unplotted:
    test: AnalyticalTest
    reviewed_at: datetime
    reason: str


@dataclass
class Series:
    chart: Chart
    points: list
    unplotted: list
    versions: list  # approved versions, oldest first

    @property
    def alerts(self):
        return [point for point in self.points if point.raised]

    @property
    def open_alerts(self):
        return [point for point in self.points if point.open_alert]

    @property
    def current(self):
        """The approved version in force now, or None."""
        return next((v for v in reversed(self.versions) if v.superseded_at is None), None)


def _decimal(value):
    if value in (None, ""):
        return None
    return Decimal(str(value))


def _review_moment():
    return Subquery(
        ElectronicSignature.objects.filter(
            meaning=REVIEWED,
            audit_event__object_type=TEST_TYPE,
            audit_event__object_id=Cast(OuterRef("pk"), CharField()),
        )
        .order_by("signed_at")
        .values("signed_at")[:1]
    )


def _current_assignments():
    """Each lot's current assignment: the latest, as ``sampling.services.current_assignment``
    reads it (by when it was assigned, then by id)."""
    from sampling.models import LotAssignment

    later = LotAssignment.objects.filter(lot=OuterRef("lot")).filter(
        Q(assigned_at__gt=OuterRef("assigned_at"))
        | Q(assigned_at=OuterRef("assigned_at"), pk__gt=OuterRef("pk"))
    )
    return LotAssignment.objects.filter(~Exists(later))


# What a series reads of a test when only its alerts are wanted (``light``): no lot, sample or
# review evidence, which only the pages that show the points use.
JUDGED_FIELDS = (
    "id",
    "lot_id",
    "test_code",
    "requirement",
    "reportable_value",
    "reportable_text",
    "conforms",
)


def reviewed_tests(charts, *, light=False):
    """The reviewed lot tests of the charts in ``charts``: their test code, of a lot whose
    current assignment is their material and stage (all filtered in SQL), in the order their
    reviews were signed, each with ``reviewed_at`` and that material and stage
    (``assigned_material``, ``assigned_stage``). Read in two queries whatever the history: the
    lots' current assignments are matched once per chart, not once per test. ``light`` reads
    only ``JUDGED_FIELDS`` of each test."""
    charts = list(charts)
    if not charts:
        return []
    current = _current_assignments()
    assigned_to = Q(pk__in=[])
    belongs = Q(pk__in=[])
    for chart in charts:
        mine = Q(material_id=chart.material_id, stage=chart.stage)
        assigned_to |= mine
        belongs |= Q(test_code=chart.test_code, lot__in=current.filter(mine).values("lot_id"))
    tests = (
        AnalyticalTest.objects.filter(lot__isnull=False, state=AnalyticalTest.State.REVIEWED)
        .filter(belongs)
        .annotate(reviewed_at=_review_moment())
        .filter(reviewed_at__isnull=False)
        .order_by("reviewed_at", "pk")
    )
    tests = list(tests.only(*JUDGED_FIELDS) if light else tests.select_related("lot", "sample"))
    if tests:
        assigned = {
            lot: (material, stage)
            for lot, material, stage in current.filter(assigned_to).values_list(
                "lot_id", "material_id", "stage"
            )
        }
        # A lot assigned again between the two reads no longer belongs to its old chart.
        tests = [test for test in tests if test.lot_id in assigned]
        for test in tests:
            test.assigned_material, test.assigned_stage = assigned[test.lot_id]
    return tests


def _unplotted_reason(chart, test):
    requirement = test.requirement
    if requirement.get("result_type") not in CHARTED_TYPES:
        return "Not a numeric result"
    if requirement.get("unit") != chart.unit:
        return f"In another unit ({requirement.get('unit') or 'none'})"
    if test.reportable_value is None:
        return f"Reported as {test.reportable_display or 'no value'}"
    return ""


def in_force(versions, moment):
    """The approved version in force at ``moment``, or None."""
    for version in reversed(versions):
        if version.approved_at <= moment and (
            version.superseded_at is None or moment < version.superseded_at
        ):
            return version
    return None


def series_of(chart, tests=None, versions=None, covered=None):
    """The chart's points, judged and flagged. ``all_series`` passes the reviewed tests, the
    approved versions and the covered alerts it read for several charts at once. A chart of
    stability results is read by ``trending.studies``.

    A result an evaluation covers keeps the version and the rules recorded with its alert: what
    was evaluated stays shown as evaluated even if an earlier result was invalidated since and
    the result, judged again, would break no rule. Every other result is judged as the record
    now stands, so such a change can also raise an alert on a later result."""
    if chart.is_stability:
        from . import studies

        return studies.series_of(chart, versions=versions, covered=covered)
    if chart.is_media:
        from . import media

        return media.series_of(chart, versions=versions, covered=covered)
    if tests is None:
        tests = reviewed_tests([chart])
    if versions is None:
        versions = list(
            Limits.objects.filter(chart=chart, state=Limits.State.APPROVED).order_by("approved_at")
        )
    if covered is None:
        covered = {
            alert.test_id: alert
            for alert in EvaluationAlert.objects.filter(evaluation__chart=chart).select_related(
                "evaluation", "limits"
            )
        }
    mine = [
        test
        for test in tests
        if test.test_code == chart.test_code
        and test.assigned_material == chart.material_id
        and test.assigned_stage == chart.stage
    ]
    points, unplotted = [], []
    for test in mine:
        if reason := _unplotted_reason(chart, test):
            unplotted.append(Unplotted(test, test.reviewed_at, reason))
        else:
            points.append(Point(test, test.reportable_value, test.reviewed_at))
    values = [point.value for point in points]
    judges = {}
    for index, point in enumerate(points):
        point.index = index
        point.covered = covered.get(point.test.pk)
        if point.covered is not None:
            point.limits, point.rules = point.covered.limits, list(point.covered.rules)
            continue
        point.limits = in_force(versions, point.reviewed_at)
        if point.limits is not None:
            judge = judges.setdefault(point.limits.pk, Judge.of(point.limits))
            point.rules = broken(values, index, judge)
    return Series(chart, points, unplotted, versions)


def all_series(charts=None, *, light=False):
    """Every chart's series (or those of ``charts``), in their order, reading the reviewed tests,
    the approved versions and the covered alerts once for all of them. ``light`` reads only what
    judging a release result needs (``JUDGED_FIELDS``): for counting alerts, not showing them."""
    charts = list(charts if charts is not None else Chart.objects.select_related("material"))
    if not charts:
        return []
    ids = [chart.pk for chart in charts]
    versions = {pk: [] for pk in ids}
    for version in Limits.objects.filter(chart_id__in=ids, state=Limits.State.APPROVED).order_by(
        "approved_at"
    ):
        versions[version.chart_id].append(version)
    covered = {pk: {} for pk in ids}
    for alert in EvaluationAlert.objects.filter(evaluation__chart_id__in=ids).select_related(
        "evaluation", "limits"
    ):
        covered[alert.evaluation.chart_id][alert.key] = alert
    from . import media, studies

    release = [chart for chart in charts if chart.kind == Chart.Kind.RELEASE]
    found = {
        series.chart.pk: series
        for series in studies.all_series(
            [chart for chart in charts if chart.is_stability], versions, covered
        )
    }
    found.update(
        (series.chart.pk, series)
        for series in media.all_series(
            [chart for chart in charts if chart.is_media], versions, covered
        )
    )
    if release:
        tests = reviewed_tests(release, light=light)
        for chart in release:
            found[chart.pk] = series_of(chart, tests, versions[chart.pk], covered[chart.pk])
    return [found[chart.pk] for chart in charts]


def lot_alerts(lot):
    """The alerts raised by the lot's results that no evaluation has concluded: (point, chart,
    evaluation or None), for the disposition page."""
    tests = AnalyticalTest.objects.filter(lot=lot, state=AnalyticalTest.State.REVIEWED)
    codes = set(tests.values_list("test_code", flat=True))
    if not codes:
        return []
    from sampling.services import current_assignment

    assignment = current_assignment(lot)
    if assignment is None:
        return []
    charts = Chart.objects.filter(
        kind=Chart.Kind.RELEASE,
        material_id=assignment.material_id,
        stage=assignment.stage,
        test_code__in=codes,
    ).select_related("material")
    found = []
    for series in all_series(charts):
        for point in series.alerts:
            if point.test.lot_id != lot.pk:
                continue
            evaluation = point.covered.evaluation if point.covered else None
            if evaluation is None or evaluation.state == evaluation.State.OPEN:
                found.append((point, series.chart, evaluation))
    return found


def broken_text(point):
    """The rules the point's result broke, in words with their figures, or ""."""
    if not point.raised:
        return ""
    from .rules import describe, describe_finding

    limits = point.limits
    findings = getattr(point, "findings", None)
    if findings:
        unit = point.test.requirement.get("unit", "")
        return "; ".join(
            describe_finding(rule, findings.get(rule, {}), unit) for rule in point.rules
        )
    return "; ".join(
        describe(rule, run_length=limits.run_length, trend_length=limits.trend_length)
        for rule in point.rules
    )
