"""A trend chart of stability results, in Chromium: quality creates the chart of the long-term
assay from a study of three tested batches, drafts its rules, another quality person approves
them with a signature, a fourth study's result at 9 months breaks the rules, and quality sees the
alert on the chart and the study and opens an out-of-trend evaluation of it."""

import re

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from helpers import ACTION_TIMEOUT_MS, db_call, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from core.models import ElectronicSignature
from core.services import set_pin
from laboratory.tests.helpers import PASSWORD, PIN, ROLES
from trending.models import Evaluation, Limits
from trending.tests.studies import INTERVALS, history, new_study, result


@pytest.fixture
def people(django_user_model):
    users = {}
    for name, roles in ROLES.items():
        user = django_user_model.objects.create_user(name, password=PASSWORD)
        user.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        if name not in ("auditor", "admin"):
            set_pin(actor=user, pin=PIN, password=PASSWORD)
        users[name] = user
    return users


@pytest.mark.django_db(transaction=True)
def test_a_stability_result_out_of_trend_is_flagged_and_evaluated(live_server, people, artifacts):
    studies, config = history(people)
    errors = []

    def fourth_study():
        study = new_study(people, studies[0].protocol, config, 4)
        tests = [
            result(people, study, interval, value)
            for interval, value in zip(INTERVALS, ("100.2", "99.6", "98.9", "95.5"), strict=True)
        ]
        return study, tests

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))

        def goto(name, *args):
            page.goto(live_server.url + reverse(name, args=args))

        def login(person):
            goto("login")
            page.get_by_label(re.compile(r"^Username\b")).fill(person.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))

        def sign_out():
            page.get_by_role("button", name="Sign out", exact=True).click()

        def field(label):
            return labelled(page, label)

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            # Quality creates the chart from a study and drafts its rules.
            login(people["quality"])
            goto("stability:study_detail", studies[0].pk)
            page.locator(".vr-page-actions").get_by_role("button", name="More").click()
            page.get_by_role("link", name="Trend chart", exact=True).click()
            pick(field("Storage condition"), label="Long-term")
            pick(field("Test"), label="assay · Assay (%)")
            field("Reason").fill("Follow the stability assay")
            page.get_by_role("button", name="Create chart", exact=True).click()
            expect(page.get_by_text(re.compile(r"TC-\d+ created\."))).to_be_visible()
            expect(page.locator("svg.vr-trend-plot")).to_be_visible()
            chart_url = page.url
            page.get_by_role("link", name="Draft rules", exact=True).click()
            for label in (
                "A result outside the prediction interval of its study's earlier results",
                "A result outside the prediction interval of other studies at its time point",
                "A change from the study's initial result of at least the amount set",
                "The study's line outside the acceptance criterion at the shelf life",
            ):
                page.get_by_label(label, exact=True).check()
            page.get_by_label("95 %", exact=True).check()
            field("Earlier time points needed").fill("3")
            field("Change from the initial result").fill("2")
            field("Shelf life (months)").fill("12")
            field("Basis of the rules").fill("Synthetic stability trend procedure")
            field("Reason for change").fill("First rules")
            page.get_by_role("button", name="Save draft", exact=True).click()
            expect(page.get_by_text("Rules v1 drafted.")).to_be_visible()
            expect(page.get_by_text("You drafted or changed this version")).to_be_visible()
            rules_url = page.url
            sign_out()

            # Another quality person approves them with a signature.
            login(people["quality2"])
            page.goto(rules_url)
            page.get_by_role("link", name="Approve rules", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            field("Signing username").fill(people["quality2"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Independent review of the rules")
            page.get_by_role("button", name="Sign and approve", exact=True).click()
            expect(page.get_by_text(re.compile(r"TC-\d+ v1 approved\."))).to_be_visible()
            sign_out()

            # A fourth study falls out of trend at 9 months.
            study, tests = db_call(fourth_study)
            login(people["quality"])
            page.goto(chart_url)
            expect(page.get_by_text("1 open alert").first).to_be_visible()
            marks = page.locator('svg.vr-trend-plot path.vr-shelf-mark[data-state="alert"]')
            expect(marks).to_have_count(1)
            shots("stability-trend-alert")
            goto("stability:study_detail", study.pk)
            expect(page.get_by_text("Out-of-trend alerts").first).to_be_visible()
            page.goto(chart_url)
            page.get_by_role("link", name="Evaluate alerts", exact=True).click()
            expect(
                page.get_by_label(re.compile(rf"^{tests[3].label} · STB-TREND-4"))
            ).to_be_checked()
            field("Reason").fill("Look into the fall at 9 months")
            page.get_by_role("button", name="Open evaluation", exact=True).click()
            expect(page.get_by_text(re.compile(r"OOT-\d+ opened\."))).to_be_visible()
            expect(
                page.get_by_text(re.compile("Outside the 95 % prediction interval")).first
            ).to_be_visible()
            shots("stability-trend-evaluation")
        finally:
            browser.close()

    limits = Limits.objects.get()
    assert limits.state == "approved" and limits.basis == "stability" and limits.confidence == 95
    assert ElectronicSignature.objects.filter(meaning="approved", signer=people["quality2"])
    evaluation = Evaluation.objects.get()
    alert = evaluation.alerts.get()
    assert alert.test_id == tests[3].pk and alert.details["study"] == "STB-TREND-4"
    assert errors == []
