"""Compare a four-digit queue, its linked list and the corresponding filtered audit trail."""

from urllib.parse import parse_qs, urlsplit

import pytest
from django.db import transaction
from django.urls import reverse
from helpers import browser_page, login, no_violations, watch
from playwright.sync_api import expect

from laboratory.tests.conftest import people  # noqa: F401
from laboratory.tests.helpers import PASSWORD, make_reagent


@pytest.mark.django_db(transaction=True)
def test_filtered_counts_match_across_pages(live_server, people, settings):  # noqa: F811
    settings.DISPLAY_NUMBER_FORMAT = "grouped-point"
    with transaction.atomic():
        for i in range(1001):
            make_reagent(people, f"SYN-{i:04d}", release=False)

    errors = []
    with browser_page() as page:
        watch(page, errors)
        login(page, live_server, people["quality"], password=PASSWORD)
        page.goto(live_server.url + reverse("laboratory:overview"))
        queue = page.get_by_role("row", name="Reagent lots awaiting release")
        expect(queue.locator("td").first).to_have_text("1,001")
        queue.get_by_role("link").click()
        expect(page).to_have_url(
            live_server.url + reverse("laboratory:reagent_list") + "?status=received"
        )
        footer = page.locator(".vr-pagination p.vr-count")
        expect(footer).to_contain_text("of 1,001")
        no_violations(page, errors)

        page.goto(live_server.url + reverse("core:audit") + "?action=reagent.received")
        summary = page.locator("main p").filter(has_text="matching events")
        expect(summary).to_contain_text("1,001 matching events.")
        expect(footer).to_contain_text("of 1,001 audit events")
        page.get_by_role("link", name="Next page").click()
        assert parse_qs(urlsplit(page.url).query) == {"action": ["reagent.received"], "page": ["2"]}
        expect(summary).to_contain_text("1,001 matching events.")
        expect(footer).to_contain_text("of 1,001 audit events")
        no_violations(page, errors)
