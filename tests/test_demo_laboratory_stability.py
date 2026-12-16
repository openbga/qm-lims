"""The demonstration laboratory's stability study: a pull due now and one awaiting acceptance."""

from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from core.demo_laboratory.lots import Lots
from core.demo_laboratory.stability import seed_programme, seed_stability
from core.models import AuditEvent, ElectronicSignature
from stability import services
from stability.evidence import pull_results
from stability.models import Pull
from stability.programme import DEMO_YEAR_ACTION, programme
from stability.views import _pull_filter
from tests.demo_laboratory_support import seeded_context

pytestmark = pytest.mark.django_db(transaction=True)


def test_yearly_programme_uses_a_labelled_scenario_and_keeps_real_signing_times(
    settings, monkeypatch
):
    ctx = seeded_context(settings, monkeypatch)
    seed = Lots(ctx)
    lots = {}
    for key in ("0003", "0004", "0007", "0008"):
        lot = seed.receive(key)
        seed.assign(lot)
        lot.refresh_from_db()
        lots[key] = lot
    before = timezone.now()
    protocol = seed_programme(ctx, lots)
    signature = ElectronicSignature.objects.get(
        object_type=protocol._meta.label_lower, object_id=str(protocol.pk), meaning="approved"
    )
    assert protocol.author == ctx.people["config_author"]
    assert signature.signer == ctx.people["quality"]
    assert before <= signature.signed_at == protocol.approved_at <= timezone.now()
    marker = AuditEvent.objects.get(action=DEMO_YEAR_ACTION)
    assert marker.object_id == str(protocol.pk)
    assert marker.after["year"] == ctx.today.year - 1
    assert marker.occurred_at >= signature.signed_at
    bottle, blister, earlier, earlier_blister = programme().lines
    assert bottle.status == blister.status == "Due"
    assert not bottle.scenario and not blister.scenario
    assert bottle.unplaced == [lots["0003"]]
    assert bottle.candidates[0][0] == lots["0004"]
    assert blister.candidates[0][0] == lots["0007"]
    assert bottle.total == 0 and bottle.studies[0].study.additional_reason == "change"
    assert earlier.total == 1 and earlier.studies[0].late
    assert earlier.studies[0].study.lot == lots["0008"]
    assert earlier_blister.status == "No eligible lots recorded"
    assert earlier.scenario and "Synthetic scenario year" in earlier.note


def _seed(settings, monkeypatch):
    ctx = seeded_context(settings, monkeypatch)
    lots = Lots(ctx)
    lots.qualify()
    lot = lots.receive("STAB-TEST")
    lots.assign(lot)
    return ctx, seed_stability(ctx, lot)


def test_queue_has_one_due_and_one_awaiting_acceptance(settings, monkeypatch):
    ctx, made = _seed(settings, monkeypatch)
    pulls = Pull.objects.filter(study=made["study"])
    counts = {key: _pull_filter(pulls, key, ctx.today).count() for key in ("due", "pulled")}
    assert counts == {"due": 1, "pulled": 1}
    assert _pull_filter(pulls, "overdue", ctx.today).count() == 0
    assert made["pulled"].state == Pull.State.PULLED


def test_protocol_is_approved_by_quality_not_the_author(settings, monkeypatch):
    ctx, made = _seed(settings, monkeypatch)
    protocol = made["study"].protocol
    assert protocol.author == ctx.people["config_author"]
    signature = ElectronicSignature.objects.get(
        object_type=protocol._meta.label_lower, object_id=str(protocol.pk), meaning="approved"
    )
    assert signature.signer == ctx.people["quality"]
    assert signature.signer != protocol.author


def test_the_puller_cannot_accept_the_pull(settings, monkeypatch):
    ctx, made = _seed(settings, monkeypatch)
    pull = made["pulled"]
    with pytest.raises(PermissionDenied):
        services.accept_pull(
            actor=ctx.people["analyst"],
            pin=ctx.pin("analyst"),
            pull=pull,
            expected_revision=pull.revision,
            reason=ctx.reason("self-acceptance attempt"),
        )
    pull.refresh_from_db()
    assert pull.state == Pull.State.PULLED


def test_the_pulled_time_point_is_tested_and_the_due_one_is_not(settings, monkeypatch):
    ctx, made = _seed(settings, monkeypatch)
    pull = made["pulled"]
    assert made["study"].protocol.specification.code == "syn-housing-incoming"
    blockers, _, outcome = pull_results(pull)
    assert blockers == []
    assert outcome == "conforms"
    assert made["due"].state == Pull.State.SCHEDULED
    assert pull.quantity == Decimal("3")
    assert pull.quantity_unit == "units"
