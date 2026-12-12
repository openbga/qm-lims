"""Pages of the stock items: the list with what is in stock and its filters, New stock item, the
item's page with its lots, Edit stock item, a new lot started from an item, Set or Change stock
item on a lot's page, the lookup, the laboratory overview and planning's reminders (synthetic
data only)."""

import re
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from laboratory import services, stock_items
from laboratory.models import ReagentLot, StockItem

from .helpers import make_reagent, synthetic_supplier

pytestmark = pytest.mark.django_db(transaction=True)

D = Decimal


def today():
    return timezone.localdate()


def add(people, code="SI-ACN", **values):
    defaults = {
        "name": "Synthetic acetonitrile",
        "kind": "reagent",
        "unit": "L",
        "reorder_level": D("1"),
        "reason": "Synthetic stock item",
    }
    return stock_items.add_stock_item(actor=people["analyst"], code=code, **(defaults | values))


def test_a_recorder_adds_a_stock_item_from_the_list(client, people):
    url = reverse("laboratory:stock_item_new")
    listing = reverse("laboratory:stock_item_list")
    client.force_login(people["reviewer"])
    assert client.get(url).status_code == 403
    assert f'href="{url}"' not in client.get(listing).content.decode()
    client.force_login(people["quality"])
    assert f'href="{url}"' in client.get(listing).content.decode()
    values = {
        "code": "SI-WEB",
        "name": "Synthetic methanol",
        "kind": "reagent",
        "unit": "L",
        "reorder_level": "2",
        "catalogue_number": "CAT-1",
        "note": "",
        "reason": "Kept in stock",
    }
    zero = client.post(url, {**values, "reorder_level": "0"})
    assert zero.status_code == 422 and "The reorder level is above zero." in zero.content.decode()
    response = client.post(url, values)
    item = StockItem.objects.get(code="SI-WEB")
    assert response.status_code == 302 and response.url == reverse(
        "laboratory:stock_item_detail", args=[item.pk]
    )
    taken = client.post(url, {**values, "code": "si-web"})
    assert taken.status_code == 422
    assert "Another stock item has this code." in taken.content.decode()


def test_the_list_shows_what_is_in_stock_and_filters_the_items_to_reorder(client, people):
    low = add(people)
    make_reagent(people, "RG-1", item=low, stock_quantity=D("500"), stock_unit="mL")
    plenty = add(people, "SI-MEOH", name="Synthetic methanol", reorder_level=D("0.2"))
    make_reagent(people, "RG-2", item=plenty, stock_quantity=D("1"), stock_unit="L")
    add(people, "SI-NONE", name="Synthetic water", reorder_level=None)
    client.force_login(people["auditor"])
    listing = reverse("laboratory:stock_item_list")
    page = client.get(listing, {"sort": "code"}).content.decode()
    assert "SI-ACN" in page and "SI-MEOH" in page and "SI-NONE" in page
    assert "Reorder" in page and "0.5 L" in page and "1 L" in page and "0.2 L" in page
    reorder = client.get(listing, {"status": "reorder"}).content.decode()
    assert "SI-ACN" in reorder and "SI-MEOH" not in reorder and "SI-NONE" not in reorder
    none = client.get(listing, {"status": "no_level"}).content.decode()
    assert "SI-NONE" in none and "SI-ACN" not in none
    found = client.get(listing, {"q": "methanol"}).content.decode()
    assert "SI-MEOH" in found and "SI-ACN" not in found
    overview = client.get(reverse("laboratory:overview")).content.decode()
    assert "Stock items to reorder" in overview
    assert f"{listing}?status=reorder" in overview
    # The section's tabs name the list.
    assert "Stock items" in client.get(reverse("laboratory:reagent_list")).content.decode()


def test_the_items_page_lists_its_lots_and_why_some_are_not_added(client, people):
    item = add(people, catalogue_number="CAT-9")
    released = make_reagent(people, "RG-REL", item=item, stock_quantity=D("0.4"), stock_unit="L")
    waiting = make_reagent(
        people, "RG-WAIT", item=item, stock_quantity=D("250"), stock_unit="mL", release=False
    )
    uncounted = make_reagent(people, "RG-NEW", item=item)
    url = reverse("laboratory:stock_item_detail", args=[item.pk])
    client.force_login(people["analyst"])
    page = client.get(url).content.decode()
    assert "0.65 L (0.4 L released, 0.25 L awaiting release)" in page
    assert "Reorder" in page and "CAT-9" in page and "1 not counted" in page
    for lot in (released, waiting, uncounted):
        assert reverse("laboratory:reagent_detail", args=[lot.pk]) in page
    assert "Awaiting release" in page and stock_items.NOT_COUNTED in page
    assert reverse("laboratory:reagent_new") + f"?item={item.pk}" in page
    assert reverse("laboratory:stock_item_edit", args=[item.pk]) in page
    # Its history lists the item's audit events.
    assert "stock_item.added" in page or "Added" in page
    client.force_login(people["reviewer"])
    page = client.get(url).content.decode()
    assert reverse("laboratory:stock_item_edit", args=[item.pk]) not in page


def test_a_new_lot_starts_from_the_item(client, people):
    item = add(people)
    solution = add(people, "SI-MP", name="Synthetic mobile phase", kind="prepared_solution")
    supplier = synthetic_supplier(people)
    client.force_login(people["analyst"])
    url = reverse("laboratory:reagent_new")
    form = client.get(url, {"item": item.pk}).content.decode()
    assert 'value="Synthetic acetonitrile"' in form
    assert re.search(rf'<option value="{item.pk}"[^>]*selected[^>]*>SI-ACN · Synthetic', form)
    # The unit is left to the person: a unit given without a quantity is refused.
    assert not re.search(r'<option value="L"[^>]*selected', form)
    # A prepared solution's item starts nothing on the purchased lot's form, and the other way.
    assert "Synthetic mobile phase" not in client.get(url, {"item": solution.pk}).content.decode()
    prepare = client.get(reverse("laboratory:reagent_prepare"), {"item": solution.pk})
    assert 'value="Synthetic mobile phase"' in prepare.content.decode()
    values = {
        "identifier": "RG-WEB",
        "kind": "reference_standard",
        "item": item.pk,
        "name": "Synthetic acetonitrile",
        "registered_supplier": supplier.pk,
        "lot_number": "SUP-9",
        "received_on": today().isoformat(),
        "expiry_date": (today() + timedelta(days=90)).isoformat(),
        "storage_condition": "15–25 °C",
        "stock_quantity": "2.5",
        "stock_unit": "L",
        "reason": "Synthetic receipt",
    }
    wrong = client.post(url, values)
    assert wrong.status_code == 422
    assert "Stock item SI-ACN is a reagent" in wrong.content.decode()
    grams = client.post(url, {**values, "kind": "reagent", "stock_unit": "g"})
    assert "count the lot&#x27;s stock in µL, mL or L" in grams.content.decode()
    assert client.post(url, {**values, "kind": "reagent"}).status_code == 302
    assert ReagentLot.objects.get(identifier="RG-WEB").item == item


def test_a_lot_sets_and_changes_its_stock_item_from_its_page(client, people):
    first, second = add(people), add(people, "SI-B", name="Synthetic B")
    lot = make_reagent(people, "RG-1", stock_quantity=D("300"), stock_unit="mL")
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    url = reverse("laboratory:reagent_stock_item", args=[lot.pk])
    client.force_login(people["reviewer"])
    assert client.get(url).status_code == 403
    assert f'href="{url}"' not in client.get(detail).content.decode()
    client.force_login(people["analyst"])
    page = client.get(detail).content.decode()
    assert f'href="{url}"' in page and "Set stock item" in page
    form = client.get(url).content.decode()
    assert "Set stock item of RG-1" in form
    revision = ReagentLot.objects.get(pk=lot.pk).revision
    response = client.post(url, {"item": first.pk, "reason": "", "expected_revision": revision})
    assert response.status_code == 302 and response.url == detail
    page = client.get(detail).content.decode()
    assert "Change stock item" in page and "SI-ACN" in page
    assert reverse("laboratory:stock_item_detail", args=[first.pk]) in page
    stale = client.post(url, {"item": second.pk, "reason": "x", "expected_revision": revision})
    assert stale.status_code == 422 and "changed since you opened it" in stale.content.decode()
    revision += 1
    why = client.post(url, {"item": second.pk, "reason": "", "expected_revision": revision})
    assert "Give the reason for changing" in why.content.decode()
    client.post(url, {"item": second.pk, "reason": "Wrong item", "expected_revision": revision})
    assert ReagentLot.objects.get(pk=lot.pk).item == second
    # A rejected lot's item no longer changes: the page says so on the lot.
    rejected = make_reagent(people, "RG-REJ", release=False)
    services.reject_reagent(actor=people["analyst"], reagent=rejected, reason="Damaged")
    page = client.get(reverse("laboratory:reagent_stock_item", args=[rejected.pk]), follow=True)
    assert "its stock item no longer changes" in page.content.decode()
    assert page.redirect_chain[-1][0] == reverse("laboratory:reagent_detail", args=[rejected.pk])


def test_the_edit_page_keeps_the_unit_once_a_lot_names_the_item(client, people):
    item = add(people)
    url = reverse("laboratory:stock_item_edit", args=[item.pk])
    client.force_login(people["analyst"])
    form = client.get(url).content.decode()
    # While the unit may change, the level is in the unit chosen above it.
    assert "id_reorder_level_unit" not in form and "In the unit chosen above" in form
    assert 'value="1"' in form and "disabled" not in form.split('name="unit"')[1][:200]
    client.force_login(people["reviewer"])
    assert client.get(url).status_code == 403
    client.force_login(people["analyst"])
    values = {
        "name": "Synthetic acetonitrile",
        "unit": "mL",
        "reorder_level": "1000",
        "catalogue_number": "",
        "note": "",
        "reason": "Counted in mL",
        "expected_revision": item.revision,
    }
    assert client.post(url, values).status_code == 302
    item = StockItem.objects.get(pk=item.pk)
    assert (item.unit, item.reorder_level) == ("mL", D("1000"))
    make_reagent(people, "RG-1", item=item, stock_quantity=D("300"), stock_unit="mL")
    form = client.get(url).content.decode()
    assert "Lots name this stock item: its unit no longer changes." in form
    assert '<span class="input-group-text" id="id_reorder_level_unit">mL</span>' in form
    # A unit chosen while the page still offered it is refused once a lot names the item, not
    # dropped with the level saved in the old unit.
    changed = client.post(
        url, {**values, "unit": "L", "reorder_level": "0.5", "expected_revision": item.revision}
    )
    assert changed.status_code == 422
    assert "Lots name this stock item: its unit no longer changes." in changed.content.decode()
    assert StockItem.objects.get(pk=item.pk).reorder_level == D("1000")
    # The disabled field is not posted by the browser: the item keeps its unit.
    without = {key: value for key, value in values.items() if key != "unit"}
    response = client.post(
        url, {**without, "reorder_level": "500", "expected_revision": item.revision}
    )
    assert response.status_code == 302
    item = StockItem.objects.get(pk=item.pk)
    assert (item.unit, item.reorder_level) == ("mL", D("500"))
    stale = client.post(url, {**values, "expected_revision": 1})
    assert stale.status_code == 422


def test_the_lookup_offers_the_items_and_planning_lists_them_to_reorder(client, people):
    item = add(people)
    make_reagent(people, "RG-1", item=item, stock_quantity=D("100"), stock_unit="mL")
    client.force_login(people["auditor"])
    found = client.get(reverse("core:lookup", args=["stock-items"]), {"q": "acetonitrile"})
    assert [row["text"] for row in found.json()["results"]] == ["SI-ACN · Synthetic acetonitrile"]
    make_reagent(people, "RG-2", item=item)  # not counted: left out, and said so
    page = client.get(reverse("planning:reminders"), {"kind": "reorder", "within": "7"})
    page = page.content.decode()
    assert '<option value="reorder" selected' in page
    assert "SI-ACN · Synthetic acetonitrile" in page
    assert "0.1 L in stock, reorder at 1 L; lots not added: 1 not counted" in page
    services.record_stock_count(
        actor=people["analyst"],
        reagent=ReagentLot.objects.get(identifier="RG-1"),
        quantity=D("2"),
        unit="L",
        note="Delivery counted",
        expected_position=1,
    )
    page = client.get(reverse("planning:reminders"), {"kind": "reorder", "within": "7"})
    assert "SI-ACN" not in page.content.decode()
