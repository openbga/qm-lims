"""A volumetric solution prepared from two lots, in Chromium: an analyst lists each lot used with
the quantity taken (adding a row for the second), is refused a last day of use later than the
earliest the lots allow with the entries kept, records the solution with the calculated day, a
reviewer releases it, the solution waits for its standardization, and the analyst records the
factor, which the lot page then shows; the lot it was made from lists the preparation (synthetic
data only)."""

import re
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from core.models import AuditEvent
from core.services import set_pin
from laboratory.models import ReagentLot
from laboratory.tests.helpers import PASSWORD, PIN, make_reagent

ROLES = {"analyst": ["analyst"], "reviewer": ["reviewer"], "quality": ["quality"]}


@pytest.mark.django_db(transaction=True)
def test_a_volumetric_solution_is_prepared_from_two_lots_and_standardized(
    live_server, django_user_model, artifacts
):
    people = {}
    for name, roles in ROLES.items():
        user = django_user_model.objects.create_user(
            f"prep_{name}", password=PASSWORD, first_name="Synthetic", last_name=name.title()
        )
        user.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        set_pin(actor=user, pin=PIN, password=PASSWORD)
        people[name] = user
    today = timezone.localdate()
    acid = make_reagent(
        people, "SYN-HCL-37", name="Synthetic hydrochloric acid 37 %", expiry_days=200
    )
    water = make_reagent(people, "SYN-WATER-1", name="Synthetic purified water", expiry_days=20)
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))

        def goto(name, *args):
            page.goto(live_server.url + reverse(name, args=args))

        def login(person):
            goto("login")
            page.get_by_label(re.compile(r"^Username\b")).fill(person.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))

        def sign_out():
            page.get_by_role("button", name="Sign out", exact=True).click()

        def field(label, scope=None):
            return labelled(scope or page, label)

        def row(number):
            legend = page.locator("legend", has_text=re.compile(rf"^\s*Lot used {number}\s*$"))
            return page.locator("fieldset", has=legend)

        def fact(label):
            name = page.locator("dt", has_text=re.compile(rf"^\s*{re.escape(label)}\s*$"))
            return page.locator("dl.vr-facts > div", has=name)

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            # The analyst records the solution with both lots and their quantities.
            login(people["analyst"])
            goto("laboratory:reagent_list")
            page.get_by_role("link", name="New prepared solution").first.click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            field("Identifier", dialog).fill("SYN-VS-HCL-01")
            field("Name", dialog).fill("Synthetic 0.1 M hydrochloric acid")
            field("Batch number", dialog).fill("VS-2026-07")
            field("Storage condition", dialog).fill("15–25 °C, tightly closed")
            field("Volumetric solution", dialog).check()
            expect(field("Prepared on", dialog)).to_have_value(today.isoformat())
            field("Period from preparation", dialog).fill("90")
            pick(field("Lot used", row(1)), label="SYN-HCL-37 · Synthetic hydrochloric acid 37 %")
            field("Quantity taken", row(1)).fill("8.3")
            field("Unit", row(1)).fill("mL")
            pick(field("Lot used", row(2)), label="SYN-WATER-1 · Synthetic purified water")
            field("Quantity taken", row(2)).fill("991.7")
            field("Unit", row(2)).fill("mL")
            # A third row is added on request; left blank, it is ignored.
            dialog.get_by_role("button", name="Add a lot").click()
            expect(row(3)).to_be_visible()
            # Asking for a day later than the water's last day keeps the entries and says why.
            field("Earlier last day of use", dialog).fill((today + timedelta(days=30)).isoformat())
            field("Reason", dialog).fill("Synthetic preparation for titration")
            shots("prepared-solution-form")
            dialog.get_by_role("button", name="Record solution", exact=True).click()
            expect(
                dialog.get_by_text("cannot outlive the lots it was prepared from")
            ).to_be_visible()
            expect(dialog.get_by_text("last day of use of lot SYN-WATER-1")).to_be_visible()
            expect(field("Quantity taken", row(2))).to_have_value("991.7")
            field("Earlier last day of use", dialog).fill("")
            dialog.get_by_role("button", name="Record solution", exact=True).click()
            last_day = water.last_use_on
            expect(
                page.get_by_text(f"Solution recorded, last day of use {last_day.isoformat()}")
            ).to_be_visible()
            solution_url = page.url
            expect(fact("Last day of use")).to_contain_text("(last day of use of SYN-WATER-1)")
            expect(fact("Period from preparation")).to_contain_text("90 days")
            expect(fact("Factor")).to_contain_text("Not standardized")
            used = page.locator("section, .card", has=page.get_by_text("Lots used", exact=True))
            expect(used.locator("tbody tr")).to_have_count(2)
            expect(used.locator("tbody tr").first).to_contain_text("8.3 mL")
            expect(page.get_by_role("link", name="Record standardization")).to_be_visible()
            sign_out()

            # A reviewer releases it; it still waits for its standardization.
            login(people["reviewer"])
            page.goto(solution_url)
            page.get_by_role("link", name="Release for use", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            field("Signing username").fill(people["reviewer"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Preparation record and lots checked")
            page.get_by_role("button", name="Sign and review", exact=True).click()
            expect(page.get_by_text("Lot released for use.")).to_be_visible()
            expect(page.get_by_text("no standardization recorded").first).to_be_visible()
            sign_out()

            # The analyst records the standardization; the factor is shown.
            login(people["analyst"])
            page.goto(solution_url)
            shots("prepared-solution-not-standardized")
            page.get_by_role("link", name="Record standardization", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(field("Standardized on", dialog)).to_have_value(today.isoformat())
            field("Factor", dialog).fill("1.0023")
            field("How it was standardized", dialog).fill(
                "Against synthetic sodium carbonate PS-7, three titrations, mean factor"
            )
            dialog.get_by_role("button", name="Record standardization", exact=True).click()
            expect(page.get_by_text("Standardization recorded; factor 1.0023.")).to_be_visible()
            expect(fact("Factor")).to_contain_text(f"1.0023, standardized on {today.isoformat()}")
            expect(page.get_by_text("no standardization recorded")).to_have_count(0)
            shots("prepared-solution-standardized")

            # The lot it was made from lists the preparation and the quantity taken.
            goto("laboratory:reagent_detail", acid.pk)
            made = page.locator(
                "section, .card", has=page.get_by_text("Preparations from this lot", exact=True)
            )
            expect(made.get_by_role("link", name="SYN-VS-HCL-01")).to_be_visible()
            expect(made).to_contain_text("8.3 mL")
        finally:
            browser.close()

    solution = ReagentLot.objects.get(identifier="SYN-VS-HCL-01")
    assert solution.volumetric and solution.state == "released"
    assert solution.period_days == 90 and solution.last_use_on == water.last_use_on
    assert [(c.source_id, c.quantity, c.unit) for c in solution.components.all()] == [
        (acid.pk, Decimal("8.300000"), "mL"),
        (water.pk, Decimal("991.700000"), "mL"),
    ]
    assert solution.standardizations.get().factor == Decimal("1.002300")
    actions = list(
        AuditEvent.objects.filter(object_type="laboratory.reagentlot", object_id=str(solution.pk))
        .order_by("occurred_at")
        .values_list("action", flat=True)
    )
    assert actions == ["reagent.prepared", "signed.reviewed", "reagent.standardized"]
    assert errors == []
