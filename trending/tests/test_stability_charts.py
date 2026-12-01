"""Trend charts of stability results through their services, on PostgreSQL: the chart created
from a study, its rules approved independently, the results read by study, condition and months,
each rule's alert with its figures, the evaluation that keeps them, and the database guards."""

from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from analytical.models import AnalyticalTest
from catalog.units import plain
from core.models import AuditEvent, ElectronicSignature
from planning.reminders import reminders
from stability import regression
from stability import services as stability
from stability.tests.helpers import (
    PIN,
    assign,
    draft_protocol,
    lot_of,
    reviewed,
    shelf_life,
    started_study,
)
from trending import services
from trending.models import Chart, Evaluation, EvaluationAlert, Limits
from trending.series import all_series, series_of
from trending.studies import study_alerts

from .studies import (
    INTERVALS,
    approved,
    chart_of,
    drafted,
    history,
    new_study,
    result,
    ruled,
    settings,
)

pytestmark = pytest.mark.django_db(transaction=True)
D = Decimal


@pytest.fixture(autouse=True)
def fixture_requirement_provider(settings):
    """Synthetic requirements are an explicit test override, never a deployment default."""
    settings.ANALYTICAL_REQUIREMENT_PROVIDER = "analytical.fixtures.FixtureProvider"


@pytest.fixture
def studied(people):
    studies, config = history(people)
    return {"people": people, "studies": studies, "config": config}


def sensitive(people, study, **extra):
    """A chart with all four rules approved at 95 %: with three earlier time points the
    within-study interval has one degree of freedom, so 99 % would be too wide to find much."""
    return ruled(people, study, **{"confidence": 95, **extra})


def outlier(data, value="95.5", number=4):
    """A fourth study of the protocol, its results reviewed after the rules were approved:
    100.2, 99.6 and 98.9 % at 0, 3 and 6 months, then ``value`` at 9 months."""
    people = data["people"]
    study = new_study(people, data["studies"][0].protocol, data["config"], number)
    tests = [
        result(people, study, interval, text)
        for interval, text in zip(INTERVALS, ("100.2", "99.6", "98.9", value), strict=True)
    ]
    return study, tests


# Charts -----------------------------------------------------------------------------------------


def test_quality_creates_a_chart_of_a_study_test_at_one_condition(studied):
    people, study = studied["people"], studied["studies"][0]
    with pytest.raises(PermissionDenied):
        chart_of(people, study, actor="analyst")
    with pytest.raises(ValidationError):
        services.create_stability_chart(
            actor=people["quality"],
            study=study,
            condition="Long-term",
            test_code="assay",
            reason="",
        )
    with pytest.raises(ValidationError, match="condition"):
        chart_of(people, study, condition="Freezer")
    with pytest.raises(ValidationError, match="test_code"):
        chart_of(people, study, test_code="identity")
    chart = chart_of(people, study)
    assert chart.kind == Chart.Kind.STABILITY and chart.stage == "stability"
    assert chart.material == studied["config"]["material"]
    assert (chart.protocol_code, chart.condition, chart.test_code) == (
        "SYN-SL",
        "Long-term",
        "assay",
    )
    assert chart.container_closure == study.container_closure
    assert (chart.unit, chart.decimals, chart.product) == ("%", 1, "Synthetic powder")
    assert chart.title == "Assay · SYN-SL · Long-term"
    event = AuditEvent.objects.get(action="trend_chart.created", object_id=str(chart.pk))
    assert event.actor == people["quality"] and event.after["study"] == study.identifier
    # One chart per test, condition, protocol code and container closure, whichever study.
    with pytest.raises(ValidationError, match="has a chart"):
        chart_of(people, studied["studies"][1], actor="quality2")
    with transaction.atomic(), pytest.raises(DatabaseError):
        Chart.objects.filter(pk=chart.pk).update(condition="Accelerated")


def test_a_study_whose_protocol_names_no_specification_has_no_chart(people):
    study = started_study(people)
    with pytest.raises(ValidationError, match="names a specification"):
        chart_of(people, study)


# Rules versions ---------------------------------------------------------------------------------


def test_the_settings_of_the_rules_are_checked(studied):
    people = studied["people"]
    chart = chart_of(people, studied["studies"][0])
    for extra, field in (
        ({"rules": []}, "rules"),
        ({"rules": ["beyond"]}, "rules"),
        ({"confidence": 90}, "confidence"),
        ({"min_times": 2}, "min_times"),
        ({"min_studies": 11}, "min_studies"),
        ({"change_amount": None}, "change_amount"),
        ({"change_amount": D("0")}, "change_amount"),
        ({"shelf_life_months": None}, "shelf_life_months"),
        ({"shelf_life_months": 121}, "shelf_life_months"),
        ({"rationale": " "}, "rationale"),
    ):
        with pytest.raises(ValidationError) as refused:
            drafted(people, chart, **extra)
        assert field in refused.value.message_dict, extra
    with pytest.raises(ValidationError, match="Unknown fields"):
        services.draft_limits(
            actor=people["quality"], chart=chart, reason="Limits", **settings(), lower=D("1")
        )
    # The settings of a rule not chosen are not kept.
    limits = drafted(people, chart, rules=["time_point", "prediction"], change_percent=True)
    assert limits.rules == ["prediction", "time_point"]
    assert (limits.basis, limits.change_amount, limits.change_percent) == ("stability", None, False)
    assert limits.shelf_life_months is None and limits.lower is None and limits.baseline == []
    assert limits.noun == "Rules"
    with pytest.raises(ValidationError, match="has a draft version"):
        drafted(people, chart)


def test_rules_are_approved_with_a_signature_by_another_quality_person(studied):
    people = studied["people"]
    chart = chart_of(people, studied["studies"][0])
    limits = drafted(people, chart)
    changed = services.change_limits(
        actor=people["quality2"],
        limits=limits,
        expected_revision=limits.revision,
        reason="Wider shelf life",
        **settings(shelf_life_months=24),
    )
    with pytest.raises(ValidationError, match="Reload"):
        services.change_limits(
            actor=people["quality"],
            limits=changed,
            expected_revision=1,
            reason="Stale",
            **settings(),
        )
    for actor in ("quality", "quality2"):
        with pytest.raises(PermissionDenied, match="another quality person"):
            approved(people, changed, actor=actor)
    for actor in ("analyst", "reviewer"):
        with pytest.raises(PermissionDenied):
            approved(people, changed, actor=actor)
        with pytest.raises(PermissionDenied):
            drafted(people, chart, actor=actor)
    other = people["analyst"]
    other.groups.add(*people["quality"].groups.all())
    with pytest.raises((ValidationError, PermissionDenied)):
        services.approve_limits(
            actor=other,
            pin="00000000",
            limits=changed,
            expected_revision=changed.revision,
            reason="Wrong PIN",
        )
    assert AuditEvent.objects.filter(action="signature.denied", actor=other).exists()
    with pytest.raises(ValidationError, match="Reload"):
        services.approve_limits(
            actor=other,
            pin=PIN,
            limits=changed,
            expected_revision=changed.revision - 1,
            reason="Stale",
        )
    limits = approved(people, changed, actor="analyst")
    assert limits.state == Limits.State.APPROVED and limits.approved_at is not None
    assert limits.content["schema"] == "oq.stability-trend-rules/1"
    assert limits.content["chart"]["condition"] == "Long-term"
    assert limits.content["shelf_life_months"] == 24 and limits.content["change_amount"] == "2"
    assert ElectronicSignature.objects.filter(
        meaning="approved", audit_event__object_id=str(limits.pk)
    ).exists()
    with transaction.atomic(), pytest.raises(DatabaseError):
        Limits.objects.filter(pk=limits.pk).update(confidence=95)


# Results and rules ------------------------------------------------------------------------------


def test_results_are_read_by_study_and_months_and_judged_only_once_rules_apply(studied):
    people = studied["people"]
    chart = chart_of(people, studied["studies"][0])
    series = series_of(chart)
    assert len(series.points) == 12 and not series.alerts and series.current is None
    first = series.points[0]
    assert first.study == studied["studies"][0] and first.days == 0 and first.months == 0
    assert series.points[1].months == regression.months(91)
    assert [p.reviewed_at for p in series.points] == sorted(p.reviewed_at for p in series.points)
    # Rules approved now judge only results reviewed from now on.
    approved(people, drafted(people, chart))
    series = series_of(chart)
    assert all(point.limits is None and not point.rules for point in series.points)


def test_an_out_of_trend_result_breaks_each_rule_with_its_figures(studied):
    people = studied["people"]
    chart = sensitive(people, studied["studies"][0])
    study, tests = outlier(studied)
    series = series_of(chart)
    mine = [point for point in series.points if point.study == study]
    assert [point.test.pk for point in mine] == [test.pk for test in tests]
    # The first three results of the new study are in trend, or cannot be judged yet.
    assert not any(point.rules for point in mine[:3])
    assert "earlier time point" in mine[1].findings["prediction"]["note"]
    assert mine[0].findings["change"]["note"] == "A time-zero result is the initial result."
    point = mine[3]
    assert point.rules == ["prediction", "time_point", "change", "projection"]
    assert series.open_alerts == [point] and point.limits == series.current
    found = point.findings
    # Within the study: its three earlier results, 95 % two-sided, rounded to 3 decimals.
    expected = regression.line_prediction(
        [(p.months, p.value) for p in mine[:3]], regression.months(274), D("0.95")
    )
    places = D("0.001")
    assert (found["prediction"]["lower"], found["prediction"]["upper"]) == ("97.39", "99.148")
    assert found["prediction"]["lower"] == plain(expected.lower.quantize(places))
    assert found["prediction"]["upper"] == plain(expected.upper.quantize(places))
    assert (found["prediction"]["times"], found["prediction"]["df"]) == (3, 1)
    # Other studies at 9 months: 98.4, 98.2 and 98.3 %: mean 98.3, s 0.1, t(0.975, 2) 4.3027.
    assert found["time_point"]["expected"] == "98.3"
    assert (found["time_point"]["lower"], found["time_point"]["upper"]) == ("97.803", "98.797")
    assert found["time_point"]["studies"] == 3
    assert (found["change"]["initial"], found["change"]["change"]) == ("100.2", "-4.7")
    projected = regression.Line.of([(p.months, p.value) for p in mine])
    at_12 = projected.intercept + projected.slope * 12
    assert found["projection"]["projected"] == plain(at_12.quantize(places))
    assert D(found["projection"]["projected"]) < 95
    # Reminders and the study's page name the alert until an evaluation covers it.
    assert [p.test.pk for p, _ in study_alerts(study)] == [tests[3].pk]
    listed = [r for r in reminders(timezone.localdate(), 7, "trend")]
    assert len(listed) == 1 and study.identifier in listed[0].detail
    assert "projects" in listed[0].detail and chart.identifier in listed[0].label


def test_a_percentage_change_and_a_result_in_trend(studied):
    people = studied["people"]
    chart = ruled(people, studied["studies"][0], rules=["change"], change_amount=D("1.5"))
    limits = chart.versions.get()
    limits_percent = services.draft_limits(
        actor=people["quality"],
        chart=chart,
        reason="Percentage",
        **settings(rules=["change"], change_amount=D("1.5"), change_percent=True),
    )
    approved(people, limits_percent)
    study, tests = outlier(studied, value="98.6")
    point = [p for p in series_of(chart).points if p.study == study][3]
    # -1.6 from 100.2 is -1.60 %... of 100.2: -1.5968 rounds to -1.60 %, at least 1.5 %.
    assert point.limits.pk == limits_percent.pk != limits.pk
    assert point.findings["change"]["change_percent"] == "-1.6"
    assert point.rules == ["change"]


def test_a_result_failing_its_specification_raises_no_alert(studied):
    people = studied["people"]
    chart = ruled(people, studied["studies"][0])
    study, tests = outlier(studied, value="94.0")
    point = [p for p in series_of(chart).points if p.study == study][3]
    assert not point.conforms and point.rules and not point.raised
    assert not series_of(chart).open_alerts


def test_a_condition_without_time_zero_uses_the_time_zero_of_another(people):
    config = shelf_life(people)
    protocol = draft_protocol(
        people,
        code="SYN-ACC",
        intervals=(0, 91),
        specification=config["specification"],
        test_codes=("assay",),
    )
    accelerated = stability.add_condition(
        actor=people["analyst"],
        protocol=protocol,
        label="Accelerated",
        setpoint="Synthetic accelerated setpoint",
        temperature_c=D("40.0"),
        humidity_pct=D("75.0"),
        reason="Synthetic condition",
    )
    stability.add_timepoint(
        actor=people["analyst"],
        protocol=protocol,
        condition=accelerated,
        label="91 days accelerated",
        interval_days=91,
        window_days=5,
        test_codes=["assay"],
        reason="Synthetic timepoint",
    )
    protocol.refresh_from_db()
    protocol = stability.approve_protocol(
        actor=people["quality"],
        pin=PIN,
        protocol=protocol,
        expected_revision=protocol.revision,
        reason="Independent approval",
    )
    study = started_study(
        people,
        protocol=protocol,
        lot=lot_of(people, config["material"]),
        identifier="STB-ACC-1",
        days_ago=94,
    )
    charts = {}
    for condition in ("Long-term", "Accelerated"):
        charts[condition] = chart_of(people, study, condition=condition)
        approved(people, drafted(people, charts[condition], rules=["change"]))
    values = {("Long-term", 0): "100.0", ("Long-term", 91): "99.5", ("Accelerated", 91): "98.0"}
    for (condition, days), value in values.items():
        pull = study.pulls.get(timepoint__condition__label=condition, timepoint__interval_days=days)
        pull = stability.record_pull(
            actor=people["analyst"],
            pull=pull,
            pulled_on=pull.due_date,
            quantity=D("5"),
            quantity_unit="g",
            storage_location="Synthetic shelf",
            reason="Synthetic pull",
        )
        (test,) = assign(people, pull)
        reviewed(people, test, value)
    series = series_of(charts["Accelerated"])
    plotted = [(p.pull.timepoint.condition.label, p.days, plain(p.value)) for p in series.points]
    assert sorted(plotted) == [("Accelerated", 91, "98"), ("Long-term", 0, "100")]
    # The borrowed time zero is the initial result here, but is judged only on its own chart,
    # so one evaluation can cover whatever it raises.
    borrowed, own = sorted(series.points, key=lambda p: p.days)
    assert borrowed.limits is None and borrowed.findings == {} and not borrowed.rules
    assert own.findings["change"]["initial"] == "100" and own.rules == ["change"]
    long_term = series_of(charts["Long-term"]).points
    assert long_term[0].test == borrowed.test and long_term[0].limits is not None


# Evaluations and guards -------------------------------------------------------------------------


def test_an_evaluation_keeps_the_findings_of_the_stability_alerts_it_covers(studied):
    people = studied["people"]
    chart = sensitive(people, studied["studies"][0])
    study, tests = outlier(studied)
    evaluation = services.open_evaluation(
        actor=people["quality"], chart=chart, tests=[tests[3].pk], reason="Assay fell at 9 months"
    )
    alert = evaluation.alerts.get()
    assert alert.details["study"] == study.identifier and alert.details["timepoint"] == "274 days"
    assert alert.rules == ["prediction", "time_point", "change", "projection"]
    assert alert.details["findings"]["time_point"]["upper"] == "98.797"
    assert not series_of(chart).open_alerts and not study_alerts(study)
    # A later version that would find nothing does not change what was evaluated.
    approved(
        people,
        services.draft_limits(
            actor=people["quality"],
            chart=chart,
            reason="Fewer rules",
            **settings(rules=["change"], change_amount=D("10")),
        ),
    )
    point = [p for p in series_of(chart).points if p.test.pk == tests[3].pk][0]
    assert point.rules == alert.rules and point.covered == alert
    assert point.findings["time_point"]["upper"] == "98.797"
    evaluation = services.record_findings(
        actor=people["quality"],
        evaluation=evaluation,
        expected_revision=evaluation.revision,
        reason="Findings",
        laboratory_check="Standard and integration checked; no error found.",
        cause="Synthetic: none found.",
        effect="No released lot is affected; the study continues.",
        actions="Extra pull at 10 months.",
        quality_reference="DEV-SYN-1",
        impact_assessment=None,
    )
    assert services.conclusion_denial(people["quality"], evaluation) == (
        services.INDEPENDENT_CONCLUSION
    )
    # Whoever recorded a covered pull test's data does not conclude, whatever roles they hold.
    author = people["analyst2"]
    author.groups.add(*people["quality"].groups.all())
    assert services.conclusion_denial(author, evaluation) == services.INDEPENDENT_CONCLUSION
    with pytest.raises(PermissionDenied):
        services.conclude_evaluation(
            actor=author,
            pin=PIN,
            evaluation=evaluation,
            expected_revision=evaluation.revision,
            reason="Not independent",
            outcome=Evaluation.Outcome.CONFIRMED,
            conclusion="Refused.",
        )
    with pytest.raises(ValidationError, match="Reload|changed"):
        services.conclude_evaluation(
            actor=people["quality2"],
            pin=PIN,
            evaluation=evaluation,
            expected_revision=evaluation.revision - 1,
            reason="Stale",
            outcome=Evaluation.Outcome.CONFIRMED,
            conclusion="Stale.",
        )
    evaluation = services.conclude_evaluation(
        actor=people["quality2"],
        pin=PIN,
        evaluation=evaluation,
        expected_revision=evaluation.revision,
        reason="Independent conclusion",
        outcome=Evaluation.Outcome.CONFIRMED,
        conclusion="The study shows a real fall at 9 months.",
    )
    (frozen,) = evaluation.content["alerts"]
    assert frozen["study"] == study.identifier and frozen["timepoint"] == "274 days"
    assert frozen["findings"]["projection"]["months"] == 12
    assert evaluation.content["chart"]["protocol"] == "SYN-SL"


def test_the_database_keeps_stability_alerts_to_the_charts_studies(studied):
    people = studied["people"]
    chart = sensitive(people, studied["studies"][0])
    study, tests = outlier(studied)
    evaluation = services.open_evaluation(
        actor=people["quality"], chart=chart, tests=[tests[3].pk], reason="Evaluate"
    )
    alert = evaluation.alerts.get()
    limits = chart.versions.get()
    row = {
        "evaluation": evaluation,
        "limits": limits,
        "value": D("98.9"),
        "reviewed_at": timezone.now(),
        "rules": ["change"],
        "added_by": people["quality"],
    }
    # Without the study details, or for a test of no pull of the chart's studies: refused.
    with transaction.atomic(), pytest.raises(DatabaseError):
        EvaluationAlert.objects.create(test=tests[2], details={}, **row)
    lot_test = AnalyticalTest.objects.filter(pull__isnull=True).first()
    if lot_test is not None:
        with transaction.atomic(), pytest.raises(DatabaseError):
            EvaluationAlert.objects.create(test=lot_test, details=alert.details, **row)
    with transaction.atomic(), pytest.raises(DatabaseError):
        EvaluationAlert.objects.filter(pk=alert.pk).update(details={"study": "x", "findings": {}})
    # The guard accepts a test of the chart's studies with its details.
    EvaluationAlert.objects.create(test=tests[2], details=alert.details, **row)


def test_every_chart_of_both_kinds_is_read_together(studied):
    people = studied["people"]
    chart = sensitive(people, studied["studies"][0])
    outlier(studied)
    found = {series.chart.pk: series for series in all_series()}
    assert len(found[chart.pk].open_alerts) == 1
