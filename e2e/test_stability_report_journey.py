"""A stability report, in Chromium: one quality person writes an interim report of a study from its
page, a second quality person signs it, a pull reviewed afterwards leaves the signed report
unchanged, and once quality sets the protocol's summary review interval, Reminders show when its
summary is due (the roadmap's acceptance journey, with synthetic accounts)."""

import re

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from helpers import ACTION_TIMEOUT_MS, home_url
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from core.models import ElectronicSignature
from core.services import set_pin
from laboratory.tests.helpers import PASSWORD, PIN, ROLES
from stability.models import StabilityReport
from stability.tests.helpers import accept, assign, pulled, reviewed, specified_study


@pytest.fixture
def people(django_user_model):
    users = {}
    for name, roles in ROLES.items():
        user = django_user_model.objects.create_user(name, password=PASSWORD)
        user.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        if name not in ("auditor", "admin"):
            set_pin(actor=user, pin=PIN, password=PASSWORD)
        users[name] = user
    return users


def pull_and_review(people, study, interval, value):
    pull = pulled(people, study, interval)
    (test,) = assign(people, pull)
    reviewed(people, test, value)
    accept(people, pull)


@pytest.mark.django_db(transaction=True)
def test_a_report_is_written_signed_and_kept_and_the_summary_falls_due(
    live_server, people, artifacts
):
    study, _ = specified_study(people)
    pull_and_review(people, study, 30, "100.4")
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

        def more(name):
            page.get_by_role("button", name="More", exact=True).click()
            page.get_by_role("link", name=name, exact=True).click()

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            # Quality writes an interim report from the study's page.
            login(people["quality"])
            goto("stability:study_detail", study.pk)
            more("Write report")
            expect(page.get_by_role("dialog")).to_be_visible()
            field("Conclusion").fill(
                "Synthetic: the assay remains within 95 to 105 % at the long-term condition."
            )
            field("Reason").fill("Interim report after the first time point")
            page.get_by_role("button", name="Write report", exact=True).click()
            expect(page.get_by_text(re.compile(r"SR-\d+ written\."))).to_be_visible()
            expect(page.get_by_text("100.4 %").first).to_be_visible()
            expect(
                page.get_by_text("You wrote this report. Another quality person signs it.")
            ).to_be_visible()
            shots("stability-report-awaiting")
            detail = page.url
            # Writing another report of the study says why it is refused before anything is typed.
            page.goto(f"{live_server.url}{reverse('stability:report_new')}?study={study.pk}")
            expect(page.get_by_text(re.compile(r"SR-\d+ awaits signature"))).to_be_visible()
            shots("stability-report-refused")
            page.goto(detail)
            sign_out()

            # A second quality person signs it.
            login(people["quality2"])
            page.goto(detail)
            page.get_by_role("link", name="Sign", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            field("Reason for signing").fill("Checked against the study record")
            field("Signing username").fill(people["quality2"].username)
            field("Signature PIN").fill(PIN)
            page.get_by_role("button", name="Sign report", exact=True).click()
            expect(page.get_by_text(re.compile(r"SR-\d+ signed\."))).to_be_visible()
            shots("stability-report-signed")
            sign_out()
        finally:
            browser.close()

    report = StabilityReport.objects.get()
    assert report.state == "signed" and report.written_by == people["quality"]
    frozen, digest = report.content, report.content_hash
    signature = ElectronicSignature.objects.get(
        object_type="stability.stabilityreport", object_id=str(report.pk)
    )
    assert signature.signer == people["quality2"]

    # A pull reviewed afterwards leaves the signed report unchanged.
    pull_and_review(people, study, 100, "99.9")
    report.refresh_from_db()
    assert report.content == frozen and report.content_hash == digest

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            page.goto(live_server.url + reverse("login"))
            page.get_by_label(re.compile(r"^Username\b")).fill(people["quality"].username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))
            page.goto(live_server.url + reverse("stability:report_detail", args=[report.pk]))
            expect(page.get_by_text("99.9 %")).to_have_count(0)

            # Quality sets the protocol's summary review; Reminders show it due.
            page.goto(
                live_server.url + reverse("stability:protocol_detail", args=[study.protocol.pk])
            )
            page.get_by_role("button", name="More", exact=True).click()
            page.get_by_role("link", name="Summary review", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            labelled(page, "Review every (months)").fill("12")
            labelled(page, "Reason").fill("Yearly review of the protocol's studies")
            page.get_by_role("button", name="Save interval", exact=True).click()
            expect(page.get_by_text("Every 12 months")).to_be_visible()
            page.goto(live_server.url + reverse("planning:reminders") + "?kind=stability_summary")
            row = page.get_by_role("row").filter(has_text=f"Summary of {study.protocol.code}")
            expect(row).to_be_visible()
            expect(row.get_by_text("Due today")).to_be_visible()
            page.screenshot(path=str(artifacts / "stability-summary-reminder.png"), full_page=True)
        finally:
            browser.close()
    assert errors == []
