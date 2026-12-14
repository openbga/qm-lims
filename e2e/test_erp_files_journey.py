"""The file imports a receipt. Staff sign the QC decision shown in the outgoing file."""

from datetime import datetime

import pytest
from django.urls import reverse
from helpers import browser_page, db_call, expect_form, login, sign
from playwright.sync_api import expect

from tests.test_erp_files import export, incoming, prepare_reviewed_results, receive
from tests.test_integrated_journey import integrated as integrated  # noqa: F401


@pytest.mark.django_db(transaction=True)
def test_order_to_signed_release_file(live_server, integrated, tmp_path):  # noqa: F811
    data = integrated
    source = incoming(data)
    lot = data["lot"] = receive(data, tmp_path, source)
    prepare_reviewed_results(data)
    signer = data["people"]["approver"]
    url = live_server.url + reverse("quality:lot_detail", args=[lot.pk])
    errors = []
    with browser_page() as page:
        page.on("pageerror", lambda error: errors.append(str(error)))
        login(page, live_server, signer)
        page.goto(url)
        expect(page.get_by_role("heading", name=source["lot_number"], exact=True)).to_be_visible()
        receipt = page.get_by_role("region", name="Receipt", exact=True)
        expect(receipt).to_contain_text("Made on site")
        expect(receipt).to_contain_text(source["receipt"]["shipment_ref"])
        expect(page.get_by_role("region", name="Lot", exact=True)).to_contain_text("10.24 kg")
        page.get_by_role("link", name="Review disposition", exact=True).click()
        expect_form(page, reverse("quality:disposition", args=[lot.pk]))
        assert (
            sign(page, signer.username, "Sign approved", "Synthetic independent QC release") == 302
        )
        expect(page.locator(".vr-page-meta").get_by_text("Released", exact=True)).to_be_visible()
        decision = db_call(lambda: export(data, tmp_path / "decision.json"))
        assert decision["lot_id"] == lot.pk and decision["decision"] == "released"
        assert decision["import"]["origin"] == source["origin"]
        assert decision["signature"]["signer_id"] == signer.pk
        entry = page.locator('[data-signature-meaning="approved"]')
        expect(entry).to_have_attribute("data-signature-revision", str(decision["lot_revision"]))
        displayed = datetime.fromisoformat(entry.locator("time").get_attribute("datetime"))
        signed = datetime.fromisoformat(decision["signature"]["signed_at"])
        assert displayed.replace(microsecond=0) == signed.replace(microsecond=0)
    assert not errors
