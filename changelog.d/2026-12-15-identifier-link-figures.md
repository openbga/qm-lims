---
date: 2026-12-15
type: fixed
impact: low
title: Linked identifiers keep their figures, and every table opens with the row's link
area: Whole application
pr: 213
---
Clickable test, lot, sample, investigation, certificate and other identifiers in page text, notices, facts and table cells keep the identifier figures (a slashed zero, bold outside tables) in the link colour, and no longer break at a hyphen in a narrow notice. The first column of the remaining tables on the lot record, the specification, certificate, method, test plan and dashboard pages now reads like the lists, and hovering a row with a link highlights the whole row, its first cell included.

## Technical notes

- New class `a.vr-id-link` in `static/css/app.css` for a linked identifier outside a table's first column; a first-column link is `a.vr-row-link`, with `.vr-id` when it holds an identifier.
- `tests/test_ui_standards.py`: the `plain-id-link` rule now reads every `{% if %}` branch of a start tag, unquoted values and template tags holding `>`, and ignores attributes such as `data-class`; a new `row-header-link` rule refuses a `<th scope="row">` link without `.vr-row-link`.
