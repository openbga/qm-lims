"""Browser journey, in Chromium: quality adds a count of major defects judged by a double sampling
plan to a draft specification (50 units, accept 0, reject 3; then 50 more, accept 3 in both), and
the version shows its two samples; an analyst records 2 nonconforming units in the first sample, the
test record asks for the second sample, the analyst records 1 more and submits, and the result
conforms with 3 nonconforming units in the 100 inspected, also on a phone (synthetic data only)."""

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


@pytest.fixture
def world(django_user_model):
    people = {}
    for name, roles in ROLES.items():
        person = django_user_model.objects.create_user(
            username=f"as_{name}", password=PASSWORD, first_name="Synthetic", last_name=name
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
        code="synthetic-inspection",
        segment="pharma",
        policy={
            "required_tests": ["major_defects"],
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
        code="synthetic-as-vial",
        name="Synthetic filled vial",
        kind="finished_product",
        reason="Synthetic master data",
    )
    method, revision = catalog.create_method(
        actor=author,
        code="synthetic-as-visual",
        title="Synthetic visual inspection of filled vials",
        technique="Visual inspection",
        document_ref="SOP-SYN-VI-001 rev 1",
        suitability_kind="compendial_verification",
        suitability_ref="VER-SYN-VI-001 rev 1",
        requires_batch=False,
        requires_equipment=False,
        requires_reagent=False,
        reason="Synthetic inspection method",
        **window,
    )
    approve(revision, approver)
    _, spec = catalog.create_specification(
        actor=author,
        code="synthetic-as-spec",
        title="Synthetic filled vial release",
        material=material,
        stage="finished",
        scope="general",
        basis="Synthetic limits",
        reason="Synthetic specification",
        **window,
    )
    _, plan = sampling.create_plan(
        actor=author,
        code="synthetic-as-plan",
        title="Synthetic sampling plan",
        material=material,
        stage="finished",
        basis="all",
        minimum_quantity=Decimal("100"),
        quantity_unit="units",
        instructions="Take 100 vials at random from the identified container.",
        rationale="Synthetic single-container lot only",
        reason="Synthetic sampling plan",
        **window,
    )
    approve(plan, approver)
    qualify(people, method.code)
    return {"people": people, "material": material, "spec": spec, "rules": rules}


def lot_under_test(world):
    """Approve the specification, then a lot of the vial with its inspection count assigned."""
    people = world["people"]
    approve(SpecificationRevision.objects.get(pk=world["spec"].pk), people["approver"])
    lot = quality.receive_lot(
        actor=people["analyst"],
        number="SYN-AS-001",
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
        reference="SYN-AS-S001",
        sampled_at=timezone.now(),
        containers_total=1,
        containers_sampled=1,
        container_ids="SYN-C001",
        quantity=Decimal("100"),
        quantity_unit="units",
        location="Synthetic sampling booth",
        reason="Synthetic controlled sampling",
    ).sample
    (test,), holds = analytical.assign_tests(
        actor=people["analyst"], sample=sample, reason="Assign frozen required tests"
    )
    assert holds == []
    return test


def record(world, test, value):
    analytical.record_observation(
        actor=world["people"]["analyst"],
        test=AnalyticalTest.objects.get(pk=test.pk),
        value=Decimal(value),
        raw_reference="SYN-VI-WS-001",
    )


def record_count(page, test, number, value):
    page.get_by_role("link", name="Record observation", exact=True).click()
    expect_form(page, reverse("analytical:observation_new", args=[test.pk]))
    expect(page.locator("#vr-form-title")).to_have_text(
        re.compile(rf"^Record the count of sample {number}")
    )
    field(page, "Count found in this sample").fill(value)
    field(page, "Original record").fill("SYN-VI-WS-001")
    page.get_by_role("button", name="Record observation", exact=True).click()


@pytest.mark.django_db(transaction=True)
def test_a_double_sampling_plan_asks_for_the_second_sample_and_accepts(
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
            # Quality adds the count with the laboratory's double sampling plan.
            page = session(people["author"])
            version_url = base + reverse("catalog:specification_revision", args=[world["spec"].pk])
            page.goto(version_url)
            page.get_by_role("link", name="Add test", exact=True).first.click()
            expect_form(page, reverse("catalog:test_new", args=[world["spec"].pk]))
            field(page, "Code").fill("major_defects")
            field(page, "Name").fill("Major defects, AQL 0.65")
            pick(
                field(page, "Method"),
                label="synthetic-as-visual · Synthetic visual inspection of filled vials",
            )
            pick(field(page, "Result type"), "count")
            pick(field(page, "Unit"), "count")
            field(page, "Upper limit").fill("3")
            pick(field(page, "Acceptance table in stages"), stage_tests.DOUBLE)
            pick(field(page, "The plan counts"), stage_tests.ITEMS)
            field(page, "Sample size").fill("50")
            field(page, "Accept number of the first sample").fill("0")
            field(page, "Reject number of the first sample").fill("3")
            field(page, "Second sample size").fill("50")
            field(page, "Reason for change").fill("Inspection of the synthetic vial")
            page.screenshot(path=str(artifacts / "attribute-sampling-add-line.png"), full_page=True)
            page.get_by_role("button", name="Add test", exact=True).click()
            expect(page).to_have_url(version_url)
            tests = page.get_by_role("table", name="Tests and acceptance criteria")
            expect(
                tests.get_by_text(
                    "Double sampling: 50 units, accept 0, reject 3; then 50 more, accept 3, "
                    "reject 4 (sampling by attributes)"
                )
            ).to_be_visible()
            expect(
                tests.get_by_text(
                    "50 more units: accept with at most 3 nonconforming units in the 100 units "
                    "inspected, reject with 4 or more"
                )
            ).to_be_visible()
            expect(tests.get_by_text("1 count for each sample")).to_be_visible()

            test = db_call(lambda: lot_under_test(world))
            assert test.requirement["stages"]["schema"] == "oq.stage-table/4"
            test_url = base + reverse("analytical:test_detail", args=[test.pk])

            # Two nonconforming units in the first sample: neither accepted nor rejected.
            analyst = session(people["analyst"])
            analyst.goto(test_url)
            record_count(analyst, test, 1, "2")
            expect(analyst).to_have_url(test_url)
            expect(
                analyst.get_by_text("Sample 1 of the sampling plan neither accepts nor rejects")
            ).to_be_visible()
            plan = analyst.get_by_role("region", name=re.compile("^Sampling plan"))
            expect(plan.get_by_text("Next sample")).to_be_visible()
            expect(plan.get_by_text("2 nonconforming units found in 50 units")).to_be_visible()
            expect(analyst.get_by_role("button", name="Submit for review")).to_have_count(0)
            analyst.screenshot(
                path=str(artifacts / "attribute-sampling-first-sample.png"), full_page=True
            )
            assert db_call(lambda: Investigation.objects.count()) == 0

            # One more in the second sample: 3 in the 100 inspected, accepted.
            record_count(analyst, test, 2, "1")
            expect(analyst).to_have_url(test_url)
            submit_for_review(analyst, "Both samples inspected")
            expect(analyst.get_by_text("Results submitted for independent review.")).to_be_visible()
            plan = analyst.get_by_role("region", name=re.compile("^Sampling plan"))
            expect(plan.get_by_text("decided at sample 2")).to_be_visible()
            expect(plan.get_by_text("3 nonconforming units found in 100 units")).to_be_visible()
            expect(analyst.locator("dd strong", has_text="3 count").first).to_be_visible()
            analyst.screenshot(
                path=str(artifacts / "attribute-sampling-decided.png"), full_page=True
            )
            submitted = db_call(lambda: AnalyticalTest.objects.get(pk=test.pk))
            assert (submitted.state, submitted.conforms) == ("submitted", True)
            stage = db_call(lambda: AnalyticalTest.objects.get(pk=test.pk).stage_record())
            assert (stage["inspected"], stage["quantity"]) == (100, "nonconforming")

            # On a phone the page fits its width.
            phone = session(people["analyst"], width=390, height=844)
            phone.goto(test_url)
            expect(phone.get_by_role("region", name=re.compile("^Sampling plan"))).to_be_visible()
            assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
            phone.screenshot(path=str(artifacts / "attribute-sampling-phone.png"), full_page=True)
        finally:
            browser.close()
    assert errors == []
