"""Cleaning verification, in Chromium: an analyst starts a verification from the plan of a
synthetic granulator, logs a swab sample and records the visual inspection; the results are
recorded and reviewed; a quality person who did none of the work concludes with a signature.
The pages fit a phone without scrolling sideways."""

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from cleaning.models import Verification
from cleaning.tests.conftest import (
    PASSWORD,
    PIN,
    by_key,
    log_all,
    make_method,
    make_people,
    make_plan,
    result,
    review,
)
from core.models import ElectronicSignature


def record_the_rest(people):
    """Log the other samples, then record and review every result, outside the event loop."""
    from django.db import connection

    try:
        verification = Verification.objects.get(cleaning_reference="SYN-CLEAN-0201")
        log_all(people, verification)
        for (where, _), test in by_key(verification).items():
            result(people, test, "100" if where == "rinse" else "1.5")
            review(people, test)
        return verification
    finally:
        connection.close()


@pytest.mark.django_db(transaction=True)
def test_a_cleaning_is_verified_and_concluded(live_server, django_user_model, artifacts):
    people = make_people(django_user_model)
    plan = make_plan(people, make_method(people))
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))

        def login(person):
            page.goto(live_server.url + reverse("login"))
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
            login(people["analyst"])
            page.get_by_role("link", name="Cleaning", exact=True).click()
            page.get_by_role("link", name=plan.code).first.click()
            shots("cleaning-plan")
            page.get_by_role("link", name="Start verification", exact=True).click()
            field("Cleaning record").fill("SYN-CLEAN-0201")
            field("Product removed").fill("Synthetic product C")
            field("Batch removed").fill("SYN-BATCH-0201")
            ended = timezone.localtime() - timedelta(hours=2)
            field(f"Cleaning ended ({settings.TIME_ZONE})").fill(ended.strftime("%Y-%m-%d %H:%M"))
            field("Reason").fill("Synthetic cleaning finished")
            page.get_by_role("button", name="Start verification", exact=True).click()
            expect(page.get_by_text(re.compile(r"CV-\d+ started\."))).to_be_visible()
            verification_url = page.url
            page.get_by_role("link", name="Log sample", exact=True).click()
            pick(field("Location"), label="bowl · Synthetic bowl · Swab")
            taken = timezone.localtime() - timedelta(hours=1)
            field(f"Taken ({settings.TIME_ZONE})").fill(taken.strftime("%Y-%m-%d %H:%M"))
            page.get_by_role("button", name="Log sample", exact=True).click()
            expect(page.get_by_text(re.compile(r"CV-\d+-bowl logged"))).to_be_visible()
            page.get_by_role("link", name="Record visual inspection", exact=True).click()
            page.get_by_label("Passed", exact=True).check()
            field("Reason").fill("Synthetic inspection under the lamp")
            page.get_by_role("button", name="Record visual inspection", exact=True).click()
            expect(page.get_by_text("Visual inspection recorded.")).to_be_visible()
            sign_out()

            with ThreadPoolExecutor(max_workers=1) as pool:
                verification = pool.submit(record_the_rest, people).result()

            login(people["concluder"])
            page.goto(verification_url)
            expect(page.get_by_text("CV-", exact=False).first).to_be_visible()
            shots("cleaning-verification")
            page.get_by_role("link", name="Conclude", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            page.get_by_label("Met the plan", exact=True).check()
            field("Conclusion").fill("Synthetic: every residue within its limit.")
            field("Signing username").fill(people["concluder"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Synthetic signature")
            page.get_by_role("button", name="Sign conclusion", exact=True).click()
            expect(page.get_by_text(re.compile(r"CV-\d+ concluded\."))).to_be_visible()
            shots("cleaning-verification-concluded")
        finally:
            browser.close()

    verification.refresh_from_db()
    assert verification.outcome == Verification.Outcome.MET
    assert ElectronicSignature.objects.filter(
        meaning="concluded", signer=people["concluder"], object_type="cleaning.verification"
    ).exists()
    assert errors == []
