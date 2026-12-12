"""The demonstration laboratory's monitoring: work waiting, made through the services."""

import pytest
from django.core.exceptions import PermissionDenied

from core.demo_laboratory.monitoring import seed_monitoring
from core.models import ElectronicSignature
from monitoring import schedules, services
from monitoring.models import Level, Sample
from tests.demo_laboratory_support import PIN, seeded_context

pytestmark = pytest.mark.django_db(transaction=True)


def test_monitoring_work_waits(settings, monkeypatch):
    ctx = seeded_context(settings, monkeypatch)
    made = seed_monitoring(ctx)

    waiting = Sample.objects.filter(state=Sample.State.AWAITING_REVIEW)
    assert list(waiting) == [made["sample"]]
    beyond = list(services.excursions())
    assert [r.level for r in beyond] == [Level.ALERT]
    assert list(services.open_excursions()) == beyond

    schedule = made["schedule"]
    assert schedule.ended_at is None
    assert schedules.standing(schedule, ctx.today).next_due.state == schedules.UPCOMING
    assert not schedules.missed_periods(schedule, ctx.today)

    signature = ElectronicSignature.objects.get(
        object_type__icontains="limits", object_id=str(made["limits"].pk), meaning="approved"
    )
    assert signature.signer == ctx.people["quality"]
    assert made["limits"].drafted_by == ctx.people["config_author"]

    with pytest.raises(PermissionDenied):
        services.review_sample(
            actor=ctx.people["analyst"],
            pin=PIN,
            sample=made["sample"],
            expected_revision=made["sample"].revision,
            reason=ctx.reason("self-review"),
        )
    assert services.review_denial(ctx.people["analyst"], made["sample"])
