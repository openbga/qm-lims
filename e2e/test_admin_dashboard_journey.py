"""Sign in to the reset demonstration, follow queues, and sign an inactivity threshold."""

from datetime import timedelta

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from helpers import browser_page, db_call, expect_form, sign, sign_in
from playwright.sync_api import expect

from accounts.models import LoginThrottle
from tests.demo_laboratory_support import about_noon

pytestmark = pytest.mark.django_db(transaction=True)
ADMIN = reverse("quality:admin_dashboard")
QUALITY = reverse("quality:quality_dashboard")
PASSWORD = "Synthetic-browser-admin-2026!"
SHARED_PASSWORD = "Synthetic-browser-demo-2026!"
PIN = "62481537"

QUEUES = {
    ("locked-accounts", "Locked accounts"): 0,
    ("accounts-to-finish", "Password change required"): 0,
    ("accounts-to-finish", "Required two-factor sign-in is off"): 0,
    ("accounts-to-finish", "No signature PIN"): 0,
    ("unused-accounts", "Unused accounts"): 0,
    ("rehearsals", "Awaiting quality acceptance"): 1,
}


@pytest.fixture
def demo(settings, monkeypatch):
    about_noon(settings)
    monkeypatch.setenv("ALLOW_DEMO_RESET", "true")
    monkeypatch.setenv("DEMO_PASSWORD", SHARED_PASSWORD)
    monkeypatch.setenv("DEMO_PIN", "24618375")
    monkeypatch.setenv("DEMO_ADMIN_PASSWORD", PASSWORD)
    monkeypatch.setenv("DEMO_ADMIN_PIN", PIN)
    call_command("reset_demo", interactive=False, publish_accounts=True, verbosity=0)


def follow_queue(page, base, section, label, expected):
    page.goto(base + ADMIN)
    link = page.locator(f"#section-{section}").get_by_role("link", name=label, exact=True)
    expect(link.locator("..").locator(".vr-queue-count")).to_have_text(str(expected))
    link.click()
    rows = page.locator(".vr-main tbody tr")
    expect(rows).to_have_count(expected)
    return rows


def test_administrator_follows_seeded_queues_and_signs_a_threshold(
    demo, live_server, django_user_model, artifacts
):
    base = live_server.url
    with browser_page() as page:
        sign_in(page, base, "demo_admin", PASSWORD)
        expect(page).to_have_url(base + ADMIN)
        expect(page.locator("h1.vr-page-title")).to_have_text("Administrator dashboard")
        tabs = page.get_by_role("navigation", name="Section navigation")
        expect(tabs.get_by_role("link")).to_have_text(["Admin", "QC flow"])
        expect(page.locator(".vr-dashboard-time time")).to_have_count(5)
        expect(page.get_by_text("Not calculated", exact=True)).to_have_count(0)
        reviews = page.locator("#section-periodic-reviews")
        expect(reviews.get_by_role("link", name="Access review")).to_be_visible()
        expect(reviews.get_by_text("In progress", exact=False)).to_be_visible()
        expect(reviews.locator("tbody td")).to_contain_text("Not set")
        page.screenshot(path=str(artifacts / "admin-dashboard-desktop.png"), full_page=True)

        page.get_by_role("button", name="Page documentation", exact=True).click()
        docs = page.get_by_role("complementary", name="Page documentation", exact=True)
        expect(docs.locator("[data-pagedocs-for]")).to_have_attribute(
            "data-pagedocs-for", "quality:admin_dashboard"
        )
        docs.get_by_role("button", name="Close page documentation").click()
        page.set_viewport_size({"width": 390, "height": 844})
        for theme in ("light", "dark"):
            page.evaluate(f"document.documentElement.setAttribute('data-bs-theme', '{theme}')")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=str(artifacts / f"admin-dashboard-phone-{theme}.png"))
        page.set_viewport_size({"width": 1280, "height": 900})

        for (section, label), expected in QUEUES.items():
            follow_queue(page, base, section, label, expected)
        expect(page.locator(".vr-main")).to_contain_text("SYNTHETIC-Backup recovery rehearsal")

        def lock_demo_reviewer():
            LoginThrottle.objects.create(
                user=django_user_model.objects.get(username="demo_reviewer"),
                locked_until=timezone.now() + timedelta(minutes=15),
            )

        db_call(lock_demo_reviewer)
        rows = follow_queue(page, base, "locked-accounts", "Locked accounts", 1)
        expect(rows.first.get_by_role("link", name="demo_reviewer")).to_be_visible()
        expect(rows.first.get_by_text("Sign-in locked", exact=True)).to_be_visible()
        page.get_by_role("link", name="Inactivity threshold", exact=True).click()
        expect(page.get_by_text("Not set", exact=True)).to_be_visible()
        page.get_by_role("link", name="Change inactivity threshold", exact=True).click()
        expect_form(page, reverse("accounts:inactivity_threshold_change"))
        dialog = page.locator("#vr-form-dialog.show")
        dialog.get_by_label("Inactivity threshold", exact=True).fill("30")
        assert (
            sign(
                page,
                "demo_admin",
                "Sign and save threshold",
                "Synthetic inactivity procedure",
                pin=PIN,
            )
            == 302
        )
        expect(page.get_by_text("30 days", exact=True).first).to_be_visible()
        expect(page.get_by_text("Synthetic inactivity procedure", exact=True)).to_be_visible()

    with browser_page() as page:
        sign_in(page, base, "demo_quality", SHARED_PASSWORD)
        expect(page).to_have_url(base + QUALITY)
        tabs = page.get_by_role("navigation", name="Section navigation")
        expect(tabs.get_by_role("link", name="Admin", exact=True)).to_have_count(0)
        queue = page.locator("#section-approvals .vr-queue").filter(
            has=page.get_by_role("link", name="Rehearsals", exact=True)
        )
        expect(queue.locator(".vr-queue-count")).to_have_text("1")
        queue.get_by_role("link", name="Rehearsals", exact=True).click()
        expect(page.locator(".vr-main tbody tr")).to_have_count(1)
        assert page.goto(base + ADMIN).status == 403
