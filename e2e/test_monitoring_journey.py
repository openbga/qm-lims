"""Environmental monitoring, in Chromium: quality creates a monitoring point and drafts its alert
level and action limit, another quality person approves them with a signature, an analyst logs
a sample and records a reading beyond the action limit, a reviewer who did none of it reviews
the sample, and quality investigates the excursion: one person records the findings, another
concludes the investigation with a signature."""

import re
from datetime import timedelta

import pytest
from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from core.models import ElectronicSignature
from monitoring.models import Investigation, Limits, Reading, Sample
from monitoring.tests.conftest import PASSWORD, PIN, make_people


@pytest.mark.django_db(transaction=True)
def test_a_point_is_sampled_and_its_excursion_investigated(
    live_server, django_user_model, artifacts
):
    people = make_people(django_user_model)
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

        def sign(person, button):
            expect(page.get_by_role("dialog")).to_be_visible()
            field("Signing username").fill(person.username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Synthetic signature")
            page.get_by_role("button", name=button, exact=True).click()

        try:
            # Quality creates the point from the sidebar and drafts its limits.
            login(people["author"])
            page.get_by_role("link", name="Monitoring", exact=True).click()
            page.get_by_role("link", name="New monitoring point").first.click()
            field("Code").fill("SYN-GB-AIR-01")
            field("Name").fill("Synthetic air sampler beside the filling line")
            field("Area").fill("Synthetic grade B filling room")
            pick(field("Kind"), label="Air, active sampling")
            field("Reason").fill("Synthetic monitoring plan")
            page.get_by_role("button", name="Create point", exact=True).click()
            expect(page.get_by_text("Point SYN-GB-AIR-01 created.")).to_be_visible()
            point_url = page.url
            page.get_by_role("link", name="Draft limits", exact=True).click()
            field("Classification").fill("Grade B")
            field("Basis of the limits").fill("Synthetic: grade B action limit, alert from history")
            field("Reason for change").fill("First limits of the point")
            page.get_by_role("button", name="Save draft", exact=True).click()
            expect(page.get_by_text("Limits v1 drafted.")).to_be_visible()
            limits_url = page.url
            page.get_by_role("link", name="Add parameter", exact=True).click()
            field("Parameter code").fill("viable-air")
            field("Parameter").fill("Viable particles")
            pick(field("Unit"), label="CFU/m³ (air sampled)")
            field("Alert level").fill("5")
            field("Action limit").fill("10")
            field("Reason for change").fill("Synthetic parameter")
            page.get_by_role("button", name="Add parameter", exact=True).click()
            expect(page.get_by_text("Viable particles added to")).to_be_visible()
            # The drafter is told why someone else approves.
            expect(page.get_by_text("another quality person approves it").first).to_be_visible()
            sign_out()

            # Another quality person approves them.
            login(people["approver"])
            page.goto(limits_url)
            page.get_by_role("link", name="Approve limits", exact=True).click()
            sign(people["approver"], "Sign and approve")
            expect(page.get_by_text("SYN-GB-AIR-01 v1 approved.")).to_be_visible()
            sign_out()

            # The analyst logs a sample and records a reading beyond the action limit.
            login(people["analyst"])
            page.goto(point_url)
            page.get_by_role("link", name="Log sample", exact=True).click()
            # Whole minutes: the next one, so the version just approved is in force.
            taken = timezone.localtime() + timedelta(minutes=1)
            field(f"Taken ({settings.TIME_ZONE})").fill(taken.strftime("%Y-%m-%d %H:%M"))
            page.get_by_label("In operation").check()
            field("Note").fill("Synthetic: plate lot SYN-TSA-12")
            page.get_by_role("button", name="Log sample", exact=True).click()
            expect(
                page.get_by_text(re.compile(r"MS-\d+ logged at SYN-GB-AIR-01\."))
            ).to_be_visible()
            sample_url = page.url
            page.get_by_role("link", name="Record readings", exact=True).click()
            field("Value").fill("14")
            page.get_by_role("button", name="Save readings", exact=True).click()
            expect(page.get_by_text(re.compile(r"Readings of MS-\d+ recorded\."))).to_be_visible()
            expect(page.get_by_text("Beyond the action limit").first).to_be_visible()
            # Nobody reviews a sample they recorded.
            expect(page.get_by_role("link", name="Review sample")).to_have_count(0)
            shots("monitoring-sample-excursion")
            sign_out()

            # A reviewer who did none of it reviews the sample.
            login(people["reviewer"])
            page.goto(sample_url)
            page.get_by_role("link", name="Review sample", exact=True).click()
            sign(people["reviewer"], "Sign and review")
            expect(page.get_by_text(re.compile(r"MS-\d+ reviewed\."))).to_be_visible()
            sign_out()

            # Quality opens an investigation from the point and records the findings.
            login(people["quality3"])
            goto("monitoring:excursion_list")
            expect(page.locator("table").get_by_text("Not investigated").first).to_be_visible()
            page.goto(point_url)
            page.get_by_role("link", name="Investigate excursions", exact=True).first.click()
            field("Reason").fill("Grade B action limit exceeded")
            page.get_by_role("button", name="Open investigation", exact=True).click()
            expect(page.get_by_text(re.compile(r"EI-\d+ opened\."))).to_be_visible()
            investigation_url = page.url
            page.get_by_role("link", name="Record findings", exact=True).click()
            field("Laboratory and sampling check").fill("Synthetic: no sampling error found.")
            field("Microorganisms identified").fill("Synthetic: Staphylococcus sp.")
            field("Cause").fill("Synthetic: an intervention without a glove change.")
            field("Products and lots affected").fill("Synthetic: one lot filled, held.")
            field("Actions").fill("Synthetic: operators retrained, extra sampling for a week.")
            field("Quality-system reference").fill("DEV-SYN-0042")
            field("Reason for change").fill("Investigation complete")
            page.get_by_role("button", name="Save findings", exact=True).click()
            expect(page.get_by_text(re.compile(r"Findings of EI-\d+ recorded\."))).to_be_visible()
            expect(page.get_by_role("link", name="Conclude investigation")).to_have_count(0)
            sign_out()

            # A quality person who recorded none of it concludes the investigation.
            login(people["author"])
            page.goto(investigation_url)
            page.get_by_role("link", name="Conclude investigation", exact=True).click()
            page.get_by_label("Confirmed", exact=True).check()
            field("Conclusion").fill("Synthetic: confirmed; the lot is decided in its assessment.")
            sign(people["author"], "Sign and conclude")
            expect(page.get_by_text(re.compile(r"EI-\d+ concluded\."))).to_be_visible()
            shots("monitoring-investigation-concluded")
            goto("monitoring:point_list")
            expect(page.get_by_text("SYN-GB-AIR-01").first).to_be_visible()
            shots("monitoring-points")
        finally:
            browser.close()

    assert Limits.objects.get().state == Limits.State.APPROVED
    sample = Sample.objects.get()
    assert sample.state == Sample.State.REVIEWED
    assert Reading.objects.get().level == "action"
    investigation = Investigation.objects.get()
    assert investigation.state == Investigation.State.CONCLUDED
    assert investigation.content["excursions"][0]["value"] == "14"
    for meaning, who in (
        ("approved", "approver"),
        ("reviewed", "reviewer"),
        ("concluded", "author"),
    ):
        assert ElectronicSignature.objects.filter(meaning=meaning, signer=people[who]).exists()
    assert errors == []
