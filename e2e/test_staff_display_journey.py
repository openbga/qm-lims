"""Follow formatted dashboard queues to the same lots, figures and reminders in Chromium."""

from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from django.urls import reverse
from django.utils import dateformat, timezone
from helpers import ACTION_TIMEOUT_MS, login, no_violations, watch
from playwright.sync_api import expect, sync_playwright
from test_planning_journey import people_for

from laboratory.tests.helpers import PASSWORD, accept_new_calibration, make_equipment
from planning.tests.test_quality_figures import received, sign_lot
from tests.receipts import on_site_receipt
from tests.test_lot_dates import put
from tests.test_lot_receipt import approved_rules, receive


def check_layout(page, errors, *, comparison=None, detail=None):
    for width in (390, 1280, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        for theme in ("light", "dark"):
            page.evaluate("t => document.documentElement.dataset.bsTheme = t", theme)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert page.locator(
                ".vr-dateline time, .vr-queue-count, .vr-queue-oldest"
            ).evaluate_all("els => els.every(el => el.scrollWidth <= el.clientWidth + 1)")
            if comparison is not None:
                assert comparison.evaluate(
                    "table => table.scrollWidth <= table.closest('.vr-table-wrap').clientWidth + 1"
                ), "Both comparison periods must fit, without fading the last column"
                assert comparison.locator("thead .vr-sub").evaluate_all(
                    """labels => labels.length === 2 && labels.every(el =>
                        el.scrollWidth <= el.clientWidth + 1 &&
                        el.clientHeight <= 2 * parseFloat(getComputedStyle(el).lineHeight) + 1)"""
                ), "A calendar day must stay together and each period must show both dates"
            if detail is not None and width >= 1280:
                assert detail.evaluate("el => el.scrollWidth <= el.clientWidth + 1"), (
                    "A short reminder date must use the available space before truncating"
                )
    no_violations(page, errors)


@pytest.mark.django_db(transaction=True)
def test_staff_days_numbers_and_original_links(live_server, django_user_model, settings):
    settings.DISPLAY_DATE_FORMAT = "day-month-year"
    settings.DISPLAY_NUMBER_FORMAT = "grouped-comma"
    settings.TIME_ZONE = "UTC"
    people = people_for(django_user_model)
    rules = approved_rules(people)
    now = timezone.now()
    today = timezone.localdate(now)
    yesterday = now - timedelta(days=1)
    closed = received(people, rules, "SYN-20000", yesterday, today - timedelta(days=1235))
    sign_lot(people, closed, yesterday, "rejected")
    lot = receive(people, rules, on_site_receipt(), number="SYN-10000")
    retest = today - timedelta(days=5)
    expiry = today + timedelta(days=70)
    put(people, lot, retest_on=retest, expiry_on=expiry)
    meter = make_equipment(people, "SYN-30000", ready=False, requires_qualification=False)
    calibration = accept_new_calibration(people, meter, days_valid=5)
    base = live_server.url
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(
            timezone_id="Pacific/Kiritimati" if now.hour >= 10 else "Pacific/Honolulu"
        )
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        watch(page, errors)
        login(page, live_server, people["quality"], password=PASSWORD)
        expect(page).to_have_url(base + reverse("quality:quality_dashboard"))
        dateline = page.locator(".vr-dateline time")
        expect(dateline).to_have_attribute("datetime", today.isoformat())
        expect(dateline).to_contain_text(dateformat.format(today, "j M Y"))
        comparison = page.get_by_role("table", name="Figures", exact=True)
        expect(comparison).to_contain_text("1.234,0")
        expect(comparison).to_contain_text(dateformat.format(today - timedelta(days=90), "j M Y"))
        queue = page.locator(".vr-queue").filter(
            has=page.get_by_role("link", name="Retest due", exact=True)
        )
        expect(queue.locator(".vr-queue-count")).to_have_text("1")
        expect(queue.locator("time")).to_have_text(dateformat.format(retest, "j M Y"))
        check_layout(page, errors, comparison=comparison)
        queue.get_by_role("link").click()
        expect(page).to_have_url(base + reverse("quality:lot_list") + "?dates=retest_due")
        expect(page.locator("tbody tr")).to_have_count(1)
        expect(page.locator("tbody")).to_contain_text(lot.number)
        for day in (today, retest, expiry):
            expect(page.locator(f'tbody time[datetime="{day.isoformat()}"]')).to_have_text(
                dateformat.format(day, "j M Y")
            )
        check_layout(page, errors)
        page.goto(base + reverse("quality:quality_dashboard"))
        comparison.get_by_role("link", name="Median lot QC time (days)").click()
        target = urlsplit(page.url)
        assert target.path == reverse("planning:quality_figures")
        assert parse_qs(target.query) == {
            "start": [(today - timedelta(days=90)).isoformat()],
            "end": [(today - timedelta(days=1)).isoformat()],
        }
        expect(page.locator('input[name="end"]')).to_have_value(
            (today - timedelta(days=1)).isoformat()
        )
        no_violations(page, errors)
        page.goto(base + reverse("quality:flow"))
        expect(dateline).to_contain_text(dateformat.format(today, "j M Y"))
        expect(page.get_by_role("link", name=lot.number, exact=True)).to_be_visible()
        check_layout(page, errors)
        page.goto(base + reverse("planning:reminders") + "?kind=calibration&within=7")
        expect(page.locator('select[name="within"]')).to_have_value("7")
        expect(page.locator('select[name="kind"]')).to_have_value("calibration")
        expect(page.locator(".vr-page-intro")).to_contain_text(
            dateformat.format(today + timedelta(days=7), "j M Y")
        )
        row = page.locator("tbody tr").filter(has_text=meter.asset_id)
        expect(row).to_contain_text(
            "Calibration valid until " + dateformat.format(calibration.due_date, "j M Y")
        )
        expect(row).to_contain_text("Due in 5 days")
        check_layout(page, errors, detail=row.locator(".vr-sub"))
        row.get_by_role("link").click()
        expect(page).to_have_url(base + reverse("laboratory:equipment_detail", args=[meter.pk]))
        no_violations(page, errors)
        browser.close()
