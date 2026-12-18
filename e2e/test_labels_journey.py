"""Labels and scanning, in Chromium: an analyst prints a reagent lot's label from its record,
then opens records from the Scan page as a scanner would, by typing an identifier and Enter: one
record opens at once, an identifier nothing has says so and leaves the field empty for the next
scan, and an identifier a lot and a reagent lot share lists both."""

import re

import pytest
from django.urls import reverse
from helpers import ACTION_TIMEOUT_MS, db_call, home_url
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from catalog.tests.factories import PASSWORD, person
from laboratory.tests.helpers import make_lot, make_reagent


@pytest.fixture
def world(db):
    people = {
        "analyst": person("analyst-labels", "analyst"),
        "quality": person("qa-labels", "quality"),
    }
    reagent = make_reagent(
        people, "RG-E2E-1", release=False, storage_condition="2–8 °C, protected from light"
    )
    lot = make_lot(people, "SHARED-E2E-1")
    twin = make_reagent(people, "SHARED-E2E-1", release=False)
    return {"people": people, "reagent": reagent, "lot": lot, "twin": twin}


@pytest.mark.django_db(transaction=True)
def test_a_label_is_printed_and_scanned_records_open(live_server, world, artifacts):
    analyst, reagent = world["people"]["analyst"], world["reagent"]
    detail = live_server.url + reverse("laboratory:reagent_detail", args=[reagent.pk])
    label_url = reverse("labels:label", args=["reagent", reagent.pk])
    scan_url = live_server.url + reverse("labels:scan")
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        def scan(code):
            field = labelled(page, "Identifier")
            expect(field).to_be_focused()
            field.press_sequentially(code)
            field.press("Enter")

        try:
            page.goto(live_server.url + reverse("login"))
            page.get_by_label(re.compile(r"^Username\b")).fill(analyst.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))

            # The reagent lot's record offers its label: a PDF the browser prints.
            page.goto(detail)
            link = page.locator(f".vr-main a[href='{label_url}']")
            expect(link).to_have_count(1)
            expect(link).to_have_text(re.compile("Print label"))
            pdf = page.request.get(live_server.url + label_url)
            assert pdf.status == 200
            assert pdf.headers["content-type"] == "application/pdf"
            assert pdf.body().startswith(b"%PDF-")

            # Scan, from the sidebar: one record opens at once.
            page.get_by_role("link", name="Scan", exact=True).click()
            expect(page).to_have_url(scan_url)
            scan("RG-E2E-1")
            expect(page).to_have_url(detail)
            expect(page.locator(".vr-main")).to_contain_text("RG-E2E-1")

            # An identifier nothing has: the notice names it, and the field waits empty.
            page.goto(scan_url)
            scan("NO-SUCH-E2E")
            expect(page.get_by_text("Nothing has the identifier")).to_be_visible()
            expect(page.locator(".vr-main")).to_contain_text("NO-SUCH-E2E")
            expect(labelled(page, "Identifier")).to_have_value("")

            # A lot and a reagent lot share an identifier: both are listed, and one opens.
            scan("SHARED-E2E-1")
            results = page.locator(
                "section", has=page.get_by_role("heading", name="Records with this identifier")
            )
            expect(results.get_by_role("row")).to_have_count(3)
            expect(results).to_contain_text("Lot")
            expect(results).to_contain_text("Reagent or standard lot")
            shots("scan-shared")
            lot = world["lot"]
            results.get_by_role("row", name=re.compile(r"\bLot\b")).get_by_role(
                "link", name="SHARED-E2E-1"
            ).click()
            expect(page).to_have_url(live_server.url + reverse("quality:lot_detail", args=[lot.pk]))
            assert db_call(lambda: type(lot).objects.filter(number="SHARED-E2E-1").count()) == 1
            assert errors == []
        finally:
            browser.close()
