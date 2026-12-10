"""The flora by organism, in Chromium: an auditor opens Trends › Flora, sees Staphylococcus
epidermidis found in two monitoring areas and in a lot's test and Bacillus cereus new in the
period, narrows the flora to one area, follows the organism to its isolates, exports them, and
from the lot's isolate follows "Same organism" back to them (synthetic data only)."""

import csv
import io
import re

import pytest
from django.urls import reverse
from helpers import ACTION_TIMEOUT_MS, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from analytical.tests.conftest import FIXTURES
from monitoring.tests.conftest import PASSWORD
from trending.tests.test_flora import (
    CEREUS,
    EPIDERMIDIS,
    em_isolate,
    em_point,
    em_review,
    lab_people,
    lot_isolate,
    lot_review,
)


@pytest.mark.django_db(transaction=True)
def test_the_flora_leads_from_an_organism_to_its_isolates(
    live_server, django_user_model, settings, artifacts
):
    settings.ANALYTICAL_REQUIREMENT_PROVIDER = FIXTURES
    settings.ANALYTICAL_BENCH = "analytical.fixtures.SyntheticBench"
    people = lab_people(django_user_model)
    em, lot = people["em"], people["lot"]
    filling = em_point(em, "SYN-FL-A1", "Filling", "Grade A")
    corridor = em_point(em, "SYN-FL-C1", "Corridor", "Grade C")
    first = em_isolate(em, filling, EPIDERMIDIS)
    em_review(em, first.identifications.get())
    em_isolate(em, corridor, EPIDERMIDIS)
    em_isolate(em, filling, CEREUS | {"method": "sequencing"})
    lot_isolate_, identification = lot_isolate(lot, EPIDERMIDIS, days_ago=3)
    lot_review(lot, identification)
    auditor = em["auditor"]
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))

        def field(label, scope=None):
            return labelled(scope or page, label)

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            page.goto(live_server.url + reverse("login"))
            page.get_by_label(re.compile(r"^Username\b")).fill(auditor.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))

            # Trends › Flora: one row per organism, most isolates first.
            page.get_by_role("link", name="Trends", exact=True).click()
            page.get_by_role("link", name="Flora", exact=True).click()
            expect(page).to_have_url(re.compile(r"/trends/flora/$"))
            summary = re.compile(r"4 isolates of 2 organisms, 2 first found")
            expect(page.get_by_text(summary)).to_be_visible()
            table = page.locator("table[data-vr-grid]")
            rows = table.locator("tbody tr")
            expect(rows).to_have_count(2)
            staph = rows.first.get_by_role("rowheader")
            expect(staph).to_contain_text("Staphylococcus epidermidis")
            expect(rows.first.get_by_role("cell").first).to_have_text("3")
            cereus = rows.filter(has_text="Bacillus cereus")
            expect(cereus.get_by_text("New in this period")).to_be_visible()
            assert "Corridor (Grade C); Filling (Grade A)" in page.content()
            shots("flora")

            # One area: the isolates of the lot fall away.
            page.get_by_role("button", name="More filters", exact=True).click()
            pick(field("Area"), label="Filling")
            page.get_by_role("button", name="Apply", exact=True).click()
            expect(page).to_have_url(re.compile(r"area=Filling"))
            staph = rows.filter(has_text="Staphylococcus epidermidis")
            expect(staph.get_by_role("cell").first).to_have_text("1")
            expect(rows).to_have_count(2)

            # The organism's isolates, with the area carried; then without it.
            staph.get_by_role("link", name="Staphylococcus epidermidis").click()
            expect(page.get_by_role("heading", level=1)).to_have_text("Staphylococcus epidermidis")
            nav = page.get_by_role("navigation", name="Breadcrumb")
            expect(nav.get_by_role("link", name="Flora")).to_have_attribute(
                "href", re.compile(r"area=Filling")
            )
            expect(table.locator("tbody tr")).to_have_count(1)
            expect(table.get_by_role("link", name=first.identifier)).to_be_visible()
            page.get_by_role("link", name="Clear all", exact=True).click()
            expect(table.locator("tbody tr")).to_have_count(3)
            expect(table.get_by_role("link", name=lot_isolate_.identifier)).to_be_visible()
            with page.expect_download() as download:
                page.get_by_role("button", name="Export filtered CSV", exact=True).click()
            exported = list(csv.reader(io.StringIO(download.value.path().read_text())))
            assert exported[0][:3] == ["isolate", "found_on", "found_in"]
            assert sorted(row[2] for row in exported[1:]) == [
                "lot test",
                "monitoring sample",
                "monitoring sample",
            ]
            shots("flora-organism")

            # From the lot's isolate, the same organism found elsewhere.
            table.get_by_role("link", name=lot_isolate_.identifier).click()
            expect(page.get_by_text("2 other isolates in the last 12 months")).to_be_visible()
            expect(page.get_by_text("2 of monitoring samples")).to_be_visible()
            page.get_by_role("link", name="2 other isolates in the last 12 months").click()
            expect(page.get_by_role("heading", level=1)).to_have_text("Staphylococcus epidermidis")
            expect(table.locator("tbody tr")).to_have_count(3)
        finally:
            browser.close()

    assert errors == []
