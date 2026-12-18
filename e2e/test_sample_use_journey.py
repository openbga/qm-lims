"""The quantity of sample a test used, in Chromium: on an open test of a received lot sample, an
analyst records the portion it took from an aliquot, is refused one larger than what is left of
the aliquot, records a portion taken from the sample itself and withdraws it as recorded in
error; the aliquot and the sample show what is left and which tests used them."""

import re
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, db_call, expect_form, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from analytical import services as analytical
from analytical.models import SampleUse, SampleUseWithdrawal
from catalog.tests.factories import (
    PASSWORD,
    approve,
    approved_rules,
    approved_specification,
    material,
    person,
)
from quality.services import receive_lot
from sampling import aliquots, receipts
from sampling import services as sampling
from sampling.tests.test_services import plan_revision
from stability import services as stability
from tests.receipts import on_site_receipt


@pytest.fixture
def world(db):
    people = {
        "author": person("qa-author", "quality"),
        "quality": person("qa-approver", "quality"),
        "analyst": person("analyst-portions", "analyst"),
    }
    mat = material(people["author"])
    approved_specification(people["author"], people["quality"], mat)
    approve(plan_revision(people["author"], mat), people["quality"])
    lot = receive_lot(
        actor=people["analyst"],
        number="SYN-USE-LOT-1",
        material=mat.name,
        rules=approved_rules(people["author"]),
        reason="Synthetic receipt",
        receipt=on_site_receipt(),
    )
    sampling.assign_requirements(
        actor=people["analyst"], lot=lot, material=mat, stage="incoming", reason="Assign"
    )
    record = sampling.record_sampling(
        actor=people["analyst"],
        lot=lot,
        reference="SYN-USE-S1",
        sampled_at=timezone.now() - timedelta(hours=1),
        containers_total=4,
        containers_sampled=3,
        container_ids="C1, C2, C3",
        quantity=Decimal("60"),
        quantity_unit="g",
        location="Sampling booth 1",
        reason="Routine incoming sampling",
    )
    fridge = stability.record_location(
        actor=people["author"],
        code="FRIDGE-QC-1",
        name="QC sample refrigerator 1",
        condition="2–8 °C",
        reason="Register",
    )
    receipts.record_receipt(
        actor=people["analyst"],
        sample=record.sample,
        received_at=timezone.now() - timedelta(minutes=30),
        quantity=Decimal("58.5"),
        identity_ok=True,
        container_ok=True,
        quantity_ok=True,
        condition="kept",
        location=fridge,
    )
    aliquot = aliquots.take_aliquot(
        actor=people["analyst"],
        sample=record.sample,
        quantity=Decimal("10"),
        quantity_unit="g",
        taken_at=timezone.now() - timedelta(minutes=20),
        purpose="Assay preparations",
        location=fridge,
    )
    created, holds = analytical.assign_tests(
        actor=people["analyst"], sample=record.sample, reason="Required tests"
    )
    assert created and not holds
    return {"people": people, "sample": record.sample, "aliquot": aliquot, "test": created[0]}


@pytest.mark.django_db(transaction=True)
def test_an_analyst_records_the_sample_a_test_used(live_server, world, artifacts):
    people, taken, aliquot, test = (
        world["people"],
        world["sample"],
        world["aliquot"],
        world["test"],
    )
    detail = live_server.url + reverse("analytical:test_detail", args=[test.pk])
    new = live_server.url + reverse("analytical:sample_use_new", args=[test.pk])
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))
        dialog = page.locator("#vr-form-dialog.show")
        main = page.locator(".vr-main")
        panel = page.locator("section", has=page.get_by_role("heading", name="Sample used"))

        def login(user):
            page.goto(live_server.url + reverse("login"))
            page.get_by_label(re.compile(r"^Username\b")).fill(user.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        def record(source, quantity, note):
            page.goto(detail)
            panel.get_by_role("link", name="Record sample used").click()
            expect_form(page, new)
            pick(labelled(dialog, "Taken from"), label=source)
            labelled(dialog, "Quantity used").fill(quantity)
            labelled(dialog, "Note").fill(note)
            dialog.get_by_role("button", name="Record sample used", exact=True).click()

        try:
            login(people["analyst"])
            page.goto(detail)
            expect(panel).to_contain_text("No quantity recorded")
            expect(panel).to_contain_text("SYN-USE-S1 48.5 g")

            # A portion larger than what is left of the aliquot is refused, with what is left.
            record("Aliquot SYN-USE-S1-A1 · 10 g left", "12", "Weighed for preparation 1")
            expect(dialog.get_by_text("Only 10 g is left of SYN-USE-S1-A1.")).to_be_visible()
            page.screenshot(path=str(artifacts / "sample-use-refused.png"), full_page=True)

            record("Aliquot SYN-USE-S1-A1 · 10 g left", "2.5", "Weighed for preparation 1")
            expect(
                page.get_by_text(f"2.5 g of SYN-USE-S1-A1 recorded as used by {test.label}.")
            ).to_be_visible()
            expect(page).to_have_url(detail)
            expect(panel).to_contain_text("SYN-USE-S1-A1")
            expect(panel).to_contain_text("Weighed for preparation 1")
            expect(panel).to_contain_text("SYN-USE-S1-A1 7.5 g")

            # A portion recorded against the sample by mistake is withdrawn with a reason.
            record("Sample SYN-USE-S1 · 48.5 g left", "1", "Recorded against the sample")
            expect(panel).to_contain_text("SYN-USE-S1 47.5 g")
            used = db_call(lambda: SampleUse.objects.get(aliquot__isnull=True))
            panel.get_by_role("link", name="Withdraw 1 g of SYN-USE-S1", exact=True).click()
            expect_form(
                page,
                live_server.url + reverse("analytical:sample_use_withdraw", args=[used.pk]),
            )
            labelled(dialog, "Reason").fill("It came from the aliquot, already recorded")
            dialog.get_by_role("button", name="Withdraw", exact=True).click()
            expect(page).to_have_url(detail)
            expect(panel).to_contain_text("Withdrawn")
            expect(panel).to_contain_text("SYN-USE-S1 48.5 g")
            shots("sample-use-test")

            # The aliquot shows what is left of it and the test that used it.
            page.goto(live_server.url + reverse("sampling:aliquot_detail", args=[aliquot.pk]))
            used_by = page.locator("section", has=page.get_by_role("heading", name="Used by tests"))
            expect(used_by).to_contain_text(test.label)
            assert "7.5 g" in page.content()
            shots("sample-use-aliquot")

            # The sample lists every use, the withdrawn one marked.
            page.goto(live_server.url + reverse("sampling:sample_detail", args=[taken.pk]))
            used_by = page.locator("section", has=page.get_by_role("heading", name="Used by tests"))
            expect(used_by).to_contain_text("Withdrawn")
            assert "Left after aliquots and tests" in page.content()
            expect(main).to_contain_text("48.5 g")

            assert db_call(lambda: SampleUse.objects.count()) == 2
            assert db_call(lambda: SampleUseWithdrawal.objects.count()) == 1
            assert errors == []
        finally:
            browser.close()
