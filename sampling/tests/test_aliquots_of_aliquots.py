"""Aliquots taken from an aliquot: identified by their lineage, counted against what is left of
the aliquot they came from, refused once it ended, keeping it from being withdrawn while they
stand, offered to the tests of the sample, guarded in the database and shown on the pages."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from analytical import sample_use
from analytical import services as analytical
from core.models import AuditEvent
from laboratory.tests.helpers import run_interleaved
from sampling import aliquots
from sampling.models import AliquotCustody, SampleAliquot
from stability import excursions

from .test_aliquots import excursion, received, reject, take  # noqa: F401
from .test_sample_receipt import place, receive
from .test_services import ready, sample  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def data(received):  # noqa: F811
    """A lot sample received as expected, 55.5 g, in a refrigerator (``received``)."""
    return received


def split(people, parent, actor="analyst", **changes):
    """An aliquot taken from ``parent``: 2 g into the sample's refrigerator, by default."""
    fields = {
        "actor": people[actor],
        "parent": parent,
        "quantity": Decimal("2"),
        "quantity_unit": "g",
        "taken_at": timezone.now(),
        "purpose": "Retest portion (synthetic)",
        "container": "Sterile 10 mL tube",
        "location": parent.location,
    }
    fields.update(changes)
    return aliquots.take_aliquot(**fields)


def test_an_aliquot_of_an_aliquot_is_named_by_its_lineage_and_counted_against_it(people, data):
    first = take(people, data)  # 10 g of the 55.5 g data
    child = split(people, first)
    assert child.identifier == "SYN-S-1-A1-A1" and child.number == 1
    assert child.parent == first and child.sample == data["sample"]
    # It comes out of the aliquot, not out of the sample a second time.
    assert aliquots.aliquot_left(first) == Decimal("8")
    assert aliquots.left(data["sample"]) == Decimal("45.5")
    # A quantity in another unit of the aliquot's kind is converted exactly.
    second = split(people, first, actor="approver", quantity=Decimal("1500.5"), quantity_unit="mg")
    assert second.identifier == "SYN-S-1-A1-A2" and second.amount == "1500.5 mg"
    assert aliquots.aliquot_left(first) == Decimal("6.4995")
    # Numbers run per aliquot and per sample: the next aliquot of the sample is A2.
    assert take(people, data, quantity=Decimal("1")).identifier == "SYN-S-1-A2"
    # An aliquot taken from an aliquot of an aliquot carries the whole lineage.
    grandchild = split(people, child, quantity=Decimal("0.5"))
    assert grandchild.identifier == "SYN-S-1-A1-A1-A1"
    assert aliquots.aliquot_left(child) == Decimal("1.5")
    # The sample lists them in the order of their lineage.
    assert [a.identifier for a in aliquots.of_sample(data["sample"])] == [
        "SYN-S-1-A1",
        "SYN-S-1-A1-A1",
        "SYN-S-1-A1-A1-A1",
        "SYN-S-1-A1-A2",
        "SYN-S-1-A2",
    ]
    assert [a.identifier for a in aliquots.taken_from(first)] == [
        "SYN-S-1-A1-A1",
        "SYN-S-1-A1-A2",
    ]
    event = AuditEvent.objects.get(action="aliquot.taken", object_id=str(child.pk))
    assert event.actor == people["analyst"] and event.reason == "Retest portion (synthetic)"
    assert event.after["taken_from"] == "SYN-S-1-A1" and event.after["sample"] == "SYN-S-1"
    assert event.after["left"] == "8" and event.after["left_unit"] == "g"


def test_an_aliquot_of_an_aliquot_is_refused_when_it_cannot_be_true(people, data):
    first = take(people, data)  # 10 g
    with pytest.raises(ValidationError, match="Only 10 g is left of aliquot SYN-S-1-A1."):
        split(people, first, quantity=Decimal("10.0001"))
    with pytest.raises(
        ValidationError, match="Aliquot SYN-S-1-A1 was taken in g: give the quantity in mg, g"
    ):
        split(people, first, quantity_unit="mL")
    with pytest.raises(ValidationError, match="at most 4 decimals"):
        split(people, first, quantity=Decimal("1.00001"))
    with pytest.raises(ValidationError, match="more than zero"):
        split(people, first, quantity=Decimal("0"))
    with pytest.raises(ValidationError, match="before aliquot SYN-S-1-A1 was taken"):
        split(people, first, taken_at=first.taken_at - timedelta(minutes=1))
    # Within the minute it was taken is not before it: the form gives the time to the minute.
    split(people, first, quantity=Decimal("1"), taken_at=first.taken_at.replace(second=0))
    with pytest.raises(ValidationError, match="future"):
        split(people, first, taken_at=timezone.now() + timedelta(hours=1))
    with pytest.raises(ValidationError, match="what the aliquot is for"):
        split(people, first, purpose=" ")
    with pytest.raises(PermissionDenied):
        split(people, first, actor="reviewer")
    with pytest.raises(ValueError):
        aliquots.take_aliquot(
            actor=people["analyst"],
            sample=data["sample"],
            parent=first,
            quantity=Decimal("1"),
            quantity_unit="g",
            taken_at=timezone.now(),
            purpose="x",
            location=data["at"],
        )
    # All of it may be taken; then nothing more.
    split(people, first, quantity=Decimal("9"))
    assert aliquots.take_from_refusal(first) == (
        "Nothing is left of aliquot SYN-S-1-A1 to take an aliquot from."
    )
    with pytest.raises(ValidationError, match="Nothing is left of aliquot SYN-S-1-A1"):
        split(people, first, quantity=Decimal("1"))
    assert SampleAliquot.objects.count() == 3


@pytest.mark.parametrize("ending", ["used_up", "disposed", "withdrawn"])
def test_nothing_is_taken_from_an_aliquot_that_ended(people, data, ending):
    first = take(people, data)
    if ending == "used_up":
        aliquots.use_up_aliquot(actor=people["analyst"], aliquot=first, reason="Used")
    elif ending == "withdrawn":
        aliquots.withdraw_aliquot(actor=people["analyst"], aliquot=first, reason="Typed twice")
    else:
        reject(people, data["lot"])
        aliquots.dispose_aliquot(
            actor=people["analyst"], aliquot=first, method="Waste", reason="Lot rejected"
        )
    with pytest.raises(ValidationError, match="Aliquot SYN-S-1-A1 was"):
        split(people, first)
    # The database refuses it on its own.
    with pytest.raises(DatabaseError, match="aliquot that ended"), transaction.atomic():
        SampleAliquot.objects.create(
            sample=data["sample"],
            parent=first,
            number=1,
            identifier="SYN-S-1-A1-A1",
            quantity=Decimal("1"),
            quantity_unit="g",
            purpose="x",
            location=data["at"],
            taken_at=timezone.now(),
            taken_by=people["analyst"],
        )


def test_an_aliquot_others_were_taken_from_is_not_withdrawn_while_they_stand(people, data):
    first = take(people, data)
    child = split(people, first)
    assert aliquots.withdraw_refusal(first) == (
        "Aliquot SYN-S-1-A1-A1 was taken from aliquot SYN-S-1-A1, so it exists: record it used "
        "up or dispose of it."
    )
    with pytest.raises(ValidationError, match="SYN-S-1-A1-A1 was taken from aliquot SYN-S-1-A1"):
        aliquots.withdraw_aliquot(actor=people["analyst"], aliquot=first, reason="Typed")
    with pytest.raises(DatabaseError, match="another aliquot was taken from"):
        with transaction.atomic():
            AliquotCustody.objects.create(
                aliquot=first, kind="withdrawn", reason="x", recorded_by=people["analyst"]
            )
    # Withdrawing the aliquot taken from it gives its quantity back to the aliquot, not the
    # sample; the aliquot can then be withdrawn too.
    aliquots.withdraw_aliquot(actor=people["analyst"], aliquot=child, reason="Typed twice")
    assert aliquots.aliquot_left(first) == Decimal("10")
    assert aliquots.left(data["sample"]) == Decimal("45.5")
    aliquots.withdraw_aliquot(actor=people["analyst"], aliquot=first, reason="Typed twice")
    assert aliquots.left(data["sample"]) == Decimal("55.5")
    # Used up or disposed of, an aliquot still has the aliquots taken from it in hand.
    second = take(people, data)
    kept = split(people, second)
    aliquots.use_up_aliquot(actor=people["analyst"], aliquot=second, reason="Divided up")
    assert aliquots.state(kept) == aliquots.State.STORED
    assert aliquots.take_from_refusal(kept) is None


def test_the_database_keeps_an_aliquot_of_an_aliquot_true_to_its_lineage(people, data):
    first = take(people, data)
    other = take(people, data, quantity=Decimal("1"))

    def row(**changes):
        fields = {
            "sample": data["sample"],
            "parent": first,
            "number": 1,
            "identifier": "SYN-S-1-A1-A1",
            "quantity": Decimal("1"),
            "quantity_unit": "g",
            "purpose": "x",
            "location": data["at"],
            "taken_at": timezone.now(),
            "taken_by": people["analyst"],
        }
        fields.update(changes)
        return SampleAliquot.objects.create(**fields)

    with pytest.raises(DatabaseError, match="aliquot it was taken from"), transaction.atomic():
        row(identifier="SYN-S-1-A9")
    with pytest.raises(DatabaseError, match="aliquot it was taken from"), transaction.atomic():
        row(identifier="SYN-S-1-A2-A1")
    made = row()
    with pytest.raises(IntegrityError), transaction.atomic():
        row()  # the same number under the same aliquot
    with pytest.raises(DatabaseError), transaction.atomic():
        SampleAliquot.objects.filter(pk=made.pk).update(parent=other)
    # An aliquot of another sample's aliquot is refused.
    second = sample(people, data["ready"], reference="SYN-S-2").sample
    receive(people, second, data["at"])
    with pytest.raises(DatabaseError, match="aliquot of its own sample"), transaction.atomic():
        row(sample=second, identifier="SYN-S-1-A1-A2", number=2)


def test_two_aliquots_taken_from_one_aliquot_at_once_never_take_more_than_is_left(
    people, data, monkeypatch
):
    first = take(people, data)  # 10 g

    def grab(who):
        return lambda: split(people, first, actor=who, quantity=Decimal("6"))

    outcome = run_interleaved(
        monkeypatch, aliquots, "aliquot_left", grab("analyst"), grab("approver")
    )
    assert isinstance(outcome["first"], SampleAliquot), outcome
    assert isinstance(outcome["second"], ValidationError), outcome
    assert "Only 4 g is left of aliquot SYN-S-1-A1." in " ".join(outcome["second"].messages)
    assert SampleAliquot.objects.filter(parent=first).count() == 1


def test_an_aliquot_is_not_withdrawn_while_one_is_taken_from_it(people, data, monkeypatch):
    first = take(people, data)

    def withdraw():
        return aliquots.withdraw_aliquot(actor=people["approver"], aliquot=first, reason="Typed")

    outcome = run_interleaved(
        monkeypatch, aliquots, "aliquot_left", lambda: split(people, first), withdraw
    )
    assert isinstance(outcome["first"], SampleAliquot), outcome
    assert isinstance(outcome["second"], ValidationError), outcome
    assert "SYN-S-1-A1-A1 was taken from aliquot SYN-S-1-A1" in " ".join(outcome["second"].messages)


def test_tests_take_their_portion_from_an_aliquot_of_an_aliquot(people, data):
    created, _ = analytical.assign_tests(
        actor=people["analyst"], sample=data["sample"], reason="Required tests"
    )
    test = created[0]
    first = take(people, data)  # 10 g
    child = split(people, first, quantity=Decimal("3"))
    found = {s.key: s for s in sample_use.sources(test)}
    assert found[f"aliquot-{first.pk}"].label == "Aliquot SYN-S-1-A1 · 7 g left"
    assert found[f"aliquot-{child.pk}"].label == "Aliquot SYN-S-1-A1-A1 · 3 g left"
    used = sample_use.record_use(
        actor=people["analyst"],
        test=test,
        source=f"aliquot-{child.pk}",
        quantity=Decimal("2.5"),
        quantity_unit="g",
        used_at=timezone.now(),
        note="",
    )
    assert used.aliquot == child and used.taken_from == "SYN-S-1-A1-A1"
    assert aliquots.aliquot_left(child) == Decimal("0.5")
    assert aliquots.aliquot_left(first) == Decimal("7")
    with pytest.raises(ValidationError, match="Only 0.5 g is left of SYN-S-1-A1-A1"):
        sample_use.record_use(
            actor=people["analyst"],
            test=test,
            source=f"aliquot-{child.pk}",
            quantity=Decimal("1"),
            quantity_unit="g",
            used_at=timezone.now(),
            note="",
        )
    # A use of the aliquot and an aliquot taken from it both count against it.
    sample_use.record_use(
        actor=people["analyst"],
        test=test,
        source=f"aliquot-{first.pk}",
        quantity=Decimal("6"),
        quantity_unit="g",
        used_at=timezone.now(),
        note="",
    )
    with pytest.raises(ValidationError, match="Only 1 g is left of aliquot SYN-S-1-A1."):
        split(people, first, quantity=Decimal("1.5"))


def test_storage_excursions_and_the_lot_record_find_aliquots_of_aliquots(people, data):
    import json

    from reporting import lot_record
    from tests.test_lot_record_export import unpack

    first = take(people, data)
    shelf = place(people, "SYN-SHELF-2", "15–25 °C")
    child = split(people, first, location=shelf)
    found = excursions.held(excursion(people, shelf, timezone.now(), "MON-SYN-SUB"))
    assert [a.identifier for a, _ in found.aliquots] == ["SYN-S-1-A1-A1"]
    assert aliquots.held_at(shelf).get() == child
    package = lot_record.export_lot_record(
        actor=people["approver"], lot_pk=data["lot"].pk, purpose="Synthetic record check"
    )
    record = json.loads(unpack(package)[2]["record.json"])
    rows = {
        r["fields"]["identifier"]: r["fields"]
        for r in {s["key"]: s for s in record["sections"]}["sample_aliquots"]["records"]
    }
    assert rows["SYN-S-1-A1-A1"]["parent"] == first.pk and rows["SYN-S-1-A1"]["parent"] is None


def test_the_aliquot_page_takes_and_lists_aliquots_of_it(client, people, data):
    first = take(people, data)
    record = reverse("sampling:aliquot_detail", args=[first.pk])
    url = reverse("sampling:aliquot_take", args=[first.pk])
    client.force_login(people["analyst"])
    page = client.get(record).content.decode()
    assert url in page and "No aliquot was taken from this aliquot." in page
    assert "Left after aliquots and tests" in page
    form = client.get(url).content.decode()
    assert "Take aliquot" in form and "SYN-S-1-A1" in form and "10 g" in form
    response = client.post(
        url,
        {
            "quantity": "2.5",
            "quantity_unit": "g",
            "taken_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
            "purpose": "Retest portion",
            "container": "",
            "location": data["at"].pk,
        },
    )
    child = SampleAliquot.objects.get(parent=first)
    assert response.status_code == 302
    assert response["Location"] == reverse("sampling:aliquot_detail", args=[child.pk])
    page = client.get(record).content.decode()
    assert "SYN-S-1-A1-A1" in page and "7.5 g" in page
    child_page = client.get(response["Location"]).content.decode()
    assert "Aliquot of SYN-S-1-A1" in child_page and "Taken from" in child_page
    assert record in child_page  # the crumbs and the fact link back to it
    # Too much is refused on the form, with what is left.
    refused = client.post(
        url,
        {
            "quantity": "8",
            "quantity_unit": "g",
            "taken_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
            "purpose": "Too much",
            "location": data["at"].pk,
        },
    )
    assert "Only 7.5 g is left of aliquot SYN-S-1-A1." in refused.content.decode()
    # The parent is no longer offered for withdrawal; a reviewer is refused the form.
    assert reverse("sampling:aliquot_withdraw", args=[first.pk]) not in page
    client.force_login(people["reviewer"])
    assert client.get(url).status_code == 403
    assert url not in client.get(record).content.decode()
    # Once the aliquot ended, the form sends back to its page with the reason.
    aliquots.use_up_aliquot(actor=people["analyst"], aliquot=first, reason="Divided up")
    client.force_login(people["analyst"])
    response = client.get(url, follow=True)
    assert response.redirect_chain[-1][0] == record
    assert "Aliquot SYN-S-1-A1 was used up." in response.content.decode()
    sample_page = client.get(
        reverse("sampling:sample_detail", args=[data["sample"].pk])
    ).content.decode()
    assert sample_page.index("SYN-S-1-A1-A1") > sample_page.index("SYN-S-1-A1<")


def test_an_identifier_never_outgrows_its_column(people, data):
    """Each step adds "-A<n>" to the identifier: once another would pass 120 characters, the
    aliquot is refused and offered no Take aliquot, with where to take it from instead."""
    long = sample(people, data["ready"], reference="SYN-" + "L" * 76).sample
    receive(people, long, data["at"])
    parent = take(people, {"sample": long, "at": data["at"]})
    while aliquots.take_from_refusal(parent) is None:
        parent = split(people, parent, quantity=Decimal("0.01"))
    assert len(parent.identifier) <= 120
    assert aliquots.take_from_refusal(parent).startswith(
        f"An aliquot of {parent.identifier} would have an identifier longer than 120 characters"
    )
    with pytest.raises(ValidationError, match="longer than 120 characters"):
        split(people, parent, quantity=Decimal("0.01"))


def test_a_use_of_an_aliquot_and_an_aliquot_taken_from_it_at_once_never_overdraw_it(
    people, data, monkeypatch
):
    created, _ = analytical.assign_tests(
        actor=people["analyst"], sample=data["sample"], reason="Required tests"
    )
    first = take(people, data)  # 10 g

    def use():
        return sample_use.record_use(
            actor=people["analyst"],
            test=created[0],
            source=f"aliquot-{first.pk}",
            quantity=Decimal("6"),
            quantity_unit="g",
            used_at=timezone.now(),
            note="",
        )

    outcome = run_interleaved(
        monkeypatch,
        aliquots,
        "aliquot_left",
        lambda: split(people, first, actor="approver", quantity=Decimal("6")),
        use,
    )
    assert isinstance(outcome["first"], SampleAliquot), outcome
    assert isinstance(outcome["second"], ValidationError), outcome
    assert "Only 4 g is left of SYN-S-1-A1" in " ".join(outcome["second"].messages)


def test_a_withdrawn_aliquot_counts_back_to_the_aliquot_it_was_taken_from(people, data):
    created, _ = analytical.assign_tests(
        actor=people["analyst"], sample=data["sample"], reason="Required tests"
    )
    first = take(people, data)  # 10 g
    child = split(people, first, quantity=Decimal("3"))
    aliquots.withdraw_aliquot(actor=people["analyst"], aliquot=child, reason="Typed twice")
    found = {s.key: s for s in sample_use.sources(created[0])}
    assert found[f"aliquot-{first.pk}"].label == "Aliquot SYN-S-1-A1 · 10 g left"
    assert f"aliquot-{child.pk}" not in found
    assert aliquots.take_from_refusal(first) is None


def test_an_identifier_another_sample_took_is_passed_over(people, data):
    """Sample references are typed: aliquot A1 of sample "SYN-S-1-A1" and aliquot A1 of aliquot
    SYN-S-1-A1 would share an identifier, so the later one takes the next free number."""
    first = take(people, data)
    assert split(people, first).identifier == "SYN-S-1-A1-A1"
    other = sample(people, data["ready"], reference="SYN-S-1-A1").sample
    receive(people, other, data["at"])
    taken = take(people, {"sample": other, "at": data["at"]}, quantity=Decimal("1"))
    assert (taken.identifier, taken.number) == ("SYN-S-1-A1-A2", 2)
    again = split(people, first)
    assert (again.identifier, again.number) == ("SYN-S-1-A1-A3", 3)
