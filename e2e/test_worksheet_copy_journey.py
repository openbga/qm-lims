"""Review the exact, site-supplied details on two cited revisions, including at phone width."""

from io import StringIO

import pytest
from django.core.management import call_command
from helpers import field, fill_signature, no_violations, sign_in, submit_signed, watch
from playwright.sync_api import expect, sync_playwright
from test_worksheets_journey import link, open_sheet, save

from tests.test_demo_laboratory import PASSWORD, PIN, demo_env  # noqa: F401
from worksheets.tests.test_cited_copies import DIGEST, TEXT


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("demo_env")
def test_keep_the_same_copy_on_a_corrected_citation(live_server, artifacts):
    call_command("reset_demo", interactive=False, stdout=StringIO(), stderr=StringIO())
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            exercise(live_server.url, browser, PASSWORD, PIN, artifacts=artifacts)
        finally:
            browser.close()


def exercise(base, browser, password, pin, *, artifacts=None):
    errors = []
    page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    watch(page, errors)
    sign_in(page, base, "demo_analyst", password)
    sheet = open_sheet(page, base, "Synthetic register copies")
    link(page, "Record entry").click()
    dialog = page.locator("#vr-form-dialog.show")
    field(dialog, "Note").fill("Compare two index entries")
    field(dialog, "Structure record ID").fill("SYN-ID-22")
    field(dialog, "Record revision").fill("A")
    field(dialog, "Source register").fill("Synthetic index")
    field(dialog, "Structure format").fill("Synthetic text")
    notation = TEXT + "X" * (2000 - len(TEXT))
    field(dialog, "Structure notation").fill(notation)
    field(dialog, "Site SHA-256").fill(DIGEST[:-1])
    no_violations(page, errors)
    assert submit_signed(page, "Record entry") == 422
    expect(dialog).to_contain_text("Enter exactly 64 hexadecimal characters.")
    # Chromium reports the deliberate HTTP rejection once on its console.
    assert len(errors) == 1 and "status of 422" in errors.pop(), errors
    no_violations(page, errors)
    expect(field(dialog, "Structure notation")).to_have_value(notation)
    field(dialog, "Site SHA-256").fill(DIGEST)
    save(page, "Record entry")
    link(page, "Correct entry 1").click()
    field(dialog, "Record revision").fill("B")
    field(dialog, "Reason for correction").fill("The index number changed")
    no_violations(page, errors)
    assert submit_signed(page, "Correct entry") == 422
    expect(dialog).to_contain_text("Update or clear the details, or choose to keep them.")
    # Chromium reports the deliberate HTTP rejection once on its console.
    assert len(errors) == 1 and "status of 422" in errors.pop(), errors
    no_violations(page, errors)
    expect(field(dialog, "Structure notation")).to_have_value(notation)
    keep = dialog.get_by_role("checkbox", name="Keep the same notation or checksum")
    keep.check()
    expect(keep).to_be_checked()
    if artifacts:
        page.screenshot(path=str(artifacts / "worksheet-copy-correction.png"))
    save(page, "Correct entry")

    def visible_copies(scope):
        rows = scope.locator("dd").filter(has_text="Token-A")
        expect(rows).to_have_count(2)
        assert rows.all_inner_texts() == [notation, notation]
        for row in rows.all():
            assert row.evaluate("el=>el.scrollWidth <= el.clientWidth")
        expect(scope.locator("dd").filter(has_text=DIGEST)).to_have_count(2)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    visible_copies(page)
    link(page, "Submit worksheet").click()
    visible_copies(dialog)
    fill_signature(dialog, "demo_analyst", pin=pin, reason="Check the cited copies")
    save(page, "Sign and submit")
    expect(page.locator("[data-signature-meaning=worksheet_submitted]")).to_have_count(1)
    no_violations(page, errors)
    page.close()

    page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    watch(page, errors)
    sign_in(page, base, "demo_reviewer", password)
    page.goto(sheet)
    link(page, "Review worksheet").click()
    dialog = page.locator("#vr-form-dialog.show")
    expect(dialog).to_contain_text("The index number changed")
    for width in (390, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        visible_copies(dialog)
        assert dialog.locator(".modal-body").evaluate("el=>el.scrollWidth <= el.clientWidth")
        for theme in ("light", "dark"):
            page.evaluate("t => document.documentElement.dataset.bsTheme = t", theme)
            dialog.locator("dd").filter(has_text="Token-A").first.evaluate(
                "el=>el.scrollIntoView({block:'start',behavior:'instant'})"
            )
            if artifacts:
                page.screenshot(path=str(artifacts / f"worksheet-copy-review-{width}-{theme}.png"))
    fill_signature(dialog, "demo_reviewer", pin=pin, reason="Checked both cited revisions")
    save(page, "Sign and review")
    expect(page.locator("[data-signature-meaning=worksheet_reviewed]")).to_have_count(1)
    no_violations(page, errors)
    page.close()
