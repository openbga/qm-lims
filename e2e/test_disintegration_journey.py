"""Browser journey, in Chromium: quality adds a disintegration test judged in stages to a draft
specification (a qualitative test expected to conform, its criterion stating the time and the
medium), and the version shows its two stages; an analyst records 6 tablets, one of which does not
conform, the test record asks for 12 more units, the analyst records them with one more that does
not conform and submits, and the result conforms with 16 of 18 units, also on a phone (synthetic
data only)."""

import re
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone
from helpers import (
    browser_page,
    db_call,
    expect_form,
    field,
    home_url,
    login,
    no_violations,
    pick,
    sign,
    submit_for_review,
    watch,
)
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
OK, NO = "conforms", "does_not_conform"
CRITERION = "Disintegrates within 15 minutes in water at 37 °C"
STAGE_1 = [OK] * 5  # the sixth, which does not conform, is recorded in the browser
STAGE_2 = [OK] * 10 + [NO]  # the eighteenth, which conforms, too: 16 of 18 conform


@pytest.fixture
def world(django_user_model):
    people = {}
    for name, roles in ROLES.items():
        person = django_user_model.objects.create_user(
            username=f"dt_{name}", password=PASSWORD, first_name="Synthetic", last_name=name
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
        code="synthetic-disintegration",
        segment="pharma",
        policy={
            "required_tests": ["disintegration"],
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
        code="synthetic-dt-tablet",
        name="Synthetic uncoated tablet",
        kind="finished_product",
        reason="Synthetic master data",
    )
    method, revision = catalog.create_method(
        actor=author,
        code="synthetic-dt-basket",
        title="Synthetic disintegration, basket-rack assembly",
        technique="Disintegration",
        document_ref="SOP-SYN-DT-001 rev 1",
        suitability_kind="compendial_verification",
        suitability_ref="VER-SYN-DT-001 rev 1",
        requires_batch=False,
        requires_equipment=False,
        requires_reagent=False,
        reason="Synthetic disintegration method",
        **window,
    )
    approve(revision, approver)
    _, spec = catalog.create_specification(
        actor=author,
        code="synthetic-dt-spec",
        title="Synthetic uncoated tablet release",
        material=material,
        stage="finished",
        scope="general",
        basis="Synthetic limits",
        reason="Synthetic specification",
        **window,
    )
    _, plan = sampling.create_plan(
        actor=author,
        code="synthetic-dt-plan",
        title="Synthetic sampling plan",
        material=material,
        stage="finished",
        basis="all",
        minimum_quantity=Decimal("18"),
        quantity_unit="units",
        instructions="Take 18 tablets from the identified container.",
        rationale="Synthetic single-container lot only",
        reason="Synthetic sampling plan",
        **window,
    )
    approve(plan, approver)
    qualify(people, method.code)
    return {"people": people, "material": material, "spec": spec, "rules": rules}


def lot_under_test(world):
    """Approve the specification, then a lot of the tablet with its disintegration test assigned."""
    people = world["people"]
    approve(SpecificationRevision.objects.get(pk=world["spec"].pk), people["approver"])
    lot = quality.receive_lot(
        actor=people["analyst"],
        number="SYN-DT-001",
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
        reference="SYN-DT-S001",
        sampled_at=timezone.now(),
        containers_total=1,
        containers_sampled=1,
        container_ids="SYN-C001",
        quantity=Decimal("18"),
        quantity_unit="units",
        location="Synthetic sampling booth",
        reason="Synthetic controlled sampling",
    ).sample
    (test,), holds = analytical.assign_tests(
        actor=people["analyst"], sample=sample, reason="Assign frozen required tests"
    )
    assert holds == []
    return test


SEEN = {OK: "No residue on the mesh at 15 min", NO: "A firm core remains at 15 min"}


def record(world, test, outcomes):
    for outcome in outcomes:
        analytical.record_observation(
            actor=world["people"]["analyst"],
            test=AnalyticalTest.objects.get(pk=test.pk),
            outcome=outcome,
            observed_text=SEEN[outcome],
            raw_reference="SYN-DT-WS-001",
        )


def record_unit(page, test, number, label, seen, *, group=None):
    page.get_by_role("link", name="Record observation", exact=True).click()
    expect_form(page, reverse("analytical:observation_new", args=[test.pk]))
    expect(page.locator("#vr-form-title")).to_have_text(re.compile(rf"^Record unit {number}"))
    dialog = page.locator("#vr-form-dialog.show")
    if group:
        expect(dialog.get_by_text("Recording group", exact=True)).to_be_visible()
        expect(dialog.get_by_text(f"{group} of 2", exact=True)).to_be_visible()
    else:
        expect(dialog.get_by_text("Recording group", exact=True)).to_have_count(0)
    page.get_by_label(label, exact=True).check()
    page.get_by_label(re.compile(r"^What was observed\b")).fill(seen)
    field(page, "Original record").fill("SYN-DT-WS-001")
    page.get_by_role("button", name="Record observation", exact=True).click()


@pytest.mark.django_db(transaction=True)
def test_disintegration_goes_on_to_eighteen_units_when_one_does_not_conform(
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
            # Quality adds the test: qualitative, expected to conform, with the harmonised table.
            page = session(people["author"])
            version_url = base + reverse("catalog:specification_revision", args=[world["spec"].pk])
            page.goto(version_url)
            page.get_by_role("link", name="Add test", exact=True).first.click()
            expect_form(page, reverse("catalog:test_new", args=[world["spec"].pk]))
            field(page, "Code").fill("disintegration")
            field(page, "Name").fill("Disintegration")
            pick(
                field(page, "Method"),
                label="synthetic-dt-basket · Synthetic disintegration, basket-rack assembly",
            )
            pick(field(page, "Result type"), "qualitative")
            pick(field(page, "Expected outcome"), "conforms")
            field(page, "Criterion").fill(CRITERION)
            pick(field(page, "Acceptance table in stages"), stage_tests.DISINTEGRATION)
            field(page, "Reason for change").fill("Disintegration of the synthetic tablet")
            page.screenshot(path=str(artifacts / "disintegration-add-line.png"), full_page=True)
            page.get_by_role("button", name="Add test", exact=True).click()
            expect(page).to_have_url(version_url)
            tests = page.get_by_role("table", name="Tests and acceptance criteria")
            expect(
                tests.get_by_text(
                    f"Conforms: {CRITERION} · Disintegration: 6 units, then 12 more "
                    "(acceptance table in stages)"
                )
            ).to_be_visible()
            expect(
                tests.get_by_text("12 more units: at least 16 of 18 units conform")
            ).to_be_visible()
            expect(tests.get_by_text("6 units, more in stages")).to_be_visible()

            test = db_call(lambda: lot_under_test(world))
            assert test.requirement["stages"]["schema"] == "oq.stage-table/3"
            test_url = base + reverse("analytical:test_detail", args=[test.pk])
            db_call(lambda: record(world, test, STAGE_1))

            # The sixth unit does not conform: the test asks for 12 more.
            analyst = session(people["analyst"])
            analyst.goto(test_url)
            record_unit(analyst, test, 6, "Does not conform", SEEN[NO])
            expect(analyst).to_have_url(test_url)
            expect(
                analyst.get_by_text("Stage 1 of the acceptance table is not met.")
            ).to_be_visible()
            expect(analyst.get_by_text("units 7 to 18")).to_be_visible()
            stages = analyst.get_by_role("region", name=re.compile("^Acceptance in stages"))
            expect(stages.get_by_text("each unit conforms")).to_be_visible()
            expect(analyst.get_by_role("button", name="Submit for review")).to_have_count(0)
            analyst.screenshot(path=str(artifacts / "disintegration-stage-1.png"), full_page=True)
            assert db_call(lambda: Investigation.objects.count()) == 0

            db_call(lambda: record(world, test, STAGE_2))
            analyst.goto(test_url)
            record_unit(analyst, test, 18, "Conforms", SEEN[OK])
            expect(analyst).to_have_url(test_url)
            submit_for_review(analyst, "Stage 2 complete")
            expect(analyst.get_by_text("Results submitted for independent review.")).to_be_visible()
            stages = analyst.get_by_role("region", name=re.compile("^Acceptance in stages"))
            expect(stages.get_by_text("decided at stage 2")).to_be_visible()
            expect(stages.get_by_text("at least 16 of 18 units conform")).to_be_visible()
            expect(analyst.locator("dd strong", has_text="Conforms").first).to_be_visible()
            analyst.screenshot(path=str(artifacts / "disintegration-decided.png"), full_page=True)
            submitted = db_call(lambda: AnalyticalTest.objects.get(pk=test.pk))
            assert (submitted.state, submitted.conforms) == ("submitted", True)
            stage = db_call(lambda: AnalyticalTest.objects.get(pk=test.pk).stage_record())
            assert stage["conforming"] == 16

            # On a phone the page fits its width.
            phone = session(people["analyst"], width=390, height=844)
            phone.goto(test_url)
            expect(
                phone.get_by_role("region", name=re.compile("^Acceptance in stages"))
            ).to_be_visible()
            assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
            phone.screenshot(path=str(artifacts / "disintegration-phone.png"), full_page=True)
        finally:
            browser.close()
    assert errors == []


@pytest.mark.django_db(transaction=True)
def test_large_unit_groups_are_recorded_and_signed_as_one_stage(live_server, world, artifacts):
    people, base = world["people"], live_server.url
    errors = []
    with browser_page() as author:
        watch(author, errors)
        login(author, live_server, people["author"])
        version = base + reverse("catalog:specification_revision", args=[world["spec"].pk])
        author.goto(version)
        author.get_by_role("link", name="Add test", exact=True).first.click()
        expect_form(author, reverse("catalog:test_new", args=[world["spec"].pk]))
        field(author, "Code").fill("disintegration")
        field(author, "Name").fill("Synthetic large units")
        pick(
            field(author, "Method"),
            label="synthetic-dt-basket · Synthetic disintegration, basket-rack assembly",
        )
        pick(field(author, "Result type"), "qualitative")
        pick(field(author, "Expected outcome"), "conforms")
        field(author, "Criterion").fill(CRITERION)
        pick(field(author, "Acceptance table in stages"), label=stage_tests.TEST_B_NAME)
        author.screenshot(path=artifacts / "large-unit-add.png")
        field(author, "Reason for change").fill("Site-selected synthetic large-unit line")
        author.get_by_role("button", name="Add test", exact=True).click()
        expect(author).to_have_url(version)
        tests = author.get_by_role("table", name="Tests and acceptance criteria")
        expect(tests).to_contain_text(stage_tests.TEST_B_NAME)
        expect(tests).to_contain_text("6 units in two groups of 3")
        author.get_by_role("button", name="Page documentation", exact=True).click()
        guide = author.get_by_role("complementary", name="Page documentation", exact=True)
        expect(guide).to_be_visible()
        expect(guide).to_contain_text(stage_tests.TEST_B_NAME)
        guide.get_by_role("button", name="Close page documentation").click()
        expect(guide).not_to_be_visible()
        no_violations(author, errors)
        test = db_call(lambda: lot_under_test(world))
        url = base + reverse("analytical:test_detail", args=[test.pk])
        assert test.requirement["stages"] == stage_tests.TEST_B_TABLE.data()

        analyst = author.context.browser.new_page(viewport={"width": 390, "height": 844})
        watch(analyst, errors)
        login(analyst, live_server, people["analyst"])
        db_call(lambda: record(world, test, [OK, OK]))
        analyst.goto(url)
        record_unit(analyst, test, 3, "Conforms", "Synthetic unit 3", group=1)
        expect(analyst.get_by_text("Group 1", exact=True)).to_have_count(3)
        expect(analyst.get_by_role("button", name="Submit for review")).to_have_count(0)
        record_unit(analyst, test, 4, "Conforms", "Synthetic unit 4", group=2)
        expect(analyst.get_by_text("Group 2", exact=True)).to_have_count(1)
        assert analyst.evaluate("document.documentElement.scrollWidth <= innerWidth")
        analyst.screenshot(path=artifacts / "large-unit-phone.png", full_page=True)
        analyst.get_by_role("button", name="Theme", exact=True).click()
        analyst.locator('[data-vr-theme-value="dark"]').click()
        analyst.reload()
        expect(analyst.locator("html")).to_have_attribute("data-bs-theme", "dark")
        expect(analyst.get_by_text("Group 2", exact=True)).to_have_count(1)
        analyst.screenshot(path=artifacts / "large-unit-phone-dark.png", full_page=True)
        db_call(lambda: record(world, test, [OK, OK]))
        analyst.goto(url)
        expect(analyst.get_by_text("Group 2", exact=True)).to_have_count(3)
        expect(analyst.get_by_role("link", name="Record observation")).to_have_count(0)
        submit_for_review(analyst, "Both groups complete")
        expect(analyst.get_by_text("Results submitted for independent review.")).to_be_visible()
        no_violations(analyst, errors)

        reviewer = author.context.browser.new_page()
        watch(reviewer, errors)
        login(reviewer, live_server, people["reviewer"])
        reviewer.goto(url)
        reviewer.get_by_role("link", name="Sign review").click()
        expect_form(reviewer, reverse("analytical:test_review", args=[test.pk]))
        expect(reviewer.locator("#vr-form-dialog.show")).to_contain_text(stage_tests.TEST_B_NAME)
        assert (
            sign(reviewer, people["reviewer"].username, "Sign and review", "Checked all six") == 302
        )
        expect(reviewer.get_by_text(f"Signed review recorded for {test.label}.")).to_be_visible()
        expect(reviewer.get_by_text("decided at stage 1", exact=True)).to_be_visible()
        reviewer.screenshot(path=artifacts / "large-unit-signed.png", full_page=True)
        reviewer.get_by_role("button", name="Theme", exact=True).click()
        reviewer.locator('[data-vr-theme-value="dark"]').click()
        reviewer.reload()
        expect(reviewer.locator("html")).to_have_attribute("data-bs-theme", "dark")
        expect(reviewer.get_by_text("Group 1", exact=True)).to_have_count(3)
        expect(reviewer.get_by_text("Group 2", exact=True)).to_have_count(3)
        reviewer.screenshot(path=artifacts / "large-unit-signed-dark.png", full_page=True)
        assert db_call(lambda: AnalyticalTest.objects.get(pk=test.pk).state) == "reviewed"
        no_violations(reviewer, errors)
