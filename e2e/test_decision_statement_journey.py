"""Browser journey, in Chromium: quality adds an assay of 95.0 to 105.0 % judged by a non-binary
statement with the laboratory's expanded uncertainty U = 0.8 % (k = 2) to a draft specification;
a guard band multiplier above 3 is refused in the form; the version states the pass limits; an
analyst's result of 95.5 %, inside the limits but closer than w to one, conforms with no
investigation and is stated as a conditional pass on the test's page and its status, also on a
phone (synthetic data only)."""

import re

import pytest
from django.urls import reverse
from helpers import db_call, expect_form, field, home_url, pick, submit_for_review
from playwright.sync_api import expect, sync_playwright
from test_decision_rule_journey import fill_line, lot_under_test, world  # noqa: F401 (fixture)

from analytical.models import AnalyticalTest, Investigation
from tests.test_integrated_journey import PASSWORD

STATED = (
    "non-binary statement, U = 0.8 % (k = 2), guard band w = U = 0.8 %: pass from 95.8 to 104.2 %"
)


def fill_non_binary(page, multiplier):
    fill_line(page, "0.8")
    pick(field(page, "Decision rule"), "non_binary")
    field(page, "Guard band multiplier r").fill(multiplier)
    field(page, "Reason for change").fill("Assay agreed with a non-binary statement")


@pytest.mark.django_db(transaction=True)
def test_a_result_closer_than_w_to_a_limit_is_a_conditional_pass(
    live_server,
    world,  # noqa: F811
    artifacts,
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
            # Quality adds the assay with a non-binary statement; r above 3 is refused first.
            page = session(people["author"])
            version_url = base + reverse("catalog:specification_revision", args=[world["spec"].pk])
            page.goto(version_url)
            page.get_by_role("link", name="Add test", exact=True).first.click()
            expect_form(page, reverse("catalog:test_new", args=[world["spec"].pk]))
            fill_non_binary(page, "3.5")
            page.get_by_role("button", name="Add test", exact=True).click()
            expect(page.get_by_text("greater than 0 and at most 3")).to_be_visible()
            field(page, "Guard band multiplier r").fill("")
            field(page, "Reason for change").fill("Assay agreed with a non-binary statement")
            page.screenshot(path=str(artifacts / "decision-statement-add-line.png"), full_page=True)
            page.get_by_role("button", name="Add test", exact=True).click()
            expect(page).to_have_url(version_url)
            tests = page.get_by_role("table", name="Tests and acceptance criteria")
            expect(tests.get_by_text(STATED)).to_be_visible()

            test = db_call(lambda: lot_under_test(world))
            assert test.requirement["decision_rule"]["rule"] == "non_binary"
            test_url = base + reverse("analytical:test_detail", args=[test.pk])

            # The analyst's 95.5 % lies inside 95.0 %, closer than w: it conforms, conditionally.
            analyst = session(people["analyst"])
            analyst.goto(test_url)
            expect(analyst.get_by_text("pass from 95.8 to 104.2 %").first).to_be_visible()
            submit_for_review(analyst, "Both titrations recorded")
            expect(analyst.get_by_text("Statement of conformity")).to_be_visible()
            expect(analyst.get_by_text("Awaiting review · conditional pass").first).to_be_visible()
            analyst.screenshot(
                path=str(artifacts / "decision-statement-conditional-pass.png"), full_page=True
            )
            submitted = db_call(lambda: AnalyticalTest.objects.get(pk=test.pk))
            assert (submitted.conforms, submitted.reportable_text) == (True, "95.5")
            assert not db_call(lambda: Investigation.objects.filter(test_id=test.pk).exists())

            # On a phone the test record fits its width and states the result.
            phone = session(people["analyst"], width=390, height=844)
            phone.goto(test_url)
            expect(phone.get_by_text("Statement of conformity")).to_be_attached()
            assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
            phone.screenshot(path=str(artifacts / "decision-statement-phone.png"), full_page=True)
        finally:
            browser.close()
    assert errors == []
