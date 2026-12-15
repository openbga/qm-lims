"""Linked identifiers and row links as they paint (docs/ui-standards.md, "Design system").

A linked identifier (a.vr-id-link) keeps the identifier figures (slashed zero) on one line in
the link colour of both themes, and hovering a row whose first cell holds the row's link
(a.vr-row-link) gives that sticky first cell the row-hover fill like the rest of the row.
"""

import pytest
from django.urls import reverse
from helpers import browser_page, db_call, login

from analytical import services as analytical
from tests.test_integrated_journey import assign_and_sample
from tests.test_integrated_journey import integrated as integrated  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)

# The colour a custom property resolves to in the page's current theme, as text or fill.
TOKEN = """([name, property]) => {
  const probe = document.createElement('span');
  probe.style[property] = `var(${name})`;
  document.querySelector('.vr-main').append(probe);
  const colour = getComputedStyle(probe)[property];
  probe.remove();
  return colour;
}"""
LINK = """(link) => {
  const style = getComputedStyle(link);
  return {numeric: style.fontVariantNumeric, colour: style.color, space: style.whiteSpace,
          display: style.display};
}"""
# A sentence listing linked identifiers, laid out at every width from 120 px to the main column:
# the comma or full stop after an identifier must stay on the identifier's line (an inline-block
# link lets it start the next one).
WRAP = """() => {
  const main = document.querySelector('.vr-main');
  const probe = document.createElement('p');
  probe.innerHTML = 'Lots counted <a class="vr-id-link" href="#">SYNTHETIC-LOT-H2-O-S1</a>, '
    + '<a class="vr-id-link" href="#">SYNTHETIC-LOT-0002</a>, '
    + '<a class="vr-id-link" href="#">LOT-3</a>.';
  main.append(probe);
  const starts = [];
  for (let width = 120; width <= main.clientWidth; width += 1) {
    probe.style.width = `${width}px`;
    for (const link of probe.querySelectorAll('a')) {
      const range = document.createRange();
      range.setStart(link.nextSibling, 0);
      range.setEnd(link.nextSibling, 1);
      const mark = range.getBoundingClientRect();
      const rects = link.getClientRects();
      if (mark.top >= rects[rects.length - 1].bottom - 1) {
        starts.push(`${width}px: "${range}" after ${link.textContent}`);
      }
    }
  }
  probe.remove();
  return starts;
}"""


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_identifier_links_and_row_links_paint_as_the_standard_says(live_server, integrated, theme):
    people, lot = integrated["people"], integrated["lot"]

    def open_test():
        sample = assign_and_sample(integrated)
        tests, _ = analytical.assign_tests(
            actor=people["analyst"], sample=sample, reason="Assign frozen required tests"
        )
        return tests[0]

    test = db_call(open_test)
    with browser_page({"width": 1440, "height": 900}) as page:
        login(page, live_server, people["approver"])
        page.emulate_media(color_scheme=theme)
        # The test record links its lot in the header: a linked identifier.
        page.goto(live_server.url + reverse("analytical:test_detail", args=[test.pk]))
        page.evaluate(f"document.documentElement.setAttribute('data-bs-theme', '{theme}')")
        pen = page.evaluate(TOKEN, ["--vr-pen", "color"])
        strong = page.evaluate(TOKEN, ["--vr-text-strong", "color"])
        assert pen != strong

        links = page.locator(".vr-main a.vr-id-link:visible")
        assert links.count() >= 1, "the lot record shows no linked identifier"
        for index in range(links.count()):
            shown = links.nth(index).evaluate(LINK)
            assert "slashed-zero" in shown["numeric"], shown
            assert shown["colour"] == pen, shown
            assert shown["space"] == "nowrap" and shown["display"] == "inline", shown

        # Phone widths: punctuation after a linked identifier never starts a line.
        for width in (320, 390, 430):
            page.set_viewport_size({"width": width, "height": 800})
            starts = page.evaluate(WRAP)
            assert not starts, f"at {width} px viewport: " + "; ".join(starts[:5])
        page.set_viewport_size({"width": 1440, "height": 900})

        # A row with the row's link, in a table without .table-hover (the lot record's tests):
        # the whole row highlights, its sticky first cell included.
        page.goto(live_server.url + reverse("quality:lot_detail", args=[lot.pk]))
        page.evaluate(f"document.documentElement.setAttribute('data-bs-theme', '{theme}')")
        rows = ".vr-main table.vr-table:not(.table-hover) > tbody > tr"
        row = page.locator(f"{rows}:has(> th[scope=row] a.vr-row-link)").first
        header = row.locator("> th[scope=row]")
        rest = header.evaluate("(cell) => getComputedStyle(cell).backgroundColor")
        row.locator("> td").first.hover()
        hover = page.evaluate(TOKEN, ["--vr-row-hover", "backgroundColor"])
        filled = header.evaluate("(cell) => getComputedStyle(cell).backgroundColor")
        assert filled == hover != rest, (rest, filled, hover)
