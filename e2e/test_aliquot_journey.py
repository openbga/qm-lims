"""Aliquots of a lot sample, in Chromium: an analyst takes an aliquot from a received sample into
a container of its own, is refused a second one larger than what is left, takes an aliquot of the
aliquot from its record, moves the first aliquot to the bench and records it used up; the
sample's record shows its aliquots in the order of their lineage and what is left."""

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
    approve,
    approved_rules,
    approved_specification,
    material,
    person,
)
from quality.services import receive_lot
from sampling import receipts
from sampling import services as sampling
from sampling.models import AliquotCustody, SampleAliquot
from sampling.tests.test_services import plan_revision
from stability import services as stability
from tests.receipts import on_site_receipt


@pytest.fixture
def world(db):
    people = {
        "author": person("qa-author", "quality"),
        "quality": person("qa-approver", "quality"),
        "analyst": person("analyst-aliquots", "analyst"),
    }
    mat = material(people["author"])
    approved_specification(people["author"], people["quality"], mat)
    approve(plan_revision(people["author"], mat), people["quality"])
    lot = receive_lot(
        actor=people["analyst"],
        number="SYN-ALQ-LOT-1",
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
        reference="SYN-ALQ-S1",
        sampled_at=timezone.now() - timedelta(hours=1),
        containers_total=4,
        containers_sampled=3,
        container_ids="C1, C2, C3",
        quantity=Decimal("60"),
        quantity_unit="g",
        location="Sampling booth 1",
        reason="Routine incoming sampling",
    )
    places = {}
    for code, name, condition in (
        ("FRIDGE-QC-1", "QC sample refrigerator 1", "2–8 °C"),
        ("BENCH-QC-2", "QC micro bench 2", "15–25 °C"),
    ):
        places[code] = stability.record_location(
            actor=people["author"], code=code, name=name, condition=condition, reason="Register"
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
        location=places["FRIDGE-QC-1"],
    )
    return {"people": people, "lot": lot, "sample": record.sample}


@pytest.mark.django_db(transaction=True)
def test_an_aliquot_is_taken_divided_moved_and_used_up(live_server, world, artifacts):
    people, taken = world["people"], world["sample"]
    detail = live_server.url + reverse("sampling:sample_detail", args=[taken.pk])
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))
        dialog = page.locator("#vr-form-dialog.show")
        main = page.locator(".vr-main")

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

        def take(quantity, purpose):
            page.goto(detail)
            main.get_by_role("link", name="Take aliquot", exact=True).click()
            expect_form(page, live_server.url + reverse("sampling:aliquot_new", args=[taken.pk]))
            expect(dialog).to_contain_text("Left after aliquots")
            labelled(dialog, "Quantity taken").fill(quantity)
            labelled(dialog, "What it is for").fill(purpose)
            labelled(dialog, "Container").fill("Sterile 100 mL bottle")
            pick(
                labelled(dialog, "Stored in"),
                label="FRIDGE-QC-1 · QC sample refrigerator 1 (2–8 °C)",
            )
            dialog.get_by_role("button", name="Record aliquot", exact=True).click()

        try:
            login(people["analyst"])
            take("12.5", "Microbial enumeration: TAMC and TYMC")
            expect(page.get_by_text("Aliquot SYN-ALQ-S1-A1 recorded.")).to_be_visible()
            aliquot = db_call(lambda: SampleAliquot.objects.get(identifier="SYN-ALQ-S1-A1"))
            record = live_server.url + reverse("sampling:aliquot_detail", args=[aliquot.pk])
            expect(page).to_have_url(record)
            expect(main).to_contain_text("Aliquot of SYN-ALQ-S1")
            expect(main).to_contain_text("12.5 g")

            # A second aliquot larger than what is left is refused, with the quantity left.
            take("50", "Assay and related substances")
            expect(dialog.get_by_text("Only 46 g is left of sample SYN-ALQ-S1.")).to_be_visible()
            page.screenshot(path=str(artifacts / "aliquot-new-refused.png"), full_page=True)

            # From the aliquot's record (under More, beside Print label in view), a portion of it
            # goes into a tube named after it.
            page.goto(record)
            expect(main.get_by_role("link", name="Print label", exact=True)).to_be_visible()
            page.locator(".vr-page-actions").get_by_role("button", name="More").click()
            main.get_by_role("link", name="Take aliquot", exact=True).click()
            expect_form(page, live_server.url + reverse("sampling:aliquot_take", args=[aliquot.pk]))
            expect(dialog).to_contain_text("Left after aliquots and tests")
            labelled(dialog, "Quantity taken").fill("2.5")
            labelled(dialog, "What it is for").fill("Retest portion kept cold")
            pick(
                labelled(dialog, "Stored in"),
                label="FRIDGE-QC-1 · QC sample refrigerator 1 (2–8 °C)",
            )
            dialog.get_by_role("button", name="Record aliquot", exact=True).click()
            expect(page.get_by_text("Aliquot SYN-ALQ-S1-A1-A1 recorded.")).to_be_visible()
            child = db_call(lambda: SampleAliquot.objects.get(identifier="SYN-ALQ-S1-A1-A1"))
            expect(page).to_have_url(
                live_server.url + reverse("sampling:aliquot_detail", args=[child.pk])
            )
            expect(main).to_contain_text("Aliquot of SYN-ALQ-S1-A1")
            assert "Taken from" in page.content()
            shots("aliquot-of-aliquot")
            page.goto(record)
            content = page.content()
            assert "Left after aliquots and tests" in content and "10 g" in content
            taken_from_it = page.get_by_role("region", name="Aliquots", exact=True)
            expect(taken_from_it).to_contain_text("SYN-ALQ-S1-A1-A1")

            # The analyst moves the aliquot to the bench, then records it used up.
            page.goto(record)
            main.get_by_role("link", name="Move", exact=True).click()
            expect_form(page, live_server.url + reverse("sampling:aliquot_move", args=[aliquot.pk]))
            pick(labelled(dialog, "Move to"), label="BENCH-QC-2 · QC micro bench 2 (15–25 °C)")
            labelled(dialog, "Reason for the move").fill("Plated on the micro bench")
            dialog.get_by_role("button", name="Record move", exact=True).click()
            expect(page.get_by_text("SYN-ALQ-S1-A1 moved to BENCH-QC-2.")).to_be_visible()
            main.get_by_role("link", name="Record used up", exact=True).click()
            expect_form(
                page, live_server.url + reverse("sampling:aliquot_used_up", args=[aliquot.pk])
            )
            labelled(dialog, "Reason").fill("Used for TAMC and TYMC plates")
            dialog.get_by_role("button", name="Record used up", exact=True).click()
            expect(page.get_by_text("SYN-ALQ-S1-A1 recorded as used up.")).to_be_visible()
            custody = page.locator("section", has=page.get_by_role("heading", name="Custody"))
            expect(custody).to_contain_text("BENCH-QC-2")
            expect(custody).to_contain_text("Used for TAMC and TYMC plates")
            shots("aliquot")

            # The sample's record lists the aliquot and what is left.
            page.goto(detail)
            aliquots = page.locator("section", has=page.get_by_role("heading", name="Aliquots"))
            expect(aliquots).to_contain_text("SYN-ALQ-S1-A1")
            expect(aliquots).to_contain_text("Used up")
            expect(aliquots).to_contain_text("SYN-ALQ-S1-A1-A1")
            # The aliquot taken from the aliquot comes out of it, not out of the sample again.
            assert "46 g" in page.content()
            shots("sample-aliquots")

            assert db_call(lambda: AliquotCustody.objects.filter(aliquot=aliquot).count()) == 2
            assert db_call(lambda: SampleAliquot.objects.count()) == 2
            assert errors == []
        finally:
            browser.close()
