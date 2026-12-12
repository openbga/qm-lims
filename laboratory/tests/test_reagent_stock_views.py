"""Pages of a lot's stock: the quantity on New reagent lot and New prepared solution, Record use,
Record stock count, Change stock reminder, and what the lot's record, the Reagents list, the lot
lookup and planning's reminders show (synthetic data only)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from laboratory import services
from laboratory.models import ReagentLot, StockEntry

from .helpers import make_reagent, synthetic_supplier

pytestmark = pytest.mark.django_db(transaction=True)

D = Decimal


def today():
    return timezone.localdate()


def stocked(people, identifier="RG-STK", quantity="500", unit="mL", **overrides):
    return make_reagent(
        people, identifier, stock_quantity=D(quantity), stock_unit=unit, **overrides
    )


def test_a_lot_is_recorded_with_its_quantity_and_reminder(client, people):
    supplier = synthetic_supplier(people)
    client.force_login(people["analyst"])
    url = reverse("laboratory:reagent_new")
    form = client.get(url).content.decode()
    assert "Quantity received" in form and "Unit the stock is counted in" in form
    assert form.index("In-use period after opening") < form.index("Quantity received")
    values = {
        "identifier": "RG-WEB",
        "kind": "reagent",
        "name": "Synthetic acetonitrile",
        "registered_supplier": supplier.pk,
        "lot_number": "SUP-9",
        "received_on": today().isoformat(),
        "expiry_date": (today() + timedelta(days=90)).isoformat(),
        "storage_condition": "15–25 °C",
        "stock_quantity": "2.5",
        "stock_unit": "L",
        "stock_reminder": "0.5",
        "reason": "Synthetic receipt",
    }
    missing = client.post(url, {**values, "stock_unit": ""})
    assert missing.status_code == 422
    assert "Give the quantity and the unit together." in missing.content.decode()
    orphan = client.post(url, {**values, "stock_quantity": "", "stock_unit": ""})
    assert "A reminder needs the quantity and its unit." in orphan.content.decode()
    response = client.post(url, values)
    lot = ReagentLot.objects.get(identifier="RG-WEB")
    assert response.status_code == 302
    assert lot.stock_reminder == D("0.5")
    assert lot.stock_entries.get().balance == D("2.5")
    page = client.get(reverse("laboratory:reagent_detail", args=[lot.pk])).content.decode()
    assert "In stock" in page and "2.5 L" in page and "Stock reminder" in page
    assert "Received" in page


def test_a_solution_is_recorded_with_its_quantity_prepared(client, people):
    source = stocked(people, "RG-SRC")
    client.force_login(people["analyst"])
    url = reverse("laboratory:reagent_prepare")
    form = client.get(url).content.decode()
    assert "Quantity prepared" in form and "<legend>Stock</legend>" in form
    values = {
        "identifier": "PREP-WEB",
        "name": "Synthetic mobile phase",
        "lot_number": "MP-1",
        "received_on": today().isoformat(),
        "period_days": "7",
        "storage_condition": "15–25 °C",
        "stock_quantity": "1",
        "stock_unit": "L",
        "reason": "Synthetic preparation",
        "components-TOTAL_FORMS": "1",
        "components-INITIAL_FORMS": "0",
        "components-MIN_NUM_FORMS": "0",
        "components-MAX_NUM_FORMS": "10",
        "components-0-lot": source.pk,
        "components-0-quantity": "600",
        "components-0-unit": "mL",
    }
    refused = client.post(url, values)
    assert refused.status_code == 422
    assert "Only 500 mL of lot RG-SRC is left in stock." in refused.content.decode()
    response = client.post(url, {**values, "components-0-quantity": "250"})
    assert response.status_code == 302
    solution = ReagentLot.objects.get(identifier="PREP-WEB")
    assert solution.stock_entries.get().kind == "prepared"
    page = client.get(reverse("laboratory:reagent_detail", args=[source.pk])).content.decode()
    assert "Taken for a preparation" in page and "PREP-WEB" in page and "250 mL" in page


def test_the_lot_lookup_shows_what_is_left(client, people):
    stocked(people, "RG-LOOK", quantity="3", unit="units")
    make_reagent(people, "RG-NONE")
    client.force_login(people["analyst"])
    found = client.get(reverse("core:lookup", args=["preparation-sources"]), {"q": "RG-"}).json()
    labels = [item["text"] for item in found["results"]]
    assert "RG-LOOK · Synthetic buffer · 3 units left" in labels
    assert "RG-NONE · Synthetic buffer" in labels


def test_a_use_is_recorded_from_the_lots_page(client, people):
    lot = stocked(people)
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    url = reverse("laboratory:reagent_stock_use", args=[lot.pk])
    client.force_login(people["reviewer"])
    page = client.get(detail).content.decode()
    assert f'href="{url}"' in page
    form = client.get(url).content.decode()
    assert "500 mL is left in stock." in form and "What it was used for" in form
    assert '<option value="µL"' in form and '<option value="g"' not in form
    too_much = client.post(url, {"quantity": "0.6", "unit": "L", "note": "Assay"})
    assert too_much.status_code == 422
    assert "Only 500 mL of lot RG-STK is left in stock." in too_much.content.decode()
    response = client.post(url, {"quantity": "0.125", "unit": "L", "note": "Assay of S-1"})
    assert response.status_code == 302 and response.url == detail
    page = client.get(detail).content.decode()
    assert "375 mL" in page and "−125 mL" in page and "Assay of S-1" in page
    assert "0.125 L" in page
    client.force_login(people["auditor"])
    assert client.get(url).status_code == 403
    assert f'href="{url}"' not in client.get(detail).content.decode()


def test_the_lots_page_offers_a_first_count_and_no_use_while_stock_is_not_counted(client, people):
    lot = make_reagent(people, "RG-OLD")
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    use = reverse("laboratory:reagent_stock_use", args=[lot.pk])
    url = reverse("laboratory:reagent_stock_count", args=[lot.pk])
    client.force_login(people["analyst"])
    page = client.get(detail).content.decode()
    assert "Not counted" in page and f'href="{url}"' in page and f'href="{use}"' not in page
    assert "The stock of this lot is not counted." in page
    form = client.get(url).content.decode()
    assert "Its stock is not counted yet." in form and "Unit the stock is counted in" in form
    response = client.post(
        url, {"quantity": "4", "unit": "units", "note": "First count", "expected_position": "0"}
    )
    assert response.status_code == 302
    entry = StockEntry.objects.get(lot=lot)
    assert (entry.kind, entry.balance, entry.unit) == ("counted", D("4"), "units")
    stale = client.post(
        url, {"quantity": "3", "unit": "units", "note": "Again", "expected_position": "0"}
    )
    assert stale.status_code == 422
    assert "changed since you opened this page" in stale.content.decode()
    client.force_login(people["auditor"])
    assert client.get(url).status_code == 403


def test_the_reminder_is_set_by_a_recorder_and_shows_the_lot_low_in_stock(client, people):
    lot = stocked(people)
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    url = reverse("laboratory:reagent_stock_reminder", args=[lot.pk])
    client.force_login(people["reviewer"])
    assert client.get(url).status_code == 403
    client.force_login(people["analyst"])
    form = client.get(url).content.decode()
    assert '<span class="input-group-text" id="id_level_unit">mL</span>' in form
    assert 'unit="mL"' not in form
    response = client.post(
        url, {"level": "500", "reason": "Two weeks to reorder", "expected_revision": lot.revision}
    )
    assert response.status_code == 302
    stale = client.post(url, {"level": "400", "expected_revision": lot.revision})
    assert stale.status_code == 422
    page = client.get(detail).content.decode()
    assert "Low in stock" in page
    # The level is shown as entered, not padded to the stored decimals.
    assert 'value="500"' in client.get(url).content.decode()
    listed = client.get(reverse("laboratory:reagent_list"), {"status": "low_stock"})
    listed = listed.content.decode()
    assert "RG-STK" in listed and "Low in stock" in listed and "In stock" in listed
    services.set_stock_reminder(
        actor=people["quality"],
        reagent=lot,
        level=D("100"),
        expected_revision=ReagentLot.objects.get(pk=lot.pk).revision,
    )
    listed = client.get(reverse("laboratory:reagent_list"), {"status": "low_stock"})
    assert "RG-STK" not in listed.content.decode()
    plain = client.get(reverse("laboratory:reagent_list")).content.decode()
    assert "500 mL" in plain
    services.record_stock_use(
        actor=people["analyst"], reagent=lot, quantity=D("450"), unit="mL", note="Assay"
    )
    reminders = client.get(reverse("planning:reminders"), {"kind": "stock", "within": "7"})
    page = reminders.content.decode()
    assert '<option value="stock" selected' in page and "RG-STK · Synthetic buffer" in page


def test_planning_reminds_a_lot_low_in_stock(client, people):
    lot = stocked(people, stock_reminder=D("100"))
    services.record_stock_use(
        actor=people["analyst"], reagent=lot, quantity=D("450"), unit="mL", note="Assay"
    )
    client.force_login(people["analyst"])
    page = client.get(reverse("planning:reminders")).content.decode()
    assert "Low stock" in page and "RG-STK · Synthetic buffer" in page
    assert "50 mL left, reminder at 100 mL" in page and "Low in stock" in page


def test_a_used_up_lot_shows_its_stock_history_and_no_stock_actions(client, people):
    lot = stocked(people)
    services.use_up_reagent(
        actor=people["analyst"],
        reagent=lot,
        expected_revision=ReagentLot.objects.get(pk=lot.pk).revision,
        reason="Finished",
    )
    client.force_login(people["analyst"])
    page = client.get(reverse("laboratory:reagent_detail", args=[lot.pk])).content.decode()
    assert "Written off" in page and "−500 mL" in page
    for name in ("reagent_stock_use", "reagent_stock_count", "reagent_stock_reminder"):
        assert reverse(f"laboratory:{name}", args=[lot.pk]) not in page


def test_a_lot_not_fit_for_use_now_offers_no_use(client, people):
    lot = stocked(people, in_use_days=30)
    client.force_login(people["analyst"])
    page = client.get(reverse("laboratory:reagent_detail", args=[lot.pk])).content.decode()
    assert "500 mL" in page
    assert reverse("laboratory:reagent_stock_use", args=[lot.pk]) not in page
    assert reverse("laboratory:reagent_stock_count", args=[lot.pk]) in page
