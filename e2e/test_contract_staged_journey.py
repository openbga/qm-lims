"""Browser journey, in Chromium: an analyst records a contract laboratory's report of a dissolution
test judged in stages by the harmonised table of a quantity Q. The report reached stage 2: the
form takes the units of each stage in its own section, refuses a unit left blank before a filled
one, and records the twelve units at once behind the laboratory's signed approval; the test
record judges them at stage 2 and is submitted for review, beside the page help and on a phone
(synthetic data only)."""

import re
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from helpers import db_call, expect_form, field, home_url, pick, submit_for_review
from playwright.sync_api import expect, sync_playwright
from test_stage_test_journey import lot_under_test
from test_stage_test_journey import world as world  # noqa: F401

from analytical.models import AnalyticalTest, Investigation, Observation
from catalog import services as catalog
from catalog.models import SpecificationRevision
from core import stage_tests
from laboratory import contract
from laboratory.models import ContractApproval
from tests.test_integrated_journey import PASSWORD, PIN

UNIT = "% of label claim"
STAGE_1 = ["84", "90", "88", "91", "86", "87"]  # unit 1 below Q + 5 = 85: stage 1 not met
STAGE_2 = ["70", "78", "80", "82", "81", "79"]  # mean of 12 is 83, none below 65
REPORT = "CLR-SYN-DS-0007"


def dissolution_line(world):
    """The dissolution line of the draft specification, judged by the table of Q = 80 %."""
    catalog.add_test_line(
        actor=world["people"]["author"],
        revision=SpecificationRevision.objects.get(pk=world["spec"].pk),
        reason="Dissolution of the synthetic tablet",
        code="dissolution",
        name="Dissolution, 30 minutes",
        method=world["method"],
        result_type="numeric",
        unit=UNIT,
        lower_limit=Decimal("80"),
        upper_limit=None,
        lower_inclusive=True,
        upper_inclusive=True,
        reporting_decimals=0,
        replicates=6,
        replicate_limits=False,
        max_retests=1,
        required=True,
        stages=stage_tests.preset(stage_tests.IMMEDIATE, Decimal("80"), None, UNIT),
    )


def approved_laboratory(world):
    """A contract laboratory approved for the dissolution method: evidence recorded by one
    quality person and signed by another."""
    people, today = world["people"], timezone.localdate()
    laboratory = contract.register_contract_laboratory(
        actor=people["author"],
        code="cl-syn-ds",
        name="Synthetic Dissolution Services",
        location="Synthetic City",
        reason="Synthetic contract laboratory",
    )
    approval = contract.record_contract_approval(
        actor=people["author"],
        laboratory=laboratory,
        method_code=world["method"].code,
        evidence_ref="QAG-SYN-DS-001 rev 1",
        valid_from=today - timedelta(days=30),
        valid_until=today + timedelta(days=300),
        reason="Synthetic quality agreement",
    )
    contract.approve_contract_approval(
        actor=people["approver"],
        pin=PIN,
        approval=approval,
        expected_revision=approval.revision,
        reason="Agreement checked",
    )
    assert ContractApproval.objects.get(pk=approval.pk).state == "approved"


@pytest.mark.django_db(transaction=True)
def test_a_contract_laboratory_report_of_two_stages_is_recorded_at_once(
    live_server,
    world,  # noqa: F811
    artifacts,
):
    people = world["people"]
    base = live_server.url
    errors = []

    def setup():
        dissolution_line(world)
        approved_laboratory(world)
        return lot_under_test(world)

    test = db_call(setup)
    test_url = base + reverse("analytical:test_detail", args=[test.pk])
    form_url = reverse("analytical:contract_result", args=[test.pk])

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)

        def session(person, width=1440, height=1000):
            page = browser.new_context(viewport={"width": width, "height": height}).new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(base + reverse("login"))
            page.get_by_label(re.compile(r"^Username\b")).fill(person.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(base))
            return page

        try:
            # On a phone the form, opened by its address, fits its width.
            phone = session(people["analyst"], width=390, height=844)
            phone.goto(base + form_url)
            expect(phone.locator("legend", has_text="Stage 1: units 1 to 6")).to_be_visible()
            assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
            phone.screenshot(path=str(artifacts / "contract-staged-form-phone.png"), full_page=True)

            analyst = session(people["analyst"])
            analyst.goto(test_url)
            record = "Record contract laboratory result"
            analyst.get_by_role("link", name=record, exact=True).click()
            expect_form(analyst, form_url)
            dialog = analyst.locator("#vr-form-dialog.show")
            for legend in (
                "Report",
                "Stage 1: units 1 to 6",
                "Stage 2: units 7 to 12, when the report reached it",
                "Stage 3: units 13 to 24, when the report reached it",
            ):
                exact = re.compile(rf"^{re.escape(legend)}$")
                expect(dialog.locator("legend", has_text=exact)).to_have_count(1)
            expect(dialog.get_by_text("Every unit of each stage the report")).to_be_visible()
            pick(field(analyst, "Contract laboratory"), index=1)
            field(analyst, "Report number").fill(REPORT)
            field(analyst, "Date of the report").fill(timezone.localdate().isoformat())
            field(analyst, "Where the report is kept").fill("DMS-SYN-CLR-DS-0007")
            for number, value in enumerate(STAGE_1, start=1):
                field(analyst, f"Unit {number}").fill(value)
            # Units 7, 8 and 10 of stage 2, with unit 9 left blank.
            for number in (7, 8, 10):
                field(analyst, f"Unit {number}").fill(STAGE_2[number - 7])
            analyst.screenshot(path=str(artifacts / "contract-staged-form.png"), full_page=True)
            dialog.get_by_role("button", name="Record contract laboratory result").click()
            expect(
                analyst.get_by_text("Enter unit 9, or leave every later unit blank").first
            ).to_be_visible()
            assert db_call(lambda: Observation.objects.filter(test_id=test.pk).count()) == 0
            field(analyst, "Unit 9").scroll_into_view_if_needed()
            analyst.locator("#vr-form-dialog.show .modal-content").screenshot(
                path=str(artifacts / "contract-staged-gap.png")
            )
            for number in (9, 11, 12):
                field(analyst, f"Unit {number}").fill(STAGE_2[number - 7])
            analyst.locator("#vr-form-dialog.show").get_by_role(
                "button", name="Record contract laboratory result"
            ).click()
            expect(analyst).to_have_url(test_url)
            recorded = analyst.get_by_text("Contract laboratory result recorded.")
            expect(recorded.first).to_be_visible()
            expect(analyst.get_by_text("Synthetic Dissolution Services").first).to_be_visible()
            # Units are not recorded here once the laboratory reported them.
            recording = analyst.get_by_role("link", name="Record observation", exact=True)
            expect(recording).to_have_count(0)
            submit_for_review(analyst, "Contract laboratory report complete")
            expect(analyst.get_by_text("Results submitted for independent review.")).to_be_visible()
            stages = analyst.get_by_role("region", name=re.compile("^Acceptance in stages"))
            expect(stages.get_by_text("decided at stage 2")).to_be_visible()
            analyst.screenshot(path=str(artifacts / "contract-staged-decided.png"), full_page=True)
            submitted = db_call(lambda: AnalyticalTest.objects.get(pk=test.pk))
            assert (submitted.state, submitted.conforms) == ("submitted", True)
            assert submitted.reportable_value == Decimal("83")
            assert db_call(lambda: submitted.stage_record()) == {
                "reached": 2,
                "of": 3,
                "units": 12,
            }
            assert db_call(lambda: Investigation.objects.count()) == 0

            # With the page help open the stages still read in full.
            help_toggle = analyst.get_by_role("button", name=re.compile("page help", re.I))
            if help_toggle.count() and help_toggle.first.get_attribute("aria-expanded") != "true":
                help_toggle.first.click()
            expect(stages.get_by_text("mean of 12 units ≥ 80 % of label claim")).to_be_visible()
            analyst.screenshot(path=str(artifacts / "contract-staged-help.png"), full_page=True)

            # On a phone the record fits its width.
            phone.goto(test_url)
            assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
            phone.screenshot(path=str(artifacts / "contract-staged-phone.png"), full_page=True)
        finally:
            browser.close()
    assert errors == []
