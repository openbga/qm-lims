"""The demonstration's four lots, the decision, the hold and its independent copies."""

import csv
import io
import json
import re
from contextlib import contextmanager
from zipfile import ZipFile

import pytest
from django.core.management import call_command
from django.urls import reverse
from helpers import ACTION_TIMEOUT_MS, field, fill_signature, no_violations, pick, sign_in, watch
from playwright.sync_api import expect, sync_playwright

from quality.models import SupplierResultAcceptance
from suppliers.models import Reconfirmation
from tests.test_demo_laboratory import PASSWORD, PIN
from tests.test_demo_laboratory import demo_env as demo_env  # noqa: F401


def _lot(page, base, n):
    number = f"SYNTHETIC-LOT-RC-{n}"
    page.goto(base + reverse("quality:lot_list") + "?q=" + number)
    page.get_by_role("link", name=number, exact=True).click()
    expect(page.get_by_role("heading", level=1)).to_contain_text(number)


def _certificate(page, n):
    page.get_by_role("link", name=f"SYNTHETIC-CERT-RC-{n}", exact=True).first.click()
    expect(page.get_by_role("heading", name="Results stated by the supplier")).to_be_visible()


def _section(page):
    return page.locator(
        "section", has=page.get_by_role("heading", name="Supplier comparisons", exact=True)
    )


def _accept(page, username, pin):
    page.get_by_role("link", name="Accept", exact=True).click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    fill_signature(dialog, username, pin, "Checked the synthetic certificate and qualification")
    dialog.get_by_role("button", name="Sign and accept", exact=True).click()
    expect(page.get_by_text("Supplier result accepted in place of a test.")).to_be_visible()


def _download(page, button, suffix):
    field(page, "Purpose of the export").fill("Synthetic comparison verification")
    with page.expect_download() as download:
        page.get_by_role("button", name=button, exact=True).click()
    with ZipFile(download.value.path()) as package:
        (member,) = [name for name in package.namelist() if name.endswith("/" + suffix)]
        return package.read(member)


def exercise(base, browser, password, pin, artifacts=None):
    """Drive only the visible staff pages of a fresh synthetic laboratory."""
    errors = []

    @contextmanager
    def session(role):
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        watch(page, errors)
        try:
            sign_in(page, base, f"demo_{role}", password)
            yield page
            no_violations(page, errors)
        finally:
            page.close()

    def layouts(page, name):
        for width, height in ((1440, 1000), (390, 844)):
            page.set_viewport_size({"width": width, "height": height})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if artifacts:
                page.screenshot(
                    path=str(artifacts / f"supplier-comparison-{name}-{width}.png"), full_page=True
                )
        page.set_viewport_size({"width": 1440, "height": 1000})

    # A separate reviewer can still accept every proposal earlier in receipt order.
    with session("reviewer") as page:
        for n in (1, 2):
            _lot(page, base, n)
            links = page.locator("table[aria-labelledby='acceptances-heading'] tbody a")
            expect(links).to_have_count(2)
            urls = [link.get_attribute("href") for link in links.all()]
            for url in urls:
                page.goto(base + url)
                _accept(page, "demo_reviewer", pin)

    with session("analyst") as page:
        for n in (3, 4):
            _lot(page, base, n)
            expect(_section(page)).to_contain_text(
                "Due for testing in full" if n == 3 else "Supplier results on hold"
            )
            expect(_section(page)).to_contain_text("under any qualification")
            expect(
                _section(page).get_by_role("link", name="Confirm certificate", exact=True)
            ).to_have_count(0)
            _certificate(page, n)
            expect(page.get_by_role("link", name=re.compile("^Propose"))).to_have_count(0)
            if n == 4:
                expect(page.locator("main")).to_contain_text("confirmed comparison")

    with session("quality") as page:
        page.goto(base + reverse("planning:reminders") + "?kind=supplier_reconfirmation")
        reminders = page.get_by_role("row").filter(has_text="syn-solvent")
        expect(reminders).to_have_count(1)
        expect(reminders).to_contain_text("Supplier reconfirmation")
        reminders.get_by_role("link").first.click()
        expect(page.locator("main")).to_contain_text("Every 2 months")
        page.goto(base + reverse("suppliers:list") + "?q=sup-syn-002")
        page.get_by_role("link", name="sup-syn-002", exact=True).click()
        supplier_url = page.url
        expect(page.locator("main")).to_contain_text("Due on SYNTHETIC-LOT-RC-3")
        expect(page.locator("main")).to_contain_text("No interval")
        layouts(page, "supplier")
        page.get_by_role("link", name="SYNTHETIC-LOT-RC-3", exact=True).first.click()
        comparison = _section(page)
        expect(comparison.get_by_role("row")).to_have_count(3)
        for expected in ("10.00 mm", "10.01 mm", "0.01 mm", "62.0 N", "62.4 N", "0.4 N"):
            expect(comparison).to_contain_text(expected)
        layouts(page, "due")
        comparison.get_by_role("link", name="Do not confirm certificate", exact=True).click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_contain_text("revokes the qualification")
        dialog.get_by_role("button", name="Close form", exact=True).click()
        comparison.get_by_role("link", name="Confirm certificate", exact=True).click()
        expect(dialog).to_contain_text("Lab minus supplier")
        fill_signature(dialog, "demo_quality", pin, "Synthetic comparison accepted after review")
        dialog.get_by_role("button", name="Sign and confirm", exact=True).click()
        expect(page.get_by_text("Certificate confirmed.", exact=True)).to_be_visible()
        expect(comparison).to_contain_text("Synthetic comparison accepted after review")
        page.goto(supplier_url)
        expect(page.locator("main")).to_contain_text("3 lots remaining")
        expect(page.locator("main")).to_contain_text("Confirmed")

    with session("analyst") as page:
        _lot(page, base, 4)
        expect(_section(page)).to_have_count(0)
        _certificate(page, 4)
        proposals = page.get_by_role("link", name=re.compile("^Propose in place of a test"))
        expect(proposals).to_have_count(2)
        proposals.first.click()
        field(page, "Reason for relying on the supplier's result").fill(
            "Synthetic supplier comparison checked"
        )
        page.get_by_role("button", name="Propose supplier result", exact=True).click()
        expect(page.get_by_text("Supplier result proposed in place of a test")).to_be_visible()
        proposal_url = page.url

    with session("reviewer") as page:
        page.goto(proposal_url)
        _accept(page, "demo_reviewer", pin)

    with session("auditor") as page:
        _lot(page, base, 3)
        expect(_section(page)).to_contain_text("Confirmed")
        expect(
            _section(page).get_by_role("link", name="Confirm certificate", exact=True)
        ).to_have_count(0)
        page.get_by_role("link", name="Export record", exact=True).click()
        record = json.loads(_download(page, "Download the record", "record.json"))
        (section,) = [s for s in record["sections"] if s["key"] == "supplier_comparisons"]
        (decision,) = section["records"]
        assert decision["fields"]["state"] == "confirmed"
        assert len(decision["fields"]["evidence"]["rows"]) == 2
        page.goto(base + reverse("trending:product_review"))
        pick(field(page, "Material"), label="syn-housing · Synthetic moulded housing")
        page.get_by_role("button", name="Show data", exact=True).click()
        expect(page.locator("main")).to_contain_text("supplier-comparisons.csv")
        page.get_by_role("link", name="Export data", exact=True).click()
        data = _download(page, "Download the data", "supplier-comparisons.csv")
        lines = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
        assert len(lines) == 3
        assert all("SYNTHETIC-LOT-RC-3" in row and "Confirmed" in row for row in lines[1:])


@pytest.mark.django_db(transaction=True)
def test_confirming_the_third_lot_allows_the_fourth_on_a_fresh_demo(
    demo_env, live_server, artifacts
):
    call_command("reset_demo", interactive=False, stdout=io.StringIO(), stderr=io.StringIO())
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            exercise(live_server.url, browser, PASSWORD, PIN, artifacts)
        finally:
            browser.close()
    assert SupplierResultAcceptance.objects.filter(state="accepted").count() == 5
    assert Reconfirmation.objects.get(state="confirmed").signed_by.username == "demo_quality"


@pytest.mark.django_db(transaction=True)
def test_quality_records_initial_intervals_and_requires_a_later_lot_after_failure(
    demo_env, live_server, django_user_model
):
    """Use a fresh demonstration since choosing not to confirm revokes the qualification."""
    from datetime import timedelta

    from django.utils import timezone
    from helpers import browser_page

    from core.demo_laboratory import Context
    from core.demo_laboratory.lots import Lots
    from quality.models import Lot
    from suppliers.models import SupplierQualification

    call_command("reset_demo", interactive=False, stdout=io.StringIO(), stderr=io.StringIO())
    people = {
        key: django_user_model.objects.get(username="demo_" + key)
        for key in ("analyst", "reviewer")
    }
    lots = Lots(Context(people=people, pins={"reviewer": PIN}))
    fourth = Lot.objects.get(number="SYNTHETIC-LOT-RC-4")
    lots.recorded(lots.sample(fourth), review=True)
    item = Reconfirmation.objects.select_related("qualification").get(active=True)
    base = live_server.url
    today = timezone.localdate()

    with browser_page() as page:
        sign_in(page, base, "demo_config_author", PASSWORD)
        page.goto(base + reverse("suppliers:detail", args=[item.qualification.supplier_id]))
        page.get_by_role("link", name="Record qualification", exact=True).click()
        pick(field(page, "Material"), label="syn-solvent · Synthetic solvent, technical grade")
        page.get_by_role("button", name="Continue", exact=True).click()
        page.get_by_label(re.compile(r"^Water \(")).check()
        field(page, "How the supplier was qualified").fill("Synthetic independent assessment")
        field(page, "Evidence reference").fill("SYN-CERT-PLAN-1")
        field(page, "Valid from").fill(today.isoformat())
        field(page, "Valid until (inclusive)").fill((today + timedelta(days=360)).isoformat())
        field(page, "Lots before first reliance").fill("2")
        field(page, "Every (lots)").fill("3")
        field(page, "Every (months)").fill("1")
        field(page, "Reason").fill("Use approved comparison intervals")
        page.get_by_role("button", name="Record qualification", exact=True).click()
        expect(page.get_by_text("Qualification evidence recorded")).to_be_visible()
        expect(page.get_by_role("link", name="Approve", exact=True)).to_have_count(0)
        new_url = page.url
        page.get_by_role("button", name="Sign out", exact=True).click()

        sign_in(page, base, "demo_quality", PASSWORD)
        page.goto(new_url)
        page.get_by_role("link", name="Approve", exact=True).click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_contain_text("2 before first reliance")
        expect(dialog).to_contain_text("Every 3 lots")
        expect(dialog).to_contain_text("Every 1 month")
        fill_signature(dialog, "demo_quality", PIN, "Synthetic evidence and intervals checked")
        dialog.get_by_role("button", name="Sign and approve", exact=True).click()
        expect(page.get_by_text("Supplier qualification signed.")).to_be_visible()
        expect(page.locator("main")).to_contain_text("Initial comparisons still needed")

        _lot(page, base, 3)
        _section(page).get_by_role("link", name="Do not confirm certificate", exact=True).click()
        expect(dialog).to_contain_text("revokes the qualification")
        fill_signature(dialog, "demo_quality", PIN, "Synthetic discrepancy requires reassessment")
        dialog.get_by_role("button", name="Sign as not confirmed", exact=True).click()
        expect(
            page.get_by_text("Certificate not confirmed. The hold continues.", exact=True)
        ).to_be_visible()
        expect(_section(page)).to_contain_text("Later lot required")
        _lot(page, base, 4)
        _section(page).get_by_role("link", name="Confirm certificate", exact=True).click()
        expect(dialog).to_contain_text("The revoked qualification stays revoked.")
        fill_signature(dialog, "demo_quality", PIN, "Later synthetic comparison accepted")
        dialog.get_by_role("button", name="Sign and confirm", exact=True).click()
        expect(page.get_by_text("Certificate confirmed.", exact=True)).to_be_visible()
        expect(_section(page)).to_contain_text("Later synthetic comparison accepted")
        _section(page).get_by_role("link", name=item.qualification.label, exact=True).click()
        expect(page.locator("main")).to_contain_text("Revoked")
        expect(page.locator("main")).to_contain_text("Synthetic discrepancy requires reassessment")
    assert SupplierQualification.objects.get(evidence_ref="SYN-CERT-PLAN-1").initial_lots == 2
    assert SupplierQualification.objects.get(pk=item.qualification_id).state == "revoked"
    assert not Reconfirmation.objects.filter(
        qualification_id=item.qualification_id, active=True
    ).exists()
