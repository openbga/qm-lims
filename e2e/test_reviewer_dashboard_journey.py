"""The reviewer's dashboard in Chromium: a reviewer signs in on the reviewer tab, finds the test
an analyst submitted under Tests to review, opens the list behind it with the same rows, and the
analyst who also holds the reviewer role finds the same test under Not mine to sign instead. The
page keeps to the viewport on a phone, in both themes, and the five oldest fit their panel."""

import pytest
from django.urls import reverse
from helpers import DESKTOP, browser_page, db_call, login
from playwright.sync_api import expect

from tests.test_integrated_journey import assign_and_sample, observed_test
from tests.test_integrated_journey import integrated as integrated  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)

SECTIONS = [
    "Tests to review",
    "Monitoring samples and isolates",
    "Stability pulls",
    "Supplier results",
    "Laboratory records to accept",
    "Waiting too long",
    "Not mine to sign",
]
REVIEWER = reverse("quality:reviewer_dashboard")


def queue(page, label):
    """The queue row whose label is ``label``: (its link, its count)."""
    row = page.locator(".vr-queue").filter(has=page.get_by_role("link", name=label, exact=True))
    return row.get_by_role("link", name=label, exact=True), row.locator(".vr-queue-count")


def test_a_reviewer_starts_from_what_they_may_sign(live_server, integrated, artifacts):
    data, people = integrated, integrated["people"]
    test = db_call(lambda: observed_test(data, assign_and_sample(data), "99.5")[0])
    base = live_server.url
    with browser_page() as page:
        login(page, live_server, people["reviewer"])  # holds only the reviewer role
        expect(page).to_have_url(base + REVIEWER)
        expect(page.locator("h1.vr-page-title")).to_have_text("Reviewer dashboard")
        tabs = page.get_by_role("navigation", name="Section navigation")
        expect(tabs.get_by_role("link")).to_have_text(["Reviewer", "QC flow"])
        expect(page.locator(".vr-main h2.card-title, .vr-main h2")).to_have_text(SECTIONS)
        expect(page.get_by_text("Calculated")).to_have_count(len(SECTIONS))
        expect(page.get_by_text("No attention threshold for review is set")).to_be_visible()
        expect(page.get_by_text("No test awaiting review holds data you recorded.")).to_be_visible()
        oldest = page.get_by_role("table", name="Waiting too long: oldest waiting")
        expect(oldest.locator("tbody tr")).to_have_count(1)
        expect(oldest).to_contain_text(test.test_code)
        page.screenshot(path=str(artifacts / "reviewer-dashboard-desktop.png"), full_page=True)
        for width in (1280, 1440, 1680, 1920):
            page.set_viewport_size({"width": width, "height": 900})
            wrap = oldest.locator("xpath=..")
            fits = wrap.evaluate("wrap => wrap.scrollWidth <= wrap.clientWidth")
            assert fits, f"the five oldest overflow their panel at {width}px"
        page.set_viewport_size(DESKTOP)

        link, count = queue(page, "Tests awaiting my review")
        expect(count).to_have_text("1")
        link.click()
        expect(page).to_have_url(base + reverse("analytical:test_list") + "?state=to_review")
        rows = page.locator(".vr-main table tbody tr")
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text(test.test_code)

        # On a phone, in both themes, the dashboard keeps to the viewport.
        page.goto(base + REVIEWER)
        page.set_viewport_size({"width": 390, "height": 844})
        for theme in ("light", "dark"):
            page.evaluate(f"document.documentElement.setAttribute('data-bs-theme', '{theme}')")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=str(artifacts / f"reviewer-dashboard-phone-{theme}.png"))

    with browser_page() as page:
        # The analyst recorded the test and also holds the reviewer role: it is not theirs.
        login(page, live_server, people["analyst"])  # also holds quality: the quality tab first
        expect(page).to_have_url(base + reverse("quality:quality_dashboard"))
        page.goto(base + REVIEWER)
        tabs = page.get_by_role("navigation", name="Section navigation")
        expect(tabs.get_by_role("link")).to_have_text(["Quality", "Reviewer", "Analyst", "QC flow"])
        _, mine = queue(page, "Tests awaiting my review")
        expect(mine).to_have_text("0")
        link, not_mine = queue(page, "Tests awaiting review whose data I recorded")
        expect(not_mine).to_have_text("1")
        link.click()
        expect(page).to_have_url(base + reverse("analytical:test_list") + "?state=review_mine")
        expect(page.locator(".vr-main table tbody tr")).to_have_count(1)

    with browser_page() as page:
        login(page, live_server, people["receiver"])  # analyst only
        response = page.goto(base + REVIEWER)
        assert response.status == 403
