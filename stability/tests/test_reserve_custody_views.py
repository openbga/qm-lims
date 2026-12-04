"""The pages of storage locations and of the custody, examination and disposal of reserves."""

from datetime import date, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from core.models import ElectronicSignature
from stability import services
from stability.models import Hold, ReserveSample, StorageLocation, add_months

from .helpers import PIN, make_lot
from .test_reserve_custody import make_location, make_reserve, run_through

pytestmark = pytest.mark.django_db(transaction=True)


def page(client, name, *args, query=""):
    response = client.get(reverse(name, args=args) + query)
    assert response.status_code == 200, (name, response.status_code)
    return response.content.decode()


@pytest.fixture
def placed(people):
    lot = make_lot(people)
    here, there = make_location(people), make_location(people, "FRIDGE-1", "2–8 °C")
    return make_reserve(people, lot, here), here, there


def test_locations_are_registered_listed_and_show_what_they_hold(client, people, placed):
    reserve, here, _ = placed
    client.force_login(people["analyst"])
    listed = page(client, "stability:location_list")
    assert "CAB-1" in listed and "FRIDGE-1" in listed and "2–8 °C" in listed
    assert reverse("stability:location_new") in listed
    created = client.post(
        reverse("stability:location_new"),
        {"code": "FRZ-1", "name": "Freezer 1", "condition": "−20 °C", "reason": "New freezer"},
    )
    assert created.status_code == 302
    location = StorageLocation.objects.get(code="FRZ-1")
    assert created["Location"] == reverse("stability:location_detail", args=[location.pk])
    held = page(client, "stability:location_detail", here.pk)
    assert reserve.identifier in held and "Reserve samples held here" in held
    # Only quality retires a location, and not one that holds a reserve.
    assert reverse("stability:location_retire", args=[here.pk]) not in held
    client.force_login(people["quality"])
    held = page(client, "stability:location_detail", here.pk)
    assert "Move its reserve samples elsewhere before retiring it." in held
    refused = client.post(
        reverse("stability:location_retire", args=[here.pk]),
        {"expected_revision": 1, "reason": "Defrosted"},
    )
    assert refused.status_code == 422 and "holds 1 retained reserve" in refused.content.decode()
    empty = page(client, "stability:location_detail", location.pk)
    assert reverse("stability:location_retire", args=[location.pk]) in empty
    retired = client.post(
        reverse("stability:location_retire", args=[location.pk]),
        {"expected_revision": 1, "reason": "Decommissioned"},
    )
    assert retired.status_code == 302
    assert "FRZ-1" in page(client, "stability:location_list", query="?status=retired")
    assert "CAB-1" not in page(client, "stability:location_list", query="?status=retired")
    client.force_login(people["analyst"])
    assert client.get(reverse("stability:location_retire", args=[here.pk])).status_code == 403


def test_a_reserve_is_recorded_in_a_location_in_use_with_its_examination(client, people):
    lot = make_lot(people)
    here = make_location(people)
    client.force_login(people["analyst"])
    form = {
        "identifier": "RES-9",
        "lot": lot.pk,
        "container_description": "Package",
        "location": here.pk,
        "quantity": "25",
        "test_quantity": "10",
        "quantity_unit": "g",
        "minimum_multiple": "2",
        "retained_on": timezone.localdate().isoformat(),
        "examination": "none",
        "examination_basis": "",
        "reason": "Reserve",
    }
    missing = client.post(reverse("stability:reserve_new"), form)
    assert missing.status_code == 422
    assert "Say why this reserve sample is not examined yearly." in missing.content.decode()
    created = client.post(
        reverse("stability:reserve_new"), {**form, "examination_basis": "Not selected"}
    )
    assert created.status_code == 302
    reserve = ReserveSample.objects.get(identifier="RES-9")
    assert reserve.location == here and reserve.examination_basis == "Not selected"
    detail = page(client, "stability:reserve_detail", reserve.pk)
    assert "Not examined yearly: Not selected" in detail and "CAB-1 · Synthetic cabinet" in detail


def test_the_reserve_record_shows_its_custody_and_examinations(client, people, placed):
    reserve, here, there = placed
    client.force_login(people["analyst"])
    detail = page(client, "stability:reserve_detail", reserve.pk)
    for name in ("reserve_move", "reserve_withdraw", "reserve_examine"):
        assert reverse(f"stability:{name}", args=[reserve.pk]) in detail
    assert reverse("stability:reserve_dispose", args=[reserve.pk]) not in detail  # quality only
    assert "Not moved and nothing withdrawn since it was retained." in detail
    move_page = page(client, "stability:reserve_move", reserve.pk)
    assert "FRIDGE-1" in move_page and "Now in CAB-1" in move_page
    assert f'value="{here.pk}"' not in move_page  # not offered where it already is
    moved = client.post(
        reverse("stability:reserve_move", args=[reserve.pk]),
        {"to_location": there.pk, "reason": "Cold storage"},
    )
    assert moved.status_code == 302
    too_much = client.post(
        reverse("stability:reserve_withdraw", args=[reserve.pk]),
        {"quantity": "26", "purpose": "investigation", "reason": "Retest"},
    )
    assert too_much.status_code == 422 and "Only 25 g is left" in too_much.content.decode()
    zero = client.post(
        reverse("stability:reserve_withdraw", args=[reserve.pk]),
        {"quantity": "0", "purpose": "investigation", "reason": "Retest"},
    )
    assert zero.status_code == 422
    taken = client.post(
        reverse("stability:reserve_withdraw", args=[reserve.pk]),
        {
            "quantity": "6",
            "purpose": "investigation",
            "reference": "OOS-0042",
            "reason": "Retest",
        },
    )
    assert taken.status_code == 302
    examined = client.post(
        reverse("stability:reserve_examine", args=[reserve.pk]),
        {
            "examined_on": timezone.localdate().isoformat(),
            "finding": "deterioration",
            "observations": "",
        },
    )
    assert examined.status_code == 422
    assert "Describe the evidence of deterioration." in examined.content.decode()
    examined = client.post(
        reverse("stability:reserve_examine", args=[reserve.pk]),
        {
            "examined_on": timezone.localdate().isoformat(),
            "finding": "deterioration",
            "observations": "Caking in the container",
        },
        follow=True,
    )
    hold = Hold.objects.get(reserve=reserve)
    assert f"{hold.identifier} placed" in examined.content.decode()
    detail = page(client, "stability:reserve_detail", reserve.pk)
    for text in (
        "FRIDGE-1 · Synthetic cabinet FRIDGE-1",  # where it is now
        "Cold storage",
        "OOS-0042",
        "19 g",  # left
        "Below minimum",
        "Evidence of deterioration",
        "Caking in the container",
        hold.identifier,
    ):
        assert text in detail, text
    # The list names where it is now and what is left.
    listed = page(client, "stability:reserve_list")
    assert "FRIDGE-1" in listed and "19 g" in listed
    assert reserve.identifier in page(client, "stability:reserve_list", query="?status=below")


def test_the_list_finds_examinations_due_and_disposed_reserves(client, people):
    lot = make_lot(people)
    here = make_location(people)
    today = timezone.localdate()
    due = make_reserve(people, lot, here, "RES-DUE", retained_on=add_months(today, -13))
    later = make_reserve(people, lot, here, "RES-LATER", retained_on=today)
    gone = make_reserve(people, lot, here, "RES-GONE", retained_on=today)
    run_through(people, gone)
    gone.refresh_from_db()
    services.dispose_reserve(
        actor=people["quality"],
        pin=PIN,
        reserve=gone,
        expected_revision=gone.revision,
        method="Destroyed",
        reason="Done",
    )
    client.force_login(people["reviewer"])
    found = page(client, "stability:reserve_list", query="?status=examination")
    assert "RES-DUE" in found and "RES-LATER" not in found and "RES-GONE" not in found
    assert "Overdue since" in found
    disposed = page(client, "stability:reserve_list", query="?status=disposed")
    assert "RES-GONE" in disposed and "Disposed of" in disposed and "RES-DUE" not in disposed
    retained = page(client, "stability:reserve_list", query="?status=retained")
    assert "RES-GONE" not in retained and "RES-LATER" in retained
    overview = page(client, "stability:overview")
    assert "Reserve examinations due" in overview
    detail = page(client, "stability:reserve_detail", due.pk)
    assert "Visual examination overdue" in detail
    # The reviewer reads every page and records nothing.
    for name in ("reserve_move", "reserve_withdraw", "reserve_examine"):
        assert reverse(f"stability:{name}", args=[due.pk]) not in detail
        assert client.get(reverse(f"stability:{name}", args=[due.pk])).status_code == 403
    assert later.pk


def test_quality_signs_the_disposal_once_nothing_blocks_it(client, people, placed):
    reserve, _, there = placed
    dispose_url = reverse("stability:reserve_dispose", args=[reserve.pk])
    client.force_login(people["quality"])
    detail = page(client, "stability:reserve_detail", reserve.pk)
    assert "Disposal waits for the retention obligations and holds below." in detail
    assert dispose_url not in detail
    blocked = client.get(dispose_url)
    assert blocked.status_code == 403
    assert "No retention obligation is recorded" in blocked.content.decode()
    assert 'name="pin"' not in blocked.content.decode()
    run_through(people, reserve)
    detail = page(client, "stability:reserve_detail", reserve.pk)
    assert dispose_url in detail
    sign = page(client, "stability:reserve_dispose", reserve.pk)
    assert 'name="pin"' in sign and "CAB-1" in sign
    reserve.refresh_from_db()
    form = {
        "expected_revision": reserve.revision,
        "method": "Destroyed by incineration",
        "reference": "DEST-7",
        "reason": "Every obligation has run through",
        "signature_username": "quality",
        "pin": PIN,
    }
    # A move after the page opened makes the signature stale; nothing is signed.
    services.move_reserve(actor=people["analyst"], reserve=reserve, to_location=there, reason="M")
    stale = client.post(dispose_url, form)
    assert stale.status_code == 422 and "changed after this page" in stale.content.decode()
    assert not ElectronicSignature.objects.filter(meaning="disposed").exists()
    reserve.refresh_from_db()
    signed = client.post(dispose_url, {**form, "expected_revision": reserve.revision})
    assert signed.status_code == 302
    reserve.refresh_from_db()
    assert reserve.state == ReserveSample.State.DISPOSED
    detail = page(client, "stability:reserve_detail", reserve.pk)
    assert (
        "was disposed of on" in detail
        and "DEST-7" in detail
        and "Destroyed by incineration" in detail
    )
    for name in ("reserve_move", "reserve_withdraw", "reserve_examine", "reserve_dispose"):
        assert reverse(f"stability:{name}", args=[reserve.pk]) not in detail
    assert client.get(dispose_url).status_code == 403
    client.force_login(people["analyst"])
    refused = client.post(
        reverse("stability:reserve_withdraw", args=[reserve.pk]),
        {"quantity": "1", "purpose": "other", "reason": "After"},
    )
    assert refused.status_code == 422 and "was disposed of" in refused.content.decode()


def test_an_overdue_examination_is_the_reserves_next_step(client, people):
    lot = make_lot(people)
    here = make_location(people)
    reserve = make_reserve(
        people, lot, here, retained_on=timezone.localdate() - timedelta(days=400)
    )
    client.force_login(people["analyst"])
    detail = page(client, "stability:reserve_detail", reserve.pk)
    examine = reverse("stability:reserve_examine", args=[reserve.pk])
    assert f'href="{examine}"' in detail and "btn-primary" in detail


def test_quality_changes_the_examination_plan_from_the_record(client, people, placed):
    reserve, _, _ = placed
    plan = reverse("stability:reserve_plan", args=[reserve.pk])
    client.force_login(people["analyst"])
    assert plan not in page(client, "stability:reserve_detail", reserve.pk)
    assert client.get(plan).status_code == 403
    client.force_login(people["quality"])
    assert plan in page(client, "stability:reserve_detail", reserve.pk)
    missing = client.post(
        plan,
        {"expected_revision": 1, "examination": "none", "examination_basis": "", "reason": "R"},
    )
    assert missing.status_code == 422
    assert "Say why this reserve sample is not examined yearly." in missing.content.decode()
    changed = client.post(
        plan,
        {
            "expected_revision": 1,
            "examination": "none",
            "examination_basis": "Not selected for 2026",
            "reason": "Statistical selection",
        },
    )
    assert changed.status_code == 302
    detail = page(client, "stability:reserve_detail", reserve.pk)
    assert "Not examined yearly: Not selected for 2026" in detail


def test_the_person_who_recorded_an_obligation_is_shown_why_they_cannot_dispose(
    client, people, placed
):
    reserve, _, _ = placed
    services.add_obligation(
        actor=people["quality"],
        lot=reserve.lot,
        reserve=reserve,
        anchor_kind="expiry",
        anchor_date=date(2020, 1, 1),
        offset_months=12,
        basis="Synthetic basis",
        reason="Recorded by quality",
    )
    dispose_url = reverse("stability:reserve_dispose", args=[reserve.pk])
    client.force_login(people["quality"])
    detail = page(client, "stability:reserve_detail", reserve.pk)
    assert services.SELF_DISPOSAL in detail and dispose_url not in detail
    denied = client.get(dispose_url)
    assert denied.status_code == 403 and services.SELF_DISPOSAL in denied.content.decode()
    assert 'name="pin"' not in denied.content.decode()
    client.force_login(people["quality2"])
    assert dispose_url in page(client, "stability:reserve_detail", reserve.pk)
