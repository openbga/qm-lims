"""Quality compares two additional results with the signed release in Chromium."""

import re

import pytest
from django.urls import reverse
from helpers import browser_page, expect_form, field, login, pick, sign, submit_for_review
from playwright.sync_api import expect

from core.demo_laboratory.additional_testing import seed_additional_testing
from core.demo_laboratory.context import Context
from quality.models import Reassessment
from tests.test_reassessment import fresh, released_world


@pytest.mark.django_db(transaction=True)
def test_complaint_from_reserve_to_signed_comparison(live_server, django_user_model, artifacts):
    world = released_world(django_user_model, retest_in=None)
    people, lot = world["people"], world["lot"]
    before = lot.disposition_evidence
    ctx = Context(people={**people, "quality": people["author"]}, pins={})
    step = seed_additional_testing(ctx, lot)
    base = live_server.url
    lot_url = base + reverse("quality:lot_detail", args=[lot.pk])
    with browser_page() as page:
        login(page, live_server, people["author"])
        page.goto(lot_url)
        page.get_by_role("link", name="Open additional testing").click()
        expect_form(page, reverse("quality:additional_testing_new", args=[lot.pk]))
        pick(field(page, "Reason for testing"), "complaint")
        field(page, "Event number").fill(step.reference)
        page.locator('input[name="selected_tests"][value="identity"]').check()
        page.locator('input[name="selected_tests"][value="impurity"]').check()
        pick(field(page, "Sample origin"), "reserve")
        pick(field(page, "Reserve withdrawal"), str(step.pk))
        page.screenshot(path=str(artifacts / "additional-testing-open.png"))
        page.get_by_role("button", name="Open additional testing", exact=True).click()
        expect(page).to_have_url(re.compile(r"/additional-testing/\d+/$"))
        detail_url = page.url
        expect(page.get_by_text("Another quality person", exact=False)).to_be_visible()
        expect(page.get_by_text("Synthetic quality system", exact=False).first).to_be_visible()
        page.screenshot(path=str(artifacts / "additional-testing-record.png"), full_page=True)

    item = Reassessment.objects.get(withdrawal=step)
    tests = list(item.tests.all())
    assert {test.test_code for test in tests} == {"identity", "impurity"}
    with browser_page() as page:
        login(page, live_server, people["analyst"])
        for test in tests:
            page.goto(detail_url)
            page.get_by_role("link", name=test.label, exact=True).click()
            page.get_by_role("link", name="Record observation", exact=True).click()
            expect_form(page, reverse("analytical:observation_new", args=[test.pk]))
            if test.test_code == "identity":
                page.get_by_label("Conforms", exact=True).check()
                field(page, "What was observed").fill("Synthetic matching identity")
            else:
                field(page, "Observed value").fill("4.99")
            field(page, "Original record").fill("SYN-RAW-216")
            page.get_by_role("button", name="Record observation", exact=True).click()
            submit_for_review(page, "Synthetic original complete")
            expect(page.get_by_text("Awaiting review", exact=True)).to_be_visible()
            expect(page.get_by_role("link", name="Sign review", exact=True)).to_have_count(0)
    with browser_page() as page:
        login(page, live_server, people["reviewer"])
        for test in tests:
            page.goto(base + reverse("analytical:test_detail", args=[test.pk]))
            page.get_by_role("link", name="Sign review", exact=True).click()
            expect_form(page, reverse("analytical:test_review", args=[test.pk]))
            assert (
                sign(page, people["reviewer"].username, "Sign and review", "Independent review")
                == 302
            )
            expect(page.get_by_text("Reviewed · conforms", exact=True)).to_be_visible()
    with browser_page(viewport={"width": 390, "height": 844}) as page:
        login(page, live_server, people["approver"])
        page.goto(detail_url)
        page.get_by_role("link", name="Conclude additional testing").click()
        expect_form(page, reverse("quality:additional_testing_conclude", args=[item.pk]))
        page.get_by_label("Results agree", exact=True).check()
        assert (
            sign(page, people["approver"].username, "Sign and conclude", "Synthetic agreement")
            == 302
        )
        expect(page.locator(".vr-page-meta")).to_contain_text("Results agree")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=str(artifacts / "additional-testing-signed-phone.png"), full_page=True)
        page.goto(lot_url)
        expect(page.get_by_text("Results agree", exact=True)).to_be_visible()
    assert fresh(item).outcome == "agree"
    assert fresh(lot).disposition_evidence == before
