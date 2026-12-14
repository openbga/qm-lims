"""Trace a guided step from Resource use into an open equipment assessment."""

import re

import pytest
from django.urls import reverse
from helpers import browser_page, expect_form, login, no_violations, watch
from playwright.sync_api import expect

from tests.test_impact_assessment import begin
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from worksheets.tests.test_links import assign, checklist, open_sheet, record
from worksheets.tests.test_services import ready_equipment


@pytest.mark.django_db(transaction=True)
def test_find_equipment_use_recorded_on_a_worksheet_after_start(live_server, integrated):
    data = integrated
    test = assign(data)
    data["balance"] = ready_equipment(data["people"])
    assessment = begin(data)
    sheet = open_sheet(data, test, checklist(data), title="Synthetic housing check")
    record(sheet, equipment_ids=[data["balance"].pk])
    base = live_server.url
    path = base + reverse("impact:detail", args=[assessment.pk])
    errors = []
    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, data["people"]["approver"])
        page.goto(base + reverse("laboratory:use_list"))
        page.locator(".vr-main input[name=q]").fill(sheet.identifier.lower())
        page.get_by_role("button", name="Apply", exact=True).click()
        expect(page).to_have_url(re.compile(r"[?&]q=ws-\d+"))
        page.get_by_role("link", name=f"{sheet.identifier} · {sheet.title}").click()
        expect(page).to_have_url(base + reverse("worksheets:detail", args=[sheet.pk]))
        no_violations(page, errors)

        page.goto(path)
        find = page.get_by_role("link", name="Find affected records", exact=True)
        find.click()
        expect_form(page, base + reverse("impact:find", args=[assessment.pk]))
        dialog = page.locator("#vr-form-dialog.show")
        expect(dialog).to_contain_text(f"on worksheet {sheet.identifier} for this test")
        dialog.get_by_role("button", name="Add 2 record(s)", exact=True).click()
        expect(page.get_by_text("2 record(s) added to").first).to_be_visible()
        expect(find).to_have_count(0)
        expect(page.get_by_role("link", name="Record decision", exact=True)).to_have_count(2)
        for name, pk in (("analytical:test_detail", test.pk), ("quality:lot_detail", test.lot_id)):
            href = reverse(name, args=[pk])
            expect(page.locator(f'table a[href="{href}"]')).to_have_count(1)
        no_violations(page, errors)
