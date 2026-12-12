"""A lot sample's receipt in the laboratory, in Chromium: an analyst records the receipt of a
sample whose cap came loose, and the sample takes no tests while it waits; a quality person who
neither sampled nor received it accepts it with a signature; the analyst moves it to another
storage location."""

import re
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, db_call, expect_form, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from catalog.tests.factories import (
    PASSWORD,
    PIN,
    approve,
    approved_rules,
    approved_specification,
    material,
    person,
)
from core.models import ElectronicSignature
from quality.services import receive_lot
from sampling import services as sampling
from sampling.models import SampleCustody, SampleReceipt
from sampling.tests.test_services import plan_revision
from stability import services as stability
from tests.receipts import on_site_receipt


@pytest.fixture
def world(db):
    people = {
        "author": person("qa-author", "quality"),
        "quality": person("qa-assessor", "quality"),
        "analyst": person("analyst-receiver", "analyst"),
    }
    mat = material(people["author"])
    approved_specification(people["author"], people["quality"], mat)
    approve(plan_revision(people["author"], mat), people["quality"])
    lot = receive_lot(
        actor=people["analyst"],
        number="SYN-REC-LOT-1",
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
        reference="SYN-REC-S1",
        sampled_at=timezone.now() - timedelta(hours=1),
        containers_total=4,
        containers_sampled=3,
        container_ids="C1, C2, C3",
        quantity=Decimal("60"),
        quantity_unit="g",
        location="Sampling booth 1",
        reason="Routine incoming sampling",
    )
    for code, name, condition in (
        ("FRIDGE-QC-1", "QC sample refrigerator 1", "2–8 °C"),
        ("SHELF-QC-2", "QC sample shelf 2", "15–25 °C"),
    ):
        stability.record_location(
            actor=people["author"], code=code, name=name, condition=condition, reason="Register"
        )
    return {"people": people, "lot": lot, "sample": record.sample}


@pytest.mark.django_db(transaction=True)
def test_a_sample_is_received_assessed_and_moved(live_server, world, artifacts):
    people, taken = world["people"], world["sample"]
    detail = live_server.url + reverse("sampling:sample_detail", args=[taken.pk])
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))
        dialog = page.locator("#vr-form-dialog.show")

        def login(user):
            page.goto(live_server.url + reverse("login"))
            page.get_by_label(re.compile(r"^Username\b")).fill(user.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))

        def answer(name, value):
            dialog.locator(f"input[name='{name}'][value='{value}']").check()

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            # The analyst finds the sample under Sampling › Samples and records its receipt.
            login(people["analyst"])
            page.goto(live_server.url + reverse("sampling:lots"))
            page.get_by_role("link", name="Samples", exact=True).click()
            row = page.get_by_role("row", name=re.compile("SYN-REC-S1"))
            expect(row).to_contain_text("Not received")
            row.get_by_role("link", name="SYN-REC-S1").click()
            expect(page).to_have_url(detail)
            page.locator(".vr-main").get_by_role("link", name="Record receipt", exact=True).click()
            expect_form(page, live_server.url + reverse("sampling:sample_receive", args=[taken.pk]))
            labelled(dialog, "Quantity received").fill("58.5")
            answer("identity_ok", "yes")
            answer("container_ok", "no")
            answer("quantity_ok", "yes")
            answer("condition", "kept")
            pick(
                labelled(dialog, "Stored in"),
                label="FRIDGE-QC-1 · QC sample refrigerator 1 (2–8 °C)",
            )
            dialog.get_by_role("button", name="Record receipt", exact=True).click()
            expect(dialog.get_by_text("Describe what the checks on receipt found.")).to_be_visible()
            labelled(dialog, "Observations").fill("Cap loose on arrival; inner seal intact")
            page.screenshot(path=str(artifacts / "sample-receive-form.png"), full_page=True)
            dialog.get_by_role("button", name="Record receipt", exact=True).click()
            expect(
                page.get_by_text(re.compile("awaits quality assessment before its tests"))
            ).to_be_visible()
            expect(page.get_by_text("Awaiting quality assessment").first).to_be_visible()

            # Its lot's testing page says why it takes no tests yet.
            page.goto(live_server.url + reverse("analytical:lot_testing", args=[world["lot"].pk]))
            expect(
                page.get_by_text(re.compile("found a deviation that awaits quality"))
            ).to_be_visible()
            expect(
                page.get_by_role("button", name=re.compile("Assign required tests"))
            ).to_have_count(0)
            page.get_by_role("button", name="Sign out", exact=True).click()

            # Quality finds it from the dashboard and accepts it with a signature.
            login(people["quality"])
            page.get_by_role("link", name=re.compile("Sample receipts to assess")).click()
            page.get_by_role("link", name="SYN-REC-S1").click()
            expect(page).to_have_url(detail)
            page.locator(".vr-main").get_by_role("link", name="Assess receipt", exact=True).click()
            expect_form(page, live_server.url + reverse("sampling:receipt_assess", args=[taken.pk]))
            expect(dialog).to_contain_text("The container is not intact and closed.")
            dialog.get_by_label("Accept the sample for testing with the deviation").check()
            labelled(dialog, "Assessment").fill("Inner seal intact: contents protected")
            labelled(dialog, "Signing username").fill(people["quality"].username)
            labelled(dialog, "Signature PIN").fill(PIN)
            dialog.get_by_role("button", name="Sign assessment", exact=True).click()
            expect(page.get_by_text("Sample SYN-REC-S1 accepted for testing.")).to_be_visible()
            expect(page.locator(".vr-main")).to_contain_text("Received")
            page.get_by_role("button", name="Sign out", exact=True).click()

            # The analyst moves it to the shelf.
            login(people["analyst"])
            page.goto(detail)
            page.locator(".vr-main").get_by_role("link", name="Move", exact=True).click()
            expect_form(page, live_server.url + reverse("sampling:sample_move", args=[taken.pk]))
            pick(labelled(dialog, "Move to"), label="SHELF-QC-2 · QC sample shelf 2 (15–25 °C)")
            labelled(dialog, "Reason for the move").fill("Refrigerator defrost")
            dialog.get_by_role("button", name="Record move", exact=True).click()
            expect(page.get_by_text("SYN-REC-S1 moved to SHELF-QC-2.")).to_be_visible()
            custody = page.locator("section", has=page.get_by_role("heading", name="Custody"))
            expect(custody).to_contain_text("FRIDGE-QC-1")
            expect(custody).to_contain_text("SHELF-QC-2")
            expect(custody).to_contain_text("Refrigerator defrost")
            shots("sample-receipt")

            receipt = db_call(lambda: SampleReceipt.objects.get(sample_id=taken.pk))
            assert receipt.status == "accepted" and receipt.quantity == Decimal("58.5")
            assert (
                db_call(
                    lambda: ElectronicSignature.objects.filter(
                        meaning="accepted",
                        object_type="sampling.samplereceipt",
                        object_id=str(receipt.pk),
                    ).count()
                )
                == 1
            )
            assert db_call(lambda: SampleCustody.objects.filter(sample_id=taken.pk).count()) == 1
            assert errors == []
        finally:
            browser.close()
