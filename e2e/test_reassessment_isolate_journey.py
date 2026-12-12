"""An isolate of a reassessment's test, in Chromium: an analyst picks a colony from the total
aerobic count of a released lot's reassessment and records what it was identified as, the
reassessment's page shows its conclusion waiting for the review, a reviewer who recorded none of
it signs the review with the page help open, and an independent quality person concludes the
reassessment, which freezes the isolate with its identification (synthetic data only)."""

import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, fill_signature, home_url, pick, submit_signed
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from analytical.models import Isolate, IsolateIdentification
from quality.models import Reassessment
from tests.test_integrated_journey import PASSWORD, PIN
from tests.test_reassessment import begin, released_world, submit_all
from tests.test_result_types_journey import review


@pytest.mark.django_db(transaction=True)
def test_an_isolate_of_a_reassessment_is_identified_before_its_conclusion(
    live_server, django_user_model, artifacts
):
    world = released_world(django_user_model)
    people = world["people"]
    item = begin(world)
    submitted = submit_all(world, item, tamc="40")
    for test, investigation in submitted.values():
        assert investigation is None
        review(world, test)
    tamc = submitted["tamc"][0]
    detail = reverse("quality:reassessment_detail", args=[item.pk])
    new_retest = timezone.localdate() + timedelta(days=180)
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))

        def goto(path):
            page.goto(live_server.url + path)

        def login(person):
            goto(reverse("login"))
            page.get_by_label(re.compile(r"^Username\b")).fill(person.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))

        def sign_out():
            page.get_by_role("button", name="Sign out", exact=True).click()

        def field(label, scope=None):
            return labelled(scope or page, label)

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            # The analyst picks a colony from the reassessment's count and identifies it.
            login(people["analyst"])
            goto(reverse("analytical:test_detail", args=[tamc.pk]))
            expect(
                page.get_by_text("The reassessment is not concluded until every isolate")
            ).to_be_visible()
            page.get_by_role("link", name="Record isolate", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            field("Colony", dialog).fill("Synthetic: white glossy colony on TSA, 1:10")
            dialog.get_by_role("button", name="Record isolate", exact=True).click()
            expect(
                page.get_by_text(re.compile(r"LI-\d+ recorded from T-\d+ tamc\."))
            ).to_be_visible()
            isolate_url = page.url
            expect(
                page.get_by_text("The reassessment is not concluded until then.")
            ).to_be_visible()
            page.get_by_role("link", name="Record identification", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            dialog.get_by_label("The species", exact=True).check()
            field("Genus", dialog).fill("staphylococcus")
            field("Species", dialog).fill("Epidermidis")
            pick(field("Gram stain", dialog), label="Gram-positive")
            pick(field("Cell form", dialog), label="Cocci")
            pick(field("Method", dialog), label="Biochemical or phenotypic panel")
            field("System and library", dialog).fill("Synthetic biochemical panel v2")
            dialog.get_by_role("button", name="Record identification", exact=True).click()
            expect(
                page.get_by_text(re.compile(r"identified as Staphylococcus epidermidis"))
            ).to_be_visible()
            # The reassessment's page lists it and says what its conclusion waits for.
            goto(detail)
            isolates = page.locator("section", has=page.get_by_role("heading", name="Isolates"))
            expect(isolates.get_by_text("Staphylococcus epidermidis")).to_be_visible()
            expect(page.get_by_text(re.compile(r"awaits independent review")).first).to_be_visible()
            shots("reassessment-isolate-awaiting-review")
            sign_out()

            # A reviewer who recorded none of it signs the review, with the page help open.
            login(people["reviewer"])
            page.goto(isolate_url)
            help_panel = page.get_by_role("complementary", name="Page documentation", exact=True)
            if not help_panel.is_visible():
                page.get_by_role("button", name="Page documentation", exact=True).click()
            expect(help_panel).to_be_visible()
            page.reload()
            expect(help_panel).to_be_visible()
            shots("reassessment-isolate-with-help")
            page.get_by_role("button", name="Page documentation", exact=True).click()
            page.get_by_role("link", name="Review identification", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            field("Signing username").fill(people["reviewer"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Synthetic: checked against the panel's printout")
            page.get_by_role("button", name="Sign and review", exact=True).click()
            expect(
                page.get_by_text(re.compile(r"The identification of LI-\d+ is reviewed\."))
            ).to_be_visible()
            sign_out()

            # An independent quality person concludes the reassessment.
            login(people["author"])
            goto(detail)
            page.get_by_role("link", name="Conclude", exact=True).click()
            expect(page.get_by_text("Staphylococcus epidermidis").first).to_be_visible()
            page.get_by_label("Suitable for use until a new retest date").check()
            field("New retest date").fill(new_retest.isoformat())
            fill_signature(page, people["author"].username, reason="Every result conforms")
            assert submit_signed(page, "Sign and conclude") in (200, 302)
            expect(
                page.locator(".vr-page-meta").get_by_text("Suitable", exact=True)
            ).to_be_visible()
            page.goto(isolate_url)
            expect(page.get_by_text("Reassessment concluded", exact=True)).to_be_visible()
            shots("reassessment-isolate-concluded")
        finally:
            browser.close()

    assert errors == []
    isolate = Isolate.objects.get(test=tamc)
    identification = IsolateIdentification.objects.get(isolate=isolate)
    concluded = Reassessment.objects.get(pk=item.pk)
    assert (concluded.state, concluded.outcome) == ("concluded", "suitable")
    (frozen,) = concluded.result_evidence["isolates"]
    assert frozen["identification"]["organism"] == "Staphylococcus epidermidis"
    assert frozen["identification_hash"] == identification.content_hash
