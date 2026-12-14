"""The demonstration laboratory's lots: one at every step of the QC flow."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.utils import timezone

from analytical import holding
from analytical import services as analytical
from analytical.models import AnalyticalTest, Investigation
from core.demo_laboratory.lots import Lots, seed_lots
from core.models import ElectronicSignature
from planning import services as planning
from quality.dashboard import lot_queues
from reporting.models import Report
from sampling.models import SamplingRecord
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


def test_new_demo_plan_accepts_the_sampling_form_during_its_first_minute(
    client, settings, monkeypatch
):
    # The browser submits whole minutes. A reset at 46 seconds past the minute
    # must not leave a just-approved demonstration plan unusable until the next one.
    now = timezone.now().replace(second=46, microsecond=123456)
    with patch.object(timezone, "now", return_value=now):
        ctx = seeded_context(settings, monkeypatch)
        lots = Lots(ctx)
        lot = lots.receive("0002")
        lots.assign(lot)
        client.force_login(ctx.people["analyst"])
        url = reverse("sampling:sampling_new", args=[lot.pk])
        current = timezone.localtime(now).replace(second=0, microsecond=0)
        minute = current.strftime("%Y-%m-%dT%H:%M")
        page = client.get(url)
        assert f'name="sampled_at" value="{minute}"' in page.content.decode()
        data = {
            "reference": "SYN-FIRST-MINUTE",
            "location": "Synthetic device line",
            "containers_total": "10",
            "containers_sampled": "8",
            "container_ids": ", ".join(f"C{n}" for n in range(1, 9)),
            "quantity": "8",
            "quantity_unit": "units",
            "reason": "Synthetic sampling after a reset",
        }
        previous = (current - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M")
        early = client.post(url, {**data, "sampled_at": previous})
        assert "is not effective at this sampling time" in early.content.decode()
        assert not SamplingRecord.objects.filter(lot=lot).exists()
        saved = client.post(url, {**data, "sampled_at": minute})
        assert saved.status_code == 302
        record = SamplingRecord.objects.get(lot=lot)
        assert record.sampled_at == current
        assert record.plan_revision.effective_from == current
        approval = ElectronicSignature.objects.get(
            object_type="sampling.samplingplanrevision",
            object_id=str(record.plan_revision_id),
            meaning="approved",
        )
        assert approval.signer == ctx.people["quality"]
        assert approval.signed_at == now
