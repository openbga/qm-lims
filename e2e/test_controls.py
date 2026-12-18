"""Shared form controls in Chromium: no browser-default UI, by mouse and keyboard, inside a modal
dialog, after an HTMX swap, under the site's real Content-Security-Policy (static/js/controls.js,
templates/django/forms/widgets/, core/lookups.py, core/preferences.py)."""

import re
from datetime import timedelta
from decimal import Decimal

import pytest
from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from helpers import (
    assert_conditional_required,
    browser_page,
    expect_form,
    field,
    no_violations,
    pick,
    sign_in,
    wait_for_enhanced,
    watch,
)
from playwright.sync_api import expect

from core.models import UserPreference
from quality.models import Lot
from quality.services import current_receipt
from tests.test_lot_receipt import PASSWORD, approved_rules, staff, synthetic_supplier

pytestmark = pytest.mark.django_db(transaction=True)

# A modal <dialog> holding an HTMX target, built with DOM methods.
MODAL = """url => {
  const dialog = document.createElement('dialog');
  dialog.id = 'e2e-dialog';
  const target = document.createElement('div');
  target.id = 'e2e-target';
  dialog.append(target);
  document.body.append(dialog);
  dialog.showModal();
  return htmx.ajax('GET', url, {target: '#e2e-target', select: '#main form'});
}"""


def native_controls(page):
    """Native pickers the browser would draw: none may be visible."""
    return page.evaluate(
        """() => [...document.querySelectorAll(
            'select, input[type=date], input[type=datetime-local], input[type=number]')]
          .filter(el => el.offsetParent !== null && !el.closest('.ts-wrapper')
            && !el.classList.contains('ts-hidden-accessible'))
          .map(el => el.name || el.id)"""
    )


def labelled(scope, name):
    return scope.get_by_label(re.compile(rf"^{re.escape(name)}\s*\*?$")).first


def test_parameter_required_marker_follows_sampling_basis(live_server, django_user_model):
    staff(django_user_model)
    errors = []
    with browser_page() as page:
        watch(page, errors)
        sign_in(page, live_server.url, "quality", PASSWORD)
        page.goto(live_server.url + reverse("sampling:plan_new"))
        assert_conditional_required(page, "Parameter", "id_parameter", True)
        for basis, required in (
            ("sqrt_plus_one", False),
            ("percent", True),
            ("all", False),
            ("fixed", True),
        ):
            pick(field(page, "Basis"), basis)
            assert_conditional_required(page, "Parameter", "id_parameter", required)
        no_violations(page, errors)


def test_receipt_required_markers_follow_their_choices(live_server, django_user_model):
    staff(django_user_model)
    errors = []
    with browser_page(viewport={"width": 390, "height": 844}) as page:
        watch(page, errors)
        sign_in(page, live_server.url, "analyst", PASSWORD)
        page.goto(live_server.url + reverse("quality:lot_list"))
        page.locator(".vr-page-actions").get_by_role("link", name="New material lot").click()
        expect_form(page, reverse("quality:lot_new"))
        dialog = page.locator("#vr-form-dialog.show")
        assert_conditional_required(dialog, "Supplier", "id_supplier", False)
        pick(field(dialog, "Source"), "supplier")
        assert_conditional_required(dialog, "Supplier", "id_supplier", True)
        pick(field(dialog, "Source"), "on_site")
        assert_conditional_required(dialog, "Supplier", "id_supplier", False)
        pick(field(dialog, "Examination on receipt"), "discrepancy")
        assert_conditional_required(dialog, "Examination notes", "id_condition_notes", True)
        pick(field(dialog, "Examination on receipt"), "acceptable")
        assert_conditional_required(dialog, "Examination notes", "id_condition_notes", False)
        no_violations(page, errors)


def test_receipt_form_by_mouse_and_keyboard(live_server, django_user_model):
    people = staff(django_user_model)
    approved_rules(people)
    synthetic_supplier(people)
    errors = []
    yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
    with browser_page() as page:
        watch(page, errors)
        sign_in(page, live_server.url, "analyst", PASSWORD)
        response = page.goto(live_server.url + reverse("quality:lot_new"))
        policy = response.headers["content-security-policy"]
        assert "script-src 'self'" in policy and "style-src 'self'" in policy
        assert "unsafe-inline" not in policy
        wait_for_enhanced(field(page, "Rule set"))
        assert native_controls(page) == []

        field(page, "Lot number").fill("SYN-CTL-001")
        field(page, "Material").fill("Synthetic powder")
        pick(field(page, "Rule set"), label="synthetic v1")

        # Keyboard on a short list: Space opens it, Escape closes it, typing jumps to an option.
        source = field(page, "Source")
        wait_for_enhanced(source)
        source.focus()
        page.keyboard.press(" ")
        menu = page.locator(".ts-dropdown:visible")
        expect(menu).to_be_visible()
        page.keyboard.press("Escape")
        expect(menu).to_have_count(0)
        source.focus()
        page.keyboard.type("Rec")
        expect(source).to_contain_text("Received from a supplier")

        # Remote select: options come from the permission-scoped lookup as the user types.
        supplier = field(page, "Supplier")
        native = wait_for_enhanced(supplier)
        assert native.locator("option").count() == 1  # only the empty choice is in the page
        with page.expect_response(lambda r: "/lookups/suppliers/" in r.url) as answer:
            supplier.click()
        assert answer.value.status == 200
        page.keyboard.press("Escape")
        expect(page.locator(".ts-dropdown:visible")).to_have_count(0)
        # Keyboard: Enter opens a remote list too; Escape before its page arrives keeps it shut.
        native.evaluate("select => select.tomselect.focus_node.focus()")
        page.keyboard.press("Enter")
        page.keyboard.press("Escape")
        page.wait_for_timeout(600)  # longer than the lookup takes on the live server
        expect(page.locator(".ts-dropdown:visible")).to_have_count(0)
        expect_form(page, reverse("quality:lot_new"))  # Escape closed the list, not the form
        page.keyboard.press("S")  # typing opens the list and starts the search
        expect(page.locator(".ts-dropdown:visible input.dropdown-input")).to_have_value("S")
        page.locator(".ts-dropdown:visible input.dropdown-input").fill("Ingredients")
        page.locator(".ts-dropdown:visible").get_by_role(
            "option", name="sup-syn-001 · Synthetic Ingredients Supply"
        ).click()
        expect(supplier).to_contain_text("sup-syn-001")
        expect(native).to_have_value(re.compile(r"^\d+$"))

        # Date: typed entry, a format error beside the field, the calendar's shortcut, Escape.
        received = field(page, "Date received")
        hidden = wait_for_enhanced(received)
        received.fill("2026/3/4")
        received.press("Tab")
        expect(received).to_have_value("2026-03-04")
        expect(hidden).to_have_value("2026-03-04")
        received.fill("not a date")
        received.press("Tab")
        expect(page.locator(".vr-date-error")).to_contain_text("Enter a date as YYYY-MM-DD.")
        received.fill("")
        received.press("Alt+ArrowDown")
        calendar = page.locator(".vr-datepicker:not([hidden])")
        expect(calendar).to_be_visible()
        first_day = calendar.locator("[data-vc-week-day]").first
        expect(first_day).to_have_text(re.compile(r"^S"))  # weeks start on Sunday
        calendar.get_by_role("button", name="Yesterday", exact=True).click()
        expect(calendar).to_have_count(0)
        expect(hidden).to_have_value(yesterday)
        received.press("Alt+ArrowDown")
        expect(calendar).to_be_visible()
        expect(calendar.locator("[data-vc-date-btn]").first).to_be_visible()
        expect(
            calendar.locator(f'[data-vc-date="{yesterday}"][data-vc-date-selected]')
        ).to_have_count(1)
        page.keyboard.press("Escape")
        expect(calendar).to_have_count(0)
        expect(received).to_be_focused()

        # Decimal: text without a spinner; the exact typed string reaches the server.
        quantity = field(page, "Quantity received")
        assert quantity.get_attribute("type") == "text"
        quantity.fill("125.5000")
        pick(field(page, "Quantity unit"), label="kg")
        field(page, "Number of containers").fill("5")
        field(page, "Supplier lot number").fill("SUP-SYN-7")
        field(page, "Delivery or batch document").fill("DN-SYN-0042")
        field(page, "Containers").fill("25 kg fibre drums")
        pick(field(page, "Examination on receipt"), index=1)
        field(page, "Reason").fill("Synthetic delivery received")
        page.get_by_role("button", name="Receive lot", exact=True).click()
        expect(page.locator(".vr-page-title")).to_have_text("SYN-CTL-001")
        no_violations(page, errors)

    receipt = current_receipt(Lot.objects.get(number="SYN-CTL-001"))
    assert receipt.quantity == Decimal("125.5000")
    assert receipt.received_on.isoformat() == yesterday
    assert receipt.supplier.code == "sup-syn-001"


def test_controls_inside_a_modal_dialog_after_an_htmx_swap(live_server, django_user_model):
    people = staff(django_user_model)
    approved_rules(people)
    errors = []
    today = timezone.localdate().isoformat()
    with browser_page() as page:
        watch(page, errors)
        sign_in(page, live_server.url, "analyst", PASSWORD)
        page.goto(live_server.url + reverse("quality:lot_list"))  # a page without the form

        # The receipt form, swapped in by HTMX inside a modal dialog: controls initialise on
        # htmx:load, their menus float above the dialog, and Escape closes the menu or the
        # calendar without closing the dialog.
        page.evaluate(MODAL, reverse("quality:lot_new"))
        dialog = page.locator("#e2e-dialog")
        rules = labelled(dialog, "Rule set")
        wait_for_enhanced(rules)
        assert dialog.locator("select.tomselected").count() >= 4
        rules.click()
        menu = dialog.locator(".ts-dropdown:visible")
        expect(menu).to_be_visible()
        menu.get_by_role("option", name="synthetic v1").click()  # pointer works over the dialog
        expect(rules).to_contain_text("synthetic v1")
        rules.focus()
        page.keyboard.press(" ")
        expect(menu).to_be_visible()
        page.keyboard.press("Escape")
        expect(menu).to_have_count(0)
        expect(dialog).to_have_attribute("open", "")

        received = labelled(dialog, "Date received")
        hidden = wait_for_enhanced(received)
        received.press("Alt+ArrowDown")
        calendar = dialog.locator(".vr-datepicker:not([hidden])")
        expect(calendar).to_be_visible()
        box = calendar.bounding_box()
        assert box and box["height"] > 100  # not clipped by the dialog
        calendar.get_by_role("button", name="Today", exact=True).click()
        expect(hidden).to_have_value(today)
        received.press("Alt+ArrowDown")
        expect(calendar).to_be_visible()
        expect(calendar.locator("[data-vc-date-btn]").first).to_be_visible()
        expect(calendar.locator(f'[data-vc-date="{today}"][data-vc-date-selected]')).to_have_count(
            1
        )
        page.keyboard.press("Escape")
        expect(calendar).to_have_count(0)
        expect(dialog).to_have_attribute("open", "")
        page.keyboard.press("Escape")  # with nothing open, Escape is the dialog's again
        expect(dialog).not_to_have_attribute("open", "")
        no_violations(page, errors)


def test_datetime_picker_reopen_requires_day_and_keeps_arrows(live_server, django_user_model):
    staff(django_user_model)
    errors = []
    today = timezone.localdate()
    chosen_day = today.replace(day=15).isoformat()
    next_year = today.year + 1
    target_day = f"{next_year}-11-15"
    with browser_page() as page:
        watch(page, errors)
        sign_in(page, live_server.url, "quality", PASSWORD)

        # Issue #75: opening a date-time field's picker a second time shows the full calendar
        # with the current date selected.
        page.goto(live_server.url + reverse("catalog:specification_new"))
        effective_from = field(page, f"Effective from ({settings.TIME_ZONE})")
        hidden_from = wait_for_enhanced(effective_from)
        from_toggle = effective_from.locator("xpath=..").locator(".vr-date-icon")
        from_toggle.click()
        calendar = page.locator(".vr-datepicker:not([hidden])")
        expect(calendar).to_be_visible()
        calendar.locator(f'[data-vc-date="{chosen_day}"] [data-vc-date-btn]').click()
        calendar.locator(".vr-time").fill("08:30")
        calendar.get_by_role("button", name="Done", exact=True).click()
        expect(calendar).to_have_count(0)
        expect(effective_from).to_have_value(f"{chosen_day} 08:30")
        expect(hidden_from).to_have_value(f"{chosen_day}T08:30")

        from_toggle.click()
        expect(calendar).to_be_visible()
        expect(calendar.locator("[data-vc-date-btn]").first).to_be_visible()
        expect(
            calendar.locator(f'[data-vc-date="{chosen_day}"][data-vc-date-selected]')
        ).to_have_count(1)
        expect(calendar.locator(".vr-time")).to_have_value("08:30")
        page.keyboard.press("Escape")
        expect(calendar).to_have_count(0)

        # Issue #77: changing year or month keeps arrow chevrons; Done or Enter without a day
        # keeps the popover open with the typed time and announces a message.
        page.goto(live_server.url + reverse("catalog:method_new"))
        effective_until = field(page, f"Effective until ({settings.TIME_ZONE})")
        hidden_until = wait_for_enhanced(effective_until)
        until_toggle = effective_until.locator("xpath=..").locator(".vr-date-icon")
        until_toggle.click()
        calendar = page.locator(".vr-datepicker:not([hidden])")
        expect(calendar).to_be_visible()
        expect(calendar.locator("[data-vc-arrow]")).to_have_count(2)
        expect(calendar.locator("[data-vc-arrow] .vr-icon")).to_have_count(2)

        calendar.locator('[data-vc="year"]').click()
        expect(calendar.locator("[data-vc-arrow] .vr-icon")).to_have_count(2)
        calendar.locator(f'[data-vc-years-year="{next_year}"]').click()
        expect(calendar.locator("[data-vc-arrow]")).to_have_count(2)
        expect(calendar.locator("[data-vc-arrow] .vr-icon")).to_have_count(2)

        calendar.locator('[data-vc="month"]').click()
        calendar.locator('[data-vc-months-month="10"]').click()
        expect(calendar.locator("[data-vc-arrow]")).to_have_count(2)
        expect(calendar.locator("[data-vc-arrow] .vr-icon")).to_have_count(2)

        time_box = calendar.locator(".vr-time")
        time_box.fill("0000")
        calendar.get_by_role("button", name="Done", exact=True).click()
        expect(calendar).to_be_visible()
        expect(time_box).to_have_value("0000")
        expect(calendar.get_by_role("alert")).to_contain_text("Pick a day in the calendar")
        expect(effective_until).to_have_value("")
        expect(hidden_until).to_have_value("")

        time_box.focus()
        page.keyboard.press("Enter")
        expect(calendar).to_be_visible()
        expect(time_box).to_have_value("0000")
        expect(calendar.get_by_role("alert")).to_contain_text("Pick a day in the calendar")
        expect(effective_until).to_have_value("")

        calendar.locator(f'[data-vc-date="{target_day}"] [data-vc-date-btn]').click()
        expect(calendar.get_by_role("alert")).to_have_text("")
        calendar.get_by_role("button", name="Done", exact=True).click()
        expect(calendar).to_have_count(0)
        expect(effective_until).to_have_value(f"{target_day} 00:00")
        expect(hidden_until).to_have_value(f"{target_day}T00:00")
        no_violations(page, errors)


def test_datetime_picker_done_after_time_edit_above_field(live_server, django_user_model):
    staff(django_user_model)
    errors = []
    with browser_page(viewport={"width": 1280, "height": 850}) as page:
        watch(page, errors)
        sign_in(page, live_server.url, "quality", PASSWORD)
        page.goto(live_server.url + reverse("catalog:specification_new"))
        effective_from = field(page, f"Effective from ({settings.TIME_ZONE})")
        hidden = wait_for_enhanced(effective_from)
        effective_from.fill("2026-03-04 10:15")
        effective_from.locator("xpath=..").locator(".vr-date-icon").click()
        calendar = page.locator(".vr-datepicker:not([hidden])")
        expect(calendar).to_be_visible()
        field_box = effective_from.bounding_box()
        original_box = calendar.bounding_box()
        assert field_box and original_box
        assert original_box["y"] + original_box["height"] < field_box["y"]

        # March 2030 has one more week row than March 2026, so placing the picker again
        # on blur would move Done out from under the pointer before mouseup.
        calendar.locator('[data-vc="year"]').click()
        calendar.locator('[data-vc-years-year="2030"]').click()
        taller_box = calendar.bounding_box()
        assert taller_box and taller_box["height"] > original_box["height"]
        time_box = calendar.get_by_role("textbox", name="Time", exact=True)
        expect(time_box).to_have_value("10:15")
        time_box.fill("11:45")
        calendar.get_by_role("button", name="Done", exact=True).click()

        expect(calendar).to_have_count(0)
        expect(effective_from).to_have_value("2026-03-04 11:45")
        expect(hidden).to_have_value("2026-03-04T11:45")
        no_violations(page, errors)


def test_sidebar_collapse_follows_the_person(live_server, django_user_model):
    people = staff(django_user_model)
    errors = []
    with browser_page() as page:
        watch(page, errors)
        sign_in(page, live_server.url, "analyst", PASSWORD)
        page.wait_for_load_state("domcontentloaded")  # deferred scripts have run
        toggle = page.locator("[data-vr-nav-toggle]")
        expect(toggle).to_have_attribute("aria-expanded", "true")
        with page.expect_response(lambda r: r.url.endswith("/preferences/")) as saved:
            toggle.click()
        assert saved.value.status == 204
        expect(page.locator(".vr-shell.vr-nav-collapsed")).to_have_count(1)
        expect(toggle).to_have_attribute("aria-label", "Expand menu")
        page.locator("#vr-nav .vr-navlink").first.focus()
        expect(page.locator(".tooltip.vr-nav-tooltip")).to_be_visible()  # the label, on focus
        page.reload()  # the server renders the saved state
        expect(page.locator(".vr-shell.vr-nav-collapsed")).to_have_count(1)
        no_violations(page, errors)
    assert UserPreference.objects.get(user=people["analyst"], key="nav.collapsed").value is True
    with browser_page() as page:  # another person on the same workstation
        sign_in(page, live_server.url, "analyst2", PASSWORD)
        page.wait_for_function("window.vrPreferences")  # deferred preferences.js has run
        expect(page.locator(".vr-shell.vr-nav-collapsed")).to_have_count(0)
        # Rapid changes of one setting: requests can arrive in any order, the last one wins.
        posts = []
        page.on("request", lambda r: posts.append(r) if r.url.endswith("/preferences/") else None)
        page.evaluate(
            """async () => {
              const prefs = window.vrPreferences;
              prefs.set("pagedocs.open", true);
              prefs.set("pagedocs.open", false);
              prefs.set("pagedocs.open", true);
              await prefs.set("pagedocs.open", false);
            }"""
        )
        assert len(posts) == 2  # the first value, then only the latest of those that waited
    last = UserPreference.objects.get(user=people["analyst2"], key="pagedocs.open")
    assert last.value is False


def test_expanding_the_menu_clears_a_focused_rail_label(live_server, django_user_model):
    staff(django_user_model)
    errors = []
    with browser_page() as page:
        watch(page, errors)
        sign_in(page, live_server.url, "analyst", PASSWORD)
        toggle = page.locator("[data-vr-nav-toggle]")
        link = page.locator("#vr-nav .vr-navlink").first
        tooltip = page.locator(".tooltip.vr-nav-tooltip")
        for _ in range(2):
            toggle.click()
            expect(toggle).to_have_attribute("aria-label", "Expand menu")
            link.focus()
            expect(tooltip).to_have_text("Dashboard")
            expect(link).to_have_attribute("aria-describedby", tooltip.get_attribute("id"))
            toggle.click()
            expect(toggle).to_have_attribute("aria-label", "Collapse menu")
            expect(tooltip).to_have_count(0)
            expect(link).not_to_have_attribute("aria-describedby", re.compile(".+"))
            no_violations(page, errors)


def test_an_open_tooltip_never_widens_the_page(live_server, django_user_model):
    staff(django_user_model)
    with browser_page({"width": 1440, "height": 900}) as page:
        sign_in(page, live_server.url, "analyst", PASSWORD)
        page.locator("[data-pagedocs-toggle]:visible").focus()  # far right of the top bar
        tooltip = page.locator(".tooltip.show")
        expect(tooltip).to_be_visible()
        assert tooltip.evaluate("tip => getComputedStyle(tip).position") == "fixed"
        page.set_viewport_size({"width": 390, "height": 844})
        expect(tooltip).to_have_count(0)  # a resize hides it
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
