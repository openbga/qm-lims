"""Find the individual dated entries of a free-form worksheet after a correction."""

from io import StringIO

import pytest
from django.conf import settings
from django.core.management import call_command
from django.urls import reverse
from helpers import field, no_violations, pick, sign_in, watch
from playwright.sync_api import expect, sync_playwright
from test_worksheets_journey import link, open_sheet, save

from tests.test_demo_laboratory import PASSWORD, demo_env  # noqa: F401


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("demo_env")
@pytest.mark.parametrize("date_format", ["iso", "day-month-year"])
def test_follow_a_dated_plan_to_its_corrected_entry(live_server, artifacts, settings, date_format):
    settings.DISPLAY_DATE_FORMAT = date_format
    call_command("reset_demo", interactive=False, stdout=StringIO(), stderr=StringIO())
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            exercise(live_server.url, browser, PASSWORD, artifacts=artifacts)
        finally:
            browser.close()


def exercise(base, browser, password, pin=None, *, artifacts=None):
    page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    errors = []
    watch(page, errors)
    sign_in(page, base, "demo_analyst", password)
    sheet = open_sheet(page, base, "Synthetic notebook calendar")
    dialog = page.locator("#vr-form-dialog.show")
    for day, plan in (("2032-02-29", "PLAN-1"), ("2032-03-01", "PLAN-2")):
        link(page, "Record entry").click()
        field(dialog, "Note").fill(f"Original entry for {plan}")
        field(dialog, "Planned date").fill(day)
        field(dialog, "Plan reference").fill(plan)
        save(page, "Record entry")
    link(page, "Correct entry 1").click()
    field(dialog, "Plan reference").fill("PLAN  A-1")
    field(dialog, "Reason for correction").fill("Checked the synthetic master index")
    save(page, "Correct entry")
    expect(page.locator("main")).to_contain_text("Checked the synthetic master index")
    target = page.locator('[id^="entry-"]').last.get_attribute("id")
    no_violations(page, errors)
    page.close()

    page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    watch(page, errors)
    sign_in(page, base, "demo_auditor", password)
    page.goto(base + reverse("worksheets:list"))
    link(page, "Planned entries").click()
    rows = page.locator("main tbody tr")
    expect(rows).to_have_count(2)
    expect(rows.first).to_contain_text("PLAN A-1")
    expect(rows.last).to_contain_text("PLAN-2")
    expect(rows.first).not_to_contain_text("PLAN-1")
    expect(rows.first.locator(".vr-recorded-text")).to_be_visible()
    toolbar = page.get_by_role("search", name="Filter planned entries")
    field(toolbar, "From").fill("2032-02-29")
    field(toolbar, "To").fill("2032-02-29")
    pick(field(toolbar, "Status"), label="Open")
    toolbar.get_by_role("button", name="Apply").click()
    expect(rows).to_have_count(1)
    day = {"iso": "2032-02-29", "day-month-year": "29 Feb 2032", "month-day-year": "Feb 29, 2032"}[
        settings.DISPLAY_DATE_FORMAT
    ]
    expect(rows.locator('time[datetime="2032-02-29"]')).to_have_text(day)
    entry = rows.get_by_role("rowheader").get_by_role("link")
    expect(entry).to_contain_text("entry 1")
    for width in (390, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        for theme in ("light", "dark"):
            page.evaluate("t => document.documentElement.dataset.bsTheme = t", theme)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if artifacts:
                page.screenshot(
                    path=str(artifacts / f"worksheet-plans-{width}-{theme}.png"), full_page=True
                )
    page.get_by_role("button", name="Page documentation", exact=True).click()
    article = page.locator('[data-pagedocs-for="worksheets:plans"]')
    expect(article).to_be_visible()
    expect(article).to_contain_text("Each current dated entry")
    page.get_by_role("button", name="Close page documentation").click()
    entry.click()
    expect(page).to_have_url(f"{sheet}#{target}")
    expect(page.locator(f"#{target}")).to_be_in_viewport()
    expect(page.locator(f'#{target} ~ dl time[datetime="2032-02-29"]')).to_have_text(day)
    expect(page.locator("main")).to_contain_text("Checked the synthetic master index")
    expect(page.locator("main")).to_contain_text("earlier entry")
    no_violations(page, errors)
    page.close()
