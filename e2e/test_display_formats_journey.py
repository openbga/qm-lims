"""Localized Planning displays with canonical form dates, drill-downs and CSV."""

import csv
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import dateformat, timezone
from helpers import ACTION_TIMEOUT_MS, expect_form, field, login
from playwright.sync_api import expect, sync_playwright
from test_planning_journey import people_for

from laboratory.tests.helpers import PASSWORD, accept_new_calibration, make_equipment
from planning import services
from planning.tests.conftest import lot_tests
from planning.tests.test_figures import done, record, submit
from planning.tests.test_quality_figures import received, sign_lot


def assert_print_columns(table, expected):
    headers = table.locator("thead th")
    expect(headers).to_have_count(expected)
    assert headers.evaluate_all(
        """headers => headers.every(h => {
            const cell = h.getBoundingClientRect();
            const frame = h.closest(".vr-table-wrap").getBoundingClientRect();
            return h.clientWidth > 0 && h.scrollWidth <= h.clientWidth
                && cell.left >= frame.left - 1 && cell.right <= frame.right + 1;
        })"""
    ), "Each printed column needs its full heading and values on the page"


def assert_mobile_status(page, scope, label):
    page.set_viewport_size({"width": 390, "height": 844})
    status = scope.locator("td .vr-status", has_text=label)
    expect(status).to_have_count(1)
    assert status.evaluate(
        "e => e.getBoundingClientRect().right <= e.closest('td').getBoundingClientRect().right"
    ), "A date and its status must fit without covering the next column"
    page.set_viewport_size({"width": 1440, "height": 900})


@pytest.mark.parametrize(
    ("date_style", "number_style", "pattern", "days", "median"),
    [
        ("day-month-year", "grouped-comma", "j M Y", "1.234", "1.234,0"),
        ("month-day-year", "grouped-point", "M j, Y", "1,234", "1,234.0"),
    ],
)
@pytest.mark.django_db(transaction=True)
def test_planning_display_keeps_machine_values_and_prints_the_selected_format(
    live_server, django_user_model, settings, date_style, number_style, pattern, days, median
):
    settings.ANALYTICAL_REQUIREMENT_PROVIDER = "analytical.fixtures.FixtureProvider"
    settings.ANALYTICAL_BENCH = "analytical.fixtures.SyntheticBench"
    settings.DISPLAY_DATE_FORMAT = date_style
    settings.DISPLAY_NUMBER_FORMAT = number_style
    settings.TIME_ZONE = "UTC"
    people = people_for(django_user_model)
    now = timezone.now()
    today = timezone.localdate(now)
    shown = dateformat.format(today, pattern)
    tests = lot_tests(people, "SYN-FMT-10000", assigned_at=now - timedelta(days=1234))
    services.plan_tests(
        actor=people["quality"],
        token=services.selection_token([tests["identity"]]),
        due_on=today - timedelta(days=1234),
    )
    done(people, tests["identity"])
    meter = make_equipment(people, "SYN-10000", ready=False, requires_qualification=False)
    accept_new_calibration(people, meter, days_valid=5)
    due = today + timedelta(days=1234)
    services.plan_tests(
        actor=people["quality"],
        token=services.selection_token([tests["water"]]),
        due_on=due,
        equipment=meter,
    )
    failed = lot_tests(people, "SYN-FMT-20000", codes=("identity",))["identity"]
    record(people, failed, "1.30")
    submit(people, failed)
    lot = received(people, failed.lot.rules, "SYN-FMT-30000", now, today - timedelta(days=1234))
    sign_lot(people, lot, now, "rejected")

    base = live_server.url
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(
            timezone_id="Pacific/Kiritimati", viewport={"width": 1440, "height": 900}
        )
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))
        login(page, live_server, people["reviewer"], password=PASSWORD)
        page.goto(base + reverse("planning:figures"))
        expect(page.locator(".vr-page-intro")).to_contain_text(shown)
        expect(page.locator('input[name="end"]')).to_have_value(today.isoformat())
        expect(page.locator(".vr-facts")).to_contain_text(median)
        page.emulate_media(media="print")
        # Portrait A4 with room for margins. An overflowing table cannot scroll on paper.
        page.set_viewport_size({"width": 700, "height": 1122})
        page.evaluate("document.fonts.ready")
        assert_print_columns(page.locator('table[aria-labelledby="period-heading"]'), 3)
        assert_print_columns(page.locator('table[aria-labelledby="group-heading"]'), 10)
        expect(page.locator(".vr-facts")).to_be_visible()
        expect(page.locator(".vr-facts")).to_contain_text(median)
        assert page.pdf(format="A4").startswith(b"%PDF-")
        page.emulate_media(media="screen")
        page.set_viewport_size({"width": 1440, "height": 900})
        reviewed = page.get_by_role("link", name="Reviewed", exact=True)
        reviewed.focus()
        reviewed.press("Enter")
        expect(page.locator("tbody tr")).to_have_count(1)
        expect(page.locator("tbody")).to_contain_text(shown)
        expect(page.locator("tbody")).to_contain_text(f"{days} days")
        assigned = page.locator("tbody .vr-sub", has_text="assigned ")
        expect(assigned).to_have_count(1)
        assert assigned.evaluate("el => el.scrollWidth <= el.clientWidth")
        assert_mobile_status(page, page, f"Late by {days} days")
        assert "end=" + today.isoformat() in page.url
        with page.expect_download() as download:
            page.get_by_role("button", name="Export filtered CSV", exact=True).click()
        with download.value.path().open(encoding="utf-8-sig") as stream:
            rows = list(csv.reader(stream))
        assert len(rows) == 2 and "1234" in rows[1] and today.isoformat() in rows[1]
        assert rows[1][0] == tests["identity"].label
        page.goto(base + reverse("planning:quality_figures"))
        table = page.locator('table[aria-labelledby="comparison-heading"]')
        expect(table).to_contain_text(shown)
        expect(table).to_contain_text(median)
        page.emulate_media(media="print")
        page.set_viewport_size({"width": 700, "height": 1122})
        assert_print_columns(table, 3)
        page.emulate_media(media="screen")
        for width in (390, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            headings = table.locator("thead th.text-end > span")
            expect(headings).to_have_count(2)
            assert headings.evaluate_all(
                "headers => headers.every(h => h.scrollWidth <= h.clientWidth "
                "&& h.scrollHeight <= h.clientHeight)"
            ), "Both dates of each period must be visible"
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        table.get_by_role("link", name="Lots decided, Selected period 1", exact=True).click()
        expect(page.locator("tbody")).to_contain_text(lot.number)
        expect(page.locator("tbody")).to_contain_text(shown)
        expect(page.locator("tbody")).to_contain_text(days)
        page.goto(base + reverse("planning:quality_figures"))
        table.get_by_role(
            "link", name="Out-of-specification results, Selected period 1", exact=True
        ).click()
        expect(page.locator("tbody")).to_contain_text(failed.label)
        expect(page.locator("tbody")).to_contain_text(shown)
        day = dateformat.format(due, pattern)
        page.goto(base + reverse("planning:workload"))
        expect(page.locator('table[aria-labelledby="instrument-heading"]')).to_contain_text(day)
        page.goto(base + reverse("planning:work_list") + "?q=SYN-FMT-10000")
        expect(page.locator("tbody")).to_contain_text(day)
        assert_mobile_status(page, page, f"Due in {days} days")
        page.get_by_role("checkbox", name="Select " + tests["water"].label, exact=True).check()
        page.get_by_role("button", name="Plan selected tests", exact=True).click()
        expect_form(page, reverse("planning:plan"))
        dialog = page.locator("#vr-form-dialog.show")
        expect(dialog.locator("tbody")).to_contain_text(day)
        assert_mobile_status(page, dialog, f"Due in {days} days")
        field(dialog, "Due date").fill(today.isoformat())
        field(dialog, "Reason").fill("Synthetic scheduling change")
        dialog.get_by_role("button", name="Save plan", exact=True).click()
        expect(page.get_by_text("Planned 1 test.", exact=True)).to_be_visible()
        page.goto(base + reverse("planning:work_list") + "?q=SYN-FMT-10000")
        expect(page.locator("tbody")).to_contain_text("Due today")
        expect(page.locator("tbody")).to_contain_text(shown)
        browser.close()
    assert not errors
