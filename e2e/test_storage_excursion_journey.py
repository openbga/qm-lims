"""A storage excursion, in Chromium: an analyst records that a refrigerator went outside its
condition while it was still going on, sees the reserve sample held there, and records its end;
the analyst cannot review it; a quality person who recorded neither concludes it with a
signature that freezes the records found (synthetic data only)."""

import re
from datetime import timedelta

import pytest
from django.conf import settings
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, db_call, expect_form, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from core.models import ElectronicSignature
from core.services import set_pin
from laboratory.tests.helpers import PASSWORD, PIN, ROLES, make_lot
from stability import services
from stability.models import StorageExcursion

TZ = settings.TIME_ZONE


@pytest.fixture
def people(django_user_model):
    users = {}
    for name, roles in ROLES.items():
        user = django_user_model.objects.create_user(name, password=PASSWORD)
        user.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        if name not in ("auditor", "admin"):
            set_pin(actor=user, pin=PIN, password=PASSWORD)
        users[name] = user
    return users


@pytest.fixture
def fridge(people):
    location = services.record_location(
        actor=people["quality"],
        code="FRIDGE-1",
        name="Reserve refrigerator 1",
        condition="2–8 °C",
        reason="Synthetic register",
    )
    services.record_reserve(
        actor=people["analyst"],
        lot=make_lot(people, "SYN-EXC-LOT-1"),
        identifier="RES-SYN-EXC-1",
        container_description="Full synthetic package",
        location=location,
        quantity="25",
        test_quantity="10",
        quantity_unit="g",
        minimum_multiple="2",
        retained_on=timezone.localdate() - timedelta(days=30),
        reason="Synthetic reserve",
    )
    return location


@pytest.mark.django_db(transaction=True)
def test_an_excursion_is_recorded_ended_and_concluded(live_server, people, fridge, artifacts):
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))
        dialog = page.locator("#vr-form-dialog.show")

        def login(person):
            page.goto(live_server.url + reverse("login"))
            page.get_by_label(re.compile(r"^Username\b")).fill(person.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))

        def sign_out():
            page.get_by_role("button", name="Sign out", exact=True).click()

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            # The analyst opens the refrigerator from the Storage tab and records the excursion.
            login(people["analyst"])
            page.goto(live_server.url + reverse("stability:overview"))
            page.get_by_role("link", name="Storage", exact=True).click()
            page.get_by_role("link", name="FRIDGE-1", exact=True).click()
            expect(page.get_by_text("No excursion is recorded at this location.")).to_be_visible()
            page.get_by_role("link", name="Record excursion", exact=True).click()
            expect_form(page, live_server.url + reverse("stability:excursion_new"))
            began = timezone.localtime() - timedelta(hours=2)
            labelled(dialog, f"Began ({TZ})").fill(began.strftime("%Y-%m-%d %H:%M"))
            pick(labelled(dialog, "What went outside"), label="Temperature")
            labelled(dialog, "What happened").fill("Door alarm; the refrigerator warmed")
            labelled(dialog, "Monitoring system").fill("Synthetic logger DL-07")
            labelled(dialog, "Evidence reference").fill("ALARM-SYN-0042")
            dialog.get_by_role("button", name="Record excursion", exact=True).click()
            # The reading is required for a temperature.
            expect(dialog.get_by_text("Enter the most extreme reading.")).to_be_visible()
            labelled(dialog, "Most extreme reading").fill("12.5")
            dialog.get_by_role("button", name="Record excursion", exact=True).click()
            expect(
                page.get_by_text(re.compile(r"EXC-\d+ recorded; it awaits review\."))
            ).to_be_visible()
            excursion = db_call(lambda: StorageExcursion.objects.get())
            detail = live_server.url + reverse("stability:excursion_detail", args=[excursion.pk])
            expect(page).to_have_url(detail)
            main = page.locator(".vr-main")
            expect(main.get_by_text("Still going on").first).to_be_visible()
            expect(main).to_contain_text("12.5 °C")
            held = page.locator(
                "section", has=page.get_by_role("heading", name="Reserve samples held")
            )
            expect(held).to_contain_text("RES-SYN-EXC-1")
            # The analyst records the end, and is not offered the review.
            page.get_by_role("link", name="Record end", exact=True).click()
            expect_form(
                page, live_server.url + reverse("stability:excursion_end", args=[excursion.pk])
            )
            ended = timezone.localtime() - timedelta(minutes=10)
            labelled(dialog, f"Ended ({TZ})").fill(ended.strftime("%Y-%m-%d %H:%M"))
            labelled(dialog, "How the end is known").fill("The logger shows 2–8 °C again")
            dialog.get_by_role("button", name="Record end", exact=True).click()
            expect(page.get_by_text(f"End of {excursion.identifier} recorded.")).to_be_visible()
            expect(page.get_by_role("link", name="Conclude")).to_have_count(0)
            shots("storage-excursion-awaiting")
            sign_out()

            # A quality person who recorded neither concludes it with a signature.
            login(people["quality"])
            page.goto(live_server.url + reverse("stability:excursion_list"))
            row = page.get_by_role("row", name=re.compile(excursion.identifier))
            expect(row).to_contain_text("Awaiting review")
            row.get_by_role("link", name=excursion.identifier).click()
            expect(page).to_have_url(detail)
            page.get_by_role("link", name="Conclude", exact=True).click()
            expect_form(
                page,
                live_server.url + reverse("stability:excursion_conclude", args=[excursion.pk]),
            )
            expect(dialog).to_contain_text("1 reserve sample(s)")
            dialog.get_by_label("No effect on what was stored", exact=True).check()
            labelled(dialog, "Reason for the conclusion").fill(
                "12.5 °C for under two hours; the labelling allows it"
            )
            labelled(dialog, "Signing username").fill("quality")
            labelled(dialog, "Signature PIN").fill(PIN)
            dialog.get_by_role("button", name="Sign conclusion", exact=True).click()
            expect(page.get_by_text(f"{excursion.identifier} concluded.")).to_be_visible()
            expect(page.locator(".vr-main").get_by_text("No effect").first).to_be_visible()
            expect(held).to_contain_text("As frozen with the conclusion.")
            shots("storage-excursion-concluded")
        finally:
            browser.close()

    signature = ElectronicSignature.objects.get(meaning="excursion_reviewed")
    assert signature.signer == people["quality"]
    excursion = StorageExcursion.objects.get()
    assert excursion.state == "concluded"
    assert excursion.evidence["reserves"][0]["reserve"] == "RES-SYN-EXC-1"
    assert errors == []
