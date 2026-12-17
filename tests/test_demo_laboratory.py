"""The demonstration reset seeds a laboratory with work at every step: each queue it names holds
seeded records, counted by the same filters as the dashboard and the lists it opens."""

from datetime import timedelta
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse
from django.utils import timezone

from accounts.models import LoginAnnouncement
from analytical import holding
from analytical.models import AnalyticalTest, Investigation
from catalog.models import SpecificationRevision
from core.models import AuditEvent, ElectronicSignature, RuleSet
from laboratory.eligibility import equipment_filter, equipment_queryset, reagent_filter
from laboratory.models import Calibration, Qualification, ReagentLot, TrainingRecord
from monitoring import services as monitoring
from monitoring.models import Sample as MonitoringSample
from planning import figures, period_measures
from planning import services as planning
from planning.tests.test_admin_dashboard import (
    check_newly_seeded_admin_dashboard,
    check_seeded_admin_dashboard,
)
from planning.tests.test_analyst_dashboard import check_seeded_dashboards
from planning.tests.test_quality_dashboard import check_seeded_quality_dashboard
from planning.tests.test_quality_figures import check_count_links
from planning.tests.test_reviewer_dashboard import check_seeded_reviewer_dashboard
from quality import dashboard
from quality.models import Lot
from stability.models import Pull
from stability.views import _pull_filter
from tests.demo_laboratory_support import about_noon
from validation.models import PeriodicReview, Rehearsal, ReviewFinding

pytestmark = pytest.mark.django_db(transaction=True)
PASSWORD = "Synthetic-demo-password-2026!"
PIN = "84621357"
ADMIN_PASSWORD = "Synthetic-demo-admin-password-2026!"
ADMIN_PIN = "51739264"
ACCOUNTS = ("analyst", "reviewer", "quality", "config_author", "auditor", "admin")


@pytest.fixture
def demo_env(settings, monkeypatch):
    settings.DEBUG = False  # The hosted demonstration runs without DEBUG.
    about_noon(settings)
    monkeypatch.setenv("ALLOW_DEMO_RESET", "true")
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    monkeypatch.setenv("DEMO_PIN", PIN)
    monkeypatch.setenv("DEMO_ADMIN_PASSWORD", ADMIN_PASSWORD)
    monkeypatch.setenv("DEMO_ADMIN_PIN", ADMIN_PIN)


def counts(queues):
    return {queue.label: queue.count for queue in queues}


def test_the_reset_seeds_work_in_every_queue_the_dashboards_will_show(
    demo_env, django_user_model, client
):
    output = StringIO()
    reset_started = timezone.now()
    call_command(
        "reset_demo", interactive=False, publish_accounts=True, stdout=output, stderr=StringIO()
    )
    printed = output.getvalue()
    assert "Synthetic demonstration laboratory seeded" in printed
    assert PIN not in printed and ADMIN_PIN not in printed
    people = {key: django_user_model.objects.get(username=f"demo_{key}") for key in ACCOUNTS}

    # The configuration is approved by demo_quality, who drafted none of it; demo_config_author
    # leaves a rule set and a new version of a specification for approval.
    drafts = RuleSet.objects.exclude(status="approved")
    assert [(r.code, r.status, r.author_id) for r in drafts] == [
        ("chemical-proposal", "draft", people["config_author"].pk)
    ]
    assert list(
        SpecificationRevision.objects.filter(status="draft").values_list(
            "specification__code", "author__username"
        )
    ) == [("syn-solvent-finished", "demo_config_author")]
    configuration = (
        "core.ruleset",
        "catalog.methodrevision",
        "catalog.specificationrevision",
        "sampling.samplingplanrevision",
    )
    approvals = ElectronicSignature.objects.filter(object_type__in=configuration)
    # The original profiles, individual containers and sample units,
    # plus a separate device rule for the supplier comparison.
    scoped = RuleSet.objects.get(code="device-supplier", status="approved")
    assert approvals.filter(object_type="core.ruleset", object_id=str(scoped.pk)).count() == 1
    # Sample units add one rule set, one method, one specification and one sampling plan;
    # cleaning verification adds its swab method.
    assert {kind: approvals.filter(object_type=kind).count() for kind in configuration} == {
        "core.ruleset": 5 + 2,
        "catalog.methodrevision": 14 + 1,
        "catalog.specificationrevision": 5 + 2,
        "sampling.samplingplanrevision": 5 + 3,
    }
    assert approvals.count() == 5 + 13 + 5 + 5 + 1 + 3 + 4 + 1
    assert {s.signer.username for s in approvals} == {"demo_quality"}
    # No signature by the person who recorded what it signs: the analyst and the configuration
    # author sign nothing, and every lot record is someone else's.
    signers = set(ElectronicSignature.objects.values_list("signer__username", flat=True))
    assert signers <= {"demo_quality", "demo_reviewer", "demo_admin"}
    assert not Lot.objects.exclude(created_by=people["analyst"]).exists()
    assert all(lot.number.startswith("SYNTHETIC-") for lot in Lot.objects.all())

    lanes = {}
    for lane in dashboard.lanes():
        lanes |= counts(lane.queues)
    assert lanes["Requirements not assigned"] == 1
    assert lanes["Awaiting sampling"] == 1 + 3
    assert set(dashboard.lot_queue("awaiting-sampling").values_list("number", flat=True)) == {
        "SYNTHETIC-LOT-0002",
        "SYNTHETIC-LOT-RC-1",
        "SYNTHETIC-LOT-RC-2",
        "SYNTHETIC-LOT-RC-4",
    }
    assert lanes["Supplier results awaiting acceptance"] == 2
    assert set(dashboard.lot_queue("supplier-results").values_list("number", flat=True)) == {
        "SYNTHETIC-LOT-RC-1",
        "SYNTHETIC-LOT-RC-2",
    }
    assert lanes["Tests open"] == 7 + 6  # including the two sample-unit lots
    assert lanes["Out of specification, investigation open"] == 2
    assert lanes["Awaiting review"] == 5 + 1  # the five earlier tests and resin A's C6
    check_container_lots()
    assert lanes["All results reviewed"] == 1 + 1
    assert set(dashboard.lot_queue("results-reviewed").values_list("number", flat=True)) == {
        "SYNTHETIC-LOT-0007",
        "SYNTHETIC-LOT-RC-3",
    }
    assert lanes["Blocked by an investigation"] == 2
    assert lanes["Certificates to issue"] == 7  # 0009 and six historical releases
    gates = counts(dashboard.gates())
    assert gates["Tests overdue"] == 1
    assert gates["Pulls due now"] == 1 and gates["Pulls awaiting acceptance"] == 1
    assert gates["Pulls overdue"] == 0
    assert gates["Reagent lots awaiting release"] == 1
    assert gates["Calibration overdue"] == 0

    today = timezone.localdate()
    work = planning.open_work()
    mine = work.filter(plan__analyst=people["analyst"])
    assert planning.due_filter(mine, "overdue", today).count() == 1
    assert planning.due_filter(mine, "today", today).count() == 1
    assert work.filter(state="open", plan__analyst__isnull=True).exists()
    returned_ids = AuditEvent.objects.filter(action="test.returned").values_list(
        "object_id", flat=True
    )
    returned = AnalyticalTest.objects.filter(state="open", pk__in=[int(i) for i in returned_ids])
    assert returned.count() == 1
    timings = holding.for_tests(AnalyticalTest.objects.filter(state="open"))
    assert len([t for t in timings.values() if not t.started]) == 1
    assert Investigation.objects.exclude(phase="closed").count() == 2
    assert dict(
        Lot.objects.filter(number__startswith="SYNTHETIC-LOT-00")
        .exclude(state="quarantine")
        .values_list("number", "state")
    ) == {
        "SYNTHETIC-LOT-0008": "released",
        "SYNTHETIC-LOT-0009": "released",
        "SYNTHETIC-LOT-0010": "rejected",
    }
    assert Pull.objects.filter(state="pulled").count() == 1
    assert _pull_filter(Pull.objects.all(), "pulled", today).count() == 1

    assert MonitoringSample.objects.filter(state="awaiting_review").count() == 1
    assert len(monitoring.open_excursions()) == 1
    assert equipment_filter(equipment_queryset(today), "due_soon", today).count() == 1
    assert Calibration.objects.filter(state="recorded").count() == 1
    assert reagent_filter(ReagentLot.objects.all(), "expiring", today).count() == 1
    assert TrainingRecord.objects.filter(state="recorded", trainee=people["analyst"]).count() == 1
    expiring = Qualification.objects.filter(
        user=people["analyst"], state="approved", valid_until__lte=today + timedelta(days=30)
    )
    assert expiring.count() == 1
    review = PeriodicReview.objects.get(state="open")
    assert ReviewFinding.objects.filter(review=review, state="open").count() == 1

    check_newly_seeded_admin_dashboard(client, people)
    # Each account opens its home tab, and the published accounts are locked as before.
    for key in ACCOUNTS:
        client.force_login(people[key])
        assert client.get(reverse("quality:dashboard"), follow=True).status_code == 200
        if key != "admin":
            people[key].refresh_from_db()
            assert people[key].credentials_locked
    client.force_login(people["analyst"])
    page = client.get(reverse("planning:work_list") + "?due=overdue").content.decode()
    assert "SYNTHETIC-LOT-0003" in page
    check_seeded_dashboards(client, people)
    check_seeded_reviewer_dashboard(client, people)
    check_seeded_quality_dashboard(client, people)
    rehearsal = Rehearsal.objects.get(state=Rehearsal.State.RECORDED)
    assert rehearsal.recorded_by == people["admin"] and rehearsal.files.count() == 1
    check_seeded_admin_dashboard(client, people, review, rehearsal)

    # Every reader sees both periods and can open each count. Historic scenario days are
    # separate from the true signing time, even for history viewed before the reset day.
    assert not ElectronicSignature.objects.filter(signed_at__lt=reset_started).exists()
    assert (
        figures.decided_lots(today - timedelta(days=179), today)
        .filter(demo_on__isnull=False)
        .count()
        == 12
    )
    # The two complete 90-day periods each have a meaningful comparison of reviews.
    client.force_login(people["quality"])
    for offset in (0, 90):
        start = today - timedelta(days=90 + offset)
        end = today - timedelta(days=1 + offset)
        url = reverse("planning:figures") + f"?start={start}&end={end}"
        page = client.get(url)
        totals = page.context["totals"]
        assert totals["on_time"] and totals["late"]
        assert totals["reviewed"] == totals["with_due"]
        assert all(t.reviewed_at >= reset_started for t in figures.reviewed_tests(start, end))
        assert b"synthetic scenario days" in page.content
        for row in page.context["summary"]:
            assert client.get(row["href"]).context["page_obj"].paginator.count == row["count"]

    history_start = today - timedelta(days=179)
    deadlines = period_measures.calibrations(history_start, today).order_by("due_date")
    assert list(deadlines.values_list("timely", flat=True)) == [False, True] * 3
    concluded = period_measures.investigation_records(history_start, today, "")
    # The scenario's history, and the investigation of the cleaning verification that failed,
    # concluded on the day of the seed.
    assert concluded.count() == 8 + 1
    history = concluded.filter(test__cleaning_sample__isnull=True)
    assert history.count() == 8
    assert all(
        case.demo_on is not None
        and case.closed_at >= reset_started
        and (case.concluded_on - case.opened_on).days in (1, 3)
        for case in history
    )
    lot_markers = AuditEvent.objects.filter(
        action=figures.DEMO_DAY_ACTION, object_type="quality.lot"
    )
    decision_signers = dict(
        ElectronicSignature.objects.filter(
            object_type="quality.lot", meaning__in=figures.DECISION_SIGNATURES
        ).values_list("object_id", "signer_id")
    )
    wrong_lot_actors = [
        marker.object_id
        for marker in lot_markers
        if marker.actor_id != decision_signers[marker.object_id]
    ]
    test_markers = AuditEvent.objects.filter(
        action=figures.DEMO_DAY_ACTION, object_type="analytical.analyticaltest"
    )
    assert {marker.actor_id for marker in test_markers} == {people["analyst"].pk}
    for marker in test_markers:
        submission = AuditEvent.objects.get(
            object_type=marker.object_type, object_id=marker.object_id, action="test.submitted"
        )
        assert marker.actor_id == submission.actor_id and submission.occurred_at >= reset_started
        assert marker.occurred_at >= submission.occurred_at
    marker = test_markers.first()
    client.force_login(people["quality"])
    test_page = client.get(reverse("analytical:test_detail", args=[marker.object_id]))
    assert test_page.status_code == 200
    history = test_page.content.decode().split(f'data-audit-action="{figures.DEMO_DAY_ACTION}"')[1]
    history_line = history.split("</li>", 1)[0]
    shows_scenario_day = f"scenario day {marker.after['day']}" in history_line
    assert (wrong_lot_actors, shows_scenario_day) == ([], True)

    for role in ("quality", "reviewer", "auditor", "admin"):
        client.force_login(people[role])
        page = client.get(reverse("planning:quality_figures"))
        assert page.status_code == 200 and page.context["has_demo"]
        current, previous = (period["measures"] for period in page.context["periods"])
        # The current month also counts the investigation of the cleaning verification that
        # failed, confirmed and concluded on the day of the seed: one more case, one more
        # confirmed outcome and conclusion, and a shorter median time to conclude.
        cleaning = {
            "oos": 1,
            "confirmed": 1,
            "concluded": 1,
            "case_confirmed": 1,
        }
        for result, decided, share, median, ninth, extra, shares in (
            (current, 5, 60, "4.0", 45, cleaning, (33, "1.0")),
            (previous, 2, 50, "7.5", 10, {}, (50, "2.0")),
        ):
            assert (result["decided"], result["released_share"]) == (decided, share)
            assert (result["median"], result["ninth"]) == (Decimal(median), ninth)
            expected = {
                "oos": 3,
                "invalidated": 1,
                "confirmed": 1,
                "open": 1,
                "concluded": 2,
                "case_confirmed": 1,
                "case_invalidated": 1,
            }
            assert {key: result[key] for key in expected} == {
                key: value + extra.get(key, 0) for key, value in expected.items()
            }
            assert result["invalidated_share"] == shares[0]
            assert result["case_median"] == Decimal(shares[1]) and result["case_ninth"] == 3
            assert result["threshold"] == 7 and result["beyond"] == 1
            assert result["calibrations"] == 1
        assert current["calibration_share"] == 100 and previous["calibration_share"] == 0
        check_count_links(client, page)
    client.force_login(people["analyst"])
    assert client.get(reverse("planning:quality_figures")).status_code == 403
    assert not any(
        tab["label"] == "Lots and investigations"
        for tab in client.get(reverse("planning:work_list")).context["tabs"]
    )

    # seed_demo --journey on the seeded demonstration leaves it unchanged.
    events = AuditEvent.objects.count()
    again = StringIO()
    call_command("seed_demo", actor="demo_admin", journey=True, stdout=again, stderr=StringIO())
    assert "already seeded" in again.getvalue() and AuditEvent.objects.count() == events


def test_a_laboratory_step_that_fails_leaves_the_accounts_locked_and_published(
    demo_env, django_user_model, monkeypatch
):
    def stops(ctx):
        raise RuntimeError("synthetic failure part way")

    monkeypatch.setattr("core.demo_laboratory.seed_laboratory", stops)
    with pytest.raises(CommandError, match="stopped part way: RuntimeError"):
        call_command("reset_demo", interactive=False, publish_accounts=True, stdout=StringIO())
    listed = django_user_model.objects.exclude(username="demo_admin")
    assert listed.count() == 5 and all(user.credentials_locked for user in listed)
    assert LoginAnnouncement.objects.get().published


@pytest.mark.parametrize(
    ("receiver", "message"),
    [("demo_quality", "non-demo lot collision"), ("demo_analyst", "seeded only in part")],
)
def test_the_seed_refuses_a_lot_it_did_not_make_and_a_laboratory_seeded_in_part(
    demo_env, django_user_model, receiver, message
):
    call_command(
        "reset_demo", interactive=False, accounts_only=True, stdout=StringIO(), stderr=StringIO()
    )
    Lot.objects.create(
        number=seed_demo_first_lot(),
        material="Synthetic material",
        rules=RuleSet.objects.first(),
        created_by=django_user_model.objects.get(username=receiver),
    )
    events = AuditEvent.objects.count()
    with pytest.raises(CommandError, match=message):
        call_command("seed_demo", actor="demo_admin", journey=True, stdout=StringIO())
    assert not ElectronicSignature.objects.exists() and Lot.objects.count() == 1
    assert AuditEvent.objects.count() == events


def seed_demo_first_lot():
    from core.demo_laboratory import FIRST_LOT

    return FIRST_LOT


def check_container_lots():
    from analytical import gates
    from quality import certificates, reliance
    from sampling import containers

    resin_a = Lot.objects.get(number="SYNTHETIC-LOT-RESIN-A")
    resin_b = Lot.objects.get(number="SYNTHETIC-LOT-RESIN-B")
    a, b = containers.coverage(resin_a), containers.coverage(resin_b)
    for lot, samples in [(resin_a, 7), (resin_b, 5)]:
        assert (
            lot.samples.filter(
                receipt__status="accepted", receipt__location__code="SYNTHETIC-RESIN-STORE"
            ).count()
            == samples
        )
    assert len(a.individuals) == 6 and len(b.individuals) == 5
    assert len(a.composites) == 1 and len(next(iter(a.composites.values()))) == 3
    report = gates.lot_evidence(resin_a)
    assert report["container_checks"][0]["count"] == 5
    assert len(report["supplementary_results"]) == 1
    assert any("Container C6" in hold for hold in report["blockers"])
    (statement,) = certificates.lot_summary(resin_a)
    line = statement["certificate"].results.get()
    assert line.test_code == "identity" and line.conforms
    assert "each sampled container" in reliance.proposal_refusal(resin_a, line)
    assert resin_b.sampling_records.get().deviation_review.status == "accepted"
    assert any("1 more container" in hold for hold in gates.lot_blockers(resin_b))
    assert not dashboard.lots_with_results_reviewed(
        Lot.objects.filter(pk__in=[resin_a.pk, resin_b.pk])
    ).exists()
