"""A synthetic starting material's individual checks from collection to certificate."""

import json
import re
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from helpers import (
    db_call,
    expect_form,
    field,
    no_violations,
    pick,
    sign,
    sign_in,
    submit_signed,
    wait_for_enhanced,
    watch,
)
from playwright.sync_api import expect, sync_playwright

from analytical.models import AnalyticalTest
from catalog.models import Method, Specification
from core.demo_laboratory.containers import MATERIAL
from quality.models import Lot
from sampling.models import SamplingPlan
from tests.test_demo_laboratory import PASSWORD, PIN
from tests.test_demo_laboratory import demo_env as demo_env  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)
WIDE = {"width": 1440, "height": 1000}
NARROW = {"width": 390, "height": 844}


def _lots():
    first = Lot.objects.get(number="SYNTHETIC-LOT-RESIN-A")
    second = Lot.objects.get(number="SYNTHETIC-LOT-RESIN-B")
    pending = AnalyticalTest.objects.get(lot=first, state="submitted")
    assert pending.sample.reference == first.number + "-C6"
    return first.pk, second.pk, pending.pk


def _held_lot(first):
    from quality import services as quality
    from sampling import services
    from tests.receipts import on_site_receipt

    example = Lot.objects.get(pk=first)
    lot = quality.receive_lot(
        actor=example.created_by,
        number="SYNTHETIC-LOT-RESIN-HOLD",
        material=example.material,
        rules=example.rules,
        reason="Synthetic lot awaiting assignment",
        receipt=on_site_receipt(containers=1),
    )
    held = services.assign_requirements(
        actor=example.created_by,
        lot=lot,
        material=services.current_assignment(example).material,
        stage="incoming",
        scope="not-specified",
        reason="Check which scope applies",
    )
    assert held.status == "hold"
    return lot.pk


def _resolve_hold(page, base, first):
    pk = db_call(lambda: _held_lot(first))
    lot = base + reverse("quality:lot_detail", args=[pk])
    direct = base + reverse("quality:sample_new", args=[pk])
    page.goto(lot)
    expect(page.get_by_text("Applicability hold", exact=True).first).to_be_visible()
    for name in ("Add sample", "Record sampling"):
        expect(page.get_by_role("link", name=name, exact=True)).to_have_count(0)
    page.goto(direct)
    expect(page).to_have_url(base + reverse("sampling:lot", args=[pk]))
    page.get_by_role("link", name="Change requirements", exact=True).click()
    expect_form(page, reverse("sampling:assign", args=[pk]))
    field(page, "Scopes").fill("general")
    field(page, "Reason").fill("Confirmed the general scope")
    assert submit_signed(page, "Assign requirements") == 302
    expect(page.get_by_text("Approved requirements frozen for this lot.")).to_be_visible()
    page.goto(lot)
    expect(page.get_by_role("link", name="Add sample", exact=True)).to_have_count(0)
    page.get_by_role("link", name="Record sampling", exact=True).click()
    expect_form(page, reverse("sampling:sampling_new", args=[pk]))
    db_call(lambda: _collect_before_hold(pk))
    page.goto(base + reverse("analytical:lot_testing", args=[pk]))
    assign = page.get_by_role("button", name="Assign container tests", exact=True)
    expect(assign).to_be_visible()
    reason = db_call(lambda: _change_scope(pk))
    assign.click()
    expect(page.get_by_text("Record changed. Reload and review before continuing.")).to_be_visible()
    expect(page.locator("main")).to_contain_text(reason)
    expect(assign).to_have_count(0)
    expect(page.get_by_role("button", name="Assign required tests")).to_have_count(0)


def _collect_before_hold(pk):
    from decimal import Decimal

    from sampling import containers, services

    lot = Lot.objects.get(pk=pk)
    assignment = services.current_assignment(lot)
    containers.record(
        actor=lot.created_by,
        lot=lot,
        items=[
            containers.Item(f"{lot.number}-C1", Decimal("12"), "Synthetic shelf", identifier="C1")
        ],
        containers_total=1,
        sampled_at=timezone.now(),
        location="Synthetic sampler",
        reason="Record before the scope is revised",
        expected_assignment=assignment.pk,
    )


def _change_scope(pk):
    from sampling import services

    lot = Lot.objects.get(pk=pk)
    held = services.assign_requirements(
        actor=lot.created_by,
        lot=lot,
        material=services.current_assignment(lot).material,
        stage="incoming",
        scope="unavailable",
        reason="Review the scope before testing",
    )
    assert held.status == "hold"
    return held.hold_reasons[0]


def _check_page(page, artifacts, name):
    for width, size in [("narrow", NARROW), ("wide", WIDE)]:
        page.set_viewport_size(size)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
        if artifacts:
            page.screenshot(path=str(artifacts / f"container-{name}-{width}.png"), full_page=True)


def _testing_headings(page, artifacts, name):
    heading = page.get_by_role("heading", level=1)
    expect(heading).to_have_text("SYNTHETIC-LOT-RESIN-A testing")
    sample = page.get_by_role("heading").filter(has_text="SYNTHETIC-LOT-RESIN-A-C6")
    expect(sample).to_be_visible()
    page.evaluate("() => document.fonts.ready")
    _check_page(page, artifacts, name)
    page.set_viewport_size(NARROW)
    identifiers = sample.locator(".vr-id")
    expect(identifiers).to_have_text(["SYNTHETIC-LOT-RESIN-A-C6", "C6"])
    for identifier in (heading.locator(".vr-id"), identifiers.first, identifiers.last):
        expect(identifier).to_have_css("text-transform", "none")
        assert identifier.evaluate(
            """el => Array.from(el.getClientRects()).every(rect =>
                rect.left >= 0 && rect.right <= document.documentElement.clientWidth)"""
        )
    page.set_viewport_size(WIDE)


def _sampling(page, base, first, second, artifacts):
    page.goto(base + reverse("sampling:lot", args=[first]))
    sources = page.locator('table[aria-labelledby="source-heading"]')
    expect(sources.locator("tbody tr")).to_have_count(7)
    expect(sources.get_by_text("Container C6", exact=True)).to_be_visible()
    expect(sources.get_by_text("Cannot answer a marked line")).to_be_visible()
    _check_page(page, artifacts, "sources")
    page.set_viewport_size(NARROW)
    frame = page.get_by_role("group", name="Individual sample rows", exact=True)
    frame.focus()
    expect(frame).to_be_focused()
    frame.press("ArrowRight")
    expect(frame).to_have_class(re.compile(r"\bvr-more-start\b"))
    page.set_viewport_size(WIDE)
    sources.get_by_role("link", name="SYNTHETIC-LOT-RESIN-A-C6").click()
    expect(page.get_by_text("Synthetic shelf 6")).to_be_visible()
    expect(page.get_by_text("SYNTHETIC-RESIN-STORE").first).to_be_visible()
    page.goto(base + reverse("quality:lot_detail", args=[first]))
    expect(page.get_by_text("Container C6 needs a reviewed")).to_be_visible()
    expect(page.get_by_text("A composite cannot answer")).to_be_visible()
    page.get_by_role("link", name="SYNTHETIC-RESIN-COA-01").click()
    expect(page.get_by_text("A supplier result cannot answer")).to_be_visible()
    expect(page.get_by_role("link", name="Propose")).to_have_count(0)
    page.goto(base + reverse("analytical:lot_testing", args=[first]))
    expect(page.get_by_role("heading", name="Tests for each sampled container")).to_be_visible()
    _testing_headings(page, artifacts, "analyst-testing")
    page.get_by_role("button", name="Assign container tests").click()
    expect(page.get_by_text("Every individual test is already assigned.")).to_be_visible()
    page.goto(base + reverse("quality:lot_detail", args=[second]))
    expect(page.get_by_text("Sample 1 more container")).to_be_visible()


def _finish_collection(page, base, lot):
    page.goto(base + reverse("quality:lot_detail", args=[lot]))
    expect(page.get_by_role("link", name="Add sample", exact=True)).to_have_count(0)
    page.get_by_role("link", name="Record sampling", exact=True).click()
    expect_form(page, base + reverse("sampling:sampling_new", args=[lot]))
    field(page, "Location").fill("Synthetic booth")
    field(page, "Containers in lot").fill("6")
    field(page, "Individual container samples").fill(
        "C6 | SYNTHETIC-LOT-RESIN-B-C6 | 12 | Synthetic shelf 6"
    )
    field(page, "Reason").fill("Collect the missing container")
    assert submit_signed(page, "Record sampling") == 302
    expect(page.get_by_text("Recorded 1 sample.")).to_be_visible()
    page.get_by_role("link", name="Correct SYNTHETIC-LOT-RESIN-B-C6").click()
    expect(page.get_by_role("dialog")).to_be_visible()
    field(page, "Location").fill("Synthetic booth B")
    field(page, "Reason for correction").fill("Correct the location spelling")
    assert submit_signed(page, "Record correction") == 302
    expect(
        page.get_by_text("Correction recorded. The original samples are preserved.")
    ).to_be_visible()
    link = (
        page.locator('table[aria-labelledby="source-heading"]')
        .get_by_role("link", name="SYNTHETIC-LOT-RESIN-B-C6")
        .last
    )
    path = link.get_attribute("href")
    link.click()
    page.get_by_role("link", name="Record receipt", exact=True).click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("12 g")
    field(page, "Quantity received").fill("12")
    for name, answer in [
        ("identity_ok", "yes"),
        ("container_ok", "no"),
        ("quantity_ok", "yes"),
        ("condition", "kept"),
    ]:
        dialog.locator(f"input[name='{name}'][value='{answer}']").check()
    pick(
        field(page, "Stored in"),
        label="SYNTHETIC-RESIN-STORE · Synthetic resin sample store (Synthetic indoor store)",
    )
    field(page, "Observations").fill("Synthetic outer case dented")
    assert submit_signed(page, "Record receipt") == 302
    expect(page.get_by_text("awaits quality assessment before its tests")).to_be_visible()
    page.goto(base + reverse("analytical:lot_testing", args=[lot]))
    expect(page.get_by_text("found a deviation that awaits quality")).to_be_visible()
    return path


def _accept_receipt(page, base, path, pin):
    page.goto(base + path)
    page.get_by_role("link", name="Assess receipt", exact=True).click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("Container C6")
    expect(dialog).to_contain_text("prevents QC release")
    dialog.get_by_label("Accept the sample for testing with the deviation").check()
    field(page, "Assessment").fill("Synthetic container and label intact")
    field(page, "Signing username").fill("demo_quality")
    field(page, "Signature PIN").fill(pin)
    assert submit_signed(page, "Sign assessment") == 302
    expect(page.get_by_text("SYNTHETIC-LOT-RESIN-B-C6 accepted for testing.")).to_be_visible()


def _assign_late_test(page, base, lot):
    page.goto(base + reverse("analytical:lot_testing", args=[lot]))
    page.get_by_role("button", name="Assign container tests").click()
    expect(page.get_by_text("Assigned 1 individual test.")).to_be_visible()
    page.goto(base + reverse("quality:lot_detail", args=[lot]))
    expect(page.get_by_text("Container C6 needs a reviewed")).to_be_visible()
    expect(page.get_by_text("Sample 1 more container")).to_have_count(0)


def _review(page, base, pending, pin):
    page.goto(base + reverse("analytical:test_detail", args=[pending]))
    page.get_by_role("link", name="Sign review", exact=True).click()
    expect(page.get_by_role("dialog")).to_be_visible()
    assert sign(page, "demo_reviewer", "Sign and review", "Check the sixth container", pin) == 302
    expect(page.get_by_text("Reviewed · conforms", exact=True)).to_be_visible()


def _release(page, base, first, second, pin, artifacts):
    page.goto(base + reverse("quality:lot_detail", args=[second]))
    expect(page.get_by_text("Sample 1 more container")).to_be_visible()
    page.goto(base + reverse("quality:lot_detail", args=[first]))
    page.get_by_role("link", name="Review disposition", exact=True).click()
    expect(page.get_by_role("dialog")).to_be_visible()
    assert sign(page, "demo_quality", "Sign approved", "Reviewed every container", pin) == 302
    expect(page.locator(".vr-page-meta").get_by_text("Released", exact=True)).to_be_visible()
    page.get_by_role("link", name="Issue certificate of analysis", exact=True).click()
    label = "Conforms, 6 of 6 containers"
    expect(page.get_by_text(label)).to_have_count(1)
    page.get_by_role("link", name="Continue to signing", exact=True).click()
    expect_form(page, base + reverse("reporting:issue_sign", args=[first]))
    field(page, "Issued to").fill("Synthetic materials department")
    assert (
        sign(
            page,
            "demo_quality",
            "Sign and issue certificate",
            "Issue the verified result",
            pin,
        )
        == 302
    )
    page.get_by_role("link", name="Version 1", exact=True).click()
    expect(page.get_by_text(label)).to_have_count(1)
    _check_page(page, artifacts, "issued")
    with page.expect_download() as pending:
        page.get_by_role("link", name="Download PDF", exact=True).click()
    assert Path(pending.value.path()).read_bytes().startswith(b"%PDF-")
    with page.expect_download() as pending:
        page.get_by_role("link", name="Download data", exact=True).click()
    (row,) = json.loads(Path(pending.value.path()).read_bytes())["results"]
    assert row["reportable"] == label and len(row["reviews"]) == 6
    assert {review["container"] for review in row["reviews"]} == {f"C{i}" for i in range(1, 7)}
    expect(page.get_by_text("Test identity reviewed for container C6", exact=True)).to_be_visible()
    expect(page.get_by_text("Plan minimum 6 containers", exact=True)).to_be_visible()


def _controls():
    spec = Specification.objects.get(material__code=MATERIAL)
    plan = SamplingPlan.objects.get(material__code=MATERIAL)
    return spec.pk, plan.pk, str(Method.objects.get(code="visual-inspection"))


def _period(page):
    # Later versions leave both received lots' frozen requirements untouched.
    today = timezone.localdate()
    for name, days in (("Effective from", 220), ("Effective until", 300)):
        control = page.get_by_role("dialog").get_by_label(re.compile("^" + name)).first
        wait_for_enhanced(control)
        control.fill(f"{today + timedelta(days=days)} 10:00")
        control.press("Tab")
    field(page, "Reason for change").fill("Prospective synthetic control")
    assert submit_signed(page, "Create draft version") == 302


def _draft(page, base):
    spec, plan, method = db_call(_controls)
    path = reverse("catalog:specification_version_new", args=[spec])
    page.goto(base + path)
    expect_form(page, path)
    field(page, "Basis").fill("Synthetic resin drawing")
    _period(page)
    page.get_by_role("link", name="Add test", exact=True).first.click()
    expect(page.get_by_role("dialog")).to_be_visible()
    field(page, "Code").fill("surface")
    field(page, "Name").fill("Surface")
    pick(field(page, "Method"), label=method)
    field(page, "Position").fill("2")
    field(page, "For each sampled container").check()
    pick(field(page, "Result type"), "qualitative")
    pick(field(page, "Expected outcome"), "conforms")
    field(page, "Criterion").fill("Matches synthetic drawing")
    field(page, "Reason for change").fill("Separate result for each sample")
    assert submit_signed(page, "Add test") == 302
    expect(page.get_by_text("Required for each sampled container")).to_have_count(2)
    path = reverse("sampling:plan_version_new", args=[plan])
    page.goto(base + path)
    expect_form(page, path)
    pick(field(page, "Basis"), "fixed")
    field(page, "Parameter").fill("4")
    field(page, "Validated procedure reference").fill("SYN-VAL-RESIN-03")
    field(page, "Compositing allowed").check()
    field(page, "Maximum containers per composite").fill("2")
    field(page, "Minimum total amount").fill("12")
    pick(field(page, "Amount unit"), "g")
    field(page, "Instructions").fill("Keep synthetic samples separate")
    field(page, "Rationale").fill("Synthetic procedure record")
    _period(page)
    expect(page.get_by_text("SYN-VAL-RESIN-03")).to_be_visible()


def _drafts():
    spec = Specification.objects.get(material__code=MATERIAL)
    plan = SamplingPlan.objects.get(material__code=MATERIAL)
    return spec.revisions.get(status="draft").pk, plan.revisions.get(status="draft").pk


def _approve(page, base, pin):
    spec, plan = db_call(_drafts)
    for name, pk in [("catalog:specification_approve", spec), ("sampling:plan_approve", plan)]:
        path = reverse(name, args=[pk])
        page.goto(base + path)
        expect_form(page, path)
        dialog = page.get_by_role("dialog")
        if name.startswith("catalog"):
            expect(dialog.get_by_text("Required for each sampled container")).to_have_count(2)
        else:
            expect(dialog.get_by_text("SYN-VAL-RESIN-03")).to_be_visible()
            expect(dialog.get_by_text("Up to 2 containers each")).to_be_visible()
        field(page, "Approval comment").fill("Checked the marked line and individual counts")
        field(page, "Signing username").fill("demo_quality")
        field(page, "Signature PIN").fill(pin)
        assert submit_signed(page, "Sign and approve") == 302
        expect(page.get_by_text("approved and signed.")).to_be_visible()


def exercise(base, browser, password, pin, artifacts=None):
    first, second, pending = db_call(_lots)

    @contextmanager
    def session(role):
        errors = []
        page = browser.new_page(viewport=WIDE)
        watch(page, errors)
        try:
            sign_in(page, base, role, password)
            yield page
            no_violations(page, errors)
        finally:
            page.context.close()

    with session("demo_analyst") as page:
        _resolve_hold(page, base, first)
        _sampling(page, base, first, second, artifacts)
    with session("demo_reviewer") as page:
        page.goto(base + reverse("analytical:lot_testing", args=[first]))
        _testing_headings(page, artifacts, "reviewer-testing")
        _review(page, base, pending, pin)
    with session("demo_quality") as page:
        _release(page, base, first, second, pin, artifacts)
    with session("demo_analyst") as page:
        last_sample = _finish_collection(page, base, second)
    with session("demo_quality") as page:
        _accept_receipt(page, base, last_sample, pin)
    with session("demo_analyst") as page:
        _assign_late_test(page, base, second)
    with session("demo_config_author") as page:
        _draft(page, base)
    with session("demo_quality") as page:
        _approve(page, base, pin)


def test_each_container_needs_its_own_review(demo_env, live_server, artifacts):
    call_command("reset_demo", interactive=False, publish_accounts=True, verbosity=0)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            exercise(live_server.url, browser, PASSWORD, PIN, artifacts)
        finally:
            browser.close()
