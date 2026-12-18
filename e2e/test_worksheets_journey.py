"""One site checklist and free-form notes, signed and reviewed in Chromium."""

import re

import pytest
from django.urls import reverse
from helpers import (
    browser_page,
    expect_form,
    field,
    fill_signature,
    login,
    no_violations,
    pick,
    watch,
)
from playwright.sync_api import expect

from tests.test_integrated_journey import assign_and_sample
from tests.test_integrated_journey import integrated as integrated  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def link(page, name):
    return page.get_by_role("link", name=name, exact=True).first


def save(page, label):
    page.locator("#vr-form-dialog.show").get_by_role("button", name=label, exact=True).click()
    expect(page.locator("#vr-form-dialog.show")).to_have_count(0)


def sign(page, actor, action, reason):
    link(page, f"{action} worksheet" if action != "Approve" else "Approve checklist").click()
    dialog = page.locator("#vr-form-dialog.show")
    fill_signature(dialog, actor.username, reason=reason)
    save(page, f"Sign and {action.lower()}")


def open_sheet(page, base, title, *, checklist=None, sample=None):
    page.goto(base + reverse("worksheets:list"))
    link(page, "New worksheet").click()
    expect_form(page, base + reverse("worksheets:new"))
    dialog = page.locator("#vr-form-dialog.show")
    field(dialog, "Title").fill(title)
    if checklist:
        pick(field(dialog, "Worksheet format"), label=checklist)
    if sample:
        pick(field(dialog, "Lot sample"), label=sample)
    field(dialog, "Reason for opening").fill("Synthetic filing check")
    save(page, "Open worksheet")
    expect(page.get_by_role("heading", level=1, name=title)).to_be_visible()
    return page.url


def test_guided_worksheet_keeps_steps_and_returns_visible_for_independent_review(
    live_server, integrated, artifacts
):
    data = integrated
    sample = assign_and_sample(data)
    analyst, quality, reviewer = (
        data["people"][name] for name in ("analyst", "approver", "reviewer")
    )
    method = str(data["method"])
    checklist = f"{method} · checklist v1"
    base = live_server.url
    errors = []
    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, analyst)
        link(page, "Worksheets").click()
        toggle = page.get_by_role("button", name="Page documentation", exact=True)
        toggle.click()
        panel = page.get_by_role("complementary", name="Page documentation", exact=True)
        expect(panel.locator("[data-pagedocs-for]")).to_have_attribute(
            "data-pagedocs-for", "worksheets:list"
        )
        toggle.click()
        expect(panel).not_to_be_visible()
        link(page, "Checklists").click()
        link(page, "New checklist").click()
        expect_form(page, base + reverse("worksheets:checklist_new"))
        dialog = page.locator("#vr-form-dialog.show")
        pick(field(dialog, "Method version"), label=method)
        field(dialog, "Steps in order").fill("Confirm the reference\nRecord the location")
        field(dialog, "Reason for this version").fill("Synthetic site record")
        save(page, "Record checklist")
        expect(page.get_by_role("heading", level=1, name=checklist)).to_be_visible()
        expect(link(page, "Approve checklist")).to_have_count(0)
        guide_url = page.url
        no_violations(page, errors)

    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, quality)
        page.goto(guide_url)
        sign(page, quality, "Approve", "Checked both step labels")
        expect(page.locator("[data-signature-meaning=checklist_approved]")).to_have_count(1)
        no_violations(page, errors)

    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, analyst)
        page.goto(guide_url)
        link(page, "New worksheet").click()
        expect_form(page, base + reverse("worksheets:new"))
        dialog = page.locator("#vr-form-dialog.show")
        expect(dialog.locator('select[name="checklist"] option:checked')).to_have_text(checklist)
        page.get_by_role("button", name="Close form", exact=True).click()
        expect(dialog).to_have_count(0)
        worksheet_url = open_sheet(
            page, base, "Synthetic guided record", checklist=checklist, sample=sample.reference
        )
        for n, (label, note) in enumerate(
            [("Confirm the reference", "Document A"), ("Record the location", "Archive")], 1
        ):
            expect(link(page, "Submit worksheet")).to_have_count(0)
            link(page, "Record next step").click()
            expect(dialog).to_contain_text(label)
            field(dialog, "Note").fill(note)
            if n == 1:
                field(dialog, "Deviation").fill("Previous file name")
                field(dialog, "Reason for deviation").fill("Filing label changed")
            save(page, "Record next step")
            expect(page.get_by_text(note, exact=True).first).to_be_visible()
        expect(link(page, "Record next step")).to_have_count(0)
        sign(page, analyst, "Submit", "Two entries complete")
        expect(link(page, "Review worksheet")).to_have_count(0)
        expect(page.get_by_text("You cannot review or return your own worksheet.")).to_be_visible()
        no_violations(page, errors)

    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, reviewer)
        page.goto(worksheet_url)
        expect(page.locator("#exceptions-heading")).to_be_visible()
        sign(page, reviewer, "Return", "Clarify the archive reference")
        no_violations(page, errors)

    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, analyst)
        page.goto(worksheet_url)
        expect(page.get_by_text("Clarify the archive reference").first).to_be_visible()
        expect(link(page, "Submit worksheet")).to_have_count(0)
        link(page, "Correct entry 2").click()
        dialog = page.locator("#vr-form-dialog.show")
        expect(field(dialog, "Note")).to_have_value("Archive")
        field(dialog, "Note").fill("Archive A")
        field(dialog, "Reason for correction").fill("Added the missing reference")
        save(page, "Correct entry")
        sign(page, analyst, "Submit", "Clarified the second entry")
        no_violations(page, errors)

    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, reviewer)
        page.goto(worksheet_url)
        expect(page.get_by_text("Archive", exact=True).first).to_be_visible()
        expect(page.get_by_text("Archive A", exact=True).first).to_be_visible()
        for name, width, height in [("desktop", 1280, 900), ("phone", 390, 844)]:
            page.set_viewport_size({"width": width, "height": height})
            for theme in ("light", "dark"):
                page.evaluate("t=>document.documentElement.setAttribute('data-bs-theme', t)", theme)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(
                    path=str(artifacts / f"worksheet-review-{name}-{theme}.png"),
                    animations="disabled",
                )
        sign(page, reviewer, "Review", "All entries and corrections checked")
        expect(page.locator("[data-signature-meaning=worksheet_submitted]")).to_have_count(2)
        expect(page.locator("[data-signature-meaning=worksheet_reviewed]")).to_have_count(1)
        page.goto(base + reverse("quality:lot_detail", args=[sample.lot_id]))
        records = page.locator('section[aria-labelledby="worksheets-heading"]')
        expect(records).to_contain_text("Synthetic guided record")
        records.get_by_role("link", name=re.compile("^WS-")).click()
        expect(page).to_have_url(worksheet_url)
        no_violations(page, errors)


def test_free_notes_need_no_method_and_a_cancelled_record_stays_readable(live_server, integrated):
    actor = integrated["people"]["analyst"]
    base = live_server.url
    with browser_page() as page:
        errors = []
        watch(page, errors)
        login(page, live_server, actor)
        url = open_sheet(page, base, "Synthetic development notes")
        link(page, "Record entry").click()
        dialog = page.locator("#vr-form-dialog.show")
        expect(dialog.get_by_text("Equipment used", exact=True)).to_have_count(0)
        field(dialog, "Note").fill("Revision reference confirmed")
        save(page, "Record entry")
        page.locator(".vr-page-actions").get_by_role("button", name="More").click()
        sign(page, actor, "Cancel", "Synthetic check no longer needed")
        expect(link(page, "Record entry")).to_have_count(0)
        expect(page.get_by_text("Revision reference confirmed").first).to_be_visible()
        page.goto(base + reverse("worksheets:list"))
        field(page, "Search").fill("development")
        pick(field(page, "Format"), label="Free-form")
        pick(field(page, "Status"), label="Cancelled")
        page.get_by_role("button", name="Apply", exact=True).click()
        page.get_by_role("link", name=re.compile("^WS-")).click()
        expect(page).to_have_url(url)
        expect(page.locator("[data-signature-meaning=worksheet_cancelled]")).to_have_count(1)
        no_violations(page, errors)
