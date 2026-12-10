"""A lot found defective after use, in Chromium: a quality person rejects a titrant lot that a
submitted result was recorded with, signing the rejection, and is offered the impact assessment
from the lot's first use; the reviewer finds the result held until the assessment, once
concluded not affected, lets the review go ahead (synthetic data only)."""

import re
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.urls import reverse
from django.utils import timezone
from helpers import field as labelled
from helpers import home_url
from playwright.sync_api import expect, sync_playwright

from core.models import ElectronicSignature
from impact.models import Assessment, Item
from laboratory.models import ReagentLot
from tests.test_calculation_bench_journey import world as world  # noqa: F401
from tests.test_integrated_journey import PASSWORD, PIN
from tests.test_reagent_rejected_since import submitted


def run_in_thread(function, *args):
    """Run database work outside the sync Playwright event loop, closing its connection."""
    from django.db import connection

    try:
        return function(*args)
    finally:
        connection.close()


def conclude_not_affected(world):
    """The author decides every record not affected and the approver concludes (services)."""
    from impact import services as impact

    people = world["people"]
    assessment = Assessment.objects.get()
    for item in assessment.items.all():
        impact.decide(
            actor=people["author"],
            item=item,
            expected_revision=item.revision,
            decision=Item.Decision.NOT_AFFECTED,
            rationale="Synthetic: the control recovered within its limits that day.",
        )
    assessment.refresh_from_db()
    impact.conclude(
        actor=people["approver"],
        pin=PIN,
        assessment=assessment,
        expected_revision=assessment.revision,
        reason="Synthetic conclusion",
    )


@pytest.mark.django_db(transaction=True)
def test_a_used_lot_is_rejected_with_a_signature_and_its_result_waits(
    live_server, world, artifacts
):
    people = world["people"]
    standard = world["standard"]
    test = submitted(world)
    today = timezone.localdate().isoformat()
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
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
            # The analyst who used the lot is no longer offered its rejection.
            login(people["analyst"])
            goto("laboratory:reagent_detail", standard.pk)
            expect(page.get_by_role("link", name="Record used up")).to_be_visible()
            expect(page.get_by_role("link", name="Reject lot")).to_have_count(0)
            sign_out()

            # A quality person signs the rejection and is offered the assessment.
            login(people["author"])
            goto("laboratory:reagent_detail", standard.pk)
            # Four actions apply: the rejection is under More.
            page.locator(".vr-page-actions").get_by_role("button", name="More").click()
            page.get_by_role("link", name="Reject lot", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            expect(page.get_by_role("dialog")).to_contain_text("First used")
            field("Signing username").fill(people["author"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Titrant failed its standardization check")
            page.get_by_role("button", name="Sign and reject", exact=True).click()
            expect(page.get_by_text("Lot rejected. Start the impact assessment")).to_be_visible()
            expect(field("Problem")).to_have_value(f"Lot {standard.identifier} rejected")
            expect(field("Period of concern from")).to_have_value(today)
            expect(field("What happened")).to_contain_text("failed its standardization check")
            shots("reagent-rejected-assessment-offered")
            page.get_by_role("button", name="Start assessment", exact=True).click()
            expect(
                page.get_by_text(re.compile(r"started with \d+ record\(s\) found"))
            ).to_be_visible()
            sign_out()

            # The reviewer sees why the result waits, and no review to sign.
            login(people["reviewer"])
            goto("analytical:test_detail", test.pk)
            expect(page.get_by_text("Lots checked again")).to_be_visible()
            expect(page.locator("[data-refused='review']")).to_contain_text(
                "It is reviewed once a concluded impact assessment"
            )
            expect(page.get_by_role("link", name="Sign review")).to_have_count(0)
            shots("test-held-for-rejected-lot")

            with ThreadPoolExecutor(1) as pool:
                pool.submit(run_in_thread, conclude_not_affected, world).result()

            page.reload()
            expect(page.get_by_text("found this result not affected")).to_be_visible()
            page.get_by_role("link", name="Sign review", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            field("Signing username").fill(people["reviewer"].username)
            field("Signature PIN").fill(PIN)
            page.get_by_label(re.compile(r"^Reason\b")).fill("Independent original-data review")
            page.get_by_role("button", name="Sign and review", exact=True).click()
            expect(page.get_by_text("Reviewed · conforms", exact=True)).to_be_visible()
        finally:
            browser.close()

    assert ReagentLot.objects.get(pk=standard.pk).state == ReagentLot.State.REJECTED
    assert ElectronicSignature.objects.filter(
        object_type="laboratory.reagentlot", meaning="rejected", signer=people["author"]
    ).exists()
    assert ElectronicSignature.objects.filter(
        object_type="analytical.analyticaltest", object_id=str(test.pk), meaning="reviewed"
    ).exists()
    assert errors == []
