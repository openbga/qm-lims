"""Browser journey, in Chromium: quality adds a dissolution test judged in stages by the harmonised
table of a quantity Q to a draft specification, and the version shows each stage; an analyst
records the units of a tablet lot, stage 1 is not met and the test record asks for the units of
stage 2 without opening an investigation, the analyst records them and submits, and the result is
decided at stage 2, beside the page help and on a phone (synthetic data only)."""

import re
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone
from helpers import db_call, expect_form, field, home_url, pick, submit_for_review
from playwright.sync_api import expect, sync_playwright

from analytical import services as analytical
from analytical.models import AnalyticalTest, Investigation
from catalog import services as catalog
from catalog.models import SpecificationRevision
from core import stage_tests
from core.services import approve_rule, save_rule, set_pin
from quality import services as quality
from sampling import services as sampling
from tests.receipts import on_site_receipt
from tests.test_calculation_bench_journey import qualify
from tests.test_integrated_journey import PASSWORD, PIN, approve

ROLES = {
    "author": ["quality"],
    "approver": ["quality"],
    "analyst": ["analyst"],
    "reviewer": ["reviewer"],
}
STAGE_1 = ["84", "90", "88", "91", "86"]  # the sixth, 87, is recorded in the browser
STAGE_2 = ["70", "78", "80", "82", "81"]  # the twelfth, 79, too


@pytest.fixture
def world(django_user_model):
    people = {}
    for name, roles in ROLES.items():
        person = django_user_model.objects.create_user(
            username=f"st_{name}", password=PASSWORD, first_name="Synthetic", last_name=name
        )
        person.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        set_pin(actor=person, pin=PIN, password=PASSWORD)
        people[name] = person
    author, approver = people["author"], people["approver"]
    window = {
        "effective_from": timezone.now() - timedelta(days=1),
        "effective_until": timezone.now() + timedelta(days=365),
    }
    rules = save_rule(
        actor=author,
        code="synthetic-dissolution",
        segment="pharma",
        policy={
            "required_tests": ["dissolution"],
            "review_meaning": "reviewed",
            "disposition_meaning": "approved",
        },
        reason="Synthetic policy",
        **window,
    )
    rules = approve_rule(
        actor=approver, pin=PIN, rule=rules, expected_revision=rules.revision, reason="Review"
    )
    material = catalog.create_material(
        actor=author,
        code="synthetic-st-tablet",
        name="Synthetic immediate-release tablet",
        kind="finished_product",
        reason="Synthetic master data",
    )
    method, revision = catalog.create_method(
        actor=author,
        code="synthetic-dissolution",
        title="Synthetic dissolution, paddle, 30 minutes",
        technique="Dissolution, UV",
        document_ref="SOP-SYN-DS-001 rev 1",
        suitability_kind="compendial_verification",
        suitability_ref="VER-SYN-DS-001 rev 1",
        requires_batch=False,
        requires_equipment=False,
        requires_reagent=False,
        reason="Synthetic dissolution method",
        **window,
    )
    approve(revision, approver)
    _, spec = catalog.create_specification(
        actor=author,
        code="synthetic-st-spec",
        title="Synthetic tablet release",
        material=material,
        stage="finished",
        scope="general",
        basis="Synthetic limits",
        reason="Synthetic specification",
        **window,
    )
    _, plan = sampling.create_plan(
        actor=author,
        code="synthetic-st-plan",
        title="Synthetic sampling plan",
        material=material,
        stage="finished",
        basis="all",
        minimum_quantity=Decimal("30"),
        quantity_unit="units",
        instructions="Take 30 tablets from the identified container.",
        rationale="Synthetic single-container lot only",
        reason="Synthetic sampling plan",
        **window,
    )
    approve(plan, approver)
    qualify(people, method.code)
    return {"people": people, "material": material, "method": method, "spec": spec, "rules": rules}


def lot_under_test(world):
    """Approve the specification, then a lot of the tablet with its dissolution test assigned."""
    people = world["people"]
    approve(SpecificationRevision.objects.get(pk=world["spec"].pk), people["approver"])
    lot = quality.receive_lot(
        actor=people["analyst"],
        number="SYN-ST-001",
        material=world["material"].name,
        rules=world["rules"],
        reason="Synthetic receipt",
        receipt=on_site_receipt(),
    )
    assignment = sampling.assign_requirements(
        actor=people["analyst"],
        lot=lot,
        material=world["material"],
        stage="finished",
        reason="Assign approved synthetic policy",
    )
    assert assignment.status == "ready"
    sample = sampling.record_sampling(
        actor=people["analyst"],
        lot=lot,
        reference="SYN-ST-S001",
        sampled_at=timezone.now(),
        containers_total=1,
        containers_sampled=1,
        container_ids="SYN-C001",
        quantity=Decimal("30"),
        quantity_unit="units",
        location="Synthetic sampling booth",
        reason="Synthetic controlled sampling",
    ).sample
    (test,), holds = analytical.assign_tests(
        actor=people["analyst"], sample=sample, reason="Assign frozen required tests"
    )
    assert holds == []
    return test


def record(world, test, values):
    for value in values:
        analytical.record_observation(
            actor=world["people"]["analyst"],
            test=AnalyticalTest.objects.get(pk=test.pk),
            value=Decimal(value),
            raw_reference="SYN-DS-WS-001",
        )


@pytest.mark.django_db(transaction=True)
def test_a_dissolution_test_goes_on_to_stage_two_and_is_decided_there(
    live_server, world, artifacts
):
    people = world["people"]
    base = live_server.url
    errors = []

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
            # Quality adds the test with the table of a quantity Q = 80 %.
            page = session(people["author"])
            version_url = base + reverse("catalog:specification_revision", args=[world["spec"].pk])
            page.goto(version_url)
            page.get_by_role("link", name="Add test", exact=True).first.click()
            expect_form(page, reverse("catalog:test_new", args=[world["spec"].pk]))
            field(page, "Code").fill("dissolution")
            field(page, "Name").fill("Dissolution, 30 minutes")
            pick(
                field(page, "Method"),
                label="synthetic-dissolution · Synthetic dissolution, paddle, 30 minutes",
            )
            pick(field(page, "Result type"), "numeric")
            pick(field(page, "Unit"), "% of label claim")
            field(page, "Lower limit").fill("80")
            field(page, "Round to decimals before comparison").fill("0")
            pick(field(page, "Acceptance table in stages"), stage_tests.IMMEDIATE)
            field(page, "Reason for change").fill("Dissolution of the synthetic tablet")
            page.screenshot(path=str(artifacts / "stage-tests-add-line.png"), full_page=True)
            page.get_by_role("button", name="Add test", exact=True).click()
            expect(page).to_have_url(version_url)
            tests = page.get_by_role("table", name="Tests and acceptance criteria")
            expect(
                tests.get_by_text("Quantity Q = 80 % of label claim (acceptance table in stages)")
            ).to_be_visible()
            expect(
                tests.get_by_text(
                    "6 more units: mean of 12 units ≥ 80 % of label claim; "
                    "no unit < 65 % of label claim"
                )
            ).to_be_visible()
            expect(tests.get_by_text("6 units, more in stages")).to_be_visible()
            page.screenshot(path=str(artifacts / "stage-tests-version.png"), full_page=True)

            test = db_call(lambda: lot_under_test(world))
            assert test.requirement["schema"] == "oq.test-requirement/6"
            test_url = base + reverse("analytical:test_detail", args=[test.pk])
            db_call(lambda: record(world, test, STAGE_1))

            # The sixth unit is recorded here; stage 1 (each unit at least 85 %) is not met.
            analyst = session(people["analyst"])
            analyst.goto(test_url)
            analyst.get_by_role("link", name="Record observation", exact=True).click()
            expect_form(analyst, reverse("analytical:observation_new", args=[test.pk]))
            expect(analyst.locator("#vr-form-title")).to_have_text(re.compile(r"^Record unit 6"))
            field(analyst, "Observed value").fill("87")
            field(analyst, "Original record").fill("SYN-DS-WS-001")
            analyst.get_by_role("button", name="Record observation", exact=True).click()
            expect(analyst).to_have_url(test_url)
            notice = analyst.get_by_text("Stage 1 of the acceptance table is not met.")
            expect(notice).to_be_visible()
            expect(analyst.get_by_text("units 7 to 12")).to_be_visible()
            stages = analyst.get_by_role("region", name=re.compile("^Acceptance in stages"))
            expect(stages.get_by_text("Not met").first).to_be_visible()
            expect(stages.get_by_text("In progress")).to_be_visible()
            expect(analyst.get_by_role("button", name="Submit for review")).to_have_count(0)
            analyst.screenshot(path=str(artifacts / "stage-tests-stage-1.png"), full_page=True)
            assert db_call(lambda: Investigation.objects.count()) == 0

            db_call(lambda: record(world, test, STAGE_2))
            analyst.goto(test_url)
            analyst.get_by_role("link", name="Record observation", exact=True).click()
            expect(analyst.locator("#vr-form-title")).to_have_text(re.compile(r"^Record unit 12"))
            field(analyst, "Observed value").fill("79")
            field(analyst, "Original record").fill("SYN-DS-WS-001")
            analyst.get_by_role("button", name="Record observation", exact=True).click()
            expect(analyst).to_have_url(test_url)
            submit_for_review(analyst, "Stage 2 complete")
            expect(analyst.get_by_text("Results submitted for independent review.")).to_be_visible()
            stages = analyst.get_by_role("region", name=re.compile("^Acceptance in stages"))
            expect(stages.get_by_text("decided at stage 2")).to_be_visible()
            expect(analyst.get_by_text("83 % of label claim").first).to_be_visible()
            analyst.screenshot(path=str(artifacts / "stage-tests-decided.png"), full_page=True)
            submitted = db_call(lambda: AnalyticalTest.objects.get(pk=test.pk))
            assert (submitted.state, submitted.conforms) == ("submitted", True)
            assert submitted.reportable_value == Decimal("83")

            # With the page help open the stages and the units still read in full.
            help_toggle = analyst.get_by_role("button", name=re.compile("page help", re.I))
            if help_toggle.count() and help_toggle.first.get_attribute("aria-expanded") != "true":
                help_toggle.first.click()
            expect(stages.get_by_text("mean of 12 units ≥ 80 % of label claim")).to_be_visible()
            analyst.screenshot(path=str(artifacts / "stage-tests-help.png"), full_page=True)

            # On a phone the page fits its width.
            phone = session(people["analyst"], width=390, height=844)
            phone.goto(test_url)
            expect(
                phone.get_by_role("region", name=re.compile("^Acceptance in stages"))
            ).to_be_visible()
            assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
            phone.screenshot(path=str(artifacts / "stage-tests-phone.png"), full_page=True)
        finally:
            browser.close()
    assert errors == []
