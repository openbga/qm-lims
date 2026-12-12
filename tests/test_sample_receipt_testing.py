"""The receipt of lot samples and the testing of the lot, through the production adapters."""

import json
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from analytical import gates
from analytical import services as analytical
from core.services import approve_rule, save_rule
from quality import services as quality
from reporting import lot_record
from sampling import receipts
from sampling import services as sampling
from stability import services as stability

from .receipts import on_site_receipt
from .test_integrated_journey import (
    PIN,
    assign_and_sample,
    dispose,
    integrated,  # noqa: F401
    observed_test,
)
from .test_lot_record_export import unpack

pytestmark = pytest.mark.django_db(transaction=True)


def store(data):
    return stability.record_location(
        actor=data["people"]["receiver"],
        code="SYN-QC-FRIDGE",
        name="Synthetic QC sample refrigerator",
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
        container_ok=True,
        quantity_ok=ok,
        condition="kept",
        location=location,
        observations="" if ok else "Less than half the container (synthetic).",
    )


def assess(data, receipt, accept):
    return receipts.assess_receipt(
        actor=data["people"]["approver"],
        pin=PIN,
        receipt=receipt,
        expected_revision=receipt.revision,
        accept=accept,
        reason="Synthetic assessment",
    )


def assign_to(data, sample):
    return analytical.assign_tests(
        actor=data["people"]["analyst"], sample=sample, reason="Assign frozen required tests"
    )


def resample(data, reference):
    return sampling.record_sampling(
        actor=data["people"]["analyst"],
        lot=data["lot"],
        reference=reference,
        sampled_at=timezone.now(),
        containers_total=1,
        containers_sampled=1,
        container_ids="SYN-C001",
        quantity=Decimal("10"),
        quantity_unit="g",
        location="Synthetic sampling booth",
        reason="Synthetic sampling again",
    ).sample


def review(data, test):
    return analytical.review_test(
        actor=data["people"]["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Independent original-data review",
    )


def test_a_rejected_sample_answers_for_nothing_and_another_is_tested(integrated, client):  # noqa: F811
    data, people = integrated, integrated["people"]
    first = assign_and_sample(data)
    location = store(data)
    pending = receive(data, first, location, ok=False)
    with pytest.raises(ValidationError, match="awaits quality assessment"):
        assign_to(data, first)
    client.force_login(people["analyst"])
    page = client.get(reverse("analytical:lot_testing", args=[data["lot"].pk])).content.decode()
    assert "awaits quality assessment" in page and "Assign required tests<" not in page
    assess(data, pending, accept=False)
    with pytest.raises(ValidationError, match="rejected on receipt"):
        assign_to(data, first)
    assert not [b for b in gates.lot_blockers(data["lot"]) if first.reference in b]
    assert sampling.lot_blockers(data["lot"]) == [
        "Every sample of the lot was rejected on receipt. Sample the lot again."
    ]
    second = resample(data, "SYN-INTEGRATED-S002")
    receive(data, second, location)
    test, _ = observed_test(data, second, "100.25")
    review(data, test)
    assert gates.lot_blockers(data["lot"]) == []
    assert sampling.lot_blockers(data["lot"]) == []
    # The receiver recorded lot data: the disposition is signed by someone else.
    assert people["receiver"].pk in sampling.lot_author_ids(data["lot"])
    assert dispose(data, people["approver"]).state == "released"
    # Once the lot is decided its accepted sample may go; the rejected one could go before.
    step = receipts.dispose_sample(
        actor=people["analyst"], sample=second, method="Chemical waste", reason="Lot released"
    )
    assert step.from_location == location
    # The lot's record export carries both receipts and the disposal.
    package = lot_record.export_lot_record(
        actor=people["approver"], lot_pk=data["lot"].pk, purpose="Synthetic record check"
    )
    record = json.loads(unpack(package)[2]["record.json"])
    sections = {s["key"]: s for s in record["sections"]}
    statuses = sorted(r["fields"]["status"] for r in sections["sample_receipts"]["records"])
    assert statuses == ["accepted", "rejected"]
    assert [r["fields"]["kind"] for r in sections["sample_custody"]["records"]] == ["disposed"]


def test_an_accepted_deviation_lets_the_sample_be_tested(integrated):  # noqa: F811
    data = integrated
    sample = assign_and_sample(data)
    pending = receive(data, sample, store(data), ok=False)
    with pytest.raises(ValidationError):
        assign_to(data, sample)
    assess(data, pending, accept=True)
    tests, holds = assign_to(data, sample)
    assert holds == [] and [t.test_code for t in tests] == ["assay"]
    with pytest.raises(ValidationError, match="already recorded"):
        receive(data, sample, store_again(data))


def store_again(data):
    return stability.record_location(
        actor=data["people"]["receiver"],
        code="SYN-QC-SHELF",
        name="Synthetic QC shelf",
        condition="15–25 °C",
        reason="Synthetic register",
    )


def test_a_rule_set_requiring_receipt_holds_a_sample_never_received(integrated, client):  # noqa: F811
    data, people = integrated, integrated["people"]
    start = timezone.now() - timedelta(minutes=1)
    rules = save_rule(
        actor=people["author"],
        code="synthetic-integrated",
        segment="chemical",
        policy={
            "required_tests": ["assay"],
            "review_meaning": "reviewed",
            "disposition_meaning": "approved",
            "sample_receipt": "required",
        },
        effective_from=start,
        effective_until=start + timedelta(days=365),
        reason="Receipt before testing",
    )
    rules = approve_rule(
        actor=people["approver"],
        pin=PIN,
        rule=rules,
        expected_revision=rules.revision,
        reason="Independent synthetic policy review",
    )
    data["lot"] = quality.receive_lot(
        actor=people["receiver"],
        number="SYN-INTEGRATED-002",
        material=data["material"].name,
        rules=rules,
        reason="Synthetic integrated receipt",
        receipt=on_site_receipt(),
    )
    sample = assign_and_sample(data)
    with pytest.raises(ValidationError, match="requires the receipt of each sample"):
        assign_to(data, sample)
    client.force_login(people["analyst"])
    page = client.get(reverse("sampling:sample_detail", args=[sample.pk])).content.decode()
    assert "Receipt required" in page
    receive(data, sample, store(data))
    tests, holds = assign_to(data, sample)
    assert holds == [] and len(tests) == 1
