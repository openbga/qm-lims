"""Enrol a demonstration lot, repeat it and keep its count across a new approval."""

import re
import zipfile
from datetime import date

import pytest
from django.conf import settings
from django.urls import reverse
from django.utils import dateformat, timezone
from helpers import (
    ACTION_TIMEOUT_MS,
    assert_conditional_required,
    browser_page,
    field,
    fill_signature,
    login,
    no_violations,
    pick,
    sign_in,
    watch,
)
from playwright.sync_api import expect, sync_playwright

from laboratory.tests.conftest import people as people
from laboratory.tests.helpers import PASSWORD as STAFF_PASSWORD
from stability.tests.helpers import approved_protocol
from stability.tests.test_programme import BLISTER as BLISTER_RULE
from stability.tests.test_programme import BOTTLE, approve
from stability.tests.test_programme import material as material
from tests.demo_laboratory_support import about_noon
from tests.test_demo_reset import PASSWORD, PIN, reset
from tests.test_demo_reset import demo_env as demo_env

CODE = "SYNTHETIC-STAB-YEARLY"
MATERIAL = "syn-housing · Synthetic moulded housing"
LOT = "SYNTHETIC-LOT-0003"
ONLY_BOTTLE = "SYNTHETIC-LOT-0004"
BLISTER = "SYNTHETIC-LOT-0007"
DESKTOP = {"width": 1440, "height": 1000}


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("date_format", ["iso", "month-day-year"])
def test_enrolment_with_the_seeded_accounts(
    live_server, demo_env, settings, artifacts, date_format
):
    settings.DISPLAY_DATE_FORMAT = date_format
    about_noon(settings)
    reset()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            exercise(live_server.url, browser, PASSWORD, PIN, artifacts=artifacts)
        finally:
            browser.close()


def exercise(base, browser, password, pin, *, artifacts=None):
    """Run after reset_demo with separate quality, analyst and auditor sessions."""
    today = timezone.localdate()
    errors = []

    def open_as(user, *, theme="light"):
        page = browser.new_page(viewport=DESKTOP, color_scheme=theme, accept_downloads=True)
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        watch(page, errors)
        sign_in(page, base, f"demo_{user}", password)
        return page

    def link(label):
        return page.get_by_role("link", name=label, exact=True)

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def panel(heading):
        return page.locator("section", has=page.get_by_role("heading", name=heading, exact=True))

    def row(heading, text):
        return panel(heading).get_by_role("row").filter(has_text=text)

    def widths(key):
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), key
        if artifacts:
            page.screenshot(path=str(artifacts / f"annual-{key}-phone.png"), full_page=True)
        page.set_viewport_size(DESKTOP)
        if artifacts:
            page.screenshot(path=str(artifacts / f"annual-{key}.png"), full_page=True)

    def form(**values):
        for name, text in values.items():
            page.locator(f'#vr-form-dialog.show [name="{name}"]').fill(text)

    def on_line(packaging, *, year=today.year, version=1):
        page.goto(base + reverse("stability:overview"))
        link(f"{CODE} v{version} · {year} · {packaging}").click()
        expect(panel("Candidate lots")).to_be_visible()

    def submit_study(identifier):
        form(
            identifier=identifier,
            container_closure="Synthetic closure",
            reason="Synthetic annual review",
        )
        field(page, "Time zero").fill(today.isoformat())
        button("Start study").click()
        expect(
            page.get_by_text("Study started; pulls are scheduled from time zero.")
        ).to_be_visible()
        expect(page.locator(".vr-main")).to_contain_text(identifier)

    page = open_as("quality")
    page.goto(base + reverse("stability:study_list"))
    expect(page.locator(".vr-page-intro")).to_contain_text("Yearly programmes allow repeat studies")
    extra = page.get_by_role("row").filter(has_text="SYNTHETIC-STAB-EXTRA")
    expect(extra).to_contain_text("Primary packaging: Bottle")
    expect(extra).to_contain_text("Additional study: Significant change")
    context = extra.get_by_text("Additional study: Significant change")
    assert context.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    regular = page.get_by_role("row").filter(has_text="SYNTHETIC-STAB-STUDY-1")
    expect(regular).to_contain_text("Synthetic sealed bag")
    expect(regular).not_to_contain_text("Primary packaging")
    widths("study-list")
    page.goto(base + reverse("stability:overview"))
    expect(panel("Yearly enrolment")).to_contain_text("Synthetic scenario year")
    widths("overview")
    link("Yearly enrolment due").click()
    expect(page.locator(".vr-main")).to_contain_text(f"{CODE} · {today.year} · Blister")
    on_line("Blister", year=today.year - 1)
    link("Confirm no production").click()
    form(reason="Synthetic register has no blisters for that year")
    button("Confirm no production").click()
    expect(page.get_by_text("No production confirmed", exact=True).first).to_be_visible()

    on_line("Bottle")
    link(f"{CODE} v1").first.click()
    expect(panel("Additional studies")).to_contain_text("Significant change")
    expect(panel("Studies by year")).to_contain_text("Late start")
    protocol = page.url
    widths("protocol")
    row("Lots to place", LOT).get_by_role("link", name="Record production facts").click()
    form(year=str(today.year), basis="SYNTHETIC-REGISTER-3", reason="Checked annual register")
    page.get_by_role("checkbox", name="Bottle", exact=True).check()
    widths("production")
    button("Record production facts").click()
    expect(panel("Production facts")).to_contain_text("SYNTHETIC-REGISTER-3")
    link("Correct production facts").click()
    if settings.DISPLAY_DATE_FORMAT == "month-day-year":
        field(page, "Date of manufacture").fill(today.isoformat())
    form(basis="SYNTHETIC-REGISTER-3A", reason="Corrected register reference")
    button("Correct production facts").click()
    expect(panel("Production facts")).to_contain_text("SYNTHETIC-REGISTER-3A")
    calendar = f'time[datetime="{today.isoformat()}"]'
    if settings.DISPLAY_DATE_FORMAT == "month-day-year":
        expect(panel("Production facts").locator(calendar)).to_have_text(
            dateformat.format(today, "M j, Y")
        )
    lot_url = page.url

    # The same lot and closure may be used again. Only its first ordinary study counts.
    for index in (1, 2):
        on_line("Bottle")
        expect(panel("Lots to place")).not_to_contain_text(LOT)
        chosen = row("Candidate lots", LOT)
        expect(chosen).to_contain_text("Start study")
        if settings.DISPLAY_DATE_FORMAT == "month-day-year":
            expect(chosen.locator(calendar)).to_have_text(dateformat.format(today, "M j, Y"))
        widths(f"bottle-{index}")
        chosen.get_by_role("link", name="Start study").click()
        expect(field(page, "Identifier")).to_be_visible()
        assert_conditional_required(page, "Primary packaging", "id_packaging", True)
        for name, text in (("protocol", f"{CODE} v1"), ("lot", LOT), ("packaging", "Bottle")):
            expect(
                page.locator(f"#vr-form-dialog.show select[name={name}] option:checked")
            ).to_have_text(text)
        expect(page.locator("#vr-form-dialog.show select[name=packaging] option")).to_have_count(3)
        submit_study(f"SYNTHETIC-ANNUAL-{index}")
        page.goto(protocol)
        expect(row("Yearly enrolment", f"{today.year} · Bottle")).to_contain_text("1 of 1")
        expect(row("Yearly enrolment", f"{today.year} · Bottle")).to_contain_text("Complete")
    expect(panel("Studies by year")).to_contain_text("Lot already counted")

    # A bottle-only lot has no place on the blister line, even after a blister study.
    on_line("Blister")
    expect(panel("Candidate lots")).not_to_contain_text(ONLY_BOTTLE)
    expect(panel("Candidate lots")).to_contain_text(BLISTER)
    page.goto(protocol)
    link("Start study").click()
    pick(field(page, "Lot"), label=ONLY_BOTTLE)
    pick(field(page, "Primary packaging"), label="Blister")
    submit_study("SYNTHETIC-ANNUAL-MISMATCH")
    on_line("Blister")
    expect(panel("Studies")).to_contain_text("Production facts do not list this packaging type")
    expect(page.locator("dl.vr-facts").first).to_contain_text("0 of 1")
    row("Candidate lots", BLISTER).get_by_role("link", name="Start study").click()
    pick(field(page, "Additional study"), label="Reprocessing")
    submit_study("SYNTHETIC-ANNUAL-ADDITIONAL")
    on_line("Blister")
    expect(panel("Additional studies")).to_contain_text("Reprocessing")
    expect(page.locator("dl.vr-facts").first).to_contain_text("0 of 1")
    no_violations(page, errors)
    page.close()

    # A different person authors the next version. Quality signs its explicit counts.
    page = open_as("analyst")
    page.goto(base + reverse("stability:protocol_new"))
    form(
        code=CODE,
        title="Synthetic yearly review",
        product="Synthetic moulded housing",
        document_ref="SYNTHETIC-YEARLY v2",
        annual_batches="Bottle = 1\nBlister = 1",
        basis="Updated packaging record",
        reason="Annual review",
    )
    pick(field(page, "Ongoing stability material"), label=MATERIAL)
    button("Create draft").click()
    link("Add condition").click()
    form(label="Synthetic condition", setpoint="Synthetic A", reason="Record new condition")
    button("Add condition").click()
    link("Add timepoint").click()
    pick(field(page, "Condition"), label=f"{CODE} v2 · Synthetic condition")
    form(
        label="Annual check",
        interval_days="365",
        window_days="0",
        test_codes="length",
        reason="Record synthetic timepoint",
    )
    button("Add timepoint").click()
    expect(panel("Timepoints")).to_contain_text("Annual check")
    expect(link("Approve")).to_have_count(0)
    next_version = page.url
    no_violations(page, errors)
    page.close()

    page = open_as("quality", theme="dark")
    page.goto(next_version)
    link("Approve").click()
    expect(page.get_by_text("Bottle · 1, Blister · 1", exact=True).first).to_be_visible()
    fill_signature(page, "demo_quality", pin, "Approve new annual rule")
    button("Sign and approve").click()
    expect(page.get_by_text("Protocol approved.").first).to_be_visible()
    expect(row("Yearly enrolment", f"{today.year} · Bottle")).to_contain_text("1 of 1")
    expect(row("Yearly enrolment", f"{today.year} · Blister")).to_contain_text("Due")
    on_line("Bottle", version=2)
    expect(panel("Studies")).to_contain_text(f"{CODE} v1")
    widths("version-two")
    no_violations(page, errors)
    page.close()

    page = open_as("auditor", theme="dark")
    page.goto(lot_url)
    expect(panel("Production facts")).to_contain_text("SYNTHETIC-REGISTER-3A")
    expect(link("Correct production facts")).to_have_count(0)
    on_line("Blister", version=2)
    expect(link("Start study")).to_have_count(0)
    page.goto(base + reverse("trending:product_review"))
    pick(field(page, "Material"), label=MATERIAL)
    field(page, "From").fill(date(today.year - 1, 1, 1).isoformat())
    button("Show data").click()
    summary = panel("Ongoing stability")
    expect(summary).to_contain_text("Additional study · Significant change")
    expect(summary).to_contain_text("Late start")
    expect(summary).to_contain_text("Lot already counted")
    expect(summary).to_contain_text("Synthetic scenario year")
    widths("review")
    link("Export data").click()
    page.get_by_label(re.compile(r"^Purpose of the export")).fill("Synthetic annual review")
    with page.expect_download() as download:
        button("Download the data").click()
    with zipfile.ZipFile(download.value.path()) as archive:
        member = next(
            name for name in archive.namelist() if name.endswith("/stability-enrolment.csv")
        )
        assert b"SYNTHETIC-ANNUAL-MISMATCH" in archive.read(member)
    no_violations(page, errors)
    page.close()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("prefill", ["blank", "yearly", "legacy"])
def test_switching_protocol_refreshes_packaging(live_server, people, material, prefill):
    legacy = approved_protocol(people, code="SYN-LEGACY")
    bottle = approve(people, material, lines=[BOTTLE], code="SYN-FIRST")
    blister = approve(people, material, lines=[BLISTER_RULE], code="SYN-SECOND")
    with browser_page() as page:
        errors = []
        watch(page, errors)
        login(page, live_server, people["analyst"], password=STAFF_PASSWORD)
        query = {
            "blank": "",
            "yearly": f"?protocol={bottle.pk}&packaging=Bottle",
            "legacy": f"?protocol={legacy.pk}",
        }[prefill]
        page.goto(live_server.url + reverse("stability:study_new") + query)
        dialog = page.locator("#vr-form-dialog.show")
        expect(dialog).to_be_visible()
        native = dialog.locator("select[name=packaging]")
        choices = native.locator("option:not([value=''])")
        if prefill == "yearly":
            expect(native).to_have_value("Bottle")
        field(dialog, "Identifier").fill("SYN-KEEP")
        pick(field(dialog, "Approved protocol"), label=blister.identifier)
        expect(choices).to_have_text(["Blister"], timeout=2000)
        expect(native).to_have_value("")
        assert_conditional_required(page, "Primary packaging", "id_packaging", True)
        pick(field(dialog, "Primary packaging"), label="Blister")
        expect(native).to_have_value("Blister")
        pick(field(dialog, "Approved protocol"), label=bottle.identifier)
        expect(choices).to_have_text(["Bottle"])
        expect(native).to_have_value("")
        pick(field(dialog, "Primary packaging"), label="Bottle")
        expect(field(dialog, "Identifier")).to_have_value("SYN-KEEP")
        expect(native).to_have_value("Bottle")
        pick(field(dialog, "Additional study"), label="Reprocessing")
        pick(field(dialog, "Approved protocol"), label=legacy.identifier)
        expect(native).to_be_disabled()
        expect(native).to_have_value("")
        reason = dialog.locator("select[name=additional_reason]")
        expect(reason).to_be_disabled()
        expect(reason).to_have_value("")
        pick(field(dialog, "Approved protocol"), label=blister.identifier)
        expect(native).to_be_enabled()
        expect(reason).to_be_enabled()
        expect(choices).to_have_text(["Blister"])
        expect(reason).to_have_value("")
        no_violations(page, errors)
