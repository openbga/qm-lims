"""One external deadline shared by a lot and result, revised and cleared by quality."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from helpers import browser_page, expect_form, field, login, no_violations, ready_test, watch
from playwright.sync_api import expect

from quality.events import record_link
from tests.test_integrated_journey import assign_and_sample
from tests.test_integrated_journey import integrated as integrated  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def test_quality_tracks_a_shared_due_date_from_dashboard_to_history(
    live_server, integrated, artifacts
):
    today = timezone.localdate()
    earlier = (today - timedelta(days=1)).isoformat()
    people, lot = integrated["people"], integrated["lot"]
    test = ready_test(integrated, assign_and_sample(integrated))
    lot.refresh_from_db()
    actor = people["author"]
    number = "SYN-DUE-041"

    def link(subject):
        return record_link(
            actor=actor,
            subject=subject,
            expected_revision=subject.revision,
            kind="deviation",
            system="Synthetic register",
            number=number,
            reason="Review on the synthetic lot",
        )

    on_test, on_lot = link(test), link(lot)
    base = live_server.url
    lot_url = base + reverse("quality:lot_detail", args=[lot.pk])
    test_url = base + reverse("analytical:test_detail", args=[test.pk])
    dashboard = base + reverse("quality:quality_dashboard")
    due = base + reverse("quality:events_due")
    errors = []
    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, actor)
        panel = page.locator('section[aria-labelledby="quality-events-heading"]')
        dialog = page.locator("#vr-form-dialog.show")
        page.goto(lot_url)
        panel.get_by_role("link", name="Record due date").click()
        expect_form(page, base + reverse("quality:event_deadline", args=[on_lot.pk]))
        field(dialog, "Due date").fill(earlier)
        field(dialog, "Event revision").fill("A")
        field(dialog, "Reason for the due date").fill("Due date in the register")
        dialog.get_by_role("button", name="Record due date", exact=True).click()
        expect(panel).to_contain_text(earlier)
        page.goto(dashboard)
        page.get_by_role("link", name="Deviations and corrective actions due").click()
        expect(page).to_have_url(due)
        row = page.get_by_role("row").filter(has_text=number)
        expect(row).to_have_count(1)
        expect(row).to_contain_text(earlier)
        expect(row.get_by_role("link", name=str(test))).to_have_attribute(
            "href", reverse("analytical:test_detail", args=[test.pk]) + "#quality-events-heading"
        )
        page.set_viewport_size({"width": 390, "height": 844})
        expect(row.get_by_role("cell", name=earlier, exact=True)).to_be_in_viewport(ratio=1)
        row.get_by_role("link", name=number).click()
        expect_form(page, base + reverse("quality:event_deadline", args=[on_test.pk]))
        expect(field(dialog, "Due date")).to_have_value(earlier)
        field(dialog, "Due date").fill(today.isoformat())
        field(dialog, "Event revision").fill("B")
        field(dialog, "Reason for the due date").fill("Register revised")
        dialog.get_by_role("button", name="Record due date", exact=True).click()
        expect(page).to_have_url(test_url)
        expect(panel).to_contain_text(today.isoformat())
        panel.get_by_role("link", name="Clear due date").click()
        expect_form(page, base + reverse("quality:event_deadline_clear", args=[on_test.pk]))
        field(dialog, "Reason for clearing").fill("Resolved in the register")
        dialog.get_by_role("button", name="Clear due date", exact=True).click()
        expect(panel).to_contain_text("Cleared")
        expect(panel.get_by_role("link", name="Clear due date")).to_have_count(0)
        page.get_by_text("Quality event due date history", exact=True).click()
        history = page.locator('details[aria-labelledby="quality-event-deadlines-heading"]')
        expect(history).to_contain_text("Due date in the register")
        expect(history).to_contain_text("Register revised")
        expect(history).to_contain_text("Resolved in the register")
        for theme in ("light", "dark"):
            page.evaluate(f"document.documentElement.setAttribute('data-bs-theme', '{theme}')")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            history.screenshot(path=str(artifacts / f"event-dates-phone-{theme}.png"))
        page.goto(due)
        expect(row).to_have_count(0)
        expect(page.get_by_text("No linked deviation or corrective action is due.")).to_be_visible()
        no_violations(page, errors)
