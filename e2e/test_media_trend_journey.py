"""A trend chart of media performance, in Chromium: quality creates the chart of the productivity
ratio of E. coli on a tryptone soya agar from the checks of its earlier lots, enters limits that
another quality person approves with a signature, a later lot's ratio above them raises an
out-of-trend alert shown on the lot's page and its release page without holding the release, and
quality evaluates it: one person records the findings, another concludes with a signature
(synthetic data only)."""

import re
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, db_call, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from core.services import set_pin
from laboratory import services
from laboratory.models import ReagentLot
from laboratory.tests.helpers import PASSING_RESULTS, PASSWORD, PIN
from suppliers.models import Supplier
from trending.models import Chart, Evaluation, Limits

ROLES = {
    "analyst": ["analyst"],
    "analyst2": ["analyst"],
    "reviewer": ["reviewer"],
    "quality": ["quality"],
    "quality2": ["quality"],
}
MEDIUM = "Synthetic tryptone soya agar"


def receive(people, supplier, identifier, name=MEDIUM, days=60):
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
        received_on=today - timedelta(days=days),
        expiry_date=today + timedelta(days=60),
        storage_condition="2–8 °C, protected from light",
        assigned_purity=None,
        purity_unit="",
        certificate_ref=f"COA-{identifier}",
        certificate_url="",
    )


def check(people, lot, reference, colonies, days_ago):
    return services.record_growth_check(
        actor=people["analyst"],
        reagent=lot,
        read_on=timezone.localdate() - timedelta(days=days_ago),
        procedure="SOP-MIC-040 v1",
        results=[
            {
                "property": "productivity",
                "organism": "Escherichia coli",
                "strain": "ATCC 8739",
                "incubation": "30–35 °C, 24 h",
                "inoculum": "100",
                "colonies": [colonies],
                "reference_colonies": [100],
                "minimum": "0.7",
            }
        ],
        reference_medium=reference,
        expected_revision=ReagentLot.objects.get(pk=lot.pk).revision,
    )


def reference_medium(people, supplier):
    lot = receive(people, supplier, "SYN-REF-01", "Synthetic reference agar", days=90)
    services.record_growth_check(
        actor=people["analyst2"],
        reagent=lot,
        read_on=timezone.localdate() - timedelta(days=80),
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
def test_a_media_chart_raises_an_alert_that_quality_evaluates(
    live_server, django_user_model, artifacts
):
    people = {}
    for name, roles in ROLES.items():
        user = django_user_model.objects.create_user(
            f"mtj_{name}", password=PASSWORD, first_name="Synthetic", last_name=name.title()
        )
        user.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        set_pin(actor=user, pin=PIN, password=PASSWORD)
        people[name] = user
    supplier = Supplier.objects.create(
        code="syn-media-trend",
        name="Synthetic Media Supplies",
        location="Synthetic Town, Nowhere",
        created_by=people["quality"],
    )
    reference = reference_medium(people, supplier)
    for number, colonies in enumerate([90, 93, 88, 91, 89], start=1):
        lot = receive(people, supplier, f"SYN-TSA-{number:02d}")
        check(people, lot, reference, colonies, days_ago=40 - number)
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))

        def login(person):
            page.goto(live_server.url + reverse("login"))
            page.get_by_label(re.compile(r"^Username\b")).fill(person.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))

        def sign_out():
            page.get_by_role("button", name="Sign out", exact=True).click()

        def field(label):
            return labelled(page, label)

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        def sign(person, button):
            expect(page.get_by_role("dialog")).to_be_visible()
            field("Signing username").fill(person.username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Synthetic signature")
            page.get_by_role("button", name=button, exact=True).click()

        try:
            # Quality creates the chart from the Trends list and enters the limits.
            login(people["quality"])
            page.get_by_role("navigation").get_by_role("link", name="Trends").click()
            page.get_by_role(
                "link", name="New trend chart of media performance", exact=True
            ).click()
            last_read = (timezone.localdate() - timedelta(days=35)).isoformat()
            pick(
                field("Medium, organism and quantity"),
                label=f"{MEDIUM} · Escherichia coli ATCC 8739 · Productivity ratio · 5 results, "
                f"last read {last_read}",
            )
            field("Reason").fill("Batch-to-batch trending of the agar")
            page.get_by_role("button", name="Create chart", exact=True).click()
            expect(page.get_by_text(re.compile(r"TC-\d+ created\."))).to_be_visible()
            expect(page.locator("svg.vr-trend-plot")).to_be_visible()
            chart_url = page.url
            page.get_by_role("link", name="Draft limits", exact=True).click()
            page.get_by_label("Entered", exact=True).check()
            field("Center line").fill("0.9")
            field("Standard deviation (σ)").fill("0.06")
            field("Lower limit").fill("0.72")
            field("Upper limit").fill("1.08")
            field("Basis of the limits").fill("Validation data of 20 earlier lots, Annex G.")
            field("Reason for change").fill("First limits")
            page.get_by_role("button", name="Save draft", exact=True).click()
            expect(page.get_by_text("Limits v1 drafted.")).to_be_visible()
            limits_url = page.url
            sign_out()

            login(people["quality2"])
            page.goto(limits_url)
            page.get_by_role("link", name="Approve limits", exact=True).click()
            sign(people["quality2"], "Sign and approve")
            expect(page.get_by_text(re.compile(r"TC-\d+ v1 approved\."))).to_be_visible()
            sign_out()

            # A later lot's ratio above the upper limit raises an alert on its pages.
            def new_lot():
                lot = receive(people, supplier, "SYN-TSA-06", days=5)
                check(people, lot, reference, 125, days_ago=0)
                return lot

            lot = db_call(new_lot)
            lot_url = live_server.url + reverse("laboratory:reagent_detail", args=[lot.pk])
            login(people["reviewer"])
            page.goto(lot_url)
            record = page.locator("#main")
            expect(
                record.get_by_text(re.compile("Out-of-trend alerts of this lot's growth-promotion"))
            ).to_be_visible()
            expect(record.get_by_role("heading", name="Trend charts", exact=True)).to_be_visible()
            shots("media-trend-lot")
            page.get_by_role("link", name="Release for use", exact=True).click()
            dialog = page.get_by_role("dialog")
            expect(dialog.get_by_text("1 not concluded")).to_be_visible()
            sign(people["reviewer"], "Sign and review")
            expect(page.get_by_text("Lot released for use.")).to_be_visible()
            sign_out()

            login(people["quality"])
            page.goto(chart_url)
            expect(page.get_by_text("1 open alert").first).to_be_visible()
            expect(page.locator("#main").get_by_text("Ratio 1.25").first).to_be_attached()
            shots("media-trend-chart")
            page.get_by_role("link", name="Evaluate alerts", exact=True).click()
            expect(page.get_by_label(re.compile(r"^SYN-TSA-06 read "))).to_be_checked()
            field("Reason").fill("Look into the high ratio")
            page.get_by_role("button", name="Open evaluation", exact=True).click()
            expect(page.get_by_text(re.compile(r"OOT-\d+ opened\."))).to_be_visible()
            page.get_by_role("link", name="Record findings", exact=True).click()
            field("Laboratory check").fill("Inoculum recounted at 131 CFU, above 80 to 120.")
            field("Cause").fill("The test suspension was too dense.")
            field("Lots and results affected").fill("The agar lot performs; nothing depends on it.")
            field("Reason for change").fill("Findings")
            page.get_by_role("button", name="Save findings", exact=True).click()
            expect(page.get_by_text(re.compile(r"Findings of OOT-\d+ recorded\."))).to_be_visible()
            expect(page.get_by_role("link", name="Conclude evaluation")).to_have_count(0)
            sign_out()

            login(people["quality2"])
            page.goto(chart_url)
            page.get_by_role("link", name=re.compile(r"^OOT-\d+$")).first.click()
            page.get_by_role("link", name="Conclude evaluation", exact=True).click()
            page.get_by_label("Not confirmed").check()
            field("Conclusion").fill("A test fault, not a change of the medium.")
            sign(people["quality2"], "Sign and conclude")
            expect(page.get_by_text(re.compile(r"OOT-\d+ concluded\."))).to_be_visible()
            page.goto(chart_url)
            expect(page.get_by_text("No open alert").first).to_be_visible()
        finally:
            browser.close()

    assert not errors, errors
    chart = Chart.objects.get(kind="media")
    assert chart.medium == MEDIUM and chart.strain == "ATCC 8739"
    assert Limits.objects.get(chart=chart).state == "approved"
    evaluation = Evaluation.objects.get(chart=chart)
    assert evaluation.state == "concluded" and evaluation.alerts.get().growth_check_id
    assert ReagentLot.objects.get(identifier="SYN-TSA-06").state == "released"
