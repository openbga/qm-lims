"""The quality dashboard in Chromium: a quality person who drafted a rule set signs in on the
quality tab and finds nothing awaiting their approval; another quality person finds the draft
under Approvals waiting for me and opens the rule sets with the same rows. A person without the
quality role is refused the tab. The page keeps to the viewport on a phone, in both themes."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from helpers import browser_page, db_call, login
from playwright.sync_api import expect

from core.services import save_rule
from tests.test_integrated_journey import integrated as integrated  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)

SECTIONS = [
    "Decisions waiting",
    "Assessments waiting",
    "Approvals waiting for me",
    "Open investigations",
    "Unassigned signals",
    "Dates that block work",
    "Figures",
]
QUALITY = reverse("quality:quality_dashboard")


def queue(page, label):
    """The queue row whose label is ``label``: (its label, its count)."""
    row = page.locator(".vr-queue").filter(has=page.locator(".vr-queue-label", has_text=label))
    return row.locator(".vr-queue-label"), row.locator(".vr-queue-count")


def test_quality_starts_from_what_waits_for_them(live_server, integrated, artifacts):
    people = integrated["people"]
    now = timezone.now()
    db_call(
        lambda: save_rule(
            actor=people["author"],
            code="browser-quality-draft",
            segment="chemical",
            policy={
                "required_tests": ["identity"],
                "review_meaning": "reviewed",
                "disposition_meaning": "approved",
            },
            effective_from=now,
            effective_until=now + timedelta(days=365),
            reason="Synthetic draft for the quality dashboard",
        )
    )
    base = live_server.url
    with browser_page() as page:
        login(page, live_server, people["author"])  # quality only, the draft's author
        expect(page).to_have_url(base + QUALITY)
        expect(page.locator("h1.vr-page-title")).to_have_text("Quality dashboard")
        tabs = page.get_by_role("navigation", name="Section navigation")
        expect(tabs.get_by_role("link")).to_have_text(["Quality", "QC flow"])
        expect(page.locator(".vr-main h2.card-title, .vr-main h2")).to_have_text(SECTIONS)
        expect(page.get_by_text("Calculated")).to_have_count(len(SECTIONS))
        expect(page.get_by_text("Nothing awaits your approval.")).to_be_visible()
        expect(
            page.get_by_text("No attention threshold for quality assessment is set")
        ).to_be_visible()

    with browser_page() as page:
        login(page, live_server, people["approver"])
        expect(page).to_have_url(base + QUALITY)
        _, total = queue(page, "Awaiting my approval")
        expect(total).to_have_text("1")
        link, count = queue(page, "Rule sets")
        expect(count).to_have_text("1")
        page.screenshot(path=str(artifacts / "quality-dashboard-desktop.png"), full_page=True)
        link.click()
        expect(page).to_have_url(base + reverse("core:rules") + "?status=mine")
        expect(page.locator(".vr-main")).to_contain_text("browser-quality-draft")

        # On a phone, in both themes, the dashboard keeps to the viewport.
        page.goto(base + QUALITY)
        page.set_viewport_size({"width": 390, "height": 844})
        for theme in ("light", "dark"):
            page.evaluate(f"document.documentElement.setAttribute('data-bs-theme', '{theme}')")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=str(artifacts / f"quality-dashboard-phone-{theme}.png"))

    with browser_page() as page:
        login(page, live_server, people["receiver"])  # analyst only
        response = page.goto(base + QUALITY)
        assert response.status == 403
