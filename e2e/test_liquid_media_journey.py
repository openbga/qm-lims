"""Browser journey: a released diluent is checked in use after storage; the survival of the
test organism falls outside ±30 % of the start, so the check fails and the lot is not used; a
quality person finds the diluent was held too long and sets the check aside with a signature;
the analyst records a new check in use that passes (synthetic data only)."""

import re
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from core.models import ElectronicSignature
from core.services import set_pin
from laboratory import services
from laboratory.eligibility import reagent_eligibility
from laboratory.models import GrowthPromotionCheck, ReagentLot
from laboratory.tests.helpers import PASSWORD, PIN
from suppliers.models import Supplier

ROLES = {"analyst": ["analyst"], "reviewer": ["reviewer"], "quality": ["quality"]}
SURVIVAL = "Survival in a diluent or transport medium (within ±30 % of the start)"


def released_diluent(people):
    """A diluent bought ready to use, released on a passing check of its survival."""
    today = timezone.localdate()
    supplier = Supplier.objects.create(
        code="syn-diluents",
        name="Synthetic Diluent Supplies",
        location="Synthetic Town, Nowhere",
        created_by=people["quality"],
    )
    lot = services.receive_reagent(
        actor=people["analyst"],
        reason="Synthetic receipt",
        identifier="SYN-PSD-7",
        kind="reagent",
        culture_medium=True,
        name="Synthetic peptone salt diluent, 9 mL tubes",
        registered_supplier=supplier,
        lot_number="PSD-2026-7",
        received_on=today - timedelta(days=3),
        expiry_date=today + timedelta(days=90),
        storage_condition="2–25 °C",
        assigned_purity=None,
        purity_unit="",
        certificate_ref="COA-SYN-PSD-7",
        certificate_url="",
    )
    services.record_growth_check(
        actor=people["analyst"],
        reagent=lot,
        read_on=today,
        procedure="SOP-MIC-031 v2",
        results=[
            {
                "property": "survival",
                "organism": "Escherichia coli",
                "strain": "WDCM 00013",
                "incubation": "Held 45 min at 20–25 °C; plates 30 °C, 72 h",
                "inoculum": "10000",
                "initial_colonies": [98, 102],
                "colonies": [95, 99],
            }
        ],
        expected_revision=ReagentLot.objects.get(pk=lot.pk).revision,
    )
    lot = ReagentLot.objects.get(pk=lot.pk)
    return services.release_reagent(
        actor=people["reviewer"],
        pin=PIN,
        reagent=lot,
        expected_revision=lot.revision,
        reason="Certificate and survival of E. coli reviewed",
    )


@pytest.mark.django_db(transaction=True)
def test_a_diluent_in_use_fails_its_check_and_is_used_again_once_it_is_set_aside(
    live_server, django_user_model, artifacts
):
    people = {}
    for name, roles in ROLES.items():
        user = django_user_model.objects.create_user(
            f"lmj_{name}", password=PASSWORD, first_name="Synthetic", last_name=name.title()
        )
        user.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        set_pin(actor=user, pin=PIN, password=PASSWORD)
        people[name] = user
    lot = released_diluent(people)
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

        def record_in_use(start, after):
            page.goto(lot_url)
            page.locator(".vr-page-actions").get_by_role("button", name="More").click()
            page.get_by_role("link", name="Record check of medium in use", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            # The row starts from the check the lot was released on.
            row = result(1)
            expect(field("Organism", row)).to_have_value("Escherichia coli")
            field("Inoculum", row).fill("10000")
            field("Colonies on each plate at the start (t0)", row).fill(start)
            field("Colonies on each plate", row).fill(after)
            dialog.get_by_role("button", name="Record check", exact=True).click()

        try:
            login(people["analyst"])

            # After a month in storage the diluent kills a third of the organism.
            record_in_use("96, 104", "60, 62")
            expect(
                page.get_by_text("Check of the medium in use recorded: it failed.")
            ).to_be_visible()
            expect(page.get_by_text("Failed in use").first).to_be_visible()
            content = page.content()
            assert "it is not used" in content and "-39 %" in content
            actions = page.locator(".vr-page-actions")
            expect(actions.get_by_role("link", name="Record use", exact=True)).to_have_count(0)
            shots("liquid-media-in-use-failed")
            sign_out()

            # Quality finds the tubes were held three hours and sets the check aside.
            login(people["quality"])
            page.goto(lot_url)
            page.get_by_role("link", name=re.compile(r"^Set aside check read ")).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            expect(dialog.get_by_text("Medium in use", exact=True)).to_be_visible()
            field("Signing username").fill(people["quality"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Tubes held 3 h before plating, not 45 min: invalid")
            page.get_by_role("button", name="Sign and set aside", exact=True).click()
            expect(page.get_by_text("Growth-promotion check set aside")).to_be_visible()
            expect(page.get_by_text("Failed in use")).to_have_count(0)
            sign_out()

            # The analyst repeats the check in use; it passes.
            login(people["analyst"])
            record_in_use("101, 97", "92, 90")
            expect(
                page.get_by_text("Check of the medium in use recorded: it passed.")
            ).to_be_visible()
            assert "-8.1 %" in page.content()
            shots("liquid-media-in-use-passed")
            # A survival result needs as many plates after holding as at the start.
            page.locator(".vr-page-actions").get_by_role("button", name="More").click()
            page.get_by_role("link", name="Record check of medium in use", exact=True).click()
            dialog = page.get_by_role("dialog")
            pick(field("Checks", result(1)), label=SURVIVAL)
            field("Inoculum", result(1)).fill("10000")
            field("Colonies on each plate at the start (t0)", result(1)).fill("96, 104")
            field("Colonies on each plate", result(1)).fill("90")
            dialog.get_by_role("button", name="Record check", exact=True).click()
            expect(dialog.get_by_text("as many plates after holding")).to_be_visible()
        finally:
            browser.close()

    assert not errors, errors
    checks = list(GrowthPromotionCheck.objects.filter(lot=lot, purpose="in_use").order_by("pk"))
    assert [(c.state, c.passed) for c in checks] == [("set_aside", False), ("recorded", True)]
    assert (
        ElectronicSignature.objects.get(
            object_type="laboratory.growthpromotioncheck", object_id=str(checks[0].pk)
        ).signer
        == people["quality"]
    )
    finding = reagent_eligibility(ReagentLot.objects.get(pk=lot.pk))
    assert finding.ok and finding.evidence["in_use_check"] == checks[1].pk
