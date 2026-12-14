"""An analyst cites one existing lot test. Native QC, results and review stay in Testing."""

import pytest
from django.urls import reverse
from helpers import (
    browser_page,
    db_call,
    expect_form,
    field,
    fill_signature,
    login,
    no_violations,
    submit_for_review,
    watch,
)
from playwright.sync_api import expect
from test_worksheets_journey import link, save, sign

from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from worksheets.models import Worksheet
from worksheets.tests.test_links import assign, batch_for, checklist, new_version, qc

pytestmark = pytest.mark.django_db(transaction=True)


def test_linked_guidance_keeps_preparation_and_native_failure_visible(
    live_server, integrated, artifacts
):
    data = integrated
    new_version(data, checks=True)
    test = assign(data)
    checklist(data)
    people = data["people"]
    analyst = people["analyst"]
    reviewer = people["reviewer"]
    base = live_server.url
    test_url = base + reverse("analytical:test_detail", args=[test.pk])
    errors = []
    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, analyst)
        page.goto(test_url)
        link(page, "Open guided worksheet").click()
        expect_form(page, reverse("worksheets:new"))
        form = page.locator("#vr-form-dialog.show")
        expect(form).to_contain_text("Preparation only")
        expect(form).to_contain_text("A QC batch is required")
        expect(form.locator("input[name=test]")).to_have_value(str(test.pk))
        field(form, "Title").fill("Synthetic source citation")
        field(form, "Reason for opening").fill("Check the assigned reference")
        save(page, "Open worksheet")
        expect(
            page.get_by_role("heading", level=1, name="Synthetic source citation")
        ).to_be_visible()
        worksheet_url = page.url
        link(page, "Record next step").click()
        expect(form).to_contain_text("Preparation only")
        field(form, "Note").fill("Reference found")
        field(form, "Deviation").fill("Earlier filing label")
        field(form, "Reason for deviation").fill("New document number")
        save(page, "Record next step")
        expect(link(page, "Submit worksheet")).to_have_count(0)
        expect(page.get_by_text("Preparation at entry", exact=True)).to_be_visible()
        batch = db_call(lambda: batch_for(data, test))
        page.reload()
        expect(page.get_by_text("Missing", exact=True)).to_be_visible()
        failed = db_call(lambda: qc(data, batch, "75.20"))
        page.reload()
        expect(page.get_by_text("75.20 %", exact=True)).to_be_visible()
        expect(link(page, "Submit worksheet")).to_have_count(0)
        db_call(lambda: qc(data, batch, "101.40", failed))
        page.reload()
        expect(page.get_by_text("101.40 %", exact=True)).to_be_visible()
        expect(page.get_by_text("Earlier QC check failed · 75.20 % → 101.40 %")).to_be_visible()
        expect(page.get_by_text("Synthetic check", exact=True).first).to_be_visible()
        sign(page, analyst, "Submit", "QC and supporting documents checked")
        expect(page.get_by_text("Not evaluated", exact=True)).to_be_visible()

        # The worksheet link leads back to the ordinary test. Both input fields
        # are still empty, and the only observation is the one recorded here.
        link(page, test.label).click()
        expect(page).to_have_url(test_url)
        expect(page.locator("#worksheets-heading")).to_be_visible()
        link(page, "Record observation").click()
        expect_form(page, reverse("analytical:observation_new", args=[test.pk]))
        expect(field(form, "Observed value")).to_have_value("")
        expect(field(form, "Original record")).to_have_value("")
        field(form, "Observed value").fill("93.60")
        field(form, "Original record").fill("SYN-SOURCE-FILE")
        save(page, "Record observation")
        page.goto(worksheet_url)
        expect(page.get_by_text("Not evaluated", exact=True)).to_have_count(2)
        for name in ("Current result", "Result at submission"):
            result = page.get_by_text(name, exact=True).locator("..")
            expect(result.get_by_text("Not evaluated", exact=True)).to_be_visible()
        expect(page.get_by_text("Outside limits", exact=True)).to_be_visible()
        expect(page.get_by_text("Replicate 1 · 93.60 %", exact=True)).to_be_visible()
        expect(page.get_by_text("Out of specification", exact=True)).to_have_count(0)
        link(page, test.label).click()
        expect(page).to_have_url(test_url)
        submit_for_review(page, "Independent review requested")
        expect(form).to_have_count(0)
        expect(link(page, "Open guided worksheet")).to_have_count(0)
        no_violations(page, errors)

    sheet = Worksheet.objects.get()
    assert sheet.test_id == test.pk and sheet.submission["linked_test"]["conforms"] is None
    assert test.observations.count() == 1
    test.refresh_from_db()
    assert test.state == "submitted" and test.conforms is False
    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, reviewer)
        page.goto(test_url)
        link(page, sheet.identifier).click()
        expect(page).to_have_url(worksheet_url)
        main = page.locator(".vr-main")
        expect(main).to_contain_text("Changed evidence")
        expect(main).to_contain_text("Unresolved")
        body = main.inner_text()
        assert body.index("93.60 %") < body.index("Earlier filing label")
        expect(main.get_by_text("Not evaluated", exact=True)).to_be_visible()
        expect(main.get_by_text("Preparation at entry", exact=True)).to_be_visible()
        for device, width, height in (("desktop", 1280, 900), ("phone", 390, 844)):
            page.set_viewport_size({"width": width, "height": height})
            for theme in ("light", "dark"):
                page.evaluate("t=>document.documentElement.setAttribute('data-bs-theme',t)", theme)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(
                    path=str(artifacts / f"linked-worksheet-{device}-{theme}.png"),
                    animations="disabled",
                    full_page=True,
                )
        link(page, "Review worksheet").click()
        form = page.locator("#vr-form-dialog.show")
        expect(form).to_contain_text("Out of specification")
        expect(form).to_contain_text("Earlier QC check failed · 75.20 % → 101.40 %")
        expect(form).to_contain_text("Replicate 1 · 93.60 %")
        expect(form).to_contain_text("Unresolved")
        expect(form).to_contain_text("Not evaluated")
        assert form.inner_text().index("93.60 %") < form.inner_text().index("Earlier filing label")
        fill_signature(form, reviewer.username, reason="Checked the source references")
        save(page, "Sign and review")
        expect(page.locator("[data-signature-meaning=worksheet_reviewed]")).to_have_count(1)
        link(page, test.label).click()
        expect(page).to_have_url(test_url)
        expect(link(page, "Sign review")).to_be_visible()
        no_violations(page, errors)
    test.refresh_from_db()
    assert test.state == "submitted" and not test.triggered_investigation.outcome
