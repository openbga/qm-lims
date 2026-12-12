"""Pages of consumables: the Consumables list with its filters, New consumable lot (also started
from a consumable's page), the lot's page with its stock and actions, Record use, Record stock
count and Write off, a consumable's stock item page, the laboratory overview, the lookups and
planning's reminders (synthetic data only)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from laboratory import consumables, stock_items
from laboratory.models import ConsumableLot

pytestmark = pytest.mark.django_db(transaction=True)

D = Decimal


def today():
    return timezone.localdate()


def consumable(people, code="CN-TIP", unit="units", level="100"):
    return stock_items.add_stock_item(
        actor=people["analyst"],
        code=code,
        name="Synthetic 200 µL pipette tips",
        kind="consumable",
        unit=unit,
        reorder_level=D(level),
        reason="Synthetic consumable",
    )


def receive(people, item, quantity="960", unit="units", **values):
    return consumables.receive_consumable(
        actor=people["analyst"],
        item=item,
        quantity=D(quantity),
        unit=unit,
        received_on=values.pop("received_on", today()),
        **values,
    )


def text(response):
    return response.content.decode()


def test_a_recorder_records_a_lot_from_the_consumables_page(client, people):
    item = consumable(people)
    url = reverse("laboratory:consumable_new")
    listing = reverse("laboratory:consumable_list")
    client.force_login(people["reviewer"])
    assert client.get(url).status_code == 403
    assert f'href="{url}"' not in text(client.get(listing))
    client.force_login(people["analyst"])
    assert f'href="{url}"' in text(client.get(listing))
    # Started from the consumable's page, the form names it and its unit.
    detail = text(client.get(reverse("laboratory:stock_item_detail", args=[item.pk])))
    assert f"{url}?item={item.pk}" in detail and "New consumable lot" in detail
    form = text(client.get(url, {"item": item.pk}))
    assert f'<option value="{item.pk}" selected' in form
    assert '<option value="units" selected' in form
    values = {
        "item": item.pk,
        "quantity": "960",
        "unit": "units",
        "received_on": today().isoformat(),
        "expiry_date": (today() + timedelta(days=365)).isoformat(),
        "lot_number": "SYN-TIP-7",
        "supplier": "Synthetic Supplies",
        "location": "Store room",
        "note": "",
    }
    refused = client.post(url, {**values, "unit": "mL"})
    assert refused.status_code == 422 and "added up in units" in text(refused)
    response = client.post(url, values)
    lot = ConsumableLot.objects.get()
    assert response.status_code == 302 and response.url == reverse(
        "laboratory:consumable_detail", args=[lot.pk]
    )
    assert lot.identifier == "CN-TIP-1" and lot.lot_number == "SYN-TIP-7"
    page = text(client.get(response.url))
    assert "960 units" in page and "SYN-TIP-7" in page and "Store room" in page
    # A reagent is not offered as a consumable.
    reagent = stock_items.add_stock_item(
        actor=people["analyst"],
        code="RG-MEOH",
        name="Synthetic methanol",
        kind="reagent",
        unit="L",
        reason="Synthetic",
    )
    other = client.post(url, {**values, "item": reagent.pk})
    assert other.status_code == 422
    assert "Select a valid choice" in text(other)


def test_the_list_filters_lots_by_state_and_finds_them_by_supplier_lot(client, people):
    item = consumable(people)
    fine = receive(people, item, lot_number="SYN-FINE")
    soon = receive(people, item, expiry_date=today() + timedelta(days=10))
    expired = receive(
        people,
        item,
        received_on=today() - timedelta(days=20),
        expiry_date=today() - timedelta(days=1),
    )
    gone = receive(people, item, "5")
    consumables.write_off_consumable(
        actor=people["analyst"], lot=gone, reason="Synthetic damaged", expected_position=1
    )
    client.force_login(people["auditor"])
    listing = reverse("laboratory:consumable_list")

    def shown(**query):
        page = text(client.get(listing, {"sort": "identifier", **query}))
        return {
            lot.identifier for lot in (fine, soon, expired, gone) if f">{lot.identifier}<" in page
        }

    assert shown() == {"CN-TIP-1", "CN-TIP-2", "CN-TIP-3", "CN-TIP-4"}
    assert shown(status="in_stock") == {"CN-TIP-1", "CN-TIP-2"}
    assert shown(status="expiring") == {"CN-TIP-2"}
    assert shown(status="expired") == {"CN-TIP-3"}
    assert shown(status="used_up") == {"CN-TIP-4"}
    assert shown(q="syn-fine") == {"CN-TIP-1"}
    page = text(client.get(listing, {"sort": "identifier"}))
    assert "Expired" in page and "Written off" in page and "Expiring soon" in page
    overview = text(client.get(reverse("laboratory:overview")))
    assert "Consumable lots past their expiry date" in overview
    assert f"{listing}?status=expired" in overview
    # The section's tabs name the list.
    assert "Consumables" in text(client.get(reverse("laboratory:stock_item_list")))


def test_the_lots_page_offers_its_next_steps_by_role_and_state(client, people):
    item = consumable(people)
    lot = receive(people, item, "10")
    url = reverse("laboratory:consumable_detail", args=[lot.pk])
    use = reverse("laboratory:consumable_use", args=[lot.pk])
    count = reverse("laboratory:consumable_count", args=[lot.pk])
    write_off = reverse("laboratory:consumable_write_off", args=[lot.pk])
    client.force_login(people["auditor"])
    page = text(client.get(url))
    assert all(link not in page for link in (use, count, write_off))
    client.force_login(people["reviewer"])
    page = text(client.get(url))
    assert use in page and count in page and write_off not in page
    client.force_login(people["analyst"])
    page = text(client.get(url))
    assert all(link in page for link in (use, count, write_off))
    expired = receive(
        people,
        item,
        received_on=today() - timedelta(days=9),
        expiry_date=today() - timedelta(days=1),
    )
    expired_url = reverse("laboratory:consumable_detail", args=[expired.pk])
    expired_page = text(client.get(expired_url))
    expired_use = reverse("laboratory:consumable_use", args=[expired.pk])
    assert expired_use not in expired_page
    assert reverse("laboratory:consumable_write_off", args=[expired.pk]) in expired_page
    assert "Expired" in expired_page and "the lot is not used" in expired_page
    # Opened or posted by its address, the use goes back to the lot with why.
    for response in (
        client.get(expired_use),
        client.post(expired_use, {"quantity": "1", "unit": "units", "note": "Synthetic"}),
    ):
        assert response.status_code == 302 and response.url == expired_url
    assert "Write off what is left." in text(client.get(expired_url))
    assert consumables.latest_entry(expired).position == 1
    client.force_login(people["reviewer"])
    assert "the lot is not used" in text(client.get(expired_url))
    client.force_login(people["analyst"])
    # A lot used up offers nothing and its forms send back to it.
    consumables.write_off_consumable(
        actor=people["analyst"], lot=lot, reason="Synthetic", expected_position=1
    )
    page = text(client.get(url))
    assert all(link not in page for link in (use, count, write_off))
    assert "Written off" in page
    response = client.get(use)
    assert response.status_code == 302 and response.url == url


def test_use_count_and_write_off_change_what_is_left(client, people):
    item = consumable(people)
    lot = receive(people, item, "10")
    url = reverse("laboratory:consumable_detail", args=[lot.pk])
    client.force_login(people["reviewer"])
    use = reverse("laboratory:consumable_use", args=[lot.pk])
    assert "10 units is left" in text(client.get(use))
    too_much = client.post(use, {"quantity": "11", "unit": "units", "note": "Synthetic run"})
    assert too_much.status_code == 422 and "Only 10 units" in text(too_much)
    response = client.post(use, {"quantity": "3", "unit": "units", "note": "Synthetic run"})
    assert response.status_code == 302 and response.url == url
    count = reverse("laboratory:consumable_count", args=[lot.pk])
    stale = client.post(
        count,
        {"quantity": "6", "unit": "units", "note": "Synthetic count", "expected_position": "1"},
    )
    assert stale.status_code == 422 and "changed since you opened" in text(stale)
    counted = client.post(
        count,
        {"quantity": "6", "unit": "units", "note": "Synthetic count", "expected_position": "2"},
    )
    assert counted.status_code == 302
    client.force_login(people["reviewer"])
    assert client.get(reverse("laboratory:consumable_write_off", args=[lot.pk])).status_code == 403
    client.force_login(people["quality"])
    written = client.post(
        reverse("laboratory:consumable_write_off", args=[lot.pk]),
        {"reason": "Synthetic damaged box", "expected_position": "3"},
    )
    assert written.status_code == 302
    page = text(client.get(url))
    assert "Written off" in page and "Synthetic damaged box" in page
    assert "−3 units" in page and "−1 unit" in page and "−6 units" in page
    assert fresh_left(lot) == 0


def fresh_left(lot):
    return consumables.latest_entry(lot).balance


def test_the_list_sorts_lots_by_their_number_and_a_reagent_form_ignores_a_consumable(
    client, people
):
    item = consumable(people)
    for _ in range(10):
        receive(people, item, "1")
    client.force_login(people["analyst"])
    page = text(client.get(reverse("laboratory:consumable_list"), {"sort": "identifier"}))
    assert page.index(">CN-TIP-2<") < page.index(">CN-TIP-10<")
    # A consumable named in the address of a new reagent lot starts nothing.
    form = text(client.get(reverse("laboratory:reagent_new"), {"item": item.pk}))
    assert f'<option value="{item.pk}" selected' not in form


def test_a_consumables_page_lists_its_lots_and_what_is_added_up(client, people):
    item = consumable(people, level="1000")
    receive(people, item, "500", lot_number="SYN-A")
    expired = receive(
        people,
        item,
        "40",
        received_on=today() - timedelta(days=9),
        expiry_date=today() - timedelta(days=1),
    )
    client.force_login(people["auditor"])
    page = text(client.get(reverse("laboratory:stock_item_detail", args=[item.pk])))
    assert "CN-TIP-1" in page and "SYN-A" in page and expired.identifier in page
    assert "Not added: past its expiry date" in page
    assert "1 past the expiry date" in page and "Reorder" in page
    assert "not used up and not past their expiry date" in page
    assert reverse("laboratory:consumable_detail", args=[expired.pk]) in page
    listing = text(client.get(reverse("laboratory:stock_item_list")))
    assert "Consumable" in listing and "500 units" in listing


def test_the_lookups_offer_consumables_only_where_a_consumable_is_chosen(client, people):
    item = consumable(people)
    reagent = stock_items.add_stock_item(
        actor=people["analyst"],
        code="RG-HEX",
        name="Synthetic hexane",
        kind="reagent",
        unit="L",
        reason="Synthetic",
    )
    client.force_login(people["analyst"])
    found = client.get(reverse("core:lookup", args=["consumable-items"])).json()
    values = {row["value"] for row in found["results"]}
    assert values == {str(item.pk)}
    found = client.get(reverse("core:lookup", args=["stock-items"])).json()
    assert {row["value"] for row in found["results"]} == {str(reagent.pk)}


def test_planning_lists_consumables_expiring_within_the_window(client, people):
    item = consumable(people)
    lot = receive(people, item, expiry_date=today() + timedelta(days=5))
    client.force_login(people["analyst"])
    page = text(client.get(reverse("planning:reminders"), {"kind": "consumable", "within": 30}))
    assert lot.identifier in page and "Expires in 5 days" in page
    assert reverse("laboratory:consumable_detail", args=[lot.pk]) in page
