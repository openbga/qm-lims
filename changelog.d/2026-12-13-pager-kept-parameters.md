---
date: 2026-12-13
type: fixed
impact: low
title: Rows per page keeps every other filter, and two lists on one page keep their own labels
area: Whole application
pr: 156
---
Changing **Rows per page** under a list now keeps every other filter and page in the address, including one named "lists", which could drop the other values or stop the page from opening. Where one page has two lists, each **Rows per page** label now belongs to its own list.

## Technical notes

- The rows-per-page form's hidden inputs come from `QueryDict.lists()` in `core.templatetags.ui.pagination_values`, not from `request.GET.lists` in the template.
- The rows-per-page select of a prefixed list (`core.grids.paginate(..., prefix=...)`) has the id `per-page-<prefix>-<noun>`; an unprefixed list keeps `per-page-<noun>`. The label takes its `for` from the field.
