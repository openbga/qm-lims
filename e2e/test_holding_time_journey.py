"""Sample holding times through the pages in Chromium: the analyst records that testing started
within the holding time, a test started late is held from review, quality accepts the late
start with a signature, the reviewer signs the review, and the reminders and the work list show
the deadline. Uses the production adapters (tests/test_holding_times_integrated.py)."""

from pathlib import Path

import pytest
from django.urls import reverse
from helpers import browser_page, db_call, expect_form, login, sign
from playwright.sync_api import expect

from analytical.models import AnalyticalTest, LateStartAcceptance
from core.models import ElectronicSignature
from tests.test_holding_times_integrated import REASON, observe, submit
from tests.test_holding_times_integrated import world as ht_world  # noqa: F401  (shared fixture)

PHONE = {"width": 390, "height": 844}


@pytest.mark.django_db(transaction=True)
def test_the_holding_time_is_followed_from_the_start_to_the_review(
    live_server,
    ht_world,  # noqa: F811
    artifacts,
):
    late, current = ht_world["late"], ht_world["fresh"]
    people = ht_world["people"]
    base = live_server.url
    late_url = base + reverse("analytical:test_detail", args=[late.pk])
    current_url = base + reverse("analytical:test_detail", args=[current.pk])
    accept_url = base + reverse("analytical:test_late_start", args=[late.pk])
    shots = Path(artifacts) / "holding-time"
    shots.mkdir(parents=True, exist_ok=True)
    errors = []

    with browser_page() as page:
        page.on("pageerror", lambda error: errors.append(str(error)))

        # The analyst sees both deadlines on the reminders and the work list.
        login(page, live_server, people["analyst"])
        page.goto(base + reverse("planning:reminders") + "?kind=holding&within=7")
        expect(page.get_by_text("Holding time ended").first).to_be_visible()
        expect(page.get_by_text("Start by").first).to_be_visible()
        page.goto(base + reverse("planning:work_list"))
        expect(page.get_by_text("Holding time ended").first).to_be_visible()

        # Within the holding time: testing is recorded as started.
        page.goto(current_url)
        aside = page.get_by_text("Sample holding time", exact=True).first
        expect(aside).to_be_visible()
        expect(page.get_by_text("held at 2-8 °C, protected from light").first).to_be_visible()
        page.get_by_role("button", name="Record testing started", exact=True).click()
        expect(page).to_have_url(current_url)
        expect(page.get_by_text("Started within the holding time").first).to_be_visible()
        expect(page.get_by_role("button", name="Record testing started")).to_have_count(0)

        # Past the holding time: the page says so before any start.
        page.goto(late_url)
        expect(page.get_by_text("testing has not started").first).to_be_visible()
        page.screenshot(path=str(shots / "deadline-passed-desktop.png"), full_page=True)
        db_call(lambda: observe(ht_world, late, "100.1"))
        db_call(lambda: submit(ht_world, late))
        page.reload()
        notice = page.get_by_role("status").filter(has_text="accepts the late start")
        expect(notice).to_be_visible()
        # The analyst who recorded the data is offered no acceptance and cannot open it.
        expect(page.get_by_role("link", name="Accept late start")).to_have_count(0)
        page.get_by_role("button", name="Sign out", exact=True).click()

        # The reviewer is told why the review waits.
        login(page, live_server, people["reviewer"])
        page.goto(late_url)
        expect(page.locator('[data-refused="review"]')).to_contain_text("accepts the late start")
        page.get_by_role("button", name="Sign out", exact=True).click()

        # Quality accepts the late start with a signature, in the form dialog.
        login(page, live_server, people["quality2"])
        page.goto(late_url)
        page.get_by_role("link", name="Accept late start", exact=True).click()
        expect_form(page, accept_url)
        expect(page.get_by_text("Late by").first).to_be_visible()
        page.screenshot(path=str(shots / "accept-desktop.png"), full_page=True)
        assert sign(page, "ht_quality2", "Sign: accept the late start", REASON) == 302
        expect(page).to_have_url(late_url)
        expect(page.get_by_text("accepted by quality").first).to_be_visible()
        expect(page.get_by_text("HS-SYN-01").first).to_be_visible()
        page.set_viewport_size(PHONE)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=str(shots / "accepted-phone.png"), full_page=True)
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.get_by_role("button", name="Sign out", exact=True).click()

        # The review is offered and signed.
        login(page, live_server, people["reviewer"])
        page.goto(late_url)
        page.get_by_role("link", name="Sign review", exact=True).click()
        assert sign(page, "ht_reviewer", "Sign and review", "Raw data checked") == 302
        expect(page).to_have_url(late_url)

    assert not errors, errors
    assert db_call(lambda: AnalyticalTest.objects.get(pk=late.pk).state) == "reviewed"
    assert db_call(lambda: LateStartAcceptance.objects.get(test_id=late.pk).reason) == REASON
    assert (
        db_call(
            lambda: ElectronicSignature.objects.filter(
                object_type="analytical.analyticaltest",
                object_id=str(late.pk),
                meaning="late_start_accepted",
            ).count()
        )
        == 1
    )
