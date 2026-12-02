"""A reagent lot in use, in Chromium: an analyst records a lot from a supplier in the register with
its storage condition and an in-use period and attaches its certificate file, a reviewer releases
it, the lot waits for its opening, the analyst records the day it was opened (which sets its last
day of use), and a reviewer records it used up (synthetic data only)."""

import hashlib
import re
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from core.models import AuditEvent
from core.services import set_pin
from laboratory.models import ReagentCertificate, ReagentLot
from laboratory.tests.helpers import PASSWORD, PIN
from suppliers.models import Supplier

ROLES = {"analyst": ["analyst"], "reviewer": ["reviewer"], "quality": ["quality"]}
CERTIFICATE = b"%PDF-1.7\nSynthetic certificate of analysis for lot SYN-RG-LOT-7\n"


@pytest.mark.django_db(transaction=True)
def test_a_lot_is_opened_before_use_and_recorded_used_up(live_server, django_user_model, artifacts):
    people = {}
    for name, roles in ROLES.items():
        user = django_user_model.objects.create_user(
            f"rgu_{name}", password=PASSWORD, first_name="Synthetic", last_name=name.title()
        )
        user.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        set_pin(actor=user, pin=PIN, password=PASSWORD)
        people[name] = user
    Supplier.objects.create(
        code="syn-chem",
        name="Synthetic Chemicals",
        location="Synthetic Town, Nowhere",
        created_by=people["quality"],
    )
    today = timezone.localdate()
    received = today - timedelta(days=3)
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))

        def goto(name, *args):
            page.goto(live_server.url + reverse(name, args=args))

        def login(person):
            goto("login")
            page.get_by_label(re.compile(r"^Username\b")).fill(person.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(live_server.url + "/")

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
            # The analyst records the lot with its supplier, storage and in-use period.
            login(people["analyst"])
            goto("laboratory:reagent_list")
            page.get_by_role("link", name="New reagent lot").first.click()
            field("Identifier").fill("SYN-RG-7")
            pick(field("Kind"), label="Reagent")
            field("Name").fill("Synthetic buffer pH 7")
            field("Lot number").fill("SYN-RG-LOT-7")
            field("Received or prepared on").fill(received.isoformat())
            field("Expiry date").fill((today + timedelta(days=200)).isoformat())
            field("Storage condition").fill("2–8 °C, protected from light")
            field("In-use period after opening").fill("30")
            field("Reason").fill("Synthetic receipt")
            # Without a supplier the form keeps the entries and says what is missing.
            page.get_by_role("button", name="Record lot", exact=True).click()
            expect(page.get_by_text("Choose the supplier from the register.")).to_be_visible()
            pick(page.get_by_label("Supplier", exact=True), label="syn-chem · Synthetic Chemicals")
            page.get_by_role("button", name="Record lot", exact=True).click()
            expect(page.get_by_text("Lot recorded; independent release needed")).to_be_visible()
            lot_url = page.url
            expect(fact("Supplier")).to_contain_text("Synthetic Chemicals")
            expect(fact("In-use period after opening")).to_contain_text("30 days")
            expect(fact("Opened")).to_contain_text("Not recorded")

            # The analyst attaches the supplier's certificate as a file.
            page.get_by_role("link", name="Attach certificate", exact=True).click()
            page.get_by_label(re.compile(r"^File\b")).set_input_files(
                {"name": "coa-syn-rg-7.pdf", "mimeType": "application/pdf", "buffer": CERTIFICATE}
            )
            page.get_by_role("button", name="Attach file", exact=True).click()
            expect(page.get_by_text("Certificate file attached.")).to_be_visible()
            expect(page.get_by_role("link", name="coa-syn-rg-7.pdf")).to_be_visible()
            sign_out()

            # A reviewer releases it; it still waits for its opening.
            login(people["reviewer"])
            page.goto(lot_url)
            with page.expect_download() as download_info:
                page.get_by_role("link", name="coa-syn-rg-7.pdf").click()
            with open(download_info.value.path(), "rb") as handle:
                assert handle.read() == CERTIFICATE
            page.get_by_role("link", name="Release for use", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            field("Signing username").fill(people["reviewer"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Certificate, storage and dates checked")
            page.get_by_role("button", name="Sign and review", exact=True).click()
            expect(page.get_by_text("Lot released for use.")).to_be_visible()
            waiting = page.get_by_text("record the day it was opened before it is used")
            expect(waiting).to_be_visible()
            expect(page.get_by_role("link", name="Record opening")).to_have_count(0)
            sign_out()

            # The analyst records the opening, which sets the last day of use.
            login(people["analyst"])
            page.goto(lot_url)
            shots("reagent-not-opened")
            page.get_by_role("link", name="Record opening", exact=True).click()
            expect(field("Opened on")).to_have_value(today.isoformat())
            field("Opened on").fill(received.isoformat())
            field("Note").fill("Bottle 1 of 2")
            page.get_by_role("button", name="Record opening", exact=True).click()
            last_day = received + timedelta(days=29)
            expect(
                page.get_by_text(f"Opening recorded; last day of use {last_day.isoformat()}.")
            ).to_be_visible()
            expect(fact("Last day of use")).to_contain_text("(end of the in-use period)")
            expect(page.get_by_text("Expiring soon").first).to_be_visible()
            shots("reagent-opened")
            goto("laboratory:reagent_list")
            page.goto(page.url + "?status=expiring")
            expect(page.locator("table tbody tr", has_text="SYN-RG-7")).to_be_visible()
            sign_out()

            # A reviewer records it used up; it takes no further use.
            login(people["reviewer"])
            page.goto(lot_url)
            page.get_by_role("link", name="Record used up", exact=True).click()
            field("Reason").fill("Both bottles empty")
            page.get_by_role("button", name="Record used up", exact=True).click()
            expect(page.get_by_text("Lot recorded as used up.")).to_be_visible()
            expect(page.get_by_text("Used up", exact=True).first).to_be_visible()
            expect(page.get_by_role("link", name="Attach certificate")).to_have_count(0)
            shots("reagent-used-up")
        finally:
            browser.close()

    lot = ReagentLot.objects.get(identifier="SYN-RG-7")
    assert lot.registered_supplier.code == "syn-chem" and lot.supplier == "Synthetic Chemicals"
    assert lot.opened_on == received and lot.last_use_on == received + timedelta(days=29)
    assert lot.used_up_by == people["reviewer"]
    stored = ReagentCertificate.objects.get(lot=lot)
    assert stored.sha256 == hashlib.sha256(CERTIFICATE).hexdigest()
    actions = list(
        AuditEvent.objects.filter(object_type="laboratory.reagentlot", object_id=str(lot.pk))
        .order_by("occurred_at")
        .values_list("action", flat=True)
    )
    assert actions == [
        "reagent.received",
        "reagent.certificate_attached",
        "signed.reviewed",
        "reagent.opened",
        "reagent.used_up",
    ]
    assert errors == []
