"""A quality user records a batch, an auditor traces it and a wrong link is withdrawn."""

import json
import re
import zipfile

import pytest
from django.urls import reverse
from helpers import browser_page, expect_form, field, login, pick
from playwright.sync_api import expect

from tests.receipts import on_site_receipt
from tests.test_lot_receipt import PASSWORD, approved_rules, receive, staff


@pytest.mark.django_db(transaction=True)
def test_trace_manufacturing_in_both_directions(live_server, django_user_model, artifacts):
    people = staff(django_user_model)
    rules = approved_rules(people)
    first, second = [
        receive(people, rules, on_site_receipt(), number=f"SYN-MATERIAL-{n}") for n in (1, 2)
    ]
    base = live_server.url
    lots = base + reverse("quality:lot_list")
    batches = base + reverse("manufacturing:list")
    errors = []

    with browser_page() as page:
        page.on("pageerror", lambda error: errors.append(str(error)))
        login(page, live_server, people["quality"], PASSWORD)
        page.goto(lots)
        page.get_by_role("link", name="Manufacturing batches", exact=True).click()
        expect(page).to_have_url(batches)
        page.get_by_role("link", name="New manufacturing batch", exact=True).first.click()
        expect_form(page, base + reverse("manufacturing:new"))
        dialog = page.locator("#vr-form-dialog.show")
        field(dialog, "Source system").fill("SYN-Plant")
        field(dialog, "Batch number").fill("SYN-BATCH-81")
        pick(field(dialog, "Material lot"), label=first.number)
        field(dialog, "Source document").fill("SYN-USE-1")
        field(dialog, "Document version").fill("A")
        field(dialog, "Reason").fill("Recorded manufacturing record")
        dialog.get_by_role("button", name="New manufacturing batch", exact=True).click()
        expect(page).to_have_url(re.compile(r"/manufacturing/\d+/$"))
        batch = page.url
        expect(page.get_by_role("link", name=first.number, exact=True)).to_be_visible()

        page.get_by_role("link", name="Record material use", exact=True).click()
        pick(field(dialog, "Material lot"), label=second.number)
        field(dialog, "Source document").fill("SYN-USE-2")
        field(dialog, "Document version").fill("A")
        field(dialog, "Reason").fill("Second material lot")
        dialog.get_by_role("button", name="Record material use", exact=True).click()
        expect(page.get_by_role("link", name=second.number, exact=True)).to_be_visible()

        page.get_by_role("link", name="Record shipment", exact=True).click()
        field(dialog, "Shipment number").fill("SYN-OUT-81")
        field(dialog, "Source document").fill("SYN-PACK-81")
        field(dialog, "Reason").fill("Synthetic dispatch")
        dialog.get_by_role("button", name="Record shipment", exact=True).click()
        expect(dialog.get_by_text("This field is required.").first).to_be_visible()
        expect(field(dialog, "Shipment number")).to_have_value("SYN-OUT-81")
        field(dialog, "Document version").fill("A")
        dialog.get_by_role("button", name="Record shipment", exact=True).click()
        expect(page.get_by_role("link", name="SYN-OUT-81", exact=True)).to_be_visible()

        page.get_by_role("link", name="Correct reference for Shipment SYN-OUT-81").click()
        expect(field(dialog, "Document version")).to_have_value("A")
        field(dialog, "Document version").fill("B")
        field(dialog, "Reason").fill("Date of dispatch corrected")
        dialog.get_by_role("button", name="Correct reference", exact=True).click()
        expect(page.get_by_text("SYN-PACK-81 · B", exact=True)).to_be_visible()
        page.screenshot(path=str(artifacts / "manufacturing-links.png"), full_page=True)
        page.get_by_role("link", name=first.number, exact=True).click()
        page.get_by_role("link", name="Export record", exact=True).click()
        expect_form(page, base + reverse("quality:lot_record", args=[first.pk]))
        for title in (
            "Material use in manufacturing",
            "Manufacturing batches",
            "Shipments of manufacturing batches",
        ):
            expect(dialog.get_by_text(title, exact=True)).to_be_visible()
        field(dialog, "Purpose of the export").fill("Trace synthetic manufacturing references")
        with page.expect_download(timeout=30_000) as download:
            dialog.get_by_role("button", name="Download the record").click()
        with zipfile.ZipFile(download.value.path()) as archive:
            record = archive.read(next(n for n in archive.namelist() if n.endswith("/record.json")))
        assert json.loads(record)["export"]["exported_by"]["username"] == people["quality"].username
        assert b"SYN-OUT-81" in record and b"SYN-BATCH-81" in record
        assert b"SYN-MATERIAL-2" not in record and b"SYN-USE-2" not in record

    with browser_page(viewport={"width": 390, "height": 844}) as page:
        page.on("pageerror", lambda error: errors.append(str(error)))
        login(page, live_server, people["auditor"], PASSWORD)
        page.goto(batches)
        field(page, "Shipment number").fill("SYN-OUT-81")
        page.get_by_role("button", name="Apply", exact=True).click()
        expect(page).to_have_url(re.compile(r"shipment=SYN-OUT-81"))
        page.get_by_role("link", name="SYN-BATCH-81", exact=True).click()
        expect(page).to_have_url(batch)
        expect(page.get_by_role("link", name="Record shipment", exact=True)).to_have_count(0)
        expect(page.get_by_role("link", name=first.number, exact=True)).to_be_visible()
        expect(page.get_by_role("link", name=second.number, exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=str(artifacts / "manufacturing-auditor-phone.png"), full_page=True)
        page.get_by_role("link", name=first.number, exact=True).click()
        page.get_by_role("link", name="Trace shipments", exact=True).click()
        expect(field(page, "Material lot")).to_have_value(first.number)
        page.get_by_role("link", name="SYN-BATCH-81", exact=True).click()
        page.get_by_role("link", name="SYN-OUT-81", exact=True).click()
        expect(field(page, "Shipment number")).to_have_value("SYN-OUT-81")
        expect(field(page, "Source system")).to_have_value("SYN-Plant")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    with browser_page() as page:
        page.on("pageerror", lambda error: errors.append(str(error)))
        login(page, live_server, people["quality"], PASSWORD)
        page.goto(batch)
        page.get_by_role("link", name="Withdraw link for Shipment SYN-OUT-81").click()
        dialog = page.locator("#vr-form-dialog.show")
        field(dialog, "Reason").fill("Wrong batch number in packing list")
        dialog.get_by_role("button", name="Withdraw link", exact=True).click()
        expect(page.get_by_text("Withdrew · Shipment SYN-OUT-81", exact=False)).to_be_visible()
        expect(page.get_by_role("link", name="SYN-OUT-81", exact=True)).to_have_count(0)
        page.goto(batches + "?shipment=SYN-OUT-81")
        expect(page.get_by_text("No manufacturing batches match these filters")).to_be_visible()
    assert not errors
