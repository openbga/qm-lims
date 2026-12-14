"""Method review and due dates remain readable beside the pinned method on a phone."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import dateformat, timezone
from helpers import browser_page, login, no_violations, watch
from playwright.sync_api import expect

from catalog.tests.conftest import people  # noqa: F401
from catalog.tests.factories import PASSWORD, method_revision
from catalog.tests.test_proficiency import plan, ready, review


@pytest.mark.django_db(transaction=True)
def test_method_dates_fit_beside_the_pinned_identifier(live_server, people, settings):  # noqa: F811
    settings.DISPLAY_DATE_FORMAT = "month-day-year"
    author = people["author"]
    method = method_revision(author, code="caliper-dimension").method
    signed = review(people["approver"], ready(people, method))
    due = (timezone.localdate() + timedelta(days=32)).replace(day=28)
    plan(author, method, results_due=due, round_ref="Synthetic planned round")

    errors = []
    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, people["reviewer"], password=PASSWORD)
        page.goto(live_server.url + reverse("catalog:methods"))
        page.evaluate("document.fonts.ready")
        row = page.get_by_role("row").filter(has_text=method.code)
        days = row.locator("time")
        expect(days).to_have_text(
            [dateformat.format(d, "M j, Y") for d in (timezone.localdate(signed.reviewed_at), due)]
        )
        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_role("button", name="Columns", exact=True).click()
        dialog = page.get_by_role("dialog", name="Columns")
        for name in ("Versions", "Status"):
            dialog.get_by_role("checkbox", name=name, exact=True).uncheck()
        dialog.get_by_role("checkbox", name="Proficiency testing", exact=True).check()
        dialog.get_by_role("button", name="Done", exact=True).click()
        expect(dialog).not_to_be_visible()
        expect(days.first).to_be_visible()
        assert days.evaluate_all(
            """days => days.length === 2 && days.every(day => {
                const line = day.parentElement;
                const label = line.getBoundingClientRect();
                const pinned = day.closest("tr").querySelector("th").getBoundingClientRect();
                const frame = day.closest(".vr-table-wrap").getBoundingClientRect();
                return day.getClientRects().length === 1 && line.scrollWidth <= line.clientWidth
                    && label.left >= pinned.right && label.right <= frame.right;
            })"""
        ), "Both labels and dates should fit, with each date on one line"
        no_violations(page, errors)
