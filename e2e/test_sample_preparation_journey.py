"""Record both sources, follow linked changes and read the evidence as a reviewer."""

import re

import pytest
from django.urls import reverse
from helpers import DESKTOP, browser_page, expect_form, field, login, no_violations, watch
from playwright.sync_api import expect

from catalog.tests.conftest import people  # noqa: F401
from catalog.tests.factories import PASSWORD
from sampling.tests.test_aliquots import received, take  # noqa: F401
from sampling.tests.test_services import ready  # noqa: F401


@pytest.mark.django_db(transaction=True)
def test_record_correct_and_withdraw_a_preparation(
    live_server,
    people,  # noqa: F811
    received,  # noqa: F811
    artifacts,
):
    sample = received["sample"]
    aliquot = take(people, received, purpose="Dimensional inspection", container="Tray 2")

    def url(name, pk):
        return live_server.url + reverse("sampling:" + name, args=[pk])

    with browser_page() as page:
        errors = []
        watch(page, errors)
        main = page.locator(".vr-main")
        dialog = page.locator("#vr-form-dialog.show")
        header = page.locator(".vr-page-actions")

        left = (
            main.get_by_text("Left after aliquots and tests", exact=True)
            .locator("..")
            .locator("dd")
        )

        def check_layout(label):
            is_form = dialog.is_visible()
            for viewport in (DESKTOP, {"width": 390, "height": 844}):
                page.set_viewport_size(viewport)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), label
                if is_form:
                    assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth"), label
                page.screenshot(
                    path=str(artifacts / f"sample-preparation-{label}-{viewport['width']}.png"),
                    full_page=not is_form,
                )
            page.set_viewport_size(DESKTOP)

        def open_action(name, more=True):
            if more:
                header.get_by_role("button", name="More", exact=True).click()
            header.get_by_role("link", name=name, exact=True).click()

        def submit(name, reason):
            field(dialog, "Reason").fill(reason)
            dialog.get_by_role("button", name=name, exact=True).click()
            expect(dialog).to_be_hidden()
            expect(main).to_contain_text(reason)
            expect(page).to_have_url(re.compile(r"/sampling/preparations/\d+/$"))
            return int(page.url.rstrip("/").split("/")[-1])

        def record(source, pk, procedure):
            page.goto(url(source + "_detail", pk))
            open_action("Record preparation")
            expect_form(page, url(source + "_prepare", pk))
            field(dialog, "Procedure reference").fill(procedure)
            field(dialog, "Procedure version").fill("2")
            field(dialog, "Work performed").fill("Marked the reference face of the part.")
            check_layout(f"new-{source}")
            item = submit("Record preparation", "Synthetic fixture inspection")
            expect(main).to_contain_text(procedure)
            expect(main).to_contain_text("Current")
            return item

        login(page, live_server, people["analyst"], PASSWORD)
        first = record("sample", sample.pk, "SYN-PART")
        open_action("Correct preparation", more=False)
        expect_form(page, url("preparation_correct", first))
        expect(field(dialog, "Procedure reference")).to_have_value("SYN-PART")
        expect(field(dialog, "Reason")).to_be_empty()
        field(dialog, "Procedure version").fill("3")
        check_layout("correct")
        second = submit("Correct preparation", "Transcribed an earlier version")
        main.get_by_role("link", name=f"PREP-{first}", exact=True).click()
        expect(main).to_contain_text("Superseded")
        main.get_by_role("link", name=f"PREP-{second}", exact=True).click()
        open_action("Withdraw preparation")
        expect_form(page, url("preparation_withdraw", second))
        expect(dialog).to_contain_text("SYN-PART")
        check_layout("withdraw")
        page.set_viewport_size({"width": 390, "height": 844})
        last = submit("Withdraw preparation", "Entered against the wrong source")
        expect(main).to_contain_text("Withdrawn")
        assert last != second
        page.set_viewport_size(DESKTOP)

        current = record("aliquot", aliquot.pk, "SYN-CHECK")
        expect(main).to_contain_text(aliquot.identifier)
        page.goto(url("aliquot_detail", aliquot.pk))
        expect(left).to_have_text("10 g")
        expect(
            main.get_by_role("link", name="Withdraw", exact=True, include_hidden=True)
        ).to_have_count(0)
        expect(main.get_by_role("link", name=f"PREP-{current}", exact=True)).to_be_visible()
        page.get_by_role("button", name="Sign out", exact=True).click()

        login(page, live_server, people["reviewer"], PASSWORD)
        page.goto(url("sample_detail", sample.pk))
        expect(left).to_have_text("45.5 g")
        section = main.locator("section", has=page.get_by_role("heading", name="Preparations"))
        expect(section.locator("tbody tr")).to_have_count(4)
        expect(section).to_contain_text("Superseded")
        expect(section).to_contain_text("Withdrawn")
        expect(section).to_contain_text("Current")
        check_layout("history")
        section.get_by_role("link", name=f"PREP-{current}", exact=True).click()
        expect(page).to_have_url(url("preparation_detail", current))
        expect(main).to_contain_text("SYN-CHECK")
        for name in ("Correct preparation", "Withdraw preparation"):
            expect(main.get_by_role("link", name=name, include_hidden=True)).to_have_count(0)
        check_layout("detail")
        no_violations(page, errors)
