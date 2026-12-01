"""Trend rules of monitoring results: the rules on their own, their setting and approval with a
limits version, the alerts read from the record, their investigation and the database guards, on
PostgreSQL. Synthetic data."""

import threading
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import (
    DatabaseError,
    IntegrityError,
    OperationalError,
    connection,
    connections,
    transaction,
)
from django.utils import timezone

from core.models import AuditEvent
from monitoring import services, trends
from monitoring.models import CoveredTrend, Investigation, Limits, Reading, Sample, TrendRule
from monitoring.trends import Result, Rules, broken

from .conftest import PIN, approve, log, make_point, read, review

pytestmark = pytest.mark.django_db(transaction=True)

DAY = date(2026, 3, 2)


def results(levels, *, values=None, days=None, direction="max", qualifiers=None):
    """Results in the order taken: ``levels`` "", "alert" or "action" per result."""
    values = values or [Decimal(i) for i in range(len(levels))]
    days = days or [0] * len(levels)
    qualifiers = qualifiers or [""] * len(levels)
    return [
        Result(
            reading=index + 1,
            sample=index + 1,
            taken_at=datetime(2026, 3, 2, 8, 0) + timedelta(days=day, minutes=index),
            day=DAY + timedelta(days=day),
            level=level,
            qualifier=qualifier,
            value=Decimal(value),
            direction=direction,
            unit="CFU/m³",
            limits=1,
        )
        for index, (level, value, day, qualifier) in enumerate(
            zip(levels, values, days, qualifiers, strict=True)
        )
    ]


def rules_of(**settings):
    chosen = {
        "row_count": TrendRule.IN_A_ROW,
        "frequent_count": TrendRule.FREQUENT,
        "action_count": TrendRule.REPEATED_ACTION,
        "drift_count": TrendRule.DRIFT,
    }
    return Rules(
        rules=frozenset(rule.value for name, rule in chosen.items() if name in settings),
        **settings,
    )


def codes(found):
    return [finding["rule"] for finding in found]


# The rules on their own -----------------------------------------------------------------------


def test_excursions_in_a_row_are_counted_back_from_the_latest():
    series = results(["alert", "", "alert", "action", "alert"])
    rules = rules_of(row_count=3)
    assert [codes(broken(series, i, rules)) for i in range(5)] == [[], [], [], [], ["in_a_row"]]
    found = broken(series, 4, rules)[0]
    assert found["samples"] == [3, 4, 5]
    assert found["text"] == "3 samples in a row with an excursion (the rule: 3)"
    # A longer run keeps raising, and says how long it is.
    series = results(["alert", "alert", "alert", "alert"])
    assert broken(series, 3, rules)[0]["text"].startswith("4 samples in a row")


def test_excursions_within_days_count_the_day_and_the_days_before():
    series = results(["alert", "action", "", "alert"], days=[0, 3, 5, 6])
    rules = rules_of(frequent_count=3, frequent_days=7)
    assert codes(broken(series, 3, rules)) == ["frequent"]
    assert broken(series, 3, rules)[0]["samples"] == [1, 2, 4]
    assert broken(series, 3, rules)[0]["text"] == "3 excursions within 7 days (the rule: 3)"
    # One day later the first excursion is out of the window.
    series = results(["alert", "action", "", "alert"], days=[0, 3, 5, 7])
    assert broken(series, 3, rules) == []
    # A result within its limits raises nothing, however many excursions came before.
    series = results(["alert", "alert", "alert", ""], days=[0, 0, 0, 0])
    assert broken(series, 3, rules) == []
    # One day: the samples of that day only.
    assert codes(
        broken(results(["alert", "alert"]), 1, rules_of(frequent_count=2, frequent_days=1))
    )


def test_repeated_action_limit_excursions_count_only_the_action_limit():
    rules = rules_of(action_count=2, action_days=30)
    series = results(["action", "alert", "alert", "action"], days=[0, 10, 20, 29])
    assert codes(broken(series, 3, rules)) == ["repeated_action"]
    assert broken(series, 3, rules)[0]["samples"] == [1, 4]
    # An alert-level excursion never raises it, and the window is the rule's.
    assert broken(series, 2, rules) == []
    series = results(["action", "action"], days=[0, 30])
    assert broken(series, 1, rules) == []


def test_a_drift_is_each_result_nearer_the_limit():
    rules = rules_of(drift_count=5)
    rising = results([""] * 5, values=["1", "2", "3", "5", "8"])
    found = broken(rising, 4, rules)
    assert codes(found) == ["drift"]
    assert found[0]["text"] == (
        "5 results in a row each higher than the one before (the rule: 5; the last 5: 1, 2, 3, "
        "5, 8 CFU/m³)"
    )
    # A repeated value, a fall or a qualified value ends the run.
    assert broken(results([""] * 5, values=["1", "2", "2", "5", "8"]), 4, rules) == []
    assert broken(results([""] * 5, values=["1", "2", "3", "5", "4"]), 4, rules) == []
    qualified = results(
        [""] * 5, values=["1", "2", "3", "5", "8"], qualifiers=["<", "", "", "", ""]
    )
    assert broken(qualified, 4, rules) == []
    # For a limit that is not less than a value, nearer the limit is lower.
    falling = results([""] * 5, values=["9", "8", "7", "6", "5"], direction="min")
    assert "each lower" in broken(falling, 4, rules)[0]["text"]
    assert (
        broken(results([""] * 5, values=["5", "6", "7", "8", "9"], direction="min"), 4, rules) == []
    )


def test_a_long_pattern_names_its_length_and_counts_only_the_samples_the_rule_asks_for():
    rules = rules_of(row_count=3, frequent_count=2, frequent_days=30, drift_count=5)
    series = results(["alert"] * 8, values=[str(v) for v in range(8)])
    found = {f["rule"]: f for f in broken(series, 7, rules)}
    assert found["in_a_row"]["text"].startswith("8 samples in a row")
    assert found["in_a_row"]["samples"] == [6, 7, 8]
    assert found["frequent"]["text"].startswith("8 excursions within 30 days")
    assert found["frequent"]["samples"] == [7, 8]
    assert found["drift"]["text"].startswith("8 results in a row each higher")
    assert found["drift"]["samples"] == [4, 5, 6, 7, 8]
    # Every result is judged in one pass over the series.
    walk = trends.Walk(series)
    assert [codes(broken(series, i, rules, walk)) for i in range(8)] == [
        codes(broken(series, i, rules)) for i in range(8)
    ]


def test_a_drift_continues_across_versions_and_ends_at_another_unit_or_direction():
    rules = rules_of(drift_count=5)
    series = results([""] * 5, values=["1", "2", "3", "4", "5"])
    mixed = [Result(**{**vars(r), "limits": 1 if i < 2 else 2}) for i, r in enumerate(series)]
    assert codes(broken(mixed, 4, rules)) == ["drift"]
    other_unit = [
        Result(**{**vars(r), "unit": "CFU/plate" if i == 2 else r.unit})
        for i, r in enumerate(series)
    ]
    assert broken(other_unit, 4, rules) == []
    other_way = [
        Result(**{**vars(r), "direction": "min" if i == 2 else "max"}) for i, r in enumerate(series)
    ]
    assert broken(other_way, 4, rules) == []


def test_several_rules_are_reported_in_order():
    rules = rules_of(row_count=2, frequent_count=2, frequent_days=7, action_count=2, action_days=7)
    series = results(["action", "action"])
    assert codes(broken(series, 1, rules)) == ["in_a_row", "frequent", "repeated_action"]


# Setting the rules on a version ---------------------------------------------------------------


def set_rules(people, limits, who="author", **values):
    limits.refresh_from_db()
    return services.set_trend_rules(
        actor=people[who],
        limits=limits,
        expected_revision=limits.revision,
        reason="Synthetic trend rules from the monitoring procedure",
        **values,
    )


def ruled_point(people, code="SYN-T-01", **rules):
    point, limits = make_point(people, code=code, approved=False)
    set_rules(people, limits, **(rules or {"trend_rules": ["in_a_row"], "row_count": 2}))
    return point, approve(limits, people["approver"])


def test_quality_sets_trend_rules_on_a_draft_and_another_approves_them(people):
    point, limits = make_point(people, approved=False)
    with pytest.raises(PermissionDenied):
        set_rules(people, limits, who="analyst", trend_rules=["in_a_row"], row_count=2)
    with pytest.raises(ValidationError) as refused:
        set_rules(people, limits, trend_rules=["in_a_row"], row_count=11)
    assert "row_count" in refused.value.message_dict
    with pytest.raises(ValidationError) as refused:
        set_rules(people, limits, trend_rules=["frequent"], frequent_count=3)
    assert "frequent_days" in refused.value.message_dict
    with pytest.raises(ValidationError):
        set_rules(people, limits, trend_rules=["seasonal"])
    saved = set_rules(
        people,
        limits,
        who="approver",
        trend_rules=["drift", "in_a_row"],
        row_count=3,
        drift_count=6,
        frequent_count=4,  # a setting of a rule not chosen is not kept
    )
    assert saved.trend_rules == ["in_a_row", "drift"]
    assert saved.frequent_count is None
    event = AuditEvent.objects.get(action="monitoring_limits.trend_rules_set")
    assert event.actor == people["approver"] and event.after["row_count"] == 3
    with pytest.raises(ValidationError):  # nothing changed
        set_rules(people, limits, trend_rules=["in_a_row", "drift"], row_count=3, drift_count=6)
    # Whoever set the rules is a drafter: another quality person approves.
    with pytest.raises(PermissionDenied):
        approve(limits, people["approver"])
    approved = approve(limits, people["quality3"])
    assert approved.content["trend"] == {
        "trend_rules": ["in_a_row", "drift"],
        "row_count": 3,
        "frequent_count": None,
        "frequent_days": None,
        "action_count": None,
        "action_days": None,
        "drift_count": 6,
    }
    assert trends.describe(approved) == [
        "3 samples in a row with an excursion",
        "6 results in a row each nearer the limit than the one before",
    ]
    with pytest.raises(ValidationError):  # approved: a new draft instead
        set_rules(people, approved, trend_rules=[])
    # The next draft starts with the rules of the version in force; choosing none clears them.
    draft = services.draft_limits(
        actor=people["author"],
        point=point,
        reason="Synthetic review of the limits",
        rationale="Synthetic limits for tests",
    )
    assert draft.trend_rules == ["in_a_row", "drift"] and draft.row_count == 3
    cleared = set_rules(people, draft, trend_rules=[])
    assert cleared.trend_rules == [] and cleared.row_count is None and cleared.drift_count is None


def test_a_stale_page_does_not_set_rules(people):
    _, limits = make_point(people, approved=False)
    limits.refresh_from_db()
    with pytest.raises(ValidationError, match="Record changed"):
        services.set_trend_rules(
            actor=people["author"],
            limits=limits,
            expected_revision=limits.revision - 1,
            reason="Synthetic",
            trend_rules=["in_a_row"],
            row_count=2,
        )


def guarded(sql, params=()):
    with pytest.raises(DatabaseError):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql, params)


def test_the_database_refuses_rules_without_their_settings_and_keeps_approved_rules(people):
    _, limits = make_point(people, approved=False)
    limits.refresh_from_db()
    for values in (
        {"trend_rules": ["in_a_row"]},
        {"trend_rules": ["in_a_row"], "row_count": 1},
        {"trend_rules": [], "row_count": 2},
        {"trend_rules": ["frequent"], "frequent_count": 2},
        {"trend_rules": ["unknown"]},
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            Limits.objects.filter(pk=limits.pk).update(revision=limits.revision + 1, **values)
    _, approved = ruled_point(people, code="SYN-T-02")
    guarded(
        "UPDATE monitoring_limits SET row_count = 3 WHERE id = %s",
        [approved.pk],
    )


# Alerts read from the record ------------------------------------------------------------------


def sample_with(people, point, value, *, occupancy="in_operation", who="analyst"):
    """A sample taken now (each later than the one before), with its viable-air reading."""
    sample = log(people, point, occupancy=occupancy, who=who)
    read(people, sample, {"viable-air": ("", value)}, who=who)
    return sample


def alert_samples(point):
    return sorted(alert.sample for alert in trends.alerts([point.pk]).values())


def test_a_reading_that_completes_a_pattern_raises_an_alert(people):
    point, _ = ruled_point(people)  # 2 excursions in a row; alert 5, action 10
    first = sample_with(people, point, "7")
    assert alert_samples(point) == []
    within = sample_with(people, point, "2")
    second = sample_with(people, point, "6")
    assert alert_samples(point) == []
    third = sample_with(people, point, "12")
    assert alert_samples(point) == [third.pk]
    alert = trends.open_alerts([point.pk])[Reading.objects.get(sample=third).pk]
    assert alert.samples == [second.pk, third.pk]
    assert alert.text == "2 samples in a row with an excursion (the rule: 2)"
    assert first.pk not in alert.samples and within.pk not in alert.samples


def test_at_rest_and_in_operation_are_judged_apart(people):
    point, _ = ruled_point(people)
    sample_with(people, point, "7", occupancy="at_rest")
    sample_with(people, point, "7", occupancy="in_operation")
    assert alert_samples(point) == []
    third = sample_with(people, point, "8", occupancy="at_rest")
    assert alert_samples(point) == [third.pk]


def test_a_sample_is_judged_by_the_rules_of_its_own_version(people):
    point, limits = make_point(people)  # no trend rule
    old = sample_with(people, point, "7")
    older = sample_with(people, point, "8")
    assert alert_samples(point) == []
    draft = services.draft_limits(
        actor=people["author"], point=point, reason="Synthetic", rationale="Synthetic limits"
    )
    set_rules(people, draft, trend_rules=["in_a_row"], row_count=3)
    approve(draft, people["approver"])
    # Judged by the new rules, with the earlier readings judged by the old version.
    new = sample_with(people, point, "9")
    assert alert_samples(point) == [new.pk]
    assert trends.alerts([point.pk])[Reading.objects.get(sample=new).pk].samples == [
        old.pk,
        older.pk,
        new.pk,
    ]


def test_a_correction_or_a_sample_without_reading_changes_the_alerts(people):
    point, _ = ruled_point(people)
    sample_with(people, point, "7")
    gap = log(people, point)
    services.record_readings(
        actor=people["analyst"],
        sample=gap,
        expected_revision=gap.revision,
        no_reading="Synthetic: plate broken",
    )
    later = sample_with(people, point, "8")
    # A sample with no reading is not among the results: the two excursions are in a row.
    assert alert_samples(point) == [later.pk]
    reading = Reading.objects.get(sample=later)
    later.refresh_from_db()
    services.correct_reading(
        actor=people["analyst2"],
        reading=reading,
        expected_revision=later.revision,
        qualifier="",
        value=Decimal("3"),
        reason="Synthetic: transcription error",
    )
    assert alert_samples(point) == []


# Investigating trend alerts -------------------------------------------------------------------


def findings(people, investigation, who="quality3"):
    investigation.refresh_from_db()
    return services.record_findings(
        actor=people[who],
        investigation=investigation,
        expected_revision=investigation.revision,
        reason="Synthetic findings",
        laboratory_check="Synthetic: sampling records checked.",
        identification="",
        cause="Synthetic: worn door seal.",
        effect="Synthetic: no lot exposed.",
        actions="Synthetic: seal replaced.",
        quality_reference="SYN-DEV-T1",
        impact_assessment=None,
    )


def conclude(people, investigation, who="approver"):
    investigation.refresh_from_db()
    return services.conclude_investigation(
        actor=people[who],
        pin=PIN,
        investigation=investigation,
        expected_revision=investigation.revision,
        reason="Synthetic conclusion",
        outcome="confirmed",
        conclusion="Synthetic: adverse trend confirmed and corrected.",
    )


def drifting(people, point):
    """Five samples, each nearer the limit, within the alert level: a drift and no excursion.
    The first two by analyst2, the rest by analyst."""
    samples = [
        sample_with(people, point, value, who="analyst2" if index < 2 else "analyst")
        for index, value in enumerate(["0", "1", "2", "3", "4"])
    ]
    return samples


def test_an_investigation_covers_a_trend_alert_once_and_freezes_what_it_found(people):
    point, _ = ruled_point(people, trend_rules=["drift"], drift_count=5)
    samples = drifting(people, point)
    reading = Reading.objects.get(sample=samples[-1])
    assert reading.level == ""  # no excursion: only the trend
    assert services.open_excursions().count() == 0
    with pytest.raises(PermissionDenied):
        services.open_investigation(
            actor=people["analyst"], readings=[], alerts=[reading.pk], reason="Synthetic"
        )
    with pytest.raises(ValidationError):  # nothing chosen
        services.open_investigation(actor=people["quality3"], readings=[], reason="Synthetic")
    with pytest.raises(ValidationError):  # not a trend alert
        services.open_investigation(
            actor=people["quality3"],
            readings=[],
            alerts=[Reading.objects.get(sample=samples[0]).pk],
            reason="Synthetic",
        )
    investigation = services.open_investigation(
        actor=people["quality3"], readings=[], alerts=[reading.pk], reason="Synthetic drift"
    )
    covered = CoveredTrend.objects.get(investigation=investigation)
    assert covered.reading == reading and covered.findings[0]["rule"] == "drift"
    assert covered.findings[0]["samples"] == [s.pk for s in samples]
    event = AuditEvent.objects.get(action="excursion_investigation.opened")
    assert event.after["trend_alerts"][0]["samples"] == [s.identifier for s in samples]
    assert trends.open_alerts([point.pk]) == {}
    with pytest.raises(ValidationError):  # covered once
        services.open_investigation(
            actor=people["quality3"], readings=[], alerts=[reading.pk], reason="Synthetic"
        )
    # A covered reading is not corrected.
    samples[-1].refresh_from_db()
    with pytest.raises(ValidationError, match="investigation covers"):
        services.correct_reading(
            actor=people["analyst2"],
            reading=reading,
            expected_revision=samples[-1].revision,
            qualifier="",
            value=Decimal("1"),
            reason="Synthetic",
        )
    # The pattern's samples are reviewed first and their data authors do not conclude.
    findings(people, investigation)
    investigation.refresh_from_db()
    assert services.conclusion_problems(investigation) == [
        "Review the samples first: " + ", ".join(s.identifier for s in samples) + "."
    ]
    for sample in samples:
        review(people, sample)
    assert people["analyst2"].pk in services.conclusion_authors(investigation)
    concluded = conclude(people, investigation)
    assert concluded.content["schema"] == "oq.excursion-investigation/2"
    assert concluded.content["excursions"] == []
    assert concluded.content["trend_alerts"][0]["findings"] == covered.findings
    assert concluded.get_outcome_display() == "Confirmed"


def test_a_data_author_of_an_earlier_sample_in_the_pattern_does_not_conclude(people):
    point, _ = ruled_point(people, trend_rules=["drift"], drift_count=5)
    samples = [
        sample_with(people, point, value, who="quality_analyst" if index == 0 else "analyst")
        for index, value in enumerate(["0", "1", "2", "3", "4"])
    ]
    reading = Reading.objects.get(sample=samples[-1])
    investigation = services.open_investigation(
        actor=people["quality3"], readings=[], alerts=[reading.pk], reason="Synthetic drift"
    )
    findings(people, investigation)
    for sample in samples:
        review(people, sample)
    with pytest.raises(PermissionDenied):
        conclude(people, investigation, who="quality_analyst")


def test_excursions_and_alerts_are_added_while_open_and_a_covered_alert_is_kept(people):
    point, _ = ruled_point(people)
    sample_with(people, point, "7")
    second = sample_with(people, point, "8")
    reading = Reading.objects.get(sample=second)
    investigation = services.open_investigation(
        actor=people["quality3"],
        readings=[r.pk for r in services.open_excursions()],
        reason="Synthetic excursions",
    )
    assert trends.open_alerts([point.pk]).keys() == {reading.pk}
    investigation.refresh_from_db()
    with pytest.raises(ValidationError, match="Record changed"):
        services.add_excursions(
            actor=people["quality3"],
            investigation=investigation,
            readings=[],
            alerts=[reading.pk],
            expected_revision=investigation.revision - 1,
            reason="Synthetic",
        )
    services.add_excursions(
        actor=people["quality3"],
        investigation=investigation,
        readings=[],
        alerts=[reading.pk],
        expected_revision=investigation.revision,
        reason="Synthetic trend",
    )
    assert investigation.trend_alerts.count() == 1
    alert = trends.alerts([point.pk])[reading.pk]
    assert alert.covered is not None and alert.covered.investigation == investigation


def test_the_database_keeps_covered_trend_alerts(people):
    point, _ = ruled_point(people)
    sample_with(people, point, "7")
    second = sample_with(people, point, "8")
    reading = Reading.objects.get(sample=second)
    investigation = services.open_investigation(
        actor=people["quality3"], readings=[], alerts=[reading.pk], reason="Synthetic"
    )
    covered = CoveredTrend.objects.get(investigation=investigation)
    guarded("UPDATE monitoring_coveredtrend SET findings = '[]' WHERE id = %s", [covered.pk])
    guarded("DELETE FROM monitoring_coveredtrend WHERE id = %s", [covered.pk])
    # A correction of the covered reading is refused by the database too.
    guarded(
        "INSERT INTO monitoring_reading (sample_id, line_id, qualifier, value, level, replaces_id,"
        " reason, recorded_by_id, recorded_at) SELECT sample_id, line_id, '', 1, '', id, 'x', "
        "recorded_by_id, now() FROM monitoring_reading WHERE id = %s",
        [reading.pk],
    )
    # Nothing is added to a concluded investigation.
    concluded = Investigation.objects.create(opened_by=people["quality3"])
    Investigation.objects.filter(pk=concluded.pk).update(
        state="concluded",
        outcome="confirmed",
        conclusion="Synthetic",
        concluded_at=timezone.now(),
        content={},
        content_hash="x",
        revision=2,
    )
    guarded(
        "INSERT INTO monitoring_coveredtrend (investigation_id, reading_id, findings, added_by_id,"
        ' added_at) VALUES (%s, %s, \'[{"rule": "in_a_row"}]\', %s, now())',
        [concluded.pk, Reading.objects.exclude(pk=reading.pk).first().pk, people["quality3"].pk],
    )
    other = Reading.objects.exclude(pk=reading.pk).first()
    for findings in (
        [],
        {},
        [{"rule": "in_a_row"}],
        [{"rule": "seasonal", "text": "x", "samples": []}],
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            CoveredTrend.objects.create(
                investigation=investigation,
                reading=other,
                findings=findings,
                added_by=people["quality3"],
            )
    # Only a reading judged by trend rules has a trend alert to cover.
    plain_point, _ = make_point(people, code="SYN-T-09")
    unruled = sample_with(people, plain_point, "7")
    with pytest.raises(DatabaseError), transaction.atomic():
        CoveredTrend.objects.create(
            investigation=investigation,
            reading=Reading.objects.get(sample=unruled),
            findings=[{"rule": "in_a_row", "text": "x", "samples": [unruled.pk]}],
            added_by=people["quality3"],
        )


def test_the_readings_of_a_covered_pattern_are_not_corrected(people):
    point, _ = ruled_point(people)
    first = sample_with(people, point, "7")
    second = sample_with(people, point, "8")
    alert = Reading.objects.get(sample=second)
    services.open_investigation(
        actor=people["quality3"], readings=[], alerts=[alert.pk], reason="Synthetic"
    )
    earlier = Reading.objects.get(sample=first)
    assert services.covering_trend(earlier) is not None
    first.refresh_from_db()
    with pytest.raises(ValidationError, match="investigation covers"):
        services.correct_reading(
            actor=people["analyst2"],
            reading=earlier,
            expected_revision=first.revision,
            qualifier="",
            value=Decimal("1"),
            reason="Synthetic",
        )
    guarded(
        "INSERT INTO monitoring_reading (sample_id, line_id, qualifier, value, level, replaces_id,"
        " reason, recorded_by_id, recorded_at) SELECT sample_id, line_id, '', 1, '', id, 'x', "
        "recorded_by_id, now() FROM monitoring_reading WHERE id = %s",
        [earlier.pk],
    )
    # A reading outside the pattern is still corrected.
    later = sample_with(people, point, "2")
    assert services.covering_trend(Reading.objects.get(sample=later)) is None


def test_covering_refuses_too_many_and_a_concluded_investigation(people):
    with pytest.raises(ValidationError, match="at most"):
        services.open_investigation(
            actor=people["quality3"],
            readings=[],
            alerts=list(range(1, services.MAX_EXCURSIONS + 2)),
            reason="Synthetic",
        )
    point, _ = ruled_point(people)
    sample_with(people, point, "7")
    second = sample_with(people, point, "8")
    alert = Reading.objects.get(sample=second)
    investigation = services.open_investigation(
        actor=people["quality3"],
        readings=[r.pk for r in services.open_excursions()],
        reason="Synthetic",
    )
    findings(people, investigation)
    for sample in Reading.objects.filter(sample__point=point).values_list("sample", flat=True):
        review(people, Sample.objects.get(pk=sample))
    concluded = conclude(people, investigation)
    with pytest.raises(ValidationError, match="concluded"):
        services.add_excursions(
            actor=people["quality3"],
            investigation=concluded,
            readings=[],
            alerts=[alert.pk],
            expected_revision=concluded.revision,
            reason="Synthetic",
        )
    assert trends.open_alerts([point.pk]).keys() == {alert.pk}


def test_covering_waits_for_the_samples_of_the_pattern(people):
    point, _ = ruled_point(people)
    first = sample_with(people, point, "7")
    second = sample_with(people, point, "8")
    alert = Reading.objects.get(sample=second)
    locked, release = threading.Event(), threading.Event()

    def correction_in_progress():
        try:
            with transaction.atomic():
                Sample.objects.select_for_update().get(pk=first.pk)
                locked.set()
                release.wait(10)
        finally:
            connections.close_all()

    holder = threading.Thread(target=correction_in_progress)
    holder.start()
    try:
        assert locked.wait(10)
        with pytest.raises(OperationalError, match="lock timeout"), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout = '300ms'")
            services.open_investigation(
                actor=people["quality3"], readings=[], alerts=[alert.pk], reason="Synthetic"
            )
    finally:
        release.set()
        holder.join()
    assert not CoveredTrend.objects.exists()
