---
date: 2026-12-15
type: fixed
impact: low
title: Linked identifiers keep their figures, and every table opens with the row's link
area: Whole application
pr: 213
---
Clickable test, lot, sample, investigation, certificate, protocol, point, version and other identifiers in page text, notices, facts and table cells, across every section, keep the identifier figures (a slashed zero, bold outside tables) in the link colour. They stay on one line, so they no longer break at a hyphen in a narrow notice, and the comma or full stop after them stays on their line. The first column of the tables on record pages (monitoring, stability, supplier qualification, validation and the other generic records), the lot record and the specification, certificate, method, test plan and dashboard pages now reads like the lists, and hovering a row with a link highlights the whole row, its first cell included. On a test record, the lot, stability pull or reassessment link in the page header now shows in the link colour.

## Technical notes

- New class `a.vr-id-link` in `static/css/app.css` for a linked identifier outside a table's first column (inline, no wrap; `.text-wrap` for a label of an identifier and words); a first-column link is `a.vr-row-link`, with `.vr-id` when it holds an identifier.
- `laboratory.ui.cell(identifier=True)` renders a linked value as `a.vr-id-link`; `ops/record.html` renders its row headers with `first=True`.
- `tests/test_ui_standards.py`: the `plain-id-link` rule now reads every `{% if %}` branch of a start tag, unquoted values and template tags holding `>`, and ignores attributes such as `data-class`; a new `row-header-link` rule refuses a `<th scope="row">` link without `.vr-row-link` (including `ops/_cell.html` without `first=True`); a call-site check refuses a linked identifier-shaped `cell()` without `identifier=True`. `e2e/test_identifier_links.py` checks the figures, colour, line breaks and row hover in a browser.
