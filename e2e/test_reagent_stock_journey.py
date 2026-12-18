"""The stock of reagent lots, in Chromium: an analyst records a lot with the quantity received and
a reminder level, a reviewer releases it and records two uses (one given in another unit), the
lot shows as low in stock on its page, in the Reagents list and among the reminders, a stock
count finds nothing left and records it used up; and an older lot recorded without a quantity
starts counting with its first stock count (synthetic data only)."""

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
from laboratory.models import ReagentLot, StockEntry
from laboratory.tests.helpers import PASSWORD, PIN
from suppliers.models import Supplier

ROLES = {"analyst": ["analyst"], "reviewer": ["reviewer"], "quality": ["quality"]}


@pytest.mark.django_db(transaction=True)
def test_a_lots_stock_is_used_runs_low_and_is_counted(live_server, django_user_model, artifacts):
    people = {}
    for name, roles in ROLES.items():
        user = django_user_model.objects.create_user(
            f"stk_{name}", password=PASSWORD, first_name="Synthetic", last_name=name.title()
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
    # A lot recorded before its stock was counted.
    older = services.receive_reagent(
        actor=people["analyst"],
        identifier="SYN-OLD-1",
        kind="reference_standard",
        name="Synthetic reference standard",
        registered_supplier=supplier,
        lot_number="SYN-STD-LOT",
        received_on=today - timedelta(days=40),
        expiry_date=today + timedelta(days=300),
        storage_condition="2–8 °C",
        reason="Synthetic receipt",
    )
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

        def record_use(quantity, unit, note):
            page.get_by_role("link", name="Record use", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            field("Quantity used").fill(quantity)
            pick(field("Unit"), label=unit)
            field("What it was used for").fill(note)
            page.get_by_role("dialog").get_by_role("button", name="Record use", exact=True).click()

        try:
            # The analyst records the lot with what it holds and a reminder level.
            login(people["analyst"])
            goto("laboratory:reagent_list")
            page.get_by_role("link", name="New reagent lot").first.click()
            field("Identifier").fill("SYN-STK-1")
            pick(field("Kind"), label="Reagent")
            field("Name").fill("Synthetic acetonitrile")
            pick(field("Supplier"), label="syn-chem · Synthetic Chemicals")
            field("Lot number").fill("SYN-ACN-LOT")
            field("Received on").fill(today.isoformat())
            field("Expiry date").fill((today + timedelta(days=200)).isoformat())
            field("Storage condition").fill("15–25 °C")
            field("Quantity received").fill("1")
            pick(field("Unit the stock is counted in"), label="L")
            field("Remind when this much is left").fill("0.3")
            field("Reason").fill("Synthetic receipt")
            page.get_by_role("button", name="Record lot", exact=True).click()
            expect(page.get_by_text("Lot recorded; independent release needed")).to_be_visible()
            lot_url = page.url
            expect(fact("In stock")).to_contain_text("1 L")
            expect(fact("Stock reminder")).to_contain_text("0.3 L")
            # Awaiting release, the lot is not used yet.
            expect(page.get_by_role("link", name="Record use")).to_have_count(0)
            sign_out()

            # A reviewer releases it and records two uses, one given in mL.
            login(people["reviewer"])
            page.goto(lot_url)
            page.get_by_role("link", name="Release for use", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            field("Signing username").fill(people["reviewer"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Certificate and dates checked")
            page.get_by_role("button", name="Sign and review", exact=True).click()
            expect(page.get_by_text("Lot released for use.")).to_be_visible()
            record_use("1.5", "L", "Mobile phase for synthetic assay A")
            expect(page.get_by_text("Only 1 L of lot SYN-STK-1 is left in stock.")).to_be_visible()
            field("Quantity used").fill("250")
            pick(field("Unit"), label="mL")
            page.get_by_role("dialog").get_by_role("button", name="Record use", exact=True).click()
            expect(page.get_by_text("Use recorded; 0.75 L left.")).to_be_visible()
            expect(fact("In stock")).to_contain_text("0.75 L")
            record_use("0.5", "L", "Mobile phase for synthetic assay B")
            expect(page.get_by_text("Use recorded; 0.25 L left.")).to_be_visible()
            expect(fact("In stock")).to_contain_text("Low in stock")
            stock = page.locator("section, .vr-panel", has_text="Stock").filter(
                has_text="Mobile phase for synthetic assay A"
            )
            expect(stock.first).to_contain_text("−0.25 L")
            shots("reagent-low-stock")
            goto("laboratory:reagent_list")
            page.goto(page.url + "?status=low_stock")
            expect(page.locator("table tbody tr", has_text="SYN-STK-1")).to_contain_text(
                "Low in stock"
            )
            goto("planning:reminders")
            row = page.locator("table tbody tr", has_text="SYN-STK-1")
            expect(row).to_contain_text("Low stock")
            expect(row).to_contain_text("0.25 L left, reminder at 0.3 L")
            sign_out()

            # The analyst counts the lot and finds nothing left: it is recorded used up.
            login(people["analyst"])
            page.goto(lot_url)
            page.locator(".vr-page-actions").get_by_role("button", name="More").click()
            page.get_by_role("link", name="Record stock count", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            field("Quantity found").fill("0")
            field("Why it was counted").fill("Bottle found empty at the weekly count")
            page.get_by_role("dialog").get_by_role("button", name="Record count").click()
            emptied = page.get_by_text("Nothing is left: the lot is recorded as used up.")
            expect(emptied).to_be_visible()
            expect(page.get_by_text("Used up", exact=True).first).to_be_visible()
            expect(page.get_by_role("link", name="Record use")).to_have_count(0)

            # The older lot starts counting with its first count, in units.
            goto("laboratory:reagent_detail", older.pk)
            expect(fact("In stock")).to_contain_text("Not counted")
            page.locator(".vr-page-actions").get_by_role("button", name="More").click()
            page.get_by_role("link", name="Record stock count", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            field("Quantity found").fill("3")
            pick(field("Unit the stock is counted in"), label="units (containers or items)")
            field("Why it was counted").fill("First count of the reference standards")
            page.get_by_role("dialog").get_by_role("button", name="Record count").click()
            expect(page.get_by_text("Stock counted: 3 units.")).to_be_visible()
            expect(fact("In stock")).to_contain_text("3 units")
            shots("reagent-first-count")
        finally:
            browser.close()

    lot = ReagentLot.objects.get(identifier="SYN-STK-1")
    entries = list(
        StockEntry.objects.filter(lot=lot)
        .order_by("position")
        .values_list("kind", "change", "balance")
    )
    assert entries == [
        ("received", Decimal("1"), Decimal("1")),
        ("used", Decimal("-0.25"), Decimal("0.75")),
        ("used", Decimal("-0.5"), Decimal("0.25")),
        ("counted", Decimal("-0.25"), Decimal("0")),
    ]
    assert lot.used_up_by == people["analyst"] and lot.stock_reminder == Decimal("0.3")
    actions = list(
        AuditEvent.objects.filter(object_type="laboratory.reagentlot", object_id=str(lot.pk))
        .order_by("occurred_at")
        .values_list("action", flat=True)
    )
    assert actions == [
        "reagent.received",
        "signed.reviewed",
        "reagent.stock_used",
        "reagent.stock_used",
        "reagent.stock_counted",
        "reagent.used_up",
    ]
    assert StockEntry.objects.get(lot=older).balance == Decimal("3")
    assert errors == []
