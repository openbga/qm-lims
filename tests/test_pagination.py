"""The shared pager ({% pagination %}, templates/includes/pagination.html): the parameters it
keeps and the rows-per-page field's id and label, rendered on synthetic pages."""

import re
from html import unescape

from django.core.paginator import Paginator
from django.template import engines
from django.test import RequestFactory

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
        for href in links(html):
            assert f"status=open&status=held&lists={lists}&q=a%26b" in href
            assert "per_page=25" in href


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
        ("per-page-a-changes", "per-page-a-changes"),
        ("per-page-b-changes", "per-page-b-changes"),
    ]
    assert len(re.findall(r'id="per-page-[^"]*"', html)) == 3


def test_an_unprefixed_pager_without_a_noun_keeps_its_id():
    html = render("", one=(page(), ""))["one"]
    assert (
        '<label class="vr-count text-nowrap" for="per-page-records">Rows per page</label>' in html
    )
    assert 'id="per-page-records"' in html and 'name="per_page"' in html
