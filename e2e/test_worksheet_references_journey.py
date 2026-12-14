"""Standalone plans and referenced site records in the browser and a lot export."""

import json
from zipfile import ZipFile

import pytest
from django.urls import reverse
from helpers import browser_page, field, fill_signature, login, no_violations, submit_signed, watch
from playwright.sync_api import expect
from test_worksheets_journey import link, open_sheet, save, sign

from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from tests.test_lot_record_export import released as released  # noqa: F401
from tests.test_lot_record_export import section
from worksheets.tests.test_services import add, start
from worksheets.tests.test_services import sign as sign_record

pytestmark = pytest.mark.django_db(transaction=True)


def inspect_page(page, artifacts, name):
    for device, width, height in (("desktop", 1280, 900), ("phone", 390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        for theme in ("light", "dark"):
            page.evaluate("t=>document.documentElement.setAttribute('data-bs-theme',t)", theme)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            form = page.locator("#vr-form-dialog.show")
            if form.is_visible():
                assert form.locator(".modal-body").evaluate("el=>el.scrollWidth <= el.clientWidth")
                field(form, "Archive record ID").evaluate(
                    "el=>el.scrollIntoView({block:'center', behavior:'instant'})"
                )
                expect(field(form, "Archive record ID")).to_be_in_viewport()
            page.screenshot(
                path=str(artifacts / f"worksheet-{name}-{device}-{theme}.png"),
                animations="disabled",
                full_page=not form.is_visible(),
            )


def test_spacing_correction_on_the_record_signing_card_and_audit_trail(live_server, released):
    original, corrected = "BOX  512", "BOX 512"
    # A dated label still names a register, even when it begins with a timestamp.
    register = "2032-02-29 09:00  <index>"
    sheet = start(released, sample=released["test"].sample)
    first = add(sheet, 1, archive_record_id=original, record_revision="A", source_register=register)
    sheet.refresh_from_db()
    add(
        sheet,
        1,
        replaces=first.pk,
        archive_record_id=corrected,
        correction_reason="Correct the archive identifier",
    )
    sheet.refresh_from_db()
    sign_record(sheet, "submit")
    base, errors = live_server.url, []

    def archive_ids(scope):
        # Locator text matching would normalize repeated spaces and miss this regression.
        return scope.locator("dd").filter(has_text="BOX").all_inner_texts()

    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, released["people"]["reviewer"])
        page.goto(base + reverse("worksheets:detail", args=[sheet.pk]))
        assert archive_ids(page) == [original, corrected]
        change = page.locator('[data-audit-action="worksheet.entry_corrected"]')
        assert original in change.inner_text() and corrected in change.inner_text()
        link(page, "Review worksheet").click()
        form = page.locator("#vr-form-dialog.show")
        expect(form).to_be_visible()
        # The signing card puts the correction ahead of the earlier entry.
        assert archive_ids(form) == [corrected, original]
        assert register in form.inner_text()
        page.set_viewport_size({"width": 390, "height": 844})
        assert archive_ids(form) == [corrected, original]
        assert form.locator(".modal-body").evaluate("el=>el.scrollWidth <= el.clientWidth")
        no_violations(page, errors)

    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, released["people"]["auditor"])
        page.goto(base + reverse("core:audit") + "?action=worksheet.entry_corrected")
        page.get_by_text("Inspect values", exact=True).click()
        assert archive_ids(page) == [original, corrected]
        assert page.locator("dd").filter(has_text="index").all_inner_texts() == [register, register]
        no_violations(page, errors)


def test_plan_and_corrected_site_citation_are_scoped_to_their_own_records(
    live_server, released, artifacts
):
    analyst, reviewer, auditor = (
        released["people"][role] for role in ("analyst", "reviewer", "auditor")
    )
    sample = released["test"].sample
    base = live_server.url
    errors = []
    structure = "SYN-<b>A&B</b>"
    archive = "SYN-ARC-" + "X" * 112
    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, analyst)
        open_sheet(page, base, "Synthetic planning")
        link(page, "Record entry").click()
        form = page.locator("#vr-form-dialog.show")
        expect(form).to_contain_text("Who can read this")
        expect(form).not_to_contain_text("Lot export")
        field(form, "Note").fill("Standalone reference")
        field(form, "Planned date").fill("2032-02-29")
        field(form, "Structure record ID").fill(structure)
        field(form, "Source register").fill("Synthetic index")
        field(form, "Record revision").fill("S-12")
        no_violations(page, errors)
        assert submit_signed(page, "Record entry") == 422
        expect(form).to_contain_text("Give a plan reference with the planned date.")
        # Chromium reports the deliberate HTTP rejection once on its console.
        assert len(errors) == 1 and "status of 422" in errors[0], errors
        no_violations(page, errors[1:])
        field(form, "Plan reference").fill("SYN-PLAN-12")
        save(page, "Record entry")
        for value in ("2032-02-29", "SYN-PLAN-12", structure):
            expect(page.get_by_text(value, exact=True).first).to_be_visible()
        sign(page, analyst, "Submit", "Standalone note complete")

        url = open_sheet(page, base, "Synthetic citation", sample=sample.reference)
        link(page, "Record entry").click()
        expect(form).to_contain_text("This lot’s export includes all notes and references.")
        field(form, "Note").fill("Site record reference")
        field(form, "Archive record ID").fill(archive)
        field(form, "Source register").fill("Synthetic site register")
        field(form, "Record revision").fill("A-02")
        inspect_page(page, artifacts, "citation-form")
        save(page, "Record entry")
        expect(page.get_by_text(archive, exact=True)).to_be_visible()
        sign(page, analyst, "Submit", "Record identified")
        no_violations(page, errors[1:])
    errors = []

    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, reviewer)
        page.goto(url)
        sign(page, reviewer, "Return", "Check the record revision")
        no_violations(page, errors)

    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, analyst)
        page.goto(url)
        link(page, "Correct entry 1").click()
        form = page.locator("#vr-form-dialog.show")
        expect(field(form, "Note")).to_have_value("Site record reference")
        expect(field(form, "Archive record ID")).to_have_value(archive)
        expect(field(form, "Source register")).to_have_value("Synthetic site register")
        expect(field(form, "Record revision")).to_have_value("A-02")
        field(form, "Record revision").fill("B-03")
        field(form, "Reason for correction").fill("Rechecked the index")
        save(page, "Correct entry")
        sign(page, analyst, "Submit", "Updated the revision only")
        no_violations(page, errors)

    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, reviewer)
        page.goto(url)
        expect(page.get_by_text(archive, exact=True)).to_have_count(2)
        inspect_page(page, artifacts, "citation-review")
        link(page, "Review worksheet").click()
        form = page.locator("#vr-form-dialog.show")
        for value in ("A-02", "B-03", "Rechecked the index"):
            expect(form).to_contain_text(value)
        fill_signature(form, reviewer.username, reason="Read both versions")
        save(page, "Sign and review")
        expect(page.locator("[data-signature-meaning=worksheet_reviewed]")).to_have_count(1)
        no_violations(page, errors)

    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, auditor)
        page.goto(base + reverse("quality:lot_detail", args=[sample.lot_id]))
        records = page.locator('section[aria-labelledby="worksheets-heading"]')
        expect(records).to_contain_text("Synthetic citation")
        expect(records).not_to_contain_text("Synthetic planning")
        link(page, "Export record").click()
        field(page, "Purpose of the export").fill("Check synthetic worksheet references")
        with page.expect_download() as info:
            page.get_by_role("button", name="Download the record").click()
        with ZipFile(info.value.path()) as package:
            [name] = [item for item in package.namelist() if item.endswith("/record.json")]
            raw = package.read(name)
        assert b"SYN-PLAN-12" not in raw and structure.encode() not in raw
        rows = section(json.loads(raw), "worksheet_entries")["records"]
        assert [row["fields"]["record_revision"] for row in rows] == ["A-02", "B-03"]
        assert [row["fields"]["archive_record_id"] for row in rows] == [archive, archive]
        no_violations(page, errors)
