"""Retired UI patterns (docs/ui-standards.md, "Enforced rules").

Each rule is a regular expression run over every first-party template with its comments removed;
a rule names the shared component (core/templatetags/ui.py, templates/includes/) that owns the
pattern instead. Rules in PENDING are switched on area by area as pages move onto the components:
until then they run as expected failures, and the failure message lists the templates left.
Remove a rule from PENDING once its list is empty; from then on it guards every template.
"""

import ast
import re
from pathlib import Path

import pytest
from django.apps import apps
from django.conf import settings

from core.templatetags.ui import COMPONENTS

ROOT = Path(settings.BASE_DIR)

# Documents rendered to PDF carry their own stylesheet and markup; they are not workspace pages.
DOCUMENTS = (
    "reporting/templates/reporting/pdf/",
    "reporting/templates/reporting/_certificate.html",  # screen preview and PDF share it
    "reporting/templates/reporting/_method.html",  # part of the certificate
    "labels/templates/labels/pdf/",  # a label, printed on a label printer
    "stability/templates/stability/pdf/",  # the printed stability report
)
# The components themselves, and the Django widget templates (controls).
COMPONENT_DIRS = ("templates/includes/", "templates/django/forms/")
# Pages outside the staff shell: the sign-in pages and error pages draw their own heading.
STANDALONE = (
    "templates/registration/",
    "templates/403.html",
    "templates/404.html",
    "templates/413.html",
    "templates/500.html",
)

# Muted text is .vr-muted. Bootstrap colour utilities that app.css does not map onto the tokens
# (or that duplicate .vr-muted) are retired; the semantic ones (text-danger, btn-danger,
# alert-*, table-danger...) follow the status tones and stay allowed.
UNTHEMED_UTILITY = re.compile(
    r"""(?<=[\s"'])(?:text-(?:muted|body-secondary|body-tertiary|light|dark|white|black)"""
    r"""|bg-(?:white|light|dark|black|body|body-secondary|body-tertiary)"""
    r"""|text-bg-(?:light|dark)|border-(?:light|dark|white|black)|link-(?:light|dark)"""
    r"""|btn-(?:light|dark)|btn-outline-(?:light|dark)|table-(?:light|dark))(?=[\s"'])"""
)


def page_actions(source):
    return "".join(re.findall(r"{% block page_actions %}(.*?){% endblock", source, re.S))


PRIMARY_POST_BUTTON = re.compile(r"""{%\s*post_button\b[^%]*\bvariant=["']primary["']""")


def primaries(text):
    """Primary buttons written out, and post_button tags that render one."""
    return text.count("btn-primary") + len(PRIMARY_POST_BUTTON.findall(text))


def most_primaries(source):
    """Primary count on the fullest path through {% if %} branches (they exclude each other)."""
    stack, pos = [[0]], 0
    for tag in re.finditer(r"{%\s*(if|elif|else|endif)\b.*?%}", source):
        stack[-1][-1] += primaries(source[pos : tag.start()])
        pos = tag.end()
        if tag.group(1) == "if":
            stack.append([0])
        elif tag.group(1) == "endif" and len(stack) > 1:
            branches = stack.pop()
            stack[-1][-1] += max(branches)
        elif tag.group(1) != "endif":
            stack[-1].append(0)
    stack[-1][-1] += primaries(source[pos:])
    return sum(sum(level) for level in stack)


def own_h1(source):
    """A shell page that writes its own <h1> instead of setting page_title."""
    return '{% extends "base.html" %}' in source and bool(re.search(r"<h1\b", source))


def suppressed_header(source):
    return bool(re.search(r"{%\s*block page_header\s*%}\s*{%\s*endblock", source))


def too_many_primaries(source):
    return most_primaries(page_actions(source)) > 1


# A template tag or variable is read whole, so a ">" or a quote inside it does not end the HTML
# tag or attribute around it.
TEMPLATE_TAG = r"\{%.*?%\}|\{\{.*?\}\}"
TEMPLATE_PART = re.compile(rf"({TEMPLATE_TAG})", re.S)
ATTRIBUTES = (
    rf"""(?:{TEMPLATE_TAG}|"(?:{TEMPLATE_TAG}|[^"])*+"|'(?:{TEMPLATE_TAG}|[^'])*+'|[^>])*+"""
)
ANCHOR_START = re.compile(rf"<a(?![\w-]){ATTRIBUTES}>", re.I | re.S)
ROW_HEADER = re.compile(rf"<th(?![\w-])({ATTRIBUTES})>(.*?)</th>", re.I | re.S)
# One attribute of a rendered start tag: its name, then a quoted or unquoted value if it has one.
ATTRIBUTE = re.compile(r"""([^\s"'=<>/`]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?""")


def renderings(text):
    """Every way the {% if %} branches in text can render; other template tags become a space."""
    parts = TEMPLATE_PART.split(text)  # literal text at even indexes, template tags at odd ones

    def sequence(i, ends=()):
        rendered = [""]
        while i < len(parts):
            part, is_tag = parts[i], i % 2
            word = re.match(r"\{%-?\s*(\w+)", part) if is_tag else None
            word = word and word.group(1)
            i += 1
            if word in ends:
                return rendered, i, word
            if word == "if":
                options, has_else = [], False
                while True:
                    branch, i, end = sequence(i, ("elif", "else", "endif"))
                    options += branch
                    has_else = has_else or end == "else"
                    if end not in ("elif", "else"):
                        break
                if not has_else:
                    options.append("")
                rendered = list(dict.fromkeys(r + o for r in rendered for o in options))
                continue
            rendered = [r + (" " if is_tag else part) for r in rendered]
        return rendered, i, None

    return sequence(0)[0]


def attribute(rendered, name):
    """The value of the first attribute called name in a rendered start tag; None if absent."""
    for match in ATTRIBUTE.finditer(re.sub(r"^<\w+|/?>$", "", rendered)):
        if match.group(1).lower() == name:
            return next((value for value in match.groups()[1:] if value is not None), "")
    return None


def class_sets(start_tag):
    """The class list of a start tag in each way it can render."""
    for rendered in renderings(start_tag):
        yield set((attribute(rendered, "class") or "").split())


def plain_id_link(source):
    """An anchor carrying .vr-id without .vr-row-link paints in text colour, not link colour."""
    return any(
        "vr-id" in classes and "vr-row-link" not in classes
        for tag in ANCHOR_START.finditer(source)
        for classes in class_sets(tag.group())
    )


# The generic value include; in a row header it is given first=True, which renders its link as
# the row's link.
CELL_INCLUDE = re.compile(r"""\{%-?\s*include\s+["']ops/_cell\.html["'](.*?)-?%\}""", re.S)


def row_header_link(source):
    """A link in a row header (<th scope="row">) that is not the row's link, a.vr-row-link: an
    anchor written there without the class, or the generic value (ops/_cell.html) included there
    without first=True."""
    for cell in ROW_HEADER.finditer(source):
        scopes = (attribute(r, "scope") for r in renderings(cell.group(1)))
        if not any((scope or "").lower() == "row" for scope in scopes):
            continue
        content = cell.group(2)
        if any(
            not re.search(r"\bfirst=True\b", i.group(1)) for i in CELL_INCLUDE.finditer(content)
        ):
            return True
        for anchor in ANCHOR_START.finditer(content):
            if any("vr-row-link" not in classes for classes in class_sets(anchor.group())):
                return True
    return False


# name: (what the standard asks instead, pattern or predicate, templates exempt besides
# DOCUMENTS: owners of the pattern; entries ending in "/" are folders)
RULES = {
    "inline-style": (
        "No inline style attribute or <style> element (CSP style-src 'self'): use app.css classes",
        re.compile(r"""\sstyle\s*=|<style\b"""),
        (),
    ),
    "colour-literal": (
        "No colour literals in templates: use the --vr-* tokens through app.css",
        re.compile(
            r"""(?:fill|stroke|color|bgcolor)\s*=\s*["']?\s*#[0-9a-fA-F]{3,8}\b"""
            r"""|\b(?:rgba?|hsla?)\(\s*\d"""
        ),
        (),
    ),
    "colour-utility": (
        "Muted text is .vr-muted; no Bootstrap colour utility that bypasses the tokens",
        UNTHEMED_UTILITY,
        (),
    ),
    "card-markup": (
        "Panels and table cards only through {% panel %} / {% panel_section %}",
        re.compile(r"""class="[^"]*\bcard(?:-header|-body|-footer|-title)?\b"""),
        COMPONENT_DIRS,
    ),
    "alert-markup": (
        "Notices only through {% notice %} (or {% messages %})",
        re.compile(r"""class="[^"]*\balert\b"""),
        COMPONENT_DIRS,
    ),
    "list-state": (
        "Empty, no-results and filter-error states only through {% list_results %} / "
        "{% empty_state %}",
        re.compile(r"""kind=["']no-results["']|class="[^"]*\bvr-empty\b"""),
        COMPONENT_DIRS,
    ),
    "history-panel": (
        "History only through {% history_panel %} / {% history_item %}",
        re.compile(r"\bvr-timeline(?![\w-])|\bvr-history-item(?![\w-])"),
        COMPONENT_DIRS,
    ),
    "fact-row": (
        "Facts only through {% fact %}; no hand-written <dt>",
        re.compile(r"<dt\b"),
        COMPONENT_DIRS,
    ),
    "page-meta-list": (
        "Key facts under the title only through {% page_meta %}",
        re.compile(r"\bvr-page-meta\b"),
        COMPONENT_DIRS,
    ),
    "hand-pagination": (
        "Pagination only through {% pagination %} (or {% list_results %})",
        re.compile(r"""class="[^"]*\bpagination\b"""),
        COMPONENT_DIRS,
    ),
    "status-span": (
        "Status labels only through {% status %}",
        re.compile(r"""class="[^"]*\bvr-status\b"""),
        COMPONENT_DIRS,
    ),
    "breadcrumbs": (
        "Breadcrumbs only through {% breadcrumbs %}",
        re.compile(r"""class="[^"]*\bbreadcrumb(?:-item)?\b"""),
        COMPONENT_DIRS,
    ),
    "toolbar": (
        "List toolbars only through {% grid_toolbar %}",
        re.compile(r"""class="[^"]*\b(?:vr-grid-toolbar|vr-filterbar)\b"""),
        COMPONENT_DIRS,
    ),
    "form-actions": (
        "Form action rows only through {% form_actions %} (or {% form_page %})",
        re.compile(r"\bvr-form-actions\b"),
        COMPONENT_DIRS,
    ),
    "required-note": (
        "The required-fields sentence only through {% required_note %}",
        re.compile(r"Fields marked"),
        COMPONENT_DIRS,
    ),
    "raw-input": (
        "Inputs through form fields or the shared components (row_select, select_all, grid_search)",
        re.compile(r"""<input\b(?![^>]*\btype=["']hidden["'])"""),
        # The help drawer's reference filter: a search box over the open document, not a form.
        (*COMPONENT_DIRS, "pagedocs/templates/pagedocs/content.html"),
    ),
    "raw-select": (
        "Selects through form fields (the shared select widget), never a hand <select>",
        re.compile(r"<select\b"),
        COMPONENT_DIRS,
    ),
    "as-p": (
        "Render forms through {% form_page %} / {% field %}, not as_p, as_table or as_ul",
        re.compile(r"\.as_(?:p|table|ul)\b"),
        (),
    ),
    "form-novalidate": (
        "POST forms carry novalidate: the server validates and errors are shown inline",
        re.compile(r"""<form\b(?=[^>]*\bmethod=["']post["'])(?![^>]*\bnovalidate)[^>]*>""", re.I),
        COMPONENT_DIRS,
    ),
    "component-include": (
        "Shared components render through their {% load ui %} tags, never a plain include: a tag "
        "gives the component a context of its own (tests/test_include_isolation.py)",
        re.compile(
            r"""{%\s*include\s+["']includes/(?:"""
            + "|".join(sorted(map(re.escape, COMPONENTS)))
            + r""")\.html["']"""
        ),
        ("templates/includes/",),
    ),
    "page-own-h1": (
        "Pages set page_title in the view; the shell renders the one <h1>",
        own_h1,
        STANDALONE,
    ),
    "suppressed-header": (
        "Do not empty {% block page_header %}: the shell's header carries title, breadcrumbs "
        "and actions",
        suppressed_header,
        # The documentation's full-page fallback shows the document's own title.
        (*STANDALONE, "pagedocs/templates/pagedocs/page.html"),
    ),
    "header-primaries": (
        "At most one btn-primary in page_actions; further actions in {% more_actions %}",
        too_many_primaries,
        (),
    ),
    "plain-id-link": (
        "An identifier link is a.vr-row-link.vr-id in a table's first column and a.vr-id-link "
        "elsewhere; .vr-id on an anchor without .vr-row-link paints in body text colour",
        plain_id_link,
        (),
    ),
    "row-header-link": (
        'A link in a row header (<th scope="row">) is a.vr-row-link, with .vr-id when it holds '
        "an identifier, so every first column reads the same and highlights its row",
        row_header_link,
        (),
    ),
}

# Rules not yet enforced: none. A new rule may start here while templates move onto a component;
# each entry names its remaining offenders, and the rule switches on when they are gone.
PENDING: set[str] = set()


def templates():
    dirs = [Path(d) for d in settings.TEMPLATES[0]["DIRS"]]
    dirs += [Path(app.path) / "templates" for app in apps.get_app_configs()]
    for directory in dirs:
        if not directory.is_dir() or ROOT not in directory.parents or ".venv" in directory.parts:
            continue
        for path in sorted(directory.rglob("*.html")):
            yield path.relative_to(ROOT).as_posix(), path.read_text()


def strip_comments(source):
    source = re.sub(r"{%\s*comment\s*%}.*?{%\s*endcomment\s*%}", "", source, flags=re.S)
    source = re.sub(r"{#.*?#}", "", source, flags=re.S)
    return re.sub(r"<!--.*?-->", "", source, flags=re.S)


def exempt(name, owners):
    return any(name == o or (o.endswith("/") and name.startswith(o)) for o in owners)


def offenders(rule):
    _, check, owners = RULES[rule]
    found = []
    for name, source in templates():
        if exempt(name, DOCUMENTS) or exempt(name, owners):
            continue
        source = strip_comments(source)
        if check(source) if callable(check) else check.search(source):
            found.append(name)
    return found


@pytest.mark.parametrize(
    "rule",
    [
        pytest.param(
            rule,
            marks=pytest.mark.xfail(
                reason="pages still migrating onto the components", strict=False
            )
            if rule in PENDING
            else (),
        )
        for rule in RULES
    ],
)
def test_templates_do_not_use_retired_patterns(rule):
    found = offenders(rule)
    assert not found, f"{rule}: {RULES[rule][0]}\n" + "\n".join(found)


def test_the_scanner_sees_the_templates():
    names = {name for name, _ in templates()}
    assert "templates/base.html" in names
    assert "templates/includes/status.html" in names
    assert any(name.startswith("quality/") or "/quality/" in name for name in names)
    assert len(names) > 100


def test_pending_rules_exist():
    assert PENDING <= set(RULES)


def test_header_primaries_counts_one_path_through_branches():
    primary = '<a class="btn btn-primary">Go</a>'
    exclusive = f"{{% if a %}}{primary}{{% else %}}{primary}{{% endif %}}"
    both = f"{primary}{{% if b %}}{primary}{{% endif %}}"
    assert most_primaries(exclusive) == 1
    assert most_primaries(both) == 2
    post = '{% post_button action=u label="Issue" variant="primary" %}'
    secondary = '{% post_button action=u label="Withdraw" %}'
    assert most_primaries(f"{post}{secondary}") == 1
    assert most_primaries(f"{post}{{% if b %}}{primary}{{% endif %}}") == 2


def test_unthemed_utilities_are_caught_and_themed_ones_allowed():
    assert UNTHEMED_UTILITY.search('<p class="text-body-secondary">')
    assert UNTHEMED_UTILITY.search('<div class="card bg-light">')
    assert not UNTHEMED_UTILITY.search('<p class="vr-muted text-danger">')
    assert not UNTHEMED_UTILITY.search('<button class="btn btn-danger">')


def test_plain_id_links_are_caught_and_row_links_allowed():
    assert plain_id_link('<a class="vr-id" href="/t/1/">T-1</a>')
    assert plain_id_link('<a href="/t/1/" class="vr-id text-break">T-1</a>')
    assert not plain_id_link('<a class="vr-row-link vr-id" href="/t/1/">T-1</a>')
    assert not plain_id_link('<a class="vr-id-link" href="/t/1/">T-1</a>')
    assert not plain_id_link('<a href="/t/1/">T-1</a>')
    assert not plain_id_link('<span class="vr-id">T-1</span>')
    assert not plain_id_link('<abbr class="vr-id">T</abbr>')


def test_plain_id_links_inside_template_tags_are_caught():
    # The class written only inside a template tag, in the value or as the whole attribute.
    assert plain_id_link('<a href="/t/" class="{% if x %}vr-id{% endif %}">T-1</a>')
    assert plain_id_link(
        '<a{% if x %} class="vr-row-link vr-id"{% else %} class="vr-id"{% endif %} href="/t/">'
    )
    assert plain_id_link('<a class="{% if first %}vr-row-link {% endif %}vr-id" href="/t/">T-1</a>')
    assert plain_id_link('<a class="{% if x == "y" %}vr-id{% elif z %}vr-row-link{% endif %}">')
    assert not plain_id_link(
        '<a{% if first %} class="vr-row-link vr-id"{% endif %} href="/t/">T-1</a>'
    )
    assert not plain_id_link('<a class="vr-row-link {% if x %}vr-id{% endif %}" href="/t/">T-1</a>')
    assert not plain_id_link('<a class="{{ extra }} vr-row-link vr-id" href="/t/">T-1</a>')


def test_plain_id_links_unquoted_and_after_a_tag_holding_a_bracket_are_caught():
    assert plain_id_link("<a class=vr-id href=/t/1/>T-1</a>")
    assert plain_id_link("<a href='/t/1/' class='vr-id'>T-1</a>")
    assert plain_id_link(
        '<a href="{% if n > 1 %}/t/{% else %}/u/{% endif %}" class="vr-id">T-1</a>'
    )
    assert plain_id_link('<a href="{{ url|default:">" }}" class="vr-id">T-1</a>')
    assert plain_id_link('<a title="a > b" class="vr-id" href="/t/">T-1</a>')


def test_plain_id_link_ignores_other_attributes_naming_the_class():
    assert not plain_id_link('<a data-class="vr-id" href="/t/1/">T-1</a>')
    assert not plain_id_link('<a :class="vr-id" href="/t/1/">T-1</a>')
    assert not plain_id_link('<a href="/t/1/" title="class=vr-id">T-1</a>')


def test_row_header_links_must_be_row_links():
    assert row_header_link('<th scope="row"><a href="/t/1/">T-1</a></th>')
    assert row_header_link(
        '<th class="vr-wrap" scope=row><a class="vr-id-link" href="/t/">T</a></th>'
    )
    assert row_header_link(
        '<th scope="row">{% if u %}<a href="{{ u }}">{{ l }}</a>{% else %}{{ l }}{% endif %}</th>'
    )
    assert row_header_link(
        '<th scope="row"><a{% if f %} class="vr-row-link"{% endif %} href="/t/">T</a></th>'
    )
    assert not row_header_link(
        '<th scope="row"><a class="vr-row-link vr-id" href="/t/1/">T-1</a></th>'
    )
    assert not row_header_link('<th scope="row"><a class="vr-row-link" href="/q/">Queue</a></th>')
    assert not row_header_link('<th scope="row">{{ row.label }}</th>')
    assert not row_header_link('<th scope="col"><a href="/sort/">Lot</a></th>')
    assert not row_header_link('<th data-scope="row"><a href="/t/">T</a></th>')


def test_row_header_cell_includes_must_render_the_row_link():
    include = '{% include "ops/_cell.html" with cell=cell only %}'
    assert row_header_link(
        f'<th scope="row"{{% if cell.wrap %}} class="vr-wrap"{{% endif %}}>{include}</th>'
    )
    assert not row_header_link(f"<td>{include}</td>")
    assert not row_header_link(
        '<th scope="row">{% include "ops/_cell.html" with cell=cell first=True only %}</th>'
    )


def test_row_header_links_read_every_anchor_and_any_case_of_scope():
    assert row_header_link(
        '<th scope="row"><a class="vr-row-link vr-id" href="/t/">T</a> <a href="/u/">U</a></th>'
    )
    assert row_header_link('<th scope="ROW"><a href="/t/1/">T-1</a></th>')


# Linked values built with laboratory.ui.cell: text that is wholly an identifier (a record number,
# code, reference, asset or version) is marked identifier=True so it renders as a.vr-id-link.
IDENTIFIER_ATTRIBUTES = {"identifier", "number", "code", "reference", "asset_id"}
IDENTIFIER_KEYS = {"lot", "number", "test"}


def identifier_shaped(node):
    """Whether a cell's text expression is plainly an identifier: obj.identifier/number/code/
    reference/asset_id, row["lot"|"number"|"test"], or f"v{n}" / f"T-{n}" (one prefix, one value).
    """
    if isinstance(node, ast.Attribute):
        return node.attr in IDENTIFIER_ATTRIBUTES
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
        return node.slice.value in IDENTIFIER_KEYS
    if isinstance(node, ast.JoinedStr) and len(node.values) == 2:
        prefix, value = node.values
        return (
            isinstance(prefix, ast.Constant)
            and re.fullmatch(r"v|[A-Z]+-", prefix.value) is not None
            and isinstance(value, ast.FormattedValue)
        )
    return False


def unmarked_identifier_cells(source):
    """Lines of cell(...) calls whose linked text is identifier-shaped without identifier=True."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
        if name != "cell":
            continue
        keywords = {k.arg: k.value for k in node.keywords if k.arg}
        href = keywords.get("href", node.args[1] if len(node.args) > 1 else None)
        if href is None or (isinstance(href, ast.Constant) and href.value is None):
            continue
        if "code" in keywords:  # a code chip, a component of its own
            continue
        marked = keywords.get("identifier")
        if identifier_shaped(node.args[0]) and not (
            isinstance(marked, ast.Constant) and marked.value is True
        ):
            found.append(node.lineno)
    return found


def test_unmarked_identifier_cells_are_caught():
    assert unmarked_identifier_cells("cell(lot.number, url)")
    assert unmarked_identifier_cells('ui.cell(f"v{limits.version}", href=url, sub="x")')
    assert unmarked_identifier_cells('cell(row["lot"], url, identifier=False)')
    assert not unmarked_identifier_cells("cell(lot.number, url, identifier=True)")
    assert not unmarked_identifier_cells("cell(lot.number)")
    assert not unmarked_identifier_cells("cell(lot.number, None)")
    assert not unmarked_identifier_cells('cell("Remove", url)')
    assert not unmarked_identifier_cells("cell(s.protocol.identifier, url, code=True)")


def test_linked_identifier_cells_are_marked():
    found = []
    for app in apps.get_app_configs():
        path = Path(app.path)
        if ROOT not in path.parents or ".venv" in path.parts:
            continue
        for module in sorted(path.rglob("*.py")):
            if "tests" in module.relative_to(path).parts or module.name.startswith("test_"):
                continue
            for line in unmarked_identifier_cells(module.read_text()):
                found.append(f"{module.relative_to(ROOT).as_posix()}:{line}")
    assert not found, "Linked identifier cells without identifier=True: " + ", ".join(found)


def test_a_linked_identifier_cell_renders_as_an_identifier_link():
    from django.template.loader import render_to_string

    from laboratory.ui import cell

    def shown(value, **context):
        return render_to_string("ops/_cell.html", {"cell": value, **context}).strip()

    marked = cell("LOT-0001", "/lots/1/", identifier=True)
    assert shown(marked) == '<a class="vr-id-link" href="/lots/1/">LOT-0001</a>'
    assert shown(marked, first=True) == '<a class="vr-row-link vr-id" href="/lots/1/">LOT-0001</a>'
    label = cell("STAB-1 · Long-term 14 days", "/pulls/1/", identifier=True, wrap=True)
    assert 'class="vr-id-link text-wrap"' in shown(label)
    assert shown(cell("Remove", "/remove/")) == '<a href="/remove/">Remove</a>'
