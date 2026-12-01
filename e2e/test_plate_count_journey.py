"""A test counted on plates through the pages, in Chromium: the analyst puts the plates of a
replicate into the incubator, another analyst reads them inside the incubation window, and the
count calculated from the colonies is shown with how it was calculated; on a phone too."""

import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from helpers import db_call, expect_form, field, pick
from playwright.sync_api import expect, sync_playwright

from analytical import plates
from analytical.models import Observation, PlateSet
from tests.test_integrated_journey import PASSWORD
from tests.test_plate_count_journey import world as world  # noqa: F401  (shared fixture)


class Later:
    """django.utils.timezone for analytical.plates, 80 hours from now: inside the window."""

    localtime = staticmethod(timezone.localtime)

    @staticmethod
    def now():
        return timezone.now() + timedelta(hours=80)


@pytest.mark.django_db(transaction=True)
def test_plates_go_in_are_read_and_give_the_count(live_server, world, artifacts, monkeypatch):
    people, test = world["people"], world["test"]
    base = live_server.url
    test_url = base + reverse("analytical:test_detail", args=[test.pk])
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)

        def session(person, width=1440, height=1000):
            page = browser.new_context(viewport={"width": width, "height": height}).new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(base + reverse("login"))
            page.get_by_label(re.compile(r"^Username\b")).fill(person.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(base + "/")
            return page

        try:
            page = session(people["analyst"])
            page.goto(test_url)
            expect(page.get_by_text("No plates yet")).to_be_visible()
            page.get_by_role("link", name="Plates into the incubator", exact=True).click()
            expect_form(page, reverse("analytical:plates_new", args=[test.pk]))
            pick(field(page, "Incubator"), str(world["incubator"].pk))
            field(page, "Incubator temperature").fill("32.0")
            page.get_by_label(re.compile(r"SYN-TSA-0042")).check()
            # The dilutions open filled in: 1 in 10 and 1 in 100, 1 mL, two plates each.
            first = page.get_by_role("group", name="Dilution 1 (least diluted)")
            expect(first.get_by_label(re.compile(r"^Dilution factor"))).to_have_value("10")
            page.screenshot(path=str(artifacts / "plate-counts-into-incubator.png"), full_page=True)
            page.get_by_role("button", name="Record plates in the incubator", exact=True).click()
            expect(page).to_have_url(test_url)
            plates_panel = page.get_by_role("region", name=re.compile("^Plates"))
            expect(plates_panel.get_by_text("Incubating")).to_be_visible()
            expect(plates_panel.get_by_text("SYN-INC-30-01")).to_be_visible()
            plate_set = db_call(lambda: PlateSet.objects.get(test=test))
            assert plate_set.dilutions[1] == {"factor": "100", "volume": "1", "plates": 2}

            # 80 hours later the plates are ready; another analyst reads them.
            monkeypatch.setattr(plates, "timezone", Later)
            reader = session(people["reader"])
            reader.goto(test_url)
            expect(reader.get_by_text("Ready to read")).to_be_visible()
            reader.get_by_role("link", name="Read the plates of replicate 1", exact=True).click()
            expect_form(reader, reverse("analytical:plates_read", args=[plate_set.pk]))
            tens = reader.get_by_role("group", name="Dilution 1 in 10 · 1 mL on each plate")
            hundreds = reader.get_by_role("group", name="Dilution 1 in 100 · 1 mL on each plate")
            tens.get_by_label(re.compile(r"^Plate 1")).fill("12")
            tens.get_by_label(re.compile(r"^Plate 2")).fill("9")
            hundreds.get_by_label(re.compile(r"^Plate 1")).fill("1")
            hundreds.get_by_label(re.compile(r"^Plate 2")).fill("0")
            field(reader, "Incubator temperature").fill("31.5")
            field(reader, "Original record").fill("SYN-MB-WS-001 with plate photographs")
            reader.screenshot(path=str(artifacts / "plate-counts-read.png"), full_page=True)
            reader.get_by_role("button", name="Record the reading", exact=True).click()
            expect(reader).to_have_url(test_url)
            expect(
                reader.get_by_text(
                    "Dilution 1 in 10 used: mean of 2 plates 10.5 × 10 ÷ 1 mL = 105 CFU/g"
                )
            ).to_be_visible()
            expect(
                reader.get_by_role("link", name="Correct colonies of replicate 1")
            ).to_be_visible()
            reader.screenshot(path=str(artifacts / "plate-counts-test.png"), full_page=True)
            counted = db_call(lambda: Observation.objects.get(plate_set=plate_set))
            assert counted.value_text == "105"

            # On a phone the page fits its width; the tables scroll in their own frame.
            phone = session(people["reader"], width=390, height=844)
            phone.goto(test_url)
            expect(phone.get_by_role("region", name=re.compile("^Plates"))).to_be_visible()
            assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
            phone.screenshot(path=str(artifacts / "plate-counts-phone.png"), full_page=True)
        finally:
            browser.close()
    assert errors == []
