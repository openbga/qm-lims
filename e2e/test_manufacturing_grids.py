"""Material lots and shipments have independent saved layouts and page controls."""

import pytest
from django.urls import reverse
from helpers import browser_page, login
from playwright.sync_api import expect

from manufacturing import services
from manufacturing.tests.conftest import EVIDENCE, SOURCE
from tests.receipts import on_site_receipt
from tests.test_lot_receipt import PASSWORD, approved_rules, receive, staff


def _batch(people):
    rules = approved_rules(people)
    actor = people["quality"]
    for i in range(1, 27):
        lot = receive(people, rules, on_site_receipt(), number=f"SYN-IN-{i:02}")
        if i == 1:
            batch = services.record_batch(actor=actor, lot=lot, **SOURCE, **EVIDENCE)
        else:
            services.record_link(
                actor=actor, batch=batch, lot=lot, expected_revision=2 * i - 2, **EVIDENCE
            )
        services.record_link(
            actor=actor,
            batch=batch,
            shipment=f"SYN-OUT-{i:02}",
            expected_revision=2 * i - 1,
            **EVIDENCE,
        )
    return batch


def _columns(page, name, identifier, *, quality):
    expect(page.locator(".modal-backdrop")).to_have_count(0)
    page.locator(f'[data-vr-columns-for="manufacturing.{name}"]').press("Enter")
    dialog = page.get_by_role("dialog", name="Columns")
    locked = dialog.get_by_role("checkbox", name=identifier, exact=True)
    expect(locked).to_be_checked()
    expect(locked).to_be_disabled()
    actions = dialog.get_by_role("checkbox", name="Actions")
    if quality:
        expect(actions).to_be_checked()
        expect(actions).to_be_disabled()
    else:
        expect(actions).to_have_count(0)
    return dialog


@pytest.mark.django_db(transaction=True)
def test_saved_batch_columns_and_paging_follow_each_table(live_server, django_user_model):
    people = staff(django_user_model)
    actor = people["quality"]
    batch = _batch(people)
    detail = live_server.url + reverse("manufacturing:detail", args=[batch.pk])
    errors = []
    with browser_page() as page:
        page.on("pageerror", lambda error: errors.append(str(error)))
        login(page, live_server, actor, PASSWORD)
        page.goto(detail)
        dialog = _columns(page, "materials", "Material lot", quality=True)
        dialog.get_by_role("checkbox", name="QC status").uncheck()
        dialog.get_by_role("button", name="Done").click()
        dialog = _columns(page, "shipments", "Shipment", quality=True)
        dialog.get_by_role("button", name="Move Recorded up").click()
        dialog.get_by_role("button", name="Done").click()
        page.get_by_role("navigation", name="Material lots pages").get_by_role(
            "link", name="Next page"
        ).click()
        expect(page.get_by_role("link", name="SYN-IN-26", exact=True)).to_be_visible()
        expect(page.get_by_role("link", name="SYN-OUT-01", exact=True)).to_be_visible()
        page.get_by_role("navigation", name="Shipments pages").get_by_role(
            "link", name="Next page"
        ).click()
        for label in ("SYN-IN-26", "SYN-OUT-26"):
            expect(page.get_by_role("link", name=label, exact=True)).to_be_visible()
        expect(
            page.get_by_role("link", name="Withdraw link for Shipment SYN-OUT-26")
        ).to_be_visible()

    # A new session restores both layouts. Previously saved actions must disappear.
    actor.groups.set(people["auditor"].groups.all())
    with browser_page() as page:
        page.on("pageerror", lambda error: errors.append(str(error)))
        login(page, live_server, actor, PASSWORD)
        page.goto(detail)
        dialog = _columns(page, "materials", "Material lot", quality=False)
        expect(dialog.get_by_role("checkbox", name="QC status")).not_to_be_checked()
        dialog.get_by_role("button", name="Done").click()
        dialog = _columns(page, "shipments", "Shipment", quality=False)
        expect(dialog.locator("li label")).to_have_text(["Shipment", "Recorded", "Source document"])
        dialog.get_by_role("button", name="Done").click()
        expect(page.get_by_role("columnheader", name="QC status")).to_have_count(0)
        expect(page.get_by_role("columnheader", name="Actions")).to_have_count(0)
        expect(page.get_by_role("link", name="Withdraw link")).to_have_count(0)
        expect(page.get_by_role("link", name="Correct reference")).to_have_count(0)
    assert not errors


@pytest.mark.django_db(transaction=True)
def test_columns_accept_done_as_soon_as_the_dialog_appears(live_server, django_user_model):
    people = staff(django_user_model)
    lot = receive(people, approved_rules(people), on_site_receipt())
    batch = services.record_batch(actor=people["quality"], lot=lot, **SOURCE, **EVIDENCE)

    with browser_page() as page:
        login(page, live_server, people["auditor"], PASSWORD)
        page.goto(live_server.url + reverse("manufacturing:detail", args=[batch.pk]))
        opener = page.locator('[data-vr-columns-for="manufacturing.materials"]')
        opener.press("Enter")
        dialog = page.get_by_role("dialog", name="Columns")
        done = dialog.get_by_role("button", name="Done", exact=True)
        expect(done).to_be_visible()
        # Deliver the first click without waiting for the opening animation to settle.
        done.dispatch_event("click")
        expect(dialog).to_be_hidden()
        expect(page.locator(".modal-backdrop")).to_have_count(0)
        expect(opener).to_be_focused()
