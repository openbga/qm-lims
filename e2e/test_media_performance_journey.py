"""Browser journey: an analyst records the performance check of a selective agar against a
released reference medium (a productivity ratio, a selectivity factor with no growth on the
agar, an inhibition score and specificity, each at the minimum the procedure states), the record
shows each result in words beside the page help and on a phone, and a reviewer releases the agar
(synthetic data only)."""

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
from laboratory.models import GrowthPromotionCheck, ReagentLot
from laboratory.tests.helpers import PASSING_RESULTS, PASSWORD, PIN
from suppliers.models import Supplier

ROLES = {"analyst": ["analyst"], "analyst2": ["analyst"], "reviewer": ["reviewer"]}


def receive(people, supplier, identifier, name):
    today = timezone.localdate()
    return services.receive_reagent(
        actor=people["analyst"],
        reason="Synthetic receipt",
        identifier=identifier,
        kind="reagent",
        culture_medium=True,
        name=name,
        registered_supplier=supplier,
        lot_number=f"{identifier}-L1",
        received_on=today - timedelta(days=4),
        expiry_date=today + timedelta(days=60),
        storage_condition="2–8 °C, protected from light",
        assigned_purity=None,
        purity_unit="",
        certificate_ref=f"COA-{identifier}",
        certificate_url="",
    )


def released_reference(people, supplier):
    """A tryptone soya agar released on a pharmacopoeial check, recorded by another analyst."""
    lot = receive(people, supplier, "SYN-TSA-REF", "Synthetic tryptone soya agar")
    services.record_growth_check(
        actor=people["analyst2"],
        reagent=lot,
        read_on=timezone.localdate() - timedelta(days=1),
        procedure="SOP-MIC-012 v4",
        results=PASSING_RESULTS,
        expected_revision=ReagentLot.objects.get(pk=lot.pk).revision,
    )
    lot = ReagentLot.objects.get(pk=lot.pk)
    return services.release_reagent(
        actor=people["reviewer"],
        pin=PIN,
        reagent=lot,
        expected_revision=lot.revision,
        reason="Synthetic release",
    )


@pytest.mark.django_db(transaction=True)
def test_a_selective_agar_is_checked_against_a_reference_medium(
    live_server, django_user_model, artifacts
):
    people = {}
    for name, roles in ROLES.items():
        user = django_user_model.objects.create_user(
            f"mpj_{name}", password=PASSWORD, first_name="Synthetic", last_name=name.title()
        )
        user.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        set_pin(actor=user, pin=PIN, password=PASSWORD)
        people[name] = user
    supplier = Supplier.objects.create(
        code="syn-media",
        name="Synthetic Media Supplies",
        location="Synthetic Town, Nowhere",
        created_by=people["reviewer"],
    )
    reference = released_reference(people, supplier)
    agar = receive(people, supplier, "SYN-XLD-07", "Synthetic xylose lysine deoxycholate agar")
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))
        agar_url = f"{live_server.url}/laboratory/reagents/{agar.pk}/"

        def login(person):
            page.goto(f"{live_server.url}/accounts/login/")
            page.get_by_label(re.compile(r"^Username\b")).fill(person.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))

        def field(label, scope=None):
            return labelled(scope or page, label)

        def result(number):
            legend = page.locator("legend", has_text=re.compile(rf"^\s*Result {number}\s*$"))
            return page.locator("fieldset", has=legend)

        def organism(row, checks, name, strain, inoculum):
            pick(field("Checks", row), label=checks)
            field("Organism", row).fill(name)
            field("Strain", row).fill(strain)
            field("Incubation", row).fill("37 °C, 24 h")
            field("Inoculum", row).fill(inoculum)

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            login(people["analyst"])
            page.goto(agar_url)
            page.get_by_role("link", name="Record growth-promotion check", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            field("Procedure", dialog).fill("SOP-MIC-031 v2 (selective agars)")
            first = result(1)
            organism(
                first,
                "Productivity ratio against the reference medium",
                "Salmonella Typhimurium",
                "ATCC 14028",
                "100",
            )
            field("Colonies on each plate", first).fill("85, 90")
            field("Colonies on each plate of the reference medium", first).fill("100, 104")
            field("Minimum your procedure states", first).fill("0.5")
            second = result(2)
            organism(
                second,
                "Selectivity factor against the reference medium",
                "Enterococcus faecalis",
                "ATCC 29212",
                "100000",
            )
            pick(field("Highest dilution with growth on the reference medium", second), "5")
            pick(field("Highest dilution with comparable growth on this medium", second), "none")
            field("Minimum your procedure states", second).fill("2")
            # Without the lowest dilution tested and the reference medium, the entries come back
            # with the reasons.
            dialog.get_by_role("button", name="Record check", exact=True).click()
            expect(dialog.get_by_text("Result 1: name the reference medium")).to_be_visible()
            expect(field("Colonies on each plate", result(1))).to_have_value("85, 90")
            pick(
                field("Reference medium", dialog),
                label="SYN-TSA-REF · Synthetic tryptone soya agar",
            )
            dialog.get_by_role("button", name="Record check", exact=True).click()
            expect(dialog.get_by_text("the lowest dilution tested on the medium")).to_be_visible()
            pick(field("Lowest dilution tested on this medium", result(2)), "1")
            dialog.get_by_role("button", name="Add a result").click()
            organism(
                result(3),
                "Inhibition scored 0 to 2 (0 or 1 passes)",
                "Escherichia coli",
                "ATCC 25922",
                "10000",
            )
            pick(field("Observed", result(3)), label="Score 1, weak growth")
            dialog.get_by_role("button", name="Add a result").click()
            organism(
                result(4),
                "Specificity (colonies not typical of the target)",
                "Proteus mirabilis",
                "ATCC 12453",
                "1000",
            )
            pick(field("Observed", result(4)), label="Colonies not typical of the target")
            shots("media-performance-form")
            dialog.get_by_role("button", name="Record check", exact=True).click()
            expect(page.get_by_text("Growth-promotion check recorded: it passed.")).to_be_visible()
            # In the record, not in the page help, which can quote the same words.
            record = page.locator("#main")
            expect(
                record.get_by_text("Ratio 0.86: 175 colonies on the medium", exact=False)
            ).to_be_visible()
            expect(
                record.get_by_text("Factor at least 5: growth on the reference medium to 10⁻⁵")
            ).to_be_visible()
            # Beside the page help, what was found stays in view.
            help_panel = page.get_by_role("complementary", name="Page documentation", exact=True)
            if not help_panel.is_visible():
                page.get_by_role("button", name="Page documentation", exact=True).click()
            expect(help_panel).to_be_visible()
            page.reload()
            expect(page.get_by_role("cell", name="Score 1, weak growth")).to_be_visible()
            shots("media-performance-recorded-with-help")
            page.get_by_role("button", name="Page documentation", exact=True).click()
            page.get_by_role("button", name="Sign out", exact=True).click()

            login(people["reviewer"])
            page.goto(agar_url)
            page.get_by_role("link", name="Release for use", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog.get_by_text("SOP-MIC-031 v2 (selective agars)")).to_be_visible()
            field("Signing username").fill(people["reviewer"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Certificate, dates and performance check reviewed")
            page.get_by_role("button", name="Sign and review", exact=True).click()
            expect(page.get_by_text("Lot released for use.")).to_be_visible()
        finally:
            browser.close()

    assert not errors, errors
    agar = ReagentLot.objects.get(pk=agar.pk)
    assert agar.state == ReagentLot.State.RELEASED
    check = GrowthPromotionCheck.objects.get(lot=agar)
    assert check.passed and check.reference_medium_id == reference.pk
    assert [r["property"] for r in check.results] == [
        "productivity",
        "selectivity",
        "scored_inhibition",
        "specificity",
    ]
    assert check.results[0]["ratio"] == "0.86" and check.results[1]["factor"] == "5"
