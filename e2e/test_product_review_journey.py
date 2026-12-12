"""Data for a periodic product review, in Chromium: quality chooses a material on the Product
review tab of Trends, reads the lots, the statistics by test and what the export holds, and
downloads the package in the form dialog after stating its purpose; an analyst sees no tab and is
refused the page."""

import hashlib
import re
import zipfile

import pytest
from django.urls import reverse
from helpers import ACTION_TIMEOUT_MS, db_call, expect_form, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from core.models import AuditEvent
from trending import review
from trending.tests.conftest import PASSWORD, make_trend, reviewed_lot

PURPOSE = "Synthetic annual product review"


@pytest.mark.django_db(transaction=True)
def test_quality_reads_and_exports_the_data_of_a_product_review(
    live_server, django_user_model, artifacts
):
    data = make_trend(django_user_model)
    people = data["people"]
    for value in ("100.1", "99.8", "100.3"):
        reviewed_lot(data, value)
    url = live_server.url + reverse("trending:product_review")
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))

        def login(person):
            page.goto(live_server.url + reverse("login"))
            page.get_by_label(re.compile(r"^Username\b")).fill(person.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        # Quality opens the tab from Trends: the period is filled in, a material is asked for.
        login(people["author"])
        page.get_by_role("navigation").get_by_role("link", name="Trends").click()
        page.get_by_role("link", name="Product review", exact=True).click()
        expect(page.get_by_role("heading", name="Product review", level=1)).to_be_visible()
        expect(page.locator(".vr-empty-title", has_text="Choose a material")).to_be_visible()
        expect(page.get_by_role("link", name="Export data")).to_have_count(0)
        shots("product-review-empty")

        # Choosing the material shows its lots, the statistics by test and the files.
        pick(labelled(page, "Material"), label="syn-trend-api · Synthetic trend substance")
        page.get_by_role("button", name="Show data", exact=True).click()
        facts = page.locator("dl.vr-facts")
        expect(facts).to_contain_text("Lots in the review")
        expect(facts).to_contain_text("3")
        by_test = page.locator("section", has=page.get_by_role("heading", name="Results by test"))
        row = by_test.get_by_role("row", name=re.compile(r"^assay\b"))
        expect(row).to_contain_text("99.80")
        expect(row).to_contain_text("100.30")
        expect(row).to_contain_text("100.0667")
        expect(row).to_contain_text("0.2517")
        holds = page.locator(
            "section", has=page.get_by_role("heading", name="What the export holds")
        )
        expect(holds.get_by_role("row", name=re.compile(r"^lots\.csv\b"))).to_contain_text("3")
        expect(
            page.get_by_role("heading", name="Kept in the quality system, not here")
        ).to_be_visible()
        shots("product-review")

        # The export opens in the form dialog; the purpose is required.
        page.get_by_role("link", name="Export data", exact=True).click()
        expect_form(page, reverse("trending:product_review_export"))
        button = page.get_by_role("button", name="Download the data")
        button.click()
        expect(page.get_by_text("This field is required.").first).to_be_visible()
        assert db_call(lambda: AuditEvent.objects.filter(action=review.EXPORT_ACTION).count()) == 0
        shots("product-review-export-error")

        # With a purpose the package downloads and the export is recorded.
        page.get_by_label(re.compile(r"^Purpose of the export")).fill(PURPOSE)
        with page.expect_download() as info:
            button.click()
        download = info.value
        assert re.fullmatch(
            r"syn-trend-api-review-\d{4}-\d{2}-\d{2}-\d{4}-\d{2}-\d{2}\.zip",
            download.suggested_filename,
        )
        target = artifacts / download.suggested_filename
        download.save_as(target)
        expect(button).to_be_enabled(timeout=10_000)
        page.get_by_role("button", name="Close form", exact=True).click()

        # An analyst sees no tab and is refused the page.
        page.get_by_role("button", name="Sign out", exact=True).click()
        login(people["analyst"])
        page.goto(live_server.url + reverse("trending:chart_list"))
        expect(page.get_by_role("heading", name="Trend charts", level=1)).to_be_visible()
        expect(page.get_by_role("link", name="Product review", exact=True)).to_have_count(0)
        assert page.goto(url).status == 403
        browser.close()

    assert errors == []
    package = target.read_bytes()
    event = db_call(lambda: AuditEvent.objects.get(action=review.EXPORT_ACTION))
    assert event.reason == PURPOSE and event.actor_id == people["author"].pk
    assert event.after["package_sha256"] == hashlib.sha256(package).hexdigest()
    with zipfile.ZipFile(target) as archive:
        names = {name.split("/", 1)[1] for name in archive.namelist()}
    assert {"lots.csv", "results.csv", "results-by-test.csv", "SHA256SUMS"} <= names
