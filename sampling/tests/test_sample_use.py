"""The quantity of a lot sample each test used, from the sample or one of its aliquots: counted
against what is left, withdrawn when recorded in error, kept by the database as recorded, and
shown on the sample, the aliquot and the lot record."""

import json
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.urls import reverse
from django.utils import timezone

from analytical import sample_use
from analytical import services as analytical
from analytical.gates import data_author_ids
from analytical.models import AnalyticalTest, SampleUse, SampleUseWithdrawal
from core.models import AuditEvent
from laboratory.tests.helpers import run_interleaved
from quality.models import Lot
from sampling import aliquots, receipts
from sampling.models import SampleAliquot

from .test_aliquots import received, reject, take  # noqa: F401
from .test_sample_receipt import receive, second_lot
from .test_services import assign, ready, sample  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def in_testing(people, received):  # noqa: F811
    """The received sample (55.5 g) with its required tests assigned and still open."""
    created, holds = analytical.assign_tests(
        actor=people["analyst"], sample=received["sample"], reason="Required tests"
    )
    assert created and not holds
    return {**received, "tests": created}


def use(people, data, actor="analyst", test=None, **changes):
    fields = {
        "actor": people[actor],
        "test": test or data["tests"][0],
        "source": "sample",
        "quantity": Decimal("250"),
        "quantity_unit": "mg",
        "used_at": timezone.now(),
        "note": "Weighed for preparation 1 (synthetic)",
    }
    fields.update(changes)
    return sample_use.record_use(**fields)


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def test_a_test_records_the_quantity_it_used_from_the_sample_or_an_aliquot(people, in_testing):
    test = in_testing["tests"][0]
    lot_revision = Lot.objects.get(pk=in_testing["lot"].pk).revision
    aliquot = take(people, in_testing)  # 10 g
    first = use(people, in_testing)
    assert first.sample == in_testing["sample"] and first.aliquot is None
    assert first.amount == "250 mg" and first.taken_from == "SYN-S-1"
    # The quantity received less the aliquot and the use, in the unit received, exactly.
    assert aliquots.left(in_testing["sample"]) == Decimal("45.25")
    second = use(
        people, in_testing, source=f"aliquot-{aliquot.pk}", quantity=Decimal("2"), quantity_unit="g"
    )
    assert second.taken_from == "SYN-S-1-A1"
    assert aliquots.aliquot_left(aliquot) == Decimal("8")
    assert aliquots.left(in_testing["sample"]) == Decimal("45.25")  # an aliquot's use stays there
    assert sample_use.summary(sample_use.of_test(test)) == "250 mg of SYN-S-1; 2 g of SYN-S-1-A1"
    # Each use advances the test's and the lot's revisions and is audited on the test.
    assert fresh(test).revision == test.revision + 2
    assert Lot.objects.get(pk=in_testing["lot"].pk).revision == lot_revision + 2
    event = AuditEvent.objects.filter(action="sample_use.recorded", object_id=str(test.pk)).get(
        after__sample_use=second.pk
    )
    assert event.actor == people["analyst"] and event.after["taken_from"] == "SYN-S-1-A1"
    assert event.after["left"] == "8" and event.after["left_unit"] == "g"
    # Recording what a test used is part of its data: the recorder does not review it.
    assert people["analyst"].pk in data_author_ids(test)
    # What the test may take from, as its form offers it.
    found = {s.key: s for s in sample_use.sources(test)}
    assert found["sample"].label == "Sample SYN-S-1 · 45.25 g left"
    assert found[f"aliquot-{aliquot.pk}"].label == "Aliquot SYN-S-1-A1 · 8 g left"


def test_a_use_never_takes_more_than_is_left(people, in_testing):
    aliquot = take(people, in_testing, quantity=Decimal("50"))  # 5.5 g left of the sample
    with pytest.raises(ValidationError, match="Only 5.5 g is left of SYN-S-1"):
        use(people, in_testing, quantity=Decimal("5.5001"), quantity_unit="g")
    with pytest.raises(ValidationError, match="Only 50 g is left of SYN-S-1-A1"):
        use(people, in_testing, source=f"aliquot-{aliquot.pk}", quantity=Decimal("50001"))
    use(people, in_testing, quantity=Decimal("5.5"), quantity_unit="g")
    # Nothing left of the sample: no aliquot is taken from it, and no test takes from it.
    assert aliquots.left(in_testing["sample"]) == 0
    assert aliquots.take_refusal(in_testing["sample"]) == (
        "Nothing is left of sample SYN-S-1 to take an aliquot from."
    )
    with pytest.raises(ValidationError, match="Nothing is left of sample SYN-S-1"):
        use(people, in_testing, quantity=Decimal("1"))
    # The aliquot is offered still; the sample with its reason.
    found = {s.key: s for s in sample_use.sources(in_testing["tests"][0])}
    assert found["sample"].refusal == "Nothing is left of sample SYN-S-1."
    assert found[f"aliquot-{aliquot.pk}"].refusal is None


def test_a_use_is_refused_when_it_cannot_be_true(people, in_testing):
    with pytest.raises(ValidationError, match="SYN-S-1 is counted in g: give the quantity in mg"):
        use(people, in_testing, quantity_unit="mL")
    with pytest.raises(ValidationError, match="more than zero"):
        use(people, in_testing, quantity=Decimal("0"))
    with pytest.raises(ValidationError, match="at most 4 decimals"):
        use(people, in_testing, quantity=Decimal("1.00001"))
    with pytest.raises(ValidationError, match="future"):
        use(people, in_testing, used_at=timezone.now() + timedelta(hours=1))
    with pytest.raises(ValidationError, match="before the sample was received"):
        use(people, in_testing, used_at=in_testing["receipt"].received_at - timedelta(minutes=1))
    # Entered to the minute, a time in the minute the sample arrived is accepted.
    same_minute = use(
        people,
        in_testing,
        used_at=in_testing["receipt"].received_at.replace(second=0, microsecond=0),
    )
    sample_use.withdraw_use(actor=people["analyst"], use=same_minute, reason="Check only")
    aliquot = take(people, in_testing)
    with pytest.raises(ValidationError, match="before the aliquot was taken"):
        use(
            people,
            in_testing,
            source=f"aliquot-{aliquot.pk}",
            used_at=aliquot.taken_at - timedelta(minutes=1),
        )
    with pytest.raises(ValidationError, match="Choose the sample or one of its aliquots"):
        use(people, in_testing, source="aliquot-x")
    # An aliquot of another lot's sample is not this test's.
    other = second_lot(people, in_testing["ready"], "SYN-LOT-A2")
    elsewhere = sample(people, other, reference="SYN-S-B").sample
    receive(people, elsewhere, in_testing["at"])
    foreign = take(people, {"sample": elsewhere, "at": in_testing["at"]})
    with pytest.raises(ValidationError, match="Choose sample SYN-S-1 or one of its aliquots"):
        use(people, in_testing, source=f"aliquot-{foreign.pk}")
    # Only an analyst records it; quality does not.
    with pytest.raises(PermissionDenied):
        use(people, in_testing, actor="approver")
    # Nothing is taken from an aliquot withdrawn or disposed of.
    withdrawn = take(people, in_testing, quantity=Decimal("1"))
    aliquots.withdraw_aliquot(actor=people["analyst"], aliquot=withdrawn, reason="Typed twice")
    with pytest.raises(ValidationError, match="SYN-S-1-A2 was withdrawn"):
        use(people, in_testing, source=f"aliquot-{withdrawn.pk}")
    assert SampleUse.objects.count() == 1


def test_a_used_up_aliquot_still_takes_the_uses_that_used_it_up(people, in_testing):
    aliquot = take(people, in_testing, quantity=Decimal("2"))
    aliquots.use_up_aliquot(actor=people["analyst"], aliquot=aliquot, reason="Used for assay")
    found = use(
        people, in_testing, source=f"aliquot-{aliquot.pk}", quantity=Decimal("2"), quantity_unit="g"
    )
    assert found.aliquot == aliquot and aliquots.aliquot_left(aliquot) == 0
    with pytest.raises(ValidationError, match="Nothing is left of aliquot SYN-S-1-A1"):
        use(people, in_testing, source=f"aliquot-{aliquot.pk}", quantity=Decimal("1"))


def test_a_use_recorded_in_error_is_withdrawn_and_counts_as_left_again(people, in_testing):
    test = in_testing["tests"][0]
    wrong = use(people, in_testing, quantity=Decimal("5"), quantity_unit="g")
    assert aliquots.left(in_testing["sample"]) == Decimal("50.5")
    with pytest.raises(ValidationError, match="A reason is required"):
        sample_use.withdraw_use(actor=people["analyst"], use=wrong, reason=" ")
    with pytest.raises(PermissionDenied):
        sample_use.withdraw_use(actor=people["approver"], use=wrong, reason="Typed")
    revision = fresh(test).revision
    withdrawal = sample_use.withdraw_use(actor=people["analyst"], use=wrong, reason="Typed 5 g")
    assert withdrawal.use == wrong and withdrawal.withdrawn_by == people["analyst"]
    assert aliquots.left(in_testing["sample"]) == Decimal("55.5")
    assert fresh(test).revision == revision + 1
    assert sample_use.summary(sample_use.of_test(test)) == ""
    event = AuditEvent.objects.get(action="sample_use.withdrawn", object_id=str(test.pk))
    assert event.reason == "Typed 5 g" and event.after["quantity"] == "5"
    with pytest.raises(ValidationError, match="already withdrawn"):
        sample_use.withdraw_use(actor=people["analyst"], use=wrong, reason="Again")
    # The use stays in the test's record, marked withdrawn.
    (kept,) = sample_use.of_test(test)
    assert sample_use.withdrawal_of(kept) == withdrawal


def test_nothing_is_recorded_once_the_lot_left_quarantine(people, in_testing):
    recorded = use(people, in_testing)
    reject(people, in_testing["lot"])
    test = fresh(in_testing["tests"][0])
    assert "no longer in quarantine" in sample_use.record_refusal(test)
    with pytest.raises(ValidationError, match="no longer in quarantine"):
        use(people, in_testing, test=test)
    with pytest.raises(ValidationError, match="no longer in quarantine"):
        sample_use.withdraw_use(actor=people["analyst"], use=recorded, reason="Late")
    assert not SampleUseWithdrawal.objects.exists()


def test_whoever_withdraws_a_use_is_an_author_of_the_test(people, in_testing):
    test = in_testing["tests"][0]
    recorded = use(people, in_testing)
    assert people["dual"].pk not in data_author_ids(test)
    sample_use.withdraw_use(actor=people["dual"], use=recorded, reason="Typed")
    assert {people["analyst"].pk, people["dual"].pk} <= data_author_ids(test)
    event = AuditEvent.objects.get(action="sample_use.withdrawn", object_id=str(test.pk))
    assert event.actor == people["dual"]
    assert event.after["left"] == "55.5" and event.after["left_unit"] == "g"


def test_a_use_and_the_withdrawal_of_its_aliquot_at_once_never_both_happen(
    people, in_testing, monkeypatch
):
    aliquot = take(people, in_testing)
    # The use holds the lot while it reads what is left of the aliquot; the withdrawal queues on
    # the lot and then finds the aliquot used by the test.
    outcome = run_interleaved(
        monkeypatch,
        aliquots,
        "uses",
        lambda: use(people, in_testing, source=f"aliquot-{aliquot.pk}"),
        lambda: aliquots.withdraw_aliquot(actor=people["analyst"], aliquot=aliquot, reason="Typed"),
    )
    assert isinstance(outcome["first"], SampleUse), outcome
    assert isinstance(outcome["second"], ValidationError), outcome
    assert "used aliquot SYN-S-1-A1" in " ".join(outcome["second"].messages)
    assert aliquots.state(aliquot) == aliquots.State.STORED


def test_an_aliquot_a_test_used_is_not_withdrawn(people, in_testing):
    aliquot = take(people, in_testing)
    used = use(people, in_testing, source=f"aliquot-{aliquot.pk}")
    refusal = aliquots.withdraw_refusal(aliquot)
    assert refusal == (
        f"{in_testing['tests'][0].label} used aliquot SYN-S-1-A1, so it exists: record it used "
        "up or dispose of it."
    )
    with pytest.raises(ValidationError, match="used aliquot SYN-S-1-A1"):
        aliquots.withdraw_aliquot(actor=people["analyst"], aliquot=aliquot, reason="Typed")
    # Once that use is withdrawn too, the aliquot can be.
    sample_use.withdraw_use(actor=people["analyst"], use=used, reason="Wrong aliquot")
    aliquots.withdraw_aliquot(actor=people["analyst"], aliquot=aliquot, reason="Typed")
    assert aliquots.left(in_testing["sample"]) == Decimal("55.5")


def test_the_database_keeps_uses_as_recorded(people, in_testing):
    """The database refuses, on its own, a change to a use or a withdrawal, a use naming
    another sample than its test's, an aliquot of another sample, an aliquot withdrawn and a
    use or withdrawal on a test that is not open."""
    aliquot = take(people, in_testing)
    recorded = use(people, in_testing)
    kept = use(people, in_testing, quantity=Decimal("1"), quantity_unit="g")
    withdrawal = sample_use.withdraw_use(actor=people["analyst"], use=recorded, reason="Typed")
    for change in (
        lambda: SampleUse.objects.filter(pk=kept.pk).update(quantity=Decimal("2")),
        lambda: SampleUse.objects.filter(pk=kept.pk).delete(),
        lambda: SampleUseWithdrawal.objects.filter(pk=withdrawal.pk).update(reason="Other"),
        lambda: SampleUseWithdrawal.objects.filter(pk=withdrawal.pk).delete(),
    ):
        with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
            change()
    test = in_testing["tests"][0]
    other = second_lot(people, in_testing["ready"], "SYN-LOT-A2")
    elsewhere = sample(people, other, reference="SYN-S-B").sample
    receive(people, elsewhere, in_testing["at"])
    foreign = take(people, {"sample": elsewhere, "at": in_testing["at"]})
    row = {
        "test": test,
        "sample": in_testing["sample"],
        "quantity": Decimal("1"),
        "quantity_unit": "g",
        "used_at": timezone.now(),
        "recorded_by": people["analyst"],
    }
    refused = [
        ({**row, "sample": elsewhere}, "names the sample of a test of a lot"),
        ({**row, "sample": None}, "names the sample of a test of a lot"),
        ({**row, "aliquot": foreign}, "aliquot of the test's own sample"),
    ]
    withdrawn = take(people, in_testing, quantity=Decimal("1"))
    aliquots.withdraw_aliquot(actor=people["analyst"], aliquot=withdrawn, reason="Typed")
    refused.append(({**row, "aliquot": withdrawn}, "disposed of or withdrawn"))
    for fields, message in refused:
        with pytest.raises(DatabaseError, match=message), transaction.atomic():
            SampleUse.objects.create(**fields)
    # An aliquot is named only with its sample, also where no trigger would say so.
    with pytest.raises(IntegrityError, match="analytical_sample_use_aliquot_sample"):
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    "ALTER TABLE analytical_sampleuse DISABLE TRIGGER analytical_sample_use_guard"
                )
            SampleUse.objects.create(**{**row, "sample": None}, aliquot=aliquot)
    standing = SampleUse.objects.create(**row, aliquot=aliquot)
    with transaction.atomic():
        AnalyticalTest.objects.filter(pk=test.pk).update(state="superseded")
    with pytest.raises(DatabaseError, match="open test"), transaction.atomic():
        SampleUse.objects.create(**row)
    with pytest.raises(DatabaseError, match="while its test is open"), transaction.atomic():
        SampleUseWithdrawal.objects.create(
            use=standing, reason="Typed", withdrawn_by=people["analyst"]
        )


def test_a_use_and_an_aliquot_at_once_never_take_more_than_is_left(people, in_testing, monkeypatch):
    # The use holds the lot and the sample while it reads what is left; the aliquot queues on
    # the lot and finds only what the use left.
    outcome = run_interleaved(
        monkeypatch,
        aliquots,
        "uses",
        lambda: use(people, in_testing, quantity=Decimal("30"), quantity_unit="g"),
        lambda: take(people, in_testing, quantity=Decimal("30")),
    )
    assert isinstance(outcome["first"], SampleUse), outcome
    assert isinstance(outcome["second"], ValidationError), outcome
    assert "Only 25.5 g is left" in " ".join(outcome["second"].messages)
    assert not SampleAliquot.objects.exists()


def test_two_tests_using_the_sample_at_once_never_take_more_than_is_left(
    people, in_testing, monkeypatch
):
    first, second = in_testing["tests"][:2]
    outcome = run_interleaved(
        monkeypatch,
        aliquots,
        "uses",
        lambda: use(people, in_testing, test=first, quantity=Decimal("30"), quantity_unit="g"),
        lambda: use(people, in_testing, test=second, quantity=Decimal("30"), quantity_unit="g"),
    )
    assert isinstance(outcome["first"], SampleUse), outcome
    assert isinstance(outcome["second"], ValidationError), outcome
    assert "Only 25.5 g is left of SYN-S-1" in " ".join(outcome["second"].messages)
    assert SampleUse.objects.count() == 1


def test_the_sample_the_aliquot_and_the_lot_record_show_what_tests_used(client, people, in_testing):
    from reporting import lot_record
    from tests.test_lot_record_export import unpack

    aliquot = take(people, in_testing)
    use(
        people,
        in_testing,
        source=f"aliquot-{aliquot.pk}",
        quantity=Decimal("1.5"),
        quantity_unit="g",
    )
    wrong = use(people, in_testing)
    sample_use.withdraw_use(actor=people["analyst"], use=wrong, reason="Typed")
    client.force_login(people["reviewer"])
    page = client.get(
        reverse("sampling:sample_detail", args=[in_testing["sample"].pk])
    ).content.decode()
    assert "Left after aliquots and tests" in page and "45.5 g" in page
    assert "Used by tests" in page and "1.5 g" in page and "Withdrawn" in page
    page = client.get(reverse("sampling:aliquot_detail", args=[aliquot.pk])).content.decode()
    assert "Left after aliquots and tests" in page and "8.5 g" in page
    assert in_testing["tests"][0].label in page
    package = lot_record.export_lot_record(
        actor=people["approver"], lot_pk=in_testing["lot"].pk, purpose="Synthetic record check"
    )
    record = json.loads(unpack(package)[2]["record.json"])
    sections = {s["key"]: s for s in record["sections"]}
    assert sorted(r["fields"]["quantity"] for r in sections["sample_uses"]["records"]) == [
        "1.5000",
        "250.0000",
    ]
    assert [r["fields"]["reason"] for r in sections["sample_use_withdrawals"]["records"]] == [
        "Typed"
    ]


def test_a_sample_disposed_of_takes_no_use(people, in_testing):
    recorded = use(people, in_testing)
    assert receipts.disposal_blockers(in_testing["sample"])  # the lot is in quarantine
    reject(people, in_testing["lot"])
    receipts.dispose_sample(
        actor=people["analyst"],
        sample=in_testing["sample"],
        method="Discarded (synthetic)",
        reason="Lot decided",
    )
    found = {s.key: s for s in aliquots.sources(in_testing["sample"])}
    assert found["sample"].refusal == "Sample SYN-S-1 was disposed of."
    assert recorded.sample == in_testing["sample"]
