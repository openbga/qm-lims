"""The results a chart of stability results plots and the alerts they raise, read from the record.
Nothing here writes: like ``trending.series`` for release results, a result is plotted, judged and
flagged from what stability testing and the chart's approved rules already hold.

A chart of stability results plots each reviewed test, with the chart's test code, of a pull of a
study of the chart's protocol code and container closure stored at the chart's condition, in the
order the reviews were signed. A study whose condition has no time-zero pull counts the time-zero
pull of another condition, as a shelf-life evaluation does (``stability.shelf_life.choose``). Time
on stability is the interval of the pull's time point in the approved protocol, in months of
365.25 / 12 days. A reviewed test without a value in the chart's unit is listed as not plotted
with the reason; an invalidated, superseded or unfinished test is not read.

Each result is judged by the rules version in force when its review was signed, with the results
reviewed before it (``judge``). The rules are those of the PhRMA CMC Statistics and Stability
Expert Teams' papers on out-of-trend stability results (Pharmaceutical Technology, 2003 and 2005);
a laboratory chooses which apply and with which settings:

- ``prediction``: the result lies outside the two-sided prediction interval of one new result
  from the least-squares line of the study's results at earlier time points, once they cover the
  number of time points the version asks for;
- ``time_point``: the result lies outside the two-sided prediction interval of one new result
  from the other studies at the same time point, each study counted once by the mean of its
  results there, once there are as many studies as the version asks for;
- ``change``: the result differs from the mean of the study's time-zero results by at least the
  amount the version sets (in the chart's unit, or as a percentage of the time-zero mean);
- ``projection``: the study's least-squares line through its results so far, this one included,
  at three or more time points, lies outside the acceptance criterion of the result at the shelf
  life the version names.

The standard deviation of an interval is at least the test's reporting step divided by √12, the
scatter that rounding to that step gives on its own, so results that lie almost on a line do not
give an interval narrower than the reporting resolves. The bounds of an interval, a change and a
projected value are rounded half-up to two decimals beyond the test's reporting precision
(``rules.figure_places``) and the result is compared with the rounded figures, so anyone can
recompute the judgement from what the page shows. A result that fails its specification raises
no alert (its investigation follows it), but it stays among the results later ones are judged
with: a confirmed failure is part of the study's trend. A time-zero result of another condition,
counted because the chart's condition has none, is plotted and judges later results, but is not
itself judged: it belongs to the chart of its own condition, where an evaluation can cover it.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Q

from analytical.contracts import within
from analytical.models import AnalyticalTest
from catalog.units import plain
from stability import regression
from stability.models import Pull
from stability.shelf_life import choose

from .models import Chart, EvaluationAlert, Limits, Rule
from .rules import figure_places
from .series import CHARTED_TYPES, Point, Series, Unplotted, _review_moment, in_force

PERCENT_PLACES = 2  # a change from the initial result as a percentage


@dataclass
class StudyPoint(Point):
    """A plotted stability result. ``findings`` holds what each rule of its version found, as the
    frozen ``details`` of an alert do once an evaluation covers it."""

    pull: Pull | None = None
    findings: dict = field(default_factory=dict)

    @property
    def study(self):
        return self.pull.study

    @property
    def days(self):
        return self.pull.timepoint.interval_days

    @property
    def months(self):
        return regression.months(self.days)

    @property
    def details(self):
        """The study, time point and findings of the result, as an evaluation keeps them."""
        if self.covered is not None:
            return self.covered.details
        return {
            "study": self.study.identifier,
            "lot": self.study.lot.number,
            "pull": self.pull.pk,
            "condition": self.pull.timepoint.condition.label,
            "timepoint": self.pull.timepoint.label,
            "interval_days": self.days,
            "findings": self.findings,
        }


@dataclass
class StudyUnplotted(Unplotted):
    pull: Pull | None = None


def _rounded(value, places):
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _mean(values):
    with regression._context():
        return sum(values) / len(values)


def _interval(prediction, places):
    """The rounded figures of a prediction interval, as text for the frozen findings."""
    return {
        "expected": plain(_rounded(prediction.expected, places)),
        "lower": plain(_rounded(prediction.lower, places)),
        "upper": plain(_rounded(prediction.upper, places)),
        "s": plain(_rounded(prediction.s, places)),
        "t": plain(_rounded(prediction.t, 4)),
        "df": prediction.df,
    }


def _outside(value, figures):
    return not Decimal(figures["lower"]) <= value <= Decimal(figures["upper"])


def scatter_floor(decimals):
    """The least standard deviation of a test reported to ``decimals`` places: the reporting
    step / √12 (none for a test that reports exact values)."""
    if decimals is None:
        return Decimal(0)
    with regression._context():
        return Decimal(1).scaleb(-decimals) / Decimal(12).sqrt()


def _prediction(point, earlier, version, places, floor):
    prior = [p for p in earlier if p.study.pk == point.study.pk and p.days < point.days]
    times = sorted({p.days for p in prior})
    found = {"times": len(times), "results": len(prior), "confidence": version.confidence}
    if len(times) < version.min_times:
        return {
            **found,
            "broken": False,
            "note": f"The study has results at {len(times)} earlier time point"
            f"{'' if len(times) == 1 else 's'}; the rule needs {version.min_times}.",
        }
    prediction = regression.line_prediction(
        [(p.months, p.value) for p in prior],
        point.months,
        Decimal(version.confidence) / 100,
        floor,
    )
    if prediction is None:
        return {
            **found,
            "broken": False,
            "note": "The study's earlier results lie exactly on a line, so they give no "
            "interval to judge by.",
        }
    figures = _interval(prediction, places)
    return {**found, **figures, "broken": _outside(point.value, figures)}


def _time_point(point, earlier, version, places, floor):
    others = {}
    for p in earlier:
        if p.study.pk != point.study.pk and p.days == point.days:
            others.setdefault(p.study.pk, []).append(p.value)
    found = {"studies": len(others), "confidence": version.confidence}
    if len(others) < version.min_studies:
        return {
            **found,
            "broken": False,
            "note": f"{len(others)} other stud{'y has' if len(others) == 1 else 'ies have'} a "
            f"result at this time point; the rule needs {version.min_studies}.",
        }
    prediction = regression.sample_prediction(
        [_mean(values) for values in others.values()], Decimal(version.confidence) / 100, floor
    )
    if prediction is None:
        return {
            **found,
            "broken": False,
            "note": "The other studies' results at this time point are all equal, so they give "
            "no interval to judge by.",
        }
    figures = _interval(prediction, places)
    return {**found, **figures, "broken": _outside(point.value, figures)}


def _change(point, earlier, version, places, floor):
    if point.days == 0:
        return {"broken": False, "note": "A time-zero result is the initial result."}
    initial = [p.value for p in earlier if p.study.pk == point.study.pk and p.days == 0]
    if not initial:
        return {"broken": False, "note": "The study has no reviewed time-zero result yet."}
    base = _mean(initial)
    change = _rounded(point.value - base, places)
    found = {
        "initial": plain(_rounded(base, places)),
        "change": plain(change),
        "amount": plain(version.change_amount),
        "percent": version.change_percent,
    }
    if not version.change_percent:
        return {**found, "broken": abs(change) >= version.change_amount}
    if base == 0:
        return {**found, "broken": False, "note": "The initial result is zero."}
    with regression._context():
        share = _rounded((point.value - base) / abs(base) * 100, PERCENT_PLACES)
    return {**found, "change_percent": plain(share), "broken": abs(share) >= version.change_amount}


def _projection(point, earlier, version, places, floor):
    requirement = point.test.requirement
    lower, upper = point.spec_limits
    if lower is None and upper is None:
        return {"broken": False, "note": "The result's acceptance criterion states no limit."}
    fitted = [p for p in earlier if p.study.pk == point.study.pk] + [point]
    times = {p.days for p in fitted}
    found = {"times": len(times), "results": len(fitted), "months": version.shelf_life_months}
    if len(times) < regression.MIN_TIMES:
        return {
            **found,
            "broken": False,
            "note": f"The study has results at {len(times)} time point"
            f"{'' if len(times) == 1 else 's'}; a line needs {regression.MIN_TIMES}.",
        }
    line = regression.Line.of([(p.months, p.value) for p in fitted])
    with regression._context():
        projected = _rounded(
            line.intercept + line.slope * Decimal(version.shelf_life_months), places
        )
        slope = _rounded(line.slope, places + 2)
    return {
        **found,
        "projected": plain(projected),
        "slope": plain(slope),
        "lower": plain(lower),
        "upper": plain(upper),
        "broken": not within(
            projected,
            lower,
            upper,
            requirement.get("lower_inclusive", True),
            requirement.get("upper_inclusive", True),
        ),
    }


JUDGES = {
    Rule.PREDICTION: _prediction,
    Rule.TIME_POINT: _time_point,
    Rule.CHANGE: _change,
    Rule.PROJECTION: _projection,
}


def judge(points, index, version, decimals):
    """What each rule of ``version`` finds of the result at ``index``, judged with the results
    before it (reviewed earlier): {rule: findings}, each with ``broken``."""
    point, earlier = points[index], points[:index]
    places, floor = figure_places(decimals), scatter_floor(decimals)
    return {
        rule: JUDGES[rule](point, earlier, version, places, floor)
        for rule in Rule.values
        if rule in version.rules and rule in JUDGES
    }


# Reading --------------------------------------------------------------------------------------


def _belongs(charts):
    belongs = Q(pk__in=[])
    for chart in charts:
        belongs |= Q(
            test_code=chart.test_code,
            pull__study__protocol__code=chart.protocol_code,
            pull__study__container_closure=chart.container_closure,
        )
    return belongs


def reviewed_tests(charts):
    """The reviewed pull tests of the charts in ``charts`` (stability charts): their test code, of
    a pull of a study of their protocol code and container closure, annotated with
    ``reviewed_at``, in review order. The condition is checked per chart (``chosen_pulls``)."""
    charts = list(charts)
    return (
        AnalyticalTest.objects.filter(pull__isnull=False, state=AnalyticalTest.State.REVIEWED)
        .filter(_belongs(charts))
        .annotate(reviewed_at=_review_moment())
        .filter(reviewed_at__isnull=False)
        .select_related("pull__timepoint__condition", "pull__study__lot", "pull__study__protocol")
        .order_by("reviewed_at", "pk")
    )


def chosen_pulls(chart, pulls):
    """The ids of ``pulls`` whose results the chart plots: those at its condition, and a stand-in
    time-zero pull for a study whose condition has none."""
    mine = [
        pull
        for pull in pulls
        if pull.study.protocol.code == chart.protocol_code
        and pull.study.container_closure == chart.container_closure
        and chart.test_code in pull.timepoint.test_codes
    ]
    return {pull.pk for pull in choose(mine, chart.condition)}


def study_pulls(charts):
    """Every pull of the studies the charts follow, in the order ``choose`` reads them."""
    studies = Q(pk__in=[])
    for chart in charts:
        studies |= Q(
            study__protocol__code=chart.protocol_code,
            study__container_closure=chart.container_closure,
        )
    return list(
        Pull.objects.filter(studies)
        .select_related("timepoint__condition", "study__protocol")
        .order_by("study_id", "timepoint__interval_days", "pk")
    )


def _unplotted_reason(chart, test):
    requirement = test.requirement
    if requirement.get("result_type") not in CHARTED_TYPES:
        return "Not a numeric result"
    if requirement.get("unit") != chart.unit:
        return f"In another unit ({requirement.get('unit') or 'none'})"
    if test.reportable_value is None:
        return f"Reported as {test.reportable_display or 'no value'}"
    return ""


def series_of(chart, tests=None, versions=None, covered=None, pulls=None):
    """The chart's points, judged and flagged; see ``trending.series.series_of``. A result an
    evaluation covers keeps the version, the rules and the findings recorded with its alert."""
    if tests is None:
        tests = reviewed_tests([chart])
    if pulls is None:
        pulls = study_pulls([chart])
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
    chosen = chosen_pulls(chart, pulls)
    points, unplotted = [], []
    for test in tests:
        if test.test_code != chart.test_code or test.pull_id not in chosen:
            continue
        if reason := _unplotted_reason(chart, test):
            unplotted.append(StudyUnplotted(test, test.reviewed_at, reason, pull=test.pull))
        else:
            points.append(StudyPoint(test, test.reportable_value, test.reviewed_at, pull=test.pull))
    for index, point in enumerate(points):
        point.index = index
        point.covered = covered.get(point.test.pk)
        if point.covered is not None:
            point.limits, point.rules = point.covered.limits, list(point.covered.rules)
            point.findings = point.covered.details.get("findings", {})
            continue
        if point.pull.timepoint.condition.label != chart.condition:
            continue  # a borrowed time zero: judged on the chart of its own condition
        point.limits = in_force(versions, point.reviewed_at)
        if point.limits is not None:
            point.findings = judge(points, index, point.limits, chart.decimals)
            point.rules = [rule for rule, found in point.findings.items() if found["broken"]]
    return Series(chart, points, unplotted, versions)


def all_series(charts, versions, covered):
    """The series of the stability charts in ``charts``, reading their tests and pulls once."""
    charts = list(charts)
    if not charts:
        return []
    tests = list(reviewed_tests(charts))
    pulls = study_pulls(charts)
    return [
        series_of(chart, tests, versions[chart.pk], covered[chart.pk], pulls) for chart in charts
    ]


def study_alerts(study):
    """The open alerts of the study's results: (point, chart), for its page and its pulls'."""
    charts = Chart.objects.filter(
        kind=Chart.Kind.STABILITY,
        protocol_code=study.protocol.code,
        container_closure=study.container_closure,
    ).select_related("material")
    from .series import all_series as every

    return [
        (point, series.chart)
        for series in every(charts)
        for point in series.open_alerts
        if point.study.pk == study.pk
    ]
