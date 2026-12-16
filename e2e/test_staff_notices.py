"""Shared request failures use the staff notice without changing the underlying form."""

import pytest
from django.contrib.auth.models import Group
from django.core.handlers.wsgi import WSGIHandler
from django.urls import reverse
from django.utils import translation
from helpers import PASSWORD, browser_page, no_violations, sign_in, watch
from playwright.sync_api import expect

from tests.test_notice_messages import DENIED, FAILED, OFFLINE
from tests.test_notice_messages import notice_catalog as notice_catalog  # noqa: F401


def exercise_request_errors(page, *, denied, failed, offline, label, dismiss):
    search = page.get_by_label("Find lot")
    search.fill("SYN-DRAFT")
    notice = page.locator(".vr-messages [data-vr-request-error]")
    for status, text in [(503, failed), (403, denied), (None, offline)]:
        page.evaluate(
            """status => document.dispatchEvent(new CustomEvent(
                status === null ? "htmx:sendError" : "htmx:responseError",
                {detail: {target: document.querySelector(".vr-main"), xhr: {status}}}
            ))""",
            status,
        )
        expect(notice).to_have_count(1)
        expect(notice).to_be_focused()
        expect(notice).to_have_attribute("role", "alert")
        expect(notice.locator('[data-tone="danger"]')).to_have_text(label)
        expect(notice.locator("[data-vr-notice-text]")).to_have_text(text)
        expect(search).to_have_value("SYN-DRAFT")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    notice.get_by_role("button", name=dismiss, exact=True).click()
    expect(notice).to_have_count(0)
    # Errors from a form dialog stay in that dialog.
    page.evaluate("""() => document.dispatchEvent(new CustomEvent("htmx:sendError",
        {detail: {target: document.querySelector("#vr-form-dialog")}}))""")
    expect(notice).to_have_count(0)
    expect(search).to_have_value("SYN-DRAFT")


@pytest.mark.django_db(transaction=True)
def test_request_failure_notices_in_english_and_a_review_catalog(
    live_server, django_user_model, notice_catalog, monkeypatch
):
    user = django_user_model.objects.create_user("notice_reader", password=PASSWORD)
    user.groups.add(Group.objects.get_or_create(name="analyst")[0])
    original = WSGIHandler.__call__

    def preview(handler, environ, start_response):
        with translation.override("fr"):
            return original(handler, environ, start_response)

    with browser_page() as page:
        errors = []
        watch(page, errors)
        sign_in(page, live_server.url, user.username)
        page.goto(live_server.url + reverse("quality:lot_list"))
        exercise_request_errors(
            page,
            denied=DENIED,
            failed=FAILED.format(status=503),
            offline=OFFLINE,
            label="Error",
            dismiss="Dismiss",
        )
        no_violations(page, errors)
        monkeypatch.setattr(WSGIHandler, "__call__", preview)
        page.set_viewport_size({"width": 390, "height": 844})
        page.reload()
        exercise_request_errors(
            page,
            denied="TEST DENIED",
            failed='503 TEST "RETRY" & <keep>',
            offline="TEST OFFLINE",
            label="TEST ERROR",
            dismiss='TEST "CLOSE"',
        )
        no_violations(page, errors)
