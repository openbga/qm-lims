"""A reserve sample's custody, in Chromium: an analyst registers a storage location, finds the
reserve whose yearly examination is overdue, moves it, withdraws part of it for an investigation
and records evidence of deterioration, which holds it; once the hold is released and its
retention has run through, quality signs its disposal."""

import re
from datetime import date

import pytest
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
from stability.models import Hold, ReserveSample, add_months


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
def reserve(people):
    lot = make_lot(people, "SYN-RES-LOT-1")
    cabinet = services.record_location(
        actor=people["quality"],
        code="CAB-1",
        name="Reserve room, cabinet 1",
        condition="15–25 °C",
        reason="Synthetic register",
    )
    return services.record_reserve(
        actor=people["analyst"],
        lot=lot,
        identifier="RES-SYN-001",
        container_description="Full synthetic package",
        location=cabinet,
        quantity="25",
        test_quantity="10",
        quantity_unit="g",
        minimum_multiple="2",
        retained_on=add_months(timezone.localdate(), -13),
        reason="Synthetic reserve",
    )


@pytest.mark.django_db(transaction=True)
def test_a_reserve_is_moved_examined_held_and_disposed_of(live_server, people, reserve, artifacts):
    detail = live_server.url + reverse("stability:reserve_detail", args=[reserve.pk])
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

        def field(label):
            return labelled(page, label)

        def open_action(name, url_name):
            header = page.locator(".vr-main")
            link = header.get_by_role("link", name=name, exact=True)
            if not link.count():  # under More
                header.get_by_role("button", name="More", exact=True).click()
            header.get_by_role("link", name=name, exact=True).click()
            expect_form(page, live_server.url + reverse(url_name, args=[reserve.pk]))

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            # The analyst registers a refrigerator from the Storage tab.
            login(people["analyst"])
            page.goto(live_server.url + reverse("stability:overview"))
            expect(page.get_by_text("Reserve examinations due")).to_be_visible()
            page.get_by_role("link", name="Storage", exact=True).click()
            page.get_by_role("link", name="New storage location").first.click()
            field("Code").fill("FRIDGE-1")
            field("Name").fill("Reserve refrigerator 1")
            field("Storage condition").fill("2–8 °C")
            field("Reason").fill("New refrigerator for cold reserves")
            page.get_by_role("button", name="Record storage location", exact=True).click()
            expect(page.get_by_text("Storage location FRIDGE-1 recorded.")).to_be_visible()
            expect(page.get_by_text("No retained reserve sample is held here.")).to_be_visible()

            # The reserve list finds the reserve whose yearly examination is overdue.
            page.goto(live_server.url + reverse("stability:reserve_list"))
            pick(page.get_by_label("Status", exact=True), label="Visual examination due")
            page.get_by_role("button", name=re.compile("^(Filter|Apply|Search)")).first.click()
            row = page.get_by_role("row", name=re.compile("RES-SYN-001"))
            expect(row).to_contain_text("Overdue since")
            row.get_by_role("link", name="RES-SYN-001").click()
            expect(page).to_have_url(detail)
            expect(page.get_by_text("Visual examination overdue").first).to_be_visible()

            # Moved to the refrigerator.
            open_action("Move", "stability:reserve_move")
            pick(labelled(dialog, "Move to"), label="FRIDGE-1 · Reserve refrigerator 1 (2–8 °C)")
            labelled(dialog, "Reason for the move").fill("Labelling asks for 2–8 °C")
            dialog.get_by_role("button", name="Record move", exact=True).click()
            expect(page.get_by_text("Moved to FRIDGE-1.")).to_be_visible()

            # A withdrawal larger than what is left is refused; a part is taken.
            open_action("Withdraw", "stability:reserve_withdraw")
            labelled(dialog, "Quantity withdrawn").fill("26")
            pick(labelled(dialog, "Purpose"), label="An investigation")
            labelled(dialog, "Reason").fill("Retest under the investigation")
            dialog.get_by_role("button", name="Record withdrawal", exact=True).click()
            expect(dialog.get_by_text("Only 25 g is left")).to_be_visible()
            labelled(dialog, "Quantity withdrawn").fill("5")
            labelled(dialog, "Reference").fill("OOS-SYN-0042")
            dialog.get_by_role("button", name="Record withdrawal", exact=True).click()
            expect(page.get_by_text("Withdrawal recorded: 20 g left.")).to_be_visible()

            # The examination finds deterioration: an investigation hold is placed.
            open_action("Record examination", "stability:reserve_examine")
            dialog.get_by_label("Evidence of deterioration", exact=True).check()
            labelled(dialog, "Observations").fill("Tablets discoloured at the edges")
            dialog.get_by_role("button", name="Record examination", exact=True).click()
            expect(
                page.get_by_text(re.compile("Evidence of deterioration recorded"))
            ).to_be_visible()
            custody = page.locator("section", has=page.get_by_role("heading", name="Custody"))
            expect(custody).to_contain_text("FRIDGE-1")
            expect(custody).to_contain_text("OOS-SYN-0042")
            examinations = page.locator(
                "section", has=page.get_by_role("heading", name="Visual examinations")
            )
            expect(examinations).to_contain_text("Tablets discoloured at the edges")
            expect(page.locator(".vr-main")).to_contain_text("20 g")
            shots("reserve-custody")
            page.get_by_role("button", name="Sign out", exact=True).click()

            # Quality sees why disposal waits; then the hold is released and retention runs out.
            login(people["quality"])
            page.goto(detail)
            expect(
                page.get_by_text("Disposal waits for the retention obligations and holds below.")
            ).to_be_visible()

            def clear():
                hold = Hold.objects.get(reserve=reserve)
                services.release_hold(
                    actor=people["quality2"],
                    pin=PIN,
                    hold=hold,
                    expected_revision=hold.revision,
                    reason="Investigation concluded",
                )
                services.add_obligation(
                    actor=people["analyst"],
                    lot=reserve.lot,
                    reserve=reserve,
                    anchor_kind="expiry",
                    anchor_date=date(2020, 1, 1),
                    offset_months=12,
                    basis="Synthetic: expiry plus one year",
                    reason="Synthetic retention",
                )

            db_call(clear)
            page.goto(detail)
            page.get_by_role("link", name="Dispose of", exact=True).click()
            expect_form(
                page, live_server.url + reverse("stability:reserve_dispose", args=[reserve.pk])
            )
            labelled(dialog, "How it was disposed of").fill("Destroyed by incineration")
            labelled(dialog, "Reference").fill("DEST-SYN-7")
            labelled(dialog, "Reason for signing").fill("Retention has run through")
            labelled(dialog, "Signing username").fill("quality")
            labelled(dialog, "Signature PIN").fill(PIN)
            dialog.get_by_role("button", name="Sign disposal", exact=True).click()
            expect(page.get_by_text("Disposal signed.")).to_be_visible()
            expect(page.get_by_text(re.compile("was disposed of on")).first).to_be_visible()
            expect(page.get_by_role("link", name="Move", exact=True)).to_have_count(0)
            shots("reserve-disposed")

            done = db_call(lambda: ReserveSample.objects.get(pk=reserve.pk))
            assert done.state == ReserveSample.State.DISPOSED
            assert (
                db_call(
                    lambda: ElectronicSignature.objects.filter(
                        meaning="disposed",
                        object_type="stability.reservesample",
                        object_id=str(reserve.pk),
                    ).count()
                )
                == 1
            )
            assert errors == []
        finally:
            browser.close()
