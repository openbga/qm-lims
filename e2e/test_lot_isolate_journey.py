"""An isolate of a lot's test, in Chromium: an analyst picks a suspect colony from the Salmonella
test of a lot before its result is decided, another analyst records that it was identified as
another organism, the lot's testing page shows the release waiting for the review, a reviewer
who recorded none of it signs the review with the page help open, and the lot is released with
the isolate and its identification frozen in its evidence (synthetic data only)."""

import re

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from helpers import (
    ACTION_TIMEOUT_MS,
    assert_conditional_required,
    home_url,
    no_violations,
    pick,
    sign_in,
    submit_signed,
    watch,
)
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from analytical.models import Isolate, IsolateIdentification
from core.models import ElectronicSignature
from core.services import set_pin
from tests.test_integrated_journey import PASSWORD, PIN, dispose
from tests.test_result_types_journey import assign_sample_tests, record, review, submit
from tests.test_result_types_journey import world as world  # noqa: F401


@pytest.mark.django_db(transaction=True)
def test_a_suspect_colony_is_identified_reviewed_and_released_with_the_lot(
    live_server, world, django_user_model, artifacts
):
    people = world["people"]
    second = django_user_model.objects.create_user(
        username="rt_analyst2", password=PASSWORD, first_name="Synthetic", last_name="Analyst2"
    )
    second.groups.add(Group.objects.get_or_create(name="analyst")[0])
    set_pin(actor=second, pin=PIN, password=PASSWORD)
    tests = assign_sample_tests(world)
    for code, reading in (("identity", "conforms"), ("tamc", "<10"), ("impurity", "4.99")):
        record(world, tests[code], reading)
        submit(world, tests[code])
        review(world, tests[code])
    salmonella = tests["salmonella"]
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        watch(page, errors)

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

        def field(label, scope=None):
            return labelled(scope or page, label)

        def assert_identification_required(scope, *required):
            for name, slug in (
                ("Genus", "genus"),
                ("Species", "species"),
                ("Cell form", "form"),
                ("Method", "method"),
                ("Note", "note"),
            ):
                assert_conditional_required(scope, name, f"id_{slug}", name in required)

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            # The analyst picks a suspect colony from the enrichment's selective plate.
            login(people["analyst"])
            goto("analytical:test_detail", salmonella.pk)
            expect(page.get_by_text("No isolate recorded")).to_be_visible()
            page.get_by_role("link", name="Record isolate", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            field("Colony", dialog).fill("Synthetic: red colony with black centre on XLD agar")
            dialog.get_by_role("button", name="Record isolate", exact=True).click()
            expect(
                page.get_by_text(re.compile(r"LI-\d+ recorded from T-\d+ salmonella\."))
            ).to_be_visible()
            isolate_url = page.url
            expect(page.get_by_text("Awaiting identification").first).to_be_visible()
            shots("lot-isolate-recorded")
            sign_out()

            # Another analyst records the confirmation: not Salmonella.
            login(second)
            page.goto(isolate_url)
            page.get_by_role("link", name="Record identification", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            assert_identification_required(dialog)
            for choice, required in (
                ("The genus only", ("Genus", "Method")),
                ("Gram stain and cell form only", ("Cell form", "Method")),
                ("Not identified", ("Note",)),
                ("The species", ("Genus", "Species", "Method")),
            ):
                dialog.get_by_role("radio", name=choice, exact=True).check()
                assert_identification_required(dialog, *required)
            field("Genus", dialog).fill("citrobacter")
            field("Species", dialog).fill("Freundii")
            pick(field("Gram stain", dialog), label="Gram-negative")
            pick(field("Cell form", dialog), label="Rods")
            pick(field("Method", dialog), label="Biochemical or phenotypic panel")
            field("System and library", dialog).fill("Synthetic biochemical panel v2")
            dialog.get_by_role("button", name="Record identification", exact=True).click()
            expect(
                page.get_by_text(re.compile(r"identified as Citrobacter freundii"))
            ).to_be_visible()
            expect(page.get_by_role("link", name="Review identification")).to_have_count(0)
            replace = page.get_by_role("link", name="Replace identification", exact=True)
            replace_url = live_server.url + replace.get_attribute("href")
            replace.click()
            expect(dialog.get_by_role("radio", name="The species", exact=True)).to_be_checked()
            assert_identification_required(dialog, "Genus", "Species", "Method")
            page.keyboard.press("Escape")

            plain = browser.new_page(java_script_enabled=False)
            try:
                sign_in(plain, live_server.url, second.username, PASSWORD)
                plain.goto(replace_url)
                assert_identification_required(plain, "Genus", "Species", "Method")
                plain.get_by_role("radio", name="Not identified", exact=True).check()
                field("Genus", plain).clear()
                field("Species", plain).clear()
                field("Why it replaces the earlier identification", plain).fill(
                    "Synthetic: replacement reason"
                )
                assert submit_signed(plain, "Replace identification") == 422
                expect(plain.locator("#id_note_error")).to_contain_text(
                    "State why the isolate was not identified."
                )
                assert_identification_required(plain, "Note")
            finally:
                plain.close()
            # The lot's testing page shows the release waiting for the review.
            goto("analytical:lot_testing", world["lot"].pk)
            expect(
                page.get_by_text(
                    re.compile(r"The identification of LI-\d+ .* awaits independent review")
                )
            ).to_be_visible()
            expect(page.locator("table").get_by_text("Citrobacter freundii")).to_be_visible()
            shots("lot-testing-isolate-awaiting-review")
            sign_out()

            # A reviewer who recorded none of it reviews it, with the page help open.
            login(people["reviewer"])
            page.goto(isolate_url)
            help_panel = page.get_by_role("complementary", name="Page documentation", exact=True)
            if not help_panel.is_visible():
                page.get_by_role("button", name="Page documentation", exact=True).click()
            expect(help_panel).to_be_visible()
            page.reload()
            expect(help_panel).to_be_visible()
            table = page.locator("table").filter(has_text="Awaiting review")
            expect(
                table.get_by_role("rowheader", name=re.compile(r"^Citrobacter freundii"))
            ).to_be_visible()
            shots("lot-isolate-awaiting-review-with-help")
            page.get_by_role("button", name="Page documentation", exact=True).click()
            page.get_by_role("link", name="Review identification", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            expect(dialog.get_by_text("Synthetic biochemical panel v2")).to_be_visible()
            field("Signing username").fill(people["reviewer"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Synthetic: checked against the panel's printout")
            page.get_by_role("button", name="Sign and review", exact=True).click()
            expect(
                page.get_by_text(re.compile(r"The identification of LI-\d+ is reviewed\."))
            ).to_be_visible()
            expect(page.get_by_text("Identified", exact=True).first).to_be_visible()
            # The list finds it by organism.
            goto("analytical:isolate_list")
            page.get_by_role("searchbox").first.fill("Citrobacter freundii")
            page.keyboard.press("Enter")
            expect(page.locator("table").get_by_text("Citrobacter freundii")).to_be_visible()
            shots("lot-isolate-list")
            sign_out()
            no_violations(page, errors)
        finally:
            browser.close()

    record(world, salmonella, "absent")
    submit(world, salmonella)
    review(world, salmonella)
    lot = dispose(world, people["approver"])
    assert lot.state == "released"
    isolate = Isolate.objects.get()
    identification = IsolateIdentification.objects.get(isolate=isolate)
    assert identification.organism == "Citrobacter freundii"
    assert identification.recorded_by == second
    assert ElectronicSignature.objects.filter(
        object_type="analytical.isolateidentification",
        object_id=str(identification.pk),
        meaning="reviewed",
    ).exists()
    frozen = lot.disposition_evidence["analytical"]["isolates"]
    assert frozen[0]["identification"]["organism"] == "Citrobacter freundii"
    assert frozen[0]["identification_hash"] == identification.content_hash
    assert errors == []
