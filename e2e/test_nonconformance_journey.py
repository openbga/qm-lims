"""Two confirmed out-of-specification results, in Chromium: a reviewer records the first one's
nonconformance from the investigation, which the signed conclusion keeps; the second is refused
until the reason no nonconformance is needed is given; and the investigation page fits a
phone."""

import re

import pytest
from django.urls import reverse
from helpers import PASSWORD, expect_form, field, fill_signature, home_url, submit_signed
from playwright.sync_api import expect, sync_playwright

from analytical import services as analytical
from analytical.models import Investigation
from nonconformances import services as nonconformances
from tests.test_result_types_journey import build_world, review, run

WIDER_THAN_THE_PAGE = """() => [...document.querySelectorAll('body *')]
  .filter(e => !e.closest('.vr-table-wrap') && e.getBoundingClientRect().right > innerWidth + 0.5)
  .slice(0, 12)
  .map(e => `${e.tagName}.${String(e.className).slice(0, 40)} right=`
    + `${Math.round(e.getBoundingClientRect().right)}`)"""


def open_session(playwright, base, width=1440, height=1000):
    browser = playwright.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": width, "height": height})

    def login(username):
        page.goto(base + reverse("login"))
        page.get_by_label(re.compile(r"^Username\b")).fill(username)
        page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page).to_have_url(home_url(base))

    return browser, page, login


def failing_world(django_user_model):
    """Two failing results (impurity on its exclusive limit, salmonella present), each reviewed
    and investigated with a laboratory assessment by an analyst who concludes neither."""
    world = build_world(django_user_model)
    submitted = run(world, impurity="5", salmonella="present")
    investigations = []
    for code in ("impurity", "salmonella"):
        test, investigation = submitted[code]
        review(world, test)
        analytical.add_entry(
            actor=world["people"]["analyst"],
            investigation=investigation,
            kind="assessment",
            text="Synthetic: no laboratory error found",
        )
        investigations.append(investigation)
    return world, investigations


@pytest.mark.django_db(transaction=True)
def test_a_confirmed_result_is_concluded_with_its_nonconformance(
    live_server, django_user_model, artifacts
):
    _, (first, second) = failing_world(django_user_model)
    base = live_server.url
    first_url = base + reverse("analytical:investigation_detail", args=[first.pk])
    second_url = base + reverse("analytical:investigation_detail", args=[second.pk])
    errors = []

    with sync_playwright() as playwright:
        browser, page, login = open_session(playwright, base)
        page.on("pageerror", lambda error: errors.append(str(error)))
        login("rt_reviewer")
        page.goto(first_url)
        panel = page.locator(
            "section", has=page.get_by_role("heading", name="Nonconformance", exact=True)
        )
        expect(panel).to_contain_text("No nonconformance is recorded")
        panel.get_by_role("link", name="Record nonconformance", exact=True).click()
        expect_form(
            page, base + reverse("analytical:investigation_nonconformance", args=[first.pk])
        )
        dialog = page.locator("#vr-form-dialog.show")
        field(dialog, "Quality system").fill("Synthetic QMS")
        field(dialog, "Nonconformance number").fill("NC-SYN-0500")
        field(dialog, "Link").fill("https://qms.example.invalid/nc/500")
        dialog.get_by_role("button", name="Record nonconformance", exact=True).click()
        expect(page).to_have_url(first_url)
        expect(panel).to_contain_text("NC-SYN-0500")
        expect(panel.get_by_role("link", name="NC-SYN-0500")).to_have_attribute(
            "rel", "noopener noreferrer"
        )
        page.screenshot(path=str(artifacts / "nonconformance-recorded.png"), full_page=True)
        browser.close()

    with sync_playwright() as playwright:
        browser, page, login = open_session(playwright, base)
        page.on("pageerror", lambda error: errors.append(str(error)))
        login("rt_approver")
        page.goto(first_url)
        page.get_by_role("link", name="Conclude", exact=True).click()
        expect_form(page, base + reverse("analytical:conclude", args=[first.pk]))
        dialog = page.locator("#vr-form-dialog.show")
        expect(dialog).to_contain_text("Synthetic QMS · NC-SYN-0500")
        expect(dialog.get_by_label(re.compile(r"^Nonconformance number"))).to_have_count(0)
        dialog.get_by_label(re.compile(r"Out-of-specification result confirmed")).check()
        field(dialog, "Conclusion").fill("Synthetic: the failure is confirmed")
        fill_signature(dialog, "rt_approver")
        assert submit_signed(page, "Sign conclusion") in (200, 302)
        expect(page).to_have_url(first_url)
        panel = page.locator(
            "section", has=page.get_by_role("heading", name="Nonconformance", exact=True)
        )
        expect(panel).to_contain_text("Kept by the signed conclusion")
        expect(panel.get_by_role("link", name="Correct nonconformance")).to_have_count(0)

        # The second: refused without a nonconformance or a reason, then concluded with one.
        page.goto(second_url)
        page.get_by_role("link", name="Conclude", exact=True).click()
        expect_form(page, base + reverse("analytical:conclude", args=[second.pk]))
        dialog = page.locator("#vr-form-dialog.show")
        dialog.get_by_label(re.compile(r"Out-of-specification result confirmed")).check()
        field(dialog, "Conclusion").fill("Synthetic: the failure is confirmed")
        fill_signature(dialog, "rt_approver")
        assert submit_signed(page, "Sign conclusion") == 422
        dialog = page.locator("#vr-form-dialog.show")
        expect(dialog).to_contain_text("concluded with its nonconformance")
        page.screenshot(path=str(artifacts / "nonconformance-required.png"), full_page=True)
        field(dialog, "Reason no nonconformance is needed").fill(
            "Synthetic: the same cause is followed in NC-SYN-0500"
        )
        fill_signature(dialog, "rt_approver")
        assert submit_signed(page, "Sign conclusion") in (200, 302)
        expect(page).to_have_url(second_url)
        expect(page.get_by_text("None needed, as signed with the conclusion")).to_be_visible()
        browser.close()

    with sync_playwright() as playwright:
        browser, page, login = open_session(playwright, base, width=390, height=844)
        login("rt_reviewer")
        page.goto(first_url)
        page.screenshot(path=str(artifacts / "nonconformance-phone.png"), full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.evaluate(
            WIDER_THAN_THE_PAGE
        )
        browser.close()

    assert not errors, errors
    closed = Investigation.objects.get(pk=first.pk)
    assert closed.outcome == "confirmed" and closed.nonconformance["number"] == "NC-SYN-0500"
    assert nonconformances.current(closed).recorded_by.username == "rt_reviewer"
    other = Investigation.objects.get(pk=second.pk)
    assert other.nonconformance["kind"] == "not_needed"
