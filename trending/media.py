"""The results a chart of media performance plots and the alerts they raise, read from the record.
Nothing here writes: like ``trending.series`` for release results, a result is plotted, judged and
flagged from what the growth-promotion checks and the chart's approved limits already hold.

A chart of media performance follows one quantity of one test organism and strain on the lots of
one culture medium (``Chart.medium``, the name the lots share):

- ``productivity``: the productivity ratio of a result "Productivity ratio against the reference
  medium", as the check stored it (two decimal places);
- ``recovery``: the mean count of a result "Growth on a solid medium, counted" as a whole
  percentage of its expected count (``laboratory.growth.recovery_percent``).

It plots each such result of every growth-promotion check for release in force of a culture
medium lot of that name, organism and strain (each compared without regard to case or
surrounding spaces, ``normal``), in the order the media were read, the check recorded first
coming first on the same day. A check of a medium in use is not plotted: it follows one lot after
storage, not the medium from lot to lot. A check set aside is listed as not plotted, with
its reason.

Each result is judged by the limits version in force when its check was recorded (approved at or
before that moment and not yet superseded), with the results before it. A result that failed its
check's criterion (the minimum ratio its procedure states, or the factor of 2 of a counted
check) raises no alert: the check failed and the lot is not released on it. It stays among the
results later ones are judged with and is left out of a computed baseline, as ISO 11133:2014
Annex G leaves results outside the permitted range out of a chart's limits. Results are judged
as the record stands: a check recorded late for an earlier day, or set aside while its lot
awaits release, changes the judgement of the results after it; a result an evaluation covers
keeps what was evaluated.
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from django.db.models.functions import Lower, Trim

from catalog.units import plain
from laboratory import growth
from laboratory.models import GrowthPromotionCheck

from .models import MEDIA_QUANTITIES, RECOVERY, Chart, EvaluationAlert, Limits
from .rules import Judge, broken
from .series import Point, Series, in_force

# A counted result passes when its mean is within a factor of 2 of the expected count.
RECOVERY_LIMITS = (Decimal(100) / growth.FACTOR, Decimal(100) * growth.FACTOR)


def normal(text):
    """A name as media, organisms and strains are compared: without surrounding spaces, in lower
    case, as the database compares them (``lower(btrim(...))`` in the alert guard, which leaves
    other surrounding characters such as tabs)."""
    return (text or "").strip(" ").lower()


def chart_key(chart):
    return (normal(chart.medium), normal(chart.organism), normal(chart.strain), chart.test_code)


def result_key(check, result, quantity):
    return (
        normal(check.lot.name),
        normal(result["organism"]),
        normal(result["strain"]),
        quantity,
    )


def quantity_of(result):
    """The quantity a stored result gives, or None: ``productivity`` or ``recovery``."""
    for quantity, (kind, *_) in MEDIA_QUANTITIES.items():
        if result.get("property") == kind:
            return quantity
    return None


def value_of(result, quantity):
    if quantity == RECOVERY:
        return Decimal(growth.recovery_percent(result))
    return Decimal(result["ratio"])


@dataclass
class MediaPoint(Point):
    """A plotted result of a growth-promotion check: its check, its place in the check (from 1)
    and the result as stored. ``reviewed_at`` is the moment the check was recorded, the moment it
    is judged at."""

    check: GrowthPromotionCheck | None = None
    position: int = 0
    result: dict = field(default_factory=dict)
    quantity: str = ""

    @property
    def key(self):
        return f"{self.check.pk}-{self.position}"

    @property
    def lot(self):
        return self.check.lot

    @property
    def read_on(self):
        return self.check.read_on

    @property
    def label(self):
        return f"{self.lot.identifier} read {self.read_on.isoformat()}"

    @property
    def text(self):
        return plain(self.value)

    @property
    def conforms(self):
        return self.result.get("passed") is not False

    @property
    def spec_limits(self):
        """The check's own criterion: the minimum ratio its procedure states, or the factor of 2
        of a counted check as a percentage of the expected count."""
        if self.quantity == RECOVERY:
            return RECOVERY_LIMITS
        return Decimal(self.result["minimum"]), None

    @property
    def found(self):
        """What the result found, in words (``laboratory.growth.result_text``)."""
        return growth.result_text(self.result)


@dataclass
class MediaUnplotted:
    check: GrowthPromotionCheck
    position: int
    reviewed_at: datetime
    reason: str

    @property
    def lot(self):
        return self.check.lot


def checks_of(charts):
    """The growth-promotion checks for release of culture media lots named as the media of
    ``charts``, set aside or not, in the order the media were read."""
    names = {normal(chart.medium) for chart in charts}
    return (
        GrowthPromotionCheck.objects.filter(
            lot__culture_medium=True, purpose=GrowthPromotionCheck.Purpose.RELEASE
        )
        .annotate(medium_key=Lower(Trim("lot__name")))
        .filter(medium_key__in=names)
        .select_related("lot", "recorded_by", "set_aside_by", "reference_medium", "compared_with")
        .order_by("read_on", "recorded_at", "pk")
    )


def _covered(chart):
    return {
        alert.key: alert
        for alert in EvaluationAlert.objects.filter(evaluation__chart=chart).select_related(
            "evaluation", "limits"
        )
    }


def series_of(chart, checks=None, versions=None, covered=None):
    """The chart's points, judged and flagged. ``all_series`` passes the checks, the approved
    versions and the covered alerts it read for several charts at once.

    A result an evaluation covers keeps the version and the rules recorded with its alert, as on
    a chart of release results."""
    if checks is None:
        checks = checks_of([chart])
    if versions is None:
        versions = list(
            Limits.objects.filter(chart=chart, state=Limits.State.APPROVED).order_by("approved_at")
        )
    if covered is None:
        covered = _covered(chart)
    wanted = chart_key(chart)
    points, unplotted = [], []
    for check in checks:
        for position, result in enumerate(check.results, start=1):
            quantity = quantity_of(result)
            if quantity is None or result_key(check, result, quantity) != wanted:
                continue
            if not check.in_force:
                unplotted.append(
                    MediaUnplotted(
                        check, position, check.recorded_at, f"Set aside: {check.set_aside_reason}"
                    )
                )
                continue
            points.append(
                MediaPoint(
                    test=None,
                    value=value_of(result, quantity),
                    reviewed_at=check.recorded_at,
                    check=check,
                    position=position,
                    result=result,
                    quantity=quantity,
                )
            )
    values = [point.value for point in points]
    judges = {}
    for index, point in enumerate(points):
        point.index = index
        point.covered = covered.get(point.key)
        if point.covered is not None:
            point.limits, point.rules = point.covered.limits, list(point.covered.rules)
            continue
        point.limits = in_force(versions, point.reviewed_at)
        if point.limits is not None:
            judge = judges.setdefault(point.limits.pk, Judge.of(point.limits))
            point.rules = broken(values, index, judge)
    return Series(chart, points, unplotted, versions)


def all_series(charts, versions, covered):
    """The series of ``charts`` (all of media performance), reading their checks once."""
    if not charts:
        return []
    checks = list(checks_of(charts))
    return [series_of(chart, checks, versions[chart.pk], covered[chart.pk]) for chart in charts]


@dataclass
class Combination:
    """What a new chart of media performance can follow: a medium, organism, strain and quantity
    found in checks in force, with the latest result of it (its check and place) standing for
    it, and how many results there are."""

    quantity: str
    check: GrowthPromotionCheck
    position: int
    count: int

    @property
    def result(self):
        return self.check.results[self.position - 1]

    @property
    def value(self):
        """The form's value for it: quantity, check and place."""
        return f"{self.quantity}:{self.check.pk}:{self.position}"

    @property
    def label(self):
        result = self.result
        name = MEDIA_QUANTITIES[self.quantity][1]
        results = f"{self.count} result{'' if self.count == 1 else 's'}"
        return (
            f"{self.check.lot.name.strip()} · {result['organism']} {result['strain']} · {name} · "
            f"{results}, last read {self.check.read_on.isoformat()}"
        )


def combinations(uncharted=True):
    """The media, organisms, strains and quantities that checks in force hold a result of, by
    medium, organism and strain; with ``uncharted``, only those no chart follows yet."""
    charted = set()
    if uncharted:
        charted = {chart_key(chart) for chart in Chart.objects.filter(kind=Chart.Kind.MEDIA)}
    found = {}
    checks = (
        GrowthPromotionCheck.objects.filter(
            lot__culture_medium=True,
            state=GrowthPromotionCheck.State.RECORDED,
            purpose=GrowthPromotionCheck.Purpose.RELEASE,
        )
        .select_related("lot")
        .order_by("read_on", "recorded_at", "pk")
    )
    for check in checks:
        for position, result in enumerate(check.results, start=1):
            quantity = quantity_of(result)
            if quantity is None:
                continue
            key = result_key(check, result, quantity)
            if key in charted:
                continue
            count = found[key].count + 1 if key in found else 1
            found[key] = Combination(quantity, check, position, count)
    return sorted(found.values(), key=lambda c: (normal(c.check.lot.name), c.label))


def lot_charts(lot):
    """The charts of media performance that follow ``lot``'s medium."""
    return [
        chart
        for chart in Chart.objects.filter(kind=Chart.Kind.MEDIA, medium__iexact=lot.name.strip())
        if normal(chart.medium) == normal(lot.name)
    ]
