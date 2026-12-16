"""A repair prevents result entry until a later check. Keep the record through correction."""

import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from helpers import browser_page, field, login, pick
from playwright.sync_api import expect
from test_calculation_bench_journey import INPUT_LABELS

from laboratory.models import EquipmentWork, ResourceUse
from laboratory.tests.conftest import people as people  # noqa: F401
from laboratory.tests.helpers import PASSWORD as LAB_PASSWORD
from laboratory.tests.test_instrument_checks import approve, draft
from tests.test_calculation_bench_journey import REPLICATES, assign_water, build_world
from tests.test_integrated_journey import PASSWORD


@pytest.mark.django_db(transaction=True)
def test_repair_check_use_correction_and_identity(
    live_server, people, django_user_model, artifacts
):
    world = build_world(django_user_model)
    test = assign_water(world)
    item = world["equipment"]
    approve(people, draft(people, item, blocks_use=False))
    detail = live_server.url + reverse("laboratory:equipment_detail", args=[item.pk])
    enter = live_server.url + reverse("analytical:observation_new", args=[test.pk])
    # Native inputs may omit a trailing :00. Exercise a value that must keep seconds.
    work_time = (timezone.localtime() - timedelta(minutes=2)).replace(second=34, microsecond=0)
    report = b"Synthetic equipment service report"
    with browser_page() as page:

        def observe():
            page.goto(enter)
            for code, label in INPUT_LABELS.items():
                page.get_by_label(re.compile(rf"^{label}\b")).fill(REPLICATES[0][code])
            page.get_by_label(re.compile(r"SYN-TITRATOR-01")).check()
            page.get_by_label(re.compile(r"SYN-KF-TITRANT-01")).check()
            page.get_by_label(re.compile(r"^Original record\b")).fill("SYN-EQUIPMENT-LOG-01")
            page.get_by_role("button", name="Record observation", exact=True).click()

        login(page, live_server, world["people"]["analyst"], PASSWORD)
        page.goto(detail)
        page.get_by_role("link", name="Record maintenance or repair").click()
        shown = page.locator("#vr-form-dialog.show")
        pick(field(shown, "Entry type"), "repair")
        performed = field(shown, "Work performed")
        expect(performed).to_have_attribute("placeholder", "YYYY-MM-DD HH:MM:SS")
        performed.fill(work_time.strftime("%Y-%m-%dT%H:%M:%S"))
        field(shown, "Work done").fill("Replaced the screen")
        field(shown, "Outside service").fill("Synthetic Service")
        field(shown, "Require a check or calibration before use").check()
        field(shown, "Service report").set_input_files(
            {"name": "synthetic.txt", "mimeType": "text/plain", "buffer": report}
        )
        shown.get_by_role("button", name="Record work").click()
        expect(page.get_by_text("After this repair", exact=False).first).to_be_visible()
        page.screenshot(path=str(artifacts / "equipment-work-hold.png"))
        observe()
        expect(page.get_by_text("After this repair", exact=False).first).to_be_visible()
        page.goto(detail)
        page.get_by_role("link", name="Record check", exact=True).click()
        field(shown, "Reference used").fill("SYN-WEIGHT-1")
        field(shown, "Reading").fill("100.005")
        shown.get_by_role("button", name="Record check", exact=True).click()
        expect(page.get_by_text("Instrument check passed.")).to_be_visible()
        observe()
        expect(page.get_by_text("0.25", exact=True).first).to_be_visible()

        page.goto(detail)
        table = page.locator('table[aria-labelledby="log-heading"]')
        expect(table.get_by_text("Use", exact=True)).to_be_visible()
        pick(field(page, "Entry type"), "repair")
        page.get_by_role("button", name="Filter", exact=True).click()
        expect(table.locator("tbody tr")).to_have_count(1)
        with page.expect_download() as download:
            table.get_by_role("link", name="synthetic.txt").click()
        assert download.value.path().read_bytes() == report
        table.get_by_role("link", name=re.compile("^Repair ")).click()
        page.get_by_role("link", name="Correct work").click()
        expect(performed).to_have_value(work_time.strftime("%Y-%m-%d %H:%M:%S"))
        performed.fill((work_time - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%S"))
        field(shown, "Reason for correction").fill("Time on the service report")
        shown.get_by_role("button", name="Save correction").click()
        expect(table.get_by_text("Corrected by Repair", exact=False)).to_be_visible()
        expect(table.get_by_text("Corrects Repair", exact=False)).to_be_visible()
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.screenshot(path=str(artifacts / "equipment-log-phone.png"), full_page=True)
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.locator('[data-vr-columns-for="laboratory.equipment_log"]').click()
        columns = page.get_by_role("dialog", name="Columns")
        expect(columns.get_by_role("checkbox", name="Entry", exact=True)).to_be_disabled()
        with page.expect_response("**/preferences/") as saved:
            columns.get_by_role("checkbox", name="When", exact=True).uncheck()
        assert saved.value.ok
        columns.get_by_role("button", name="Done").click()
        page.reload()
        when = table.get_by_role("columnheader", name="When", exact=True)
        expect(table).to_have_attribute("data-vr-grid-ready", "true")
        expect(when).to_have_count(0)
        page.get_by_role("button", name="Sign out", exact=True).click()
        login(page, live_server, people["quality"], LAB_PASSWORD)
        page.goto(detail)
        expect(table).to_have_attribute("data-vr-grid-ready", "true")
        expect(when).to_be_visible()
        page.locator(".vr-page-actions").get_by_role("button", name="More").click()
        page.get_by_role("link", name="Edit identity").click()
        field(shown, "Manufacturer").fill("Synthetic Instruments")
        field(shown, "Model").fill("Synthetic 100")
        field(shown, "Serial number").fill("SYN-1234")
        field(shown, "Reason").fill("Read the equipment nameplate")
        shown.get_by_role("button", name="Save identity").click()
        expect(page.get_by_text("Read the equipment nameplate")).to_be_visible()
        expect(page.get_by_text("SYN-1234").first).to_be_visible()
        page.screenshot(path=str(artifacts / "equipment-log-desktop.png"))

    first, second = EquipmentWork.objects.order_by("pk")
    assert second.corrects == first and second.report_id == first.report_id
    assert ResourceUse.objects.get(equipment=item).eligibility["equipment_work"]["work"] == first.pk
