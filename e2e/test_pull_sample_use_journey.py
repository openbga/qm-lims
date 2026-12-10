"""The quantity used by a test of a stability pull, in Chromium: on an open test of a pulled
pull, an analyst records the portion it took of the material pulled, is refused one larger than
what is left, records another and withdraws it as recorded in error; the pull shows what is
left after its tests and which tests used it."""

import re

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from helpers import ACTION_TIMEOUT_MS, db_call, expect_form, home_url, pick
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from analytical.models import SampleUse, SampleUseWithdrawal
from core.services import set_pin
from laboratory.tests.helpers import PASSWORD, PIN, ROLES
from stability.tests.helpers import assign, pulled, specified_study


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


@pytest.fixture
def world(people):
    """A pull of 5 g with its assay test assigned and open."""
    study, _ = specified_study(people)
    pull = pulled(people, study)
    (test,) = assign(people, pull)
    return {"pull": pull, "test": test, "label": pull.label}


@pytest.mark.django_db(transaction=True)
def test_an_analyst_records_what_a_pull_test_used(live_server, world, artifacts):
    pull, test, label = world["pull"], world["test"], world["label"]
    detail = live_server.url + reverse("analytical:test_detail", args=[test.pk])
    new = live_server.url + reverse("analytical:sample_use_new", args=[test.pk])
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))
        dialog = page.locator("#vr-form-dialog.show")
        panel = page.locator("section", has=page.get_by_role("heading", name="Sample used"))

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        def record(left, quantity, note):
            page.goto(detail)
            panel.get_by_role("link", name="Record sample used").click()
            expect_form(page, new)
            pick(labelled(dialog, "Taken from"), label=f"Stability pull {label} · {left} left")
            labelled(dialog, "Quantity used").fill(quantity)
            labelled(dialog, "Note").fill(note)
            dialog.get_by_role("button", name="Record sample used", exact=True).click()

        try:
            page.goto(live_server.url + reverse("login"))
            page.get_by_label(re.compile(r"^Username\b")).fill("analyst")
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))
            page.goto(detail)
            expect(panel).to_contain_text("No quantity recorded")
            expect(panel).to_contain_text(f"{label} 5 g")

            # A portion larger than what is left of the pull is refused, with what is left.
            record("5 g", "6", "Weighed for the assay")
            expect(dialog.get_by_text(f"Only 5 g is left of {label}.")).to_be_visible()

            record("5 g", "1.5", "Weighed for the assay")
            expect(
                page.get_by_text(f"1.5 g of {label} recorded as used by {test.label}.")
            ).to_be_visible()
            expect(page).to_have_url(detail)
            expect(panel).to_contain_text("Stability pull")
            expect(panel).to_contain_text(f"{label} 3.5 g")

            # A second portion recorded by mistake is withdrawn with a reason.
            record("3.5 g", "1", "Typed twice")
            expect(panel).to_contain_text(f"{label} 2.5 g")
            used = db_call(lambda: SampleUse.objects.get(quantity=1))
            panel.get_by_role("link", name=f"Withdraw 1 g of {label}", exact=True).click()
            expect_form(
                page, live_server.url + reverse("analytical:sample_use_withdraw", args=[used.pk])
            )
            labelled(dialog, "Reason").fill("Recorded twice for one preparation")
            dialog.get_by_role("button", name="Withdraw", exact=True).click()
            expect(page).to_have_url(detail)
            expect(panel).to_contain_text("Withdrawn")
            expect(panel).to_contain_text(f"{label} 3.5 g")
            shots("pull-sample-use-test")

            # The pull shows what is left after its tests and which tests used it.
            page.goto(live_server.url + reverse("stability:pull_detail", args=[pull.pk]))
            used_by = page.locator("section", has=page.get_by_role("heading", name="Used by tests"))
            expect(used_by).to_contain_text(test.label)
            expect(used_by).to_contain_text("Withdrawn")
            content = page.content()
            assert "Left after tests" in content and "3.5 g" in content
            shots("pull-sample-use-pull")

            assert db_call(lambda: SampleUse.objects.count()) == 2
            assert db_call(lambda: SampleUseWithdrawal.objects.count()) == 1
            assert errors == []
        finally:
            browser.close()
