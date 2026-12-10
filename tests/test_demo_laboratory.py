"""The demonstration reset seeds a laboratory with work at every step: each queue it names holds
seeded records, counted by the same filters as the dashboard and the lists it opens."""

from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from analytical import holding
from analytical.models import AnalyticalTest, Investigation
from core.models import AuditEvent, ElectronicSignature, RuleSet
from laboratory.eligibility import equipment_filter, equipment_queryset, reagent_filter
from laboratory.models import Calibration, ReagentLot, TrainingRecord
from monitoring import services as monitoring
from monitoring.models import Sample as MonitoringSample
from planning import services as planning
from quality import dashboard
from quality.models import Lot
from stability.models import Pull
from stability.views import _pull_filter
from validation.models import PeriodicReview, ReviewFinding

pytestmark = pytest.mark.django_db(transaction=True)
PASSWORD = "Synthetic-demo-password-2026!"
PIN = "84621357"
ADMIN_PASSWORD = "Synthetic-demo-admin-password-2026!"
ADMIN_PIN = "51739264"
ACCOUNTS = ("analyst", "reviewer", "quality", "config_author", "auditor", "admin")


@pytest.fixture
def demo_env(settings, monkeypatch):
    settings.DEBUG = False  # The hosted demonstration runs without DEBUG.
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
    call_command(
        "reset_demo", interactive=False, publish_accounts=True, stdout=output, stderr=StringIO()
    )
    printed = output.getvalue()
    assert "Synthetic demonstration laboratory seeded" in printed
    assert PIN not in printed and ADMIN_PIN not in printed
    people = {key: django_user_model.objects.get(username=f"demo_{key}") for key in ACCOUNTS}

    # The configuration is approved by demo_quality, who drafted none of it.
    assert not RuleSet.objects.exclude(status="approved").exists()
    configuration = (
        "core.ruleset",
        "catalog.methodrevision",
        "catalog.specificationrevision",
        "sampling.samplingplanrevision",
    )
    approvals = ElectronicSignature.objects.filter(object_type__in=configuration)
    assert approvals.count() >= 5 + 5 + 5  # rule sets, specifications, plans, and methods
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
    assert lanes["Awaiting sampling"] == 1
    assert lanes["Tests open"] == 7  # three of 0003, the returned one, three of 0005
    assert lanes["Out of specification, investigation open"] == 1
    assert lanes["Awaiting review"] == 5
    assert lanes["All results reviewed"] == 1
    assert lanes["Blocked by an investigation"] == 1
    assert lanes["Certificates to issue"] == 1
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
    assert Investigation.objects.exclude(phase="closed").count() == 1
    assert dict(Lot.objects.exclude(state="quarantine").values_list("number", "state")) == {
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
    review = PeriodicReview.objects.get(state="open")
    assert ReviewFinding.objects.filter(review=review, state="open").count() == 1

    # Each account opens the present dashboard, and the published accounts are locked as before.
    for key in ACCOUNTS:
        client.force_login(people[key])
        assert client.get(reverse("quality:dashboard")).status_code == 200
        if key != "admin":
            people[key].refresh_from_db()
            assert people[key].credentials_locked
    client.force_login(people["analyst"])
    page = client.get(reverse("planning:work_list") + "?due=overdue").content.decode()
    assert "SYNTHETIC-LOT-0003" in page

    # seed_demo --journey on the seeded demonstration leaves it unchanged.
    events = AuditEvent.objects.count()
    again = StringIO()
    call_command("seed_demo", actor="demo_admin", journey=True, stdout=again, stderr=StringIO())
    assert "already seeded" in again.getvalue() and AuditEvent.objects.count() == events
