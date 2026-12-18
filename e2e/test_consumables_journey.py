"""Consumables, in Chromium: an analyst adds a consumable to the stock items with a reorder level,
records a lot received from the item's page (the form starts from the item), records a use that
takes the stock below the reorder level, sees the item to reorder in the list and among the
reminders with a second lot that expires soon, records a stock count, and quality writes off what
is left with a reason (synthetic data only)."""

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
from laboratory.models import ConsumableLot, StockItem
from laboratory.tests.helpers import PASSWORD, PIN

ROLES = {"analyst": ["analyst"], "quality": ["quality"]}


@pytest.mark.django_db(transaction=True)
def test_a_consumable_is_received_used_counted_and_written_off(
    live_server, django_user_model, artifacts
):
    people = {}
    for name, roles in ROLES.items():
        user = django_user_model.objects.create_user(
            f"cns_{name}", password=PASSWORD, first_name="Synthetic", last_name=name.title()
        )
        user.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        set_pin(actor=user, pin=PIN, password=PASSWORD)
        people[name] = user
    today = timezone.localdate()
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

        def dialog_button(name):
            return page.get_by_role("dialog").get_by_role("button", name=name, exact=True)

        def more(name):
            page.locator(".vr-page-actions").get_by_role("button", name="More").click()
            page.get_by_role("link", name=name, exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        def receive(quantity, lot_number, expiry):
            """Record a lot from the consumable's page: the form starts from the item."""
            page.goto(item_url)
            page.get_by_role("link", name="New consumable lot", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            expect(page.get_by_role("dialog")).to_contain_text("CN-SYN-VIAL")
            field("Quantity received").fill(quantity)
            field("Received on").fill(today.isoformat())
            field("Expiry date").fill(expiry.isoformat())
            field("Supplier lot").fill(lot_number)
            field("Supplier").fill("Synthetic Labware")
            field("Where it is kept").fill("Store room, shelf 3")
            dialog_button("Record lot").click()

        try:
            # The analyst adds the consumable to the stock items from the Laboratory tabs.
            login(people["analyst"])
            goto("laboratory:reagent_list")
            page.get_by_role("link", name="Stock items", exact=True).first.click()
            page.get_by_role("link", name="New stock item").first.click()
            field("Code").fill("CN-SYN-VIAL")
            field("Name").fill("Synthetic 2 mL HPLC vial")
            pick(field("Kind"), label="Consumable")
            pick(field("Unit the stock is added up in"), label="units (containers or items)")
            field("Reorder level").fill("500")
            field("Reason").fill("Kept in stock for the synthetic HPLC assays")
            page.get_by_role("button", name="Add stock item", exact=True).click()
            expect(page.get_by_text("Stock item CN-SYN-VIAL added.")).to_be_visible()
            item_url = page.url

            # A delivery of 1000 vials comes.
            receive("1000", "SYN-VIAL-LOT-1", today + timedelta(days=700))
            expect(page.get_by_text("Lot CN-SYN-VIAL-1 recorded in stock.")).to_be_visible()
            lot_url = page.url
            expect(fact("In stock")).to_contain_text("1000 units")
            expect(fact("Supplier lot")).to_contain_text("SYN-VIAL-LOT-1")

            # A sequence uses 600 of them.
            page.get_by_role("link", name="Record use", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            field("Quantity used").fill("600")
            field("What it was used for").fill("Synthetic HPLC sequence SEQ-1")
            dialog_button("Record use").click()
            expect(page.get_by_text("Use recorded; 400 units left.")).to_be_visible()
            shots("consumable-lot")

            # A second lot expires within the reminders' window.
            receive("80", "SYN-VIAL-LOT-2", today + timedelta(days=5))
            expect(page.get_by_text("Lot CN-SYN-VIAL-2 recorded in stock.")).to_be_visible()
            expect(fact("Expiry date")).to_contain_text("Expiring soon")

            # 480 vials in stock, below the reorder level of 500.
            page.goto(item_url)
            expect(fact("In stock")).to_contain_text("Reorder")
            expect(fact("In stock")).to_contain_text("480 units")
            lots = page.locator("table tbody tr")
            expect(lots.filter(has_text="CN-SYN-VIAL-1")).to_contain_text("400 units")
            shots("consumable-item")
            goto("laboratory:stock_item_list")
            page.goto(page.url + "?status=reorder")
            expect(page.locator("table tbody tr", has_text="CN-SYN-VIAL")).to_contain_text(
                "Reorder"
            )
            goto("planning:reminders")
            reorder = page.locator("table tbody tr", has_text="Stock to reorder")
            expect(reorder.filter(has_text="CN-SYN-VIAL")).to_contain_text("reorder at 500 units")
            expiring = page.locator("table tbody tr", has_text="CN-SYN-VIAL-2")
            expect(expiring).to_contain_text("Expires in 5 days")

            # A stock count of the first lot finds 390.
            page.goto(lot_url)
            more("Record stock count")
            field("Quantity found").fill("390")
            field("Why it was counted").fill("Synthetic monthly stock count")
            dialog_button("Record count").click()
            expect(page.get_by_text("Stock count recorded; 390 units left.")).to_be_visible()
            sign_out()

            # Quality writes off the rest: the packaging was found damaged.
            login(people["quality"])
            page.goto(lot_url)
            more("Write off")
            field("Reason").fill("Synthetic: packaging found open and dusty")
            dialog_button("Write off").click()
            expect(
                page.get_by_text("390 units of CN-SYN-VIAL-1 written off; the lot is recorded")
            ).to_be_visible()
            expect(page.locator("main")).to_contain_text("Written off")
            expect(page.get_by_role("link", name="Record use", exact=True)).to_have_count(0)
            goto("laboratory:consumable_list")
            page.goto(page.url + "?status=used_up")
            expect(page.locator("table tbody tr", has_text="CN-SYN-VIAL-1")).to_contain_text(
                "Written off"
            )
            shots("consumables-used-up")
        finally:
            browser.close()

    item = StockItem.objects.get(code="CN-SYN-VIAL")
    assert item.kind == "consumable" and item.reorder_level == Decimal("500")
    first = ConsumableLot.objects.get(identifier="CN-SYN-VIAL-1")
    assert first.used_up_by == people["quality"]
    kinds = list(first.stock_entries.order_by("position").values_list("kind", "balance"))
    assert kinds == [
        ("received", Decimal(1000)),
        ("used", Decimal(400)),
        ("counted", Decimal(390)),
        ("written_off", Decimal(0)),
    ]
    actions = list(
        AuditEvent.objects.filter(object_type="laboratory.consumablelot", object_id=str(first.pk))
        .order_by("occurred_at")
        .values_list("action", flat=True)
    )
    assert actions == [
        "consumable.received",
        "consumable.used",
        "consumable.counted",
        "consumable.written_off",
        "consumable.used_up",
    ]
    assert errors == []
