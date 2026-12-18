"""Opt in, review the steps, then record and correct a manual observation in Testing."""

import pytest
from django.urls import reverse
from helpers import (
    browser_page,
    expect_form,
    field,
    fill_signature,
    login,
    no_violations,
    pick,
    submit_for_review,
    watch,
)
from playwright.sync_api import expect
from test_worksheets_journey import link, save, sign

from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from worksheets.models import ReadingOrigin, Worksheet
from worksheets.tests.test_links import assign

pytestmark = pytest.mark.django_db(transaction=True)


def test_direct_reading_keeps_original_after_correction_and_separate_review(
    live_server, integrated, artifacts
):
    data = integrated
    test = assign(data)
    base = live_server.url
    test_url = base + reverse("analytical:test_detail", args=[test.pk])
    analyst, quality, reviewer = (data["people"][n] for n in ("analyst", "approver", "reviewer"))
    errors = []
    action = "Record reading in Testing"
    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, analyst)
        page.goto(base + reverse("worksheets:checklists"))
        link(page, "New checklist").click()
        form = page.locator("#vr-form-dialog.show")
        pick(field(form, "Method version"), label=str(data["method"]))
        field(form, "Steps in order").fill("Confirm drawing reference")
        option = form.get_by_role("checkbox", name="Allow one manual reading")
        expect(option).not_to_be_checked()
        option.check()
        field(form, "Reason for this version").fill("Synthetic manufacturing check")
        save(page, "Record checklist")
        expect(link(page, "Approve checklist")).to_have_count(0)
        expect(page.locator(".vr-main")).to_contain_text("One manual number")
        checklist_url = page.url
        no_violations(page, errors)

    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, quality)
        page.goto(checklist_url)
        link(page, "Approve checklist").click()
        form = page.locator("#vr-form-dialog.show")
        expect(form).to_contain_text("One manual number")
        expect(form).to_contain_text("You approve the ordered steps and the manual reading option.")
        fill_signature(form, quality.username, reason="Checked the steps and manual reading option")
        save(page, "Sign and approve")
        expect(page.locator("[data-signature-meaning=checklist_approved]")).to_have_count(1)
        no_violations(page, errors)

    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, analyst)
        page.goto(test_url)
        link(page, "Open guided worksheet").click()
        form = page.locator("#vr-form-dialog.show")
        expect(form).to_contain_text("One manual number")
        field(form, "Title").fill("Synthetic drawing check")
        field(form, "Reason for opening").fill("Check the reference")
        save(page, "Open worksheet")
        expect(page.get_by_role("heading", level=1, name="Synthetic drawing check")).to_be_visible()
        ws_url = page.url
        link(page, "Record next step").click()
        field(form, "Note").fill("Drawing reference SYN-100.40")
        save(page, "Record next step")
        sign(page, analyst, "Submit", "Drawing checked")
        expect(link(page, action)).to_have_count(0)
        no_violations(page, errors)

    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, reviewer)
        page.goto(ws_url)
        sign(page, reviewer, "Review", "Checked the worksheet entries")
        expect(page.locator("[data-signature-meaning=worksheet_reviewed]")).to_have_count(1)
        expect(link(page, action)).to_have_count(0)
        no_violations(page, errors)

    sheet = Worksheet.objects.get()
    origin_label = f"Reviewed worksheet {sheet.identifier} · revision {sheet.revision}"
    assert not test.observations.exists()
    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, analyst)
        page.goto(ws_url)
        link(page, action).click()
        expect_form(page, reverse("analytical:observation_new", args=[test.pk]))
        form = page.locator("#vr-form-dialog.show")
        expect(form).to_contain_text(f"{sheet.identifier} · revision {sheet.revision}")
        expect(field(form, "Observed value")).to_have_value("")
        expect(field(form, "Original record")).to_have_value("")
        expect(form.locator("[name=less_than], [name=reading_value]")).to_have_count(0)
        for name, width, height in (("desktop", 1280, 900), ("phone", 390, 844)):
            page.set_viewport_size({"width": width, "height": height})
            for theme in ("light", "dark"):
                page.evaluate("t=>document.documentElement.setAttribute('data-bs-theme',t)", theme)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert form.evaluate("node=>node.scrollWidth <= node.clientWidth")
                page.screenshot(path=str(artifacts / f"worksheet-reading-{name}-{theme}.png"))
        field(form, "Observed value").fill("99.020")
        field(form, "Original record").fill("SYN-RECORD")
        save(page, "Record observation")
        expect(page).to_have_url(test_url)
        expect(link(page, origin_label)).to_be_visible()
        link(page, "Correct replicate 1").click()
        field(form, "Observed value").fill("99.04")
        field(form, "Original record").fill("SYN-RECORD-2")
        field(form, "Reason for correction").fill("Transcription")
        save(page, "Correct observation")
        expect(page.locator("tr").filter(has=link(page, origin_label))).to_contain_text("99.020")
        link(page, origin_label).click()
        expect(page).to_have_url(ws_url)
        expect(link(page, action)).to_have_count(0)
        expect(page.locator(".vr-main")).to_contain_text("Original observation")
        expect(page.locator(".vr-main")).to_contain_text("Corrected in Testing")
        link(page, "Replicate 1 · 99.020 %").click()
        expect(page.locator("tr:target")).to_contain_text("SYN-RECORD")
        submit_for_review(page, "Checked the correction")
        expect(form).to_have_count(0)
        expect(link(page, "Sign review")).to_have_count(0)
        no_violations(page, errors)

    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, reviewer)
        page.goto(test_url)
        link(page, "Sign review").click()
        fill_signature(
            page.locator("#vr-form-dialog.show"), reviewer.username, reason="Reviewed result"
        )
        save(page, "Sign and review")
        expect(page.get_by_text("Reviewed · conforms", exact=True)).to_be_visible()
        expect(link(page, origin_label)).to_be_visible()
        no_violations(page, errors)

    test.refresh_from_db()
    assert test.reportable_display == "99.04"
    assert ReadingOrigin.objects.get().observation.value_text == "99.020"
