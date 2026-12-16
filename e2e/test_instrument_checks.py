"""A signed instrument check, its reminder, a balance reading and a failed correction."""

import pytest
from django.urls import reverse
from helpers import browser_page, field, login, pick, sign
from playwright.sync_api import expect
from test_instrument_reading_journey import SIMULATED_PORT

from laboratory.models import CheckReading, InstrumentCheck
from laboratory.tests.conftest import people as people  # noqa: F401
from laboratory.tests.helpers import PASSWORD, PIN, make_equipment
from tests.test_instrument_readings import connect


@pytest.mark.django_db(transaction=True)
def test_check_approval_and_reading(live_server, people, artifacts):
    item = make_equipment(people, "SYN-BAL-A")
    connect(people["quality"], item)
    detail = live_server.url + reverse("laboratory:equipment_detail", args=[item.pk])

    with browser_page() as page:
        page.add_init_script(SIMULATED_PORT)
        login(page, live_server, people["quality"], PASSWORD)
        page.goto(live_server.url + reverse("laboratory:check_plan_new", args=[item.pk]))
        field(page, "Block use when the check is missing").check()
        field(page, "Reason").fill("Synthetic daily check")
        field(page, "Reference").fill("SYN-WEIGHT")
        field(page, "Expected value").fill("100.000")
        field(page, "Tolerance").fill("0.010")
        pick(field(page, "Unit"), "g")
        page.get_by_role("button", name="Save draft").click()
        expect(page).to_have_url(detail)
        expect(page.get_by_role("link", name="Approve check version")).to_have_count(0)
        page.get_by_role("button", name="Sign out", exact=True).click()

        login(page, live_server, people["quality2"], PASSWORD)
        page.goto(detail)
        page.get_by_role("link", name="Approve check version", exact=True).click()
        shown = page.locator("#vr-form-dialog.show")
        expect(shown.get_by_text("SYN-WEIGHT · 100.000 ± 0.010 g")).to_be_visible()
        assert (
            sign(page, people["quality2"].username, "Sign and approve", "Limits reviewed", PIN)
            == 302
        )
        expect(page.get_by_text("Instrument check approved.")).to_be_visible()
        page.get_by_role("button", name="Sign out", exact=True).click()

        login(page, live_server, people["analyst"], PASSWORD)
        page.get_by_role("link", name="Instrument checks due today or overdue").click()
        page.get_by_role("link", name="SYN-BAL-A").click()
        expect(page).to_have_url(detail)
        expect(page.get_by_text("A passing check is required before use.")).to_be_visible()
        page.get_by_role("link", name="Record check", exact=True).click()
        field(shown, "Reference used").fill("SYN-WEIGHT-1")
        page.evaluate("window.__weight = 'S S   100.010 g'")
        shown.get_by_role("button", name="Read from SYN-BAL-A").click()
        expect(field(shown, "Reading")).to_have_value("100.010")
        page.screenshot(path=str(artifacts / "check-reading.png"), full_page=True)
        shown.get_by_role("button", name="Record check", exact=True).click()
        expect(page.get_by_text("Instrument check passed.")).to_be_visible()
        page.get_by_role("link", name="Correct check", exact=True).click()
        field(shown, "Reading").fill("100.01000001")
        field(shown, "Reason for correction").fill("Original reference was incorrect")
        shown.get_by_role("button", name="Correct check", exact=True).click()
        expect(
            page.get_by_text("Instrument check failed. The equipment is out of service.")
        ).to_be_visible()
        expect(page.get_by_text("Original reference was incorrect").first).to_be_visible()
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.screenshot(path=str(artifacts / "check-failure.png"), full_page=True)

    original, correction = InstrumentCheck.objects.order_by("pk")
    assert original.passed and CheckReading.objects.get().entry == original
    assert correction.corrects == original and not correction.passed
