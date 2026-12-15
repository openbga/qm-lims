"""Follow an external event from a signed test to its lot and keep the corrected link history."""

import pytest
from django.urls import reverse
from helpers import (
    browser_page,
    expect_form,
    field,
    login,
    no_violations,
    pick,
    ready_test,
    watch,
)
from playwright.sync_api import expect

from quality.events import record_link
from tests.test_integrated_journey import assign_and_sample
from tests.test_integrated_journey import integrated as integrated  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def test_quality_links_corrects_finds_and_withdraws_an_event(live_server, integrated, artifacts):
    people = integrated["people"]
    lot = integrated["lot"]
    test = ready_test(integrated, assign_and_sample(integrated))
    base = live_server.url
    lot_url = base + reverse("quality:lot_detail", args=[lot.pk])
    test_url = base + reverse("analytical:test_detail", args=[test.pk])
    errors = []
    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, people["author"])
        panel = page.locator('section[aria-labelledby="quality-events-heading"]')
        dialog = page.locator("#vr-form-dialog.show")

        def link(origin, name, number):
            page.goto(origin)
            panel.get_by_role("link", name="Link quality event", exact=True).click()
            expect_form(
                page,
                base
                + reverse(f"quality:{name}_event_new", args=[lot.pk if name == "lot" else test.pk]),
            )
            pick(field(dialog, "Event type"), label="Complaint")
            field(dialog, "Quality system").fill("Synthetic quality system")
            field(dialog, "Event number").fill(number)
            field(dialog, "Event revision").fill("A")
            field(dialog, "Link").fill("https://quality.example.invalid/reference")
            field(dialog, "Reason for linking").fill("Material named in the synthetic complaint")
            dialog.get_by_role("button", name="Link quality event", exact=True).click()
            expect(panel.get_by_role("link", name=number, exact=True)).to_have_attribute(
                "rel", "noopener noreferrer"
            )
            expect(page).to_have_url(origin)

        link(lot_url, "lot", "SYN-C-100")
        link(test_url, "test", "SYN-C-101")
        panel.get_by_role("link", name="Correct quality event link").click()
        expect(field(dialog, "Event number")).to_have_value("SYN-C-101")
        field(dialog, "Event number").fill("SYN-C-102")
        field(dialog, "Reason for correction").fill("Transcription error")
        correct = dialog.get_by_role("button", name="Correct quality event link", exact=True)
        address = "https://quality.example.invalid/complaints/" + "x" * 450
        field(dialog, "Link").fill(address)
        correct.click()
        expect(panel.get_by_role("link", name="SYN-C-102", exact=True)).to_have_attribute(
            "href", address
        )
        expect(panel).to_contain_text("SYN-C-102")
        expect(panel).not_to_contain_text("SYN-C-101")
        page.goto(base + reverse("quality:lot_list"))
        field(page, "Find lot").fill("syn-c-102")
        page.get_by_role("button", name="Apply", exact=True).click()
        page.get_by_role("link", name=lot.number, exact=True).click()
        expect(page).to_have_url(lot_url)
        expect(panel).to_contain_text("SYN-C-100")
        expect(panel).to_contain_text("SYN-C-102")
        expect(panel).to_contain_text(test.reportable_with_unit)
        panel.get_by_role("link", name=str(test), exact=True).click()
        expect(page).to_have_url(test_url)
        page.set_viewport_size({"width": 390, "height": 844})
        for theme in ("light", "dark"):
            page.evaluate(f"document.documentElement.setAttribute('data-bs-theme', '{theme}')")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            panel.screenshot(path=str(artifacts / f"quality-event-phone-{theme}.png"))
        panel.get_by_role("link", name="Withdraw quality event link").click()
        field(dialog, "Reason for withdrawal").fill("The complaint names only the lot")
        dialog.get_by_role("button", name="Withdraw quality event link", exact=True).click()
        expect(panel).to_contain_text("No quality events linked")
        page.get_by_text("Quality event link history", exact=True).click()
        history = page.locator('details[aria-labelledby="quality-event-history-heading"]')
        expect(history).to_contain_text("SYN-C-101")
        expect(history).to_contain_text("SYN-C-102")
        expect(history).to_contain_text("The complaint names only the lot")
        expect(history).to_contain_text(address)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        no_violations(page, errors)

    with browser_page() as page:
        login(page, live_server, people["reviewer"])
        page.goto(lot_url)
        panel = page.locator('section[aria-labelledby="quality-events-heading"]')
        expect(panel).to_contain_text("SYN-C-100")
        expect(panel).not_to_contain_text("SYN-C-102")
        expect(panel.get_by_role("link", name="Link quality event")).to_have_count(0)
        expect(panel.get_by_role("link", name="Correct quality event link")).to_have_count(0)


def test_correction_refuses_an_invalid_address_and_keeps_the_proposed_number(
    live_server, integrated
):
    actor = integrated["people"]["author"]
    lot = integrated["lot"]
    row = record_link(
        actor=actor,
        subject=lot,
        expected_revision=lot.revision,
        kind="deviation",
        system="Synthetic quality system",
        number="SYN-D-10",
        reason="Synthetic deviation",
    )
    lot_url = live_server.url + reverse("quality:lot_detail", args=[lot.pk])
    action = live_server.url + reverse("quality:event_correct", args=[row.pk])
    errors = []
    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, actor)
        page.goto(lot_url)
        page.get_by_role("link", name="Correct quality event link").click()
        expect_form(page, action)
        dialog = page.locator("#vr-form-dialog.show")
        field(dialog, "Event number").fill("SYN-D-11")
        field(dialog, "Link").fill("ftp://quality.example.invalid/obsolete")
        field(dialog, "Reason for correction").fill("Transcription error")
        with page.expect_response(
            lambda response: response.url == action and response.request.method == "POST"
        ) as submission:
            dialog.get_by_role("button", name="Correct quality event link", exact=True).click()
        assert submission.value.status == 422
        expect(dialog).to_contain_text("Give an address that starts with https:// or http://.")
        expect(field(dialog, "Event number")).to_have_value("SYN-D-11")
        expect(field(dialog, "Reason for correction")).to_have_value("Transcription error")
        assert page.evaluate("window.vrViolations") == []
        # Chromium reports the refused POST itself as a console error.
        assert len(errors) == 1 and "server responded with a status of 422" in errors[0]
        page.get_by_role("button", name="Close form", exact=True).click()
        page.reload()
        panel = page.locator('section[aria-labelledby="quality-events-heading"]')
        expect(panel).to_contain_text("SYN-D-10")
        expect(panel).not_to_contain_text("SYN-D-11")
