"""Approve a synthetic component scheme, then switch across three lots at a band edge."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from helpers import (
    db_call,
    expect_form,
    field,
    fill_signature,
    login,
    no_violations,
    pick,
    sign,
    submit_signed,
    watch,
)
from playwright.sync_api import expect, sync_playwright

from analytical import services as analytical
from catalog import attribute_plans
from core import stage_tests
from sampling.services import current_requirements
from tests import test_lot_inspections as cases
from tests.test_integrated_journey import PIN
from tests.test_lot_inspections import ROWS, build, people_for, receive


def add_scheme(page, base, version):
    url = base + reverse("catalog:specification_revision", args=[version])
    page.goto(url)
    page.get_by_role("link", name="Add test", exact=True).first.click()
    expect_form(page, reverse("catalog:test_new", args=[version]))
    field(page, "Code").fill("finish")
    field(page, "Name").fill("Finish defects")
    pick(field(page, "Method"), label="syn-cap-finish · Synthetic cap finish inspection")
    pick(field(page, "Result type"), "count")
    pick(field(page, "Unit"), "count")
    pick(field(page, "Acceptance table in stages"), attribute_plans.BY_LOT)
    pick(field(page, "The plan counts"), stage_tests.ITEMS)
    field(page, "Inspection procedure and version").fill("SYN-INSPECTION v2")
    field(page, "Inspection level").fill("Synthetic level B")
    field(page, "Lot-size bands").fill(ROWS)
    field(page, "Reason for change").fill("Use the controlled component scheme")
    page.get_by_role("button", name="Add test", exact=True).click()
    table = page.get_by_role("table", name="Tests and acceptance criteria")
    expect(table).to_contain_text("Synthetic level B")
    expect(table).to_contain_text("21 to 100 items · reduced")
    expect(table).to_contain_text("Double sampling: 8 units")


def approve_scheme(page, base, version, username, pin):
    url = reverse("catalog:specification_approve", args=[version])
    page.goto(base + url)
    expect(page.get_by_text("Synthetic level B", exact=False).first).to_be_visible()
    field(page, "Approval comment").fill("Independent check of the six synthetic plans")
    field(page, "Signing username").fill(username)
    field(page, "Signature PIN").fill(pin)
    assert submit_signed(page, "Sign and approve", url) == 302
    expect(page.get_by_text("syn-cap-general v1 approved and signed.")).to_be_visible()


def choose_inspection(page, base, lot_id, who, pin, severity, previous=None):
    page.goto(base + reverse("sampling:lot", args=[lot_id]))
    page.get_by_role("link", name="Select inspection", exact=True).click()
    expect_form(page, reverse("sampling:inspection", args=[lot_id]))
    dialog = page.locator("#vr-form-dialog.show")
    expect(dialog).to_contain_text("SYN-INSPECTION v2")
    if previous:
        expect(dialog).to_contain_text(f"{previous.capitalize()} for")
    else:
        expect(dialog).to_contain_text("First selection for this source")
    pick(field(dialog, "Inspection for finish (general)"), severity)
    dialog.get_by_label("I confirm the receipt covers the whole inspection lot").check()
    field(dialog, "Site record supporting the selection").fill("SYN-REVIEW-6")
    assert sign(page, who, "Sign inspection selection", "Review of this lot in series", pin) == 302
    expect(dialog).not_to_be_visible()
    expect(page.locator("#inspection-heading")).to_be_visible()
    expect(page.get_by_text(f"finish · {severity.capitalize()}", exact=True)).to_be_visible()
    expect(page.locator('[data-signature-meaning="inspection_selected"]')).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


@pytest.mark.django_db(transaction=True)
def test_author_approves_independently_and_quality_switches_prospectively(
    live_server, django_user_model
):
    people = people_for(django_user_model)
    world = build(people, PIN, draft=True)
    base = live_server.url
    version = world["spec"].pk
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        def open_as(who):
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(10_000)
            watch(page, errors)
            login(page, live_server, people[who])
            return page

        try:
            author = open_as("author")
            add_scheme(author, base, version)
            quality = open_as("approver")
            approve_scheme(quality, base, version, people["approver"].username, PIN)
            first = None
            previous = None
            for n, (size, severity) in enumerate(
                [(20, "normal"), (21, "tightened"), (22, "reduced")]
            ):
                lot = db_call(
                    lambda n=n, size=size: receive(world, number=f"SYN-BAND-{n}", size=size)
                )
                if n == 1:
                    quality.set_viewport_size({"width": 390, "height": 850})
                choose_inspection(
                    quality, base, lot.pk, people["approver"].username, PIN, severity, previous
                )
                previous = severity
                if first is None:
                    first = lot
            assert (
                db_call(lambda: current_requirements(first)["inspections"][0]["severity"])
                == "normal"
            )
            quality.goto(base + reverse("quality:lot_detail", args=[first.pk]))
            refusal = quality.locator('[data-refused="disposition"]')
            expect(refusal).to_be_visible()
            expect(refusal).to_contain_text("own receipt, supplier certificate, sampling")
            expect(refusal).to_contain_text("an inspection selection you signed")
            for action in ("Review disposition", "Reject lot"):
                expect(quality.get_by_role("link", name=action, exact=True)).to_have_count(0)
            reader = open_as("reviewer")
            reader.goto(base + reverse("sampling:lot", args=[first.pk]))
            expect(reader.get_by_text("finish · Normal", exact=True)).to_be_visible()
            expect(reader.get_by_role("link", name="Select inspection")).to_have_count(0)
            for page in (author, quality, reader):
                no_violations(page, errors)
        finally:
            browser.close()


def held_dialog(page, url, action):
    page.get_by_role("link", name=action, exact=True).click()
    expect_form(page, url)
    dialog = page.locator("#vr-form-dialog.show")
    expect(dialog).to_contain_text("Inspection held")
    expect(dialog).to_contain_text("This signature cannot lift the hold.")
    return dialog


def close_unfinished(page, base, test, username, pin):
    page.goto(base + reverse("analytical:test_detail", args=[test.pk]))
    dialog = held_dialog(
        page, reverse("analytical:test_not_completed", args=[test.pk]), "Record not completed"
    )
    expect(dialog.get_by_label("On the same sample")).to_have_count(0)
    pick(field(dialog, "Cause"), "other")
    field(dialog, "Why the test cannot be completed").fill(
        "The corrected receipt no longer identifies the original lot"
    )
    fill_signature(dialog, username, pin)
    assert submit_signed(page, "Sign: not completed") == 302
    expect(dialog).not_to_be_visible()
    expect(page.get_by_role("status").filter(has_text="cannot be completed")).to_be_visible()


def review_held_failure(quality, reviewer, base, test, investigation, world, who, pin):
    test_url = base + reverse("analytical:test_detail", args=[test.pk])
    quality.goto(test_url)
    held_dialog(quality, reverse("analytical:test_late_start", args=[test.pk]), "Accept late start")
    assert (
        sign(quality, who, "Sign: accept the late start", "Review timing of existing result", pin)
        == 302
    )
    expect(quality.get_by_text("accepted by quality").first).to_be_visible()
    reviewer.goto(test_url)
    expect(reviewer.get_by_role("link", name="Return test")).to_have_count(0)
    dialog = held_dialog(reviewer, reverse("analytical:test_review", args=[test.pk]), "Sign review")
    assert (
        sign(
            reviewer,
            world["people"]["reviewer"].username,
            "Sign and review",
            "Review the original failing result",
            pin,
        )
        == 302
    )
    expect(dialog).not_to_be_visible()
    db_call(
        lambda: analytical.add_entry(
            actor=world["people"]["reviewer"],
            investigation=investigation,
            kind="assessment",
            text="Synthetic assessment on the original frozen record",
        )
    )
    quality.goto(base + reverse("analytical:investigation_detail", args=[investigation.pk]))
    dialog = held_dialog(
        quality, reverse("analytical:conclude", args=[investigation.pk]), "Conclude"
    )
    dialog.get_by_label("Out-of-specification result confirmed").check()
    field(dialog, "Conclusion").fill("The failure is confirmed against the original plan")
    field(dialog, "Reason no nonconformance is needed").fill("Synthetic investigation only")
    fill_signature(dialog, who, pin)
    assert submit_signed(quality, "Sign conclusion") == 302
    expect(dialog).not_to_be_visible()
    expect(quality.get_by_text("None needed, as signed with the conclusion")).to_be_visible()
    quality.goto(base + reverse("sampling:lot", args=[test.lot_id]))
    expect(quality.locator("main")).to_contain_text("changes the population or source")
    expect(quality.get_by_role("link", name="Replace requirements", exact=True)).to_have_count(0)


@pytest.mark.django_db(transaction=True)
def test_receipt_hold_preserves_data_review_and_investigation(live_server, django_user_model):
    people = people_for(django_user_model)
    world = build(people, PIN, holding_hours=1)
    first = cases.choose(world, receive(world))
    second = cases.choose(world, receive(world, number="SYN-CAP-02"))
    unfinished = cases.start(world, first)
    submitted = cases.start(world, second, sampled_at=timezone.now() - timedelta(hours=2))
    for test in (unfinished, submitted):
        cases.record(world, test, "3")
    _, investigation = cases.submit(world, submitted)
    for lot in (first, second):
        cases.correct(world, lot, size=23)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            quality = browser.new_page(viewport={"width": 390, "height": 844})
            reviewer = browser.new_page()
            for page, name in [(quality, "independent"), (reviewer, "reviewer")]:
                page.set_default_timeout(10_000)
                watch(page, errors)
                login(page, live_server, people[name])
            who = people["independent"].username
            close_unfinished(quality, live_server.url, unfinished, who, PIN)
            review_held_failure(
                quality, reviewer, live_server.url, submitted, investigation, world, who, PIN
            )
            for page in (quality, reviewer):
                no_violations(page, errors)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        finally:
            browser.close()
    unfinished.refresh_from_db()
    assert unfinished.not_completed_record["outside_limits"]
    investigation.refresh_from_db()
    assert investigation.outcome == "confirmed"


@pytest.mark.django_db(transaction=True)
def test_lot_record_routes_the_analyst_through_the_selected_plan(live_server, django_user_model):
    from helpers import browser_page

    from sampling.services import current_records

    people = people_for(django_user_model)
    world = build(people, PIN)
    lot = receive(world)
    detail = live_server.url + reverse("quality:lot_detail", args=[lot.pk])
    errors = []
    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, people["analyst"])
        add = page.get_by_role("link", name="Add sample", exact=True)
        record = page.get_by_role("link", name="Record sampling", exact=True)
        page.goto(detail)
        expect(add).to_have_count(0)
        expect(record).to_have_count(0)
        expect(page.locator("main")).to_contain_text("Applicability hold")

        chosen = db_call(lambda: cases.choose(world, lot))
        page.reload()
        expect(add).to_have_count(0)
        record.click()
        expect_form(page, reverse("sampling:sampling_new", args=[lot.pk]))
        dialog = page.locator("#vr-form-dialog.show")
        field(dialog, "Sample reference").fill("SYN-CAP-PLAN")
        field(dialog, "Location").fill("Synthetic station")
        field(dialog, "Containers in lot").fill("1")
        field(dialog, "Containers sampled").fill("1")
        field(dialog, "Container identifiers").fill("SYN-C1")
        field(dialog, "Total amount collected").fill("1")
        field(dialog, "Reason").fill("Record the sample with its approved plan")
        dialog.get_by_role("button", name="Record sampling", exact=True).click()
        expect(page).to_have_url(live_server.url + reverse("sampling:lot", args=[lot.pk]))
        expect(page.get_by_text("Sample SYN-CAP-PLAN recorded.", exact=True)).to_be_visible()

        testing = live_server.url + reverse("analytical:lot_testing", args=[lot.pk])
        page.goto(testing)
        assign = page.get_by_role(
            "button", name="Assign required tests to SYN-CAP-PLAN", exact=True
        )
        expect(assign).to_be_visible()
        db_call(lambda: cases.correct(world, chosen, container_description="Corrected case"))
        # A page already open must also be refused under the lot lock.
        assign.click()
        expect(page.locator("main")).to_contain_text("The receipt changed after the inspection")
        expect(assign).to_have_count(0)
        page.goto(detail)
        expect(add).to_have_count(0)
        expect(record).to_have_count(0)
        expect(page.locator("main")).to_contain_text("Inspection held")
        no_violations(page, errors)
    assert current_records(lot)[lot.samples.get().pk].sample.reference == "SYN-CAP-PLAN"
