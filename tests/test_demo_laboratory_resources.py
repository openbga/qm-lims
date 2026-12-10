"""The demonstration laboratory's resources: calibrations, reagent lots and training waiting."""

import pytest
from django.core.exceptions import PermissionDenied

from core.demo_laboratory.resources import seed_resources
from core.models import ElectronicSignature
from laboratory import services
from laboratory.eligibility import equipment_filter, equipment_queryset, reagent_filter
from laboratory.models import Calibration, Equipment, ReagentLot, TrainingRecord
from tests.demo_laboratory_support import seeded_context

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def seeded(settings, monkeypatch):
    ctx = seeded_context(settings, monkeypatch)
    return ctx, seed_resources(ctx)


def _signers(obj):
    return set(
        ElectronicSignature.objects.filter(
            object_type=obj._meta.label_lower, object_id=str(obj.pk)
        ).values_list("signer__username", flat=True)
    )


def test_calibration_due_within_thirty_days_is_listed(seeded):
    ctx, made = seeded
    due = equipment_filter(equipment_queryset(ctx.today), "due_soon", ctx.today)
    assert list(due) == [made["equipment_due_soon"]]
    assert due.get().state == Equipment.State.IN_SERVICE
    accepted = made["equipment_due_soon"].calibrations.get()
    assert accepted.state == Calibration.State.ACCEPTED
    assert _signers(accepted) == {"demo_reviewer"}


def test_calibration_awaits_acceptance_by_someone_else(seeded):
    ctx, made = seeded
    awaiting = Calibration.objects.filter(state=Calibration.State.RECORDED)
    assert list(awaiting) == [made["calibration_awaiting"]]
    assert awaiting.get().recorded_by == ctx.people["analyst"]
    assert not _signers(awaiting.get())
    # The meter stays fit on its earlier accepted calibration.
    assert made["equipment_awaiting_calibration"].calibrations.count() == 2


def test_the_recorder_cannot_accept_their_own_calibration(seeded):
    ctx, made = seeded
    calibration = made["calibration_awaiting"]
    with pytest.raises(PermissionDenied):
        services.accept_calibration(
            actor=ctx.people["analyst"],
            pin=ctx.pin("analyst"),
            calibration=calibration,
            expected_revision=calibration.revision,
            reason="Not allowed",
        )
    calibration.refresh_from_db()
    assert calibration.state == Calibration.State.RECORDED


def test_reagent_lots_await_release_and_expire_soon(seeded):
    ctx, made = seeded
    assert list(ReagentLot.objects.filter(state="received")) == [made["lot_awaiting_release"]]
    assert made["lot_awaiting_release"].recorded_by == ctx.people["analyst"]
    expiring = reagent_filter(ReagentLot.objects.all(), "expiring", ctx.today)
    assert list(expiring) == [made["lot_expiring"]]
    assert _signers(made["lot_expiring"]) == {"demo_reviewer"}
    assert not _signers(made["lot_awaiting_release"])


def test_training_awaits_the_trainee_acknowledgement(seeded):
    ctx, made = seeded
    waiting = TrainingRecord.objects.filter(state=TrainingRecord.State.RECORDED)
    assert list(waiting) == [made["training"]]
    assert waiting.get().trainee == ctx.people["analyst"]
    assert waiting.get().recorded_by == ctx.people["quality"]
