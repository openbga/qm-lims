"""Browser journey, in Chromium: quality adds a uniformity of dosage units test judged by mass
variation to a draft specification that states the assay, and the version names its masses and
its assay line; an analyst weighs ten tablets before the assay is reviewed, and the test record
holds them unjudged and says why; once the assay result counts, the record shows the content
estimated for each tablet and the terms of the acceptance value, the analyst submits, and the
assay result A is frozen with the result, also on a phone (synthetic data only)."""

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
from analytical.models import AnalyticalTest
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
LABEL = "% of label claim"
# Five tablets of 196.0 mg and five of 204.0 mg: with A = 99.0 their contents are 97.0 and
# 101.0, and the acceptance value 2.4 s = 5.0. The tenth is weighed in the browser.
MASSES = ["196.0"] * 5 + ["204.0"] * 4


@pytest.fixture
def world(django_user_model):
    people = {}
    for name, roles in ROLES.items():
        person = django_user_model.objects.create_user(
            username=f"mv_{name}", password=PASSWORD, first_name="Synthetic", last_name=name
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
        code="synthetic-mass-variation",
        segment="pharma",
        policy={
            "required_tests": ["assay", "uniformity"],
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
        code="synthetic-mv-tablet",
        name="Synthetic high-dose tablet",
        kind="finished_product",
        reason="Synthetic master data",
    )
    methods = {}
    for code, title in (
        ("synthetic-mv-hplc", "Synthetic assay of a composite of tablets, HPLC"),
        ("synthetic-mv-balance", "Synthetic weighing of single tablets"),
    ):
        method, revision = catalog.create_method(
            actor=author,
            code=code,
            title=title,
            technique="HPLC" if code.endswith("hplc") else "Gravimetry",
            document_ref=f"SOP-{code.upper()} rev 1",
            suitability_kind="compendial_verification",
            suitability_ref=f"VER-{code.upper()} rev 1",
            requires_batch=False,
            requires_equipment=False,
            requires_reagent=False,
            reason="Synthetic method",
            **window,
        )
        approve(revision, approver)
        qualify(people, method.code)
        methods[code] = method
    _, spec = catalog.create_specification(
        actor=author,
        code="synthetic-mv-spec",
        title="Synthetic high-dose tablet release",
        material=material,
        stage="finished",
        scope="general",
        basis="Synthetic limits",
        reason="Synthetic specification",
        **window,
    )
    catalog.add_test_line(
        actor=author,
        revision=spec,
        reason="Assay of the synthetic tablet",
        code="assay",
        name="Assay",
        method=methods["synthetic-mv-hplc"],
        result_type="numeric",
        unit=LABEL,
        lower_limit=Decimal("95.0"),
        upper_limit=Decimal("105.0"),
        reporting_decimals=1,
        replicates=2,
        replicate_limits=False,
    )
    _, plan = sampling.create_plan(
        actor=author,
        code="synthetic-mv-plan",
        title="Synthetic sampling plan",
        material=material,
        stage="finished",
        basis="all",
        minimum_quantity=Decimal("60"),
        quantity_unit="units",
        instructions="Take 60 tablets from the identified container.",
        rationale="Synthetic single-container lot only",
        reason="Synthetic sampling plan",
        **window,
    )
    approve(plan, approver)
    return {"people": people, "material": material, "spec": spec, "rules": rules}


def lot_under_test(world):
    """Approve the specification, then a lot of the tablet with its two tests assigned."""
    people = world["people"]
    approve(SpecificationRevision.objects.get(pk=world["spec"].pk), people["approver"])
    lot = quality.receive_lot(
        actor=people["analyst"],
        number="SYN-MV-001",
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
        reference="SYN-MV-S001",
        sampled_at=timezone.now(),
        containers_total=1,
        containers_sampled=1,
        container_ids="SYN-C001",
        quantity=Decimal("60"),
        quantity_unit="units",
        location="Synthetic sampling booth",
        reason="Synthetic controlled sampling",
    ).sample
    created, holds = analytical.assign_tests(
        actor=people["analyst"], sample=sample, reason="Assign frozen required tests"
    )
    assert holds == []
    return {t.test_code: t for t in created}


def record(world, test, values, reference="SYN-MV-WS-001"):
    for value in values:
        analytical.record_observation(
            actor=world["people"]["analyst"],
            test=AnalyticalTest.objects.get(pk=test.pk),
            value=Decimal(value),
            raw_reference=reference,
        )


def assay_reviewed(world, test):
    """The assay recorded, submitted and reviewed: its result, 99.0, is A."""
    people = world["people"]
    record(world, test, ["99.0", "99.0"], reference="SYN-MV-HPLC-001")
    test = AnalyticalTest.objects.get(pk=test.pk)
    analytical.submit_test(
        actor=people["analyst"], test=test, expected_revision=test.revision, reason="Complete"
    )
    test = AnalyticalTest.objects.get(pk=test.pk)
    analytical.review_test(
        actor=people["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Chromatograms checked",
    )


@pytest.mark.django_db(transaction=True)
def test_mass_variation_judges_weighed_tablets_with_the_assay_result(live_server, world, artifacts):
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
            # Quality adds the test judged by mass variation, its masses in mg and A from assay.
            page = session(people["author"])
            version_url = base + reverse("catalog:specification_revision", args=[world["spec"].pk])
            page.goto(version_url)
            page.get_by_role("link", name="Add test", exact=True).first.click()
            expect_form(page, reverse("catalog:test_new", args=[world["spec"].pk]))
            field(page, "Code").fill("uniformity")
            field(page, "Name").fill("Uniformity of dosage units")
            pick(
                field(page, "Method"),
                label="synthetic-mv-balance · Synthetic weighing of single tablets",
            )
            pick(field(page, "Result type"), "numeric")
            pick(field(page, "Unit"), LABEL)
            field(page, "Upper limit").fill("15.0")
            field(page, "Round to decimals before comparison").fill("1")
            pick(field(page, "Acceptance table in stages"), stage_tests.MASS_VARIATION)
            pick(field(page, "Masses weighed in"), "mg")
            field(page, "Assay line").fill("assay")
            field(page, "Reason for change").fill("Uniformity of the synthetic high-dose tablet")
            page.screenshot(path=str(artifacts / "mass-variation-add-line.png"), full_page=True)
            page.get_by_role("button", name="Add test", exact=True).click()
            expect(page).to_have_url(version_url)
            tests = page.get_by_role("table", name="Tests and acceptance criteria")
            expect(
                tests.get_by_text(
                    "Mass variation: acceptance value L1 = 15.0, L2 = 25.0, T = 100.0 % of label "
                    "claim; masses in mg, assay result A of test assay (acceptance table in stages)"
                )
            ).to_be_visible()

            found = db_call(lambda: lot_under_test(world))
            test, assay = found["uniformity"], found["assay"]
            assert test.requirement["stages"]["schema"] == "oq.stage-table/5"
            test_url = base + reverse("analytical:test_detail", args=[test.pk])
            db_call(lambda: record(world, test, MASSES))

            # The tenth tablet is weighed here; without a reviewed assay nothing is judged.
            analyst = session(people["analyst"])
            analyst.goto(test_url)
            analyst.get_by_role("link", name="Record observation", exact=True).click()
            expect_form(analyst, reverse("analytical:observation_new", args=[test.pk]))
            expect(analyst.locator("#vr-form-title")).to_have_text(re.compile(r"^Record unit 10"))
            field(analyst, "Mass of the unit").fill("204.0")
            field(analyst, "Original record").fill("SYN-MV-WS-001")
            analyst.get_by_role("button", name="Record observation", exact=True).click()
            expect(analyst).to_have_url(test_url)
            expect(
                analyst.get_by_text(
                    "No reviewed conforming assay result counts for sample SYN-MV-S001 yet."
                )
            ).to_be_visible()
            expect(analyst.get_by_role("button", name="Submit for review")).to_have_count(0)
            analyst.screenshot(path=str(artifacts / "mass-variation-waiting.png"), full_page=True)

            # Once the assay is reviewed its result is A: each tablet's content is estimated.
            db_call(lambda: assay_reviewed(world, assay))
            analyst.goto(test_url)
            expect(
                analyst.get_by_text("Stage 1 of the acceptance table is met", exact=False)
            ).to_be_visible()
            stages = analyst.get_by_role("region", name=re.compile("^Acceptance in stages"))
            expect(
                stages.get_by_text(
                    "mean mass W̄ 200.00 mg, assay result A 99.0: each unit's content w × A / W̄"
                )
            ).to_be_visible()
            expect(
                stages.get_by_text(
                    "mean 99.000, s 2.087, M 99.000: acceptance value |M − mean| + 2.4 s = 5.0"
                )
            ).to_be_visible()
            expect(analyst.get_by_text(f"Content 97.0 {LABEL}").first).to_be_visible()
            expect(analyst.get_by_role("link", name=assay.label, exact=True)).to_be_visible()
            submit_for_review(analyst, "Ten tablets weighed")
            expect(analyst.get_by_text("Results submitted for independent review.")).to_be_visible()
            expect(
                analyst.get_by_text("Frozen with the result when it was submitted.")
            ).to_be_visible()
            expect(analyst.get_by_text(f"5.0 {LABEL}").first).to_be_visible()
            analyst.screenshot(path=str(artifacts / "mass-variation-decided.png"), full_page=True)
            submitted = db_call(lambda: AnalyticalTest.objects.get(pk=test.pk))
            assert (submitted.state, submitted.conforms) == ("submitted", True)
            assert submitted.reportable_value == Decimal("5.0")
            assert submitted.assay_result["value"] == "99.0"

            # On a phone the page fits its width.
            phone = session(people["analyst"], width=390, height=844)
            phone.goto(test_url)
            expect(
                phone.get_by_role("region", name=re.compile("^Acceptance in stages"))
            ).to_be_visible()
            assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
            phone.screenshot(path=str(artifacts / "mass-variation-phone.png"), full_page=True)
        finally:
            browser.close()
    assert errors == []
