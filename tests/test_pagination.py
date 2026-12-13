"""The shared pager ({% pagination %}, templates/includes/pagination.html): the parameters it
keeps and the rows-per-page field's id and label, rendered on synthetic pages."""

import re
from html import unescape
from html.parser import HTMLParser

from django.core.paginator import Paginator
from django.template import engines
from django.test import RequestFactory
from django.utils.translation import gettext_lazy

from core.templatetags.ui import prefix_id_part

PAGER = engines["django"].from_string(
    "{% load ui %}{% pagination page_obj=page_obj noun=noun sizes=True %}"
)


def page(number=2, per_page=25, prefix=""):
    found = Paginator(list(range(60)), per_page).get_page(number)
    if prefix:
        found.page_prefix = prefix
    return found


def render(query, **pagers):
    """Each pager's markup, rendered against GET ?<query>; pagers maps a name to (page, noun)."""
    request = RequestFactory().get(f"/list/?{query}")
    return {
        name: PAGER.render({"page_obj": found, "noun": noun, "request": request})
        for name, (found, noun) in pagers.items()
    }


def hidden(html):
    """The rows-per-page form's kept parameters, as (name, value) pairs in order."""
    form = re.search(r"<form.*?</form>", html, re.S).group(0)
    return [
        (unescape(name), unescape(value))
        for name, value in re.findall(r'<input type="hidden" name="([^"]*)" value="([^"]*)">', form)
    ]


def links(html):
    return [unescape(href) for href in re.findall(r'class="page-link" href="([^"]*)"', html)]


def test_the_pager_keeps_repeated_parameters_and_one_named_lists():
    """A parameter named lists no longer shadows QueryDict.lists in the template: an empty one
    kept the form from keeping anything, a non-empty one raised while rendering."""
    for lists in ("", "x", "ab"):
        query = f"status=open&status=held&lists={lists}&q=a%26b&page=2&per_page=25"
        html = render(query, one=(page(), "lots"))["one"]
        assert hidden(html) == [
            ("status", "open"), ("status", "held"), ("lists", lists), ("q", "a&b"),
        ]  # fmt: skip
        # Page 2 of 3: first, previous, next and last, each keeping every other parameter.
        kept = f"?status=open&status=held&lists={lists}&q=a%26b"
        assert links(html) == [
            f"{kept}&page=1&per_page=25", f"{kept}&page=1&per_page=25",
            f"{kept}&page=3&per_page=25", f"{kept}&page=3&per_page=25",
        ]  # fmt: skip


def test_a_prefixed_pager_keeps_the_other_lists_page_and_size():
    html = render(
        "page=3&per_page=50&lists=&th-page=2&th-per_page=25", one=(page(prefix="th"), "lots")
    )["one"]
    assert hidden(html) == [("page", "3"), ("per_page", "50"), ("lists", "")]
    assert 'name="th-per_page"' in html


def test_two_prefixed_pagers_with_one_noun_have_their_own_ids_and_labels():
    """Three pagers on one page, all "changes": each label points at its own select."""
    three = engines["django"].from_string(
        "{% load ui %}"
        '{% pagination page_obj=target noun="changes" sizes=True %}'
        '{% pagination page_obj=a noun="changes" sizes=True %}'
        '{% pagination page_obj=b noun="changes" sizes=True %}'
    )
    html = three.render(
        {
            "target": page(),
            "a": page(prefix="a"),
            "b": page(prefix="b"),
            "request": RequestFactory().get("/list/"),
        }
    )
    forms = re.findall(r"<form.*?</form>", html, re.S)
    pairs = [
        (re.search(r'<label[^>]* for="([^"]+)"', form).group(1),
         re.search(r'<select[^>]* id="([^"]+)"', form).group(1))
        for form in forms
    ]  # fmt: skip
    # An unprefixed pager keeps its id; a prefixed one carries its prefix.
    assert pairs == [
        ("per-page-changes", "per-page-changes"),
        ("per-page_a-changes", "per-page_a-changes"),
        ("per-page_b-changes", "per-page_b-changes"),
    ]
    assert len(set(re.findall(r'id="(per-page[^"]*)"', html))) == 3


def size_controls(html):
    """Each rows-per-page form's (label for, select id, select name)."""
    return [
        (re.search(r'<label[^>]* for="([^"]+)"', form).group(1),
         re.search(r'<select[^>]* id="([^"]+)"', form).group(1),
         re.search(r'<select name="([^"]+)"', form).group(1))
        for form in re.findall(r"<form.*?</form>", html, re.S)
    ]  # fmt: skip


def test_prefixes_differing_only_by_case_keep_their_own_ids():
    """Prefixes A and a are two lists (A-per_page, a-per_page): each label points at its own
    select. A prefixed id never equals an unprefixed one, here noun "a changes"."""
    pagers = engines["django"].from_string(
        "{% load ui %}"
        '{% pagination page_obj=upper noun="changes" sizes=True %}'
        '{% pagination page_obj=lower noun="changes" sizes=True %}'
        '{% pagination page_obj=plain noun="a changes" sizes=True %}'
    )
    html = pagers.render(
        {
            "upper": page(prefix="A"),
            "lower": page(prefix="a"),
            "plain": page(),
            "request": RequestFactory().get("/list/"),
        }
    )
    controls = size_controls(html)
    assert controls == [
        ("per-page__41_-changes", "per-page__41_-changes", "A-per_page"),
        ("per-page_a-changes", "per-page_a-changes", "a-per_page"),
        ("per-page-a-changes", "per-page-a-changes", "per_page"),
    ]
    assert len(set(re.findall(r'id="([^"]*)"', html))) == len(re.findall(r'id="', html))


def test_a_prefix_becomes_a_lossless_html_safe_id_part():
    for prefix, part in (
        ("thresholds", "thresholds"),
        ("A", "_41_"),
        ("th-1", "th_2d_1"),
        ("a_b", "a_5f_b"),
        ('"<é>', "_22__3c__e9__3e_"),
    ):
        assert prefix_id_part(prefix) == part
        assert re.fullmatch(r"[a-z0-9_]+", part)
        decoded = re.sub(r"_([0-9a-f]+)_", lambda m: chr(int(m.group(1), 16)), part)
        assert decoded == prefix


def test_two_pagers_with_one_noun_take_their_own_landmark_labels():
    """The navigation landmark is named "<Noun> pages" unless the caller gives a label, so two
    lists sharing a noun can still be told apart."""
    pagers = engines["django"].from_string(
        "{% load ui %}"
        '{% pagination page_obj=a noun="changes" label="Target changes pages" %}'
        '{% pagination page_obj=b noun="changes" label="Threshold changes pages" %}'
        '{% pagination page_obj=c noun="changes" %}'
        '{% list_results items=d noun="changes" pager_label="Method changes pages" %}'
        "<table></table>{% endlist_results %}"
    )
    html = pagers.render(
        {
            "a": page(),
            "b": page(prefix="b"),
            "c": page(prefix="c"),
            "d": page(prefix="d"),
            "request": RequestFactory().get("/list/"),
        }
    )
    assert re.findall(r'<nav aria-label="([^"]*)"', html) == [
        "Target changes pages",
        "Threshold changes pages",
        "Changes pages",
        "Method changes pages",
    ]


def test_an_unprefixed_pager_without_a_noun_keeps_its_id():
    html = render("", one=(page(), ""))["one"]
    assert (
        '<label class="vr-count text-nowrap" for="per-page-records">Rows per page</label>' in html
    )
    assert 'id="per-page-records"' in html and 'name="per_page"' in html


class Landmarks(HTMLParser):
    """Each <nav>'s attributes, decoded as a browser reads them."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.navs = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "nav":
            self.navs.append(dict(attrs))


def test_a_landmark_label_with_quotes_and_ampersands_stays_whole():
    """A quoted literal label is marked safe by the template engine; a context variable is not.
    Both name the landmark exactly, directly and through {% list_results %}, escaped once."""
    label = 'Target "alert" & <history>'
    literal = label.replace('"', '\\"')
    pagers = engines["django"].from_string(
        "{% load ui %}"
        f'{{% pagination page_obj=a noun="changes" label="{literal}" %}}'
        '{% pagination page_obj=b noun="changes" label=name %}'
        f'{{% list_results items=c noun="changes" pager_label="{literal}" %}}'
        "<table></table>{% endlist_results %}"
        '{% list_results items=d noun="changes" pager_label=name %}'
        "<table></table>{% endlist_results %}"
        # The default name escapes a literal noun the same way.
        "{% pagination page_obj=e noun='5\" pipes' %}"
    )
    html = pagers.render(
        {
            "a": page(),
            "b": page(prefix="b"),
            "c": page(prefix="c"),
            "d": page(prefix="d"),
            "e": page(prefix="e"),
            "name": label,
            "request": RequestFactory().get("/list/"),
        }
    )
    assert Landmarks(html).navs == [{"aria-label": label}] * 4 + [{"aria-label": '5" pipes pages'}]


def test_a_numeric_or_lazy_prefix_names_its_field_and_id_as_text():
    """paginate(..., prefix=42) rendered 42-per_page before ids carried the prefix: the id
    encodes the same text as the field name and the page links."""
    for prefix, text in ((42, "42"), (gettext_lazy("th-1"), "th-1")):
        html = render("", one=(page(prefix=prefix), "audit events"))["one"]
        part = prefix_id_part(text)
        assert size_controls(html) == [
            (f"per-page_{part}-audit-events", f"per-page_{part}-audit-events", f"{text}-per_page")
        ]
        assert links(html)[0] == f"?{text}-page=1"


def test_an_empty_or_missing_prefix_renders_the_unprefixed_pager_unchanged():
    plain = render("q=x", one=(page(), "lots"))["one"]
    for prefix in (None, ""):
        found = page()
        found.page_prefix = prefix
        assert render("q=x", one=(found, "lots"))["one"] == plain
    assert 'id="per-page-lots"' in plain and 'name="per_page"' in plain
