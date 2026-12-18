"""Stock items, in Chromium: an analyst adds a reagent to the stock items with a reorder level,
records a new lot from the item's page (the form starts from the item), names the item on an
older lot from that lot's page, sees what is in stock across both lots, and quality raises the
reorder level so the item shows to reorder in the list and among the reminders (synthetic data
only)."""

import re
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from core.models import AuditEvent
from core.services import set_pin
from laboratory import services
from laboratory.models import ReagentLot, StockItem
from laboratory.tests.helpers import PASSWORD, PIN
from suppliers.models import Supplier

ROLES = {"analyst": ["analyst"], "reviewer": ["reviewer"], "quality": ["quality"]}


def release(people, lot):
    services.release_reagent(
        actor=people["reviewer"],
        pin=PIN,
        reagent=lot,
        expected_revision=lot.revision,
        reason="Synthetic release",
    )


@pytest.mark.django_db(transaction=True)
def test_a_stock_item_adds_up_its_lots_against_its_reorder_level(
    live_server, django_user_model, artifacts
):
    people = {}
    for name, roles in ROLES.items():
        user = django_user_model.objects.create_user(
            f"sti_{name}", password=PASSWORD, first_name="Synthetic", last_name=name.title()
        )
        user.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        set_pin(actor=user, pin=PIN, password=PASSWORD)
        people[name] = user
    supplier = Supplier.objects.create(
        code="syn-chem",
        name="Synthetic Chemicals",
        location="Synthetic Town, Nowhere",
        created_by=people["quality"],
    )
    today = timezone.localdate()
    # A released lot recorded before the stock item existed, with 800 mL in stock.
    older = services.receive_reagent(
        actor=people["analyst"],
        identifier="SYN-ACN-OLD",
        kind="reagent",
        name="Synthetic acetonitrile",
        registered_supplier=supplier,
        lot_number="SYN-ACN-LOT-0",
        received_on=today - timedelta(days=30),
        expiry_date=today + timedelta(days=300),
        storage_condition="15–25 °C",
        stock_quantity=Decimal("800"),
        stock_unit="mL",
        reason="Synthetic receipt",
    )
    release(people, ReagentLot.objects.get(pk=older.pk))
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))

        def goto(name, *args):
            page.goto(live_server.url + reverse(name, args=args))

        def login(person):
            goto("login")
            page.get_by_label(re.compile(r"^Username\b")).fill(person.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))

        def sign_out():
            page.get_by_role("button", name="Sign out", exact=True).click()

        def field(label):
            return labelled(page, label)

        def fact(label):
            name = page.locator("dt", has_text=re.compile(rf"^\s*{re.escape(label)}\s*$"))
            return page.locator("dl.vr-facts > div", has=name)

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            # The analyst adds the reagent to the stock items from the Laboratory tabs.
            login(people["analyst"])
            goto("laboratory:reagent_list")
            page.get_by_role("link", name="Stock items", exact=True).first.click()
            page.get_by_role("link", name="New stock item").first.click()
            field("Code").fill("SYN-ACN")
            field("Name").fill("Synthetic acetonitrile")
            pick(field("Kind"), label="Reagent")
            pick(field("Unit the stock is added up in"), label="L")
            field("Reorder level").fill("1.5")
            field("Catalogue number").fill("SYN-CAT-100")
            field("Reason").fill("Kept in stock for the synthetic assays")
            page.get_by_role("button", name="Add stock item", exact=True).click()
            expect(page.get_by_text("Stock item SYN-ACN added.")).to_be_visible()
            item_url = page.url
            # Nothing is in stock yet: at or below the reorder level.
            expect(fact("In stock")).to_contain_text("Reorder")
            expect(fact("Reorder level")).to_contain_text("1.5 L")

            # A delivery comes: the new lot's form starts from the item.
            page.get_by_role("link", name="New lot", exact=True).click()
            expect(field("Name")).to_have_value("Synthetic acetonitrile")
            field("Identifier").fill("SYN-ACN-NEW")
            pick(field("Supplier"), label="syn-chem · Synthetic Chemicals")
            field("Lot number").fill("SYN-ACN-LOT-1")
            field("Received on").fill(today.isoformat())
            field("Expiry date").fill((today + timedelta(days=200)).isoformat())
            field("Storage condition").fill("15–25 °C")
            field("Quantity received").fill("1")
            pick(field("Unit the stock is counted in"), label="L")
            field("Reason").fill("Synthetic receipt")
            page.get_by_role("button", name="Record lot", exact=True).click()
            expect(page.get_by_text("Lot recorded; independent release needed")).to_be_visible()
            expect(fact("Stock item")).to_contain_text("SYN-ACN")

            # The older lot names the item from its own page.
            goto("laboratory:reagent_detail", older.pk)
            page.locator(".vr-page-actions").get_by_role("button", name="More").click()
            page.get_by_role("link", name="Set stock item", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            pick(field("Stock item"), label="SYN-ACN · Synthetic acetonitrile")
            page.get_by_role("dialog").get_by_role("button", name="Save stock item").click()
            expect(page.get_by_text("Lot SYN-ACN-OLD is a lot of SYN-ACN.")).to_be_visible()
            expect(fact("Stock item")).to_contain_text("SYN-ACN")

            # Both lots are added up in litres: one released, one awaiting release.
            page.goto(item_url)
            expect(fact("In stock")).to_contain_text("1.8 L (0.8 L released, 1 L awaiting release)")
            lots = page.locator("table tbody tr")
            expect(lots.filter(has_text="SYN-ACN-OLD")).to_contain_text("Released")
            expect(lots.filter(has_text="SYN-ACN-NEW")).to_contain_text("Awaiting release")
            shots("stock-item")
            sign_out()

            # Quality raises the reorder level: the item is now to reorder.
            login(people["quality"])
            page.goto(item_url)
            page.get_by_role("link", name="Edit stock item", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            field("Reorder level").fill("2")
            field("Reason for the change").fill("Two weeks of use at the new assay volume")
            page.get_by_role("dialog").get_by_role("button", name="Save changes").click()
            expect(page.get_by_text("Stock item SYN-ACN changed.")).to_be_visible()
            expect(fact("In stock")).to_contain_text("Reorder")
            goto("laboratory:stock_item_list")
            page.goto(page.url + "?status=reorder")
            expect(page.locator("table tbody tr", has_text="SYN-ACN")).to_contain_text("Reorder")
            shots("stock-items-to-reorder")
            goto("planning:reminders")
            row = page.locator("table tbody tr", has_text="SYN-ACN")
            expect(row).to_contain_text("Stock to reorder")
            expect(row).to_contain_text("reorder at 2 L")
            goto("laboratory:overview")
            expect(page.get_by_text("Stock items to reorder")).to_be_visible()
        finally:
            browser.close()

    item = StockItem.objects.get(code="SYN-ACN")
    assert item.reorder_level == Decimal("2") and item.revision == 2
    assert set(item.lots.values_list("identifier", flat=True)) == {"SYN-ACN-OLD", "SYN-ACN-NEW"}
    actions = list(
        AuditEvent.objects.filter(object_type="laboratory.stockitem", object_id=str(item.pk))
        .order_by("occurred_at")
        .values_list("action", flat=True)
    )
    assert actions == ["stock_item.added", "stock_item.changed"]
    assert AuditEvent.objects.filter(
        action="reagent.stock_item", object_id=str(older.pk), actor=people["analyst"]
    ).exists()
    assert errors == []
