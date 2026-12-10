"""Browser journey, in Chromium: quality adds a uniformity of dosage units test judged by the
acceptance value of content uniformity to a draft specification, and the version shows its two
stages; an analyst records the contents of 10 tablets, their acceptance value exceeds L1 and the
test record asks for 20 more units with the terms of the acceptance value, the analyst records
them and submits, and the result is the acceptance value of 30 units, also on a phone (synthetic
data only)."""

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

ROLES = {"author": ["quality"], "approver": ["quality"], "analyst": ["analyst"]}
# Five units at 90 and five at 110: acceptance value 2.4 x 10.54 = 25.3, above L1 = 15.0.
STAGE_1 = ["90.0"] * 5 + ["110.0"] * 4  # the tenth, 110.0, is recorded in the browser
STAGE_2 = ["100.0"] * 19  # the thirtieth too: the acceptance value of 30 is 11.7


@pytest.fixture
def world(django_user_model):
    people = {}
    for name, roles in ROLES.items():
        person = django_user_model.objects.create_user(
            username=f"cu_{name}", password=PASSWORD, first_name="Synthetic", last_name=name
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
        code="synthetic-uniformity",
        segment="pharma",
        policy={
            "required_tests": ["uniformity"],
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
        code="synthetic-cu-tablet",
        name="Synthetic low-dose tablet",
        kind="finished_product",
        reason="Synthetic master data",
    )
    method, revision = catalog.create_method(
        actor=author,
        code="synthetic-cu-hplc",
        title="Synthetic content of single tablets, HPLC",
        technique="HPLC",
        document_ref="SOP-SYN-CU-001 rev 1",
        suitability_kind="compendial_verification",
        suitability_ref="VER-SYN-CU-001 rev 1",
        requires_batch=False,
        requires_equipment=False,
        requires_reagent=False,
        reason="Synthetic content uniformity method",
        **window,
    )
    approve(revision, approver)
    _, spec = catalog.create_specification(
        actor=author,
        code="synthetic-cu-spec",
        title="Synthetic low-dose tablet release",
        material=material,
        stage="finished",
        scope="general",
        basis="Synthetic limits",
        reason="Synthetic specification",
        **window,
    )
    _, plan = sampling.create_plan(
        actor=author,
        code="synthetic-cu-plan",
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
    return {"people": people, "material": material, "spec": spec, "rules": rules}


def lot_under_test(world):
    """Approve the specification, then a lot of the tablet with its uniformity test assigned."""
    people = world["people"]
    approve(SpecificationRevision.objects.get(pk=world["spec"].pk), people["approver"])
    lot = quality.receive_lot(
        actor=people["analyst"],
        number="SYN-CU-001",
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
        reference="SYN-CU-S001",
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
            raw_reference="SYN-CU-WS-001",
        )


def record_unit(page, test, number, value):
    page.get_by_role("link", name="Record observation", exact=True).click()
    expect_form(page, reverse("analytical:observation_new", args=[test.pk]))
    expect(page.locator("#vr-form-title")).to_have_text(re.compile(rf"^Record unit {number}"))
    field(page, "Observed value").fill(value)
    field(page, "Original record").fill("SYN-CU-WS-001")
    page.get_by_role("button", name="Record observation", exact=True).click()


@pytest.mark.django_db(transaction=True)
def test_content_uniformity_goes_on_to_thirty_units_by_its_acceptance_value(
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
            # Quality adds the test with the harmonised table: L1 = 15.0, T and L2 left blank.
            page = session(people["author"])
            version_url = base + reverse("catalog:specification_revision", args=[world["spec"].pk])
            page.goto(version_url)
            page.get_by_role("link", name="Add test", exact=True).first.click()
            expect_form(page, reverse("catalog:test_new", args=[world["spec"].pk]))
            field(page, "Code").fill("uniformity")
            field(page, "Name").fill("Uniformity of dosage units")
            pick(
                field(page, "Method"),
                label="synthetic-cu-hplc · Synthetic content of single tablets, HPLC",
            )
            pick(field(page, "Result type"), "numeric")
            pick(field(page, "Unit"), "% of label claim")
            field(page, "Upper limit").fill("15.0")
            field(page, "Round to decimals before comparison").fill("1")
            pick(field(page, "Acceptance table in stages"), stage_tests.UNIFORMITY)
            expect(field(page, "Target content T")).to_have_value("")
            expect(field(page, "L2, largest deviation of a unit from M")).to_have_value("")
            field(page, "Reason for change").fill("Uniformity of the synthetic low-dose tablet")
            page.screenshot(path=str(artifacts / "content-uniformity-add-line.png"), full_page=True)
            page.get_by_role("button", name="Add test", exact=True).click()
            expect(page).to_have_url(version_url)
            tests = page.get_by_role("table", name="Tests and acceptance criteria")
            expect(
                tests.get_by_text(
                    "Content uniformity: acceptance value L1 = 15.0, L2 = 25.0, T = 100.0 % of "
                    "label claim (acceptance table in stages)"
                )
            ).to_be_visible()
            expect(
                tests.get_by_text(
                    "20 more units: acceptance value of 30 units ≤ 15.0 (k = 2.0); no unit below "
                    "0.75 M or above 1.25 M"
                )
            ).to_be_visible()
            expect(tests.get_by_text("10 units, more in stages")).to_be_visible()

            test = db_call(lambda: lot_under_test(world))
            assert test.requirement["stages"]["schema"] == "oq.stage-table/2"
            test_url = base + reverse("analytical:test_detail", args=[test.pk])
            db_call(lambda: record(world, test, STAGE_1))

            # The tenth unit is recorded here; the acceptance value of 10 exceeds L1.
            analyst = session(people["analyst"])
            analyst.goto(test_url)
            record_unit(analyst, test, 10, "110.0")
            expect(analyst).to_have_url(test_url)
            expect(
                analyst.get_by_text("Stage 1 of the acceptance table is not met.")
            ).to_be_visible()
            expect(analyst.get_by_text("units 11 to 30")).to_be_visible()
            stages = analyst.get_by_role("region", name=re.compile("^Acceptance in stages"))
            expect(
                stages.get_by_text(
                    "mean 100.000, s 10.541, M 100.000: acceptance value |M − mean| + 2.4 s = 25.3"
                )
            ).to_be_visible()
            expect(analyst.get_by_role("button", name="Submit for review")).to_have_count(0)
            analyst.screenshot(
                path=str(artifacts / "content-uniformity-stage-1.png"), full_page=True
            )
            assert db_call(lambda: Investigation.objects.count()) == 0

            db_call(lambda: record(world, test, STAGE_2))
            analyst.goto(test_url)
            record_unit(analyst, test, 30, "100.0")
            expect(analyst).to_have_url(test_url)
            submit_for_review(analyst, "Stage 2 complete")
            expect(analyst.get_by_text("Results submitted for independent review.")).to_be_visible()
            stages = analyst.get_by_role("region", name=re.compile("^Acceptance in stages"))
            expect(stages.get_by_text("decided at stage 2")).to_be_visible()
            expect(stages.get_by_text("each unit within 75.000 – 125.000")).to_be_visible()
            expect(analyst.get_by_text("11.7 % of label claim").first).to_be_visible()
            expect(analyst.get_by_text("The acceptance value of the units tested.")).to_be_visible()
            analyst.screenshot(
                path=str(artifacts / "content-uniformity-decided.png"), full_page=True
            )
            submitted = db_call(lambda: AnalyticalTest.objects.get(pk=test.pk))
            assert (submitted.state, submitted.conforms) == ("submitted", True)
            assert submitted.reportable_value == Decimal("11.7")

            # On a phone the page fits its width.
            phone = session(people["analyst"], width=390, height=844)
            phone.goto(test_url)
            expect(
                phone.get_by_role("region", name=re.compile("^Acceptance in stages"))
            ).to_be_visible()
            assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
            phone.screenshot(path=str(artifacts / "content-uniformity-phone.png"), full_page=True)
        finally:
            browser.close()
    assert errors == []
