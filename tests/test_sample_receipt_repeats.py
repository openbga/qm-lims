"""A sample held by its receipt takes no repeat or resample, through the production adapters; an
open investigation keeps an accepted sample from disposal."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from analytical import services as analytical
from analytical.models import AnalyticalTest
from quality.models import Lot
from sampling import receipts
from stability import services as stability

from .test_integrated_journey import PIN
from .test_test_not_completed import (
    assess,
    authorize,
    fresh,
    new_sample,
    not_completed,
    observe,
    review,
    submit,
    world,  # noqa: F401
)

pytestmark = pytest.mark.django_db(transaction=True)


def store(data):
    return stability.record_location(
        actor=data["people"]["receiver"],
        code="SYN-NC-FRIDGE",
        name="Synthetic sample refrigerator",
        condition="2–8 °C",
        reason="Synthetic register",
    )


def receive(data, sample, location, ok=True):
    return receipts.record_receipt(
        actor=data["people"]["receiver"],
        sample=sample,
        received_at=timezone.now(),
        quantity=Decimal("10"),
        identity_ok=True,
        container_ok=ok,
        quantity_ok=True,
        condition="kept",
        location=location,
        observations="" if ok else "Cap loose on arrival (synthetic).",
    )


def decide(data, receipt, accept):
    receipt.refresh_from_db()
    return receipts.assess_receipt(
        actor=data["people"]["approver"],
        pin=PIN,
        receipt=receipt,
        expected_revision=receipt.revision,
        accept=accept,
        reason="Synthetic assessment",
    )


def test_a_test_is_not_repeated_on_a_sample_whose_receipt_holds_it(world):  # noqa: F811
    assay = world["assay"]
    observe(world, assay, "99.50")  # one replicate, then the sample is lost
    spare = new_sample(world, "SYN-NC-S002")
    pending = receive(world, spare, store(world), ok=False)
    assert list(analytical.repeat_samples(fresh(assay))) == []
    with pytest.raises(ValidationError, match="holds no tests of its own"):
        not_completed(world, assay, repeat="sample", sample=spare)
    assert fresh(assay).state == AnalyticalTest.State.OPEN
    decide(world, pending, accept=True)
    assert list(analytical.repeat_samples(fresh(assay))) == [spare]
    closed = not_completed(world, assay, repeat="sample", sample=spare)
    assert AnalyticalTest.objects.get(parent=closed).sample_id == spare.pk


def test_a_resample_is_not_authorized_on_a_sample_held_by_its_receipt(world, client):  # noqa: F811
    assay = world["assay"]
    observe(world, assay, "97.10", "97.30")
    _, investigation = submit(world, assay)
    review(world, assay)
    assess(world, investigation)
    held = new_sample(world, "SYN-NC-S005")
    pending = receive(world, held, store(world), ok=False)
    client.force_login(world["people"]["approver"])
    page = client.get(reverse("analytical:authorize", args=[investigation.pk])).content.decode()
    assert "SYN-NC-S005" not in page  # not offered: the signature would refuse it
    with pytest.raises(ValidationError, match="awaits quality assessment"):
        authorize(world, investigation, kind="resample", sample=held)
    decide(world, pending, accept=False)
    with pytest.raises(ValidationError, match="rejected on receipt"):
        authorize(world, investigation, kind="resample", sample=held)
    other = new_sample(world, "SYN-NC-S006")
    page = client.get(reverse("analytical:authorize", args=[investigation.pk])).content.decode()
    assert "SYN-NC-S006" in page
    resample = authorize(world, investigation, kind="resample", sample=other)
    assert resample.sample_id == other.pk and resample.kind == "resample"


def test_an_open_investigation_keeps_an_accepted_sample(world):  # noqa: F811
    assay, sample = world["assay"], world["sample"]
    observe(world, assay, "97.10", "97.30")
    _, investigation = submit(world, assay)
    # A lot is not rejected while an investigation is open; the disposal checks it anyway,
    # through the production adapter, for a lot it is given as decided.
    lot = Lot.objects.get(pk=world["lot"].pk)
    lot.state = "rejected"
    assert receipts.disposal_blockers(sample, lot) == [
        f"{investigation.label} is open on lot {lot.number}: its tests may be repeated on this "
        "sample."
    ]
    with pytest.raises(ValidationError, match="in quarantine"):
        receipts.dispose_sample(
            actor=world["people"]["analyst"], sample=sample, method="Waste", reason="Not needed"
        )
