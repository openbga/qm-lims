"""A reference standard requalified, in Chromium: the lot passed its expiry date, an analyst
records the evidence that it is still fit for use with a later last day of use, the analyst
cannot approve it, and a quality person approves it with a signature; the lot is then used until
the new day and keeps its own dates (synthetic data only)."""

import re
from datetime import datetime, time, timedelta

import pytest
from django.contrib.auth.models import Group
from django.utils import timezone
from helpers import ACTION_TIMEOUT_MS, home_url
from helpers import field as labelled
from playwright.sync_api import expect, sync_playwright

from core.models import AuditEvent
from core.services import set_pin
from laboratory import services
from laboratory.models import ReagentLot, Requalification
from laboratory.tests.helpers import PASSWORD, PIN
from suppliers.models import Supplier

ROLES = {"analyst": ["analyst"], "reviewer": ["reviewer"], "quality": ["quality"]}


def expired_standard(people, monkeypatch):
    """A secondary reference standard released ten days ago whose expiry date was yesterday."""
    today = timezone.localdate()
    supplier = Supplier.objects.create(
        code="syn-std",
        name="Synthetic Standards",
        location="Synthetic Town, Nowhere",
        created_by=people["quality"],
    )
    lot = services.receive_reagent(
        actor=people["analyst"],
        reason="Synthetic receipt",
        identifier="SYN-STD-12",
        kind="reference_standard",
        name="Synthetic secondary standard",
        registered_supplier=supplier,
        lot_number="SYN-STD-LOT-12",
        received_on=today - timedelta(days=60),
        expiry_date=today - timedelta(days=1),
        storage_condition="2–8 °C, desiccated",
        assigned_purity=None,
        purity_unit="",
        certificate_ref="COA-SYN-12",
        certificate_url="",
    )
    moment = timezone.make_aware(datetime.combine(today - timedelta(days=10), time(9, 0)))
    with monkeypatch.context() as patch:
        patch.setattr(timezone, "now", lambda: moment)
        patch.setattr(timezone, "localdate", lambda *args, **kwargs: moment.date())
        return services.release_reagent(
            actor=people["reviewer"],
            pin=PIN,
            reagent=lot,
            expected_revision=lot.revision,
            reason="Certificate and dates checked",
        )


@pytest.mark.django_db(transaction=True)
def test_an_expired_standard_is_requalified_with_a_signature(
    live_server, django_user_model, artifacts, monkeypatch
):
    people = {}
    for name, roles in ROLES.items():
        user = django_user_model.objects.create_user(
            f"rqj_{name}", password=PASSWORD, first_name="Synthetic", last_name=name.title()
        )
        user.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        set_pin(actor=user, pin=PIN, password=PASSWORD)
        people[name] = user
    lot = expired_standard(people, monkeypatch)
    today = timezone.localdate()
    old_day = lot.last_use_on
    new_day = today + timedelta(days=365)
    errors = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(ACTION_TIMEOUT_MS)
        page.on("pageerror", lambda error: errors.append(str(error)))
        lot_url = f"{live_server.url}/laboratory/reagents/{lot.pk}/"

        def login(person):
            page.goto(f"{live_server.url}/accounts/login/")
            page.get_by_label(re.compile(r"^Username\b")).fill(person.username)
            page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page).to_have_url(home_url(live_server.url))

        def sign_out():
            page.get_by_role("button", name="Sign out", exact=True).click()

        def field(label):
            return labelled(page, label)

        def fact(label):
            name = page.locator("dt", has_text=re.compile(rf"^\s*{re.escape(label)}\s*$"))
            return page.locator("dl.vr-facts > div", has=name)

        def shots(name):
            page.screenshot(path=str(artifacts / f"{name}-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=str(artifacts / f"{name}-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            # The analyst finds the lot expired and records its requalification.
            login(people["analyst"])
            page.goto(lot_url)
            expect(page.get_by_text("Expired").first).to_be_visible()
            page.get_by_role("link", name="Record requalification", exact=True).click()
            expect(field("Tested on")).to_have_value(today.isoformat())
            field("Procedure").fill("SOP-RS-012 v3, requalification of secondary standards")
            field("Evidence").fill(
                "Assay 99.6 % against primary standard PRS-7 (limit 98.0–102.0 %); identity by "
                "IR conforms; worksheet WS-2026-118."
            )
            # A day not later than the last day of use in force is refused, entries kept.
            field("New last day of use").fill(old_day.isoformat())
            page.get_by_role("button", name="Record requalification", exact=True).click()
            expect(page.get_by_text("a requalification sets a later day")).to_be_visible()
            expect(field("Procedure")).to_have_value(re.compile("SOP-RS-012"))
            field("New last day of use").fill(new_day.isoformat())
            page.get_by_role("button", name="Record requalification", exact=True).click()
            expect(
                page.get_by_text(f"Requalification to {new_day.isoformat()} recorded")
            ).to_be_visible()
            expect(page.get_by_text("awaits approval by a quality person")).to_be_visible()
            expect(page.get_by_text("Awaiting approval", exact=True).first).to_be_visible()
            expect(page.get_by_role("link", name="Approve requalification")).to_have_count(0)
            shots("requalification-awaiting")
            sign_out()

            # A quality person reviews the evidence and approves it with a signature.
            login(people["quality"])
            page.goto(lot_url)
            page.get_by_role("link", name="Approve requalification", exact=True).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            dialog = page.get_by_role("dialog")
            expect(dialog.get_by_text("worksheet WS-2026-118")).to_be_visible()
            field("Signing username").fill(people["quality"].username)
            field("Signature PIN").fill(PIN)
            field("Reason for signing").fill("Evidence meets SOP-RS-012")
            page.get_by_role("button", name="Sign and approve", exact=True).click()
            expect(
                page.get_by_text(f"Requalification approved; last day of use {new_day.isoformat()}")
            ).to_be_visible()
            expect(fact("Last day of use")).to_contain_text(f"requalified on {today.isoformat()}")
            expect(fact("Expiry date")).to_contain_text(lot.expiry_date.isoformat())
            expect(page.get_by_text("Approved", exact=True).first).to_be_visible()
            shots("requalification-approved")
        finally:
            browser.close()

    lot = ReagentLot.objects.get(pk=lot.pk)
    requalification = Requalification.objects.get(lot=lot)
    assert lot.last_use_on == new_day and lot.expiry_date == today - timedelta(days=1)
    assert requalification.state == "approved" and requalification.approved_by == people["quality"]
    assert requalification.recorded_by == people["analyst"]
    assert requalification.previous_last_use_on == old_day
    assert AuditEvent.objects.filter(action="reagent.requalified", object_id=str(lot.pk)).exists()
    assert errors == []
