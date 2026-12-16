"""Exercise the staff shell in an RTL language, with synthetic labels and English page content."""

import pytest
from django.contrib.auth.models import Group
from django.core.handlers.wsgi import WSGIHandler
from django.urls import reverse
from django.utils import translation
from helpers import PASSWORD, browser_page, expect_form, no_violations, sign_in, watch
from playwright.sync_api import expect

from tests.test_shell_messages import synthetic_catalog as synthetic_catalog  # noqa: F401
from whatsnew import catalogue

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def english_page(live_server, django_user_model):
    user = django_user_model.objects.create_user(
        "shell_viewer", password=PASSWORD, first_name="Example", last_name="123"
    )
    user.groups.add(Group.objects.get_or_create(name="analyst")[0])
    with browser_page({"width": 1440, "height": 900}) as page:
        errors = []
        watch(page, errors)
        sign_in(page, live_server.url, user.username)
        page.goto(live_server.url + reverse("quality:lot_list"))
        yield page
        no_violations(page, errors)


@pytest.fixture
def rtl_page(english_page, monkeypatch, synthetic_catalog):
    """Activate the synthetic language on the live server's request thread only."""
    original = WSGIHandler.__call__

    def render_preview(handler, environ, start_response):
        with translation.override("ar"):
            return original(handler, environ, start_response)

    page = english_page
    with monkeypatch.context() as preview:
        preview.setattr(WSGIHandler, "__call__", render_preview)
        page.reload()
        expect(page.locator(".vr-topbar")).to_have_attribute("lang", "ar")
        expect(page.locator(".vr-topbar")).to_have_css("direction", "rtl")
        expect(page.get_by_role("main")).to_have_css("direction", "ltr")
        expect(page.get_by_role("main")).to_have_attribute("lang", "en")
        yield page
        assert page.evaluate("window.vrViolations") == []
    page.reload()
    expect(page.locator(".vr-topbar")).to_have_css("direction", "ltr")
    expect(page.get_by_role("button", name="Sign out", exact=True)).to_be_visible()


def right(bounds):
    return bounds["x"] + bounds["width"]


def check_help_labels(panel):
    """The English article is readable even at the narrowest supported width."""
    expect(panel).to_have_css("width", "280px")
    expect(panel.get_by_role("heading", name="Material lots", exact=True)).to_be_visible()
    expect(panel.locator(".pagedocs-steps .pagedocs-label").first).to_be_visible()
    assert panel.locator(".pagedocs-body").evaluate("body => body.scrollWidth <= body.clientWidth")
    assert panel.locator(".pagedocs-body").evaluate(
        """body => {
            const {left, right} = body.getBoundingClientRect();
            return [...body.querySelectorAll(".pagedocs-label")].every(label =>
                [...label.getClientRects()].every(rect =>
                    rect.left >= left && rect.right <= right));
        }"""
    )


def test_english_help_labels_fit_the_narrowest_panel(english_page):
    page = english_page
    page.get_by_role("button", name="Page documentation", exact=True).click()
    panel = page.get_by_role("complementary", name="Page documentation", exact=True)
    expect(panel.get_by_role("heading", name="Material lots", exact=True)).to_be_focused()
    splitter = panel.get_by_role("separator", name="Resize page documentation", exact=True)
    splitter.press("Home")
    expect(splitter).to_have_attribute("aria-valuenow", "280")
    check_help_labels(panel)


def test_loading_help_keeps_focus_on_the_resize_control(english_page):
    page = english_page
    pending = []
    fragment = f"**{reverse('pagedocs:doc')}**"
    page.route(fragment, lambda route: pending.append(route), times=1)
    with page.expect_request(fragment):
        page.get_by_role("button", name="Page documentation", exact=True).click()
    panel = page.get_by_role("complementary", name="Page documentation", exact=True)
    splitter = panel.get_by_role("separator", name="Resize page documentation", exact=True)
    expect(panel.locator(".pagedocs-body")).to_have_attribute("aria-busy", "true")
    splitter.focus()
    expect(splitter).to_be_focused()

    # Let the real article arrive between focus and the keystroke, without refocusing.
    pending.pop().continue_()
    expect(panel.get_by_role("heading", name="Material lots", exact=True)).to_be_visible()
    page.keyboard.press("Home")
    expect(splitter).to_have_attribute("aria-valuenow", "280")
    expect(splitter).to_be_focused()
    check_help_labels(panel)


def test_rtl_toolbar_and_phone_drawer(rtl_page, monkeypatch):
    page = rtl_page
    bar = page.locator(".vr-topbar")
    menu = bar.get_by_role("button", name="TEST MENU", exact=True)
    theme = bar.get_by_role("button", name="TEST THEME", exact=True)
    help_toggle = bar.get_by_role("button", name="TEST HELP", exact=True)
    expect(bar.get_by_role("link", name="OpenBGA QM LIMS", exact=True)).to_be_visible()
    for width in (1440, 992, 768, 576, 390, 320):
        page.set_viewport_size({"width": width, "height": 844})
        controls = [
            bar.get_by_role("link", name="TEST CHANGES", exact=True),
            theme,
            bar.get_by_role("button", name="TEST EXIT", exact=True),
            help_toggle,
        ]
        controls.insert(0, bar.locator(".vr-brand img"))
        if width < 992:
            controls.insert(0, menu)
        edge = width
        for control in controls:
            expect(control).to_be_visible()
            bounds = control.bounding_box()
            assert 0 <= bounds["x"] < right(bounds) <= edge, (width, control, bounds)
            assert bounds["y"] + bounds["height"] <= bar.bounding_box()["height"]
            edge = bounds["x"]
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    with monkeypatch.context() as badge:
        badge.setattr(catalogue, "unread_count", lambda request: 100)
        page.reload()
        changes = bar.get_by_role("link", name="OTHER 100 TEST", exact=True)
        count = changes.locator("[data-whatsnew-unread]")
        expect(count).to_have_text("99+")
        expect(count).to_have_css("direction", "ltr")
        assert right(theme.bounding_box()) <= count.bounding_box()["x"]
        assert right(count.bounding_box()) <= bar.locator(".vr-brand img").bounding_box()["x"]
    theme.click()
    dark = page.get_by_role("button", name="TEST DARK", exact=True)
    expect(dark).to_be_in_viewport(ratio=1)
    dark.click()
    expect(theme).to_have_attribute("title", "TEST DARK THEME")
    expect(page.locator("html")).to_have_attribute("data-bs-theme", "dark")
    menu.click()
    drawer = page.get_by_role("dialog", name="TEST NAV", exact=True)
    expect(drawer).to_be_focused()
    assert right(drawer.bounding_box()) == pytest.approx(320, abs=1)
    close = drawer.get_by_role("button", name="TEST CLOSE NAV", exact=True)
    page.keyboard.press("Tab")
    expect(close).to_be_focused()
    assert right(close.bounding_box()) < drawer.locator(".offcanvas-title").bounding_box()["x"]
    expect(drawer.get_by_role("link", name="TEST LOTS", exact=True)).to_have_attribute(
        "aria-current", "page"
    )
    page.keyboard.press("Escape")
    expect(drawer).not_to_be_visible()
    expect(menu).to_be_focused()
    help_toggle.click()
    panel = page.get_by_role("complementary", name="TEST HELP", exact=True)
    expect(panel.get_by_role("heading", name="Material lots", exact=True)).to_be_focused()
    expect(panel.get_by_role("separator")).not_to_be_visible()
    assert panel.bounding_box()["width"] == 320
    assert page.locator("#main").evaluate("el => el.inert")
    panel.get_by_role("button", name="TEST CLOSE HELP", exact=True).click()
    expect(help_toggle).to_be_focused()
    assert not page.locator("#main").evaluate("el => el.inert")


def test_rtl_focused_rail_and_resizable_help(rtl_page):
    page = rtl_page
    main = page.get_by_role("main")
    skip = page.get_by_role("link", name="TEST SKIP", exact=True)
    skip.focus()
    expect(skip).to_be_in_viewport(ratio=1)
    assert skip.bounding_box()["x"] > page.viewport_size["width"] / 2
    skip.press("Enter")
    expect(main).to_be_focused()
    nav = page.get_by_role("navigation", name="TEST NAV", exact=True)
    expect(nav).to_have_css("direction", "rtl")
    assert right(main.bounding_box()) <= nav.bounding_box()["x"]
    nav.get_by_role("button", name="TEST COLLAPSE", exact=True).click()
    expand = nav.get_by_role("button", name="TEST EXPAND", exact=True)
    expect(expand).to_have_attribute("aria-expanded", "false")
    link = nav.get_by_role("link", name="TEST LOTS", exact=True)
    link.focus()
    tip = page.locator(".vr-nav-tooltip")
    expect(tip).to_have_text("TEST LOTS")
    expect(tip).to_have_attribute("lang", "ar")
    expect(tip).to_have_css("direction", "rtl")
    expect(tip).to_have_attribute("data-popper-placement", "left")
    expect(link).to_have_attribute("aria-describedby", tip.get_attribute("id"))
    expand.click()
    expect(tip).to_have_count(0)
    toggle = page.get_by_role("button", name="TEST HELP", exact=True)
    toggle.hover()
    expect(page.get_by_role("tooltip", name="TEST HELP", exact=True)).to_have_attribute(
        "lang", "ar"
    )
    toggle.click()
    panel = page.get_by_role("complementary", name="TEST HELP", exact=True)
    expect(panel).to_have_css("direction", "rtl")
    expect(panel.get_by_role("heading", name="Material lots", exact=True)).to_be_focused()
    expect(panel.get_by_role("article")).to_have_css("direction", "ltr")
    assert panel.bounding_box()["x"] == 0
    assert right(panel.bounding_box()) <= main.bounding_box()["x"]
    panel.get_by_role("button", name="TEST CLOSE HELP", exact=True).hover()
    expect(page.get_by_role("tooltip", name="TEST CLOSE", exact=True)).to_have_css(
        "direction", "rtl"
    )
    splitter = panel.get_by_role("separator", name="TEST RESIZE", exact=True)
    splitter.press("Home")
    expect(splitter).to_have_attribute("aria-valuetext", "TEST WIDTH 280")
    check_help_labels(panel)
    splitter.press("Shift+ArrowRight")
    expect(splitter).to_have_attribute("aria-valuetext", "TEST WIDTH 344")
    splitter.press("ArrowLeft")
    expect(splitter).to_have_attribute("aria-valuetext", "TEST WIDTH 328")
    assert right(splitter.bounding_box()) == right(panel.bounding_box()) == 328
    splitter.hover()
    page.mouse.down()
    page.mouse.move(460, 300)
    page.mouse.up()
    expect(splitter).to_have_attribute("aria-valuetext", "TEST WIDTH 460")
    assert main.bounding_box()["x"] == 460
    splitter.press("Escape")
    expect(panel).not_to_be_visible()
    expect(toggle).to_be_focused()


def test_rtl_help_reserves_space_beside_the_english_dialog(rtl_page):
    page = rtl_page
    page.locator(".vr-page-actions").get_by_role("link", name="New material lot").click()
    expect_form(page, reverse("quality:lot_new"))
    dialog = page.locator("#vr-form-dialog.show")
    toggle = dialog.get_by_role("button", name="TEST HELP", exact=True)
    expect(toggle).to_have_attribute("lang", "ar")
    toggle.hover()
    expect(page.get_by_role("tooltip", name="TEST HELP", exact=True)).to_have_attribute(
        "lang", "ar"
    )
    toggle.click()
    panel = dialog.get_by_role("complementary", name="TEST HELP", exact=True)
    expect(panel.locator("[data-pagedocs-for]")).to_have_attribute(
        "data-pagedocs-for", "quality:lot_new"
    )
    expect(panel).to_have_css("direction", "rtl")
    form = dialog.locator(".modal-content")
    expect(form).to_have_css("direction", "ltr")
    assert right(panel.bounding_box()) <= form.bounding_box()["x"]
    panel.get_by_role("button", name="TEST CLOSE HELP", exact=True).click()
    expect(toggle).to_be_focused()
    dialog.get_by_role("button", name="Close form", exact=True).click()
    expect(dialog).not_to_be_visible()
