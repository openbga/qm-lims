"""Extraction and rendering contracts for the English staff shell."""

import ast
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import Group
from django.template.loader import render_to_string
from django.urls import resolve, reverse
from django.utils import translation
from django.utils.translation import templatize, trans_real

from accounts.context_processors import ROLE_LABELS
from accounts.services import ROLES
from core.navigation import SECTIONS, nav_sections
from scripts import shell_messages
from scripts.shell_messages import ROOT, SOURCES


@pytest.fixture
def synthetic_catalog(monkeypatch):
    """Exercise Django's own plural rules without installing a test locale or requiring gettext."""
    catalog = trans_real.DjangoTranslation("ar")
    for context, key, value in [
        ("Sidebar section", "Work", "TEST WORK"),
        ("Sidebar item", "Lots", "TEST LOTS"),
        ("Staff role", "Analyst", "TEST ANALYST"),
        ("Staff navigation", "Primary", "TEST NAV"),
        ("Staff navigation", "Skip to main content", "TEST SKIP"),
        ("Staff navigation", "Menu", "TEST MENU"),
        ("Staff navigation", "Close navigation", "TEST CLOSE NAV"),
        ("Staff navigation", "Expand menu", "TEST EXPAND"),
        ("Staff navigation", "Collapse menu", "TEST COLLAPSE"),
        ("Staff navigation", "Breadcrumb", "TEST BREADCRUMB"),
        ("Staff navigation", "Section navigation", "TEST TABS"),
        ("Staff toolbar", "What's new", "TEST CHANGES"),
        ("Staff toolbar", "Sign out", "TEST EXIT"),
        ("Colour theme", "Dark", "TEST DARK"),
        ("Colour theme", "Theme", "TEST THEME"),
        ("Colour theme", "Theme: Dark", "TEST DARK THEME"),
        ("Page help", "Page documentation", "TEST HELP"),
        ("Page help", "Close", "TEST CLOSE"),
        ("Page help", "Close page documentation", "TEST CLOSE HELP"),
        ("Page help", "Resize page documentation", "TEST RESIZE"),
        ("Page help", "{width} pixels wide", "TEST WIDTH {width}"),
        ("Application footer", "Source code", "TEST SOURCE"),
    ]:
        catalog._catalog[f"{context}\x04{key}"] = value
    singular = "Staff toolbar\x04What's new: %(total)s new change"
    for number, form in [(1, "ONE"), (2, "PAIR"), (100, "OTHER")]:
        catalog._catalog[singular, catalog.plural(number)] = f"{form} %(total)s TEST"
    monkeypatch.setitem(trans_real._translations, "ar", catalog)


def test_extract_only_static_shell_messages():
    """Exercise Django's template preprocessing without requiring GNU gettext in the test suite."""
    sources = {name: (ROOT / name).read_text() for name in SOURCES}
    static = {
        tuple(ast.literal_eval(arg) for arg in node.args)
        for name, text in sources.items()
        if name.endswith(".py")
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "pgettext_lazy"
    }
    assert set(ROLE_LABELS) == ROLES
    assert {("Staff role", role.title()) for role in ROLES} <= static
    for section in SECTIONS:
        assert ("Sidebar section", str(section.label)) in static
        for item in section.items:
            assert ("Sidebar item", str(item.label)) in static
    messages = "\n".join(
        templatize(text) for name, text in sources.items() if name.endswith(".html")
    )
    assert "What's new: %(total)s new change" in messages
    assert "What's new: %(total)s new changes" in messages
    assert "npgettext(" in messages
    for label in (
        "Expand menu",
        "Collapse menu",
        "Page documentation",
        "Theme: Light",
        "Source code",
    ):
        assert label in messages
    assert "data-vr-theme-value" not in messages
    assert "quality:dashboard" not in messages
    assert "%(user)" not in messages


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ([], SOURCES),
        (["--group", "shell"], SOURCES),
        (["--group", "documents"], shell_messages.DOCUMENT_SOURCES),
        (["--group", "notices"], shell_messages.NOTICE_SOURCES),
    ],
)
def test_extractor_stages_only_the_requested_sources(options, expected, monkeypatch, capsys):
    """Check the extraction boundary without requiring GNU gettext to run the test suite."""

    def extract(command, *, cwd, env, **kwargs):
        assert "makemessages" in command
        assert set(env) == {"PATH"}
        copied = {path.relative_to(cwd).as_posix() for path in cwd.rglob("*") if path.is_file()}
        assert copied == set(expected)
        for name in expected:
            assert (cwd / name).read_bytes() == (ROOT / name).read_bytes()
        (cwd / "locale/django.pot").write_bytes(b"Synthetic catalog")

    monkeypatch.setattr(shell_messages.subprocess, "run", extract)
    shell_messages.main(options)
    assert capsys.readouterr().out == "Synthetic catalog"


def test_navigation_landmarks_translate_but_record_names_and_supplied_labels_do_not(
    synthetic_catalog,
):
    with translation.override("ar"):
        crumbs = render_to_string("includes/breadcrumbs.html", {"current": "Lots <synthetic>"})
        tabs = render_to_string("includes/section_tabs.html")
        custom = render_to_string("includes/section_tabs.html", {"label": "Work <synthetic>"})
    assert 'aria-label="TEST BREADCRUMB"' in crumbs
    assert 'aria-current="page">Lots &lt;synthetic&gt;' in crumbs
    assert 'aria-label="TEST TABS"' in tabs
    assert 'aria-label="Work &lt;synthetic&gt;"' in custom


def test_navigation_stays_lazy_and_language_never_selects_a_route(synthetic_catalog):
    request = SimpleNamespace(resolver_match=resolve(reverse("quality:lot_list")))
    flags = {"is_authenticated": True, "can_view_workspace": True}
    links = nav_sections(request, flags)
    current = [item for section in links for item in section["items"] if item["current"]]
    assert [str(item["label"]) for item in current] == ["Lots"]
    with translation.override("ar"):
        assert translation.get_language_bidi()
        assert str(links[0]["label"]) == "TEST WORK"
        assert str(current[0]["label"]) == "TEST LOTS"
        assert current[0]["url"] == reverse("quality:lot_list")
        labels = {str(item["label"]) for section in links for item in section["items"]}
        assert "Testing" in labels  # An untranslated label falls back to the English source.
        assert not labels.intersection({"Audit trail", "Users and roles"})
    assert str(current[0]["label"]) == "Lots"


@pytest.mark.parametrize(
    "unread, expected",
    [(0, "TEST CHANGES"), (1, "ONE 1 TEST"), (2, "PAIR 2 TEST"), (100, "OTHER 100 TEST")],
)
def test_unread_label_and_tooltip_use_full_count_and_catalog_plural_rules(
    synthetic_catalog, unread, expected
):
    with translation.override("ar"):
        body = render_to_string(
            "whatsnew/button.html", {"unread": unread, "badge": "99+" if unread > 99 else unread}
        )
    assert f'aria-label="{expected}"' in body
    assert f'title="{expected}"' in body
    assert ">TEST CHANGES</span>" in body
    assert ("data-whatsnew-unread" in body) == bool(unread)
    if unread == 100:
        assert "data-whatsnew-unread>99+</span>" in body


@pytest.mark.django_db
def test_language_override_changes_visible_controls_only(
    client, django_user_model, settings, synthetic_catalog
):
    user = django_user_model.objects.create_user(
        "synthetic-shell", first_name="Synthetic", last_name="<Viewer>"
    )
    user.groups.add(Group.objects.get_or_create(name="analyst")[0])
    client.force_login(user)
    url = reverse("quality:lot_list")
    english = client.get(url, HTTP_ACCEPT_LANGUAGE="ar").content.decode()
    assert 'lang="en"' in english
    assert 'dir="rtl"' not in english
    assert "offcanvas-start" in english
    assert 'aria-label="Primary"' in english
    assert "TEST LOTS" not in english
    with translation.override("ar"):
        response = client.get(url)
        assert response.status_code == 200
        assert response.context["account_roles"] == frozenset({"analyst"})
        assert not response.context["can_manage_accounts"]
        body = response.content.decode()
        for marker in (
            'lang="ar" dir="rtl"',
            'lang="en" dir="ltr"',
            "offcanvas-end",
            'aria-label="TEST NAV"',
            'data-label="TEST LOTS">TEST LOTS</span>',
            'aria-label="TEST MENU"',
            'data-vr-expand-label="TEST EXPAND"',
            'data-vr-collapse-label="TEST COLLAPSE"',
            'aria-label="TEST COLLAPSE"',
            'data-vr-theme-title="TEST DARK THEME"',
            "TEST DARK",
            "TEST ANALYST",
            "TEST EXIT",
            'title="TEST HELP"',
            'aria-label="TEST HELP"',
            'data-pagedocs-width-label="TEST WIDTH {width}"',
            "TEST SOURCE",
        ):
            assert marker in body
        assert f'href="{settings.SOURCE_CODE_URL}"' in body
        assert "Synthetic &lt;Viewer&gt;" in body
        assert reverse("core:audit") not in body
        assert reverse("accounts:user_list") not in body
        assert client.get(reverse("core:audit")).status_code == 403
        assert client.get(reverse("accounts:user_list")).status_code == 403
    with translation.override("ur"):
        # Direction comes from Django even when every shell label falls back to English.
        fallback = client.get(url).content.decode()
        assert 'lang="ur" dir="rtl"' in fallback
        assert 'aria-label="Primary"' in fallback
        assert 'lang="en" dir="ltr"' in fallback
    assert "TEST NAV" not in client.get(url).content.decode()
