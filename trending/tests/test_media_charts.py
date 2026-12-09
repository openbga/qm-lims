"""Trend charts of media performance: creating a chart from the growth-promotion results in force,
the results it plots in the order the media were read, limits computed from at least 10 of them
or entered, alerts judged by the version in force when each check was recorded, their
evaluation, the database guard of their alerts and the pages that show them. Synthetic data."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.urls import reverse
from django.utils import timezone

from core.models import AuditEvent
from core.services import set_pin
from laboratory import services as laboratory
from laboratory.models import GrowthPromotionCheck, ReagentLot
from laboratory.tests.helpers import (
    PASSWORD,
    PIN,
    make_medium,
    record_growth_check,
    release_lot,
    run_interleaved,
)
from trending import media, rules, services
from trending.models import Chart, Evaluation, EvaluationAlert, Limits
from trending.series import all_series, series_of

pytestmark = pytest.mark.django_db(transaction=True)

MEDIUM = "Synthetic tryptone soya agar"
ORGANISM, STRAIN = "Escherichia coli", "ATCC 8739"


@pytest.fixture(autouse=True)
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


def productivity(colonies, minimum="0.5", organism=ORGANISM, strain=STRAIN):
    return {
        "property": "productivity",
        "organism": organism,
        "strain": strain,
        "incubation": "30–35 °C, 24 h",
        "inoculum": "100",
        "colonies": [colonies],
        "reference_colonies": [100],
        "minimum": minimum,
    }


def counted(colonies, inoculum="50"):
    return {
        "property": "counted",
        "organism": "Staphylococcus aureus",
        "strain": "ATCC 6538",
        "incubation": "30–35 °C, 3 days",
        "inoculum": inoculum,
        "colonies": [colonies],
    }


@pytest.fixture
def reference(people):
    """A released non-selective reference medium, received long enough ago for every check."""
    return make_medium(
        people,
        "REF-TSA",
        release=True,
        name="Synthetic reference agar",
        received_on=timezone.localdate() - timedelta(days=90),
    )


def checked(people, reference, number, results, *, days_ago=0, who="analyst", name=MEDIUM):
    """A lot of the medium received 60 days ago, with one check read ``days_ago`` days ago."""
    lot = make_medium(
        people,
        f"MED-{number:03d}",
        name=name,
        received_on=timezone.localdate() - timedelta(days=60),
    )
    check = record_growth_check(
        people,
        lot,
        results,
        who=who,
        reference_medium=reference,
        read_on=timezone.localdate() - timedelta(days=days_ago),
    )
    return lot, check


def history(people, reference, ratios, *, start=40):
    """One lot and check per ratio (colonies of 100 on the reference), read a day apart."""
    return [
        checked(people, reference, n, [productivity(c)], days_ago=start - n)
        for n, c in enumerate(ratios, start=1)
    ]


def combination_of(check, quantity="productivity", position=1):
    return f"{quantity}:{check.pk}:{position}"


def create(people, check, quantity="productivity", who="quality", position=1):
    return services.create_media_chart(
        actor=people[who],
        combination=combination_of(check, quantity, position),
        reason="Annex G trending",
    )


def draft_entered(people, chart, lower="0.7", upper="1.1", center="0.9", sigma="0.0667"):
    return services.draft_limits(
        actor=people["quality"],
        chart=chart,
        reason="Laboratory's own limits",
        basis="entered",
        center=Decimal(center),
        sigma=Decimal(sigma),
        lower=Decimal(lower),
        upper=Decimal(upper),
        rules=["beyond", "run", "trend", "two_of_three"],
        run_length=9,
        trend_length=6,
        rationale="ISO 11133 Annex G rules on the laboratory's validation data.",
    )


def approve(people, limits, who="quality2", pin=PIN):
    limits = Limits.objects.get(pk=limits.pk)
    return services.approve_limits(
        actor=people[who],
        pin=pin,
        limits=limits,
        expected_revision=limits.revision,
        reason="Independent review of the limits",
    )


@pytest.fixture
def charted(people, reference):
    """A chart of the productivity ratio of E. coli on the medium, entered limits 0.7 to 1.1
    approved, over five checks read before."""
    lots = history(people, reference, [90, 92, 88, 91, 89])
    chart = create(people, lots[-1][1])
    approve(people, draft_entered(people, chart))
    return {"chart": chart, "lots": lots, "reference": reference}


# --- Creating a chart ---------------------------------------------------------------------------


def test_quality_creates_a_chart_from_a_result_in_force_once(people, reference):
    lots = history(people, reference, [90, 92])
    _, mixed = checked(people, reference, 9, [productivity(95), counted(40)], days_ago=1)
    # The reference medium's own checks are another medium's results.
    found = {
        (c.quantity, c.result["strain"]): c
        for c in media.combinations()
        if c.check.lot.name == MEDIUM
    }
    assert set(found) == {("productivity", STRAIN), ("recovery", "ATCC 6538")}
    assert found[("productivity", STRAIN)].count == 3
    assert found[("productivity", STRAIN)].check == mixed  # the latest stands for it
    assert "3 results" in found[("productivity", STRAIN)].label
    for who in ("analyst", "admin"):  # administration is no quality authority
        with pytest.raises(PermissionDenied):
            create(people, mixed, who=who)
    with pytest.raises(ValidationError, match="reason"):
        services.create_media_chart(
            actor=people["quality"], combination=combination_of(mixed), reason=" "
        )
    # A place that is not the quantity named, or a check of no culture medium, is refused.
    with pytest.raises(ValidationError, match="Choose a medium"):
        create(people, mixed, quantity="recovery")
    with pytest.raises(ValidationError, match="Choose a medium"):
        services.create_media_chart(
            actor=people["quality"], combination="productivity:x:1", reason="Trending"
        )
    chart = create(people, lots[0][1])
    assert (chart.kind, chart.medium, chart.organism, chart.strain) == (
        "media",
        MEDIUM,
        ORGANISM,
        STRAIN,
    )
    assert (chart.test_code, chart.name, chart.unit, chart.decimals) == (
        "productivity",
        "Productivity ratio",
        "",
        2,
    )
    assert chart.material_id is None and chart.stage == ""
    assert chart.title == f"Productivity ratio · {ORGANISM} {STRAIN} · {MEDIUM}"
    event = AuditEvent.objects.get(action="trend_chart.created", object_id=str(chart.pk))
    assert event.after["result"] == {"check": lots[0][1].pk, "lot": "MED-001", "position": 1}
    # The same medium, organism, strain and quantity has one chart, whatever the case.
    _, shouted = checked(
        people,
        reference,
        10,
        [productivity(93, organism="ESCHERICHIA COLI", strain=" atcc 8739 ")],
        name=f"  {MEDIUM.upper()} ",
    )
    with pytest.raises(ValidationError, match="has a chart"):
        create(people, shouted)
    assert [c.quantity for c in media.combinations() if c.check.lot.name == MEDIUM] == ["recovery"]
    recovery = create(people, mixed, quantity="recovery", position=2)
    assert (recovery.unit, recovery.decimals, recovery.name) == (
        "%",
        0,
        "Recovery of the expected count",
    )


def test_two_quality_people_creating_the_same_chart_at_once_create_one(
    people, reference, monkeypatch
):
    _, check = checked(people, reference, 1, [productivity(90)])
    outcome = run_interleaved(
        monkeypatch,
        services,
        "record_event",
        lambda: create(people, check),
        lambda: create(people, check, who="quality2"),
    )
    assert isinstance(outcome["first"], Chart)
    assert isinstance(outcome["second"], ValidationError)
    assert Chart.objects.filter(kind="media").count() == 1


def test_the_database_refuses_a_media_chart_that_names_a_material_or_no_strain(people, reference):
    _, check = checked(people, reference, 1, [productivity(90)])
    chart = create(people, check)
    fields = {
        "kind": "media",
        "stage": "",
        "test_code": "productivity",
        "name": "Productivity ratio",
        "unit": "",
        "decimals": 2,
        "medium": "Another agar",
        "organism": ORGANISM,
        "created_by": people["quality"],
    }
    with transaction.atomic(), pytest.raises(DatabaseError):
        Chart.objects.create(**fields, strain=" ")
    with transaction.atomic(), pytest.raises(DatabaseError):
        Chart.objects.create(**{**fields, "unit": "%"}, strain="ATCC 1")
    with transaction.atomic(), pytest.raises(DatabaseError):
        Chart.objects.create(**{**fields, "medium": MEDIUM.upper()}, strain=STRAIN.lower())
    with transaction.atomic(), pytest.raises(DatabaseError):
        Chart.objects.filter(pk=chart.pk).update(strain="ATCC 1")


# --- The series ---------------------------------------------------------------------------------


def test_results_are_plotted_in_the_order_read_and_a_set_aside_check_is_listed(people, reference):
    # Recorded out of order: the check read 30 days ago is recorded last.
    _, late = checked(people, reference, 1, [productivity(80), counted(40)], days_ago=10)
    _, early = checked(people, reference, 2, [productivity(70)], days_ago=20)
    lot, aside = checked(people, reference, 3, [productivity(60)], days_ago=5)
    _, recorded_last = checked(people, reference, 4, [productivity(75)], days_ago=30)
    # Another organism, another medium: not this chart's.
    checked(people, reference, 5, [productivity(99, strain="ATCC 25922")], days_ago=3)
    checked(people, reference, 6, [productivity(98)], days_ago=3, name="Other agar")
    laboratory.set_aside_growth_check(
        actor=people["quality"],
        pin=PIN,
        check=aside,
        expected_revision=aside.revision,
        lot_revision=ReagentLot.objects.get(pk=lot.pk).revision,
        reason="Inoculum outside the procedure's range",
    )
    chart = create(people, early)
    series = series_of(chart)
    assert [p.check for p in series.points] == [recorded_last, early, late]
    assert [p.value for p in series.points] == [Decimal("0.75"), Decimal("0.7"), Decimal("0.8")]
    assert [p.key for p in series.points] == [f"{c.pk}-1" for c in (recorded_last, early, late)]
    assert series.points[0].spec_limits == (Decimal("0.5"), None)
    assert all(p.limits is None and not p.raised for p in series.points)
    [unplotted] = series.unplotted
    assert unplotted.check == aside and "Inoculum outside" in unplotted.reason
    recovery = create(people, late, quantity="recovery", position=2)
    [point] = series_of(recovery).points
    assert point.value == Decimal(80) and point.position == 2  # 40 of 50 CFU
    assert point.spec_limits == (Decimal(50), Decimal(200))
    assert {s.chart.pk: len(s.points) for s in all_series()} == {chart.pk: 3, recovery.pk: 1}


def test_computed_limits_need_ten_results_and_leave_out_failed_ones(people, reference):
    lots = history(people, reference, [90, 92, 88, 91, 89, 93, 87, 90, 92])
    chart = create(people, lots[0][1])
    start, end = timezone.localdate() - timedelta(days=60), timezone.localdate()
    values = {
        "basis": "computed",
        "baseline_from": start,
        "baseline_to": end,
        "rules": ["beyond", "two_of_three"],
        "run_length": 9,
        "trend_length": 6,
        "rationale": "Ten batches, different days and analysts (ISO 11133 Annex G).",
    }
    with pytest.raises(ValidationError, match="need at least 10"):
        services.draft_limits(actor=people["quality"], chart=chart, reason="Baseline", **values)
    # A tenth result, and one that failed the check's minimum: left out of the baseline.
    checked(people, reference, 20, [productivity(91)], days_ago=2)
    checked(people, reference, 21, [productivity(40)], days_ago=1)
    limits = services.draft_limits(
        actor=people["quality"], chart=chart, reason="Baseline", **values
    )
    expected = rules.baseline(
        [Decimal(c) / 100 for c in (90, 92, 88, 91, 89, 93, 87, 90, 92, 91)], 2
    )
    assert (limits.center, limits.sigma, limits.lower, limits.upper) == (
        expected.center,
        expected.sigma,
        expected.lower,
        expected.upper,
    )
    assert len(limits.baseline) == 10
    assert limits.baseline[0] == {
        "check": lots[0][1].pk,
        "position": 1,
        "lot": "MED-001",
        "value": "0.9",
        "read_on": lots[0][1].read_on.isoformat(),
        "recorded_at": lots[0][1].recorded_at.isoformat(),
    }
    assert services.baseline_change(limits) == ""
    # A check recorded after the figures were worked out is not in the baseline.
    checked(people, reference, 22, [productivity(90)], days_ago=3)
    assert services.baseline_change(Limits.objects.get(pk=limits.pk)) == ""
    # A check of the baseline set aside since changes it: approval waits for a new draft.
    lot, check = lots[1]
    laboratory.set_aside_growth_check(
        actor=people["quality"],
        pin=PIN,
        check=check,
        expected_revision=check.revision,
        lot_revision=ReagentLot.objects.get(pk=lot.pk).revision,
        reason="Reference medium count outside the procedure's range",
    )
    assert "set aside" in services.baseline_change(Limits.objects.get(pk=limits.pk))
    with pytest.raises(ValidationError, match="Save the draft again"):
        approve(people, limits)


# --- Alerts and their evaluation --------------------------------------------------------------


def test_a_result_beyond_the_limits_raises_an_alert_from_the_approval_on(people, charted):
    chart, reference = charted["chart"], charted["reference"]
    lot, check = checked(people, reference, 30, [productivity(120)])
    _, failing = checked(people, reference, 31, [productivity(45)])
    series = series_of(chart)
    assert [p.raised for p in series.points] == [False] * 5 + [True, False]
    alert = series.points[5]
    assert alert.check == check and alert.rules == ["beyond"] and alert.open_alert
    assert not series.points[6].conforms and series.points[6].rules == ["beyond"]
    # The alert is shown on its lot's page, and on no other lot's.
    from trending.notices import medium_trends

    _, alerts = medium_trends(lot)
    assert [(p.check, c) for p, c, e in alerts] == [(check, chart)]
    assert medium_trends(charted["lots"][0][0])[1] == []
    from planning.reminders import _trend_alerts

    reminders = list(_trend_alerts(timezone.localdate(), timezone.localdate()))
    assert [r.label for r in reminders] == [f"{chart.identifier} · MED-030"]
    assert "Productivity ratio of Escherichia coli ATCC 8739" in reminders[0].detail
    assert "1.2." in reminders[0].detail


def test_an_alert_is_evaluated_and_concluded_by_someone_who_recorded_none_of_it(
    people, charted, django_user_model
):
    chart, reference = charted["chart"], charted["reference"]
    both = django_user_model.objects.create_user("analyst_quality", password=PASSWORD)
    both.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in ("analyst", "quality")])
    set_pin(actor=both, pin=PIN, password=PASSWORD)
    people = {**people, "both": both}
    _, check = checked(people, reference, 30, [productivity(125)], who="both")
    key = f"{check.pk}-1"
    with pytest.raises(ValidationError, match="No longer open alerts"):
        services.open_evaluation(
            actor=people["quality"], chart=chart, tests=[f"{check.pk}-2"], reason="Look"
        )
    evaluation = services.open_evaluation(
        actor=people["quality"], chart=chart, tests=[key], reason="Batch-to-batch check"
    )
    [row] = evaluation.alerts.all()
    assert (row.test_id, row.growth_check_id, row.position, row.key) == (None, check.pk, 1, key)
    assert row.details == {
        "lot": "MED-030",
        "read_on": check.read_on.isoformat(),
        "found": "Ratio 1.25: 125 colonies on the medium (plate 125), 100 on the reference "
        "medium (plate 100); minimum 0.5",
    }
    event = AuditEvent.objects.get(action="evaluation.opened", object_id=str(evaluation.pk))
    assert event.after["alerts"][0]["check"] == check.pk
    assert series_of(chart).points[-1].covered == row and not series_of(chart).open_alerts
    with pytest.raises(ValidationError, match="No longer open alerts"):
        services.open_evaluation(actor=people["quality"], chart=chart, tests=[key], reason="Again")
    evaluation = services.record_findings(
        actor=people["quality2"],
        evaluation=evaluation,
        expected_revision=evaluation.revision,
        reason="Findings",
        laboratory_check="Inoculum recount: 128 CFU, above the 80 to 120 CFU the procedure sets.",
        cause="Inoculum too high.",
        effect="The medium lot performs; no result depends on this check.",
        actions="",
        quality_reference="",
        impact_assessment=None,
    )
    assert services.conclusion_authors(evaluation) == {people["quality2"].pk, both.pk}

    def conclude(who):
        current = Evaluation.objects.get(pk=evaluation.pk)
        return services.conclude_evaluation(
            actor=people[who],
            pin=PIN,
            evaluation=current,
            expected_revision=current.revision,
            reason="Concluded",
            outcome="not_confirmed",
            conclusion="Not a change of the medium: the inoculum was too high.",
        )

    for who in ("both", "quality2"):
        with pytest.raises(PermissionDenied, match="another quality person concludes"):
            conclude(who)
    done = conclude("quality")
    assert done.state == "concluded"
    assert done.content["chart"] == {
        "id": chart.pk,
        "kind": "media",
        "medium": MEDIUM,
        "organism": ORGANISM,
        "strain": STRAIN,
        "test_code": "productivity",
        "unit": "",
    }
    assert done.content["alerts"][0]["lot"] == "MED-030"
    assert done.content["alerts"][0]["value"] == "1.25"


def test_alerts_are_added_to_an_open_evaluation_by_check_and_place(people, charted):
    chart, reference = charted["chart"], charted["reference"]
    _, first = checked(people, reference, 30, [productivity(125)])
    _, second = checked(people, reference, 31, [productivity(126)])
    evaluation = services.open_evaluation(
        actor=people["quality"], chart=chart, tests=[f"{first.pk}-1"], reason="Look"
    )

    def add(tests, who="quality", revision=None):
        return services.add_alerts(
            actor=people[who],
            evaluation=evaluation,
            tests=tests,
            expected_revision=evaluation.revision if revision is None else revision,
            reason="The next lot too",
        )

    with pytest.raises(PermissionDenied):
        add([f"{second.pk}-1"], who="analyst")
    with pytest.raises(ValidationError, match="Reload before saving"):
        add([f"{second.pk}-1"], revision=evaluation.revision - 1)
    # A key that names no open alert of the chart is refused, however it is malformed.
    for wrong in ("abc", f"{second.pk}-9", 7, f"{first.pk}-1"):
        with pytest.raises(ValidationError, match="No longer open alerts"):
            add([wrong])
    added = add([f"{second.pk}-1"])
    assert added.revision == evaluation.revision + 1
    assert sorted((a.growth_check_id, a.position) for a in added.alerts.all()) == [
        (first.pk, 1),
        (second.pk, 1),
    ]
    event = AuditEvent.objects.get(action="evaluation.alerts_added", object_id=str(evaluation.pk))
    assert event.after["alerts"][0]["check"] == second.pk
    assert not series_of(chart).open_alerts


def test_each_result_is_judged_by_the_version_in_force_when_its_check_was_recorded(people, charted):
    chart, reference = charted["chart"], charted["reference"]
    first = chart.versions.get()
    _, before = checked(people, reference, 30, [productivity(115)])
    services.open_evaluation(
        actor=people["quality"], chart=chart, tests=[f"{before.pk}-1"], reason="Look"
    )
    second = approve(
        people, draft_entered(people, chart, lower="0.7", upper="1.3", center="1.0", sigma="0.1")
    )
    _, after = checked(people, reference, 31, [productivity(115)])
    *_, judged_before, judged_after = series_of(chart).points
    assert (judged_before.check, judged_before.limits) == (before, first)
    assert judged_before.covered is not None and judged_before.rules == ["beyond"]
    assert (judged_after.check, judged_after.limits) == (after, second)
    assert judged_after.rules == [] and not judged_after.raised
    # A later version changes neither: the covered alert keeps what was evaluated.
    approve(people, draft_entered(people, chart, lower="0.5", upper="1.5", center="1.0"))
    *_, judged_before, judged_after = series_of(chart).points
    assert (judged_before.limits, judged_before.rules) == (first, ["beyond"])
    assert judged_after.limits == second


def test_a_check_set_aside_while_its_alert_is_taken_up_is_not_evaluated(
    people, charted, monkeypatch
):
    from core import services as core_services

    chart, reference = charted["chart"], charted["reference"]
    lot, check = checked(people, reference, 30, [productivity(125)])
    outcome = run_interleaved(
        monkeypatch,
        core_services,
        "record_event",
        lambda: laboratory.set_aside_growth_check(
            actor=people["quality"],
            pin=PIN,
            check=check,
            expected_revision=check.revision,
            lot_revision=ReagentLot.objects.get(pk=lot.pk).revision,
            reason="Inoculum outside the procedure's range",
        ),
        lambda: services.open_evaluation(
            actor=people["quality2"], chart=chart, tests=[f"{check.pk}-1"], reason="Look"
        ),
    )
    assert GrowthPromotionCheck.objects.get(pk=check.pk).state == "set_aside"
    assert isinstance(outcome["second"], ValidationError), outcome["second"]
    assert "No longer open alerts" in str(outcome["second"])
    assert not Evaluation.objects.exists()


def test_the_approval_of_media_limits_is_independent_and_signed(people, reference):
    _, check = checked(people, reference, 1, [productivity(90)])
    chart = create(people, check)
    limits = draft_entered(people, chart)
    with pytest.raises(PermissionDenied):
        approve(people, limits, who="quality")
    with pytest.raises(ValidationError):
        approve(people, limits, pin="00000000")
    assert Limits.objects.get(pk=limits.pk).state == "draft"
    approved = approve(people, limits)
    assert approved.content["schema"] == "oq.trend-limits/1"
    assert approved.content["chart"]["medium"] == MEDIUM


def test_the_alert_guard_refuses_a_result_not_of_the_chart(people, charted):
    chart, reference = charted["chart"], charted["reference"]
    _, check = checked(people, reference, 30, [productivity(125), counted(40)])
    _, other = checked(people, reference, 31, [productivity(125)], name="Other agar")
    _, failed = checked(people, reference, 32, [productivity(45)])  # below its minimum 0.5
    aside_lot, aside = checked(people, reference, 33, [productivity(126)])
    laboratory.set_aside_growth_check(
        actor=people["quality"],
        pin=PIN,
        check=aside,
        expected_revision=aside.revision,
        lot_revision=ReagentLot.objects.get(pk=aside_lot.pk).revision,
        reason="Inoculum outside the procedure's range",
    )
    evaluation = services.open_evaluation(
        actor=people["quality"], chart=chart, tests=[f"{check.pk}-1"], reason="Look"
    )
    limits = chart.versions.get()
    base = {
        "evaluation": evaluation,
        "limits": limits,
        "value": Decimal("1.25"),
        "reviewed_at": timezone.now(),
        "rules": ["beyond"],
        "details": {"lot": "MED-031", "read_on": "2026-01-01", "found": ""},
        "added_by": people["quality"],
    }
    for wrong in (
        {"growth_check": check, "position": 2},  # a counted result
        {"growth_check": check, "position": 3},  # no such result
        {"growth_check": other, "position": 1},  # another medium
        {"growth_check": failed, "position": 1},  # failed its check: no alert
        {"growth_check": aside, "position": 1},  # set aside
        {"growth_check": check, "position": 1, "details": {}},
    ):
        with transaction.atomic(), pytest.raises(DatabaseError):
            EvaluationAlert.objects.create(**{**base, **wrong})
    with transaction.atomic(), pytest.raises(DatabaseError):
        EvaluationAlert.objects.filter(evaluation=evaluation).update(position=2)
    with transaction.atomic(), pytest.raises(DatabaseError):
        EvaluationAlert.objects.filter(evaluation=evaluation).delete()
    assert GrowthPromotionCheck.objects.filter(pk=check.pk).exists()


def test_a_check_of_a_medium_in_use_is_not_plotted_and_raises_no_alert(people, charted):
    chart, reference = charted["chart"], charted["reference"]
    lot = make_medium(
        people,
        "MED-INUSE",
        name=MEDIUM,
        received_on=timezone.localdate() - timedelta(days=60),
    )
    record_growth_check(people, lot, [productivity(90)], reference_medium=reference)
    lot = release_lot(people, ReagentLot.objects.get(pk=lot.pk))
    in_use = record_growth_check(
        people,
        lot,
        [productivity(150)],  # far beyond the chart's upper limit 1.1
        reference_medium=reference,
        purpose=GrowthPromotionCheck.Purpose.IN_USE,
    )
    points = series_of(chart).points
    assert in_use not in [p.check for p in points] and len(points) == 6
    assert not any(c.check == in_use for c in media.combinations(uncharted=False))
    # Not chosen to create a chart from, by its key either.
    assert services.media_combination(f"productivity:{in_use.pk}:1") is None
    _, beyond = checked(people, reference, 30, [productivity(125)])
    evaluation = services.open_evaluation(
        actor=people["quality"], chart=chart, tests=[f"{beyond.pk}-1"], reason="Look"
    )
    with transaction.atomic(), pytest.raises(DatabaseError, match="check for release"):
        EvaluationAlert.objects.create(
            evaluation=evaluation,
            limits=chart.versions.get(),
            growth_check=in_use,
            position=1,
            value=Decimal("1.5"),
            reviewed_at=timezone.now(),
            rules=["beyond"],
            details={"lot": "MED-INUSE", "read_on": "2026-01-01", "found": ""},
            added_by=people["quality"],
        )


# --- Pages --------------------------------------------------------------------------------------


def login(client, user):
    client.force_login(user)
    return client


def test_the_new_chart_page_lists_what_can_be_charted_and_creates_it(client, people, reference):
    _, check = checked(people, reference, 1, [productivity(90)])
    url = reverse("trending:media_chart_new")
    assert login(client, people["analyst"]).get(url).status_code == 403
    login(client, people["quality"])
    listing = client.get(reverse("trending:chart_list"))
    assert "New trend chart of media performance" in listing.text
    page = client.get(url)
    assert page.status_code == 200 and f"{MEDIUM} · {ORGANISM} {STRAIN}" in page.text
    response = client.post(url, {"combination": combination_of(check), "reason": "Trending"})
    chart = Chart.objects.get(kind="media")
    assert response.status_code == 302 and response.url == reverse(
        "trending:chart_detail", args=[chart.pk]
    )
    page = client.get(url)
    assert f"{MEDIUM} · {ORGANISM} {STRAIN}" not in page.text
    response = client.post(url, {"combination": combination_of(check), "reason": "Again"})
    assert response.status_code == 422


def test_the_chart_pages_show_media_results_and_alerts(client, people, charted):
    chart, reference = charted["chart"], charted["reference"]
    lot, check = checked(people, reference, 30, [productivity(125)])
    login(client, people["auditor"])
    listing = client.get(reverse("trending:chart_list"), {"kind": "media"})
    assert chart.identifier in listing.text and MEDIUM in listing.text
    assert "Media performance" in listing.text
    detail = client.get(reverse("trending:chart_detail", args=[chart.pk])).text
    for text in (
        "Culture medium",
        f"{ORGANISM} {STRAIN}",
        "Out-of-trend alerts",
        "MED-030",
        "Ratio 1.25",
        "Alert, not evaluated",
        "A result outside the limits",
        "Check criteria",
        "Lower criterion 0.5",
    ):
        assert text in detail, text
    login(client, people["quality"])
    new = client.get(reverse("trending:evaluation_new", args=[chart.pk]))
    assert f'value="{check.pk}-1"' in new.text and "MED-030 read" in new.text
    response = client.post(
        reverse("trending:evaluation_new", args=[chart.pk]),
        {"alerts": [f"{check.pk}-1"], "reason": "Batch-to-batch"},
    )
    evaluation = Evaluation.objects.get(chart=chart)
    assert response.status_code == 302
    page = client.get(reverse("trending:evaluation_detail", args=[evaluation.pk])).text
    assert "MED-030" in page and "Ratio 1.25" in page and "Read on" in page
    # The lot's page names the chart and the alert under evaluation, which blocks nothing.
    page = client.get(reverse("laboratory:reagent_detail", args=[lot.pk])).text
    assert "Trend charts" in page and chart.identifier in page
    assert f"under evaluation in {evaluation.identifier}" in page
    assert "they do not block the release" in page
    assert "Trend chart of media performance" in page
    release = client.get(reverse("laboratory:reagent_release", args=[lot.pk]))
    login(client, people["reviewer"])
    release = client.get(reverse("laboratory:reagent_release", args=[lot.pk])).text
    assert "Trend alerts" in release and "1 not concluded" in release


def test_the_computed_limits_page_lists_the_baseline_checks(client, people, reference):
    lots = history(people, reference, [90, 92, 88, 91, 89, 93, 87, 90, 92, 91])
    chart = create(people, lots[0][1])
    limits = services.draft_limits(
        actor=people["quality"],
        chart=chart,
        reason="Baseline",
        basis="computed",
        baseline_from=timezone.localdate() - timedelta(days=60),
        baseline_to=timezone.localdate(),
        rules=["beyond"],
        run_length=9,
        trend_length=6,
        rationale="Ten batches.",
    )
    login(client, people["auditor"])
    page = client.get(reverse("trending:limits_detail", args=[limits.pk])).text
    assert "Baseline results" in page and "MED-010" in page and "Read on" in page
    assert reverse("laboratory:reagent_detail", args=[lots[0][0].pk]) in page
    assert "Short baseline" in page  # fewer than 20
    login(client, people["quality"])
    page = client.get(reverse("trending:limits_new", args=[chart.pk]))
    assert page.status_code == 302  # a draft exists
    page = client.get(reverse("trending:limits_edit", args=[limits.pk])).text
    assert "at least 10 are needed" in page


def test_release_is_not_blocked_by_an_alert(people, charted):
    lot, _ = checked(people, charted["reference"], 30, [productivity(125)])
    from trending.notices import medium_trends

    assert medium_trends(lot)[1]
    released = release_lot(people, ReagentLot.objects.get(pk=lot.pk))
    assert released.state == "released"
