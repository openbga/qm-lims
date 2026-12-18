"""Trend rules of monitoring results, in Chromium: quality drafts a new version of a point's
limits with a trend rule (two samples in a row with an excursion), another quality person
approves it with a signature, two excursions in a row raise a trend alert that the Trend alerts
list and the reminders show, and quality opens an investigation that covers the alert with the
excursions."""

import re

import pytest
from django.urls import reverse
from helpers import ACTION_TIMEOUT_MS, db_call, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from monitoring.models import CoveredTrend, Investigation, Limits, Reading
from monitoring.tests.conftest import PASSWORD, PIN, log, make_people, make_point, read


@pytest.mark.django_db(transaction=True)
def test_a_trend_rule_raises_an_alert_that_quality_investigates(
    live_server, django_user_model, artifacts
):
    people = make_people(django_user_model)
    point, _ = make_point(people, code="SYN-TR-01")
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

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            # Quality drafts a new version from the point and sets its trend rules.
            login(people["author"])
            goto("monitoring:point_detail", point.pk)
            page.get_by_role("link", name="Draft limits", exact=True).click()
            expect(field("Basis of the limits")).to_have_value("Synthetic limits for tests")
            field("Reason for change").fill("Synthetic: trend rules from SOP-EM-9")
            page.get_by_role("button", name="Save draft", exact=True).click()
            expect(page.get_by_text("Limits v2 drafted.")).to_be_visible()
            limits_url = page.url
            expect(page.get_by_text("No trend rule").first).to_be_visible()
            page.get_by_role("link", name="Set trend rules", exact=True).click()
            page.get_by_label("Excursions in a row", exact=True).check()
            page.get_by_label("Results in a row each nearer the limit", exact=True).check()
            field("Samples in a row").fill("2")
            field("Reason for change").fill("Synthetic: monitoring procedure SOP-EM-9")
            page.get_by_role("button", name="Save trend rules", exact=True).click()
            # The drift rule was chosen without its number: the form says what is missing.
            expect(page.get_by_text("Needed for the rule").first).to_be_visible()
            page.get_by_label("Results in a row each nearer the limit", exact=True).uncheck()
            page.get_by_role("button", name="Save trend rules", exact=True).click()
            expect(
                page.get_by_text(re.compile(r"Trend rules of SYN-TR-01 v2 saved\."))
            ).to_be_visible()
            expect(page.get_by_text("2 samples in a row with an excursion").first).to_be_visible()
            shots("monitoring-trend-rules")
            sign_out()

            # Another quality person approves the version with its rules.
            login(people["approver"])
            page.goto(limits_url)
            page.get_by_role("link", name="Approve limits", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog.get_by_text("2 samples in a row with an excursion")).to_be_visible()
            field("Signing username").fill(people["approver"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Synthetic signature")
            page.get_by_role("button", name="Sign and approve", exact=True).click()
            expect(page.get_by_text("SYN-TR-01 v2 approved.")).to_be_visible()
            sign_out()

            # Two samples in a row beyond the alert level, recorded by the analyst.
            def two_samples():
                found = []
                for value in ("7", "8"):
                    sample = log(people, point)
                    read(people, sample, {"viable-air": ("", value)})
                    found.append(sample)
                return found

            first, second = db_call(two_samples)

            # The reminders and the Trend alerts list show the alert.
            login(people["quality3"])
            goto("planning:reminders")
            pick(field("Kind"), label="Monitoring trend alerts")
            expect(page.get_by_text("2 samples in a row with an excursion").first).to_be_visible()
            page.get_by_role("link", name="Monitoring", exact=True).click()
            page.get_by_role("link", name="Trend alerts", exact=True).click()
            table = page.locator("table")
            expect(table.get_by_text(second.identifier, exact=True)).to_be_visible()
            expect(table.get_by_text("Not investigated").first).to_be_visible()
            shots("monitoring-trend-alerts")

            # Quality investigates from the point: the excursions and the alert are ticked.
            goto("monitoring:point_detail", point.pk)
            expect(page.get_by_text("Trend alerts not investigated").first).to_be_visible()
            page.get_by_role("link", name="Investigate excursions", exact=True).first.click()
            dialog = page.get_by_role("dialog")
            boxes = dialog.get_by_role("checkbox")
            expect(boxes).to_have_count(3)  # two excursions and one trend alert
            for index in range(3):
                expect(boxes.nth(index)).to_be_checked()
            field("Reason").fill("Synthetic: repeated alert-level excursions")
            page.get_by_role("button", name="Open investigation", exact=True).click()
            expect(page.get_by_text(re.compile(r"EI-\d+ opened\."))).to_be_visible()
            expect(page.get_by_text("Trend alerts covered")).to_be_visible()
            expect(page.get_by_text("2 samples in a row with an excursion").first).to_be_visible()
            shots("monitoring-trend-investigation")
            goto("monitoring:trend_list")
            expect(
                page.locator("table").get_by_text(re.compile(r"Under investigation in EI-\d+"))
            ).to_be_visible()
            sign_out()
        finally:
            browser.close()

    assert errors == []
    limits = Limits.objects.get(point=point, version=2)
    assert limits.trend_rules == ["in_a_row"] and limits.row_count == 2
    assert limits.content["trend"]["row_count"] == 2
    covered = CoveredTrend.objects.get()
    assert covered.reading == Reading.objects.get(sample=second)
    assert covered.investigation == Investigation.objects.get()
    assert covered.findings[0]["samples"] == [first.pk, second.pk]
