"""Browser journey: a batch of a selective agar is checked for sterility on uninoculated plates,
which does not release it; its ecometric growth index is recorded for a target and a non-target
organism, and a reviewer releases it; once in use, the sterility of plates incubated alongside
fails and the lot is not used (synthetic data only)."""

import re
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from core.services import set_pin
from laboratory import services
from laboratory.eligibility import reagent_eligibility
from laboratory.models import GrowthPromotionCheck, ReagentLot
from laboratory.tests.helpers import PASSWORD, PIN
from suppliers.models import Supplier

ROLES = {"analyst": ["analyst"], "reviewer": ["reviewer"]}
STERILITY = "Sterility of the uninoculated medium (no organism)"
ECOMETRIC = "Ecometric growth index (at least the index stated)"
ECOMETRIC_BACKGROUND = "Ecometric growth index of a non-target organism (at most stated)"


def received_agar(people):
    """A selective agar bought ready to use, awaiting release."""
    today = timezone.localdate()
    supplier = Supplier.objects.create(
        code="syn-agar-plates",
        name="Synthetic Agar Plates",
        location="Synthetic Town, Nowhere",
        created_by=people["reviewer"],
    )
    return services.receive_reagent(
        actor=people["analyst"],
        reason="Synthetic receipt",
        identifier="SYN-VRBG-3",
        kind="reagent",
        culture_medium=True,
        name="Synthetic violet red bile glucose agar, 90 mm plates",
        registered_supplier=supplier,
        lot_number="VRBG-2026-3",
        received_on=today - timedelta(days=2),
        expiry_date=today + timedelta(days=60),
        storage_condition="2–8 °C",
        assigned_purity=None,
        purity_unit="",
        certificate_ref="COA-SYN-VRBG-3",
        certificate_url="",
    )


@pytest.mark.django_db(transaction=True)
def test_a_medium_checked_for_sterility_is_released_on_its_growth_index(
    live_server, django_user_model, artifacts
):
    people = {}
    for name, roles in ROLES.items():
        user = django_user_model.objects.create_user(
            f"stj_{name}", password=PASSWORD, first_name="Synthetic", last_name=name.title()
        )
        user.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        set_pin(actor=user, pin=PIN, password=PASSWORD)
        people[name] = user
    lot = received_agar(people)
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))
        lot_url = f"{live_server.url}/laboratory/reagents/{lot.pk}/"

        def login(person):
            page.goto(f"{live_server.url}/accounts/login/")
            page.get_by_label(re.compile(r"^Username\b")).fill(person.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))

        def sign_out():
            page.get_by_role("button", name="Sign out", exact=True).click()

        def field(label, scope=None):
            return labelled(scope or page, label)

        def result(number):
            legend = page.locator("legend", has_text=re.compile(rf"^\s*Result {number}\s*$"))
            return page.locator("fieldset", has=legend)

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        def sterility(number, units, grown, incubation="30–35 °C, 3 days"):
            row = result(number)
            pick(field("Checks", row), label=STERILITY)
            field("Incubation", row).fill(incubation)
            field("Units incubated", row).fill(units)
            field("Units with growth", row).fill(grown)
            field("Maximum your procedure states", row).fill("0")

        def ecometric(number, label, organism, strain, inoculum, index, limit):
            row = result(number)
            pick(field("Checks", row), label=label)
            field("Organism", row).fill(organism)
            field("Strain", row).fill(strain)
            field("Incubation", row).fill("37 °C, 24 h")
            field("Inoculum", row).fill(inoculum)
            field("Absolute growth index", row).fill(index)
            bound = "Minimum" if label == ECOMETRIC else "Maximum"
            field(f"{bound} your procedure states", row).fill(limit)

        def open_check(link, more=False):
            page.goto(lot_url)
            if more:
                page.locator(".vr-page-actions").get_by_role("button", name="More").click()
            page.get_by_role("link", name=link, exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            field("Procedure", dialog).fill("SOP-MIC-031 v1")
            return dialog

        try:
            login(people["analyst"])

            # Ten uninoculated plates of the batch stay clean: sterility passes, and alone it
            # does not release the medium.
            dialog = open_check("Record growth-promotion check")
            sterility(1, "10", "0")
            dialog.get_by_role("button", name="Record check", exact=True).click()
            expect(page.get_by_text("Growth-promotion check recorded: it passed.")).to_be_visible()
            expect(page.get_by_text("Culture medium checked for sterility only")).to_be_visible()
            expect(page.get_by_text("0 of 10 units with growth; passes with none")).to_be_visible()
            assert "None CFU" not in page.content()

            # The growth index of a target and of a background organism. A sterility row that
            # names an organism is refused and the entries are kept.
            dialog = open_check("Record growth-promotion check")
            ecometric(1, ECOMETRIC, "Escherichia coli", "WDCM 00013", "1000", "4.5", "4")
            ecometric(2, ECOMETRIC_BACKGROUND, "Bacillus cereus", "WDCM 00001", "1000", "1", "2")
            dialog.get_by_role("button", name="Add a result").click()
            sterility(3, "5", "0", incubation="20–25 °C, 5 days")
            field("Organism", result(3)).fill("Escherichia coli")
            dialog.get_by_role("button", name="Record check", exact=True).click()
            expect(dialog.get_by_text("names no organism, strain or inoculum")).to_be_visible()
            expect(field("Absolute growth index", result(1))).to_have_value("4.5")
            field("Organism", result(3)).fill("")
            dialog.get_by_role("button", name="Record check", exact=True).click()
            expect(page.get_by_text("Growth-promotion check recorded: it passed.")).to_be_visible()
            expect(page.get_by_text("Absolute growth index 4.5; at least 4 passes")).to_be_visible()
            shots("media-sterility-ecometric")
            sign_out()

            # A reviewer who recorded neither check releases the medium.
            login(people["reviewer"])
            page.goto(lot_url)
            page.get_by_role("link", name="Release for use", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            field("Signing username").fill(people["reviewer"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Certificate, sterility and growth index reviewed")
            page.get_by_role("button", name="Sign and review", exact=True).click()
            expect(page.get_by_text("Lot released for use.")).to_be_visible()
            sign_out()

            # In use, one of twenty plates incubated alongside grows: the lot is not used.
            login(people["analyst"])
            dialog = open_check("Record check of medium in use", more=True)
            # The rows start from the latest check; the sterility row keeps its allowance.
            expect(field("Maximum your procedure states", result(3))).to_have_value("0")
            expect(field("Units incubated", result(3))).to_have_value("")
            field("Units incubated", result(3)).fill("20")
            field("Units with growth", result(3)).fill("1")
            dialog.get_by_role("button", name="Record check", exact=True).click()
            expect(
                page.get_by_text("Check of the medium in use recorded: it failed.")
            ).to_be_visible()
            expect(page.get_by_text("Failed in use").first).to_be_visible()
            expect(page.get_by_text("1 of 20 units with growth; passes with none")).to_be_visible()
            shots("media-sterility-in-use-failed")
        finally:
            browser.close()

    assert not errors, errors
    lot = ReagentLot.objects.get(pk=lot.pk)
    assert lot.state == ReagentLot.State.RELEASED
    checks = list(GrowthPromotionCheck.objects.filter(lot=lot).order_by("pk"))
    assert [(c.purpose, c.passed) for c in checks] == [
        ("release", True),
        ("release", True),
        ("in_use", False),
    ]
    assert [r["property"] for r in checks[2].results] == ["sterility"]
    finding = reagent_eligibility(lot)
    assert not finding.ok
