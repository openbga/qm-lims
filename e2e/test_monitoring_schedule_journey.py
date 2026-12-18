"""Monitoring routes and schedules, in Chromium: quality puts two points on a route in the order
they are sampled and gives one a daily schedule; an analyst logs the route's samples in one go,
which meets the schedule's period; the reminders list a missed sample of another schedule, and
the analyst records why it was not taken."""

import re
from datetime import timedelta

import pytest
from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from monitoring.models import Missed, Route, Sample, Schedule
from monitoring.tests.conftest import PASSWORD, make_people, make_point


@pytest.mark.django_db(transaction=True)
def test_a_route_is_sampled_on_schedule_and_a_missed_sample_explained(
    live_server, django_user_model, artifacts
):
    people = make_people(django_user_model)
    first, _ = make_point(people, code="SYN-EM-01")
    second, _ = make_point(people, code="SYN-EM-02")
    third, _ = make_point(people, code="SYN-EM-03")
    # A schedule of a point off the route that started two days ago: two samples missed.
    missed = Schedule.objects.create(
        point=third,
        occupancy="at_rest",
        every=1,
        unit="day",
        starts_on=timezone.localdate() - timedelta(days=2),
        basis="Synthetic sampling plan",
        created_by=people["author"],
    )
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))

        def goto(name, *args):
            page.goto(live_server.url + reverse(name, args=args))

        def login(person):
            goto("login")
            page.get_by_label(re.compile(r"^Username\b")).fill(person.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))

        def sign_out():
            page.get_by_role("button", name="Sign out", exact=True).click()

        def field(label):
            return labelled(page, label)

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            # Quality creates the route from the Routes tab and adds its points.
            login(people["author"])
            page.get_by_role("link", name="Monitoring", exact=True).click()
            page.get_by_role("link", name="Routes", exact=True).click()
            page.get_by_role("link", name="New route").first.click()
            field("Code").fill("SYN-R-01")
            field("Name").fill("Synthetic grade B round")
            field("Reason").fill("Synthetic sampling plan")
            page.get_by_role("button", name="Create route", exact=True).click()
            expect(page.get_by_text("Route SYN-R-01 created.")).to_be_visible()
            route_url = page.url
            for point in (first, second):
                page.get_by_role("link", name="Add point", exact=True).click()
                pick(field("Point"), label=f"{point.code} · {point.name} · {point.area}")
                field("Reason for change").fill("Synthetic route")
                page.get_by_role("button", name="Add point", exact=True).click()
                expect(page.get_by_text(f"{point.code} added to SYN-R-01.")).to_be_visible()
            # Sample the second point first.
            page.get_by_role("link", name="Change order", exact=True).click()
            field(f"{second.code} · {second.name}").fill("1")
            field("Reason for change").fill("Synthetic: cleanest point first")
            page.get_by_role("button", name="Change order", exact=True).click()
            expect(page.get_by_text("New order of SYN-R-01 saved.")).to_be_visible()
            rows = page.locator("table tbody tr")
            expect(rows.nth(0)).to_contain_text(second.code)
            expect(rows.nth(1)).to_contain_text(first.code)

            # Quality gives the first point a daily schedule in operation.
            goto("monitoring:point_detail", first.pk)
            page.locator(".vr-page-actions").get_by_role("button", name="More").click()
            page.get_by_role("link", name="New schedule", exact=True).click()
            expect(field("Every")).to_have_value("1")
            pick(field("Unit"), label="Days")
            field("Basis of the frequency").fill("Synthetic sampling plan SP-01, table 2")
            field("Reason").fill("Synthetic monitoring programme")
            page.get_by_role("button", name="Create schedule", exact=True).click()
            expect(page.get_by_text(re.compile(r"SCH-\d+ created: every day\."))).to_be_visible()
            schedule_url = page.url
            expect(page.get_by_text("Sample due").first).to_be_visible()
            sign_out()

            # The analyst logs the route's samples: the point due is ticked for them.
            login(people["analyst"])
            page.goto(route_url)
            expect(page.get_by_text("1 point of this route with a sample due now.")).to_be_visible()
            shots("monitoring-route")
            page.get_by_role("link", name="Log samples", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog.get_by_label("In operation")).to_be_checked()
            sampled = dialog.get_by_label("Sampled")
            expect(sampled.nth(0)).not_to_be_checked()  # the second point: nothing due
            expect(sampled.nth(1)).to_be_checked()
            # Whole minutes: the next one, so the limits approved moments ago are in force.
            taken = timezone.localtime() + timedelta(minutes=1)
            field(f"Taken ({settings.TIME_ZONE})").fill(taken.strftime("%Y-%m-%d %H:%M"))
            page.get_by_role("button", name="Log samples", exact=True).click()
            expect(
                page.get_by_text(re.compile(r"1 sample logged on SYN-R-01: MS-\d+\."))
            ).to_be_visible()
            page.goto(schedule_url)
            expect(page.locator(".vr-page-meta").get_by_text("Sampled")).to_be_visible()

            # The reminders list the missed samples of the other schedule until explained.
            goto("planning:reminders")
            pick(field("Kind"), label="Monitoring samples")
            expect(page.get_by_text("Missed, no reason recorded").first).to_be_visible()
            page.get_by_role("link", name=f"{third.code} · {missed.identifier}").first.click()
            expect(page.get_by_text("2 samples missed").first).to_be_visible()
            page.get_by_role("link", name="Record why missed", exact=True).first.click()
            dialog = page.get_by_role("dialog")
            for box in dialog.get_by_role("checkbox").all():
                box.check()
            field("Why it was not taken").fill("Synthetic: no production in the room those days")
            field("Quality-system reference").fill("DEV-SYN-7")
            page.get_by_role("button", name="Record why missed", exact=True).click()
            expect(page.get_by_text("Reason recorded for 2 missed samples.")).to_be_visible()
            expect(page.get_by_text("Missed, reason recorded").first).to_be_visible()
            shots("monitoring-schedule")
            sign_out()
        finally:
            browser.close()

    assert not errors, errors
    route = Route.objects.get(code="SYN-R-01")
    assert [s.point.code for s in route.stops.order_by("position")] == ["SYN-EM-02", "SYN-EM-01"]
    assert Sample.objects.get().point == first
    assert Missed.objects.filter(schedule=missed, quality_reference="DEV-SYN-7").count() == 2
