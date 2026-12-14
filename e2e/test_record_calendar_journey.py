"""Follow seeded oversight and resource dates in Chromium with another browser time zone."""

from datetime import date, timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import dateformat, timezone
from helpers import ACTION_TIMEOUT_MS, db_call, no_violations, sign_in, watch
from playwright.sync_api import expect, sync_playwright

from core.demo_laboratory.resources import BALANCE_VALID_DAYS, TRAINING_COMPLETED_DAYS_AGO
from core.demo_laboratory.reviews import FINDING_DUE_DAYS, PERIOD_DAYS
from core.demo_laboratory.stability import START_DAYS_AGO
from stability.models import Study
from tests.test_demo_laboratory import PASSWORD, demo_env  # noqa: F401


def check_day(root, day):
    target = root.locator(f'time[datetime="{day.isoformat()}"]').first
    expect(target).to_have_text(dateformat.format(day, "M j, Y"))
    return target


def check_layout(page, errors):
    for width in (390, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        for theme in ("light", "dark"):
            page.evaluate("t => document.documentElement.dataset.bsTheme = t", theme)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    no_violations(page, errors)


def follow_dates(base, browser, password):
    """Start from an unmodified reset_demo with the month-day-year display setting."""
    errors = []
    page = browser.new_page(timezone_id="Pacific/Kiritimati")
    page.set_default_timeout(ACTION_TIMEOUT_MS)
    watch(page, errors)
    try:
        sign_in(page, base, "demo_auditor", password)
        expect(page).to_have_url(base + reverse("quality:auditor_dashboard"))
        today = date.fromisoformat(page.locator(".vr-dateline time").get_attribute("datetime"))
        due = today + timedelta(days=FINDING_DUE_DAYS)
        oldest = page.locator("#section-findings .vr-queue-oldest time")
        recorded = oldest.inner_text()
        assert "T" in oldest.get_attribute("datetime")
        assert timezone.localdate() == today
        page.get_by_role("link", name="Open findings", exact=True).press("Enter")
        expect(page).to_have_url(base + reverse("validation:finding_list") + "?status=open")
        expect(page.locator('select[name="status"]')).to_have_value("open")
        row = page.locator("main tbody tr").first
        expect(check_day(row, due)).to_be_visible()
        expect(row).to_contain_text(recorded)
        check_layout(page, errors)
        row.get_by_role("link").click()
        expect(page.locator("#findings-heading")).to_be_visible()
        check_day(page.locator('[aria-labelledby="findings-heading"] tbody'), due)
        for age in (PERIOD_DAYS, 1):
            check_day(page.locator("main .vr-facts"), today - timedelta(days=age))
        check_layout(page, errors)

        page.goto(base + reverse("planning:reminders") + "?kind=periodic_review&within=30")
        finding = page.locator("main tbody tr").filter(has_text="Finding ")
        expect(finding).to_contain_text(dateformat.format(due, "M j, Y"))
        finding.get_by_role("link").click()
        check_day(page.locator('[aria-labelledby="findings-heading"] tbody'), due)

        page.goto(base + reverse("quality:auditor_dashboard"))
        page.get_by_role("link", name="Awaiting quality acceptance").click()
        performed = today - timedelta(days=1)
        check_day(row, performed)
        row.get_by_role("link").click()
        check_day(page.locator("main .vr-facts"), performed)
        check_layout(page, errors)
    finally:
        page.close()

    page = browser.new_page(timezone_id="Pacific/Honolulu")
    page.set_default_timeout(ACTION_TIMEOUT_MS)
    watch(page, errors)
    try:
        sign_in(page, base, "demo_analyst", password)
        expect(page.get_by_role("link", name="Auditor", exact=True)).to_have_count(0)
        page.goto(base + reverse("laboratory:training_list"))
        completed = today - timedelta(days=TRAINING_COMPLETED_DAYS_AGO)
        training = page.locator("main tbody tr").first
        check_day(training, completed)
        training.get_by_role("link").click()
        check_day(page.locator("main .vr-facts"), completed)

        page.goto(base + reverse("planning:reminders") + "?kind=calibration&within=30")
        balance = page.locator("main tbody tr").filter(has_text="SYNTHETIC-BAL-01")
        valid = today + timedelta(days=BALANCE_VALID_DAYS)
        expect(balance).to_contain_text(dateformat.format(valid, "M j, Y"))
        balance.get_by_role("link").click()
        check_day(page.locator("main .vr-facts"), valid)
        check_layout(page, errors)

        page.goto(base + reverse("stability:study_list"))
        # Check the newest start and the exact study with a pull due today.
        # A reset can also include more recent enrolments on other protocols.
        studies = page.locator("main tbody tr")
        newest = db_call(lambda: Study.objects.latest("start_date").start_date)
        check_day(studies.first, newest)
        study = studies.filter(
            has=page.get_by_role("link", name="SYNTHETIC-STAB-STUDY-1", exact=True)
        )
        expect(study).to_have_count(1)
        check_day(study, today - timedelta(days=START_DAYS_AGO))
        study.get_by_role("rowheader").get_by_role("link").click()
        check_day(page.locator(".vr-schedule thead"), today)
        check_day(page.locator("main .vr-facts"), today)
        check_layout(page, errors)
    finally:
        page.close()


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("demo_env")
def test_seeded_lists_and_calendars(live_server, settings):
    settings.DISPLAY_DATE_FORMAT = "month-day-year"
    call_command("reset_demo", interactive=False, stdout=StringIO(), stderr=StringIO())
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            follow_dates(live_server.url, browser, PASSWORD)
        finally:
            browser.close()
