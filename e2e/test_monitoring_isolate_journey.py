"""Isolates of a monitoring sample, in Chromium: an analyst picks an isolate from a grade B air
sample beyond its action limit, another analyst records its identification to genus, which is
replaced by the species from a contract laboratory with a reason, a reviewer who recorded none
of it signs the review, and the investigation of the excursion, which waited for that review,
is concluded with the identification frozen in it (synthetic data only)."""

import re

import pytest
from django.urls import reverse
from helpers import ACTION_TIMEOUT_MS, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from core.models import ElectronicSignature
from laboratory.models import ContractLaboratory
from monitoring import services
from monitoring.models import Identification, Investigation, Isolate, Reading
from monitoring.tests.conftest import PASSWORD, PIN, log, make_people, make_point, read, review


@pytest.mark.django_db(transaction=True)
def test_an_isolate_is_identified_reviewed_and_frozen_in_the_investigation(
    live_server, django_user_model, artifacts
):
    people = make_people(django_user_model)
    point, _ = make_point(people, code="SYN-GB-AIR-07")
    sample = log(people, point)
    read(people, sample, {"viable-air": ("", "14")})
    review(people, sample)
    reading = Reading.objects.get(sample=sample)
    investigation = services.open_investigation(
        actor=people["quality3"], readings=[reading.pk], reason="Synthetic excursion"
    )
    services.record_findings(
        actor=people["quality3"],
        investigation=investigation,
        expected_revision=investigation.revision,
        reason="Synthetic findings",
        laboratory_check="Synthetic: sampling and incubation records checked.",
        identification="Synthetic: skin flora, see the isolates.",
        cause="Synthetic: an intervention without a glove change.",
        effect="Synthetic: no lot filled during the period.",
        actions="Synthetic: operators retrained.",
        quality_reference="",
        impact_assessment=None,
    )
    laboratory = ContractLaboratory.objects.create(
        code="syn-micro-lab",
        name="Synthetic Microbiology Laboratory",
        location="Synthetic Town",
        created_by=people["author"],
    )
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

        def field(label, scope=None):
            return labelled(scope or page, label)

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            # The analyst picks a colony from the sample's plate.
            login(people["analyst"])
            goto("monitoring:sample_detail", sample.pk)
            page.get_by_role("link", name="Record isolate", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            expect(dialog.get_by_label(re.compile(r"Viable particles .*14 CFU"))).to_be_checked()
            field("Colony", dialog).fill("Synthetic: small, white, convex, entire edge")
            dialog.get_by_role("button", name="Record isolate", exact=True).click()
            expect(page.get_by_text(re.compile(r"IS-\d+ recorded from MS-\d+\."))).to_be_visible()
            isolate_url = page.url
            expect(page.get_by_text("Awaiting identification").first).to_be_visible()
            sign_out()

            # Another analyst records the genus, then the species from a contract laboratory.
            login(people["analyst2"])
            page.goto(isolate_url)
            page.get_by_role("link", name="Record identification", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            dialog.get_by_label("The genus only", exact=True).check()
            field("Genus", dialog).fill("staphylococcus")
            pick(field("Gram stain", dialog), label="Gram-positive")
            pick(field("Cell form", dialog), label="Cocci")
            pick(field("Method", dialog), label="Biochemical or phenotypic panel")
            field("Score or match", dialog).fill("Synthetic: good identification")
            dialog.get_by_role("button", name="Record identification", exact=True).click()
            expect(
                page.get_by_text(re.compile(r"identified as Staphylococcus sp\."))
            ).to_be_visible()
            page.get_by_role("link", name="Replace identification", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            expect(field("Genus", dialog)).to_have_value("Staphylococcus")
            dialog.get_by_label("The species", exact=True).check()
            field("Species", dialog).fill("epidermidis")
            pick(field("Method", dialog), label="Gene sequencing (such as 16S rRNA or ITS)")
            pick(
                field("Contract laboratory", dialog),
                label="syn-micro-lab · Synthetic Microbiology Laboratory",
            )
            field("Report reference", dialog).fill("SYN-REP-0042")
            field("Why it replaces the earlier identification", dialog).fill(
                "Synthetic: sent for sequencing, species named"
            )
            dialog.get_by_role("button", name="Replace identification", exact=True).click()
            expect(
                page.get_by_text(re.compile(r"identified as Staphylococcus epidermidis"))
            ).to_be_visible()
            expect(page.get_by_text("Replaced before review")).to_be_visible()
            # Nobody reviews an identification they recorded.
            expect(page.get_by_role("link", name="Review identification")).to_have_count(0)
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
            table = page.locator("table").filter(has_text="Replaced before review")
            expect(
                table.get_by_role("rowheader", name=re.compile(r"^Staphylococcus epidermidis"))
            ).to_be_visible()
            expect(table.get_by_role("cell", name=re.compile(r"^Species"))).to_be_visible()
            expect(table.get_by_text("Awaiting review", exact=True)).to_be_visible()
            shots("isolate-awaiting-review-with-help")
            page.get_by_role("button", name="Page documentation", exact=True).click()
            page.get_by_role("link", name="Review identification", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            expect(dialog.get_by_text("SYN-REP-0042")).to_be_visible()
            field("Signing username").fill(people["reviewer"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Synthetic: checked against the laboratory's report")
            page.get_by_role("button", name="Sign and review", exact=True).click()
            expect(
                page.get_by_text(re.compile(r"The identification of IS-\d+ is reviewed\."))
            ).to_be_visible()
            expect(page.get_by_text("Identified", exact=True).first).to_be_visible()
            shots("isolate-identified")
            # The list finds it by organism among the isolates of the area.
            goto("monitoring:isolate_list")
            page.get_by_role("searchbox").first.fill("Staphylococcus epidermidis")
            page.keyboard.press("Enter")
            expect(page.locator("table").get_by_text("Staphylococcus epidermidis")).to_be_visible()
            shots("isolate-list")
            sign_out()

            # Quality concludes the investigation, which lists the isolate.
            login(people["author"])
            goto("monitoring:investigation_detail", investigation.pk)
            expect(page.locator("table").get_by_text("Staphylococcus epidermidis")).to_be_visible()
            page.get_by_role("link", name="Conclude investigation", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            expect(
                dialog.get_by_text(re.compile(r"IS-\d+ Staphylococcus epidermidis"))
            ).to_be_visible()
            page.get_by_label("Confirmed", exact=True).check()
            field("Conclusion").fill("Synthetic: confirmed; skin flora from an intervention.")
            field("Signing username").fill(people["author"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Synthetic conclusion")
            page.get_by_role("button", name="Sign and conclude", exact=True).click()
            expect(page.get_by_text(re.compile(r"EI-\d+ concluded\."))).to_be_visible()
            shots("investigation-with-isolates")
        finally:
            browser.close()

    isolate = Isolate.objects.get()
    first, second = Identification.objects.filter(isolate=isolate).order_by("pk")
    assert (first.organism, first.state) == ("Staphylococcus sp.", "awaiting_review")
    assert second.replaces == first and second.contract_laboratory == laboratory
    assert second.state == Identification.State.REVIEWED
    assert ElectronicSignature.objects.filter(
        object_type="monitoring.identification", object_id=str(second.pk), meaning="reviewed"
    ).exists()
    investigation = Investigation.objects.get()
    assert investigation.state == Investigation.State.CONCLUDED
    assert investigation.content["isolates"][0]["identification"]["organism"] == (
        "Staphylococcus epidermidis"
    )
    assert errors == []
