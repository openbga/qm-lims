"""Browser journey: a culture medium awaiting release fails its growth-promotion check, a quality
person sets the check aside with a signature (the inoculum was out of range), the analyst
records a new check that passes, and a reviewer releases the medium (synthetic data only)."""

import re
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from core.models import AuditEvent, ElectronicSignature
from core.services import set_pin
from laboratory import services
from laboratory.models import GrowthPromotionCheck, ReagentLot
from laboratory.tests.helpers import PASSWORD, PIN
from suppliers.models import Supplier

ROLES = {"analyst": ["analyst"], "reviewer": ["reviewer"], "quality": ["quality"]}


def received_agar(people):
    today = timezone.localdate()
    supplier = Supplier.objects.create(
        code="syn-media",
        name="Synthetic Media Supplies",
        location="Synthetic Town, Nowhere",
        created_by=people["quality"],
    )
    return services.receive_reagent(
        actor=people["analyst"],
        reason="Synthetic receipt",
        identifier="SYN-TSA-31",
        kind="reagent",
        culture_medium=True,
        name="Synthetic casein soya bean digest agar plates",
        registered_supplier=supplier,
        lot_number="TSA-2026-31",
        received_on=today - timedelta(days=4),
        expiry_date=today + timedelta(days=60),
        storage_condition="2–8 °C, protected from light",
        assigned_purity=None,
        purity_unit="",
        certificate_ref="COA-SYN-TSA-31",
        certificate_url="",
    )


@pytest.mark.django_db(transaction=True)
def test_a_culture_medium_is_released_on_a_passing_growth_promotion_check(
    live_server, django_user_model, artifacts
):
    people = {}
    for name, roles in ROLES.items():
        user = django_user_model.objects.create_user(
            f"gpj_{name}", password=PASSWORD, first_name="Synthetic", last_name=name.title()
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

        def counted(number, organism, strain, inoculum, colonies, days="3"):
            row = result(number)
            pick(field("Checks", row), label="Growth on a solid medium, counted")
            field("Organism", row).fill(organism)
            field("Strain", row).fill(strain)
            field("Incubation", row).fill(f"30–35 °C, {days} days")
            field("Inoculum", row).fill(inoculum)
            field("Colonies on each plate", row).fill(colonies)

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        def record_check(rows, procedure="SOP-MIC-012 v4"):
            page.goto(lot_url)
            page.get_by_role("link", name="Record growth-promotion check", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            field("Procedure", dialog).fill(procedure)
            rows()
            dialog.get_by_role("button", name="Record check", exact=True).click()

        try:
            # The analyst records the check; one organism grows far less than inoculated.
            login(people["analyst"])
            page.goto(lot_url)
            expect(
                page.get_by_text("Culture medium with no growth-promotion check")
            ).to_be_visible()

            def failing():
                counted(1, "Staphylococcus aureus", "ATCC 6538", "52", "44, 46")
                counted(2, "Bacillus subtilis", "ATCC 6633", "60", "21")
                # An inoculum above 100 CFU is refused and the entries are kept.
                field("Inoculum", result(2)).fill("160")

            record_check(failing)
            dialog = page.get_by_role("dialog")
            expect(dialog.get_by_text("Result 2: a check of growth")).to_be_visible()
            expect(field("Organism", result(2))).to_have_value("Bacillus subtilis")
            field("Inoculum", result(2)).fill("60")
            dialog.get_by_role("button", name="Record check", exact=True).click()
            expect(page.get_by_text("Growth-promotion check recorded: it failed.")).to_be_visible()
            expect(page.get_by_text("35 % of the inoculum (60 CFU)")).to_be_visible()
            # Beside the page help the results table is narrower: what was found stays shown.
            help_panel = page.get_by_role("complementary", name="Page documentation", exact=True)
            if not help_panel.is_visible():
                page.get_by_role("button", name="Page documentation", exact=True).click()
            expect(help_panel).to_be_visible()
            # The page opened with the help already shown, as the person left it.
            page.reload()
            expect(help_panel).to_be_visible()
            expect(page.get_by_text("35 % of the inoculum (60 CFU)")).to_be_visible()
            expect(page.get_by_text("21 CFU (plate 21)")).to_be_visible()
            shots("growth-check-failed-with-help")
            page.get_by_role("button", name="Page documentation", exact=True).click()
            expect(help_panel).not_to_be_visible()
            shots("growth-check-failed")
            sign_out()

            # Quality finds the inoculum's count was wrong and sets the check aside.
            login(people["quality"])
            page.goto(lot_url)
            page.get_by_role("link", name=re.compile(r"^Set aside check read ")).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            expect(dialog.get_by_text("Bacillus subtilis ATCC 6633")).to_be_visible()
            field("Signing username").fill(people["quality"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Inoculum suspension recounted at 160 CFU: invalid")
            page.get_by_role("button", name="Sign and set aside", exact=True).click()
            expect(page.get_by_text("Growth-promotion check set aside")).to_be_visible()
            sign_out()

            # The analyst records a new check, starting a third result on request.
            login(people["analyst"])

            def passing():
                counted(1, "Staphylococcus aureus", "ATCC 6538", "52", "44, 46")
                counted(2, "Bacillus subtilis", "ATCC 6633", "48", "41")
                page.get_by_role("dialog").get_by_role("button", name="Add a result").click()
                expect(result(3)).to_be_visible()
                counted(3, "Candida albicans", "ATCC 10231", "38", "30, 33", days="5")

            record_check(passing)
            expect(page.get_by_text("Growth-promotion check recorded: it passed.")).to_be_visible()
            expect(
                page.get_by_text("A growth-promotion check of this culture medium passed")
            ).to_be_visible()
            shots("growth-check-passed")
            sign_out()

            # A reviewer who recorded neither releases the medium.
            login(people["reviewer"])
            page.goto(lot_url)
            page.get_by_role("link", name="Release for use", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog.get_by_text("SOP-MIC-012 v4")).to_be_visible()
            field("Signing username").fill(people["reviewer"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Certificate, dates and growth promotion reviewed")
            page.get_by_role("button", name="Sign and review", exact=True).click()
            expect(page.get_by_text("Lot released for use.")).to_be_visible()
            shots("growth-check-released")
        finally:
            browser.close()

    assert not errors, errors
    lot = ReagentLot.objects.get(pk=lot.pk)
    assert lot.state == ReagentLot.State.RELEASED
    checks = list(GrowthPromotionCheck.objects.filter(lot=lot).order_by("pk"))
    assert [(c.state, c.passed) for c in checks] == [("set_aside", False), ("recorded", True)]
    assert len(checks[1].results) == 3 and checks[1].recorded_by == people["analyst"]
    assert (
        ElectronicSignature.objects.get(
            object_type="laboratory.growthpromotioncheck", object_id=str(checks[0].pk)
        ).signer
        == people["quality"]
    )
    assert AuditEvent.objects.filter(action="reagent.growth_check_recorded").count() == 2
