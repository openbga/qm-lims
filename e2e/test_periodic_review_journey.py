"""Periodic reviews, in Chromium: an auditor opens an audit trail review of a period that has
ended, looks at the corrections it lists and the events drawn at random, records a finding and
concludes the review with a signature that freezes the evidence; the reminders show the finding
falling due, and a quality person closes it with a signature."""

import re
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, db_call, fill_signature, home_url, pick, submit_signed
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from catalog.tests.factories import PASSWORD, PIN
from core.models import AuditEvent
from core.services import set_pin
from validation import services
from validation.models import PeriodicReview, ReviewFinding


class Tomorrow:
    """The review services' clock a day on, so that a period ending today has ended and the events
    recorded here fall in it."""

    now = staticmethod(timezone.now)
    localtime = staticmethod(timezone.localtime)

    @staticmethod
    def localdate(value=None):
        return timezone.localdate(value) + timedelta(days=1)


def make_people(django_user_model):
    people = {}
    for name, role in {"auditor": "auditor", "quality": "quality", "analyst": "analyst"}.items():
        person = django_user_model.objects.create_user(
            username=f"synthetic_pr_{name}",
            password=PASSWORD,
            first_name="Synthetic",
            last_name=name.title(),
        )
        person.groups.add(Group.objects.get_or_create(name=role)[0])
        set_pin(actor=person, pin=PIN, password=PASSWORD)
        people[name] = person
    return people


@pytest.mark.django_db(transaction=True)
def test_an_auditor_reviews_the_audit_trail_and_quality_closes_the_finding(
    live_server, django_user_model, artifacts, monkeypatch
):
    monkeypatch.setattr(services, "timezone", Tomorrow)
    people = make_people(django_user_model)
    today = timezone.localdate()

    def corrections():
        AuditEvent.objects.create(
            actor=people["analyst"],
            action="observation.corrected",
            object_type="analytical.observation",
            object_id="701",
            reason="Synthetic: 98.2 typed as 92.8",
        )

    db_call(corrections)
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
            # The auditor opens an audit trail review from the Validation section's tab.
            login(people["auditor"])
            goto("validation:use_list")
            page.get_by_role("link", name="Periodic reviews", exact=True).click()
            page.get_by_role("link", name="New periodic review", exact=True).first.click()
            page.get_by_label("Audit trail", exact=True).check()
            field("Procedure").fill("SOP-SYN-QA-021 rev 3")
            field("First day").fill((today - timedelta(days=30)).isoformat())
            field("Last day").fill(today.isoformat())
            field("Events drawn at random").fill("3")
            page.get_by_role("button", name="Open review", exact=True).click()
            expect(
                page.get_by_text(re.compile(r"PR-\d+ opened\. You are its reviewer\."))
            ).to_be_visible()
            review = db_call(lambda: PeriodicReview.objects.get())
            expect(page.get_by_text("3 of 3 events asked for")).to_be_visible()
            shots("periodic-review-open")

            # The corrections list holds the analyst's correction.
            page.get_by_role("link", name="Corrections of recorded data", exact=True).click()
            expect(page.get_by_text("Synthetic: 98.2 typed as 92.8")).to_be_visible()
            page.get_by_role("link", name=review.label, exact=True).click()

            # A finding, then the signed conclusion.
            page.get_by_role("link", name="Record finding", exact=True).click()
            field("What was found").fill("A correction of a result one day after it was recorded.")
            field("Action").fill("QC supervisor checks the corrected result against the raw data.")
            field("Quality system reference").fill("DEV-SYN-0042")
            field("Due").fill((today + timedelta(days=10)).isoformat())
            page.get_by_role("button", name="Record finding", exact=True).click()
            expect(page.get_by_text(f"Finding {review.label}/1 recorded.")).to_be_visible()

            page.get_by_role("link", name="Conclude", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog.get_by_text("Changes or re-validation needed")).to_have_count(0)
            dialog.get_by_label("Findings, with the actions recorded", exact=True).check()
            field("Summary").fill("Every exception list looked at; one correction followed up.")
            field("Next review due").fill((today + timedelta(days=90)).isoformat())
            fill_signature(dialog, people["auditor"].username, PIN, reason="Synthetic review")
            assert submit_signed(page, "Sign and conclude") == 302
            expect(page.get_by_text(f"{review.label} concluded.")).to_be_visible()
            expect(page.get_by_text("Concluded: 1 action open").first).to_be_visible()
            expect(page.get_by_text("Evidence SHA-256", exact=True)).to_be_visible()
            shots("periodic-review-concluded")
            sign_out()

            # Quality sees the finding falling due in the reminders, and closes it.
            login(people["quality"])
            goto("planning:reminders")
            pick(field("Kind"), label="Periodic reviews")
            expect(page.get_by_text(f"Finding {review.label}/1")).to_be_visible()
            goto("validation:review_detail", review.pk)
            page.get_by_role("link", name="Close", exact=True).click()
            dialog = page.get_by_role("dialog")
            field("What was done").fill("Raw data checked; the corrected value stands.")
            fill_signature(dialog, people["quality"].username, PIN, reason="Action done")
            assert submit_signed(page, "Sign and close") == 302
            expect(page.get_by_text(f"Finding {review.label}/1 closed.")).to_be_visible()
            expect(page.get_by_text("Concluded", exact=True).first).to_be_visible()
            shots("periodic-review-closed")
        finally:
            browser.close()

    finding = db_call(lambda: ReviewFinding.objects.get())
    review = db_call(lambda: PeriodicReview.objects.get())
    assert finding.state == "closed" and review.state == "concluded"
    assert review.evidence["audit_trail"]["categories"][2]["count"] == 1
    assert errors == []
