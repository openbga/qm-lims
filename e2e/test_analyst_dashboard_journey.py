"""The home page's tabs and the analyst's dashboard in Chromium: an analyst signs in on the analyst
tab, opens the open tests no analyst has and finds the same number of rows on the work list,
takes one, sees it under My tests, chooses QC flow and lands there at the next sign-in; a quality
person is not offered the analyst tab and lands on the quality tab. The page keeps to the
viewport on a phone, in both themes, and the holding-time list fits its panel at every desktop
width."""

import pytest
from django.urls import reverse
from helpers import DESKTOP, browser_page, db_call, home_url, login
from playwright.sync_api import expect

from analytical import fixtures
from analytical import services as analytical
from tests.test_integrated_journey import assign_and_sample
from tests.test_integrated_journey import integrated as integrated  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)

SECTIONS = [
    "My tests",
    "Not assigned",
    "Returned for correction",
    "Lots to sample and samples without tests",
    "Holding times",
    "Scheduled samples and instrument checks",
    "My training and qualifications",
]


def queue(page, label):
    """The queue row whose label is ``label``: (its link, its count)."""
    row = page.locator(".vr-queue").filter(has=page.get_by_role("link", name=label, exact=True))
    return row.get_by_role("link", name=label, exact=True), row.locator(".vr-queue-count")


def test_an_analyst_starts_from_the_analyst_tab(
    live_server, integrated, artifacts, settings, monkeypatch
):
    data, people = integrated, integrated["people"]
    # The assay's method version states a holding time, so the tests appear under Holding times.
    settings.ANALYTICAL_HOLDING_TIMES = "analytical.fixtures.SyntheticHoldingTimes"
    monkeypatch.setattr(
        fixtures.SyntheticHoldingTimes,
        "TIMES",
        {("synthetic-assay", 1): {"hours": 20, "condition": "2-8 °C"}},
    )

    def open_tests():
        sample = assign_and_sample(data)
        tests, _ = analytical.assign_tests(
            actor=people["analyst"], sample=sample, reason="Assign frozen required tests"
        )
        return tests

    assigned = db_call(open_tests)
    base = live_server.url
    with browser_page() as page:
        login(page, live_server, people["receiver"])  # holds only the analyst role
        expect(page).to_have_url(base + reverse("quality:analyst_dashboard"))
        expect(page.locator("h1.vr-page-title")).to_have_text("Analyst dashboard")
        tabs = page.get_by_role("navigation", name="Section navigation")
        expect(tabs.get_by_role("link")).to_have_text(["Analyst", "QC flow"])
        expect(tabs.get_by_role("link", name="Analyst")).to_have_attribute("aria-current", "page")
        expect(page.locator(".vr-main h2.card-title, .vr-main h2")).to_have_text(SECTIONS)
        expect(page.get_by_text("Calculated")).to_have_count(len(SECTIONS))
        expect(page.get_by_text("No open test is assigned to you.")).to_be_visible()
        page.screenshot(path=str(artifacts / "analyst-dashboard-desktop.png"), full_page=True)

        # The holding-time list fits its panel, whether a third or a half of the page is free.
        holding = page.get_by_role("table", name="Holding times: soonest to start")
        expect(holding.locator("tbody tr")).to_have_count(len(assigned))
        expect(holding.locator("tbody tr").first).to_contain_text("Ends in")
        for width in (1280, 1440, 1680, 1920):
            page.set_viewport_size({"width": width, "height": 900})
            wrap = holding.locator("xpath=..")
            fits = wrap.evaluate("wrap => wrap.scrollWidth <= wrap.clientWidth")
            assert fits, f"the holding-time list overflows its panel at {width}px"
        page.set_viewport_size(DESKTOP)

        link, count = queue(page, "Open tests with no analyst")
        expect(count).to_have_text(str(len(assigned)))
        link.click()
        expect(page).to_have_url(base + reverse("planning:work_list") + "?analyst=none&state=open")
        rows = page.locator(".vr-main table tbody tr")
        expect(rows).to_have_count(len(assigned))

        # The analyst takes the first test: it moves to My tests.
        rows.first.get_by_role("button", name="Assign to me").click()
        page.goto(base + reverse("quality:dashboard"))
        expect(page).to_have_url(base + reverse("quality:analyst_dashboard"))
        _, mine = queue(page, "Open tests assigned to me")
        expect(mine).to_have_text("1")
        _, unassigned = queue(page, "Open tests with no analyst")
        expect(unassigned).to_have_text(str(len(assigned) - 1))

        # QC flow is kept as the tab last chosen.
        tabs.get_by_role("link", name="QC flow").click()
        expect(page).to_have_url(base + reverse("quality:flow"))
        expect(page.locator("h1.vr-page-title")).to_have_text("QC flow")
        page.get_by_role("button", name="Sign out", exact=True).click()
        login(page, live_server, people["receiver"])
        expect(page).to_have_url(base + reverse("quality:flow"))

        # On a phone, in both themes, the dashboard keeps to the viewport.
        page.goto(base + reverse("quality:analyst_dashboard"))
        page.set_viewport_size({"width": 390, "height": 844})
        for theme in ("light", "dark"):
            page.evaluate(f"document.documentElement.setAttribute('data-bs-theme', '{theme}')")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=str(artifacts / f"analyst-dashboard-phone-{theme}.png"))

    with browser_page() as page:
        login(page, live_server, people["author"])  # quality only: the quality tab
        expect(page).to_have_url(home_url(base))
        expect(page).to_have_url(base + reverse("quality:quality_dashboard"))
        tabs = page.get_by_role("navigation", name="Section navigation")
        expect(tabs.get_by_role("link")).to_have_text(["Quality", "QC flow"])
        response = page.goto(base + reverse("quality:analyst_dashboard"))
        assert response.status == 403
