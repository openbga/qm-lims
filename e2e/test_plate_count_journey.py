"""A test counted on plates through the pages, in Chromium: the analyst puts the plates of a
replicate into the incubator, another analyst reads them inside the incubation window, and the
count calculated from the colonies is shown with how it was calculated; on a phone too. A food
method counts by the weighted mean, set on the method's page, and marks an estimated count. A most
probable number is counted in tubes: they go in, their positive tubes are read and the MPN is
shown with its limits and rarity."""

import re
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from helpers import db_call, expect_form, field, home_url, pick
from playwright.sync_api import expect, sync_playwright

from analytical import plates
from analytical.models import Observation, PlateSet
from catalog import services as catalog
from tests.test_integrated_journey import PASSWORD
from tests.test_plate_count_journey import food_world as food_world  # noqa: F401  (shared)
from tests.test_plate_count_journey import mpn_world as mpn_world  # noqa: F401  (shared)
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
            expect(page).to_have_url(home_url(base))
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


class FoodLater:
    """django.utils.timezone for analytical.plates, 48 hours from now: inside a food method's
    window of 46 to 50 hours."""

    localtime = staticmethod(timezone.localtime)

    @staticmethod
    def now():
        return timezone.now() + timedelta(hours=48)


@pytest.mark.django_db(transaction=True)
def test_a_food_method_counts_by_the_weighted_mean(live_server, food_world, artifacts, monkeypatch):
    """Quality sets the weighted mean of food methods on a new draft version of the method; an
    analyst reads plates of a test frozen with it and sees the estimated count explained."""
    people, test = food_world["people"], food_world["test"]
    base = live_server.url
    test_url = base + reverse("analytical:test_detail", args=[test.pk])
    draft = db_call(
        lambda: catalog.new_method_revision(
            actor=people["author"],
            method=food_world["method"],
            technique="Pour plate",
            document_ref="SOP-SYN-MB-002 rev 2",
            suitability_kind="compendial_verification",
            suitability_ref="VER-SYN-MB-002 rev 2",
            effective_from=timezone.now() + timedelta(days=30),
            effective_until=timezone.now() + timedelta(days=400),
            reason="Synthetic revision",
        )
    )
    plate_set = db_call(
        lambda: plates.start_plates(
            actor=people["analyst"],
            test=test,
            incubator_id=food_world["incubator"].pk,
            dilutions=[
                {"factor": "10", "volume": "1", "plates": 2},
                {"factor": "100", "volume": "1", "plates": 2},
            ],
            temperature=Decimal("32.0"),
            reagent_ids=[food_world["medium"].pk],
        )
    )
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
            expect(page).to_have_url(home_url(base))
            return page

        try:
            # The draft copies the weighted mean; quality changes its counting range.
            author = session(people["author"])
            setter = reverse("catalog:plate_count_set", args=[draft.pk])
            author.goto(base + setter)
            weighted = author.get_by_label(re.compile(r"^Weighted mean of food methods"))
            expect(weighted).to_be_checked()
            field(author, "Fewest colonies counted").fill("25")
            field(author, "Most colonies counted").fill("250")
            field(author, "Reason for change").fill("Counting range of the dairy method")
            author.screenshot(path=str(artifacts / "food-plate-count-set.png"), full_page=True)
            author.get_by_role("button", name="Save plate count", exact=True).click()
            facts = author.get_by_text("plates with 25 to 250 colonies are counted")
            expect(facts.first).to_be_visible()
            author.screenshot(path=str(artifacts / "food-plate-count-method.png"), full_page=True)
            stored = db_call(lambda: type(draft).objects.get(pk=draft.pk).plate_count)
            assert (stored["count_low"], stored["count_high"]) == (25, 250)

            # 48 hours later another analyst reads the plates of the test frozen with 15 to 300.
            monkeypatch.setattr(plates, "timezone", FoodLater)
            reader = session(people["reader"])
            reader.goto(test_url)
            expect(reader.get_by_text("plates with 15 to 300 colonies are counted")).to_be_visible()
            reader.get_by_role("link", name="Read the plates of replicate 1", exact=True).click()
            expect_form(reader, reverse("analytical:plates_read", args=[plate_set.pk]))
            expect(reader.get_by_text(re.compile(r"Without a plate in that range"))).to_be_visible()
            tens = reader.get_by_role("group", name="Dilution 1 in 10 · 1 mL on each plate")
            hundreds = reader.get_by_role("group", name="Dilution 1 in 100 · 1 mL on each plate")
            tens.get_by_label(re.compile(r"^Plate 1")).fill("12")
            tens.get_by_label(re.compile(r"^Plate 2")).fill("9")
            hundreds.get_by_label(re.compile(r"^Plate 1")).fill("1")
            hundreds.get_by_label(re.compile(r"^Plate 2")).fill("0")
            field(reader, "Incubator temperature").fill("31.5")
            field(reader, "Original record").fill("SYN-MB-WS-101 with plate photographs")
            reader.get_by_role("button", name="Record the reading", exact=True).click()
            expect(reader).to_have_url(test_url)
            expect(reader.get_by_text("est. 100").first).to_be_visible()
            expect(
                reader.get_by_text(re.compile(r"so the count is estimated from the plates below"))
            ).to_be_visible()
            reader.screenshot(path=str(artifacts / "food-plate-count-test.png"), full_page=True)
            counted = db_call(lambda: Observation.objects.get(plate_set=plate_set))
            assert counted.value_text == "est. 100"
        finally:
            browser.close()
    assert errors == []


@pytest.mark.django_db(transaction=True)
def test_tubes_go_in_and_give_the_most_probable_number(
    live_server, mpn_world, artifacts, monkeypatch
):
    people, test = mpn_world["people"], mpn_world["test"]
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
            expect(page).to_have_url(home_url(base))
            return page

        try:
            page = session(people["analyst"])
            page.goto(test_url)
            expect(page.get_by_text("No tubes yet")).to_be_visible()
            page.get_by_role("link", name="Tubes into the incubator", exact=True).click()
            expect_form(page, reverse("analytical:plates_new", args=[test.pk]))
            pick(field(page, "Incubator"), str(mpn_world["incubator"].pk))
            field(page, "Incubator temperature").fill("32.0")
            page.get_by_label(re.compile(r"SYN-TSA-0042")).check()
            # Three dilutions open filled in: 1 in 10, 100 and 1000, 1 mL in each of 3 tubes.
            third = page.get_by_role("group", name="Dilution 3 (optional)")
            expect(third.get_by_label(re.compile(r"^Dilution factor"))).to_have_value("1000")
            expect(third.get_by_label(re.compile(r"^Volume in each tube"))).to_have_value("1")
            page.screenshot(path=str(artifacts / "mpn-into-incubator.png"), full_page=True)
            page.get_by_role("button", name="Record tubes in the incubator", exact=True).click()
            expect(page).to_have_url(test_url)
            tubes_panel = page.get_by_role("region", name=re.compile("^Tubes"))
            expect(tubes_panel.get_by_text("Incubating")).to_be_visible()
            tube_set = db_call(lambda: PlateSet.objects.get(test=test))
            assert tube_set.dilutions[2] == {"factor": "1000", "volume": "1", "tubes": 3}

            monkeypatch.setattr(plates, "timezone", FoodLater)
            reader = session(people["reader"])
            reader.goto(test_url)
            expect(reader.get_by_text("Ready to read")).to_be_visible()
            reader.get_by_role("link", name="Read the tubes of replicate 1", exact=True).click()
            expect_form(reader, reverse("analytical:plates_read", args=[tube_set.pk]))
            for factor, positive in (("10", "3"), ("100", "1"), ("1000", "0")):
                group = reader.get_by_role(
                    "group", name=f"Dilution 1 in {factor} · 1 mL in each of 3 tubes"
                )
                group.get_by_label(re.compile(r"^Positive tubes")).fill(positive)
            field(reader, "Incubator temperature").fill("31.5")
            field(reader, "Original record").fill("SYN-MB-WS-201 tube reading sheet")
            reader.screenshot(path=str(artifacts / "mpn-read.png"), full_page=True)
            reader.get_by_role("button", name="Record the reading", exact=True).click()
            expect(reader).to_have_url(test_url)
            expect(
                reader.get_by_text(re.compile(r"rounded to two significant figures: 43 MPN/g"))
            ).to_be_visible()
            expect(
                reader.get_by_role("link", name="Correct positive tubes of replicate 1")
            ).to_be_visible()
            reader.screenshot(path=str(artifacts / "mpn-test.png"), full_page=True)
            counted = db_call(lambda: Observation.objects.get(plate_set=tube_set))
            assert (counted.value_text, counted.calculation["limits"]) == ("43", ["9.8", "190"])

            phone = session(people["reader"], width=390, height=844)
            phone.goto(test_url)
            expect(phone.get_by_role("region", name=re.compile("^Tubes"))).to_be_visible()
            assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
            phone.screenshot(path=str(artifacts / "mpn-phone.png"), full_page=True)
        finally:
            browser.close()
    assert errors == []
