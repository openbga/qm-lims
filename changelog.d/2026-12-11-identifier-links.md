---
date: 2026-12-11
type: fixed
impact: low
title: Identifier links show the link colour in light and dark themes
area: Whole application
pr: 154
---
Clickable test, investigation, sample, lot, batch and certificate identifiers on record and testing pages now show in the link colour in both light and dark themes (and underline on hover), matching other links across the application. Identifiers that are not links keep plain strong text.

## Technical notes

- Replaced `<a class="vr-id">` with `<a class="vr-row-link vr-id">` in first-column table headers (`<th scope="row">`) and plain `<a href="…">` elsewhere across 11 templates in `analytical`, `quality`, `reporting` and `sampling`.
- Added the `plain-id-link` rule to `tests/test_ui_standards.py` to refuse anchors carrying `.vr-id` without `.vr-row-link`.
