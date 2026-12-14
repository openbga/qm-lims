"""Follow the Auditor tab's seeded queues through their matching records."""

from datetime import timedelta

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from helpers import browser_page, sign_in
from playwright.sync_api import expect

from tests.demo_laboratory_support import about_noon

pytestmark = pytest.mark.django_db(transaction=True)
AUDITOR = reverse("quality:auditor_dashboard")
PASSWORD = "Synthetic-browser-auditor-2026!"
VALIDATION_TABS = {
    "Intended use": reverse("validation:use_list"),
    "Rehearsals": reverse("validation:rehearsal_list"),
    "Periodic reviews": reverse("validation:review_list"),
    "Findings": reverse("validation:finding_list"),
}
# Elements past a phone's right edge, outside tables and the section tabs, which scroll in their
# own frame by design (docs/ui-standards.md).
WIDER_THAN_THE_PAGE = """() => [...document.querySelectorAll('body *')]
  .filter(e => !e.closest('.vr-table-wrap, .vr-section-tabs')
    && e.getBoundingClientRect().right > innerWidth + 0.5)
  .slice(0, 12)
  .map(e => `${e.tagName}.${String(e.className).slice(0, 40)} ${(e.textContent || '').trim()}`)"""
# The tab row itself stays inside the page, with the current page's tab scrolled into full view.
TABS_FIT = """() => {
  const row = document.querySelector('.vr-section-tabs .nav-tabs');
  const frame = row.getBoundingClientRect();
  const current = row.querySelector('[aria-current="page"]').getBoundingClientRect();
  return frame.left >= -0.5 && frame.right <= innerWidth + 0.5
    && current.left >= frame.left - 0.5 && current.right <= frame.right + 0.5;
}"""


@pytest.fixture
def demo(settings, monkeypatch):
    about_noon(settings)
    monkeypatch.setenv("ALLOW_DEMO_RESET", "true")
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    monkeypatch.setenv("DEMO_PIN", "24618375")
    monkeypatch.setenv("DEMO_ADMIN_PASSWORD", "Synthetic-browser-admin-2026!")
    monkeypatch.setenv("DEMO_ADMIN_PIN", "62481537")
    call_command("reset_demo", interactive=False, publish_accounts=True, verbosity=0)


def test_auditor_follows_seeded_oversight_queues(demo, live_server, artifacts):
    base = live_server.url
    with browser_page() as page:
        page.emulate_media(reduced_motion="reduce")
        sign_in(page, base, "demo_auditor", PASSWORD)
        expect(page).to_have_url(base + AUDITOR)
        expect(page.locator("h1.vr-page-title")).to_have_text("Auditor dashboard")
        expect(page.locator('#vr-nav [aria-current="page"]')).to_have_text("Dashboard")
        tabs = page.get_by_role("navigation", name="Section navigation")
        expect(tabs.get_by_role("link")).to_have_text(["Auditor", "QC flow"])
        expect(page.locator(".vr-dashboard-time time")).to_have_count(4)
        expect(page.get_by_text("Not calculated", exact=True)).to_have_count(0)
        expect(page.get_by_text("No accepted intended use.", exact=True)).to_be_visible()
        reviews = page.locator("#section-periodic-reviews")
        review = reviews.get_by_role("link", name="Access review", exact=True)
        review_url = review.get_attribute("href")
        expect(reviews.get_by_text("In progress", exact=False)).to_be_visible()
        expect(reviews.locator("tbody td")).to_contain_text("Not set")
        expect(page.locator("#section-findings .vr-queue-oldest")).to_contain_text(
            "Oldest recorded"
        )

        page.get_by_role("button", name="Page documentation", exact=True).click()
        docs = page.get_by_role("complementary", name="Page documentation", exact=True)
        expect(docs.locator("[data-pagedocs-for]")).to_have_attribute(
            "data-pagedocs-for", "quality:auditor_dashboard"
        )
        docs.get_by_role("button", name="Close page documentation").click()

        for width in (1280, 390):
            page.set_viewport_size({"width": width, "height": 844})
            for theme in ("light", "dark"):
                page.get_by_role("button", name="Theme", exact=True).click()
                page.get_by_role("button", name=theme.capitalize(), exact=True).click()
                expect(page.locator("html")).to_have_attribute("data-bs-theme", theme)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert page.locator(".vr-dashboard-sections .vr-table-wrap").evaluate_all(
                    "(tables) => tables.every(el => el.scrollWidth <= el.clientWidth)"
                )
                page.screenshot(
                    path=str(artifacts / f"auditor-dashboard-{width}-{theme}.png"), full_page=True
                )

        # Every Validation list fits a phone: its four tabs scroll in their row, the current one
        # in view, and nothing else reaches past the page.
        for label, url in VALIDATION_TABS.items():
            page.goto(base + url)
            tabs = page.get_by_role("navigation", name="Section navigation")
            expect(tabs.get_by_role("link")).to_have_text(list(VALIDATION_TABS))
            expect(tabs.locator('[aria-current="page"]')).to_have_text(label)
            page.wait_for_function(TABS_FIT)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), label
            assert page.evaluate(WIDER_THAN_THE_PAGE) == [], label
        page.screenshot(path=str(artifacts / "auditor-findings-390.png"), full_page=True)

        # On a laptop beside the open sidebar, the Findings list shows what was found: the long
        # text wraps rather than pushing its column out.
        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto(base + VALIDATION_TABS["Findings"])
        for heading in ("Finding", "Status", "What was found", "Due", "Recorded"):
            expect(page.get_by_role("columnheader", name=heading, exact=True)).to_be_visible()
        expect(
            page.locator(".vr-main tbody td").filter(has_text="share one published sign-in secret")
        ).to_be_visible()
        page.screenshot(path=str(artifacts / "auditor-findings-1280.png"), full_page=True)

        page.goto(base + AUDITOR)
        review.click()
        expect(page).to_have_url(base + review_url)
        expect(page.locator("#findings-heading")).to_be_visible()

        for label, count, status in (
            ("Open findings", 1, "open"),
            ("Overdue findings", 0, "overdue"),
            ("Awaiting quality acceptance", 1, "recorded"),
        ):
            page.goto(base + AUDITOR)
            link = page.get_by_role("link", name=label, exact=True)
            expect(link.locator("..").locator(".vr-queue-count")).to_have_text(str(count))
            link.click()
            expect(page.locator('select[name="status"]')).to_have_value(status)
            rows = page.locator(".vr-main tbody tr")
            expect(rows).to_have_count(count)
            if status == "open":
                due = timezone.localdate() + timedelta(days=14)
                expect(rows.first).to_contain_text(due.isoformat())
                expect(rows.first.get_by_text("Open", exact=True)).to_be_visible()
                rows.first.get_by_role("link").click()
                expect(page).to_have_url(base + review_url + "#findings-heading")
                expect(
                    page.get_by_text("Issue individual credentials", exact=False)
                ).to_be_visible()
            elif status == "recorded":
                expect(rows.first).to_contain_text("SYNTHETIC-Backup recovery rehearsal")

    with browser_page() as page:
        sign_in(page, base, "demo_analyst", PASSWORD)
        expect(page.get_by_role("link", name="Auditor", exact=True)).to_have_count(0)
        assert page.goto(base + AUDITOR).status == 403
