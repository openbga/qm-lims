"""A synthetic food specification and two lots with distinct sample-unit decisions."""

import re
import shutil
import subprocess
from contextlib import contextmanager
from datetime import timedelta
from zipfile import ZipFile

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from helpers import (
    ACTION_TIMEOUT_MS,
    db_call,
    expect_form,
    field,
    no_violations,
    pick,
    sign,
    sign_in,
    submit_for_review,
    submit_signed,
    wait_for_enhanced,
    watch,
)
from playwright.sync_api import expect, sync_playwright

from analytical.models import AnalyticalTest, Investigation
from catalog.models import Method, Specification
from core.demo_laboratory import Context
from core.demo_laboratory.sample_units import MATERIAL, METHOD, seed_sample_units
from core.models import RuleSet
from core.services import approve_rule
from quality.additional_testing import release_results
from quality.models import Lot
from tests.test_demo_laboratory import PASSWORD, PIN
from tests.test_demo_laboratory import demo_env as demo_env  # noqa: F401

COUNTS = (2, 7, 10, 11, 20)
ABSENT = ("Absent",) * 5
PLAN = "n = 5 · c = 2 · m = 10 count · M = 20 count · 3 outcomes"


def _seed(users):
    # Approve just the food rule and the sample-unit records in this browser fixture.
    users.objects.create_superuser("bootstrap")
    call_command("seed_demo", actor="bootstrap", verbosity=0)
    people = {
        role: users.objects.get(username=f"demo_{role}")
        for role in ("analyst", "config_author", "quality")
    }
    rule = RuleSet.objects.get(code="food")
    approved = approve_rule(
        actor=people["quality"],
        pin=PIN,
        rule=rule,
        expected_revision=rule.revision,
        reason="Synthetic food demonstration",
    )
    seed_sample_units(Context(people=people, pins={"quality": PIN}, rules={"food": approved}))


def _draft(page, base, spec, method):
    path = reverse("catalog:specification_version_new", args=[spec])
    page.goto(base + path)
    expect_form(page, path)
    field(page, "Basis").fill("Prospective synthetic unit criteria")
    for label, days in (("Effective from", 100), ("Effective until", 200)):
        date = page.get_by_role("dialog").get_by_label(re.compile("^" + label)).first
        wait_for_enhanced(date)
        date.fill(f"{timezone.localdate() + timedelta(days=days)} 10:00")
        date.press("Tab")
    field(page, "Reason for change").fill("Review an additional marker")
    assert submit_signed(page, "Create draft version") == 302
    page.get_by_role("link", name="Add test", exact=True).first.click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    field(dialog, "Code").fill("marker")
    field(dialog, "Name").fill("Additional marker")
    pick(field(dialog, "Method"), label=method)
    pick(field(dialog, "Result type"), "count")
    pick(field(dialog, "Unit"), "count")
    field(dialog, "Sample units (n)").fill("5")
    field(dialog, "Number allowed (c)").fill("0")
    field(dialog, "Limit m").fill("10")
    pick(field(dialog, "Outcomes"), "3")
    field(dialog, "Reason for change").fill("Review additional synthetic observations")
    assert submit_signed(page, "Add test") == 422
    expect(dialog).to_contain_text("Three outcomes require both limits m and M.")
    field(dialog, "Upper limit M").fill("20")
    pick(field(dialog, "Result type"), "qualitative")
    pick(field(dialog, "Expected outcome"), "absent")
    field(dialog, "Criterion").fill("Additional marker absent")
    assert submit_signed(page, "Add test") == 422
    expect(dialog).to_contain_text("A detection plan requires Absent and no numeric limits.")
    field(dialog, "Upper limit M").clear()
    field(dialog, "Limit m").clear()
    pick(field(dialog, "Outcomes"), "2")
    assert submit_signed(page, "Add test") == 302
    expect(page.get_by_role("row").filter(has_text="Additional marker absent")).to_be_visible()
    return db_call(lambda: Specification.objects.get(pk=spec).revisions.get(status="draft").pk)


def _approve(page, base, draft):
    path = reverse("catalog:specification_approve", args=[draft])
    page.goto(base + path)
    expect_form(page, path)
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text(PLAN)
    expect(dialog).to_contain_text("n = 5 · c = 0 · Additional marker absent")
    field(page, "Approval comment").fill("Checked the sample-unit criteria")
    field(page, "Signing username").fill("demo_quality")
    field(page, "Signature PIN").fill(PIN)
    assert submit_signed(page, "Sign and approve") == 302
    expect(page.get_by_text("approved and signed.")).to_be_visible()


def _tests(lot):
    tests = list(AnalyticalTest.objects.filter(lot=lot))
    assert len(tests) == 3
    assert all(test.state == "open" and test.requirement["replicates"] == 1 for test in tests)
    assert {test.test_code for test in tests} == set(lot.rules.policy["required_tests"])
    return {test.test_code: test.pk for test in tests}


def _record(page, base, test, readings, expected):
    for number, reading in enumerate(readings, 1):
        page.goto(base + reverse("analytical:observation_new", args=[test]))
        if isinstance(reading, int):
            field(page, "Observed count").fill(str(reading))
        else:
            page.get_by_label(reading, exact=True).check()
            field(page, "What was observed").fill(f"Synthetic marker {reading.lower()}")
        ref = f"SYN-UNIT-{test}-{number}"
        field(page, "Original record").fill(ref)
        page.get_by_role("button", name="Record observation", exact=True).click()
        expect(page.get_by_text(ref, exact=True)).to_be_visible()
    submit_for_review(page, "Complete synthetic sample-unit records")
    expect(page.get_by_text(expected, exact=True).first).to_be_visible()


def _review(page, base, test, expected):
    page.goto(base + reverse("analytical:test_detail", args=[test]))
    page.get_by_role("link", name="Sign review", exact=True).click()
    expect(page.get_by_role("dialog")).to_be_visible()
    assert sign(page, "demo_reviewer", "Sign and review", "Checked each unit", PIN) == 302
    status = (
        "Out of specification · reviewed" if expected == "Unsatisfactory" else "Reviewed · conforms"
    )
    expect(page.get_by_text(status, exact=True)).to_be_visible()
    expect(page.get_by_text(expected, exact=True).first).to_be_visible()


def _evidence(text):
    text = " ".join(text.split())
    for label in (PLAN, "Acceptable", "Satisfactory"):
        assert label in text
    for number, count in enumerate(COUNTS, 1):
        assert f"Unit {number}: {count} count" in text
        assert f"Unit {number}: Absent" in text


def _export(page, base, first):
    page.goto(base + reverse("quality:lot_record", args=[first]))
    field(page, "Purpose of the export").fill("Verify the synthetic sample units")
    with page.expect_download(timeout=60000) as download:
        page.get_by_role("button", name="Download the record", exact=True).click()
    with ZipFile(download.value.path()) as archive:
        (name,) = [member for member in archive.namelist() if member.endswith("/record.pdf")]
        pdf = archive.read(name)
    assert pdf.startswith(b"%PDF-")
    if shutil.which("pdftotext"):
        result = subprocess.run(
            ["pdftotext", "-raw", "-", "-"], input=pdf, capture_output=True, check=True
        )
        _evidence(result.stdout.decode())


def _disposition(page, base, first, second):
    page.goto(base + reverse("quality:lot_detail", args=[second]))
    expect(page.locator("main")).to_contain_text("Unsatisfactory")
    expect(page.locator("main")).to_contain_text("Unit 5: Present")
    expect(page.locator("main")).to_contain_text("QC disposition cannot be approved")
    expect(page.locator(".vr-page-meta")).to_contain_text("Phase I laboratory investigation")
    page.get_by_role("link", name="Review disposition", exact=True).click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    assert (
        sign(page, "demo_quality", "Sign approved", "Synthetic blocked release check", PIN) == 422
    )
    expect(dialog).to_contain_text("is open")
    page.goto(base + reverse("quality:lot_detail", args=[first]))
    _evidence(page.locator("main").inner_text())
    page.get_by_role("link", name="Review disposition", exact=True).click()
    expect(page.get_by_role("dialog")).to_be_visible()
    assert sign(page, "demo_quality", "Sign approved", "All required results reviewed", PIN) == 302
    expect(page.locator(".vr-page-meta").get_by_text("Released", exact=True)).to_be_visible()
    page.get_by_role("link", name="Issue certificate of analysis", exact=True).click()
    expect(page.get_by_text("Preview, not issued", exact=True)).to_be_visible()
    _evidence(page.locator("main").inner_text())
    _export(page, base, first)


@pytest.mark.django_db(transaction=True)
def test_sample_unit_decisions(demo_env, live_server, django_user_model, approved_issuer):
    _seed(django_user_model)
    spec = Specification.objects.get(material__code=MATERIAL).pk
    method = str(Method.objects.get(code=METHOD))
    first = Lot.objects.get(number="SYNTHETIC-LOT-UNITS-A")
    second = Lot.objects.get(number="SYNTHETIC-LOT-UNITS-B")
    a, b = _tests(first), _tests(second)
    cases = [
        (a["count-three"], COUNTS, "Acceptable"),
        (a["count-two"], COUNTS, "Satisfactory"),
        (a["detection"], ABSENT, "Satisfactory"),
        (b["count-two"], COUNTS, "Satisfactory"),
        (b["count-three"], (2, 7, 11, 12, 20), "Unsatisfactory"),
        (b["detection"], (*ABSENT[:4], "Present"), "Unsatisfactory"),
    ]
    base = live_server.url

    @contextmanager
    def session(role, *, refusals=0):
        errors = []
        page = browser.new_page()
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        watch(page, errors)
        try:
            sign_in(page, base, role, PASSWORD)
            yield page
            # Each deliberately refused form submission gives Chromium one HTTP 422.
            for _ in range(refusals):
                assert errors and "status of 422" in errors.pop(), errors
            no_violations(page, errors)
        finally:
            page.context.close()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            with session("demo_config_author", refusals=2) as page:
                draft = _draft(page, base, spec, method)
            with session("demo_analyst") as page:
                for test, readings, expected in cases:
                    _record(page, base, test, readings, expected)
            with session("demo_reviewer") as page:
                for test, _, expected in cases:
                    _review(page, base, test, expected)
            with session("demo_quality", refusals=1) as page:
                _approve(page, base, draft)
                _disposition(page, base, first.pk, second.pk)
        finally:
            browser.close()

    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.state, second.state) == ("released", "quarantine")
    assert release_results(first, ("count-three", "count-two")) == {
        "count-three": [f"{first.number}-S1 · Acceptable"],
        "count-two": [f"{first.number}-S1 · Satisfactory"],
    }
    assert set(
        Investigation.objects.filter(lot=second, phase="laboratory").values_list(
            "test_id", flat=True
        )
    ) == {b["count-three"], b["detection"]}
