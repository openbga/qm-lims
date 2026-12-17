"""Trend rules of monitoring results and the alerts they raise, read from the record.

The results of a parameter at a point are the current readings (those no correction replaced)
of its samples taken in one occupancy state, in the order the samples were taken; a sample whose
readings are not recorded yet, or that has no reading, is not among them. Each reading is judged
by the trend rules of its own sample's limits version, the version in force when the sample was
taken, together with the readings before it, whichever version judged those. The rules count the
level each reading was recorded at (within, beyond the alert level, beyond the action limit). A
rule is broken at the reading that completes its pattern, and that reading raises the alert.

The rules follow the trends EU GMP Annex 1 (2022) 9.11 asks monitoring procedures to look for
(see docs/regulations.md); which apply and their numbers are the laboratory's:

- ``in_a_row``: the reading and the N - 1 readings before it are all excursions;
- ``frequent``: the reading is an excursion, and N excursions or more (it included) were taken
  on its day or in the D - 1 days before it;
- ``repeated_action``: the same, counting only readings beyond the action limit, at a reading
  beyond the action limit;
- ``drift``: the reading and the N - 1 before it, none reported as less or more than a value,
  each nearer the limit than the one before (higher for a limit that is "not more than", lower
  for "not less than"), whether or not any is an excursion.

Days are local calendar days of the site. Nothing here writes: alerts are worked out whenever
they are read, so a correction, a reading recorded late or a sample logged late for an earlier
time changes them as the record changes. An alert an investigation covers is kept with what was
covered (``CoveredTrend``), even if the record, read again, would no longer raise it.
"""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import groupby

from django.db.models import BigIntegerField
from django.utils import timezone

from catalog.units import plain

from .models import TREND_SETTINGS, CoveredTrend, Direction, Level, Limits, Reading, TrendRule
from .schedules import any_of


@dataclass(frozen=True)
class Rules:
    """The trend rules of one limits version, with their settings."""

    rules: frozenset
    row_count: int | None = None
    frequent_count: int | None = None
    frequent_days: int | None = None
    action_count: int | None = None
    action_days: int | None = None
    drift_count: int | None = None

    @classmethod
    def of(cls, limits):
        return cls(
            rules=frozenset(limits.trend_rules or ()),
            **{name: getattr(limits, name) for name in setting_names()},
        )


def setting_names():
    return [name for settings in TREND_SETTINGS.values() for name, _, _ in settings]


@dataclass(frozen=True)
class Result:
    """One reading in a parameter's results at a point."""

    reading: int
    sample: int
    taken_at: datetime
    day: date
    level: str
    qualifier: str
    value: Decimal
    direction: str
    unit: str
    limits: int


@dataclass
class Alert:
    """A trend alert: the reading that raised it and what each rule broken found."""

    reading: int
    sample: int
    point: int
    taken_at: datetime
    findings: list = field(default_factory=list)
    covered: CoveredTrend | None = None

    @property
    def text(self):
        return "; ".join(finding["text"] for finding in self.findings)

    @property
    def samples(self):
        """The ids of every sample a finding counted, oldest first, without repeats."""
        seen = []
        for finding in self.findings:
            for sample in finding.get("samples", []):
                if sample not in seen:
                    seen.append(sample)
        return seen


def _count(number, noun):
    return f"{number} {noun}{'' if number == 1 else 's'}"


class Walk:
    """The running figures of one parameter's results, worked out in one pass, so that judging
    every result of a long history stays linear: the excursions in a row and the results in a row
    each nearer the limit that end at each result, and the excursions and action-limit
    excursions in the order taken, with their days."""

    def __init__(self, results):
        self.results = results
        self.run, self.drift = [], []
        self.excursions, self.actions = [], []
        for index, result in enumerate(results):
            before = results[index - 1] if index else None
            self.run.append(
                self.run[-1] + 1 if result.level and before else int(bool(result.level))
            )
            if result.qualifier:
                self.drift.append(0)
            elif (
                before is not None
                and self.drift[-1]
                and before.direction == result.direction
                and before.unit == result.unit
                and _nearer(result.direction)(before.value, result.value)
            ):
                self.drift.append(self.drift[-1] + 1)
            else:
                self.drift.append(1)
            if result.level:
                self.excursions.append(index)
            if result.level == Level.ACTION:
                self.actions.append(index)
        self.excursion_days = [results[i].day for i in self.excursions]
        self.action_days = [results[i].day for i in self.actions]

    def window(self, index, span, *, action=False):
        """The excursions (or action-limit excursions) up to ``index``, which is one of them,
        taken on its day or the ``span`` - 1 days before, as indexes in the order taken."""
        found, days = (
            (self.actions, self.action_days) if action else (self.excursions, self.excursion_days)
        )
        last = bisect_right(found, index)
        first = bisect_left(days, self.results[index].day - timedelta(days=span - 1), 0, last)
        return found[first:last]


def _nearer(direction):
    if direction == Direction.MAX:
        return lambda before, after: after > before
    return lambda before, after: after < before


def broken(results, index, rules, walk=None):
    """What each rule of ``rules`` that the result at ``index`` breaks found, judged with the
    results before it, in the order of ``TrendRule``: [{"rule", "text", "samples"}]. The text
    gives the whole run or count; ``samples`` holds the samples of the pattern the rule asks for
    (its last N), oldest first. ``walk`` is the series' ``Walk``, when judging many results."""
    walk = walk or Walk(results)
    result = results[index]
    found = []
    excursion = bool(result.level)

    def samples(indexes):
        return [results[i].sample for i in indexes]

    if TrendRule.IN_A_ROW in rules.rules and walk.run[index] >= rules.row_count:
        found.append(
            {
                "rule": TrendRule.IN_A_ROW.value,
                "text": f"{walk.run[index]} samples in a row with an excursion (the rule: "
                f"{rules.row_count})",
                "samples": samples(range(index - rules.row_count + 1, index + 1)),
            }
        )
    if TrendRule.FREQUENT in rules.rules and excursion:
        window = walk.window(index, rules.frequent_days)
        if len(window) >= rules.frequent_count:
            found.append(
                {
                    "rule": TrendRule.FREQUENT.value,
                    "text": f"{_count(len(window), 'excursion')} within "
                    f"{_count(rules.frequent_days, 'day')} (the rule: {rules.frequent_count})",
                    "samples": samples(window[-rules.frequent_count :]),
                }
            )
    if TrendRule.REPEATED_ACTION in rules.rules and result.level == Level.ACTION:
        window = walk.window(index, rules.action_days, action=True)
        if len(window) >= rules.action_count:
            found.append(
                {
                    "rule": TrendRule.REPEATED_ACTION.value,
                    "text": f"{_count(len(window), 'excursion')} beyond the action limit within "
                    f"{_count(rules.action_days, 'day')} (the rule: {rules.action_count})",
                    "samples": samples(window[-rules.action_count :]),
                }
            )
    if TrendRule.DRIFT in rules.rules and walk.drift[index] >= rules.drift_count:
        length = walk.drift[index]
        run = range(index - rules.drift_count + 1, index + 1)
        word = "higher" if result.direction == Direction.MAX else "lower"
        values = ", ".join(plain(results[i].value) for i in run)
        found.append(
            {
                "rule": TrendRule.DRIFT.value,
                "text": f"{length} results in a row each {word} than the one before (the rule: "
                f"{rules.drift_count}; the last {rules.drift_count}: {values} {result.unit})",
                "samples": samples(run),
            }
        )
    return found


def describe(limits):
    """The trend rules of ``limits`` in words, one per rule, in the order of ``TrendRule``."""
    chosen = set(limits.trend_rules or ())
    words = []
    for rule in TrendRule:
        if rule.value not in chosen:
            continue
        match rule:
            case TrendRule.IN_A_ROW:
                words.append(f"{limits.row_count} samples in a row with an excursion")
            case TrendRule.FREQUENT:
                words.append(
                    f"{limits.frequent_count} excursions or more within "
                    f"{_count(limits.frequent_days, 'day')}"
                )
            case TrendRule.REPEATED_ACTION:
                words.append(
                    f"{limits.action_count} excursions or more beyond the action limit within "
                    f"{_count(limits.action_days, 'day')}"
                )
            case TrendRule.DRIFT:
                words.append(
                    f"{limits.drift_count} results in a row each nearer the limit than the one "
                    "before"
                )
    return words


def _rule_versions(point_ids=None):
    """The approved limits versions that hold trend rules, as {id: (point id, Rules)}."""
    versions = Limits.objects.filter(state=Limits.State.APPROVED).exclude(trend_rules=[])
    if point_ids is not None:
        versions = versions.filter(point_id__in=list(point_ids))
    return {version.pk: (version.point_id, Rules.of(version)) for version in versions}


def series(point_ids):
    """The results of the points ``point_ids``, as {(point id, parameter code, occupancy):
    [Result, ...]} in the order the samples were taken."""
    rows = (
        Reading.objects.filter(
            any_of("sample__point_id", point_ids, BigIntegerField()), replaced_by__isnull=True
        )
        .order_by(
            "sample__point_id",
            "line__code",
            "sample__occupancy",
            "sample__taken_at",
            "sample_id",
            "pk",
        )
        .values_list(
            "pk",
            "sample_id",
            "sample__point_id",
            "sample__taken_at",
            "sample__occupancy",
            "sample__limits_id",
            "line__code",
            "line__direction",
            "line__unit",
            "level",
            "qualifier",
            "value",
        )
    )
    found = {}
    for key, group in groupby(rows, key=lambda row: (row[2], row[6], row[4])):
        found[key] = [
            Result(
                reading=pk,
                sample=sample,
                taken_at=taken_at,
                day=timezone.localtime(taken_at).date(),
                level=level,
                qualifier=qualifier,
                value=value,
                direction=direction,
                unit=unit,
                limits=limits,
            )
            for (
                pk,
                sample,
                _point,
                taken_at,
                _occupancy,
                limits,
                _code,
                direction,
                unit,
                level,
                qualifier,
                value,
            ) in group
        ]
    return found


def alerts(point_ids=None):
    """Every trend alert of the points ``point_ids`` (of every point when None): those the rules
    raise as the record stands and those an investigation covers, as {reading id: Alert}."""
    versions = _rule_versions(point_ids)
    found = {}
    if versions:
        points = {point for point, _ in versions.values()}
        for (point, _code, _occupancy), results in series(points).items():
            walk = Walk(results)
            for index, result in enumerate(results):
                judged = versions.get(result.limits)
                if judged is None:
                    continue
                if findings := broken(results, index, judged[1], walk):
                    found[result.reading] = Alert(
                        result.reading, result.sample, point, result.taken_at, findings
                    )
    covered = CoveredTrend.objects.select_related("investigation", "reading__sample")
    if point_ids is not None:
        covered = covered.filter(reading__sample__point_id__in=list(point_ids))
    for row in covered:
        sample = row.reading.sample
        found[row.reading_id] = Alert(
            row.reading_id, sample.pk, sample.point_id, sample.taken_at, row.findings, row
        )
    return found


def open_alerts(point_ids=None):
    """The trend alerts no investigation covers yet, as {reading id: Alert}."""
    return {pk: alert for pk, alert in alerts(point_ids).items() if alert.covered is None}
