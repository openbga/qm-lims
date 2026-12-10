"""Browser journey, in Chromium: quality adds an assay of 95.0 to 105.0 % judged by guarded
acceptance with the laboratory's expanded uncertainty U = 0.8 % (k = 2) to a draft specification,
and the version states the acceptance limits 95.8 to 104.2 %; a guard band that leaves no result
to accept is refused in the form; an analyst's result of 95.5 %, inside the limits but in the guard
band, opens an investigation that says it was not accepted under guarded acceptance, also on a
phone (synthetic data only)."""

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
from core.services import approve_rule, save_rule, set_pin
from quality import services as quality
from sampling import services as sampling
from tests.receipts import on_site_receipt
from tests.test_calculation_bench_journey import qualify
from tests.test_integrated_journey import PASSWORD, PIN, approve

ROLES = {"author": ["quality"], "approver": ["quality"], "analyst": ["analyst"]}
ACCEPTED = "accepted from 95.8 to 104.2 %"


@pytest.fixture
def world(django_user_model):
    people = {}
    for name, roles in ROLES.items():
        person = django_user_model.objects.create_user(
            username=f"dr_{name}", password=PASSWORD, first_name="Synthetic", last_name=name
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
        code="synthetic-guarded",
        segment="chemical",
        policy={
            "required_tests": ["assay"],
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
        code="synthetic-dr-salt",
        name="Synthetic technical salt",
        kind="finished_product",
        reason="Synthetic master data",
    )
    method, revision = catalog.create_method(
        actor=author,
        code="synthetic-dr-titration",
        title="Synthetic argentometric titration",
        technique="Titration",
        document_ref="SOP-SYN-DR-001 rev 1",
        suitability_kind="validation",
        suitability_ref="VAL-SYN-DR-001 rev 1",
        requires_batch=False,
        requires_equipment=False,
        requires_reagent=False,
        reason="Synthetic titration method",
        **window,
    )
    approve(revision, approver)
    _, spec = catalog.create_specification(
        actor=author,
        code="synthetic-dr-spec",
        title="Synthetic technical salt, customer specification",
        material=material,
        stage="finished",
        scope="general",
        basis="Synthetic limits agreed with a synthetic customer under guarded acceptance",
        reason="Synthetic specification",
        **window,
    )
    _, plan = sampling.create_plan(
        actor=author,
        code="synthetic-dr-plan",
        title="Synthetic sampling plan",
        material=material,
        stage="finished",
        basis="all",
        minimum_quantity=Decimal("50"),
        quantity_unit="g",
        instructions="Take 50 g from the identified container.",
        rationale="Synthetic single-container lot only",
        reason="Synthetic sampling plan",
        **window,
    )
    approve(plan, approver)
    qualify(people, method.code)
    return {"people": people, "material": material, "spec": spec, "rules": rules}


def lot_under_test(world):
    """Approve the specification, then a lot of the salt with its assay assigned and recorded in
    the guard band: 95.4 and 95.6 %, a mean of 95.5 %."""
    people = world["people"]
    approve(SpecificationRevision.objects.get(pk=world["spec"].pk), people["approver"])
    lot = quality.receive_lot(
        actor=people["analyst"],
        number="SYN-DR-001",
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
        reference="SYN-DR-S001",
        sampled_at=timezone.now(),
        containers_total=1,
        containers_sampled=1,
        container_ids="SYN-C001",
        quantity=Decimal("50"),
        quantity_unit="g",
        location="Synthetic sampling booth",
        reason="Synthetic controlled sampling",
    ).sample
    (test,), holds = analytical.assign_tests(
        actor=people["analyst"], sample=sample, reason="Assign frozen required tests"
    )
    assert holds == []
    for value in ("95.4", "95.6"):
        analytical.record_observation(
            actor=people["analyst"],
            test=AnalyticalTest.objects.get(pk=test.pk),
            value=Decimal(value),
            raw_reference="SYN-DR-WS-001",
        )
    return test


def fill_line(page, uncertainty):
    field(page, "Code").fill("assay")
    field(page, "Name").fill("Assay as NaCl")
    pick(
        field(page, "Method"),
        label="synthetic-dr-titration · Synthetic argentometric titration",
    )
    pick(field(page, "Result type"), "numeric")
    pick(field(page, "Unit"), "%")
    field(page, "Lower limit").fill("95.0")
    field(page, "Upper limit").fill("105.0")
    field(page, "Round to decimals before comparison").fill("1")
    field(page, "Replicates").fill("2")
    pick(field(page, "Decision rule"), "guarded")
    field(page, "Expanded uncertainty U").fill(uncertainty)
    field(page, "Coverage factor k").fill("2")
    field(page, "Where U was evaluated").fill("Uncertainty budget UB-SYN-12 rev 3")
    field(page, "Reason for change").fill("Assay agreed under guarded acceptance")


@pytest.mark.django_db(transaction=True)
def test_a_result_in_the_guard_band_is_not_accepted(live_server, world, artifacts):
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
            # Quality adds the assay with guarded acceptance; a U that leaves nothing to accept
            # is refused first.
            page = session(people["author"])
            version_url = base + reverse("catalog:specification_revision", args=[world["spec"].pk])
            page.goto(version_url)
            page.get_by_role("link", name="Add test", exact=True).first.click()
            expect_form(page, reverse("catalog:test_new", args=[world["spec"].pk]))
            fill_line(page, "5.1")
            page.get_by_role("button", name="Add test", exact=True).click()
            expect(page.get_by_text("leaves no result that could be accepted")).to_be_visible()
            field(page, "Expanded uncertainty U").fill("0.8")
            field(page, "Reason for change").fill("Assay agreed under guarded acceptance")
            page.screenshot(path=str(artifacts / "decision-rule-add-line.png"), full_page=True)
            page.get_by_role("button", name="Add test", exact=True).click()
            expect(page).to_have_url(version_url)
            tests = page.get_by_role("table", name="Tests and acceptance criteria")
            expect(
                tests.get_by_text(f"guarded acceptance, U = 0.8 % (k = 2): {ACCEPTED}")
            ).to_be_visible()
            page.screenshot(path=str(artifacts / "decision-rule-version.png"), full_page=True)

            test = db_call(lambda: lot_under_test(world))
            assert test.requirement["schema"] == "oq.test-requirement/7"
            test_url = base + reverse("analytical:test_detail", args=[test.pk])
            # The lot's frozen requirements state the rule with the limits.
            page.goto(base + reverse("sampling:lot", args=[test.lot_id]))
            expect(
                page.get_by_text(f"Guarded acceptance, U = 0.8 % (k = 2): {ACCEPTED}")
            ).to_be_attached()

            # The analyst's 95.5 % lies inside 95.0 % but in the guard band: not accepted.
            analyst = session(people["analyst"])
            analyst.goto(test_url)
            expect(analyst.get_by_text(ACCEPTED).first).to_be_visible()
            submit_for_review(analyst, "Both titrations recorded")
            expect(analyst.get_by_text(re.compile(r"^Out of specification: INV-"))).to_be_visible()
            expect(
                analyst.get_by_text("not accepted under guarded acceptance").first
            ).to_be_visible()
            analyst.screenshot(
                path=str(artifacts / "decision-rule-investigation.png"), full_page=True
            )
            submitted = db_call(lambda: AnalyticalTest.objects.get(pk=test.pk))
            assert (submitted.conforms, submitted.reportable_text) == (False, "95.5")
            assert db_call(lambda: Investigation.objects.get(test_id=test.pk).is_open)

            # On a phone the test record fits its width and states the rule.
            phone = session(people["analyst"], width=390, height=844)
            phone.goto(test_url)
            expect(phone.get_by_text(ACCEPTED).first).to_be_attached()
            assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
            phone.screenshot(path=str(artifacts / "decision-rule-phone.png"), full_page=True)
        finally:
            browser.close()
    assert errors == []
