"""Two quality people record and sign laboratory details in the staff dialogs."""

import pytest
from django.urls import reverse
from helpers import browser_page, expect_form, sign, sign_in
from playwright.sync_api import expect

from reporting.issuer import current
from reporting.models import IssuingLaboratory
from reporting.tests.conftest import PASSWORD, PIN, make_user


@pytest.mark.django_db(transaction=True)
def test_issuer_approval(live_server, django_user_model, artifacts):
    base = live_server.url
    for name in ("issuer-writer", "issuer-checker"):
        make_user(django_user_model, name, "quality")
    with browser_page() as page:
        sign_in(page, base, "issuer-writer", PASSWORD)
        page.goto(base + reverse("reporting:list"))
        page.get_by_role("link", name="Issuing laboratory", exact=True).click()
        page.get_by_role("link", name="New laboratory details", exact=True).click()
        expect_form(page, base + reverse("reporting:issuer_new"))
        for key, value in {
            "name": "Synthetic Laboratory",
            "address": "Laboratory Street",
            "telephone": "+1 202 555 0100",
            "reason": "New laboratory",
        }.items():
            page.locator(f'[name="{key}"]').fill(value)
        page.get_by_role("button", name="Record laboratory details").click()
        expect(page.get_by_text("Awaiting approval", exact=True).last).to_be_visible()
        expect(page.get_by_role("link", name="Approve laboratory details")).to_have_count(0)
        page.screenshot(path=str(artifacts / "issuer-pending.png"), full_page=True)
    item = IssuingLaboratory.objects.get()
    with browser_page(viewport={"width": 390, "height": 844}) as page:
        sign_in(page, base, "issuer-checker", PASSWORD)
        page.goto(base + reverse("reporting:issuer"))
        page.get_by_role("link", name="Approve laboratory details").click()
        expect_form(page, base + reverse("reporting:issuer_approve", args=[item.pk]))
        assert sign(page, "issuer-checker", "Sign and approve", "Address checked", pin=PIN) == 302
        expect(page.get_by_role("heading", name="In force")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.screenshot(path=str(artifacts / "issuer-current.png"), full_page=True)
    assert current()["name"] == "Synthetic Laboratory"
