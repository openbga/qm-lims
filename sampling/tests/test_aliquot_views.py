"""The pages of aliquots: taken from the sample's record, their own record, their moves and how
they end, and where they show elsewhere (storage location, sample list, excursions, labels)."""

import re
from datetime import timedelta
from decimal import Decimal
from functools import partial

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from sampling import aliquots
from sampling.models import AliquotCustody, SampleAliquot
from stability import services as stability

from .test_sample_receipt import place, receive
from .test_services import assign, ready, sample  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def received(people, ready):  # noqa: F811
    assign(people, ready)
    at = place(people)
    taken = sample(people, ready).sample
    receive(people, taken, at, received_at=timezone.now() - timedelta(minutes=3))
    return {"lot": ready["lot"], "sample": taken, "at": at}


def page(client, user, name, *args, query=""):
    client.force_login(user)
    response = client.get(reverse(name, args=args) + query)
    return response, response.content.decode()


def form_fields(at, **changes):
    fields = {
        "quantity": "12.5",
        "quantity_unit": "g",
        "taken_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
        "purpose": "Microbial enumeration (synthetic)",
        "container": "Sterile 100 mL bottle",
        "location": at.pk,
    }
    fields.update(changes)
    return fields


def test_an_analyst_takes_an_aliquot_from_the_sample_record(client, people, received):
    taken = received["sample"]
    _, body = page(client, people["analyst"], "sampling:sample_detail", taken.pk)
    new_url = reverse("sampling:aliquot_new", args=[taken.pk])
    assert f'href="{new_url}"' in body and ">Take aliquot<" in body
    assert "Left after aliquots" in body and "55.5 g" in body
    assert "No aliquot was taken from this sample." in body
    form = client.get(new_url).content.decode()
    # Only units of the kind received are offered.
    assert 'value="mg"' in form and 'value="kg"' in form and 'value="mL"' not in form
    refused = client.post(new_url, form_fields(received["at"], quantity="60"))
    assert refused.status_code == 422
    assert "Only 55.5 g is left of sample SYN-S-1." in refused.content.decode()
    done = client.post(new_url, form_fields(received["at"]))
    aliquot = SampleAliquot.objects.get()
    assert done.status_code == 302 and done["Location"] == reverse(
        "sampling:aliquot_detail", args=[aliquot.pk]
    )
    assert aliquot.identifier == "SYN-S-1-A1" and aliquot.quantity == Decimal("12.5")
    _, body = page(client, people["analyst"], "sampling:sample_detail", taken.pk)
    assert "SYN-S-1-A1" in body and "43 g" in body and "Microbial enumeration" in body
    _, record = page(client, people["analyst"], "sampling:aliquot_detail", aliquot.pk)
    for text in (
        "Aliquot of SYN-S-1",
        "SYN-LOT-A1",
        "12.5 g",
        "Sterile 100 mL bottle",
        "Stored",
        ">Record used up<",
        ">Move<",
        reverse("labels:label", args=["aliquot", aliquot.pk]),
        "Disposal waits until the lot is decided.",
    ):
        assert text in record, text


def test_who_does_not_handle_aliquots_sees_no_way_to(client, people, received):
    aliquot = aliquots.take_aliquot(
        actor=people["analyst"],
        sample=received["sample"],
        quantity=Decimal("5"),
        quantity_unit="g",
        taken_at=timezone.now(),
        purpose="Assay (synthetic)",
        location=received["at"],
    )
    for role in ("reviewer", "auditor"):
        _, body = page(client, people[role], "sampling:sample_detail", received["sample"].pk)
        assert ">Take aliquot<" not in body and "SYN-S-1-A1" in body
        _, record = page(client, people[role], "sampling:aliquot_detail", aliquot.pk)
        assert ">Record used up<" not in record and ">Move<" not in record
        assert "Print label" in record
    client.force_login(people["reviewer"])
    for name, args in (
        ("sampling:aliquot_new", [received["sample"].pk]),
        ("sampling:aliquot_move", [aliquot.pk]),
        ("sampling:aliquot_used_up", [aliquot.pk]),
        ("sampling:aliquot_dispose", [aliquot.pk]),
        ("sampling:aliquot_withdraw", [aliquot.pk]),
    ):
        assert client.get(reverse(name, args=args)).status_code == 403, name
        assert client.post(reverse(name, args=args), {"reason": "x"}).status_code == 403, name
    assert not AliquotCustody.objects.exists()


def test_an_aliquot_is_moved_withdrawn_or_used_up_from_its_record(client, people, received):
    def taken(quantity="5"):
        return aliquots.take_aliquot(
            actor=people["analyst"],
            sample=received["sample"],
            quantity=Decimal(quantity),
            quantity_unit="g",
            taken_at=timezone.now(),
            purpose="Assay (synthetic)",
            location=received["at"],
        )

    shelf = place(people, "SYN-SHELF-2", "15–25 °C")
    first, second = taken(), taken("50")
    client.force_login(people["approver"])
    moved = client.post(
        reverse("sampling:aliquot_move", args=[first.pk]),
        {"to_location": shelf.pk, "reason": "To the bench"},
    )
    assert moved.status_code == 302 and aliquots.current_location(first) == shelf
    # Withdrawn is offered only before a move.
    _, record = page(client, people["approver"], "sampling:aliquot_detail", first.pk)
    assert reverse("sampling:aliquot_withdraw", args=[first.pk]) not in record
    refused = client.get(reverse("sampling:aliquot_withdraw", args=[first.pk]))
    assert refused.status_code == 302
    _, record = page(client, people["approver"], "sampling:aliquot_detail", second.pk)
    assert reverse("sampling:aliquot_withdraw", args=[second.pk]) in record
    done = client.post(
        reverse("sampling:aliquot_withdraw", args=[second.pk]), {"reason": "Typed 50 for 5"}
    )
    assert done.status_code == 302
    _, record = page(client, people["approver"], "sampling:aliquot_detail", second.pk)
    assert "Withdrawn" in record and "counts as left of sample SYN-S-1 again" in record
    assert ">Record used up<" not in record
    used = client.post(
        reverse("sampling:aliquot_used_up", args=[first.pk]), {"reason": "Used for TAMC"}
    )
    assert used.status_code == 302 and aliquots.state(first) == aliquots.State.USED_UP
    _, record = page(client, people["approver"], "sampling:aliquot_detail", first.pk)
    assert "Used up" in record and "To the bench" in record and "Used for TAMC" in record
    # Nothing more is recorded on it: the forms send back to the record with the reason.
    again = client.get(reverse("sampling:aliquot_move", args=[first.pk]), follow=True)
    assert "was used up" in again.content.decode()


def test_disposal_waits_for_the_lot_and_is_recorded_once_decided(client, people, received):
    from .test_aliquots import reject

    aliquot = aliquots.take_aliquot(
        actor=people["analyst"],
        sample=received["sample"],
        quantity=Decimal("5"),
        quantity_unit="g",
        taken_at=timezone.now(),
        purpose="Assay (synthetic)",
        location=received["at"],
    )
    client.force_login(people["analyst"])
    url = reverse("sampling:aliquot_dispose", args=[aliquot.pk])
    stopped = client.get(url, follow=True)
    assert "in quarantine: its tests may still be repeated on this aliquot" in (
        stopped.content.decode()
    )
    reject(people, received["lot"])
    _, record = page(client, people["analyst"], "sampling:aliquot_detail", aliquot.pk)
    assert f'href="{url}"' in record
    assert client.get(url).status_code == 200
    done = client.post(url, {"method": "Chemical waste", "reason": "Lot rejected"})
    assert done.status_code == 302 and aliquots.state(aliquot) == aliquots.State.DISPOSED


@pytest.mark.parametrize("ending", ["used_up", "disposed", "withdrawn"])
def test_the_details_show_why_an_aliquot_ended(client, people, received, ending):
    """Not only the Custody column, which gives way in a narrow window."""
    from .test_aliquots import reject

    aliquot = aliquots.take_aliquot(
        actor=people["analyst"],
        sample=received["sample"],
        quantity=Decimal("5"),
        quantity_unit="g",
        taken_at=timezone.now(),
        purpose="Assay (synthetic)",
        location=received["at"],
    )

    def labels():
        client.force_login(people["auditor"])
        body = client.get(reverse("sampling:aliquot_detail", args=[aliquot.pk])).content.decode()
        return re.findall(r"<dt[^>]*>\s*([^<]*?)\s*</dt>", body), body

    assert "Reason" not in labels()[0]
    if ending == "disposed":
        reject(people, received["lot"])
    act = {
        "used_up": aliquots.use_up_aliquot,
        "disposed": partial(aliquots.dispose_aliquot, method="Chemical waste"),
        "withdrawn": aliquots.withdraw_aliquot,
    }[ending]
    act(actor=people["analyst"], aliquot=aliquot, reason="Synthetic <why> it ended")
    found, body = labels()
    assert found.count("Reason") == 1
    assert body.count(escape("Synthetic <why> it ended")) == 2  # the details and Custody


def test_aliquots_show_on_their_location_the_sample_list_and_the_scan(client, people, received):
    aliquot = aliquots.take_aliquot(
        actor=people["analyst"],
        sample=received["sample"],
        quantity=Decimal("5"),
        quantity_unit="g",
        taken_at=timezone.now(),
        purpose="Assay (synthetic)",
        location=received["at"],
    )
    _, body = page(client, people["auditor"], "stability:location_detail", received["at"].pk)
    assert "Aliquots held here" in body and "SYN-S-1-A1" in body and "5 g" in body
    assert "Move its lot samples elsewhere" not in body
    _, body = page(client, people["auditor"], "sampling:sample_list", query="?q=S-1-A1")
    assert "SYN-S-1" in body
    _, body = page(client, people["auditor"], "sampling:sample_list", query="?q=NOPE-A9")
    assert "SYN-S-1" not in body
    client.force_login(people["analyst"])
    scanned = client.get(reverse("labels:scan"), {"code": "syn-s-1-a1"})
    assert scanned.status_code == 302
    assert scanned["Location"] == reverse("sampling:aliquot_detail", args=[aliquot.pk])
    label = client.get(reverse("labels:label", args=["aliquot", aliquot.pk]))
    assert label.status_code == 200 and label.content.startswith(b"%PDF-")


def test_an_excursion_lists_the_aliquots_it_held(client, people, received):
    aliquots.take_aliquot(
        actor=people["analyst"],
        sample=received["sample"],
        quantity=Decimal("5"),
        quantity_unit="g",
        taken_at=timezone.now(),
        purpose="Assay (synthetic)",
        location=received["at"],
    )
    found = stability.record_excursion(
        actor=people["analyst"],
        location=received["at"],
        started_at=timezone.now() - timedelta(minutes=1),
        parameter="temperature",
        extreme=Decimal("12.0"),
        description="Door left open (synthetic)",
        monitoring_system="Synthetic monitoring",
        monitoring_reference="MON-SYN-1",
    )
    _, body = page(client, people["auditor"], "stability:excursion_detail", found.pk)
    assert "Aliquots held" in body and "SYN-S-1-A1" in body
    aliquot = SampleAliquot.objects.get()
    _, record = page(client, people["auditor"], "sampling:aliquot_detail", aliquot.pk)
    assert "Storage excursions" in record and found.identifier in record
