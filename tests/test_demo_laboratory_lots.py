"""The demonstration laboratory's lots: one at every step of the QC flow."""

from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from analytical import holding
from analytical import services as analytical
from analytical.models import AnalyticalTest, Investigation
from core.demo_laboratory.lots import seed_lots
from core.models import ElectronicSignature
from planning import services as planning
from quality.dashboard import lot_queues
from reporting.models import Report
from tests.demo_laboratory_support import seeded_context

pytestmark = pytest.mark.django_db(transaction=True)


def test_the_lots_fill_every_queue_of_the_qc_flow(settings, monkeypatch):
    ctx = seeded_context(settings, monkeypatch)
    lots = seed_lots(ctx)
    number = {key: lot.number for key, lot in lots.items()}
    queues = {key: set(qs.values_list("number", flat=True)) for key, qs in lot_queues().items()}
    assert queues["not-assigned"] == {number["0001"]}
    assert queues["awaiting-sampling"] == {number["0002"]}
    assert queues["results-reviewed"] == {number["0007"]}
    assert queues["investigation"] == {number["0006"]}
    assert queues["certificate"] == {number["0009"]}
    assert {key: lot.state for key, lot in lots.items() if lot.state != "quarantine"} == {
        "0008": "released",
        "0009": "released",
        "0010": "rejected",
    }
    assert Report.objects.get(state="issued").lot == lots["0008"]

    analyst, today = ctx.people["analyst"], ctx.today
    work = planning.open_work()
    mine = work.filter(plan__analyst=analyst)
    assert planning.due_filter(mine, "overdue", today).count() == 1
    assert planning.due_filter(mine, "today", today).count() == 1
    assert work.filter(state="open", plan__analyst__isnull=True).count() == 1
    submitted = AnalyticalTest.objects.filter(state="submitted")
    assert submitted.count() == 5  # two of 0004, three of 0006
    assert submitted.filter(conforms=False).get().lot == lots["0006"]
    investigation = Investigation.objects.get()
    assert investigation.phase != "closed" and investigation.lot == lots["0006"]

    returned = AnalyticalTest.objects.get(lot=lots["0004"], state="open")
    assert returned.test_code == "identity" and returned.plan.analyst == analyst
    held = AnalyticalTest.objects.get(lot=lots["0005"], test_code="tamc")
    assert held.state == "open"
    timing = holding.of(held)
    now = timezone.now()
    assert now < timing.start_by <= now + timedelta(hours=24)

    # Every signature is by someone other than the author of what it signs.
    signers = set(ElectronicSignature.objects.values_list("signer__username", flat=True))
    assert "demo_analyst" not in signers and "demo_config_author" not in signers


def test_the_seeded_analyst_cannot_review_their_own_work(settings, monkeypatch):
    ctx = seeded_context(settings, monkeypatch)
    lots = seed_lots(ctx)
    test = AnalyticalTest.objects.filter(lot=lots["0004"], state="submitted").first()
    with pytest.raises((PermissionDenied, ValidationError)):
        analytical.review_test(
            actor=ctx.people["analyst"],
            pin=ctx.pin("analyst"),
            test=test,
            expected_revision=test.revision,
            reason=ctx.reason("self-review attempt"),
        )
